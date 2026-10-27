"""Physio metadata follows the BIDS inheritance principle (sidecar at the dataset root or subject level)."""
import gzip
import json
from pathlib import Path

from spineprep.lib.bids_sidecar import inherited_metadata
from spineprep.steps.s8.orchestrate import _find_physio
from spineprep.steps.s1.validate import _validate_physio_metadata


def _ds(tmp_path: Path) -> Path:
    root = tmp_path / "bids"
    func = root / "sub-01" / "func"
    func.mkdir(parents=True)
    (root / "dataset_description.json").write_text('{"Name": "x", "BIDSVersion": "1.9.0"}')
    with gzip.open(func / "sub-01_task-motor_recording-pulse_physio.tsv.gz", "wt") as f:
        f.write("1\n2\n")
    return root


def test_root_level_sidecar_applies(tmp_path):
    root = _ds(tmp_path)
    (root / "task-motor_recording-pulse_physio.json").write_text(
        json.dumps({"SamplingFrequency": 400, "Columns": ["cardiac"], "StartTime": -1}))
    (root / "task-motor_recording-resp_physio.json").write_text(json.dumps({"SamplingFrequency": 50}))
    (root / "task-rest_physio.json").write_text(json.dumps({"SamplingFrequency": 1}))
    tsv = root / "sub-01/func/sub-01_task-motor_recording-pulse_physio.tsv.gz"
    assert inherited_metadata(tsv, root) == {"SamplingFrequency": 400, "Columns": ["cardiac"], "StartTime": -1}
    pairs = _find_physio(root, "01", None, "sub-01_task-motor")
    assert len(pairs) == 1 and pairs[0][1]["SamplingFrequency"] == 400
    assert _validate_physio_metadata(tsv) == []


def test_closer_sidecar_wins(tmp_path):
    root = _ds(tmp_path)
    (root / "task-motor_recording-pulse_physio.json").write_text(
        json.dumps({"SamplingFrequency": 400, "StartTime": 0}))
    (root / "sub-01/func/sub-01_task-motor_recording-pulse_physio.json").write_text(
        json.dumps({"StartTime": -2}))
    tsv = root / "sub-01/func/sub-01_task-motor_recording-pulse_physio.tsv.gz"
    assert inherited_metadata(tsv, root) == {"SamplingFrequency": 400, "StartTime": -2}


def test_no_sidecar_is_none(tmp_path):
    root = _ds(tmp_path)
    tsv = root / "sub-01/func/sub-01_task-motor_recording-pulse_physio.tsv.gz"
    assert inherited_metadata(tsv, root) is None
    assert _find_physio(root, "01", None, "sub-01_task-motor") == []
