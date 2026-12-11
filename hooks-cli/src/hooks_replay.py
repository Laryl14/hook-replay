"""Capture and replay one local Droid PostToolUse/Read hook."""

import argparse
from contextlib import ExitStack, contextmanager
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
READ_TYPES = {
    "str": "Text", "dict": "Object", "list": "Array", "int": "Integer",
    "float": "Number", "bool": "Boolean", "NoneType": "Null", "missing": "Not provided",
}
CAPTURE_STATES = (
    "prepared", "waiting", "claimed", "input_saved", "complete", "cancelled", "incomplete", "failed",
)
RESTORE_STATES = ("not_needed", "pending", "restored", "needs_recovery")
REASONS = {
    "arm_interrupted": "The project hook configuration update was interrupted.",
    "dispatch_interrupted": "The hook run was interrupted or its result could not be recorded.",
    "event_write_failed": "Could not save the hook input.",
    "input_read_failed": "Could not read all of the hook input.",
    "input_too_large": "Hook input exceeded the 8 MiB capture limit.",
}
CAPTURE_MESSAGES = {
    "prepared": "Preparing to save input from the next file read.",
    "waiting": "Waiting for the next file read. Continue working in Droid.",
    "claimed": "A hook run started. Waiting for its input.",
    "input_saved": "Saved input from one hook run. Waiting for the hook result.",
    "complete": "Saved input from one hook run.",
    "cancelled": "Cancelled before saving any hook input.",
    "incomplete": "The case is incomplete and cannot be replayed.",
    "failed": "Could not get ready to save hook input.",
}
RESTORE_MESSAGES = {
    "not_needed": "No project hook configuration changes to restore.",
    "pending": "Original project hook configuration has not been restored yet.",
    "restored": "Original project hook configuration restored on disk.",
    "needs_recovery": "Could not restore the original project hook configuration automatically.",
}


class ReplayError(ValueError):
    """A value-free diagnostic safe to show on the helper terminal."""


class SelectionError(ReplayError):
    """Capture cannot select a project hook safely."""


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
    return SelectionError(f"Capture cannot select a {SELECTOR} hook: {reason}.")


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
        probe = subprocess.run(["/bin/ls", "-lde@", path.name], cwd=path.parent, check=True,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        header, *annotations = probe.stdout.splitlines()
        mode = header.split(None, 1)[0]
        # macOS automatically adds provenance to newly created files. Refuse
        # ACLs and user-controlled attributes, which an atomic swap would lose.
        return mode.endswith(b"+") or any(
            not re.fullmatch(rb"\tcom\.apple\.provenance[ \t]+\d+[ \t]*", item)
            for item in annotations
        )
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


def inspect_selections(project, config):
    if config.parent == Path.home() / ".factory":
        raise selection_error("the user config is not editable project config")
    try:
        check_directory(config.parent)
        snapshot = config_snapshot(config, editable=True)
        settings = json_object(snapshot.data)
        check_hook_policy(settings)
        selections = []
        seen = set()
        for kind, key_path, command in matching_commands(settings):
            if kind != "exact":
                raise selection_error("a matching command does not use a literal Read matcher")
            if re.search(r"(?:^:\s*hr-[0-9a-f]+;|(?:^|\s)_dispatch(?:\s|$))", command):
                raise selection_error("a hook is already set up to save input")
            if command in seen:
                raise selection_error("duplicate command in the project hooks file")
            seen.add(command)
            selections.append(Selection(snapshot, key_path, command))
        if not selections:
            raise selection_error("no matching commands in the project hooks file")
        check_overlays(project, config)
    except (OSError, subprocess.SubprocessError):
        raise selection_error("the config or a known overlay is missing, unreadable, or unsafe") from None
    except SelectionError:
        raise
    except ReplayError as error:
        raise selection_error(str(error)) from None
    return selections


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


def json_bytes(value):
    return (json.dumps(value, indent=2) + "\n").encode("utf-8")


def config_for(project):
    return project / ".factory" / "hooks.json"


def project_id(project):
    # The project cwd is canonical, and selection rejects symlinked config
    # components. Keep this identity if a later edit swaps one for a symlink.
    return hashlib.sha256(os.fsencode(config_for(project))).hexdigest()


def private_root(project):
    base = Path(os.environ.get(
        "HOOK_REPLAY_HOME", Path.home() / "Library" / "Application Support" / "hook-replay"
    ))
    if not base.is_absolute() or ".." in base.parts:
        raise ReplayError("the private store needs an absolute path without parent traversal")
    git_root = next((p for p in (project, *project.parents) if (p / ".git").exists()), project)
    if base.is_relative_to(git_root) or base.is_relative_to(project):
        raise ReplayError("the private store must be outside the checkout")
    return base / project_id(project)


def store_directory(path, *, create=False, private_levels=3):
    # Inspect ancestors before touching a leaf. The root, project, and case
    # directories are private. System-owned ancestors such as /Users are OK.
    chain = tuple(reversed((path, *path.parents)))
    for index, part in enumerate(chain):
        private = index >= len(chain) - private_levels
        try:
            info = part.lstat()
        except FileNotFoundError:
            if not create:
                return False
            try:
                part.mkdir(mode=0o700)
            except FileExistsError:
                pass
            info = part.lstat()
        if not stat.S_ISDIR(info.st_mode):
            raise ReplayError("unsafe private store directory")
        if private and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o700):
            raise ReplayError("unsafe private store ownership or permissions")
        if not private and info.st_uid not in (0, os.getuid()):
            raise ReplayError("unsafe private store ancestor ownership")
    return True


