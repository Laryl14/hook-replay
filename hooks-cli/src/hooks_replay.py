"""Capture and replay one local Droid PostToolUse/Read hook."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import time


EVENT = "PostToolUse"
TOOL = "Read"
SELECTOR = f"{EVENT}/{TOOL}"
CAPTURE_LIMIT = 8 * 1024 * 1024
CASE_NAME = re.compile(r"case-[0-9a-f]{12}")
VERSION = re.compile(r"(?:v)?\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.]+)?")
READ_TYPES = {"str", "dict", "list", "int", "float", "bool", "NoneType", "missing"}


class ReplayError(ValueError):
    """A value-free diagnostic safe to show on the helper terminal."""


def strict_json(raw):
    def pairs(items):
        mapping = {}
        for key, value in items:
            if key in mapping:
                raise ValueError("duplicate JSON key")
            mapping[key] = value
        return mapping

    def bad_constant(_):
        raise ValueError("non-JSON constant")

    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=bad_constant)


def json_object(raw):
    try:
        result = strict_json(raw)
    except (ValueError, RecursionError):
        raise ReplayError("unsupported JSON (expected strict UTF-8 JSON, not JSONC)") from None
    if not isinstance(result, dict):
        raise ReplayError("unsupported JSON (expected an object)")
    return result


def selection_error(reason):
    return ReplayError(f"Capture requires exactly one matching {SELECTOR} command: {reason}.")


def matcher_kind(value):
    if value in ("", "*"):
        return "broad"
    if value == TOOL:
        return "exact"
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_ ,|-]+", value):
        raise selection_error("unclassified matcher")
    return "list" if TOOL in (item.strip() for item in re.split(r"[|,]", value)) else None


def matching_commands(settings):
    groups = settings.get(EVENT, [])
    if not isinstance(groups, list):
        raise selection_error("unsupported hook event shape")
    for group_index, group in enumerate(groups):
        if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
            raise selection_error("unsupported hook group")
        commands = [
            (index, hook)
            for index, hook in enumerate(group["hooks"])
            if isinstance(hook, dict) and hook.get("type") == "command"
        ]
        if not commands:
            continue
        kind = matcher_kind(group.get("matcher", ""))
        if kind is None:
            continue
        for hook_index, hook in commands:
            command = hook.get("command")
            if (not isinstance(command, str) or not command.strip() or "\0" in command
                    or any(0xD800 <= ord(c) <= 0xDFFF for c in command) or "args" in hook):
                raise selection_error("unsupported matching command")
            yield kind, (EVENT, group_index, "hooks", hook_index, "command"), command


def read_flags():
    return os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def check_directory(path, *, private=False):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise ReplayError("unsafe directory (not a real directory)")
    if info.st_uid != os.getuid() or (private and stat.S_IMODE(info.st_mode) != 0o700):
        raise ReplayError("unsafe directory ownership or permissions")


@dataclass(frozen=True)
class Snapshot:
    data: bytes
    mode: int
    gid: int
    identity: tuple[int, int, int, int]


def config_snapshot(path, *, editable=False):
    # Check each intermediate component too, including the legacy hooks directory.
    parent = path.parent
    while parent != parent.parent:
        if not stat.S_ISDIR(parent.lstat().st_mode):
            raise ReplayError("unsafe config path (not a real directory)")
        parent = parent.parent
    with os.fdopen(os.open(path, read_flags()), "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            raise ReplayError("unsafe config file type or ownership")
        mode = stat.S_IMODE(info.st_mode)
        if editable and (info.st_nlink != 1 or mode & 0o7000 or getattr(info, "st_flags", 0)):
            raise ReplayError("unsupported config file metadata")
        if editable and has_extra_metadata(path):
            raise ReplayError("unsupported config file attributes or ACL")
        return Snapshot(stream.read(), mode, info.st_gid,
                        (info.st_dev, info.st_ino, info.st_mtime_ns, info.st_ctime_ns))


def has_extra_metadata(path):
    if hasattr(os, "listxattr"):
        return bool(os.listxattr(path, follow_symlinks=False))
    if sys.platform == "darwin":
        # macOS Python has no listxattr; ls marks an extended attribute or ACL
        # in the permissions column. Don't expose the filename or metadata.
        probe = subprocess.run(["/bin/ls", "-lde@", str(path)], check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        mode = probe.stdout.split(None, 1)[0]
        return mode.endswith((b"@", b"+"))
    return False


def check_hook_policy(settings):
    if settings.get("hooksDisabled") is True or settings.get("allowManagedHooksOnly") is True:
        raise selection_error("hooks are disabled or managed-only in known settings")


def known_scopes(project):
    # The cwd is the selected editable scope. Nested Folder scopes inherit the
    # ancestor folders up to and including the Project scope in a Git checkout.
    ancestry = (project, *project.parents)
    git_root = next((path for path in ancestry if (path / ".git").exists()), None)
    if git_root is not None and git_root != project:
        for path in project.parents:
            yield path / ".factory"
            if path == git_root:
                break
    yield Path.home() / ".factory"


def check_overlays(project, target):
    for directory in dict.fromkeys((target.parent, *known_scopes(project))):
        primary = directory / "hooks.json"
        sources = [directory / "settings.local.json", primary, directory / "settings.json"]
        # Legacy hooks only participate when the same directory has no hooks.json.
        if not os.path.lexists(primary):
            sources[1] = directory / "hooks" / "hooks.json"
        for source in sources:
            if source == target:
                continue
            try:
                # lstat first so a missing overlay doesn't fail because its
                # directory is absent. A dangling symlink isn't treated as absent.
                source.lstat()
            except FileNotFoundError:
                continue
            doc = json_object(config_snapshot(source).data)
            check_hook_policy(doc)
            if source.name != "hooks.json":
                doc = doc.get("hooks", {})
                if not isinstance(doc, dict):
                    raise selection_error("unsupported overlay settings")
            check_hook_policy(doc)
            if next(matching_commands(doc), None) is not None:
                raise selection_error("a known overlay or duplicate can also match Read")


@dataclass(frozen=True)
class Selection:
    snapshot: Snapshot
    key_path: tuple
    command: str


def inspect_selection(project, config):
    if config.parent == Path.home() / ".factory":
        raise selection_error("the user config is not editable project config")
    try:
        check_directory(config.parent)
        snapshot = config_snapshot(config, editable=True)
        settings = json_object(snapshot.data)
        check_hook_policy(settings)
        matches = list(matching_commands(settings))
        if len(matches) != 1:
            raise selection_error(f"found {len(matches)} matching commands")
        kind, key_path, command = matches[0]
        if kind != "exact":
            raise selection_error("the only match is not a literal Read matcher")
        if re.search(r"(?:^:\s*hr-[0-9a-f]+;|(?:^|\s)_dispatch(?:\s|$))", command):
            raise selection_error("the command is already wrapped")
        check_overlays(project, config)
    except (OSError, subprocess.SubprocessError):
        raise selection_error("the config or a known overlay is missing, unreadable, or unsafe") from None
    except ReplayError as error:
        if str(error).startswith("Capture requires"):
            raise
        raise selection_error(str(error)) from None
    return Selection(snapshot, key_path, command)


def replace_command(selection, command):
    """Replace just the selected JSON string token, preserving all other bytes."""
    source = selection.snapshot.data.decode("utf-8")
    decoder = json.JSONDecoder()
    skip = re.compile(r"[ \t\r\n]*").match

    def value_span(offset, path):
        offset = skip(source, offset).end()
        if not path:
            return offset, decoder.raw_decode(source, offset)[1]
        if isinstance(path[0], int):
            offset += 1  # opening [
            for _ in range(path[0]):
                offset = decoder.raw_decode(source, skip(source, offset).end())[1]
                offset = skip(source, offset).end() + 1  # comma
            return value_span(offset, path[1:])
        offset += 1  # opening {
        while True:
            key, offset = decoder.raw_decode(source, skip(source, offset).end())
            offset = skip(source, offset).end() + 1  # colon
            if key == path[0]:
                return value_span(offset, path[1:])
            offset = decoder.raw_decode(source, skip(source, offset).end())[1]
            offset = skip(source, offset).end() + 1  # comma

    start, end = value_span(0, selection.key_path)
    return (source[:start] + json.dumps(command) + source[end:]).encode("utf-8")
