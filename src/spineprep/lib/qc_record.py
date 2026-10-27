"""Merge a step's per-run QC entries into the record already on disk.

A step's QC record (``logs/<step>/<dataset>/qc.json``, the legacy
``logs/<step>_qc.json`` and ``runs.jsonl``) is shared by every invocation that
writes into the same output folder: one ``participant`` invocation per subject,
or several over disjoint subject sets (``--participant-label`` /
``SPINEPREP_ONLY_SUBJECTS``), sometimes at the same time. Writing only this
invocation's runs threw away every other invocation's runs, so the group level
(S10) and the downstream steps that look runs up in an upstream record saw only
the last invocation.

Every writer therefore goes through :func:`write_merged`: under an exclusive
lock it reads the record's runs, replaces the entries of the runs this
invocation processed (same run key) and keeps the others, rebuilds the summary
from the merged runs, and replaces the file atomically, so a concurrent reader
never sees a partial file and a concurrent writer never loses entries.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import tempfile
from pathlib import Path
from typing import Callable, Iterator, Optional


def run_key(entry: dict) -> Optional[tuple]:
    """Identity of a run entry within one dataset's record: its run id.

    Run ids are BIDS file stems (``sub-01_task-rest_bold``) or, for S2, the
    subject/session pair, so they are unique within a dataset without the
    subject and session fields, which some entries (worker errors) lack. Entries
    without a run id fall back to their source path; an entry with neither has
    no identity and is always kept.
    """
    if entry.get("run_id") not in (None, ""):
        return ("run", str(entry["run_id"]))
    src = entry.get("source_path") or entry.get("path")
    if src:
        return ("path", str(src))
    return None


def merge_runs(old: list[dict], new: list[dict]) -> list[dict]:
    """Old entries not re-processed by ``new``, followed by ``new``."""
    replaced = {k for k in (run_key(r) for r in new) if k is not None}
    kept = [r for r in old if run_key(r) is None or run_key(r) not in replaced]
    return kept + list(new)


@contextlib.contextmanager
def locked(path: Path) -> Iterator[None]:
    """Exclusive cross-process lock for ``path`` (a sibling ``.<name>.lock``)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.parent / f".{path.name}.lock", "a") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def atomic_write_text(path: Path, text: str) -> None:
    """Write ``text`` to a temporary file beside ``path``, then rename it over."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        umask = os.umask(0)
        os.umask(umask)
        os.chmod(tmp, 0o666 & ~umask)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        raise


def _read_record_runs(path: Path) -> list[dict]:
    try:
        runs = json.loads(path.read_text(encoding="utf-8")).get("runs")
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []


def _read_jsonl(path: Path) -> list[dict]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict):
            out.append(rec)
    return out


def write_merged(
    path: Path,
    runs: list[dict],
    build: Callable[[list[dict]], dict],
    dumps: Callable[[dict], str] = lambda rec: json.dumps(rec, indent=2, default=str),
) -> dict:
    """Merge ``runs`` into the record at ``path`` and write it; return the record.

    ``build(merged_runs)`` returns the whole record (summary counts and status
    computed from the merged runs, ``runs`` set to them).
    """
    path = Path(path)
    with locked(path):
        record = build(merge_runs(_read_record_runs(path), runs))
        atomic_write_text(path, dumps(record))
    return record


def write_merged_jsonl(
    path: Path,
    runs: list[dict],
    dumps: Callable[[dict], str] = lambda rec: json.dumps(rec, default=str),
) -> list[dict]:
    """Merge ``runs`` into the JSON-lines run log at ``path``; return the merged runs."""
    path = Path(path)
    with locked(path):
        merged = merge_runs(_read_jsonl(path), runs)
        atomic_write_text(path, "".join(dumps(r) + "\n" for r in merged))
    return merged


def summarise_status(runs: list[dict]) -> tuple[str, Optional[str]]:
    """Step status from per-run verdicts (the rule S5-S9 share).

    PASS when every run passed, WARN when some warned or failed but at least
    one survived, FAIL when none survived or there were no runs.
    """
    n_pass = sum(1 for r in runs if r.get("status") == "PASS")
    n_warn = sum(1 for r in runs if r.get("status") == "WARN")
    n_fail = sum(1 for r in runs if r.get("status") == "FAIL")
    if runs and n_pass + n_warn == len(runs) and n_fail == 0:
        return ("PASS", None) if n_warn == 0 else (
            "WARN", f"{n_warn} runs WARN out of {len(runs)}")
    if n_pass + n_warn > 0:
        return "WARN", f"{n_fail} failed, {n_warn} warned out of {len(runs)} runs"
    return "FAIL", (f"all {len(runs)} runs failed" if runs else "no runs processed")


def write_step_record(
    qc_path: Path, dataset_key: str, step_code: str, results: list[dict],
) -> tuple[str, Optional[str]]:
    """Merge-write the S5-S9 record; return the status of THIS invocation's runs."""
    def build(merged: list[dict]) -> dict:
        status, msg = summarise_status(merged)
        return {"dataset_key": dataset_key, "step_code": step_code,
                "status": status, "failure_message": msg, "runs": merged}

    write_merged(qc_path, results, build)
    return summarise_status(results)
