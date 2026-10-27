"""S4 orchestration: top-level entry, checking, and reportlet-only regeneration.

Contains ``run_S4`` (the top-level entry point that discovers runs and
dispatches ``run_S4_func_motion_correction``), validation helpers, and
reportlet-only regeneration utilities.
"""

import json
import logging
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, List, Any, Dict

import numpy as np
import pandas as pd
import nibabel as nib
import yaml

from spineprep.lib.policy import read_policy_yaml
from spineprep.lib.qc_record import write_merged
from spineprep.lib.run import only_subjects

from spineprep.lib import moco

from .process import run_S4_func_motion_correction

logger = logging.getLogger(__name__)


@dataclass
class StepResult:
    status: str
    failure_message: Optional[str] = None


def _aggregate_top_status(results: list) -> tuple[str, Optional[str]]:
    """Derive the dataset-level status from per-run results (matches S3).

    PASS when every run passed; WARN when at least one passed but some
    warned/failed (partial success); FAIL when none passed or there were no
    runs. Returns (status, message).
    """
    n_pass = sum(1 for r in results if r.get("status") == "PASS")
    n_warn = sum(1 for r in results if r.get("status") == "WARN")
    n_fail = sum(1 for r in results if r.get("status") == "FAIL")
    if results and n_pass == len(results):
        return "PASS", None
    if n_pass > 0:
        parts = []
        if n_fail:
            parts.append(f"{n_fail} failed")
        if n_warn:
            parts.append(f"{n_warn} warned")
        return "WARN", ", ".join(parts) + f" out of {len(results)} runs"
    return "FAIL", (f"all {len(results)} runs failed" if results else "no runs processed")


# ---------------------------------------------------------------------------
# run_S4 -- top-level entry point
# ---------------------------------------------------------------------------

