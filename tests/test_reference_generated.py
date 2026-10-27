"""The reference pages in docs/reference/ are generated from the code and must match it."""

import importlib.util
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _generator():
    spec = importlib.util.spec_from_file_location("gen_reference", REPO / "scripts" / "gen_reference.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_reference_pages_match_code(tmp_path, monkeypatch):
    gen = _generator()
    monkeypatch.delenv("SPINEPREP_PRESET", raising=False)
    monkeypatch.setenv("COLUMNS", gen.COLUMNS)
    stale = []
    for page in gen.generate(tmp_path):
        committed = REPO / "docs" / "reference" / page.name
        if not committed.exists() or committed.read_bytes() != page.read_bytes():
            stale.append(page.name)
    assert not stale, (
        f"docs/reference/{', '.join(stale)} out of date with the code; rerun "
        "`PYTHONPATH=src python scripts/gen_reference.py` and commit the result")
