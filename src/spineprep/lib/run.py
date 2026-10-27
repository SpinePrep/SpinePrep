"""Shared subprocess execution for external tools (SCT, FSL, ANTs)."""

from __future__ import annotations

import contextlib
import fcntl
import os
import subprocess
import time


@contextlib.contextmanager
def _gpu_slot():
    """Cross-process cap on concurrent GPU (``sct_deepseg``) calls.

    A shared/limited GPU (e.g. one partly used by other users' workloads) can
    only host a few nnU-Net models at once, but the pipeline may run many CPU
    workers in parallel. This gates GPU calls to ``SPINEPREP_GPU_SLOTS`` at a
    time across ALL processes via ``flock`` on N slot files, so wide CPU
    parallelism never OOMs the GPU. A crashed holder frees its slot
    automatically (fd closes on process death). No-op when the env var is unset
    or <= 0.
    """
    n = int(os.environ.get("SPINEPREP_GPU_SLOTS", "0"))
    if n <= 0:
        yield
        return
    slot_dir = os.environ.get("SPINEPREP_GPU_SLOT_DIR", "/tmp/spineprep_gpu_slots")
    os.makedirs(slot_dir, exist_ok=True)
    while True:
        for i in range(n):
            f = open(os.path.join(slot_dir, f"slot{i}.lock"), "w")
            try:
                fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                f.close()
                continue
            try:
                yield
            finally:
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                f.close()
            return
        time.sleep(0.4)


def _is_gpu_cmd(cmd: list[str]) -> bool:
    return bool(cmd) and os.path.basename(str(cmd[0])) == "sct_deepseg"


def run_command(
    cmd: list[str], timeout: int | None = None, cwd: str | os.PathLike | None = None,
) -> tuple[bool, str]:
    """Run a shell command and return (success, output).

    Enforces single-threaded execution for numerical libraries to avoid
    contention when called from parallel workers.

    ``cwd`` runs the command in a specific directory. This matters for SCT
    tools that drop working files (e.g. sct_straighten_spinalcord writes
    warp_curve2straight.nii.gz + straightening.cache into the *current*
    directory): without a private cwd, concurrent workers race on those
    shared filenames. Pass a per-run dir to isolate them.
    """
    # Timed for benchmarking: nearly all of SpinePrep's cost is these external
    # calls, so accumulating here (rather than at each of the ~200 call sites)
    # gives every step tool-time accounting for free. The GPU-slot wait is
    # deliberately OUTSIDE the measured window -- queueing for a shared GPU is a
    # scheduling cost, not the tool's runtime, and counting it would make a
    # 12-worker run look like the tool got slower.
    from spineprep.lib.timing import add_tool_time

    _t0 = None
    try:
        env = os.environ.copy()
        env["OMP_NUM_THREADS"] = "1"
        env["NUMEXPR_MAX_THREADS"] = "1"
        env["MKL_NUM_THREADS"] = "1"
        with (_gpu_slot() if _is_gpu_cmd(cmd) else contextlib.nullcontext()):
            _t0 = time.perf_counter()
            result = subprocess.run(
                cmd,
                text=True,
                capture_output=True,
                check=True,
                env=env,
                timeout=timeout,
                cwd=cwd,
            )
            add_tool_time(time.perf_counter() - _t0)
    except FileNotFoundError:
        return False, f"Command not found: {cmd[0]}"
    except subprocess.CalledProcessError as err:
        # A failed call still consumed real time; counting only successes would
        # understate the cost of a run that retried or died late.
        if _t0 is not None:
            add_tool_time(time.perf_counter() - _t0)
        output = "\n".join(part for part in [err.stdout, err.stderr] if part)
        return False, output.strip()
    except subprocess.TimeoutExpired:
        if _t0 is not None:
            add_tool_time(time.perf_counter() - _t0)
        return False, f"Command timed out after {timeout}s: {' '.join(cmd[:3])}"
    output = "\n".join(part for part in [result.stdout, result.stderr] if part)
    return True, output.strip()


def is_command_not_found(message: str) -> bool:
    """Check if an error message indicates a missing command."""
    return "Command not found" in message or "not found" in message.lower()


def only_subjects(runs: list[dict], logger=None) -> list[dict]:
    """Keep only the runs of the subjects named in ``SPINEPREP_ONLY_SUBJECTS``.

    S6-S9 iterate their run list serially, so using more cores means several
    invocations over disjoint subject sets. The filter makes those sets explicit;
    without it every invocation processes the whole dataset and they race on the
    same output folders. Comma-separated labels, with or without ``sub-``.
    Unset or empty: all runs are kept.
    """
    only = os.environ.get("SPINEPREP_ONLY_SUBJECTS", "").strip()
    if not only:
        return runs
    keep = {s.strip().replace("sub-", "") for s in only.split(",") if s.strip()}
    kept = [r for r in runs if str(r.get("subject", "")).replace("sub-", "") in keep]
    if logger is not None:
        logger.info("SPINEPREP_ONLY_SUBJECTS=%s -> %d runs", only, len(kept))
    return kept


def scope_to_subjects(labels):
    """Set ``SPINEPREP_ONLY_SUBJECTS`` to ``labels`` unless the caller already set it.

    Used by the BIDS-App for ``--participant-label``: the steps read their input
    runs from upstream QC records, which hold the runs of every invocation into
    the same output folder, so each invocation must name its own subjects.
    Returns a function that restores the previous value.
    """
    prev = os.environ.get("SPINEPREP_ONLY_SUBJECTS")
    if labels and not (prev or "").strip():
        os.environ["SPINEPREP_ONLY_SUBJECTS"] = ",".join(labels)

    def restore() -> None:
        if prev is None:
            os.environ.pop("SPINEPREP_ONLY_SUBJECTS", None)
        else:
            os.environ["SPINEPREP_ONLY_SUBJECTS"] = prev

    return restore