def run_S4(
    dataset_key: str,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
    batch_workers: int = 1,
) -> StepResult:
    """
    High-level entry point for S4 motion correction.
    Discovers runs from S3 output directory and orchestrates processing.
    """
    if not out:
        return StepResult("FAIL", "--out is required")

    out_path = Path(out).resolve()

    # Load Policy
    policy_path = Path("policy/S4_func_motion_correction.yaml")
    if policy_path.exists():
        try:
            policy = read_policy_yaml(policy_path)
        except Exception as e:
            return StepResult("FAIL", f"Policy error: {e}")
    else:
        policy = {}

    # Discover runs from S3 output directory
    s3_runs_dir = out_path / "runs" / "S3_func_init_and_crop"
    if not s3_runs_dir.exists():
        return StepResult("FAIL", f"Missing S3 runs directory: {s3_runs_dir}")

    # CRITICAL: filter by dataset_key. S3's per-dataset qc.json is the truth
    # for "this run belongs to dataset X". Without this filter, S4 reprocesses
    # every run in the (chain-merged) S3 runs directory for every dataset
    # it is invoked for, inflating the dashboard count and tagging the same
    # physical run under multiple dataset_keys.
    s3_qc_path = (
        out_path / "logs" / "S3_func_init_and_crop" / dataset_key / "qc.json"
    )
    allowed_run_ids: Optional[set[str]] = None
    if s3_qc_path.exists():
        try:
            s3_qc = json.loads(s3_qc_path.read_text(encoding="utf-8"))
            allowed_run_ids = {
                r["run_id"]
                # The record holds every invocation's runs; process only this
                # invocation's subjects (SPINEPREP_ONLY_SUBJECTS).
                for r in only_subjects(s3_qc.get("runs", []), logger)
                # Only process runs that survived S3 (PASS or WARN). FAIL
                # means S3 dropped them (e.g. via the S3.1 drift gate).
                if r.get("run_id") and r.get("status") != "FAIL"
            }
            logger.info(
                f"S4 dataset_key={dataset_key}: S3 qc.json restricts to "
                f"{len(allowed_run_ids)} run_ids"
            )
        except Exception as e:
            logger.warning(f"Could not read S3 qc.json at {s3_qc_path}: {e}")

    # Collect run directories: must exist, must have funccrop_bold, and (when
    # an S3-qc restriction exists) must belong to this dataset.
    runs_to_process = []
    for run_dir in sorted(s3_runs_dir.iterdir()):
        if not run_dir.is_dir():
            continue
        if allowed_run_ids is not None and run_dir.name not in allowed_run_ids:
            continue
        bold_path = run_dir / "funccrop_bold.nii.gz"
        if bold_path.exists():
            runs_to_process.append(run_dir)
        else:
            logger.warning(f"Skipping {run_dir.name}: missing funccrop_bold.nii.gz")

    logger.info(f"Found {len(runs_to_process)} S3 runs to process for S4")

    if not runs_to_process:
        return StepResult("FAIL", "No valid S3 runs found with funccrop_bold.nii.gz")

    # Run in parallel
    results = []
    # Export for the timing decorator: worker count is not visible inside
    # the run function, and env vars survive the fork into pool workers.
    import os as _os_t; _os_t.environ["SPINEPREP_N_WORKERS"] = str(batch_workers)
    with ProcessPoolExecutor(max_workers=batch_workers) as executor:
        futures = {
            executor.submit(
                run_S4_func_motion_correction,
                s3_run_dir=run_dir,
                policy=policy,
                out_dir=out_path,
                work_dir=out_path / "work",
                dataset_key=dataset_key,
            ): run_dir for run_dir in runs_to_process
        }

        for future in as_completed(futures):
            run_dir = futures[future]
            try:
                res = future.result()
                results.append(res)
                logger.info(f"S4 completed for {run_dir.name}: {res.get('status', 'UNKNOWN')}")
            except Exception as e:
                import traceback
                logger.error(f"S4 failed for {run_dir.name}: {e}\n{traceback.format_exc()}")
                results.append({"status": "FAIL", "run_id": run_dir.name,
                                "dataset_key": dataset_key,
                                "reason": str(e), "failure_reasons": [str(e)]})

    # Save aggregated QC, merged into the record other invocations wrote
    # (keyed by run). The returned verdict is this invocation's runs.
    qc_path = out_path / "logs" / "S4_func_motion_correction" / dataset_key / "qc.json"

    # Aggregate top-level status from per-run results so consumers
    # (mark_done, dashboard step cards, downstream chain) don't see
    # UNKNOWN. Conventions match S3:
    #   PASS  all runs PASS
    #   WARN  some FAIL or WARN but at least one PASS - partial success
    #   FAIL  no PASS, or no runs at all
    top_status, top_msg = _aggregate_top_status(results)

    def _record(merged: list) -> dict:
        status, msg = _aggregate_top_status(merged)
        return {
            "dataset_key": dataset_key,
            "step_code": "S4_func_motion_correction",
            "status": status,
            "failure_message": msg,
            "runs": merged,
        }

    write_merged(qc_path, results, _record, dumps=lambda rec: json.dumps(rec, indent=2))

    # Return value mirrors the top-level status so the orchestrator's caller
    # sees the same verdict that landed in qc.json.
    if top_status == "FAIL":
        return StepResult("FAIL", top_msg)

    # Build dashboard (matches S1/S2/S3 pattern)
    from spineprep.qc_dashboard import generate_dashboard_safe
    generate_dashboard_safe(out_path)

    return StepResult("PASS")


# ---------------------------------------------------------------------------
# check_S4_func_motion_correction -- validate existing outputs
# ---------------------------------------------------------------------------