def private_fd(path, flags, create_mode=0o600):
    fd = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, create_mode)
    try:
        info = os.fstat(fd)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600 or info.st_nlink != 1):
            raise ReplayError("unsafe private file ownership, permissions, or type")
    except BaseException:
        os.close(fd)
        raise
    return fd


def private_read(path):
    with os.fdopen(private_fd(path, os.O_RDONLY), "rb") as stream:
        return stream.read()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_exclusive(path, data, *, mode=0o600, gid=None):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            if gid is not None and gid != os.fstat(stream.fileno()).st_gid:
                os.fchown(stream.fileno(), -1, gid)
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def publish_private(path, data, *, replace=False):
    temporary = path.with_name(f".{path.name}-{secrets.token_hex(6)}.tmp")
    write_exclusive(temporary, data)
    try:
        if replace:
            os.replace(temporary, path)
        else:
            # Publish the fsynced exclusive file atomically without replacing
            # any existing event, result, or snapshot.
            os.link(temporary, path, follow_symlinks=False)
            temporary.unlink()
        sync_directory(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


@contextmanager
def lock(path, *, timeout=None):
    try:
        fd = private_fd(path, os.O_RDWR | os.O_CREAT | os.O_EXCL)
    except FileExistsError:
        fd = private_fd(path, os.O_RDWR)
    try:
        if timeout is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            deadline = time.monotonic() + timeout
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.002)
        yield
    finally:
        os.close(fd)


def read_manifest(case):
    if not CASE_NAME.fullmatch(case.name) or not store_directory(case):
        raise ReplayError("unknown case")
    doc = json_object(private_read(case / "case.json"))
    mode, gid, reason = doc.get("mode"), doc.get("gid"), doc.get("reason")
    if (type(doc.get("schema_version")) is not int or doc["schema_version"] != 1
            or doc.get("name") != case.name
            or doc.get("marker") != case.name.removeprefix("case-")
            or doc.get("capture") not in CAPTURE_STATES or doc.get("restore") not in RESTORE_STATES
            or type(mode) is not int or not 0 <= mode <= 0o777
            or type(gid) is not int or gid < 0
            or (reason is not None and reason not in tuple(REASONS))
            or not isinstance(doc.get("droid_version"), dict)
            or any(not isinstance(doc.get(key), str) or "\0" in doc[key]
                   for key in ("project", "cwd", "command"))
            or not Path(doc["cwd"]).is_absolute()):
        raise ReplayError("unsupported case manifest")
    project = Path(doc["project"])
    if not project.is_absolute() or ".." in project.parts or case.parent.name != project_id(project):
        raise ReplayError("case does not belong to this project")
    return doc


def save_manifest(case, manifest, **changes):
    updated = manifest | changes
    publish_private(case / "case.json", json_bytes(updated), replace=True)
    manifest.update(changes)


def probe_version():
    executable = shutil.which("droid")
    if not executable:
        return {"version": None, "source": None, "confirmed": False}
    executable = os.path.abspath(executable)
    try:
        checked = subprocess.run([executable, "--version"], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 timeout=2, check=True)
        value = checked.stdout.decode("ascii").strip().removeprefix("droid ")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        value = ""
    return {"version": value if VERSION.fullmatch(value) else None,
            "source": executable, "confirmed": False}


class ConfigChanged(ReplayError):
    """The observed config changed before a rename could take place."""


