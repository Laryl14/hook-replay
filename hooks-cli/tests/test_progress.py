import pytest

import hooks_replay as hr


@pytest.mark.parametrize("saw_pending_result", [False, True])
@pytest.mark.parametrize("restore", ["restored", "needs_recovery"])
def test_capture_prints_each_outcome_once_in_order(
    tmp_path, monkeypatch, capsys, saw_pending_result, restore,
):
    case = tmp_path / "case-123456abcdef"
    pending = [{"capture": "input_saved", "restore": restore}] if saw_pending_result else []
    states = iter([*pending, {"capture": "complete", "restore": restore}])
    monkeypatch.setattr(hr, "read_manifest", lambda case: next(states))
    monkeypatch.setattr(hr, "recover_case", lambda case, manifest: None)
    monkeypatch.setattr(hr.time, "sleep", lambda seconds: None)

    assert hr.await_capture(tmp_path, case) == (restore == "needs_recovery")

    saved = "Saved input from one hook run."
    lines = [saved + " Waiting for the hook result." if saw_pending_result else saved]
    if restore == "restored":
        lines.append("Original project hook configuration restored on disk.")
    else:
        lines += [
            "Could not restore the original project hook configuration automatically.",
            "Review the project hook configuration, then run `hooks recover case-123456abcdef`.",
        ]
    lines.append("Capture complete. Ready to report or replay.")
    output = capsys.readouterr()
    assert output.out.splitlines() == lines
    assert output.err == ""
