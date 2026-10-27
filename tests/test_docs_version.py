"""The release version shown to users is the one in pyproject.toml.

The site fills `{{ version }}` from pyproject.toml (docs/overrides/hooks.py); README.md cannot be
generated, so it is checked here. Until 2026-10-27 the front page, banner, README BibTeX and cite
page still said 26.0.0 a release later.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
TAG = re.compile(r"spineprep:(\d+\.\d+\.\d+)|version\s*=\s*\{(\d+\.\d+\.\d+)\}")


def _stale(text):
    return sorted({a or b for a, b in TAG.findall(text)} - {VERSION})


def test_readme_names_the_current_version():
    text = (ROOT / "README.md").read_text()
    assert VERSION in text
    assert not _stale(text), f"README.md names {_stale(text)}, pyproject.toml says {VERSION}"


def test_site_pages_do_not_hard_code_a_version():
    pages = list((ROOT / "docs").rglob("*.md")) + list((ROOT / "docs" / "overrides").rglob("*.html"))
    bad = [f"{p.relative_to(ROOT)}: {v}" for p in pages for v in
           ({a or b for a, b in TAG.findall(p.read_text())})]
    assert not bad, f"write {{{{ version }}}} instead of a literal version: {bad}"


def test_check_catches_a_stale_version():
    assert _stale("docker run spineprep:1.0.0 /bids /out participant") == ["1.0.0"]
    assert _stale(f"version = {{{VERSION}}}") == []
