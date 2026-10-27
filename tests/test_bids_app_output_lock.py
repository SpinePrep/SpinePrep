"""One SpinePrep run per output folder; an unwritable output folder is a clear error, not a traceback."""
import fcntl
import os
from pathlib import Path

import pytest

from spineprep.bids_app import run_bids_app


def _bids(tmp_path: Path) -> Path:
    b = tmp_path / "bids"
    b.mkdir()
    (b / "dataset_description.json").write_text('{"Name": "x", "BIDSVersion": "1.9.0"}')
    return b


def test_second_run_into_same_folder_is_refused(tmp_path, capsys):
    out = tmp_path / "out"
    out.mkdir()
    with open(out / ".spineprep.lock", "a") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        rc = run_bids_app(_bids(tmp_path), out, "group")
    assert rc == 2
    assert "another SpinePrep run is using" in capsys.readouterr().out


@pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")
def test_unwritable_output_folder_is_reported(tmp_path, capsys):
    out = tmp_path / "out"
    out.mkdir()
    out.chmod(0o555)
    try:
        rc = run_bids_app(_bids(tmp_path), out, "group")
    finally:
        out.chmod(0o755)
    assert rc == 2
    assert "create it yourself before the run" in capsys.readouterr().out