class ConfigConflict(ReplayError):
    """An edit appeared after our replacement."""


def config_temporary(config, marker):
    return config.with_name(f".hooks-replay-{marker}.tmp")


def config_replace(config, data, expected, marker):
    temporary = config_temporary(config, marker)
    write_exclusive(temporary, data, mode=expected.mode, gid=expected.gid)
    try:
        if config_snapshot(config, editable=True) != expected:
            raise ConfigChanged("the config changed after inspection; did not replace it")
        os.replace(temporary, config)
        sync_directory(config.parent)
    finally:
        temporary.unlink(missing_ok=True)
    actual = config_snapshot(config, editable=True)
    if (actual.data, actual.mode, actual.gid) != (data, expected.mode, expected.gid):
        raise ConfigConflict("the config changed after replacement")


def restore_case(case, manifest):
    config = config_for(Path(manifest["project"]))
    restored = False
    try:
        original = private_read(case / "original.json")
        armed = private_read(case / "armed.json")
        current = config_snapshot(config, editable=True)
        if (current.mode, current.gid) == (manifest["mode"], manifest["gid"]):
            if current.data == armed:
                config_replace(config, original, current, manifest["marker"])
                restored = True
            elif current.data == original:
                restored = True
    except (OSError, ReplayError, subprocess.SubprocessError):
        pass
    state = "restored" if restored else "needs_recovery"
    if manifest["restore"] != state:
        save_manifest(case, manifest, restore=state)


def case_dirs(root):
    return sorted((path for path in root.iterdir() if CASE_NAME.fullmatch(path.name)),
                  key=lambda path: path.name)


def cleanup_case_temps(case):
    for path in case.glob(".*.tmp"):
        if re.fullmatch(r"\.(?:case|original|armed|event|result)\.json-[0-9a-f]{12}\.tmp", path.name):
            # The event or snapshot can have two links if the writer died
            # between publication and removing its temporary name.
            info = path.lstat()
            if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid():
                path.unlink(missing_ok=True)


def cleanup_config_temp(config, marker):
    temporary = config_temporary(config, marker)
    try:
        check_directory(config.parent)
        info = temporary.lstat()
    except (OSError, ReplayError):
        return
    if stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and info.st_nlink == 1:
        temporary.unlink()


def recover_case(case, manifest):
    capture = manifest["capture"]
    if capture in {"claimed", "input_saved"}:
        try:
            with lock(case / ".runner", timeout=0):
                save_manifest(case, manifest, capture="incomplete", reason="dispatch_interrupted")
        except BlockingIOError:
            return
    elif capture == "prepared":
        save_manifest(case, manifest, capture="failed", reason="arm_interrupted")
    cleanup_case_temps(case)
    if capture != "waiting":
        cleanup_config_temp(config_for(Path(manifest["project"])), manifest["marker"])
        if capture == "prepared" or manifest["restore"] in {"pending", "needs_recovery"}:
            restore_case(case, manifest)


def recover_all(root):
    cases = {}
    for case in case_dirs(root):
        try:
            manifest = read_manifest(case)
        except FileNotFoundError:
            # The config cannot have been swapped without a durable manifest.
            # Remove only files created by this known pre-journal transaction.
            cleanup_case_temps(case)
            known = {"original.json", "armed.json"}
            if {path.name for path in case.iterdir()} <= known:
                for name in known:
                    (case / name).unlink(missing_ok=True)
                case.rmdir()
            continue
        recover_case(case, manifest)
        cases[case.name] = (case, manifest)
    return cases


def outstanding(cases):
    return next(((case, manifest) for case, manifest in cases.values()
                 if manifest["capture"] in {"prepared", "waiting", "claimed", "input_saved"}
                 or manifest["restore"] == "needs_recovery"), None)


def shell_quote(value):
    return "'" + value.replace("'", "'\"'\"'") + "'"


def wrapper_command(case, original):
    marker = case.name.removeprefix("case-")
    python, module, directory, command = map(shell_quote, (
        os.path.abspath(sys.executable), str(Path(__file__).resolve()), str(case), original
    ))
    return f": hr-{marker}; exec {python} -I {module} _dispatch {directory} {command}"


