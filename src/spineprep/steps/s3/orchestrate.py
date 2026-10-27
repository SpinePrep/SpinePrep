"""Public API: run, check, batch, reportlets-only for S3 functional init and crop."""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Optional

import nibabel as nib
import numpy as np
import yaml

from spineprep.lib.policy import read_policy_yaml
from spineprep.lib.qc_record import atomic_write_text, locked, write_merged, write_merged_jsonl
from PIL import Image

from spineprep.steps.s2.io import StepResult

from .io import (
    _collect_func_candidates,
    _find_s2_cordref_std,
    _s3_record,
    _summarise_s3_runs,
    _write_s3_runs_jsonl,
)
from .localize_viz import _render_s3_1_simple_func_with_mask
from .reportlets import _render_t2_to_func_overlay
from .session import _process_session_s3, _run_s3_test_harness


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_S3_func_init_and_crop(
    subtask_id: Optional[str] = None,
    dataset_key: Optional[str] = None,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
    only_missing: bool = False,
    batch_workers: int = 1,
    s1_base: Optional[Path] = None,
    s2_base: Optional[Path] = None,
) -> StepResult:
    """
    Run S3 functional initialization and cropping step.
    Orchestrates processing for all functional runs found in BIDS inventory.

    Args:
        subtask_id: Optional subtask ID for layout context
        dataset_key: Dataset key from policy/datasets.yaml
        datasets_local: Path to datasets_local.yaml
        out: Output directory for S3 artifacts
        only_missing: Only process missing outputs
        batch_workers: Number of parallel workers
        s1_base: Base path for S1 outputs (chain model). If None, uses out.
        s2_base: Base path for S2 outputs (chain model). If None, uses out.
    """
    from spineprep.run_layout import setup_subtask_context
    if subtask_id:
        setup_subtask_context(subtask_id)

    # Per-dataset paths
    ds_key = dataset_key or "ad_hoc"

    # Chain model: read S1 outputs from s1_base if provided, else from out
    inventory_base = Path(s1_base) if s1_base else (Path(out) if out else None)

    # Detect test harness mode (check inventory_base, not out)
    if inventory_base and not (inventory_base / "work" / "S1_input_verify" / ds_key / "bids_inventory.json").exists():
        # Fallback to test harness if no inventory found
        return _run_s3_test_harness(out)

    if not out:
        return StepResult("FAIL", "--out is required")

    out_path = Path(out).resolve()
    inventory_path = inventory_base / "work" / "S1_input_verify" / ds_key / "bids_inventory.json"

    if not inventory_path.exists():
        return StepResult("FAIL", f"Missing inventory: {inventory_path}")

    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    bids_root = Path(inventory["bids_root"])

    # Chain model: use s2_base for S2 outputs if provided
    s2_out_root = Path(s2_base) if s2_base else out_path

    policy_path = Path("policy") / "S3_func_init_and_crop.yaml"
    try:
        if policy_path.exists():
            policy = read_policy_yaml(policy_path) or {}
        else:
            policy = {}
    except Exception as e:
        return StepResult("FAIL", f"Policy error: {e}")

    candidates = _collect_func_candidates(inventory)
    sessions = set(candidates.keys())

    all_runs = []

    # Prepare session items
    session_items = []
    for sub, ses in sorted(sessions):
        cands = candidates.get((sub, ses), [])
        session_items.append((sub, ses, cands))

    print(f"Starting S3 processing for {len(session_items)} sessions with {batch_workers} workers...")

    if batch_workers > 1:
        # Export for the timing decorator: worker count is not visible inside
        # the run function, and env vars survive the fork into pool workers.
        import os as _os_t; _os_t.environ["SPINEPREP_N_WORKERS"] = str(batch_workers)
        with ProcessPoolExecutor(max_workers=batch_workers) as executor:
            futures = {
                executor.submit(_process_session_s3, sub, ses, cands, bids_root, out_path, policy, s2_out_root, dataset_key): (sub, ses)
                for sub, ses, cands in session_items
            }

            for future in as_completed(futures):
                sub, ses = futures[future]
                try:
                    runs = future.result()
                    all_runs.extend(runs)
                except Exception as e:
                    print(f"Session {sub}/{ses} failed with exception: {e}")
                    for cand in candidates.get((sub, ses), []):
                         all_runs.append({
                             "subject": sub,
                             "session": ses,
                             "source_path": cand["path"],
                             "status": "FAIL",
                             "failure_message": f"Session execution error: {e}"
                         })
    else:
        # Sequential
        for sub, ses, cands in session_items:
            runs = _process_session_s3(sub, ses, cands, bids_root, out_path, policy, s2_out_root, dataset_key)
            all_runs.extend(runs)

    # Write artifacts: per-dataset qc.json + runs.jsonl is the source of truth
    # for downstream filtering (S4 reads logs/S3_func_init_and_crop/<ds>/qc.json
    # to determine which runs belong to this dataset). Without per-dataset
    # write, S4 falls through to processing every run in runs/ for every
    # dataset_key — cross-dataset run contamination.
    runs_path = (out_path / "logs" / "S3_func_init_and_crop" / ds_key
                 / "runs.jsonl")
    qc_path = (out_path / "logs" / "S3_func_init_and_crop" / ds_key
               / "qc.json")
    runs_path.parent.mkdir(parents=True, exist_ok=True)

    # Merged into the records other invocations wrote (keyed by run); the
    # returned verdict is this invocation's runs.
    merged_runs = write_merged_jsonl(runs_path, all_runs)
    qc_summary = _summarise_s3_runs(inventory, policy, all_runs, out_path=out_path)
    # Stamp dataset_key into the qc summary so consumers can verify ownership.
    qc_summary["dataset_key"] = ds_key
    merged_qc = write_merged(
        qc_path, qc_summary["runs"],
        lambda merged: {**_s3_record(inventory, merged), "dataset_key": ds_key},
        dumps=lambda rec: json.dumps(rec, indent=2))

    # Back-compat: keep the legacy aggregate filenames in sync with this
    # dataset's latest content so historical consumers (test harness,
    # earlier dashboard versions) still resolve. Per-dataset is the source
    # of truth.
    legacy_runs = out_path / "logs" / "S3_func_init_and_crop_runs.jsonl"
    legacy_qc = out_path / "logs" / "S3_func_init_and_crop_qc.json"
    with locked(legacy_qc):
        atomic_write_text(legacy_runs, "".join(
            json.dumps(r, default=str) + "\n" for r in merged_runs))
        atomic_write_text(legacy_qc, json.dumps(merged_qc, indent=2))

    # Dashboard
    from spineprep.qc_dashboard import generate_dashboard_safe
    generate_dashboard_safe(out_path)

    return StepResult(qc_summary["status"], qc_summary["failure_message"], runs_path=runs_path, qc_path=qc_path)