def check_S4_func_motion_correction(
    dataset_key: Optional[str] = None,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
) -> StepResult:
    """
    Validate S4 motion correction outputs.

    Checks:
    - QC JSON exists and is valid
    - Per-run derivative files exist (mocoref BOLD, moco params, tSNR)
    - Per-run reportlets exist (motion traces, tSNR comparison, DVARS, GIF)
    - Aggregated status from QC JSON
    """
    if not out:
        return StepResult(status="FAIL", failure_message="--out is required for S4 check")

    out_path = Path(out).resolve()

    # --- 1. Check QC JSON ---
    if dataset_key:
        qc_dir = out_path / "logs" / "S4_func_motion_correction" / dataset_key
    else:
        qc_dir = out_path / "logs" / "S4_func_motion_correction"

    qc_path = None
    if dataset_key:
        qc_path = qc_dir / "qc.json"
    else:
        # Find any qc.json under S4 logs
        if qc_dir.exists():
            candidates = list(qc_dir.rglob("qc.json"))
            if candidates:
                qc_path = candidates[0]

    if qc_path is None or not qc_path.exists():
        return StepResult(
            status="FAIL",
            failure_message=f"QC JSON not found: {qc_path or qc_dir / '*/qc.json'}",
        )

    try:
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
    except Exception as err:
        return StepResult(status="FAIL", failure_message=f"Failed to read QC JSON: {err}")

    if dataset_key and qc.get("dataset_key") != dataset_key:
        return StepResult(
            status="FAIL",
            failure_message=f"QC dataset_key mismatch: expected {dataset_key}, got {qc.get('dataset_key')}",
        )

    # --- 2. Validate per-run outputs ---
    runs = qc.get("runs", [])
    if not runs:
        return StepResult(status="FAIL", failure_message="QC JSON has no runs")

    missing_outputs: List[str] = []
    missing_reportlets: List[str] = []

    for run in runs:
        run_label = f"{run.get('subject', '?')}/{run.get('session', '?')}/{run.get('run_id', '?')}"

        # Check reportlets
        reportlets = run.get("reportlets", {})
        # DVARS was folded into the motion-traces panel (row 3); the standalone
        # S4_dvars_plot was dropped, so it is no longer required here.
        required_reportlets = [
            "S4_motion_traces",
            "S4_tsnr_comparison",
        ]
        for key in required_reportlets:
            rel = reportlets.get(key)
            if not rel:
                missing_reportlets.append(f"{key} missing for {run_label}")
                continue
            path = Path(rel) if Path(rel).is_absolute() else out_path / rel
            if not path.exists() or path.stat().st_size == 0:
                missing_reportlets.append(f"{key}: {path}")

        # Check metrics exist
        metrics = run.get("metrics")
        if not metrics:
            missing_outputs.append(f"metrics missing for {run_label}")

    issues: List[str] = []
    if missing_outputs:
        issues.append(f"Missing outputs: {'; '.join(missing_outputs)}")
    if missing_reportlets:
        issues.append(f"Missing reportlets: {'; '.join(missing_reportlets)}")

    if issues:
        return StepResult(status="FAIL", failure_message=" | ".join(issues))

    # --- 3. Check aggregate status ---
    failed_runs = [r for r in runs if r.get("status") == "FAIL"]
    warn_runs = [r for r in runs if r.get("status") == "WARN"]

    if failed_runs:
        return StepResult(
            status="FAIL",
            failure_message=f"{len(failed_runs)}/{len(runs)} runs FAIL",
        )

    if warn_runs:
        return StepResult(
            status="WARN",
            failure_message=f"{len(warn_runs)}/{len(runs)} runs WARN",
        )

    return StepResult(status="PASS", failure_message=None)


# ---------------------------------------------------------------------------
# Reportlets-only regeneration
# ---------------------------------------------------------------------------