def arm(root, project, selection, version):
    config = config_for(project)
    selected_now = next((entry for entry in inspect_selections(project, config)
                         if entry.key_path == selection.key_path), None)
    if selected_now != selection:
        raise selection_error("the config changed after inspection; inspect and confirm again")
    case = root / ("case-" + secrets.token_hex(6))
    armed = replace_command(selection, wrapper_command(case, selection.command))
    current = selection.snapshot
    manifest = {
        "schema_version": 1, "name": case.name, "marker": case.name.removeprefix("case-"),
        "project": str(project), "command": selection.command, "cwd": str(project),
        "droid_version": version, "mode": current.mode, "gid": current.gid,
        "capture": "prepared", "restore": "pending", "reason": None,
    }
    case.mkdir(mode=0o700)
    store_directory(case)
    try:
        publish_private(case / "original.json", current.data)
        publish_private(case / "armed.json", armed)
        publish_private(case / "case.json", json_bytes(manifest), replace=True)
        sync_directory(root)
        config_replace(config, armed, current, manifest["marker"])
        save_manifest(case, manifest, capture="waiting", restore="pending")
    except ConfigChanged:
        shutil.rmtree(case)
        raise
    except KeyboardInterrupt:
        recover_arm_error(case)
        raise
    except (OSError, ReplayError, subprocess.SubprocessError):
        recover_arm_error(case)
        raise ReplayError("Could not update the project hook configuration. Run `hooks recover` if a case remains.") from None
    return case, manifest


def recover_arm_error(case):
    try:
        manifest = read_manifest(case)
        if manifest["capture"] == "waiting":
            cancel_case(case, manifest)
        else:
            recover_case(case, manifest)
    except FileNotFoundError:
        shutil.rmtree(case)
    except (OSError, ReplayError):
        # If storage is still unavailable, leave the journal for the next start.
        pass


def claim_locked(case, original, lease):
    # The mutex is not held while consuming stdin or running the child.
    if not case.is_absolute() or ".." in case.parts or not CASE_NAME.fullmatch(case.name):
        return None
    if not store_directory(case):
        return None
    try:
        with lock(case.parent / ".lock", timeout=0.04):
            manifest = read_manifest(case)
            if manifest["capture"] != "waiting" or manifest["command"] != original:
                return None
            lease.enter_context(lock(case / ".runner", timeout=0))
            save_manifest(case, manifest, capture="claimed", cwd=os.getcwd())
            return manifest
    except (OSError, ReplayError, KeyError):
        # Missing/stale case, lock busy, or storage unavailable. No stdin has
        # been read, so let the original program receive the real stream.
        return None


def read_input(stream):
    raw = bytearray()
    try:
        while len(raw) <= CAPTURE_LIMIT:
            block = stream.read1(min(64 * 1024, CAPTURE_LIMIT + 1 - len(raw)))
            if not block:
                return raw, None
            raw.extend(block)
    except OSError:
        return raw, "input_read_failed"
    return raw, "input_too_large"


def event_type(raw):
    try:
        event = strict_json(raw)
    except (ValueError, RecursionError):
        return None
    if (not isinstance(event, dict) or event.get("hook_event_name") != EVENT
            or event.get("tool_name") != TOOL):
        return None
    return type(event["tool_response"]).__name__ if "tool_response" in event else "missing"


def mirror_status(status):
    if status >= 0:
        return status
    signo = -status
    try:
        signal.signal(signo, signal.SIG_DFL)
    except (OSError, ValueError):
        pass
    os.kill(os.getpid(), signo)
    return 128 + signo


def exec_original(child):
    # Match subprocess's signal restoration for a real exec passthrough.
    for name in ("SIGPIPE", "SIGXFZ", "SIGXFSZ"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_DFL)
    os.execv(child[0], child)


def forward(child, raw, tail=None):
    with subprocess.Popen(child, stdin=subprocess.PIPE) as process:
        try:
            with process.stdin as stream:
                stream.write(raw)
                if tail is not None:
                    while block := tail.read1(64 * 1024):
                        stream.write(block)
        except OSError:
            # A child may exit without reading everything. Never start it
            # again or replace its outcome with a pipe error.
            pass
    return process.returncode


