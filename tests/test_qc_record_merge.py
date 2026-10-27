"""QC records survive several participant invocations into one output folder.

Each invocation used to rewrite a step's qc.json with only its own runs, so the
group level (S10) and downstream readers saw only the last invocation's runs.
"""
import json
import multiprocessing
from pathlib import Path

import pytest

from spineprep.lib import qc_record
from spineprep.lib.qc_record import merge_runs, write_merged, write_step_record
from spineprep.lib.run import only_subjects, scope_to_subjects
from spineprep.steps.s2b import orchestrate as s2b

DS = "bidsapp_test"


def _run(sub, rid, status="PASS"):
    return {"subject": f"sub-{sub}", "session": None,
            "run_id": f"sub-{sub}_task-rest_{rid}", "status": status}


def test_merge_keeps_other_runs_and_replaces_reprocessed():
    old = [_run("01", "run-1"), _run("01", "run-2", "FAIL")]
    new = [_run("01", "run-2", "PASS"), _run("02", "run-1")]
    merged = merge_runs(old, new)
    assert [r["run_id"] for r in merged] == [
        "sub-01_task-rest_run-1", "sub-01_task-rest_run-2", "sub-02_task-rest_run-1"]
    assert merged[1]["status"] == "PASS"


def test_step_record_merges_across_invocations_and_recounts(tmp_path):
    qc = tmp_path / "logs" / "S6_func_to_anat_registration" / DS / "qc.json"
    write_step_record(qc, DS, "S6_func_to_anat_registration", [_run("01", "run-1", "FAIL")])
    status, _ = write_step_record(qc, DS, "S6_func_to_anat_registration",
                                  [_run("02", "run-1")])
    rec = json.loads(qc.read_text())
    assert status == "PASS"  # this invocation's verdict
    assert {r["subject"] for r in rec["runs"]} == {"sub-01", "sub-02"}
    assert rec["status"] == "WARN"  # recomputed from both invocations
    assert rec["failure_message"] == "1 failed, 0 warned out of 2 runs"

    # Re-running sub-01 replaces its entry instead of adding a second one.
    write_step_record(qc, DS, "S6_func_to_anat_registration", [_run("01", "run-1")])
    rec = json.loads(qc.read_text())
    assert len(rec["runs"]) == 2 and rec["status"] == "PASS"
    assert not list(qc.parent.glob("*.tmp"))


def test_unreadable_record_is_replaced(tmp_path):
    qc = tmp_path / "qc.json"
    qc.write_text("{truncated")
    rec = write_merged(qc, [_run("01", "run-1")], lambda rs: {"runs": rs})
    assert rec == json.loads(qc.read_text())


# --- the real S2B writer -----------------------------------------------------


def _s2b_invocation(out: Path, inv_base: Path, sub: str, monkeypatch=None) -> None:
    """One S2B participant invocation over subject ``sub`` (processing stubbed)."""
    inv = inv_base / "work" / "S1_input_verify" / DS / "bids_inventory.json"
    inv.parent.mkdir(parents=True, exist_ok=True)
    inv.write_text(json.dumps({"dataset_key": DS, "bids_root": str(inv_base), "files": [
        {"path": f"sub-{sub}/func/sub-{sub}_task-rest_run-{i}_bold.nii.gz",
         "subject": sub, "session": None} for i in (1, 2)]}))
    patch = monkeypatch.setattr if monkeypatch else (lambda o, n, v: setattr(o, n, v))
    patch(s2b, "_load_policy", lambda: {"enabled": True})
    patch(s2b, "_process_run", lambda bold, rid, sub_, ses, *a: {
        "subject": sub_, "session": ses, "run_id": rid, "status": "PASS"})
    res = s2b.run_S2B_func_denoise(dataset_key=DS, out=str(out), s1_base=inv_base)
    assert res.status == "PASS"


def _s2b_record(out: Path) -> dict:
    return json.loads((out / "logs" / "S2B_func_denoise" / DS / "qc.json").read_text())


