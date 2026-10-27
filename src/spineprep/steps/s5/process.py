"""S5.x: per-run distortion correction (topup or SyN).

Spec: private/SPEC/S5_func_distortion_correction.md
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Optional

import nibabel as nib
import numpy as np

from spineprep.lib.run import run_command as _run_command
from spineprep.lib.timing import timed_step
from .mode import _pe_from_run
from spineprep.lib.chain_scope import chain_scope


_ANTS_DOCKER_IMAGE = "vnmd/ants_2.6.0:20250424"
_ANTS_BIN_CACHE: dict[str, Optional[str]] = {}


def _resolve_ants_binary(tool: str) -> Optional[str]:
    """Resolve an ANTs tool to a local binary on PATH: the plain name
    (``antsRegistration``) or SCT's bundled ``isct_``-prefixed copy
    (``isct_antsRegistration``, as shipped in the SpinePrep container).
    Returns None if neither is available, so callers fall back to Docker.
    """
    if tool not in _ANTS_BIN_CACHE:
        found = None
        for name in (tool, f"isct_{tool}"):
            if shutil.which(name):
                found = name
                break
        _ANTS_BIN_CACHE[tool] = found
    return _ANTS_BIN_CACHE[tool]


def _ants_command(cmd: list[str]) -> list[str]:
    """Run an ANTs command with a local binary when available, else via Docker.

    Prefers a local ANTs install, rewriting the tool name to the resolved
    binary so SCT's ``isct_``-prefixed copy is used when that is what exists
    (the container case). Only when no local binary is found does it fall back
    to the pinned Docker image.

    The Docker path mounts the SpinePrep project root so absolute paths
    inside cmd resolve identically inside the container, and passes
    ``--user $(id -u):$(id -g)`` so files created inside the container are
    owned by the host user — not root. Without this flag, subsequent
    non-Docker tools (FSL applytopup, Python nibabel) fail with "cant open
    file" when they try to overwrite a root-owned output from an earlier SyN
    run, which silently flips the dispatcher from topup back to SyN.
    (Diagnosed 2026-05-27 after every cospine_pain / cospine_motor run was
    collapsing to SyN even with a valid topup-eligible reversed-PE pair.)
    """
    if cmd:
        local = _resolve_ants_binary(cmd[0])
        if local is not None:
            return [local, *cmd[1:]]
    project_root = Path(__file__).resolve().parents[4]
    uid = os.getuid() if hasattr(os, "getuid") else 0
    gid = os.getgid() if hasattr(os, "getgid") else 0
    return [
        "docker", "run", "--rm",
        "--user", f"{uid}:{gid}",
        "-v", f"{project_root}:{project_root}",
        "-w", str(Path.cwd()),
        _ANTS_DOCKER_IMAGE,
        *cmd,
    ]


# BIDS PE direction -> FSL acqparams first-three-columns row.
# Spec §S5.2 step 2.
_BIDS_PE_TO_ACQPARAMS = {
    "i":  (1, 0, 0),
    "i-": (-1, 0, 0),
    "j":  (0, 1, 0),
    "j-": (0, -1, 0),
    "k":  (0, 0, 1),
    "k-": (0, 0, -1),
}


def _trt_for(run: dict, bids_root: Optional[Path] = None) -> Optional[float]:
    """Pull TotalReadoutTime from S1 acquisition dict. Fallback: compute
    from EES x (ReconMatrixPE - 1). Last resort: open the BIDS JSON sidecar
    directly (for S1 inventories written before S1 recorded field-map acquisition parameters).
    Returns None when no source works.

    BIDS records TRT as the unaccelerated-equivalent readout time -
    DO NOT divide by ParallelReductionFactorInPlane. (See S5 spec.)
    """
    acq = run.get("acquisition", {}) if isinstance(run, dict) else {}
    if isinstance(acq, dict) and "TotalReadoutTime" in acq:
        return float(acq["TotalReadoutTime"])
    if isinstance(acq, dict):
        ees = acq.get("EffectiveEchoSpacing")
        matrix_pe = acq.get("ReconMatrixPE") or acq.get("AcquisitionMatrixPE")
        if ees is not None and matrix_pe is not None:
            return float(ees) * (int(matrix_pe) - 1)
    # Last resort: parse the BIDS sidecar of this run from disk
    if bids_root is not None and run.get("path"):
        bids_path = Path(bids_root) / run["path"]
        sidecar = bids_path.with_name(
            bids_path.name.replace(".nii.gz", ".json").replace(".nii", ".json")
        )
        if sidecar.exists():
            try:
                d = json.loads(sidecar.read_text())
                if "TotalReadoutTime" in d:
                    return float(d["TotalReadoutTime"])
                ees = d.get("EffectiveEchoSpacing")
                matrix_pe = d.get("ReconMatrixPE") or d.get("AcquisitionMatrixPE")
                if ees is not None and matrix_pe is not None:
                    return float(ees) * (int(matrix_pe) - 1)
            except Exception:
                pass
    return None


def _bold_pe_index_in_acqparams(
    bold_pe: str, fmap_pes: list[str]
) -> Optional[int]:
    """applytopup --inindex (1-based) of the acqparams row whose PE matches
    the BOLD's PE direction. Spec §S5.2 step 4.

    Returns None when the BOLD's PE axis doesn't match any fmap row
    (e.g. axial BOLD with PE=`i` but fmap pair acquired on the `j`
    axis). Audit-v2 Finding 5: previously this silently returned 1,
    which let applytopup apply a field estimated for the wrong axis
    — caller must now FAIL explicitly so the run drops through to SyN
    instead of producing a silently mis-corrected BOLD.
    """
    for i, pe in enumerate(fmap_pes, start=1):
        if pe == bold_pe:
            return i
    # Same axis, opposite polarity — still applicable (applytopup uses
    # the row's PE sign to determine field application direction).
    for i, pe in enumerate(fmap_pes, start=1):
        if pe and pe.rstrip("-") == bold_pe.rstrip("-"):
            return i
    return None


def _write_acqparams(
    path: Path,
    fmap_pes: list[str],
    trt: float,
) -> None:
    """Write FSL acqparams.txt with one row per fmap volume."""
    rows: list[str] = []
    for pe in fmap_pes:
        if pe not in _BIDS_PE_TO_ACQPARAMS:
            raise ValueError(f"Unsupported PhaseEncodingDirection {pe!r}")
        x, y, z = _BIDS_PE_TO_ACQPARAMS[pe]
        rows.append(f"{x} {y} {z} {trt:.6f}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def _merge_epi_fmaps(
    out_path: Path,
    fmap_nifti_paths: list[Path],
) -> None:
    """Concatenate single-volume EPI fmaps into a 4D file for topup."""
    imgs = [nib.load(p) for p in fmap_nifti_paths]
    data = [img.get_fdata() for img in imgs]
    # Each fmap volume may be 3D (single timepoint) - stack along time
    stacked = np.stack([d if d.ndim == 3 else d[..., 0] for d in data], axis=-1)
    nib.save(nib.Nifti1Image(stacked.astype(np.float32), imgs[0].affine,
                             imgs[0].header), out_path)


# ---------------------------------------------------------------------------
# Mode entry points
# ---------------------------------------------------------------------------


def _run_topup(
    bold_path: Path,
    fmap_runs: list[dict],
    bids_root: Path,
    bold_run: dict,
    work_dir: Path,
    out_undistorted: Path,
    policy: dict,
) -> dict[str, Any]:
    """Mode = topup. Estimate field from reversed-phase EPI pair, then
    applytopup to the BOLD."""
    work_dir.mkdir(parents=True, exist_ok=True)

    # Resolve TRT from any of the fmap runs (they share it with BOLD).
    # If the S1 inventory was written before S1 recorded acquisition parameters,
    # the acquisition dict is absent; falls through to reading the BIDS sidecar directly.
    trt = (_trt_for(fmap_runs[0], bids_root)
           or _trt_for(bold_run, bids_root))
    if trt is None:
        return {"status": "FAIL", "mode": "topup",
                "failure_message": "TotalReadoutTime not in BIDS sidecar"}

    fmap_paths = [bids_root / f["path"] for f in fmap_runs]
    fmap_pes = [_pe_from_run(f) for f in fmap_runs]
    if any(pe is None for pe in fmap_pes):
        return {"status": "FAIL", "mode": "topup",
                "failure_message": "could not resolve PE direction for one of the fmaps"}

    # Resample each fmap onto the BOLD's geometry (typically S3-cropped, ~30x30
    # voxels). applytopup does NOT auto-resample, and topup must be estimated in
    # the same space as the BOLD it will unwarp. flirt -applyxfm -usesqform uses
    # the NIfTI sform/qform to figure out the rigid transform from fmap-space
    # to BOLD-space, then resamples. Cheap (single 3D resample per fmap).
    resampled_fmaps: list[Path] = []
    for i, fp in enumerate(fmap_paths):
        out_r = work_dir / f"fmap_{i:02d}_in_bold.nii.gz"
        cmd = [
            "flirt",
            "-in", str(fp),
            "-ref", str(bold_path),
            "-applyxfm", "-usesqform",
            "-interp", "trilinear",
            "-out", str(out_r),
        ]
        ok, out = _run_command(cmd)
        if not ok:
            return {"status": "FAIL", "mode": "topup",
                    "failure_message": f"flirt resample fmap[{i}] failed: {out[:200]}"}
        resampled_fmaps.append(out_r)

    merged = work_dir / "fmap_merged.nii.gz"
    _merge_epi_fmaps(merged, resampled_fmaps)

    acqparams = work_dir / "acqparams.txt"
    _write_acqparams(acqparams, fmap_pes, trt)

    topup_base = work_dir / "topup"
    config = policy.get("distortion_correction", {}).get("topup", {}).get(
        "config", "b02b0.cnf"
    )
    cmd_topup = [
        "topup",
        f"--imain={merged}",
        f"--datain={acqparams}",
        f"--config={config}",
        f"--out={topup_base}",
    ]
    ok, out = _run_command(cmd_topup)
    if not ok:
        return {"status": "FAIL", "mode": "topup",
                "failure_message": f"topup failed: {out[:240]}"}

    bold_pe = _pe_from_run(bold_run) or "j"  # safe default for cervical EPI
    inindex = _bold_pe_index_in_acqparams(bold_pe, fmap_pes)
    if inindex is None:
        return {"status": "FAIL", "mode": "topup",
                "failure_message": (
                    f"BOLD PhaseEncodingDirection {bold_pe!r} does not "
                    f"match any fmap row PE {fmap_pes!r} (axis mismatch). "
                    f"Topup-estimated field would be applied along the "
                    f"wrong axis. Falling back to SyN.")}
    apply_method = policy.get("distortion_correction", {}).get(
        "topup", {}).get("apply_method", "jac")

    cmd_apply = [
        "applytopup",
        f"--imain={bold_path}",
        f"--datain={acqparams}",
        f"--inindex={inindex}",
        f"--topup={topup_base}",
        f"--method={apply_method}",
        f"--out={out_undistorted}",
    ]
    ok, out = _run_command(cmd_apply)
    if not ok:
        return {"status": "FAIL", "mode": "topup",
                "failure_message": f"applytopup failed: {out[:240]}"}

    return {"status": "OK", "mode": "topup",
            "acqparams_path": str(acqparams),
            "topup_basename": str(topup_base),
            "trt": trt}


def _run_syn(
    bold_path: Path,
    anat_path: Path,
    cord_mask_path: Path,
    work_dir: Path,
    out_undistorted: Path,
    policy: dict,
    bold_space_cord_mask: Optional[Path] = None,
    anat_in_bold: Optional[Path] = None,
    bold_run: Optional[dict] = None,
) -> dict[str, Any]:
    """Mode = SyN fallback. Light cord-mask-restricted SyN of mean(BOLD)
    to T2w anat. Spec §S5.4.

    Operates entirely in BOLD geometry so the output preserves BOLD shape
    for downstream consumers (S6+) and reportlets. Caller passes
    `anat_in_bold` (anat already resampled to BOLD grid); SyN runs with
    mean_BOLD (moving) and anat_in_bold (fixed). The warp is applied to
    the 4D BOLD with BOLD as reference, leaving geometry untouched.

    Audit history: audit-v2 Findings 1 (PE-restrict-deformation) and 2
    (cord-dseg mask priority over funccrop cylinder) were applied and
    then reverted on 2026-05-27 after empirical regression on the reg
    cohort — SyN with both restrictions could not converge in the
    cord-only ROI with 1-D deformation, dice deltas flipped from
    +0.06–+0.38 (before fixes) to -0.10–+0.16 (after fixes) on the
    same cohort. The wider funccrop cylinder gives SyN enough signal
    to lock onto, and 3-D deformation finds the correct A-P warp
    incidentally because there is no signal driving non-A-P
    deformation. The published recipes (Treiber 2016 / SDCFlows)
    assume brain-wide cost; cord-only is signal-starved.
    """
    work_dir.mkdir(parents=True, exist_ok=True)

    # Compute temporal mean BOLD
    bold_img = nib.load(bold_path)
    bold_data = bold_img.get_fdata()
    if bold_data.ndim == 4:
        mean_bold = bold_data.mean(axis=3)
    else:
        mean_bold = bold_data
    mean_path = work_dir / "mean_bold.nii.gz"
    nib.save(nib.Nifti1Image(mean_bold.astype(np.float32), bold_img.affine,
                             bold_img.header), mean_path)

    if anat_in_bold is None or not Path(anat_in_bold).exists():
        return {"status": "FAIL", "mode": "syn",
                "failure_message": "anat_in_bold missing (caller must resample)"}

    # Prefer the wider S3 funccrop cylinder over the tight cord seg —
    # cord-only mask starves SyN of signal (see audit history above).
    if bold_space_cord_mask is not None and bold_space_cord_mask.exists():
        syn_mask = bold_space_cord_mask
    else:
        syn_mask = work_dir / "cord_mask_in_bold.nii.gz"
        ok, out = _run_command([
            "flirt",
            "-in", str(cord_mask_path),
            "-ref", str(mean_path),
            "-applyxfm", "-usesqform",
            "-interp", "nearestneighbour",
            "-out", str(syn_mask),
        ])
        if not ok:
            return {"status": "FAIL", "mode": "syn",
                    "failure_message": f"flirt mask->bold failed: {out[:240]}"}

    syn_cfg = policy.get("distortion_correction", {}).get("syn", {})
    transform = syn_cfg.get("transform", "SyN[0.1,3,0]")
    shrink = syn_cfg.get("shrink", "4x2x1")
    smoothing = syn_cfg.get("smoothing", "2x1x0vox")
    metric_args = (
        f"MI[{anat_in_bold},{mean_path},1,{syn_cfg.get('bin_count', 32)}]"
    )
    out_prefix = work_dir / "syn_"

    cmd_reg = _ants_command([
        "antsRegistration",
        "--float",
        "--dimensionality", "3",
        "--metric", metric_args,
        "--transform", transform,
        "--convergence", "[40x20x0,1e-6,10]",
        "--shrink-factors", shrink,
        "--smoothing-sigmas", smoothing,
        "--masks", f"[{syn_mask},{syn_mask}]",
        "--output", str(out_prefix),
    ])
    ok, out = _run_command(cmd_reg)
    if not ok:
        return {"status": "FAIL", "mode": "syn",
                "failure_message": f"antsRegistration failed: {out[:240]}"}

    # Apply the warp to the 4D BOLD, keeping BOLD geometry as output grid.
    warp = f"{out_prefix}0Warp.nii.gz"
    cmd_apply = _ants_command([
        "antsApplyTransforms",
        "-d", "3", "-e", "3",
        "-i", str(bold_path),
        "-r", str(mean_path),
        "-t", warp,
        "-o", str(out_undistorted),
        "-n", "LanczosWindowedSinc",
    ])
    ok, out = _run_command(cmd_apply)
    if not ok:
        return {"status": "FAIL", "mode": "syn",
                "failure_message": f"antsApplyTransforms failed: {out[:240]}"}

    return {"status": "OK", "mode": "syn",
            "warp_path": warp}


# ---------------------------------------------------------------------------
# QC metrics
# ---------------------------------------------------------------------------


def _mutual_information(a: np.ndarray, b: np.ndarray, bins: int = 32) -> float:
    """Simple histogram-based MI for QC (joint vs marginal entropies)."""
    a = a.ravel(); b = b.ravel()
    finite = np.isfinite(a) & np.isfinite(b)
    a = a[finite]; b = b[finite]
    if a.size == 0:
        return 0.0
    H, _, _ = np.histogram2d(a, b, bins=bins)
    Pxy = H / max(H.sum(), 1)
    Px = Pxy.sum(axis=1, keepdims=True)
    Py = Pxy.sum(axis=0, keepdims=True)
    Pxy_safe = np.where(Pxy > 0, Pxy, 1)
    Px_safe = np.where(Px > 0, Px, 1)
    Py_safe = np.where(Py > 0, Py, 1)
    return float(np.sum(Pxy * np.log(Pxy_safe / (Px_safe * Py_safe))))


def _compute_qc(
    bold_before: Path,
    bold_after: Path,
    anat_path: Optional[Path],
) -> dict[str, Any]:
    """Mutual information before/after, retained as a secondary metric
    on qc.json (no longer plotted as the primary reportlet). The CoSpine
    geometric metrics (cord-Dice, A–P displacement) are the headline
    measures; see ``_compute_cospine_metrics``.

    `anat_path` must be in the same geometry as the BOLDs (i.e. anat
    already resampled to BOLD space — produced once by the caller). When
    shapes still mismatch we skip MI rather than report a garbage value.
    """
    a = nib.load(bold_before).get_fdata()
    b = nib.load(bold_after).get_fdata()
    mean_a = a.mean(axis=3) if a.ndim == 4 else a
    mean_b = b.mean(axis=3) if b.ndim == 4 else b

    metrics: dict[str, Any] = {
        "mean_before_voxels": int(np.isfinite(mean_a).sum()),
        "mean_after_voxels": int(np.isfinite(mean_b).sum()),
    }
    if anat_path is not None and Path(anat_path).exists():
        anat = nib.load(anat_path).get_fdata()
        if anat.shape == mean_a.shape:
            metrics["mi_before"] = _mutual_information(mean_a, anat)
            metrics["mi_after"] = _mutual_information(mean_b, anat)
            if metrics["mi_before"] > 0:
                metrics["mi_delta_pct"] = float(
                    (metrics["mi_after"] - metrics["mi_before"])
                    / metrics["mi_before"] * 100
                )
    return metrics


# ---------------------------------------------------------------------------
# CoSpine-style effectiveness metrics: per-slice A–P cord-centerline
# displacement and per-slice 2D cord-Dice (EPI ∩ anat), both Before and
# After distortion correction. See Wei et al., Sci Data 2025
# (CoSpine database) §"Slice-by-slice Y-axis displacement" and
# §"Spinal cord DSC".
#
# Pipeline (geometry-faithful, mode-agnostic):
#   1. Resample S2 anat cord_dseg → BOLD voxel grid via
#      `flirt -applyxfm -usesqform -interp nearestneighbour`. The header
#      sforms encode the rigid scanner→world mapping; this gives the
#      same anat-cord reference for both Before and After (S5 is in-grid,
#      so BOLD-before and BOLD-after share the voxel lattice).
#   2. Save mean BOLD Before/After, write them to disk.
#   3. Run `sct_deepseg sc_epi` on each mean BOLD → EPI cord seg in
#      BOLD geometry. (EPISeg; Banerjee et al. 2025, packaged in SCT 7.0+.)
#      CoSpine §Methods originally used sct_deepseg_sc -c t2s, but
#      that model undersegments certain cord-EPI sequences by ~8×.
#      sc_epi is the purpose-built EPI cord segmentation model and
#      matches anat-cord-mask ratios across the reg cohort.
#   4. Per Z-slice intersecting all three masks: compute Y-centroid of
#      each binary slice and the 2D Dice (EPI ∩ anat). Aggregate into
#      mean/std and a 3D Dice pooled across all evaluated voxels.
# ---------------------------------------------------------------------------


def _centroid_along(slice2d: np.ndarray, axis_in_3d: int) -> Optional[float]:
    """Voxel-coord centroid of a binary 2D slice along the given 3D axis.

    The 2D slice is ``mask[:, :, z]``, so for a 3D ``axis_in_3d``:
      - 0 → axis 0 of the 2D slice
      - 1 → axis 1 of the 2D slice
      - 2 → not applicable (this axis is sliced away)
    """
    if slice2d.sum() <= 0:
        return None
    if axis_in_3d not in (0, 1):
        # Slice was already taken along Z; AP must be axis 0 or 1.
        return None
    idx = np.nonzero(slice2d > 0)
    target = idx[axis_in_3d]
    if target.size == 0:
        return None
    return float(target.mean())


def _dice_2d(a: np.ndarray, b: np.ndarray) -> Optional[float]:
    sa = int((a > 0).sum())
    sb = int((b > 0).sum())
    if sa + sb == 0:
        return None
    inter = int(((a > 0) & (b > 0)).sum())
    return float(2.0 * inter / (sa + sb))


def _sct_register_rigid(
    anat_intensity: Path,
    bold_mean: Path,
    anat_cord_seg: Path,
    bold_cord_seg: Path,
    work_dir: Path,
) -> Optional[Path]:
    """Cord-aware rigid registration via SCT (CoSpine-equivalent T1→EPI).

    CoSpine §Registration uses ``FLIRT`` 6-DOF for the T1→EPI step. With
    cord-cropped inputs FLIRT's intensity cost is dominated by the air
    around the cord and frequently converges to a wildly rotated
    solution. SCT's ``sct_register_multimodal`` with
    ``-param step=1,type=seg,algo=rigid`` uses the cord segs themselves
    as the registration cost — robust on cord-cropped data and matches
    the registration recipe S6 already uses for func→anat.

    Outputs are emitted in ``work_dir``:
      - ``anat_in_bold.nii.gz``: warped anat intensity
      - ``warp_anat2bold.nii.gz``: forward warp (anat → bold space)

    Returns the warp path on success, else None.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    warp = (work_dir / "warp_anat2bold.nii.gz").resolve()
    ok, _ = _run_command([
        "sct_register_multimodal",
        "-i", str(anat_intensity),
        "-d", str(bold_mean),
        "-iseg", str(anat_cord_seg),
        "-dseg", str(bold_cord_seg),
        "-param", "step=1,type=seg,algo=rigid,metric=MeanSquares,iter=20",
        "-ofolder", str(work_dir),
        "-o", str((work_dir / "anat_in_bold.nii.gz").resolve()),
        # sct's -owarp writes to CWD when given a bare filename; pass an
        # absolute path so the warp lands inside ``work_dir``.
        "-owarp", str(warp),
        "-x", "linear",
    ])
    return warp if (ok and warp.exists()) else None


