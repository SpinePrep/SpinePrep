"""JSON metadata of a BIDS data file, with the BIDS inheritance principle.

A sidecar applies to a data file when it sits in the file's folder or a parent folder up to the
dataset root, has the same suffix, and every entity it names (``task-motor``, ``recording-pulse``)
has the same value in the data file's name. Applicable sidecars are merged from the dataset root
down, so the one closest to the data file wins on a shared key (BIDS specification, "The
Inheritance Principle").
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

_DATA_EXT = (".tsv.gz", ".nii.gz", ".tsv", ".nii", ".json")


def _parts(name: str) -> tuple[dict[str, str], str]:
    for ext in _DATA_EXT:
        if name.endswith(ext):
            name = name[: -len(ext)]
            break
    *ents, suffix = name.split("_")
    return dict(e.split("-", 1) for e in ents if "-" in e), suffix


def dataset_root(path: Path) -> Optional[Path]:
    """The nearest parent folder holding ``dataset_description.json``."""
    for d in Path(path).absolute().parents:   # not resolve(): stay inside a symlinked view
        if (d / "dataset_description.json").exists():
            return d
    return None


def inherited_metadata(data_file: Path, root: Optional[Path] = None) -> Optional[dict]:
    """Merged metadata for ``data_file``, or None when no sidecar applies."""
    data_file = Path(data_file)
    root = Path(root) if root else dataset_root(data_file)
    ents, suffix = _parts(data_file.name)
    folders = [data_file.parent]
    if root is not None:
        d = data_file.parent
        while d != root and root in d.parents:
            d = d.parent
            folders.append(d)
    merged: Optional[dict] = None
    for folder in reversed(folders):          # root first, closest last
        found = []
        for js in sorted(folder.glob(f"*{suffix}.json")):
            j_ents, j_suffix = _parts(js.name)
            if j_suffix == suffix and all(ents.get(k) == v for k, v in j_ents.items()):
                found.append((len(j_ents), js))
        for _, js in sorted(found):              # fewer entities first, more specific last
            try:
                meta = json.loads(js.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            merged = {**(merged or {}), **meta}
    return merged
