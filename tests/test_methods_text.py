"""The per-run methods text (spineprep.methods_text) follows the policy the run used.

Golden file: tests/golden/methods_cospi.md. After an intended wording change, regenerate it
with ``SPINEPREP_UPDATE_GOLDEN=1 .venv/bin/python -m pytest tests/test_methods_text.py``
and read the diff before committing.
"""
import copy
import os
import re
from pathlib import Path

import pytest

from spineprep import methods_text as mt

ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "policy"
GOLDEN = Path(__file__).parent / "golden" / "methods_cospi.md"
RECIPE = {"sct_version": "7.1", "fsl_version": "6.0.7.13", "mrtrix_version": "3.0.4",
          "ants_version": "2.5.0"}


def _policies(monkeypatch, preset=None):
    if preset:
        monkeypatch.setenv("SPINEPREP_PRESET", preset)
    else:
        monkeypatch.delenv("SPINEPREP_PRESET", raising=False)
    return mt.load_policies(POLICY)


def _render(pol, **kw):
    kw.setdefault("version", "0.0.0-test")
    return mt.build_methods(pol, RECIPE, **kw)


def test_cospi_golden(monkeypatch):
    md, _ = _render(_policies(monkeypatch, "cospi"), preset="cospi")
    if os.environ.get("SPINEPREP_UPDATE_GOLDEN"):
        GOLDEN.write_text(md, encoding="utf-8")
    assert md == GOLDEN.read_text(encoding="utf-8")


def test_preset_changes_the_text(monkeypatch):
    default, _ = _render(_policies(monkeypatch))
    cospi, _ = _render(_policies(monkeypatch, "cospi"), preset="cospi")
    assert "No spatial smoothing was applied." in default
    assert "MP-PCA" not in default and "MRtrix3" not in default
    assert "FSL topup" in default
    assert "standard deviation 1, 1 and 5 mm" in cospi
    assert "MP-PCA" in cospi and "MRtrix3 3.0.4" in cospi
    assert "Neither slice-timing nor susceptibility distortion correction" in cospi
    assert "topup" not in cospi


def test_smoothing_toggle_and_sigma(monkeypatch):
    pol = _policies(monkeypatch)
    on = copy.deepcopy(pol)
    on["S9"]["smoothing"]["enabled"] = True
    md, keys = _render(on, sigma_override=[2.0, 2.0, 8.0])
    assert "standard deviation 2, 2 and 8 mm" in md
    off, _ = _render(pol)
    assert "No spatial smoothing" in off and "sct_smooth_spinalcord" not in off


def test_mppca_toggle_cites_veraart_only_when_on(monkeypatch):
    pol = _policies(monkeypatch)
    _, keys_off = _render(pol)
    on = copy.deepcopy(pol)
    on["S2B"]["enabled"] = True
    _, keys_on = _render(on)
    assert "veraart2016" not in keys_off and "tournier2019" not in keys_off
    assert {"veraart2016", "tournier2019"} <= set(keys_on)


def test_fd_threshold_appears_only_when_set_and_cites_power(monkeypatch):
    pol = _policies(monkeypatch)
    md, _ = _render(pol)
    assert "FD was not used to flag volumes." in md
    on = copy.deepcopy(pol)
    on["S8"]["motion"]["fd_outlier_threshold_mm"] = 0.5
    md_on, _ = _render(on)
    assert "FD exceeded 0.5 mm (the brain threshold of Power et al." in md_on
    assert "Kaptan" not in md_on.split("## References")[0]


def test_off_families_drop_out(monkeypatch):
    pol = copy.deepcopy(_policies(monkeypatch))
    pol["S8"]["retroicor"]["enabled"] = False
    pol["S8"]["csf_slicewise"]["enabled"] = False
    pol["S8"]["spinalcompcor"]["enabled"] = True
    md, keys = _render(pol)
    assert "RETROICOR" not in md and "glover2000" not in keys and "birn2006" not in keys
    assert "aCompCor" not in md
    assert "SpinalCompCor" in md and "hemmerling2026" in keys


def test_syn_fallback_names_ants(monkeypatch):
    pol = copy.deepcopy(_policies(monkeypatch))
    pol["S5"]["distortion_correction"]["fallback_mode"] = "syn"
    md, keys = _render(pol)
    assert "ANTs 2.5.0" in md and "avants2008" in keys


@pytest.mark.parametrize("preset", [None, "cospi"])
def test_reference_list_is_exactly_the_cited_set(monkeypatch, preset):
    md, keys = _render(_policies(monkeypatch, preset), preset=preset)
    body, refs = md.split("## References")
    cited = set()
    for group in re.findall(r"\[(\d+(?:, \d+)*)\]", body):
        cited |= {int(x) for x in group.split(", ")}
    listed = [int(n) for n in re.findall(r"^(\d+)\. ", refs, flags=re.M)]
    assert listed == list(range(1, len(keys) + 1))
    assert cited == set(listed)
    assert "[@" not in md


def test_every_reference_has_a_doi_and_a_supporting_passage():
    refs = mt.load_references()
    assert refs
    for key, r in refs.items():
        assert str(r.get("doi", "")).startswith("10."), key
        assert r.get("formatted") and r.get("supports"), key


def test_fd_threshold_is_never_attributed_to_kaptan():
    refs = mt.load_references()
    assert "kaptan2023" not in refs
    assert "brain" in refs["power2012"]["supports"]


def test_cc0_note_heads_the_text(monkeypatch):
    md, _ = _render(_policies(monkeypatch))
    assert md.startswith("# Methods\n\n> ") and "CC0" in md.split("##")[0]


def test_references_yaml_ships_in_the_package():
    assert mt.REFERENCES_PATH.exists()
    assert mt.REFERENCES_PATH.parent.parent == Path(mt.__file__).parent


def test_s10_writes_methods_md_and_matching_bib(tmp_path, monkeypatch):
    from spineprep.steps.s10.process import _build_methods_manifest
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("SPINEPREP_PRESET", "cospi")
    chain_qc = {"S9": {"ds": {"runs": [{"status": "PASS", "sigma_mm": [1.5, 1.5, 4.0]}]}}}
    md = _build_methods_manifest(
        tmp_path, {"policy_preset": "cospi"}, {}, tmp_path / "logs" / "CITATION.md",
        tmp_path / "logs" / "CITATION.tex", tmp_path / "logs" / "CITATION.html",
        chain_qc=chain_qc, out_methods=tmp_path / "methods.md",
        out_bib=tmp_path / "logs" / "CITATION.bib")
    assert (tmp_path / "methods.md").read_text() == md
    assert (tmp_path / "logs" / "CITATION.md").read_text() == md
    # the sigma S9 recorded wins over the policy default
    assert "standard deviation 1.5, 1.5 and 4 mm" in md
    n_refs = len(re.findall(r"^\d+\. ", md.split("## References")[1], flags=re.M))
    bib = (tmp_path / "logs" / "CITATION.bib").read_text()
    assert bib.count("@article{") == n_refs


def test_retroicor_sentence_states_the_short_run_rule(monkeypatch):
    from spineprep.steps.s8.process import RETROICOR_MIN_VOLUMES_FOR_INTERACTIONS as n
    md, _ = _render(_policies(monkeypatch, "cospi"), preset="cospi")
    assert f"interaction terms of order 2 (omitted for runs with fewer than {n} volumes)" in md
    pol = copy.deepcopy(_policies(monkeypatch))
    pol["S8"]["retroicor"]["interaction_order"] = 0
    md0, _ = _render(pol)
    assert "interaction" not in md0
