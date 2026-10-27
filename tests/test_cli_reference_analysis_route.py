"""`spineprep reference-analysis` reaches its own subcommand (up to 26.1.0 it fell through to
the BIDS-App parser, which treated the word as a BIDS directory)."""
import pytest

from spineprep.cli import main


def test_reference_analysis_help_is_its_own(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["reference-analysis", "--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    assert "reference-analysis" in out
    assert "participant" not in out.split("\n")[0]


def test_reference_analysis_runs_past_argument_handling(tmp_path, capsys):
    # an empty output folder: the command must reach the analysis and report SKIP, not crash
    (tmp_path / "derivatives" / "spineprep").mkdir(parents=True)
    rc = main(["reference-analysis", str(tmp_path), "--subject", "01",
               "--run-id", "sub-01_task-x_run-01"])
    assert rc == 0
    assert '"SKIP"' in capsys.readouterr().out


def test_finds_inputs_under_dataset_level(tmp_path):
    from spineprep.reference_analysis import _find_func_dir
    deriv = tmp_path / "derivatives" / "spineprep"
    func = deriv / "bidsapp_bids" / "sub-01" / "func"
    func.mkdir(parents=True)
    (deriv / "sub-01" / "func").mkdir(parents=True)          # S3-S6 flat folder, no BOLD here
    (func / "sub-01_task-x_run-01_desc-preproc_bold.nii.gz").write_bytes(b"")
    assert _find_func_dir(deriv, "sub-01", None, "sub-01_task-x_run-01") == func