def run_S3_func_init_and_crop_batch(
    dataset_keys: list[str],
    datasets_local: Optional[str],
    out_base: Path,
    batch_workers: int = 1,
    s1_base: Optional[Path] = None,
    s2_base: Optional[Path] = None,
) -> dict[str, StepResult]:
    """
    Run S3 functional initialization and cropping on multiple datasets.

    Follows S2 discipline:
    - Shared runs.jsonl (all datasets together)
    - Per-dataset qc.json in logs/S3_func_init_and_crop/{dataset_key}/
    - Combined qc.json at logs/S3_func_init_and_crop_qc.json

    Args:
        dataset_keys: List of dataset keys to process
        datasets_local: Path to datasets_local.yaml
        out_base: Base output directory
        batch_workers: Number of parallel workers per dataset
        s1_base: Base path for S1 outputs (chain model). If None, uses out_base.
        s2_base: Base path for S2 outputs (chain model). If None, uses out_base.

    Returns:
        Dictionary mapping dataset_key to StepResult
    """
    results: dict[str, StepResult] = {}
    out_path = Path(out_base) if isinstance(out_base, str) else out_base

    # Chain model: read S1 outputs from s1_base if provided
    inventory_base = Path(s1_base) if s1_base else out_path
    s2_out_root = Path(s2_base) if s2_base else out_path

    print(f"Starting S3 processing for {len(dataset_keys)} datasets with {batch_workers} workers...")

    # Collect all sessions from all datasets
    all_sessions = []
    dataset_inventories = {}

    for ds_key in dataset_keys:
        inventory_path = inventory_base / "work" / "S1_input_verify" / ds_key / "bids_inventory.json"

        if not inventory_path.exists():
            print(f"  {ds_key}: Missing inventory at {inventory_path}")
            results[ds_key] = StepResult("FAIL", f"Missing inventory: {inventory_path}")
            continue

        inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
        dataset_inventories[ds_key] = inventory

        bids_root = Path(inventory["bids_root"])
        candidates = _collect_func_candidates(inventory)

        for (sub, ses), cands in candidates.items():
            all_sessions.append({
                "dataset_key": ds_key,
                "subject": sub,
                "session": ses,
                "bids_root": str(bids_root),
                "out_root": str(out_path),
                "s2_root": str(s2_out_root),
                "candidates": cands,
            })

    if not all_sessions:
        for ds_key in dataset_keys:
            if ds_key not in results:
                results[ds_key] = StepResult("FAIL", "No sessions found")
        return results

    # Load policy
    policy_path = Path("policy") / "S3_func_init_and_crop.yaml"
    try:
        if policy_path.exists():
            policy = read_policy_yaml(policy_path) or {}
        else:
            policy = {}
    except Exception as e:
        for ds_key in dataset_keys:
            results[ds_key] = StepResult("FAIL", f"Policy error: {e}")
        return results

    # Process all sessions
    all_runs: dict[str, list] = {}  # dataset_key -> list of runs
    all_runs_flat: list = []

    def _sess_kwargs(sess: dict) -> dict:
        return dict(
            subject=sess["subject"],
            session=sess["session"],
            candidates=sess["candidates"],
            bids_root=Path(sess["bids_root"]),
            out_root=Path(sess["out_root"]),
            policy=policy,
            s2_root=Path(sess["s2_root"]),
            dataset_key=sess["dataset_key"],
        )

    # This batch (multi-dataset) path previously ignored batch_workers and ran a
    # plain sequential loop while printing "with N workers" -- the whole cohort
    # went through one sct_deepseg at a time. Results are collected by session
    # INDEX, not completion order, so runs.jsonl stays byte-identical regardless
    # of worker count (reproducibility invariant 7).
    session_runs: list[list] = [[] for _ in all_sessions]
    if batch_workers > 1 and len(all_sessions) > 1:
        with ProcessPoolExecutor(max_workers=batch_workers) as executor:
            futures = {
                executor.submit(_process_session_s3, **_sess_kwargs(sess)): idx
                for idx, sess in enumerate(all_sessions)
            }
            for fut in as_completed(futures):
                idx = futures[fut]
                try:
                    session_runs[idx] = fut.result()
                except Exception as e:
                    sess = all_sessions[idx]
                    print(
                        f"S3 session failed (sub-{sess['subject']} "
                        f"ses-{sess['session']}, {sess['dataset_key']}): {e}"
                    )
                    session_runs[idx] = []
    else:
        for idx, sess in enumerate(all_sessions):
            session_runs[idx] = _process_session_s3(**_sess_kwargs(sess))

    for idx, sess in enumerate(all_sessions):
        ds_key = sess["dataset_key"]
        runs = session_runs[idx]

        # Tag runs with dataset_key
        for run in runs:
            run["dataset_key"] = ds_key

        if ds_key not in all_runs:
            all_runs[ds_key] = []
        all_runs[ds_key].extend(runs)
        all_runs_flat.extend(runs)

    # Write shared runs.jsonl (all datasets together) - S2 discipline
    runs_path = out_path / "logs" / "S3_func_init_and_crop_runs.jsonl"
    runs_path.parent.mkdir(parents=True, exist_ok=True)
    _write_s3_runs_jsonl(runs_path, all_runs_flat)

    # Generate per-dataset QC files and results - S2 discipline
    for ds_key in dataset_keys:
        if ds_key in results:  # Already failed (missing inventory)
            continue

        if ds_key not in all_runs:
            results[ds_key] = StepResult("FAIL", "No sessions processed for this dataset")
            continue

        runs = all_runs[ds_key]
        inventory = dataset_inventories.get(ds_key, {"dataset_key": ds_key, "bids_root": "unknown"})

        # Write per-dataset QC file - S2 discipline
        qc_dir = out_path / "logs" / "S3_func_init_and_crop" / ds_key
        qc_dir.mkdir(parents=True, exist_ok=True)
        qc_path = qc_dir / "qc.json"

        qc = _summarise_s3_runs(inventory, policy, runs, out_path=out_path)
        qc["dataset_key"] = ds_key

        with qc_path.open("w", encoding="utf-8") as f:
            json.dump(qc, f, indent=2)

        status = qc.get("status", "FAIL")
        failure_message = qc.get("failure_message")

        results[ds_key] = StepResult(
            status=status,
            failure_message=failure_message,
            runs_path=runs_path,
            qc_path=qc_path,
        )

    # Write combined QC summary - S2 discipline
    combined_qc_path = out_path / "logs" / "S3_func_init_and_crop_qc.json"
    combined_qc = {
        "step": "S3_func_init_and_crop",
        "datasets": list(dataset_keys),
        "total_runs": len(all_runs_flat),
        "passed": sum(1 for r in all_runs_flat if r.get("status") == "PASS"),
        "failed": sum(1 for r in all_runs_flat if r.get("status") == "FAIL"),
        "runs": all_runs_flat,
    }
    with combined_qc_path.open("w", encoding="utf-8") as f:
        json.dump(combined_qc, f, indent=2, default=str)

    # Generate unified dashboard at the end
    from spineprep.qc_dashboard import generate_dashboard_safe
    chain_done_dirs = [d for d in [s1_base, s2_base] if d]
    generate_dashboard_safe(out_path, chain_done_dirs=chain_done_dirs if chain_done_dirs else None)

    return results


