---
search:
  boost: 2
---

# S3: Functional initialisation and crop

S3 removes the initial volumes, locates the cord in the functional image, flags
outlier frames, builds a robust functional reference and crops the series around
the cord.

## What it does

S3 reads each run's BOLD series, or the S2B denoised series when S2B ran. Four
volumes are removed from the start of the series to leave a steady-state signal,
unless the sidecar's `NumberOfVolumesDiscardedByScanner` is greater than zero, in
which case none are removed. Four is a SpinePrep default, not a published value.

A coarse reference, the temporal median of the series, is segmented with
`sct_deepseg sc_epi` (EPISeg; Banerjee et al., 2025), a cord model trained on
gradient-echo EPI. Small off-axis fragments are discarded and gaps of up to two
slices along the cord are bridged. The segmentation is then checked for brainstem
contamination at its superior end, where a segmentation that climbs into the
medulla grows in cross-sectional area. A run is rejected when the segmentation
spans fewer than five slices, or when, within its five most superior slices, the
area exceeds 200 mm², jumps fourfold from one slice to the next while reaching
130 mm², or rises by more than 4 mm² per mm. Healthy
cervical cord areas are below 90 mm² (79.7 ± 7.0 mm² at C2-C3; Papinutto et al.,
2015); the thresholds themselves are SpinePrep's choice.

Two frame metrics are computed within the cord segmentation. DVARS is the
root-mean-square of the frame-to-frame signal difference (Power et al., 2012).
The reference RMS (refRMS) is the absolute temporal difference of the
root-mean-square difference between each frame and the coarse reference, the
definition used by FSL `fsl_motion_outliers --refrms`. A frame is an outlier when
either metric exceeds the box-plot fence of its run, the 75th percentile plus 1.5
times the interquartile range, which is the default rule of
`fsl_motion_outliers`. The cord fMRI studies that flag outliers on the same two
metrics use the run mean plus two (Kaptan et al., 2023) or three (Dabbagh et al.,
2024) standard deviations; the box-plot fence is used here because it needs no
distributional assumption. The robust reference is the temporal median of the
non-outlier frames.

The series is cropped with `sct_crop_image` to the bounding box of a 60 mm
cylinder centred on the cord (`sct_create_mask`), a 60 × 60 mm in-plane box over
the full superior-inferior extent. The crop selects voxels and does not resample.
The 60 mm leaves margin for the cord to move within the run, since the crop is
derived from one reference.

## Parameters

The defaults are in `policy/S3_func_init_and_crop.yaml`
([settings reference](../reference/settings.md#policys3_func_init_and_cropyaml)).

`dummy.drop_count`, `dummy.respect_scanner_discards`
: Volumes removed, and whether a scanner discard replaces the removal. Defaults
`4` and `true`.

`func_localization.task`
: Cord model. Default `sc_epi`.

`func_localization.discover.drift_gate`
: The brainstem-contamination thresholds above.

`outlier_gating.iqr_multiplier`
: Multiplier of the box-plot fence. Default `1.5`.

`crop.mask_diameter_mm`
: Diameter of the crop cylinder. Default `60`. A cord-only acquisition with little
motion can use a smaller value.

`qc_thresholds.outlier_fraction_pass_max`
: Outlier fraction above which the run warns. Default `0.20`.

The `cospi` preset does not change S3.

## Inputs and outputs

Per run, under `runs/S3_func_init_and_crop/<run_id>/`, S3 writes
`func_ref.nii.gz` (the robust reference), `funccrop_bold.nii.gz` (the cropped
series), `funccrop_mask.nii.gz` (the crop cylinder), `metrics/frame_metrics.tsv`
(DVARS and refRMS per frame) and `metrics/outlier_mask.json`. These are
intermediate files read by S4 and S8. The QC record is
`logs/S3_func_init_and_crop/<dataset>/qc.json`.

## Quality control

A run fails when the cord cannot be localised, when the localisation fails the
brainstem check, or when the crop fails. A run is warned when more than 20 % of
its frames are outliers, or when fewer than 10 non-outlier frames were available
for the reference; motion alone never fails a run here. The 20 % level is a
conservative round number, not a calibrated one; the cord studies cited above
propose no run-level threshold.

Five figures under `derivatives/spineprep/sub-<id>/[ses-<id>/]figures/` show the
result: `desc-S3_func_localization` (the cord segmentation on the reference),
`desc-S3_frame_metrics` (DVARS and refRMS with their fences and flagged frames),
`desc-S3_crop_box_sagittal`, `desc-S3_funcref_montage` and
`desc-S3_t2_to_func_overlay` (the anatomical reference on the functional
reference).

## Limitations

The brainstem check uses area alone; a contaminated segmentation that stays below
the thresholds is caught only by inspecting the localisation figure. The outlier
fence adapts to each run, so a run in which most frames are corrupted has a high
fence and few flagged frames. The crop is fixed from one reference and does not
follow large drifts of the cord within a run.

## References

- Banerjee R, Kaptan M, Tinnermann A, et al. (2025). EPISeg: Automated
  segmentation of the spinal cord on echo planar images using open-access
  multi-center data. Imaging Neuroscience. doi:10.1162/imag.a.98
- Dabbagh A, Horn U, Kaptan M, et al. (2024). Reliability of task-based fMRI in
  the dorsal horn of the human spinal cord. Imaging Neuroscience.
  doi:10.1162/imag_a_00273
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152
- Papinutto N, Schlaeger R, Panara V, et al. (2015). Age, gender and normalization
  covariates for spinal cord gray matter and total cross-sectional areas at
  cervical and thoracic levels: a 2D phase sensitive inversion recovery imaging
  study. PLoS ONE. doi:10.1371/journal.pone.0118576
- Power JD, Barnes KA, Snyder AZ, et al. (2012). Spurious but systematic
  correlations in functional connectivity MRI networks arise from subject motion.
  NeuroImage. doi:10.1016/j.neuroimage.2011.10.018

---
*Checked against `src/spineprep/steps/s3/`, `policy/S3_func_init_and_crop.yaml`
and a 26.1.0 output tree on 2026-10-27.*