def _sct_apply_warp_nn(
    src: Path, ref: Path, warp: Path, out: Path,
) -> bool:
    """Apply an SCT warp to a binary mask with nearest-neighbour interp."""
    ok, _ = _run_command([
        "sct_apply_transfo",
        "-i", str(src),
        "-d", str(ref),
        "-w", str(warp),
        "-x", "nn",
        "-o", str(out),
    ])
    return ok and out.exists()


def _smooth_trace(y: list[float], window: int = 5, poly: int = 2) -> list[float]:
    """Savitzky-Golay smoothing of a 1-D per-slice trace.

    Per-slice cord-centroid Y(z) carries ~0.3 mm sampling jitter from
    finite voxels in the cord disc (cord is ~5 mm diameter, in-plane
    ~1 mm → 12–20 voxels per slice, centroid stddev ≈
    diameter/√(12·N) ≈ 0.3 mm). Polynomial smoothing across z removes
    this without flattening real distortion variation, which has a
    spatial scale of ~5–10 slices (the B0 field varies smoothly with
    Z). NaN-preserving: only finite entries are smoothed; gaps stay NaN.
    """
    arr = np.asarray(y, dtype=float)
    valid = np.isfinite(arr)
    if valid.sum() < max(window, poly + 2):
        return arr.tolist()
    try:
        from scipy.signal import savgol_filter
    except Exception:
        return arr.tolist()
    n = int(valid.sum())
    w = min(window if window % 2 else window + 1, n)
    if w % 2 == 0:
        w -= 1
    if w <= poly:
        return arr.tolist()
    smoothed = arr.copy()
    smoothed[valid] = savgol_filter(arr[valid], w, poly)
    return smoothed.tolist()


