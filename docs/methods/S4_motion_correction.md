---
search:
  boost: 2
---

# S4: Motion correction

S4 corrects the cropped BOLD series for motion and writes the corrected series,
its motion parameters, and a before-and-after measure of cord temporal SNR.

## What it does

Cord motion in axial EPI is mostly in-plane and can differ between slices. S4
therefore corrects in two stages. Stage 1 estimates one in-plane translation per
volume with FSL `flirt` (2 degrees of freedom; Jenkinson and Smith, 2001),
registering the volume's projection along the slice axis to the projection of the
S3 robust reference, and applies it to every slice. Stage 2 realigns each slice
with `sct_fmri_moco`, which estimates per-slice in-plane translations and
regularises them with a polynomial along the superior-inferior axis (the SliceReg
approach of SCT; De Leener et al., 2017). Its cost is restricted to the S3 cord
segmentation. In SCT 7.1, `sct_fmri_moco` builds its own target by iterative
averaging and takes no external reference, so the S3 reference governs Stage 1
and the tSNR comparison only.

The series is not corrected for slice timing.

## Parameters

The defaults are in `policy/S4_func_motion_correction.yaml`
([settings reference](../reference/settings.md#policys4_func_motion_correctionyaml)).

`motion_correction.mode`
: Stages to run. Default `3d+2d` (both). `3d` runs the bulk stage only and `2d` the
slice-wise stage only.

`stage1_coarse.interpolation_order`
: Spline order for applying the Stage 1 shift. Default `1`.

`stage2_slicereg.poly_order`
: Degree of the polynomial regularising slice-wise translations along the cord.
Default `2`.

`stage2_slicereg.metric`
: Cost function. Default `MeanSquares`, for same-contrast BOLD-to-BOLD alignment;
`MI` is allowed.

`stage2_slicereg.iterations`
: Maximum iterations per slice. Default `10`.

`z_shift_correction.enabled`
: Detect and correct a superior-inferior shift between runs of the same subject.
Default `false`.

`qc_thresholds.fd_threshold_mm`
: Optional displacement threshold. Default `null` (none); setting it enables the
fraction of frames above it and the optional gates that use it.

The `cospi` preset does not change S4.

## Inputs and outputs

S4 reads the cropped series, the robust reference and the cord segmentation from
the S3 run folder, for the runs S3 passed or warned. It writes, under
`derivatives/spineprep/sub-<id>/[ses-<id>/]func/`:

- `<run>_desc-mocoref_bold.nii.gz`: the motion-corrected series;
- `<run>_moco_params.tsv`: one column, `mean(sqrt(X^2 + Y^2))`, the slice-wise
  displacement magnitude per frame written by `sct_fmri_moco` (Stage 2 only).

The signed slice-wise translations, `moco_params_x.nii.gz` and
`moco_params_y.nii.gz`, stay in `work/S4_func_motion_correction/<run_id>/` and are
read by S8. The QC record is `logs/S4_func_motion_correction/<dataset>/qc.json`.

## Quality control

The step metric is cord temporal SNR (temporal mean over temporal standard
deviation within the cord segmentation) before and after correction. A run fails
when cord tSNR after correction is below 3, or on a technical failure such as a
mask whose geometry does not match the series. It warns when correction lowers
cord tSNR.

Framewise displacement (FD) is reported as its mean, maximum and 95th percentile,
but does not set the status. It is the sum of the absolute frame-to-frame changes
of the two in-plane translations, the form used for the cord by Ricchi et al.
(2024) from the six-parameter definition of Power et al. (2012). The two stages are
summed per slice in millimetres, and the absolute change is taken per slice before
averaging across slices, so opposite shifts at different levels do not cancel.

No absolute displacement threshold is applied, for three reasons. The 0.5 mm value
of Power et al. (2012) was chosen in brain data as a value "well above the norm
found in still subjects", not calibrated in the cord. FD depends on the repetition
time (Jones et al., 2022), which differs between datasets. And the cord studies
that censor frames do so on DVARS and refRMS, with the slice-wise translations as
regressors (Kaptan et al., 2023). SpinePrep follows that design: frames are flagged
in S8 on DVARS and refRMS, and the translations and FD are columns of the S8
confound table.

Three figures under `derivatives/spineprep/sub-<id>/[ses-<id>/]figures/` show the
result: `desc-S4_motion_traces` (in-plane translation, FD and DVARS on one time
axis), `desc-S4_slicewise_heatmap` (the signed slice-wise shift, slice by time) and
`desc-S4_tsnr_comparison` (cord tSNR before and after, with a per-slice profile).

## Limitations

Only in-plane translations are estimated; through-plane motion and rotation are
not modelled, so a low FD does not rule out out-of-plane motion. The slice-wise
stage depends on the S3 cord segmentation, which restricts its cost. In
cooperative participants motion is often below the voxel size, and correction
changes the series little.

## References

- De Leener B, Lévy S, Dupont SM, et al. (2017). SCT: Spinal Cord Toolbox, an
  open-source software for processing spinal cord MRI data. NeuroImage.
  doi:10.1016/j.neuroimage.2016.10.009
- Jenkinson M, Smith S (2001). A global optimisation method for robust affine
  registration of brain images. Medical Image Analysis.
  doi:10.1016/S1361-8415(01)00036-6
- Jones MS, Zhu Z, Bajracharya A, et al. (2022). A multi-dataset evaluation of
  frame censoring for motion correction in task-based fMRI. Aperture Neuro.
  doi:10.52294/ApertureNeuro.2022.2.NXOR2026
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152
- Power JD, Barnes KA, Snyder AZ, et al. (2012). Spurious but systematic
  correlations in functional connectivity MRI networks arise from subject motion.
  NeuroImage. doi:10.1016/j.neuroimage.2011.10.018
- Ricchi I, Kinany N, Van De Ville D (2024). Lumbosacral spinal cord functional
  connectivity at rest: From feasibility to reliability. Imaging Neuroscience.
  doi:10.1162/imag_a_00286

---
*Checked against `src/spineprep/steps/s4/`, `policy/S4_func_motion_correction.yaml`
and a 26.1.0 output tree on 2026-10-27.*
