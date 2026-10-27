---
search:
  boost: 2
---

# S9: Functional derivatives

S9 writes the preprocessed BOLD series in native functional space, its temporal
SNR maps and a per-level tSNR table.

## What it does

The primary derivative, `desc-preproc_bold`, is the S5 series (motion-corrected,
and distortion-corrected when S5 applied a correction) in native functional space.
It is not high-pass filtered, has no confounds regressed out and is not smoothed;
the S8 table provides the drift and nuisance regressors for the analyst's model.
Its sidecar records the repetition time and the number of volumes removed in S3.

Smoothing is optional and off by default. When enabled, S9 also writes
`desc-smoothed_bold`, smoothed along the cord with `sct_smooth_spinalcord`
(De Leener et al., 2017) using Gaussian kernels of σ = 1, 1, 5 mm (right-left,
anterior-posterior, superior-inferior; FWHM about 2.4 × 2.4 × 11.8 mm). It is off
because the dorsal and ventral horns are a few millimetres apart: Kaptan et al.
(2023) found that "even modest smoothing kernels such as 2 mm should only be
employed with great caution in the spinal cord". Other cord pipelines do smooth,
for example 3 mm in-plane for the CoSpine data (Wei et al., 2025), so the choice is
left to the analyst. The `cospi` preset turns smoothing on.

The 4D series is not resampled into PAM50 by default. Template regions are
available in native space from S7, and an analyst's first-level maps can be moved
to PAM50 with the S7 warps. The temporal mean and the tSNR map are warped to PAM50
as 3D images for the group reports.

## Parameters

The defaults are in `policy/S9_primary_functional_derivatives.yaml`
([settings reference](../reference/settings.md#policys9_primary_functional_derivativesyaml)).

`smoothing.enabled`
: Write `desc-smoothed_bold`. Default `false`.

`smoothing.sigma_mm`
: Kernel σ in mm (R-L, A-P, S-I). Default `[1.0, 1.0, 5.0]`. The BIDS-App option
`--smoothing-sigma-mm` overrides it.

`pam50_4d_output.enabled`
: Also write the 4D series resampled into PAM50, cropped to the cord field of view.
Default `false`.

`per_level_tsnr.enabled`
: Write the per-level tSNR table. Default `true`.

`qc_thresholds.pass_median_in_cord_tsnr`, `warn_median_in_cord_tsnr`
: Bands of the tSNR floor (below). Defaults `5.0` and `3.0`.

## Inputs and outputs

S9 reads the S5 series, the S5 EPI cord segmentation, the S7 BOLD-to-PAM50 warp
and native-space spinal-level atlas, and the BIDS `_bold.json` sidecar, for runs
that passed or warned in S8. It writes, under
`derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]func/`:

- `<run>_desc-preproc_bold.nii.gz` and `.json`: the primary series;
- `<run>_desc-preproc_funcref.nii.gz`: its temporal mean;
- `<run>_desc-tsnr_native.nii.gz`: the tSNR map;
- `<run>_desc-tsnr_per_level.tsv`: mean, standard deviation and voxel count of
  tSNR within the cord for each PAM50 spinal level (`level` is the atlas label);
- `<run>_space-PAM50_desc-tsnr.nii.gz` and
  `<run>_space-PAM50_desc-preproc_funcref.nii.gz`: 3D images in PAM50;
- `<run>_desc-smoothed_bold.nii.gz` and `.json`: only when smoothing is enabled.

When smoothing is enabled, the tSNR map, the per-level table and the QC metric
describe the smoothed series. The QC record is
`logs/S9_primary_functional_derivatives/<dataset>/qc.json`.

## Quality control

The metric is the median tSNR within the EPI cord segmentation. A run passes at 5
or above, warns between 3 and 5 and fails below 3; these floors are SpinePrep's
operating points. When smoothing is enabled, two further gates apply: the ratio of
cord tSNR after to before smoothing (warns below 1.5, fails below 1.0) and the
Dice overlap of the cord mask before and after smoothing (warns below 0.95, fails
below 0.85). The residual smoothness (FWHM per axis) is reported but not gated,
because an autocorrelation estimate on a region as small as the cord falls short
of the applied kernel.

Figures under `derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]figures/` show
the result: `desc-S9_tsnr_map_axial`, `desc-S9_tsnr_per_level` and, when smoothing
is enabled, `desc-S9_smoothness_summary`.

## Limitations

Temporal SNR summarises signal stability, not suitability for a given analysis. A
spinal level with no cord voxels in the field of view has no row in the per-level
table. The levels are spinal (segmental) levels of the PAM50 atlas, not
vertebral levels.

## References

- De Leener B, Lévy S, Dupont SM, et al. (2017). SCT: Spinal Cord Toolbox, an
  open-source software for processing spinal cord MRI data. NeuroImage.
  doi:10.1016/j.neuroimage.2016.10.009
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152
- Wei Z, Lin X, Zhang L, et al. (2025). CoSpine open access simultaneous
  cortico-spinal fMRI database of thermal pain and motor tasks. Scientific Data.
  doi:10.1038/s41597-025-05982-x

---
*Checked against `src/spineprep/steps/s9/`,
`policy/S9_primary_functional_derivatives.yaml` and a 26.1.0 output tree on
2026-10-27.*