def _sct_deepseg_cord(
    mean_path: Path, out_seg: Path, work_dir: Path,
) -> bool:
    """Run sct_deepseg with the EPI-specific model on a 3D mean BOLD
    to produce a cord mask in the same geometry. Returns True on success.

    We use ``sct_deepseg sc_epi`` (EPISeg; Banerjee et al. 2025) rather than
    the older ``sct_deepseg_sc -c t2s``. On the reg cohort the old
    model severely undersegments the cord on certain EPIs
    (ds004616_handgrasp had only ~200 cord voxels vs ~1800 from the
    anat reference — 8× too few — driving cohort FAILs from
    spuriously low Dice values). sc_epi was trained specifically on
    cord-EPI data and matches the anat ratio across the cohort
    (handgrasp goes from 219 → 1081 cord voxels with the new model;
    other datasets are unaffected). Audit reference: S5 WARN/FAIL
    investigation 2026-05-27.
    """
    work_dir.mkdir(parents=True, exist_ok=True)
    ok, out = _run_command([
        "sct_deepseg", "sc_epi",
        "-i", str(mean_path),
        "-o", str(out_seg),
    ])
    return ok and out_seg.exists()


def _compute_cospine_metrics(
    bold_before: Path,
    bold_after: Path,
    anat_intensity_path: Optional[Path],
    anat_cord_mask_path: Optional[Path],
    work_dir: Path,
    min_voxels_per_slice: int = 5,
    smooth_window: int = 5,
    smooth_poly_order: int = 2,
    vertebral_labels_path: Optional[Path] = None,
    cord_roi_max_level: Optional[int] = None,
) -> dict[str, Any]:
    """Per-Z A–P cord-centerline displacement and 2D cord-Dice, Before
    and After distortion correction. Closely follows CoSpine
    (Wei et al., Sci Data 2025): real FLIRT 6-DOF rigid registration of
    the anat to mean-BOLD-after using normmi cost, sct_deepseg_sc for
    EPI cord segs on both Mean BOLD Before and After, and per-slice
    centroid comparisons after polynomial smoothing of the Y(z) traces
    to suppress finite-sampling jitter (cord disc is only ~12–20 voxels
    per slice, so raw centroids carry ~0.3 mm shot noise).

    The 3D pooled Dice matches CoSpine's ``sct_dice_coefficient`` use
    (which is what they report in Figure 3 / Table 1); the per-slice 2D
    Dice we add is supplementary diagnostic and shown only in the plot.

    Returns a flat dict ready to merge into qc.json metrics. When inputs
    are missing or sct_deepseg_sc / FLIRT fails, the dict carries a
    single ``cospine_skip_reason`` key.
    """
    out: dict[str, Any] = {}
    work_dir.mkdir(parents=True, exist_ok=True)
    if anat_cord_mask_path is None or not Path(anat_cord_mask_path).exists():
        out["cospine_skip_reason"] = "anat cord mask unavailable"
        return out
    if anat_intensity_path is None or not Path(anat_intensity_path).exists():
        out["cospine_skip_reason"] = "anat intensity image unavailable"
        return out

    # 1. Mean BOLDs in BOLD geometry (separate files for FLIRT ref and
    # for the Before/After deepsegs).
    img_a = nib.load(bold_after)
    da = img_a.get_fdata()
    mean_a = da.mean(axis=3) if da.ndim == 4 else da
    mean_a_path = work_dir / "bold_after_mean.nii.gz"
    nib.save(nib.Nifti1Image(mean_a.astype(np.float32),
                              img_a.affine, img_a.header), mean_a_path)

    img_b = nib.load(bold_before)
    db = img_b.get_fdata()
    mean_b = db.mean(axis=3) if db.ndim == 4 else db
    mean_b_path = work_dir / "bold_before_mean.nii.gz"
    nib.save(nib.Nifti1Image(mean_b.astype(np.float32),
                              img_b.affine, img_b.header), mean_b_path)

    # 2. EPI cord segs via sct_deepseg_sc on both Mean BOLD Before and After.
    #    BOLD-after seg is also the destination cord seg for the
    #    SCT rigid registration below.
    bold_cord_b = work_dir / "bold_before_cord_seg.nii.gz"
    bold_cord_a = work_dir / "bold_after_cord_seg.nii.gz"
    seg_work = work_dir / "deepseg"
    if not _sct_deepseg_cord(mean_b_path, bold_cord_b, seg_work / "before"):
        out["cospine_skip_reason"] = "sct_deepseg_sc failed on BOLD-before"
        return out
    if not _sct_deepseg_cord(mean_a_path, bold_cord_a, seg_work / "after"):
        out["cospine_skip_reason"] = "sct_deepseg_sc failed on BOLD-after"
        return out
    epi_b = nib.load(bold_cord_b).get_fdata() > 0
    epi_a = nib.load(bold_cord_a).get_fdata() > 0

    # 3. Cord-aware rigid registration: anat → BOLD-after, driven by
    # cord-seg cost. The corrected mean BOLD is the geometrically
    # faithful reference. The resulting warp is applied to anat cord_dseg
    # with NN to land the ground-truth cord mask in BOLD voxel grid.
    warp = _sct_register_rigid(
        anat_intensity=Path(anat_intensity_path),
        bold_mean=mean_a_path,
        anat_cord_seg=Path(anat_cord_mask_path),
        bold_cord_seg=bold_cord_a,
        work_dir=work_dir / "register",
    )
    if warp is None:
        out["cospine_skip_reason"] = (
            "sct_register_multimodal (anat→BOLD rigid) failed")
        return out

    anat_cord_in_bold = work_dir / "anat_cord_dseg_in_bold.nii.gz"
    if not _sct_apply_warp_nn(Path(anat_cord_mask_path), mean_a_path,
                               warp, anat_cord_in_bold):
        out["cospine_skip_reason"] = (
            "sct_apply_transfo on anat cord_dseg failed")
        return out
    anat_arr = nib.load(anat_cord_in_bold).get_fdata() > 0
    if anat_arr.sum() == 0:
        out["cospine_skip_reason"] = "registered anat cord mask is empty"
        return out

    # Vertebral-level ROI bound: a whole-CNS (brain+cord) acquisition drags the
    # cord ROI down past the cervical cord into the lung-adjacent thoracic cord,
    # where susceptibility distortion is uncorrectable without a fieldmap (per-
    # slice A-P displacement of 10-17 mm vs ~0.4 mm in the cervical cord). That
    # caudal tail drags the run-level metric over the threshold even though the
    # cervical correction is excellent. We warp the S2 vertebral labels into
    # BOLD space (same warp as the anat cord mask) and exclude Z slices whose
    # vertebral level exceeds ``cord_roi_max_level`` (e.g. T1 → drop T2+). For
    # cervical-only acquisitions all slices are <= the cutoff, so this is a
    # no-op. Excluded slices are reported, not silently dropped.
    excluded_z: set[int] = set()
    n_z_full = anat_arr.shape[2]
    if (cord_roi_max_level is not None and vertebral_labels_path is not None
            and Path(vertebral_labels_path).exists()):
        vert_in_bold = work_dir / "vertebral_labels_in_bold.nii.gz"
        if _sct_apply_warp_nn(Path(vertebral_labels_path), mean_a_path,
                              warp, vert_in_bold):
            vlab = nib.load(vert_in_bold).get_fdata().astype(int)
            for z in range(min(n_z_full, vlab.shape[2])):
                sl = vlab[:, :, z]
                nz = sl[sl > 0]
                if nz.size == 0:
                    continue  # no level info for this slice -> keep it
                # dominant (most frequent) vertebral level on this slice
                levels, counts = np.unique(nz, return_counts=True)
                level = int(levels[int(np.argmax(counts))])
                if level > cord_roi_max_level:
                    excluded_z.add(z)
            out["cord_roi_max_level"] = int(cord_roi_max_level)
            out["n_slices_excluded_caudal"] = len(excluded_z)
        else:
            out["cord_roi_bound_skip_reason"] = "vertebral-label warp failed"

    # Voxel size along Y (AP) from BOLD header. Assumption: data is in
    # RPI/RAS (axis 1 = AP). The pipeline standardizes to RPI in S2; we
    # log a warning if the BOLD affine indicates otherwise.
    try:
        axcodes = nib.orientations.aff2axcodes(img_a.affine)
        ap_axis = next((i for i, c in enumerate(axcodes) if c in ("A", "P")), 1)
    except Exception:
        ap_axis = 1
        axcodes = ("R", "P", "I")
    zooms = img_a.header.get_zooms()[:3]
    voxsize_y_mm = float(zooms[ap_axis]) if len(zooms) > ap_axis else 1.0

    # 4. Per-Z centroid traces. Restrict to Z indices where the anat
    # reference has ≥ min_voxels_per_slice cord voxels; otherwise the
    # centroid is sampling-dominated.
    n_z = anat_arr.shape[2]
    y_anat = np.full(n_z, np.nan, dtype=float)
    y_b = np.full(n_z, np.nan, dtype=float)
    y_a = np.full(n_z, np.nan, dtype=float)
    for z in range(n_z):
        if z in excluded_z:
            continue  # caudal/thoracic slice beyond the cervical ROI cutoff
        a_sl = anat_arr[:, :, z]
        b_sl = epi_b[:, :, z]
        a2_sl = epi_a[:, :, z]
        if int(a_sl.sum()) >= min_voxels_per_slice:
            y_anat[z] = _centroid_along(a_sl, ap_axis)
        if int(b_sl.sum()) >= min_voxels_per_slice:
            y_b[z] = _centroid_along(b_sl, ap_axis)
        if int(a2_sl.sum()) >= min_voxels_per_slice:
            y_a[z] = _centroid_along(a2_sl, ap_axis)

    # Polynomial smoothing along Z, NaN-preserving. This removes finite-
    # voxel sampling jitter while preserving distortion variation, which
    # has a spatial scale of several slices.
    y_anat_s = np.asarray(_smooth_trace(y_anat.tolist(), smooth_window, smooth_poly_order))
    y_b_s = np.asarray(_smooth_trace(y_b.tolist(), smooth_window, smooth_poly_order))
    y_a_s = np.asarray(_smooth_trace(y_a.tolist(), smooth_window, smooth_poly_order))

    # 5. Per-slice displacement + Dice on the Z range where the anat
    # reference and at least one of the EPI segs is valid.
    per_z: list[int] = []
    disp_b: list[float] = []
    disp_a: list[float] = []
    dice_b: list[float] = []
    dice_a: list[float] = []
    inter_b = 0
    inter_a = 0
    sum_anat = 0
    sum_b = 0
    sum_a = 0
    for z in range(n_z):
        if not np.isfinite(y_anat_s[z]):
            continue
        if not (np.isfinite(y_b_s[z]) or np.isfinite(y_a_s[z])):
            continue
        per_z.append(int(z))
        disp_b.append(abs(y_b_s[z] - y_anat_s[z]) * voxsize_y_mm
                      if np.isfinite(y_b_s[z]) else float("nan"))
        disp_a.append(abs(y_a_s[z] - y_anat_s[z]) * voxsize_y_mm
                      if np.isfinite(y_a_s[z]) else float("nan"))
        a_sl = anat_arr[:, :, z]
        b_sl = epi_b[:, :, z]
        a2_sl = epi_a[:, :, z]
        d2_b = _dice_2d(a_sl, b_sl)
        d2_a = _dice_2d(a_sl, a2_sl)
        dice_b.append(d2_b if d2_b is not None else 0.0)
        dice_a.append(d2_a if d2_a is not None else 0.0)
        sum_anat += int(a_sl.sum())
        sum_b += int(b_sl.sum())
        sum_a += int(a2_sl.sum())
        inter_b += int((a_sl & b_sl).sum())
        inter_a += int((a_sl & a2_sl).sum())

    if not per_z:
        out["cospine_skip_reason"] = (
            "no Z slices with both anat and EPI cord coverage above the "
            f"{min_voxels_per_slice}-voxel-per-slice floor")
        return out

    db_arr = np.asarray(disp_b, dtype=float)
    da_arr = np.asarray(disp_a, dtype=float)
    dice_b_arr = np.asarray(dice_b, dtype=float)
    dice_a_arr = np.asarray(dice_a, dtype=float)

    def _fmean(a: np.ndarray) -> Optional[float]:
        v = a[np.isfinite(a)]
        return float(v.mean()) if v.size else None

    def _fmax(a: np.ndarray) -> Optional[float]:
        v = a[np.isfinite(a)]
        return float(v.max()) if v.size else None

    def _fmin(a: np.ndarray) -> Optional[float]:
        v = a[np.isfinite(a)]
        return float(v.min()) if v.size else None

    d3b = (2.0 * inter_b / (sum_anat + sum_b)
           if (sum_anat + sum_b) > 0 else None)
    d3a = (2.0 * inter_a / (sum_anat + sum_a)
           if (sum_anat + sum_a) > 0 else None)

    out["per_slice_z"] = per_z
    out["displacement_before_mm"] = db_arr.tolist()
    out["displacement_after_mm"] = da_arr.tolist()
    out["displacement_mean_before_mm"] = _fmean(db_arr)
    out["displacement_mean_after_mm"] = _fmean(da_arr)
    out["displacement_max_after_mm"] = _fmax(da_arr)
    out["displacement_delta_mm"] = (
        out["displacement_mean_after_mm"] - out["displacement_mean_before_mm"]
        if (out["displacement_mean_after_mm"] is not None
            and out["displacement_mean_before_mm"] is not None)
        else None
    )
    out["dice_per_slice_before"] = dice_b_arr.tolist()
    out["dice_per_slice_after"] = dice_a_arr.tolist()
    out["dice_mean_before"] = _fmean(dice_b_arr)
    out["dice_mean_after"] = _fmean(dice_a_arr)
    out["dice_min_after"] = _fmin(dice_a_arr)
    out["dice_3d_before"] = d3b
    out["dice_3d_after"] = d3a
    out["dice_delta"] = (
        out["dice_mean_after"] - out["dice_mean_before"]
        if (out["dice_mean_after"] is not None
            and out["dice_mean_before"] is not None)
        else None
    )
    out["voxsize_y_mm"] = voxsize_y_mm
    out["n_slices_evaluated"] = len(per_z)
    out["orient_axcodes"] = "".join(axcodes)
    out["ap_axis_index"] = int(ap_axis)
    out["smooth_window"] = int(smooth_window)
    out["smooth_poly_order"] = int(smooth_poly_order)
    out["min_voxels_per_slice"] = int(min_voxels_per_slice)
    return out


