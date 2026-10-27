"""The S1 run log keeps earlier invocations' subjects; the inventory stays this invocation's work list."""
import json
from pathlib import Path

from spineprep.steps.s1.orchestrate import run_S1_input_verify


def _bids(root: Path, subs):
    root.mkdir(parents=True, exist_ok=True)
    (root / "dataset_description.json").write_text('{"Name": "x", "BIDSVersion": "1.9.0"}')
    for s in subs:
        a = root / f"sub-{s}" / "anat"
        a.mkdir(parents=True)
        (a / f"sub-{s}_T2w.nii.gz").write_bytes(b"")


def test_run_log_accumulates_across_invocations(tmp_path):
    out = tmp_path / "out"
    _bids(tmp_path / "v1", ["01"])
    run_S1_input_verify(None, None, tmp_path / "v1", out)
    _bids(tmp_path / "v2", ["02"])
    run_S1_input_verify(None, None, tmp_path / "v2", out)
    logs = out / "logs" / "S1_input_verify" / "ad_hoc"
    subs = {json.loads(l)["subject"] for l in (logs / "runs.jsonl").read_text().splitlines()}
    assert subs == {"01", "02"}
    qc = json.loads((logs / "qc.json").read_text())
    assert qc["subjects"] == ["02"] and qc["subjects_all_invocations"] == ["01", "02"]
    inv = json.loads((out / "work" / "S1_input_verify" / "ad_hoc" / "bids_inventory.json").read_text())
    assert {r["subject"] for r in inv["runs"]} == {"02"}
