#!/bin/bash
# Source from the repository root. Only trial and HOOK_REPLAY_HOME are exported.

if [[ $# -gt 1 || ( $# -eq 1 && ${1-} != --cancel ) ]]; then
    printf '%s\n' 'Usage: source live-demo/setup.sh [--cancel]' >&2
    return 1
fi

if _hooks_replay_demo_new_trial="$(
    if [[ -n ${ZSH_VERSION-} ]]; then
        script=${(%):-%x}
    else
        script=${BASH_SOURCE[0]}
    fi
    # Interactive zsh can print the destination even without a CDPATH search.
    root=$(CDPATH= cd -P -- "$(dirname -- "$script")/.." >/dev/null && pwd -P) || return 1
    if [[ $(pwd -P) != "$root" ]]; then
        printf '%s\n' 'Run source live-demo/setup.sh from the Hooks Replay repository root.' >&2
        return 1
    fi
    tmp=$(CDPATH= cd -P -- "${TMPDIR:-/tmp}" >/dev/null && pwd -P) || return 1
    if [[ $tmp == "$root" || $tmp == "$root/"* ]] ||
        git -C "$tmp" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
        printf '%s\n' 'Set TMPDIR to a directory outside any Git checkout, then rerun setup.' >&2
        return 1
    fi
    fresh=$(mktemp -d "$tmp/hooks-demo.XXXXXXXX") &&
        fresh=$(CDPATH= cd -P -- "$fresh" >/dev/null && pwd -P) &&
        cp -R live-demo "$fresh/project" &&
        cp -p "$fresh/project/.factory/hooks.json" "$fresh/before.json" &&
        printf '%s\n' "$fresh"
)" && CDPATH= cd -P -- "$_hooks_replay_demo_new_trial/project" >/dev/null; then
    export trial="$_hooks_replay_demo_new_trial" HOOK_REPLAY_HOME="$_hooks_replay_demo_new_trial/cases"
    unset _hooks_replay_demo_new_trial
else
    unset _hooks_replay_demo_new_trial
    return 1
fi

(
    # Close the quoted segment, escape a literal apostrophe, then reopen it.
    project=${PWD//\'/\'\\\'\'}
    printf "\nDroid terminal (paste into its shell):\ncd '%s' && droid\n" "$project"
    printf '\nDroid prompt (copy now, send only after checking Effective):\n'
    if [[ ${1-} == --cancel ]]; then
        printf 'Use Read exactly once on %s/first.txt. Do not use any other inner tool. Reply only CANCEL_CHECK_DONE.\n' "$PWD"
    else
        printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
    fi
)