def mode_after_topup_failure(fallback_mode: str) -> str:
    """The mode for a run whose topup failed: the same as for a run without a reversed-PE
    pair, so SyN runs only when `fallback_mode: syn` asks for it."""
    return fallback_mode if fallback_mode in ("syn", "none") else "none"


def _classify_run_status(metrics: dict, mode: str, thresholds: dict) -> tuple[str, list[str]]:
    """PASS / WARN / FAIL on the CoSpine-style geometric metrics.

    Headline gates (After distortion correction):
      - cord ``dice_mean_after`` ≥ ``pass_dice_min`` and ≥ Before − ε
      - per-slice ``displacement_mean_after_mm`` ≤
        ``pass_displacement_max_mm`` and ≤ Before + ε
    Plus the legacy MI sanity check (a catastrophic drop fails
    outright only when geometric metrics also disagree).

    Mode (topup / syn) is recorded on the run. Geometric Dice +
    displacement decide PASS/WARN/FAIL for every mode (the 2026-05-28
    SyN-always-WARN rule was removed as too conservative given empirical
    Dice 0.72-0.87 / disp 0.33-0.71 mm on SyN-fallback runs). The one
    mode-aware exception (2026-06-23): the displacement bands were
    calibrated on TOPUP data, and image-based SyN (no fieldmap) cannot
    reach TopUp quality. So a SyN run that exceeds the displacement
    ceiling *but whose cord still registered* (Dice passed the warn
    floor) is flagged "distortion-limited" (WARN, kept) rather than
    hard-FAILed — the limitation is acquisition-side (no reverse-PE
    pair), and the reliable upper-cervical levels remain usable. Gated
    by ``syn_displacement_distortion_limited`` (default true). TopUp
    keeps the hard FAIL.

    When the CoSpine metrics could not be computed (anat unavailable),
    fall back to MI gating alone so the step still meaningfully runs.
    """
    reasons: list[str] = []

    # Catastrophic MI drop: fail outright regardless of mode, BUT only
    # when the CoSpine geometric metrics also agree the correction
    # hurt. MI on cord-cropped data is dominated by background air and
    # can drop spuriously when distortion correction is in fact
    # geometrically correct (observed on ds005883_cospine_pain topup:
    # MI −12.9% while Dice +0.07 and displacement 1.90 → 0.60 mm).
    # The geometric metrics are the ground truth; MI is a backup
    # signal only when geometry isn't available.
    # Passthrough: the step was asked to correct nothing, so it cannot fail for
    # leaving distortion in place — the gates below all score a CORRECTION, and
    # applying them here would FAIL a run for honestly reporting the distortion
    # it still carries. `none` always WARNs (never PASS, never FAIL): the run did
    # exactly what was asked, and QC's job is to state how distorted the data is
    # so a PASS can never be read as "undistorted". See audit-v3.
    if mode == "none":
        disp_a = metrics.get("displacement_mean_after_mm")
        dice_a = metrics.get("dice_mean_after")
        parts = ["distortion measured, not corrected (mode=none)"]
        if disp_a is not None:
            parts.append(f"cord A–P displacement {disp_a:.2f} mm")
        if dice_a is not None:
            parts.append(f"cord Dice {dice_a:.2f}")
        return "WARN", [" — ".join(parts)]

    mi_delta = metrics.get("mi_delta_pct")
    dice_delta = metrics.get("dice_delta")
    disp_delta = metrics.get("displacement_delta_mm")
    mi_drop_threshold = -thresholds.get("fail_mi_max_drop_pct", 10.0)
    geometry_improved = (
        (dice_delta is not None and dice_delta > 0)
        or (disp_delta is not None and disp_delta < 0)
    )
    if (mi_delta is not None and mi_delta < mi_drop_threshold
            and not geometry_improved):
        return "FAIL", [f"MI dropped {mi_delta:.1f}% > 10% and "
                        f"geometric metrics did not improve"]

    skip = metrics.get("cospine_skip_reason")
    if skip:
        # Audit-v2 Finding 4: when CoSpine geometric metrics couldn't
        # compute, we have no geometric evidence of correction quality.
        # MI alone (dominated by background air on cord-cropped data)
        # is not a sufficient PASS criterion — force at least WARN.
        reasons.append(f"CoSpine metrics skipped: {skip}")
        if mi_delta is not None and mi_delta < 0:
            reasons.append(f"MI did not improve ({mi_delta:+.1f}%)")
        else:
            reasons.append("MI delta is not a geometric quality signal")
    else:
        dice_a = metrics.get("dice_mean_after")
        dice_b = metrics.get("dice_mean_before")
        disp_a = metrics.get("displacement_mean_after_mm")
        disp_b = metrics.get("displacement_mean_before_mm")
        pass_dice = float(thresholds.get("pass_dice_min", 0.50))
        warn_dice = float(thresholds.get("warn_dice_min", 0.30))
        pass_disp = float(thresholds.get("pass_displacement_max_mm", 1.0))
        warn_disp = float(thresholds.get("warn_displacement_max_mm", 2.0))
        eps_dice = float(thresholds.get("epsilon_dice", 0.02))
        eps_disp = float(thresholds.get("epsilon_displacement_mm", 0.2))

        if dice_a is None or disp_a is None:
            reasons.append("CoSpine metrics incomplete")
        else:
            if dice_a < warn_dice:
                return "FAIL", [f"cord Dice after = {dice_a:.2f} < "
                                f"warn floor {warn_dice:.2f}"]
            if disp_a > warn_disp:
                # Mode-aware ceiling. The displacement bands were calibrated on
                # TOPUP data (post-TopUp ~0.13 mm); image-based SyN (no fieldmap,
                # no reverse-PE pair) physically cannot reach TopUp quality,
                # especially on whole-CNS acquisitions where the lung-adjacent
                # lower cord (C6-T2) is uncorrectable. When the cord still
                # REGISTERED (Dice passed the gate above), flag a SyN run as
                # distortion-limited (WARN, kept) rather than FAIL — the
                # reliable upper-cervical levels remain usable, and the failure
                # is acquisition-side (request reverse-PE), not a pipeline bug.
                if (mode == "syn"
                        and bool(thresholds.get(
                            "syn_displacement_distortion_limited", True))):
                    reasons.append(
                        f"distortion-limited (SyN fallback, no fieldmap): cord "
                        f"A–P displacement after = {disp_a:.2f} mm > "
                        f"{warn_disp:.2f} mm ceiling — fieldmap-less SDC cannot "
                        f"fully correct; upper-cervical levels remain reliable")
                else:
                    return "FAIL", [f"cord A–P displacement after = "
                                    f"{disp_a:.2f} mm > warn ceiling "
                                    f"{warn_disp:.2f} mm"]
            if dice_a < pass_dice:
                reasons.append(f"cord Dice after = {dice_a:.2f} < pass "
                               f"floor {pass_dice:.2f}")
            if disp_a > pass_disp:
                reasons.append(f"cord A–P displacement after = "
                               f"{disp_a:.2f} mm > pass ceiling "
                               f"{pass_disp:.2f} mm")
            if dice_b is not None and dice_a < dice_b - eps_dice:
                reasons.append(f"cord Dice degraded ({dice_b:.2f} → "
                               f"{dice_a:.2f})")
            if disp_b is not None and disp_a > disp_b + eps_disp:
                reasons.append(f"cord A–P displacement increased "
                               f"({disp_b:.2f} → {disp_a:.2f} mm)")

    # Mode is captured in the run's `mode` field and surfaced in every
    # reportlet's subtitle; downstream consumers can filter SyN-mode
    # runs themselves if they want extra caution. The metric gates above
    # (geometric Dice + A-P displacement, with the MI catastrophic drop
    # check) decide PASS/WARN/FAIL for every mode now. Prior SyN-always-
    # WARN rule removed 2026-05-28 — empirically the SyN-fallback runs
    # achieve Dice 0.72-0.87 / disp 0.33-0.71 mm on the reg cohort,
    # comfortably above the PASS thresholds.
    return "PASS" if not reasons else "WARN", reasons


