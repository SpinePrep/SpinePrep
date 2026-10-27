"""Version strings and the output CITATION.cff as a reader of the methods text sees them."""
import copy
from pathlib import Path

from spineprep.steps.s10 import process as s10


def test_sct_git_head_reported_as_release(monkeypatch):
    monkeypatch.setattr(s10, "_detect_sct_version_raw",
                        lambda: "git-HEAD-70883e860d682629bba1730d5895c7ed1e621b61")
    monkeypatch.setenv("SCT_VERSION", "7.1")
    assert s10._detect_sct_version() == "7.1 (git 70883e8)"


def test_sct_plain_version_unchanged(monkeypatch):
    monkeypatch.setattr(s10, "_detect_sct_version_raw", lambda: "7.1")
    monkeypatch.setenv("SCT_VERSION", "7.1")
    assert s10._detect_sct_version() == "7.1"


def test_output_cff_names_doi_and_existing_bib(tmp_path: Path):
    out = tmp_path / "CITATION.cff"
    s10._build_citation_cff(out, {"pipeline_git_describe": "v26.2.0",
                                  "timestamp_utc": "2026-10-27T00:00:00"}, {})
    text = out.read_text()
    assert "doi: 10.5281/zenodo.21294696" in text
    assert "logs/CITATION.bib" in text and " references.bib" not in text
    assert "date-released" not in text


def test_methods_bundled_ants_named_not_placeholder():
    from spineprep import methods_text as mt
    pol = {k: {} for k in mt.POLICY_FILES}
    pol["S5"] = {"distortion_correction": {"prefer_mode": "topup", "fallback_mode": "syn"}}
    text, _ = mt.build_methods(pol, {"sct_version": "7.1", "fsl_version": "6.0.7.9",
                                     "ants_version": "0.0.0.0 (SCT-bundled; compiled May 16 2022)"},
                               version="26.2.0")
    assert "0.0.0.0" not in text and "ANTs (the build bundled with SCT)" in text
    assert "citation pending" not in text and "10.5281/zenodo.21294696" in text
