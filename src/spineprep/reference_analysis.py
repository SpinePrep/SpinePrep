"""Reference analysis — a non-canonical demonstration of consuming the derivatives.

This is NOT part of the validated preprocessing pipeline (decision 3B; see
.claude/specs/reference-analysis.md). It is a worked example: native-space,
per-segmental-level cord resting-state connectivity, the canonical cord analysis
(Barry et al. 2014; Kaptan et al. 2023). It shows a new user how to apply the S8
confounds, use S7's PAM50 spinal-level atlas already in native space, and produce
a first-level output. It never runs during a normal `participant` call; invoke it
explicitly. Every output is stamped as a demonstration.

It deliberately does not: run a task GLM, do group statistics, threshold or
interpret connectivity, or push anything to template. Those are the analyst's.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
import nibabel as nib

BANNER = "REFERENCE ANALYSIS -- demonstration, not validated preprocessing"


def _confound_design(
    confounds_tsv: Path, slice_index: Optional[int] = None,
) -> tuple[np.ndarray, list[str]]:
    """Build the confound design matrix from the S8 TSV.

    S8's design is built for a SLICEWISE GLM: the global regressors (motion,
    cosine drift, physio, spikes) plus the CSF/RETROICOR columns belonging to
    the slice being fitted. Passing ``slice_index`` selects that slice's columns
    and drops the other slices', which is how the table is meant to be consumed.

    With ``slice_index=None`` every numeric column is used -- the "flat GLM".
    That is NOT recommended and is measured to be unsafe: on the 9-dataset
    cohort a flat design carries a median 139 regressors against 227 frames,
    86% of runs spend over half their degrees of freedom, and 8.7% have more
    regressors than frames (rank-deficient by construction). Used slicewise the
    same table sits near a 0.37 ratio, which is comfortable.

    Either way the confounds are applied in ONE simultaneous regression, which
    is where the Carp 2013 filter-then-scrub ordering concern is avoided.
    """
    df = pd.read_csv(confounds_tsv, sep="\t")
    num = df.select_dtypes(include=[np.number]).copy()
    # drop columns that carry no information for a GLM
    keep = [c for c in num.columns
            if num[c].notna().any() and num[c].nunique(dropna=True) > 1]
    if slice_index is not None:
        tag = f"slice{int(slice_index):02d}"
        # keep this slice's per-slice columns; drop every other slice's
        keep = [c for c in keep if ("slice" not in c) or (tag in c)]
    X = num[keep].to_numpy(dtype=np.float64)
    # column-mean impute any remaining NaNs (e.g. derivative1 first frame)
    col_mean = np.nanmean(X, axis=0)
    inds = np.where(np.isnan(X))
    X[inds] = np.take(col_mean, inds[1])
    X = np.column_stack([np.ones(len(X)), X])   # intercept
    return X, ["intercept"] + keep


def _residualize(bold: np.ndarray, mask: np.ndarray, X: np.ndarray) -> np.ndarray:
    """OLS-residualize each in-mask voxel time-course against the confounds X.

    Returns residuals of shape (n_voxels, T). One simultaneous regression, not a
    sequence -- the design's whole reason for existing.
    """
    Y = bold[mask].T                     # (T, n_vox)
    if X.shape[0] != Y.shape[0]:
        raise ValueError(f"confound rows {X.shape[0]} != BOLD frames {Y.shape[0]}")
    beta, *_ = np.linalg.lstsq(X, Y, rcond=None)
    resid = Y - X @ beta
    return resid.T                       # (n_vox, T)


def _find_func_dir(deriv: Path, sub: str, session: Optional[str], run_id: str) -> Path:
    """The func folder holding `run_id`'s preprocessed BOLD. S7-S9 write it under the
    dataset level (derivatives/spineprep/<dataset>/sub-*/func); also accept the flat layout.
    Returns the flat path when nothing matches, so the caller reports the missing inputs."""
    rel = Path(sub) / (f"ses-{session}" if session else "") / "func"
    flat = deriv / rel
    if not deriv.is_dir():
        return flat
    cands = [flat] + sorted(d / rel for d in deriv.iterdir()
                            if d.is_dir() and not d.name.startswith(("_", "sub-", "logs")))
    for c in cands:
        if (c / f"{run_id}_desc-preproc_bold.nii.gz").exists():
            return c
    return flat


def run_reference_analysis(
    out_dir: Path,
    run_id: str,
    subject: str,
    session: Optional[str] = None,
) -> dict[str, Any]:
    """Demonstrate native-space per-level cord connectivity for one run.

    Consumes the S9 primary derivative + S8 confounds + S7 spinal-level atlas
    (all in native functional space) and writes a level x level correlation
    matrix, a heatmap, and provenance -- all under reference_analysis/ and all
    stamped as a demonstration.
    """
    out_dir = Path(out_dir)
    deriv = out_dir / "derivatives" / "spineprep"
    sub = f"sub-{subject}" if not subject.startswith("sub-") else subject
    func = _find_func_dir(deriv, sub, session, run_id)

    bold_p = func / f"{run_id}_desc-preproc_bold.nii.gz"
    conf_p = func / f"{run_id}_desc-confounds_timeseries.tsv"
    levels_p = func / f"{run_id}_desc-PAM50spinallevels.nii.gz"
    cordmask_p = func / f"{run_id}_desc-PAM50cord_mask.nii.gz"

    missing = [p.name for p in (bold_p, conf_p, levels_p) if not p.exists()]
    if missing:
        return {"status": "SKIP", "run_id": run_id,
                "reason": f"missing inputs: {missing}", "banner": BANNER}

    ra_dir = out_dir / "reference_analysis" / sub
    ra_dir.mkdir(parents=True, exist_ok=True)

    bold = nib.load(bold_p).get_fdata().astype(np.float64)
    levels = nib.load(levels_p).get_fdata().astype(np.int32)
    if cordmask_p.exists():
        cord = nib.load(cordmask_p).get_fdata() > 0.5
    else:
        cord = levels > 0                 # fall back to any labelled voxel

    # Residualize SLICE BY SLICE, the way the S8 design is built to be used:
    # each slice is cleaned with the global regressors plus its own per-slice
    # CSF/RETROICOR columns. A single flat regression over all slices' columns
    # is much wider than the run is long (see _confound_design) and is what the
    # cohort measurement flagged as unsafe.
    resid = np.zeros((int(cord.sum()), bold.shape[3]), dtype=np.float64)
    zs = np.where(cord.any(axis=(0, 1)))[0]
    filled = 0
    n_reg_per_slice: list[int] = []
    col_names: list[str] = []
    for z in zs:
        slice_mask = np.zeros_like(cord)
        slice_mask[:, :, z] = cord[:, :, z]
        nvox = int(slice_mask.sum())
        if nvox == 0:
            continue
        Xz, cz = _confound_design(conf_p, slice_index=int(z))
        resid[filled:filled + nvox] = _residualize(bold, slice_mask, Xz)
        filled += nvox
        n_reg_per_slice.append(Xz.shape[1])
        if not col_names:
            col_names = cz
    # reorder the level labels to match the slice-major residual ordering
    lvl_in_cord = np.concatenate(
        [levels[:, :, z][cord[:, :, z]] for z in zs]) if len(zs) else levels[cord]
    uniq = sorted(int(v) for v in np.unique(lvl_in_cord) if v > 0)
    if len(uniq) < 2:
        return {"status": "SKIP", "run_id": run_id,
                "reason": f"need >=2 spinal levels, got {len(uniq)}", "banner": BANNER}
    ts = np.vstack([resid[lvl_in_cord == lv].mean(axis=0) for lv in uniq])  # (L, T)

    corr = np.corrcoef(ts)

    # outputs
    labels = [f"level_{lv}" for lv in uniq]
    cm = pd.DataFrame(corr, index=labels, columns=labels)
    cm_path = ra_dir / f"{run_id}_desc-levelconnectivity_matrix.tsv"
    cm.to_csv(cm_path, sep="\t")

    fig_path = ra_dir / f"{run_id}_desc-levelconnectivity_heatmap.png"
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        fig, ax = plt.subplots(figsize=(5, 4.2))
        im = ax.imshow(corr, vmin=-1, vmax=1, cmap="RdBu_r", interpolation="nearest")
        ax.set_xticks(range(len(labels))); ax.set_yticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=90, fontsize=7)
        ax.set_yticklabels(labels, fontsize=7)
        ax.set_title(f"{run_id}\nper-level cord connectivity (native, confound-cleaned)",
                     fontsize=8)
        fig.colorbar(im, ax=ax, fraction=0.046, label="Pearson r")
        fig.text(0.5, 0.005, BANNER, ha="center", fontsize=6, color="#b00020")
        fig.tight_layout(rect=[0, 0.03, 1, 1])
        fig.savefig(fig_path, dpi=120); plt.close(fig)
    except Exception:
        fig_path = None

    prov = {
        "banner": BANNER,
        "run_id": run_id, "subject": sub, "session": session,
        "inputs": {"preproc_bold": bold_p.name, "confounds": conf_p.name,
                   "spinal_levels": levels_p.name},
        "n_confound_regressors": len(col_names),
        "confound_columns": col_names,
        "n_slices_fitted": len(n_reg_per_slice),
        "regressors_per_slice": {
            "min": int(min(n_reg_per_slice)) if n_reg_per_slice else None,
            "median": int(np.median(n_reg_per_slice)) if n_reg_per_slice else None,
            "max": int(max(n_reg_per_slice)) if n_reg_per_slice else None,
        },
        "n_frames": int(bold.shape[3]),
        "n_levels": len(uniq), "levels": uniq,
        "method": ("native-space per-spinal-level ROI connectivity: SLICEWISE "
                   "OLS-residualization (each slice cleaned with the global "
                   "regressors plus its own per-slice CSF/RETROICOR columns, in "
                   "one simultaneous regression per slice), mean residual per "
                   "level in the cord, level x level Pearson correlation"),
        "note": ("Illustrative only. The confound selection, the ROI scheme, and the "
                 "connectivity measure are analyst choices SpinePrep does not make. "
                 "No thresholding, no group stats, nothing pushed to template."),
        "why_slicewise": ("The S8 confound table is built for a slicewise GLM. "
                          "Regressing every column at once uses a median 139 "
                          "regressors against 227 frames on the reference cohort, "
                          "and 8.7% of runs then have more regressors than frames. "
                          "Fitting per slice keeps the design comfortably narrow."),
    }
    prov_path = ra_dir / f"{run_id}_reference_analysis.json"
    prov_path.write_text(json.dumps(prov, indent=2))

    return {
        "status": "OK", "run_id": run_id, "banner": BANNER,
        "n_levels": len(uniq), "n_confound_regressors": len(col_names),
        "outputs": {
            "matrix_tsv": str(cm_path.relative_to(out_dir)),
            "heatmap": str(fig_path.relative_to(out_dir)) if fig_path else None,
            "provenance": str(prov_path.relative_to(out_dir)),
        },
    }