def dispatch(case, original):
    child = ["/bin/sh", "-c", original]
    with ExitStack() as lease:
        try:
            manifest = claim_locked(case, original, lease)
        except (OSError, ReplayError):
            manifest = None
        if manifest is None:
            lease.close()
            exec_original(child)

        stream = sys.stdin.buffer
        raw, reason = read_input(stream)
        kind = event_type(raw) if reason is None else None
        if reason is None and kind is None:
            try:
                with lock(case.parent / ".lock"):
                    save_manifest(case, manifest, capture="waiting")
                    lease.close()
            except (OSError, ReplayError):
                pass
            return mirror_status(forward(child, raw))

        tail = stream if reason is not None else None
        if reason is None:
            try:
                publish_private(case / "event.json", raw)
            except (OSError, ReplayError):
                reason = "event_write_failed"
        try:
            with lock(case.parent / ".lock"):
                if reason is None:
                    save_manifest(case, manifest, capture="input_saved")
                else:
                    save_manifest(case, manifest, capture="incomplete", reason=reason)
                restore_case(case, manifest)
        except (OSError, ReplayError):
            # If state couldn't be committed, recovery uses the dead lease to
            # distinguish an interrupted dispatch from a live one.
            pass

        status = forward(child, raw, tail)
        if reason is None and manifest["capture"] == "input_saved":
            try:
                with lock(case.parent / ".lock"):
                    publish_private(case / "result.json",
                                    json_bytes({"returncode": status, "read_response_type": kind}))
                    save_manifest(case, manifest, capture="complete")
            except (OSError, ReplayError):
                pass
        # Release the live lease before mirroring a potentially fatal signal.
        lease.close()
        return mirror_status(status)


def cancel_case(case, manifest):
    phase = manifest["capture"]
    if phase in {"claimed", "input_saved", "complete", "incomplete"}:
        raise ReplayError("A hook run already started for this case. It is too late to cancel.")
    if phase == "waiting":
        save_manifest(case, manifest, capture="cancelled")
        restore_case(case, manifest)


ANSI_STYLES = {"heading": "1;36", "success": "32", "warning": "33", "error": "31"}


def styled(text, role, *, stream=None):
    stream = sys.stdout if stream is None else stream
    if role and stream.isatty() and os.environ.get("TERM") != "dumb" and not os.environ.get("NO_COLOR"):
        return f"\x1b[{ANSI_STYLES[role]}m{text}\x1b[0m"
    return text


def print_capture_status(manifest):
    state = manifest["capture"]
    role = {
        "waiting": "warning", "input_saved": "success", "complete": "success",
        "cancelled": "warning", "incomplete": "warning", "failed": "error",
    }.get(state)
    print(styled(CAPTURE_MESSAGES[state], role), flush=True)
    if reason := REASONS.get(manifest.get("reason")):
        print(styled(reason, "warning"), flush=True)


def print_restore_status(case, restore):
    role = {"restored": "success", "needs_recovery": "error"}.get(restore)
    print(styled(RESTORE_MESSAGES[restore], role), flush=True)
    if restore == "needs_recovery":
        print(styled(f"Review the project hook configuration, then run `hooks recover {case.name}`.", "warning"),
              flush=True)


def print_case_name(case):
    print(f"{styled('Case:', 'heading')} {case.name}", flush=True)


def print_status(case, manifest):
    print_case_name(case)
    print_capture_status(manifest)
    print_restore_status(case, manifest["restore"])


def print_progress(case, manifest, previous):
    capture, restore = manifest["capture"], manifest["restore"]
    if capture != previous[0] and (capture != "complete" or previous[0] != "input_saved"):
        print_capture_status(manifest)
    if restore != previous[1]:
        print_restore_status(case, restore)
    if capture == "complete":
        print(styled("Capture complete. Ready to report or replay.", "success"), flush=True)


def await_capture(root, case):
    previous = ("waiting", "pending")
    try:
        while True:
            with lock(root / ".lock"):
                manifest = read_manifest(case)
                recover_case(case, manifest)
            current = manifest["capture"], manifest["restore"]
            if current != previous:
                print_progress(case, manifest, previous)
                previous = current
            if current[0] not in {"waiting", "claimed", "input_saved"}:
                return int(current[0] not in {"complete", "cancelled"} or current[1] == "needs_recovery")
            time.sleep(0.1)
    except KeyboardInterrupt:
        with lock(root / ".lock"):
            manifest = read_manifest(case)
            cancel_case(case, manifest)
        print_progress(case, manifest, previous)
        return 130


def display_command(command):
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in command)


def choose_hook(selections):
    if len(selections) == 1:
        return selections[0]
    choices = {str(number): entry for number, entry in enumerate(selections, 1)}
    print(styled(f"Available {SELECTOR} hooks:", "heading"))
    for number, entry in choices.items():
        print(f"  {number}. {display_command(entry.command)}")
    while True:
        choice = input(styled("Choose a hook by number (Enter to cancel):", "warning") + " ").strip()
        if not choice:
            return None
        if choice in choices:
            return choices[choice]
        print(styled(f"Enter a number from 1 to {len(choices)}.", "warning"))


