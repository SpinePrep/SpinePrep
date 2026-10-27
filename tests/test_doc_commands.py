"""Every shell block marked `<!-- doc-command -->` in the docs is checked against the code.

Static checks, no container: SpinePrep arguments after the image parse with the BIDS-App
parser; `-e SPINEPREP_*` variables are read somewhere in src/; `docker build` names a file
that exists and only build args the Dockerfile declares; `git checkout v<version>` and image
tags use the release version. A command the test cannot classify fails, so a new kind of
command gets a check before it reaches the docs.
"""
from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest

from spineprep.bids_app import build_parser

ROOT = Path(__file__).resolve().parents[1]
VERSION = re.search(r'^version\s*=\s*"([^"]+)"', (ROOT / "pyproject.toml").read_text(), re.M).group(1)
SRC_TEXT = "\n".join(p.read_text(errors="replace") for p in (ROOT / "src").rglob("*.py"))
DOCKER_ARGS = set(re.findall(r"^ARG\s+(\w+)", (ROOT / "Dockerfile.spineprep").read_text(), re.M))
OTHER_OK = re.compile(r"^(cd|mkdir|ls|cat|open|xdg-open|git clone|pip install|python -m pip|"
                      r"poetry|openneuro-py|datalad|head|du|find|\.venv/bin/|pytest|mkdocs)\b")


def _blocks():
    for page in [ROOT / "README.md", *sorted((ROOT / "docs").rglob("*.md"))]:
        text = page.read_text()
        for m in re.finditer(r"<!-- doc-command -->\s*```(?:bash|sh|console)?\n(.*?)```", text, re.S):
            body = m.group(1).replace("{{ version }}", VERSION).replace("\\\n", " ")
            for line in body.splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    yield f"{page.relative_to(ROOT)}: {line}", line


CASES = list(_blocks())


def test_some_commands_are_marked():
    assert len(CASES) >= 10, "doc-command markers missing from the docs"


@pytest.mark.parametrize("where,line", CASES, ids=[c[0][:90] for c in CASES])
def test_doc_command(where, line):
    tok = shlex.split(line.lstrip("$ "))
    if tok[:2] == ["docker", "run"] or tok[:2] == ["apptainer", "run"]:
        image_i = next(i for i, t in enumerate(tok) if t.startswith("spineprep:") or t.endswith(".sif"))
        image = tok[image_i]
        assert VERSION in image, f"{where}: image tag is not {VERSION}"
        for i, t in enumerate(tok[:image_i]):
            if t == "-e" and tok[i + 1].startswith("SPINEPREP_"):
                var = tok[i + 1].split("=")[0]
                assert var in SRC_TEXT, f"{where}: {var} is not read anywhere in src/"
        args = tok[image_i + 1:]
        if args == ["--version"]:
            return
        build_parser().parse_args(args)          # exits (SystemExit) on a bad argument
    elif tok[:2] == ["docker", "build"]:
        f = tok[tok.index("-f") + 1]
        assert (ROOT / f).exists(), f"{where}: {f} does not exist"
        for i, t in enumerate(tok):
            if t == "--build-arg":
                assert tok[i + 1].split("=")[0] in DOCKER_ARGS, f"{where}: unknown build arg"
        tag = tok[tok.index("-t") + 1]
        assert tag.endswith(VERSION), f"{where}: tag is not {VERSION}"
    elif tok[:2] == ["git", "checkout"]:
        assert tok[2] == f"v{VERSION}", f"{where}: checkout is not v{VERSION}"
    elif tok[:2] == ["apptainer", "build"]:
        assert VERSION in tok[2] and tok[3].endswith(f"spineprep:{VERSION}"), where
    elif tok[0] == "spineprep" or tok[:3] == ["python", "-m", "spineprep"]:
        args = tok[1:] if tok[0] == "spineprep" else tok[3:]
        if args and args[0] in ("run", "check", "reference-analysis"):
            from spineprep.cli import build_parser as dev_parser
            dev_parser().parse_args(args)
        elif args != ["--version"]:
            build_parser().parse_args(args)
    else:
        assert OTHER_OK.match(" ".join(tok)), f"{where}: no check for this command; add one"
