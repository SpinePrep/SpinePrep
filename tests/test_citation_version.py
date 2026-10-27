"""CITATION.cff carries the release version (GitHub's "Cite this repository" reads it).

Compared with pyproject.toml, not spineprep.__version__: that reads installed package
metadata, which is stale in an editable dev install.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _field(path, key):
    return re.search(rf'^{key}\s*[:=]\s*"?([^"\s]+)', (ROOT / path).read_text(), re.M).group(1)


def test_citation_version_matches_pyproject():
    assert _field("CITATION.cff", "version") == _field("pyproject.toml", "version")