def capture(root, project, cases):
    if active := outstanding(cases):
        print(styled("Finish or cancel this case before starting another.", "warning"))
        print_status(*active)
        return 0
    selections = inspect_selections(project, config_for(project))
    try:
        selection = choose_hook(selections)
        if selection is None:
            return 0
        shown = display_command(selection.command)
        consent = input(f"Temporarily wrap {shown} to capture its next Read invocation? "
                        f"{styled('[Y/n]', 'warning')} ")
    except EOFError:
        return 0
    if consent.strip().lower() not in {"", "y"}:
        return 0

    version = probe_version()
    store_directory(root, create=True, private_levels=2)
    with lock(root / ".lock"):
        if active := outstanding(recover_all(root)):
            print(styled("Finish or cancel this case before starting another.", "warning"))
            print_status(*active)
            return 0
        case, manifest = arm(root, project, selection, version)
    print_case_name(case)
    print(styled("Project hook configuration updated.", "success"), flush=True)
    print(styled(f"Before the next read, open /hooks → Effective and look for hr-{manifest['marker']}.",
                 "warning"), flush=True)
    print("Only the chosen hook should show the marker. Other distinct hooks can still appear.", flush=True)
    print(styled("If the chosen hook is not the only marked row, or it appears more than once, "
                 "press Ctrl+C here to cancel.", "warning"), flush=True)
    print_capture_status(manifest)
    return await_capture(root, case)


def lookup_case(cases, name):
    if name is None:
        if len(cases) == 1:
            return next(iter(cases.values()))
        raise ReplayError("No cases for this project. Run `hooks capture` to start one." if not cases
                          else "This project has multiple cases. Specify a case name.")
    if name not in cases:
        raise ReplayError("Case not found in this project. Check the case name and working directory.")
    return cases[name]


def require_complete(case, manifest):
    if manifest["capture"] != "complete":
        raise ReplayError(f"This case is not ready to report or replay. Run `hooks status {case.name}`.")
    return json_object(private_read(case / "result.json"))


def report_droid_version(version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        return "unknown (unconfirmed; droid --version unavailable)"
    return version + " (unconfirmed; helper's droid --version)"


def report_result(result):
    result_type = result.get("read_response_type")
    status = result.get("returncode")
    if not isinstance(result_type, str) or result_type not in READ_TYPES or type(status) is not int:
        raise ReplayError("case result metadata is invalid")
    if status < 0:
        try:
            status = "signal " + signal.Signals(-status).name
        except ValueError:
            raise ReplayError("case result signal is invalid") from None
    return status, result_type


def report(result, provenance, *, as_json):
    version = report_droid_version(provenance.get("version"))
    status, result_type = report_result(result)
    fields = {
        "event": EVENT, "tool": TOOL, "droid_version": version, "invocations": 1,
        "exit_status": status, "read_response_type": result_type,
    }
    if as_json:
        print(json.dumps(fields))
    else:
        detail = f"exit {status}" if isinstance(status, int) else status
        outcome = "Failed" if status else "Succeeded"
        rows = (
            ("Hook", f"{fields['event']} / {fields['tool']}"),
            ("Runs saved", fields["invocations"]),
            ("Original result", styled(f"{outcome} ({detail})", "error" if status else "success")),
            ("Response type", READ_TYPES[result_type]),
            ("Droid version", fields["droid_version"]),
        )
        print(styled("Hook capture report", "heading"))
        for label, value in rows:
            print(f"  {styled(f'{label:<18}', 'heading')}{value}")


def export_version(value):
    if isinstance(value, str) and len(value) <= 64 and value.isascii() and VERSION.fullmatch(value):
        return value
    return None


def reporting_environment():
    # Keep platform and package discovery off the hook dispatch path.
    from importlib import metadata
    import platform

    system = platform.system()
    architecture = platform.machine()
    if system == "Darwin":
        os_name, version = "macOS", platform.mac_ver()[0]
    elif system == "Linux":
        os_name, version = "Linux", platform.release().partition("-")[0]
    else:
        os_name, version = "Unknown", ""
    if re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){0,3}", version):
        os_name = f"{os_name} {version}"
    if architecture not in {"arm64", "aarch64", "x86_64", "i386", "i686"}:
        architecture = "Unknown"
    try:
        helper_version = export_version(metadata.version("hooks-replay"))
    except metadata.PackageNotFoundError:
        helper_version = None
    return os_name, architecture, helper_version or "Unknown"