# ---------------------------------------------------------------------------
# Public per-run entry
# ---------------------------------------------------------------------------


@timed_step
def run_S5_func_distortion_correction(
    bold_path: Path,
    bold_run: dict,
    fmap_runs: list[dict],
    bids_root: Path,
    cord_mask_path: Optional[Path],
    anat_path: Optional[Path],
    out_dir: Path,
    work_dir: Path,
    dataset_key: str,
    policy: dict[str, Any],
    vertebral_labels_path: Optional[Path] = None,
) -> dict[str, Any]:
    """Run distortion correction for a single BOLD run.

    Returns a qc-style dict with status, mode, metrics, failure_reasons,
    reportlets (relative-to-out_dir paths).
    """
    step_code = "S5_func_distortion_correction"
    subject_raw = bold_run.get("subject") or ""
    session_raw = bold_run.get("session")
    # subject sometimes arrives bare ("02") and sometimes already prefixed
    # ("sub-02") depending on which orchestrator produced bold_run.
    subject = subject_raw[4:] if str(subject_raw).startswith("sub-") else subject_raw
    session = None
    if session_raw:
        session = (str(session_raw)[4:] if str(session_raw).startswith("ses-")
                   else session_raw)
    run_id = Path(bold_run["path"]).name.replace("_bold.nii.gz", "").replace("_bold.nii", "")

    # Output paths
    if session:
        func_dir = out_dir / "derivatives" / "spineprep" / f"sub-{subject}" / f"ses-{session}" / "func"
    else:
        func_dir = out_dir / "derivatives" / "spineprep" / f"sub-{subject}" / "func"
    func_dir.mkdir(parents=True, exist_ok=True)
    prefix = run_id  # already includes subject/session/task entities
    out_undistorted = func_dir / f"{prefix}_desc-undistorted_bold.nii.gz"

    s5_work_dir = work_dir / step_code / run_id
    s5_work_dir.mkdir(parents=True, exist_ok=True)

    # Locate a BOLD-space cord mask (S3.1's funccrop_mask) — used by SyN and
    # by the reportlet. The anat-space cord_mask_path from S2 is the wrong
    # geometry for both. Search local work first, then the chained
    # workfolder, then the project-relative chain.
    bold_space_cord_mask = None
    project_root = out_dir.parent.parent if out_dir.name.startswith("wf_") \
        else Path.cwd()
    rel = Path("runs") / "S3_func_init_and_crop" / run_id / "funccrop_mask.nii.gz"
    for cand in (
        out_dir / "work" / "S3_func_init_and_crop" / run_id / "funccrop_mask.nii.gz",
        project_root / "work" / "done" / chain_scope(out_dir) / "S3" / rel,
        Path("work") / "done" / chain_scope(out_dir) / "S3" / rel,
    ):
        if cand.exists():
            bold_space_cord_mask = cand
            break

    # Resample anat into BOLD geometry once — both SyN (fixed image) and the
    # QC MI metric need them in the same grid. Without this, _compute_qc
    # falls through the anat.shape == mean.shape gate and reports
    # "MI not computed" on every run. flirt -applyxfm -usesqform uses the
    # sform/qform to compute the rigid mapping, then resamples (cheap).
    anat_in_bold: Optional[Path] = None
    if anat_path is not None and Path(anat_path).exists():
        bold_mean_ref = s5_work_dir / "bold_mean_ref.nii.gz"
        bimg = nib.load(bold_path)
        bdat = bimg.get_fdata()
        bmean = bdat.mean(axis=3) if bdat.ndim == 4 else bdat
        nib.save(nib.Nifti1Image(bmean.astype(np.float32), bimg.affine,
                                 bimg.header), bold_mean_ref)
        anat_resampled = s5_work_dir / "anat_in_bold.nii.gz"
        ok, _ = _run_command([
            "flirt",
            "-in", str(anat_path),
            "-ref", str(bold_mean_ref),
            "-applyxfm", "-usesqform",
            "-interp", "trilinear",
            "-out", str(anat_resampled),
        ])
        if ok and anat_resampled.exists():
            anat_in_bold = anat_resampled

    # Mode selection (orchestrator already passes filtered fmap_runs)
    from .mode import select_mode
    dc_cfg = policy.get("distortion_correction", {}) or {}
    fallback_mode = dc_cfg.get("fallback_mode", "none")
    mode, eligible_fmaps = select_mode(bold_run, fmap_runs, fallback_mode=fallback_mode)
    prefer = dc_cfg.get("prefer_mode", "auto")
    if prefer in ("topup", "syn", "none"):
        mode = prefer
        if prefer != "topup":
            eligible_fmaps = []
    # Remember what the data made us *eligible* for, before any fall-through. The
    # run record exposes both so a topup->syn fallback is visible,
    # not silently relabelled as a plain SyN run.
    selected_mode = mode

    # Dispatch
    topup_failure = None
    if mode == "topup":
        modeinfo = _run_topup(
            bold_path=bold_path,
            fmap_runs=eligible_fmaps,
            bids_root=bids_root,
            bold_run=bold_run,
            work_dir=s5_work_dir,
            out_undistorted=out_undistorted,
            policy=policy,
        )
        # Topup may legitimately fail when BOLD PE doesn't match fmap
        # axis (audit-v2 Finding 5). The run then gets what a run without a
        # pair gets: `fallback_mode` (none by default; SyN is opt-in). The
        # topup error is kept in the run record.
        if modeinfo.get("status") != "OK":
            topup_failure = modeinfo.get("failure_message", "<no message>")
            mode = mode_after_topup_failure(fallback_mode)
            print(f"[S5 dispatcher] topup FAILED on {run_id}, using {mode}: "
                  f"{topup_failure}", flush=True)

    if mode == "none":
        # Passthrough: MEASURE distortion, correct nothing.
        #
        # This is not a degraded setting — it is the cord field's own default.
        # Most cord fMRI performs no retrospective SDC, addressing distortion at
        # acquisition instead (z-shimming: Eippert 2017, Kaptan 2023; cord-focused
        # shim: Kinany 2022; distortion-resistant readout: Powers 2018). Oliva
        # 2025 had reversed-PE data in hand and still corrected only the brain.
        # The geometric metrics below are computed exactly as for the corrected
        # modes, so a `none` run reports how distorted it IS — which is the
        # number the field actually publishes — while shipping the BOLD
        # untouched. See .claude/specs/s5-algorithm-audit-v3.md.
        out_undistorted.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(str(bold_path), str(out_undistorted))
        modeinfo = {
            "status": "OK",
            "mode": "none",
            "note": "passthrough: distortion measured, not corrected",
        }
        if selected_mode == "topup":
            modeinfo["note"] += f"; topup failed: {topup_failure}"

    if mode == "syn":
        if cord_mask_path is None or anat_path is None:
            return {
                "status": "FAIL",
                "mode": "syn",
                "step_code": step_code,
                "dataset_key": dataset_key,
                "subject": subject,
                "session": session,
                "run_id": run_id,
                "failure_message": "SyN mode requires cord_mask + anat_path",
                "failure_reasons": ["missing inputs for SyN"],
                "reportlets": {},
            }
        modeinfo = _run_syn(
            bold_path=bold_path,
            anat_path=anat_path,
            cord_mask_path=cord_mask_path,
            work_dir=s5_work_dir,
            out_undistorted=out_undistorted,
            policy=policy,
            bold_space_cord_mask=bold_space_cord_mask,
            anat_in_bold=anat_in_bold,
            bold_run=bold_run,
        )

    if modeinfo.get("status") != "OK":
        return {
            "status": "FAIL",
            "mode": mode,
            "step_code": step_code,
            "dataset_key": dataset_key,
            "subject": subject,
            "session": session,
            "run_id": run_id,
            "failure_message": modeinfo.get("failure_message"),
            "failure_reasons": [modeinfo.get("failure_message", "unknown")],
            "reportlets": {},
        }

    # QC metrics. Use anat_in_bold so MI compares matched-geometry volumes;
    # fall back to anat_path only as a defensive last resort (which will
    # short-circuit inside _compute_qc on the shape check, as before).
    qc_anat = anat_in_bold if anat_in_bold is not None else anat_path
    metrics = _compute_qc(bold_path, out_undistorted, qc_anat)

    # CoSpine-style geometric effectiveness metrics (cord-Dice + per-slice
    # A–P cord-centerline displacement). Recipe v2: real FLIRT 6-DOF
    # rigid registration of anat (intensity) → mean-BOLD-after (cost
    # normmi); apply the .mat to anat cord_dseg with NN. v1 used
    # `-applyxfm -usesqform` (header only), which left 1–3 mm sform
    # offset as common-mode noise on per-slice Y(z) traces.
    cospine_thresholds = policy.get("qc_thresholds", {})
    cospine = _compute_cospine_metrics(
        bold_before=bold_path,
        bold_after=out_undistorted,
        anat_intensity_path=anat_path,
        anat_cord_mask_path=cord_mask_path,
        work_dir=s5_work_dir / "cospine",
        min_voxels_per_slice=int(cospine_thresholds.get(
            "cospine_min_voxels_per_slice", 5)),
        smooth_window=int(cospine_thresholds.get(
            "cospine_smooth_window", 5)),
        smooth_poly_order=int(cospine_thresholds.get(
            "cospine_smooth_poly_order", 2)),
        vertebral_labels_path=vertebral_labels_path,
        cord_roi_max_level=cospine_thresholds.get("cord_roi_max_level"),
    )
    metrics.update(cospine)

    thresholds = policy.get("qc_thresholds", {})
    status, reasons = _classify_run_status(metrics, mode, thresholds)
    # Record any mode fall-through (topup -> syn) so the QC trail is truthful
    # about which correction actually ran versus what the data implied.
    if mode != selected_mode:
        reasons.append(
            f"distortion mode fell back from {selected_mode} to {mode}")

    # Save funcref (temporal mean) for downstream chain consumers
    mean_path = func_dir / f"{prefix}_desc-undistorted_funcref.nii.gz"
    img = nib.load(out_undistorted)
    data = img.get_fdata()
    mean = data.mean(axis=3) if data.ndim == 4 else data
    nib.save(nib.Nifti1Image(mean.astype(np.float32), img.affine, img.header), mean_path)

    # Render reportlets (PNG figures) — CoSpine recipe (Sci Data 2025):
    # per-slice A–P displacement + per-slice 2D cord-Dice. Replaces the
    # earlier qualitative axial montage + MI bar.
    figures_dir = func_dir.parent / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)

    from .reportlets import (
        render_s5_cord_dice_per_slice,
        render_s5_distortion_effectiveness,
        render_s5_slice_displacement,
    )

    disp_path = figures_dir / f"{prefix}_desc-S5_slice_displacement.png"
    dice_path = figures_dir / f"{prefix}_desc-S5_cord_dice_per_slice.png"
    effect_path = figures_dir / f"{prefix}_desc-S5_distortion_effectiveness.png"
    # mode="none" applies NO correction, so S5 ships NO reportlets for that run.
    # All three are correction diagnostics: the effectiveness panel would show
    # Before against an identical After, and the two per-slice traces would draw
    # a curve against its own duplicate. A step that did not act should not
    # illustrate an action. The distortion it MEASURED still reaches the report
    # through the qc.json metrics and the distortion-limited WARN.
    corrected = (mode != "none")
    if corrected:
        try:
            render_s5_slice_displacement(metrics, disp_path, mode)
        except Exception as e:
            # Don't fail the whole run on a viz hiccup; status still reflects metrics
            reasons.append(f"slice_displacement render failed: {e}")
        try:
            render_s5_cord_dice_per_slice(metrics, dice_path, mode)
        except Exception as e:
            reasons.append(f"cord_dice_per_slice render failed: {e}")
    render_effectiveness = corrected
    if render_effectiveness:
        try:
            # The third reportlet reads cached mean BOLDs + warped anat cord
            # from s5_work_dir/cospine/ — no pipeline rerun, just visualization.
            render_s5_distortion_effectiveness(
                metrics, effect_path, mode, s5_work_dir,
                n_axial_tiles=int(policy.get("qc", {})
                                  .get("distortion_effectiveness", {})
                                  .get("n_axial_tiles", 3)),
                contour_lw=float(policy.get("qc", {})
                                 .get("distortion_effectiveness", {})
                                 .get("contour_lw", 2.0)),
                dpi=int(policy.get("qc", {})
                        .get("distortion_effectiveness", {})
                        .get("dpi", 120)),
            )
        except Exception as e:
            reasons.append(f"distortion_effectiveness render failed: {e}")

    # qc.json reportlet paths must be RELATIVE to out_dir (HEADER convention).
    # Recorded only if actually written, and a missing diagnostic downgrades
    # PASS -> WARN. This block previously emitted all three paths regardless of
    # whether the renders succeeded, so a failed render left qc.json naming
    # PNGs that do not exist while the run still reported PASS.
    from spineprep.reportlets_common import resolve_reportlets
    # Nothing is offered or required for an uncorrected run: the PNGs are
    # deliberately not written, so demanding them would downgrade a run for a
    # diagnostic it was never supposed to produce.
    _candidates = ({"slice_displacement": disp_path,
                    "cord_dice_per_slice": dice_path,
                    "distortion_effectiveness": effect_path}
                   if corrected else {})
    reportlets, status = resolve_reportlets(
        _candidates, out_dir, status, reasons,
        required=(("slice_displacement", "cord_dice_per_slice")
                  if corrected else ()),
    )

    qc_metrics_path = s5_work_dir / "qc_metrics.json"
    s5_work_dir.mkdir(parents=True, exist_ok=True)
    qc_metrics_path.write_text(json.dumps({
        "mode": mode,
        "requested_mode": selected_mode,
        "metrics": metrics,
        "failure_reasons": reasons,
        "mode_info": {k: v for k, v in modeinfo.items() if k != "status"},
    }, indent=2, default=str))

    return {
        "status": status,
        "mode": mode,
        "requested_mode": selected_mode,
        "step_code": step_code,
        "dataset_key": dataset_key,
        "subject": subject,
        "session": session,
        "run_id": run_id,
        "metrics": metrics,
        "failure_reasons": reasons,
        "failure_message": "; ".join(reasons) if reasons else None,
        "reportlets": reportlets,
        "distortion_correction_mode": mode,
    }