def run_S3_func_init_and_crop_reportlets_only(
    dataset_key: Optional[str] = None,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
) -> StepResult:
    """Regenerate only QC reportlets from existing S3 outputs, skipping all processing."""
    if out is None:
        return StepResult(status="FAIL", failure_message="--out is required for --reportlets-only")

    out_path = Path(out).resolve()
    ds_key = dataset_key or "ad_hoc"

    # Find per-dataset QC JSON
    qc_dir = out_path / "logs" / "S3_func_init_and_crop" / ds_key
    qc_path = qc_dir / "qc.json"
    if not qc_path.exists():
        return StepResult(status="FAIL", failure_message=f"Missing qc.json: {qc_path}. Run the full step first.")

    try:
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
    except Exception as err:
        return StepResult(status="FAIL", failure_message=f"Failed to read QC JSON: {err}")

    runs = qc.get("runs", [])
    if not runs:
        return StepResult(status="FAIL", failure_message="QC JSON has no runs")

    # Re-render reportlets for each run
    for run in runs:
        if run.get("status") not in ("PASS", "WARN"):
            continue

        subject = run.get("subject")
        session = run.get("session")
        run_id = run.get("run_id")
        if not subject or not run_id:
            continue

        # Locate work dir and outputs
        work_dir = out_path / "runs" / "S3_func_init_and_crop" / run_id

        # Determine figures directory
        if session:
            figures_dir = out_path / "derivatives" / "spineprep" / f"sub-{subject}" / f"ses-{session}" / "figures"
        else:
            figures_dir = out_path / "derivatives" / "spineprep" / f"sub-{subject}" / "figures"
        figures_dir.mkdir(parents=True, exist_ok=True)

        prefix = run_id

        # Find existing intermediate files for re-rendering
        func_ref_fast_path = work_dir / "init" / "func_ref_fast.nii.gz"
        discovery_seg_path = work_dir / "init" / "localize" / "func_ref_fast_seg.nii.gz"
        func_ref_path = work_dir / "func_ref.nii.gz"
        cordmask_func_path = work_dir / "init" / "localize" / "func_ref_fast_seg.nii.gz"

        # Find S2 cordref_std
        cordref_std_path = _find_s2_cordref_std(out_path, subject, session)

        # Re-render S3.1/S3.2/S3.3 reportlets via the UNIFIED renderer so
        # --reportlets-only produces the same chain-wide standard figures as
        # the full step (session.py): sagittal (centerline-following curved
        # reformat) + axial montage + header + legend. The previous legacy
        # single-panel renderers here emitted a stripped portrait
        # func_localization and a bare 3x3 funcref grid, which regressed the
        # dashboard composition whenever --reportlets-only was run.
        crop_mask_path = work_dir / "funccrop_mask.nii.gz"
        cord_mask_crop_path = (
            work_dir / "init" / "localize" / "func_ref_fast_seg_crop.nii.gz"
        )
        frame_metrics_tsv = work_dir / "metrics" / "frame_metrics.tsv"
        outlier_mask_json = work_dir / "metrics" / "outlier_mask.json"
        try:
            from .reportlets_unified import regenerate_s3_reportlets
            regenerate_s3_reportlets(
                run_id=run_id,
                subject=subject,
                session=session,
                dataset_key=ds_key,
                status=run.get("status", "PASS"),
                metrics=run.get("metrics", {}) or {},
                figures_dir=figures_dir,
                cordref_std_path=cordref_std_path,
                func_ref_fast_path=func_ref_fast_path if func_ref_fast_path.exists() else None,
                func_ref_path=func_ref_path if func_ref_path.exists() else None,
                discovery_seg_path=discovery_seg_path if discovery_seg_path.exists() else None,
                cord_mask_path=cord_mask_crop_path if cord_mask_crop_path.exists() else None,
                crop_mask_path=crop_mask_path if crop_mask_path.exists() else None,
                frame_metrics_tsv=frame_metrics_tsv if frame_metrics_tsv.exists() else None,
                outlier_mask_json=outlier_mask_json if outlier_mask_json.exists() else None,
            )
        except Exception:
            pass

        # Re-render T2-to-func overlay
        if func_ref_path.exists() and cordmask_func_path.exists():
            try:
                fig3_path = figures_dir / f"{prefix}_desc-S3_t2_to_func_overlay.png"
                _render_t2_to_func_overlay(
                    func_ref_path=func_ref_path,
                    cordref_std_path=cordref_std_path,
                    cordmask_func_path=cordmask_func_path,
                    output_path=fig3_path,
                )
            except Exception:
                pass

    # Regenerate dashboard
    from spineprep.qc_dashboard import generate_dashboard_safe
    generate_dashboard_safe(out_path)

    return StepResult(status="PASS", failure_message=None)


