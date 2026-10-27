"""The subject report shows the S2 anatomical figures, which are named without run entities."""
from pathlib import Path

from spineprep.steps.s10.reports import build_subject_report


def test_anat_section_finds_entityless_s2_figures(tmp_path: Path):
    deriv = tmp_path / "derivatives" / "spineprep"
    figs = deriv / "ds" / "sub-01" / "figures"
    figs.mkdir(parents=True)
    (figs / "sub-01_desc-S2_cordmask_montage.png").write_bytes(b"png")
    (figs / "sub-01_desc-S2_pam50_reg_overlay.png").write_bytes(b"png")
    records = [{"dataset_key": "ds", "subject": "01", "run_id": "sub-01_task-a_bold",
                "step": "S4", "status": "PASS", "metrics": {}}]
    out = build_subject_report(tmp_path, deriv, "ds", "01", records, {}, {})
    html = out.read_text()
    assert "Anatomical reference (S2)" in html
    assert "figures/sub-01_desc-S2_cordmask_montage.png" in html
    assert "figures/sub-01_desc-S2_pam50_reg_overlay.png" in html


def test_confound_family_rows_sum_to_total(tmp_path: Path):
    deriv = tmp_path / "derivatives" / "spineprep"
    m = {"n_columns_total": 169, "n_columns_motion": 5, "n_columns_csf": 130,
         "n_columns_retroicor": 18, "n_columns_cosine": 6, "n_columns_spinalcompcor": 0,
         "n_columns_outliers": 8}
    records = [{"dataset_key": "ds", "subject": "01", "run_id": "sub-01_task-a_bold",
                "step": "S8", "status": "PASS", "metrics": m}]
    html = build_subject_report(tmp_path, deriv, "ds", "01", records, {}, {}).read_text()
    assert "Other (DVARS, reference RMS)</td><td class='num'>2<" in html


def test_group_table_rounds_fd_and_tsnr(tmp_path: Path):
    from spineprep.steps.s10.reports import build_group_report
    deriv = tmp_path / "derivatives" / "spineprep"
    deriv.mkdir(parents=True)
    records = [{"dataset_key": "ds", "subject": "01", "run_id": "sub-01_task-a_bold",
                "step": "S4", "status": "PASS", "metrics": {}}]
    rows = [{"participant_id": "sub-01", "dataset_key": "ds", "n_runs": 1, "n_passed": 1, "n_warn": 0, "n_failed": 0,
             "mean_fd_mm": 0.123456789012345, "median_in_cord_tsnr": 17.98765432109876,
             "recommendation": "include"}]
    html = build_group_report(tmp_path, deriv, "ds", records, {}, {}, rows, {}).read_text()
    assert ">0.123<" in html and ">18.0<" in html
    assert "0.123456789" not in html