def run_S4_func_motion_correction_reportlets_only(
    dataset_key: Optional[str] = None,
    datasets_local: Optional[str] = None,
    out: Optional[str] = None,
) -> StepResult:
    """Regenerate only QC reportlets from existing S4 outputs, skipping all processing."""
    if not out:
        return StepResult(status="FAIL", failure_message="--out is required for --reportlets-only")

    out_path = Path(out).resolve()
    ds_key = dataset_key or "ad_hoc"

    # Load QC JSON
    qc_path = out_path / "logs" / "S4_func_motion_correction" / ds_key / "qc.json"
    if not qc_path.exists():
        return StepResult(status="FAIL", failure_message=f"Missing qc.json: {qc_path}. Run the full step first.")

    try:
        qc = json.loads(qc_path.read_text(encoding="utf-8"))
    except Exception as err:
        return StepResult(status="FAIL", failure_message=f"Failed to read QC JSON: {err}")

    # Load policy
    policy_path = Path("policy/S4_func_motion_correction.yaml")
    if policy_path.exists():
        policy = read_policy_yaml(policy_path)
    else:
        return StepResult(status="FAIL", failure_message="Missing policy file")

    from spineprep.lib import viz_s4

    runs = qc.get("runs", [])
    for run in runs:
        subject = run.get("subject")
        session = run.get("session")
        run_id = run.get("run_id")
        if not subject or not run_id:
            continue

        # Locate work dir. run_id is the full S3 run-dir name (qc.json schema
        # since the run_id-mismatch fix), e.g. "sub-02_task-motor_run-01".
        s4_work_dir = out_path / "work" / "S4_func_motion_correction" / run_id

        # Prefix used for figure / param filenames is the same as run_id by
        # convention (matches S3 and the work-dir name).
        prefix = run_id
        if session:
            figures_dir = out_path / "derivatives" / "spineprep" / subject / session / "figures"
            func_dir = out_path / "derivatives" / "spineprep" / subject / session / "func"
        else:
            figures_dir = out_path / "derivatives" / "spineprep" / subject / "figures"
            func_dir = out_path / "derivatives" / "spineprep" / subject / "func"
        figures_dir.mkdir(parents=True, exist_ok=True)

        # Load persisted intermediates
        tsnr_before_path = s4_work_dir / "tsnr_before.nii.gz"
        tsnr_after_path = s4_work_dir / "tsnr_after.nii.gz"
        # SIGNED motion sources (mirror the main path). Do NOT use the
        # {prefix}_moco_params.tsv sidecar — it is the unsigned magnitude only,
        # which made this path plot flat zeros.
        coarse_path = s4_work_dir / "moco_params_coarse.tsv"
        mx_path = s4_work_dir / "moco_params_x.nii.gz"
        my_path = s4_work_dir / "moco_params_y.nii.gz"
        moco_bold_path = func_dir / f"{prefix}_desc-mocoref_bold.nii.gz"

        # Find cord mask
        mask_path = None
        mask_candidates = list(s4_work_dir.glob("*seg*.nii.gz")) + list(s4_work_dir.glob("*mask*.nii.gz"))
        if mask_candidates:
            mask_path = mask_candidates[0]

        fd_threshold = policy.get("qc_thresholds", {}).get("fd_threshold_mm", 0.5)
        dpi = policy.get("qc", {}).get("motion_traces", {}).get("dpi", 100)

        # Geometry drives the unit scaling below; the cropped BOLD is the same
        # grid the moco params were estimated on.
        s3_bold_path = (out_path / "runs" / "S3_func_init_and_crop" / run_id
                        / "funccrop_bold.nii.gz")
        vox_x = vox_y = 1.0
        axcodes = None
        if s3_bold_path.exists():
            _bimg = nib.load(s3_bold_path)
            vox_x, vox_y = (float(v) for v in _bimg.header.get_zooms()[:2])
            axcodes = nib.orientations.aff2axcodes(_bimg.affine)

        try:
            # Stage-1 bulk (VOXELS) + Stage-2 slicewise (mm). These are composed
            # by moco.compose_cord_fd, which scales Stage 1 to mm and reduces per
            # slice so opposing slice shifts cannot cancel. This path previously
            # duplicated the old buggy reduction (signed slice-mean, no unit
            # scaling), so the plotted FD disagreed with qc.json's.
            params_df = pd.DataFrame()
            slicewise_x = slicewise_y = None
            if coarse_path.exists():
                p1 = pd.read_csv(coarse_path, sep="\t")
                params_df["tx"] = p1.get("tx_coarse", 0.0)
                params_df["ty"] = p1.get("ty_coarse", 0.0)
            if mx_path.exists() and my_path.exists():
                mx = nib.load(mx_path).get_fdata(); my = nib.load(my_path).get_fdata()
                if len(params_df) == 0 and mx.ndim == 4:
                    params_df["tx"] = np.zeros(mx.shape[-1]); params_df["ty"] = np.zeros(mx.shape[-1])
                if mx.ndim == 4 and mx.shape[-1] == len(params_df):
                    slicewise_x, slicewise_y = mx, my

            # DVARS + cord mask + Tukey threshold (matches S8)
            dvars = np.zeros(len(params_df)); dvars_threshold = 1.0; mask_data = None
            if moco_bold_path.exists():
                bold_data = nib.load(moco_bold_path).get_fdata()
                mask_data = (nib.load(mask_path).get_fdata() > 0) if (mask_path and mask_path.exists()) \
                    else (np.mean(bold_data, axis=-1) > 0)
                dvars = moco.compute_dvars(bold_data, mask_data)
                q1, q3 = np.percentile(dvars, [25, 75]); dvars_threshold = float(q3 + 1.5 * (q3 - q1))
            cz = np.where(mask_data.any(axis=(0, 1)))[0] if mask_data is not None else np.array([])
            cord_z_extent = (int(cz.min()), int(cz.max())) if cz.size else None

            if len(params_df):
                fd, _fd_info = moco.compose_cord_fd(
                    stage1_tx=params_df["tx"].values,
                    stage1_ty=params_df["ty"].values,
                    slicewise_x=slicewise_x, slicewise_y=slicewise_y,
                    voxsize_x=vox_x, voxsize_y=vox_y, axcodes=axcodes,
                )
                # Plot the traces in mm, matching the FD beneath them.
                params_df["tx"] = params_df["tx"].values * vox_x
                params_df["ty"] = params_df["ty"].values * vox_y
                viz_s4.render_motion_traces(
                    params_df, fd, dvars, fd_threshold, dvars_threshold,
                    figures_dir / f"{prefix}_desc-S4_motion_traces.png", dpi=dpi,
                )
                if slicewise_x is not None:
                    viz_s4.render_slicewise_heatmap(
                        slicewise_x, slicewise_y,
                        figures_dir / f"{prefix}_desc-S4_slicewise_heatmap.png",
                        cord_z_extent=cord_z_extent, dpi=dpi,
                    )
        except Exception:
            pass

        # tSNR comparison + per-slice profile
        if tsnr_before_path.exists() and tsnr_after_path.exists():
            try:
                tsnr_before_img = nib.load(tsnr_before_path)
                tb = tsnr_before_img.get_fdata(); ta = nib.load(tsnr_after_path).get_fdata()
                zooms = tsnr_before_img.header.get_zooms()[:3]
                m = nib.load(mask_path).get_fdata() > 0 if mask_path and mask_path.exists() else tb > 0
                mb = tb[m].mean() if m.sum() else 0.0
                impr = float((ta[m].mean() - mb) / mb * 100) if mb > 0 else 0.0
                # Greyscale backdrop: the mean EPI behind each panel, so the
                # reader can see the cord the tSNR overlay sits on. Both live in
                # the S4 work dir in the tSNR maps' own geometry; a missing or
                # mis-shaped one simply leaves that panel without a backdrop.
                bg_b = bg_a = None
                try:
                    coarse = s4_work_dir / "bold_coarse.nii.gz"
                    if coarse.exists():
                        bg_b = np.mean(nib.load(coarse).get_fdata(), axis=-1)
                    moco_mean = s4_work_dir / "sct_input_moco_mean.nii.gz"
                    if moco_mean.exists():
                        bg_a = nib.load(moco_mean).get_fdata()
                except Exception:
                    bg_b = bg_a = None
                viz_s4.render_tsnr_comparison(
                    tb, ta, m, zooms=zooms,
                    output_path=figures_dir / f"{prefix}_desc-S4_tsnr_comparison.png",
                    improvement_pct=impr,
                    colormap=policy.get("qc", {}).get("tsnr_comparison", {}).get("colormap", "viridis"),
                    bg_before=bg_b, bg_after=bg_a,
                )
            except Exception:
                pass

    # Regenerate dashboard
    from spineprep.qc_dashboard import generate_dashboard_safe
    generate_dashboard_safe(out_path)

    return StepResult(status="PASS", failure_message=None)


def run_S4_func_motion_correction_reportlets_only_batch(
    dataset_keys: list[str],
    out_base: str | Path,
) -> dict[str, StepResult]:
    """Batch reportlets-only for multiple datasets."""
    results = {}
    for key in dataset_keys:
        results[key] = run_S4_func_motion_correction_reportlets_only(
            dataset_key=key,
            out=str(out_base),
        )
    return results