def test_s2b_two_participant_invocations_keep_both(tmp_path, monkeypatch):
    out = tmp_path / "out"
    _s2b_invocation(out, tmp_path / "a", "01", monkeypatch)
    _s2b_invocation(out, tmp_path / "b", "02", monkeypatch)
    rec = _s2b_record(out)
    assert sorted(r["subject"] for r in rec["runs"]) == ["01", "01", "02", "02"]
    assert rec["counts"] == {"total": 4, "pass": 4, "warn": 0, "fail": 0}

    _s2b_invocation(out, tmp_path / "a", "01", monkeypatch)  # re-run sub-01
    assert _s2b_record(out)["counts"]["total"] == 4


def _worker(out: str, inv_base: str, sub: str, n: int) -> None:
    for _ in range(n):
        _s2b_invocation(Path(out), Path(inv_base), sub)


def test_concurrent_writers_lose_nothing(tmp_path):
    """Two processes writing the same record at once (P1 ran two subjects at a time)."""
    out = tmp_path / "out"
    ctx = multiprocessing.get_context("fork")
    procs = [ctx.Process(target=_worker, args=(str(out), str(tmp_path / s), s, 25))
             for s in ("01", "02")]
    for p in procs:
        p.start()
    for p in procs:
        p.join(60)
        assert p.exitcode == 0
    rec = _s2b_record(out)
    assert sorted(r["subject"] for r in rec["runs"]) == ["01", "01", "02", "02"]
    assert rec["counts"]["total"] == 4


# --- each participant invocation processes only its own subjects -------------


def test_participant_label_scopes_upstream_runs(monkeypatch):
    monkeypatch.delenv("SPINEPREP_ONLY_SUBJECTS", raising=False)
    record = [_run("01", "run-1"), _run("02", "run-1")]
    restore = scope_to_subjects(["02"])
    assert [r["subject"] for r in only_subjects(record)] == ["sub-02"]
    restore()
    assert len(only_subjects(record)) == 2


def test_explicit_only_subjects_is_not_overridden(monkeypatch):
    monkeypatch.setenv("SPINEPREP_ONLY_SUBJECTS", "01")
    restore = scope_to_subjects(["02"])
    assert [r["subject"] for r in only_subjects([_run("01", "a"), _run("02", "a")])] == ["sub-01"]
    restore()


def _upstream(out: Path, step: str) -> None:
    qc = out / "logs" / step / DS / "qc.json"
    qc.parent.mkdir(parents=True)
    qc.write_text(json.dumps({"runs": [_run("01", "run-1"), _run("02", "run-1")]}))


def test_s4_processes_only_this_invocations_subjects(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from spineprep.steps.s4 import orchestrate as s4

    out = tmp_path / "out"
    _upstream(out, "S3_func_init_and_crop")
    for sub in ("01", "02"):
        d = out / "runs" / "S3_func_init_and_crop" / f"sub-{sub}_task-rest_run-1"
        d.mkdir(parents=True)
        (d / "funccrop_bold.nii.gz").touch()
    seen = []
    monkeypatch.setattr(s4, "ProcessPoolExecutor", ThreadPoolExecutor)
    monkeypatch.setattr(s4, "run_S4_func_motion_correction", lambda s3_run_dir, **kw: (
        seen.append(s3_run_dir.name) or {**_run("02", "run-1"), "dataset_key": DS}))
    monkeypatch.setattr(s4, "generate_dashboard_safe", lambda *a, **k: None, raising=False)
    monkeypatch.setenv("SPINEPREP_ONLY_SUBJECTS", "02")
    s4.run_S4(dataset_key=DS, out=str(out))
    assert seen == ["sub-02_task-rest_run-1"]


def test_s5_processes_only_this_invocations_subjects(tmp_path, monkeypatch):
    from spineprep.steps.s5 import orchestrate as s5

    out = tmp_path / "out"
    _upstream(out, "S4_func_motion_correction")
    monkeypatch.setenv("SPINEPREP_ONLY_SUBJECTS", "02")
    s5.run_S5(dataset_key=DS, out=str(out))  # no mocoref on disk: each run FAILs
    rec = json.loads((out / "logs" / "S5_func_distortion_correction" / DS
                      / "qc.json").read_text())
    assert [r["subject"] for r in rec["runs"]] == ["sub-02"]