def read_export_input(case):
    try:
        with os.fdopen(private_fd(case / "event.json", os.O_RDONLY), "rb") as event:
            raw = event.read(CAPTURE_LIMIT + 1)
    except (OSError, ReplayError):
        return None, None
    # A valid JSON envelope cannot contain a standalone Markdown fence.
    if len(raw) <= CAPTURE_LIMIT and (kind := event_type(raw)) is not None:
        return raw, kind
    return None, None


def export_report(root, name):
    cases = {}
    for case in case_dirs(root):
        try:
            cases[case.name] = case, read_manifest(case)
        except FileNotFoundError:
            # A case without a published manifest isn't ready to inspect.
            continue
    case, manifest = lookup_case(cases, name)
    try:
        status, result_type = report_result(json_object(private_read(case / "result.json")))
    except (OSError, ReplayError):
        status, result_type = None, None
    if isinstance(status, int) and status > 255:
        status = None
    outcome = f"Exit {status}" if isinstance(status, int) else status or "Unavailable"
    outcome_role = "warning" if status is None else "error" if status else "success"
    raw, input_type = read_export_input(case)
    result_type = result_type or input_type
    response = f"{READ_TYPES[result_type]} (`{result_type}`)" if result_type else "Unavailable"
    droid = report_droid_version(export_version(manifest["droid_version"].get("version")))
    os_name, architecture, helper_version = reporting_environment()
    lines = [
        styled("# Hooks Replay engineering handoff", "heading"),
        "",
        f"{styled('**Sensitive:**', 'warning')} This handoff can contain private file contents, paths, or secrets.",
        "Review and redact before sharing through a private support channel.",
        "",
        styled("## Recorded by Hooks Replay", "heading"),
        "",
        f"- Case: `{case.name}`",
        f"- Hook: `{SELECTOR}`",
        f"- Capture state: `{manifest['capture']}`",
    ]
    if reason := manifest.get("reason"):
        lines.append(f"- Capture reason: {styled(f'`{reason}`. {REASONS[reason]}', 'warning')}")
    lines.extend([
        f"- On-disk restoration state: `{manifest['restore']}`",
        f"- Original hook process outcome: {styled(outcome, outcome_role)}",
        f"- Read response type: {response}",
        f"- Droid version probe at capture: {droid}",
        f"- Reporting host: {os_name}, {architecture}",
        f"- Reporting Hooks Replay version: {helper_version}",
        "",
        "The hook process outcome doesn't say how Droid handled it. Restoration state is",
        "from the case record, not the settings loaded in Droid.",
        "",
        styled("## Complete before sending", "heading"),
        "",
        "Hooks Replay can't identify the originating surface or confirm the runtime version.",
        "Fill in what you can verify. Hook stdout and stderr aren't recorded.",
        "",
        "- Surface that initiated the Read (operator-reported; CLI, desktop, web, IDE, headless, or other): Unknown",
        "- Client name and version (operator-reported): Unknown",
        "- Confirmed Droid runtime version (operator-reported): Unknown",
        "- Expected behavior in Droid:",
        "- Observed behavior in Droid:",
        "- Steps to reproduce in the originating client:",
        "- Impact and frequency:",
        "- Reviewed traceback or runtime log excerpt (optional):",
        "",
        styled("## Reproduce the recorded run (unredacted)", "heading"),
        "",
        f"If you have the complete local case, run `hooks replay {case.name} --original`.",
        "From this handoff, save the captured JSON below and feed it as stdin to a trusted copy",
        "of the original hook. Use the recorded working directory or its equivalent and supply",
        "any setup the hook needs. The original environment isn't captured.",
        "",
        styled("### Original hook command and working directory", "heading"),
        "",
        "```json",
        json.dumps({"command": manifest["command"], "cwd": manifest["cwd"]}, indent=2),
        "```",
        "",
        styled("### Captured hook input (stdin)", "heading"),
        "",
    ])
    if raw is None:
        lines.append(styled("Unavailable (no readable saved input).", "warning"))
    output = sys.stdout.buffer
    output.write(("\n".join(lines) + "\n").encode("utf-8"))
    if raw is not None:
        output.write(b"```json\n")
        output.write(raw)
        output.write(b"\n```\n")
    return 0