def run_S3_func_init_and_crop_reportlets_only_batch(
    dataset_keys: list[str],
    out_base: str | Path,
) -> dict[str, StepResult]:
    """Batch reportlets-only for multiple datasets."""
    results = {}
    for key in dataset_keys:
        results[key] = run_S3_func_init_and_crop_reportlets_only(
            dataset_key=key,
            out=str(out_base),
        )
    return results


def check_S3_func_init_and_crop(
    dataset_key: Optional[str] = None,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
) -> StepResult:
    """Verify S3 actually produced its outputs (no writes).

    This used to return PASS from both branches -- pointing it at an empty
    directory still passed -- while its own docstring claimed it verified the
    outputs. A check that cannot fail is not a check. It now reads the qc.json
    the step wrote and confirms, per run, that the primary derivative and the
    frame-metrics reportlet exist on disk.
    """
    if not out:
        return StepResult(status="FAIL", failure_message="--out is required")

    log_dir = Path(out) / "logs" / "S3_func_init_and_crop"
    if not log_dir.exists():
        return StepResult(status="FAIL",
                          failure_message=f"no S3 logs at {log_dir}")

    qc_files = sorted(log_dir.glob("*/qc.json"))
    if not qc_files:
        return StepResult(status="FAIL",
                          failure_message=f"no S3 qc.json under {log_dir}")

    n_runs = 0
    missing: list[str] = []
    failed: list[str] = []
    for qc_path in qc_files:
        try:
            qc = json.loads(qc_path.read_text())
        except Exception as err:
            missing.append(f"{qc_path.parent.name}: unreadable qc.json ({err})")
            continue
        for run in qc.get("runs", []):
            rid = run.get("run_id") or "<unknown>"
            n_runs += 1
            if run.get("status") == "FAIL":
                failed.append(rid)
                continue
            crop = Path(out) / "runs" / "S3_func_init_and_crop" / rid / "funccrop_bold.nii.gz"
            if not crop.exists():
                missing.append(f"{rid}: funccrop_bold.nii.gz")
            for name, rel in (run.get("reportlets") or {}).items():
                if rel and not (Path(out) / rel).exists():
                    missing.append(f"{rid}: reportlet {name}")

    if n_runs == 0:
        return StepResult(status="FAIL", failure_message="S3 qc.json contains no runs")
    if missing:
        head = "; ".join(missing[:5]) + (" ..." if len(missing) > 5 else "")
        return StepResult(status="FAIL",
                          failure_message=f"{len(missing)} missing S3 output(s): {head}")
    msg = f"{n_runs} run(s) verified"
    if failed:
        msg += f"; {len(failed)} FAILed upstream and were skipped"
    return StepResult(status="PASS", failure_message=msg)
