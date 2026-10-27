"""MkDocs hook: the release version comes from pyproject.toml, never from a page.

`config.extra.version` is set for the templates (home.html), and `{{ version }}` in a
Markdown page is replaced with it, so a release changes one file.
"""

import re
from pathlib import Path

_PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def _version() -> str:
    m = re.search(r'^version\s*=\s*"([^"]+)"', _PYPROJECT.read_text(), re.M)
    if not m:
        raise ValueError(f"no version in {_PYPROJECT}")
    return m.group(1)


def on_config(config):
    config.extra["version"] = _version()
    return config


def on_page_markdown(markdown, page, config, files):
    return markdown.replace("{{ version }}", config.extra["version"])
