# Hooks Replay v1: demo script

About 10 minutes. Two terminals side by side: **Droid** on the left (at least 150 columns wide, so the marker shows in `/hooks`), **Helper** on the right. Every command below was exercised in the live rehearsal; the full verification version is in `hooks-cli/README.md`.

## Before the audience arrives

In the **Helper** terminal, from the repo root (`/Users/larylli/code/hook-replay`):

```sh
hooks --help >/dev/null && echo ready
trial="$(mktemp -d "${TMPDIR:-/tmp}/hooks-demo.XXXXXXXX")"; trial="$(cd "$trial" && pwd -P)"
cp -R live-demo "$trial/project" && cd "$trial/project"
export HOOK_REPLAY_HOME="$trial/cases"
cp -p .factory/hooks.json "$trial/before.json"
printf 'cd %s\n' "$PWD"
```

The copy must live outside the git checkout so Droid treats its hook as a **Project** hook, like a real customer project.

In the **Droid** terminal, paste the printed `cd …` line, then run `droid`.

---

## Scene 1: The problem

**Say:** "This customer has a hook that runs every time Droid reads a file. The read succeeds, but their hook crashes right after. They can tell support what they asked Droid, but not what Droid actually passed to the hook. That input is what we need to debug it."

**Do:**
- Helper: `cat .factory/hooks.json` (one `PostToolUse` hook, matcher `Read`, runs `python3 handler.py`).
- Droid: `/hooks` → Tab to **Effective**. Point at the one row ending in `python3 handler.py`. Close it.

## Scene 2: Pick the hook, no flags

**Say:** "The customer runs one command. No hook IDs, no case names. It finds the hook and tells them in plain words what it will capture."

**Do:**
- Helper: `hooks capture`
- Point at: "After Droid reads a file", `python3 handler.py`, `PostToolUse/Read`, and "Capture the next run of this hook? [Y/n]".
- Press **Enter**.
- Point at: the case name, "Installed on disk.", the `Marker: hr-…` line, and "Waiting for the next file read. Continue working in Droid."

(Optional, before pressing Enter: run it once and press **N** to show it exits and the file is untouched: `cmp "$trial/before.json" .factory/hooks.json`.)

## Scene 3: Confirm Droid picked it up

**Say:** "'On disk' doesn't mean Droid has loaded it yet. So we check what Droid itself says it will run."

**Do:**
- Droid: `/hooks` → **Effective**. The row now starts with `: hr-<marker>;`, matching the helper's marker, and there is only one row. Close the view.

## Scene 4: The customer keeps working

**Say:** "Now the customer just keeps working. Nothing about their session changes. Their hook still runs, still fails the same way."

**Do:**
- Helper (a new tab or after the capture finishes is fine; you can also print it beforehand): 
  ```sh
  printf 'In one Script call, await tools.Read for %s/first.txt, then immediately await tools.Read for %s/second.txt. Do not retry or call any other inner tool. Reply only PAIR_DONE.\n' "$PWD" "$PWD"
  ```
  Tip: print this during setup and keep it on your clipboard, since the Helper terminal is busy waiting.
- Droid: paste the prompt.
- Point at: two hook errors (the same TypeError, once per read) and the turn finishing with `PAIR_DONE`.
- Helper: point at the progress lines: captured, result recorded, config restored.

**Say:** "Two reads, two real hook runs, and only the first input was saved. The capture turned itself off right after."

## Scene 5: Everything is back to normal

**Say:** "The config is exactly what it was before. Same bytes, same permissions."

**Do:**
- Helper: `cmp "$trial/before.json" .factory/hooks.json && echo identical`
- Droid: `/hooks` → **Effective** shows `python3 handler.py` again, no marker.

## Scene 6: What the customer sends support

**Say:** "This is what the customer shares. Six facts, no file contents, no paths, no commands."

**Do:**
- Helper: `hooks report`
- Walk the fields: event `PostToolUse`, tool `Read`, Droid version (flagged unconfirmed, because the helper checks the installed binary, not the running session), invocations 1, exit status 1, read result type `str`.
- Optional: `hooks status` shows capture `complete` and restore `restored` as two separate facts.

## Scene 7: Reproduce the bug without Droid

**Say:** "Now the engineer side. We feed that exact captured input back into the original handler. No new Droid turn, no new file read."

**Do:** (leave Droid idle, or `/exit` it)
- Helper: `hooks replay --original; echo "exit=$?"`
- Point at: the same TypeError and `exit=1`. The bug is reproduced offline.

**Say:** "The handler expected a `content` field, but Read hands back plain text."

## Scene 8: Prove the fix on the same input

**Say:** "Here's the fix. We run it against the same captured input. Passing isn't enough. It has to produce the right value from the first file."

**Do:**
- Helper: `cat first.txt` (shows `inventory=FIRST_REPLAY_DUMMY`)
- Helper: `hooks replay -- python3 fixed.py; echo "exit=$?"`
- Point at: `DEMO: processed inventory=FIRST_REPLAY_DUMMY` and `exit=0`. It's the first read's value, not the second's.

**Say:** "Same input, fixed handler, correct answer. And the saved input is untouched, so we can replay it as many times as we want."

## Scene 9 (optional): Changing your mind

**Say:** "If the customer arms a capture and changes their mind, cancelling puts everything back and nothing is saved."

**Do:**
- Helper: `hooks delete <case-name-from-scene-2>` (clears the finished case so status is unambiguous)
- Helper: `hooks capture`, press **Enter**, then **Ctrl+C**.
- Helper: `hooks status` shows capture `cancelled`, restore `restored`. `cmp "$trial/before.json" .factory/hooks.json && echo identical`.
- Droid: `/hooks` → **Effective** shows only `python3 handler.py`.

## Close

**Say:** "One command for the customer, no changes to Droid itself, the config always goes back, and support gets a real, replayable input with only six safe facts shared."

## Teardown

```sh
# Droid terminal: /exit
hooks delete <case-name>     # for each case still listed by `hooks status`
cd / && rm -rf "$trial"
```

Keep everything under `$trial` private (captured input, audit). Share only `hooks report` output.

## If something goes wrong

- Marker not visible in Effective: widen the Droid terminal, reopen `/hooks`. If it still doesn't show, `Ctrl+C` the helper and re-arm.
- Hook errors not shown in Droid: `Ctrl+O` toggles the native hook details.
- Helper says a case is already outstanding: it shows that case instead of arming a new one. Use `hooks cancel` or `hooks status`.
- `hooks status` says `needs_recovery`: someone edited the config during capture. The edit and both snapshots are kept. Fix the file by hand, then `hooks recover`.