def print_replay_message(message, role, *, prefix=""):
    try:
        print(prefix + styled(message, role, stream=sys.stderr), file=sys.stderr, flush=True)
    except OSError:
        # A terminal disconnected. Don't change whether the hook runs or its status.
        pass


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capture", help="save the input from the next matching hook run")
    for name in ("status", "cancel", "recover", "report", "delete"):
        sub = commands.add_parser(name)
        sub.add_argument("case", nargs=None if name == "delete" else "?")
        if name == "report":
            formats = sub.add_mutually_exclusive_group()
            formats.add_argument("--json", action="store_true", help="show JSON even in a terminal")
            formats.add_argument("--export", action="store_true",
                                 help="print a Markdown engineering handoff with unredacted hook input")
    replay = commands.add_parser(
        "replay",
        help="run a command with saved hook input",
        usage="%(prog)s [case] --original\n       %(prog)s [case] -- <program> [args...]",
        description="Replay a completed case without starting another Droid turn. "
                    "Run this from the project directory where you captured the hook input.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  hooks replay --original\n"
            "  hooks replay case-0123456789ab -- python3 fixed.py\n\n"
            "Everything after -- is passed as the replacement program and its arguments,\n"
            "not parsed as hooks options."
        ),
    )
    replay.add_argument("case", nargs="?",
                        help="case name shown by hooks capture; omit only if the project has exactly one case")
    replay.add_argument("--original", action="store_true", help="run the recorded shell command")
    correction = []
    if argv[:1] == ["replay"] and "--" in argv:
        separator = argv.index("--")
        argv, correction = argv[:separator], argv[separator + 1:]
        if not correction:
            parser.error("provide a command after --")
    args = parser.parse_args(argv)
    if args.action == "replay" and args.original == bool(correction):
        parser.error("replay needs either --original or -- followed by a command")
    return args, correction


def cli(argv):
    args, correction = parse_args(argv)
    project = Path.cwd()
    root = private_root(project)
    if args.action == "capture":
        cases = {}
        if store_directory(root, private_levels=2):
            with lock(root / ".lock"):
                cases = recover_all(root)
        return capture(root, project, cases)
    if not store_directory(root, private_levels=2):
        raise ReplayError("No cases for this project. Run `hooks capture` to start one.")
    if args.action == "report" and args.export:
        return export_report(root, args.case)
    with lock(root / ".lock"):
        case, manifest = lookup_case(recover_all(root), args.case)
        if args.action in {"status", "recover", "cancel"}:
            if args.action == "cancel":
                cancel_case(case, manifest)
            print_status(case, manifest)
            return int(args.action != "status" and manifest["restore"] == "needs_recovery")
        if args.action == "delete":
            if outstanding({case.name: (case, manifest)}):
                raise ReplayError(f"Cannot delete this case yet. Run `hooks status {case.name}` for next steps.")
            shutil.rmtree(case)
            sync_directory(root)
            print(styled(f"Deleted case {case.name}.", "success"))
            return 0
        result = require_complete(case, manifest)
        event_file = private_fd(case / "event.json", os.O_RDONLY)
    with os.fdopen(event_file, "rb") as event:
        if args.action == "report":
            report(result, manifest["droid_version"], as_json=args.json or not sys.stdout.isatty())
            return 0
        child = ["/bin/sh", "-c", manifest["command"]] if args.original else correction
        interactive = sys.stdout.isatty() and sys.stderr.isatty()
        label = "Original" if args.original else "Replacement"
        if interactive:
            print_replay_message(f"{label} replay: using saved input offline.", "heading")
        try:
            status = subprocess.run(child, stdin=event, cwd=manifest["cwd"]).returncode
        except OSError:
            raise ReplayError("Could not start the replay command. Check that the command and its working directory still exist.") from None
    if interactive:
        outcome = "failed" if status else "succeeded"
        detail = f"signal {signal.Signals(-status).name}" if status < 0 else f"exit {status}"
        print_replay_message(f"{label} replay {outcome} ({detail}).", "error" if status else "success", prefix="\n")
    return mirror_status(status)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["_dispatch"]:
        if len(argv) != 3:
            return 125
        try:
            return dispatch(Path(argv[1]), argv[2])
        except KeyboardInterrupt:
            return mirror_status(-signal.SIGINT)
        except (OSError, ReplayError):
            # Never add diagnostics to the wrapped program's output streams.
            return 125
    try:
        return cli(argv)
    except KeyboardInterrupt:
        return 130
    except ReplayError as error:
        print(styled(f"hooks: {error}", "error", stream=sys.stderr), file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError):
        message = "hooks: A local file or command operation failed. Run `hooks recover` if a case remains."
        print(styled(message, "error", stream=sys.stderr), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
