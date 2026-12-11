#!/bin/bash
# Source from the repository root. The demo's installed hooks comes first on PATH.

if [[ $# -gt 1 || ( $# -eq 1 && ${1-} != --cancel ) ]]; then
    if [[ -t 2 && ${TERM-} != dumb && -z ${NO_COLOR-} ]]; then
        printf '\033[33m%s\033[0m\n' 'Usage: source live-demo/setup.sh [--cancel]' >&2
    else
        printf '%s\n' 'Usage: source live-demo/setup.sh [--cancel]' >&2
    fi
    return 1
fi

if _hooks_replay_demo_new_trial="$(
    setup_message() {
        if [[ -t 2 && ${TERM-} != dumb && -z ${NO_COLOR-} ]]; then
            printf '\033[%sm%s\033[0m\n' "$1" "$2" >&2
        else
            printf '%s\n' "$2" >&2
        fi
    }

    if [[ -n ${ZSH_VERSION-} ]]; then
        script=${(%):-%x}
    else
        script=${BASH_SOURCE[0]}
    fi
    # Interactive zsh can print the destination even without a CDPATH search.
    root=$(CDPATH= cd -P -- "$(dirname -- "$script")/.." >/dev/null && pwd -P) || return 1
    if [[ $(pwd -P) != "$root" ]]; then
        setup_message 31 'Run source live-demo/setup.sh from the Hooks Replay repository root.'
        return 1
    fi
    tmp=$(CDPATH= cd -P -- "${TMPDIR:-/tmp}" >/dev/null && pwd -P) || return 1
    if [[ $tmp == "$root" || $tmp == "$root/"* ]] ||
        git -C "$tmp" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        setup_message 31 'Set TMPDIR to a directory outside any Git checkout, then rerun setup.'
        return 1
    fi
    fresh=$(mktemp -d "$tmp/hooks-demo.XXXXXXXX") &&
        fresh=$(CDPATH= cd -P -- "$fresh" >/dev/null && pwd -P) &&
        cp -R live-demo "$fresh/project" &&
        cp -p "$fresh/project/.factory/hooks.json" "$fresh/before.json" &&
        mkdir -p "$fresh/package/src" &&
        cp "$root/hooks-cli/pyproject.toml" "$fresh/package/" &&
        cp "$root/hooks-cli/src/hooks_replay.py" "$fresh/package/src/" &&
        setup_message '1;36' 'Installing Hooks Replay for this demo...' &&
        python3 -I -m venv "$fresh/venv" >&2 &&
        PIP_CONFIG_FILE=/dev/null "$fresh/venv/bin/python" -I -m pip --isolated install \
            --require-virtualenv --disable-pip-version-check --no-input --quiet "$fresh/package" >&2 &&
        "$fresh/venv/bin/hooks" --help >/dev/null &&
        printf '%s\n' "$fresh"
)" && CDPATH= cd -P -- "$_hooks_replay_demo_new_trial/project" >/dev/null; then
    if [[ -n ${trial-} ]]; then
        PATH=${PATH#"$trial/venv/bin:"}
    fi
    export trial="$_hooks_replay_demo_new_trial" HOOK_REPLAY_HOME="$_hooks_replay_demo_new_trial/cases"
    export PATH="$trial/venv/bin:$PATH"
    unset _hooks_replay_demo_new_trial
else
    unset _hooks_replay_demo_new_trial
    return 1
fi

(
    heading() {
        if [[ -t 1 && ${TERM-} != dumb && -z ${NO_COLOR-} ]]; then
            printf '\n\033[%sm%s\033[0m\n' "$1" "$2"
        else
            printf '\n%s\n' "$2"
        fi
    }

    # Close the quoted segment, escape a literal apostrophe, then reopen it.
    project=${PWD//\'/\'\\\'\'}
    heading 32 'Hooks Replay demo ready'
    heading '1;36' 'Droid launch command (run in a second terminal):'
    printf "cd '%s' && droid\n" "$project"
    heading '1;36' 'Test prompt:'
    printf '\n'
    if [[ ${1-} == --cancel ]]; then
        printf 'Use Read exactly once on %s/first.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
    else
        printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
    fi
)
