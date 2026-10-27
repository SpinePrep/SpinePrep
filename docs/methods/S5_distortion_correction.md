---
search:
  boost: 2
---

# S5: Distortion correction

S5 corrects susceptibility distortion of the motion-corrected series when the data
allow it, and otherwise measures the distortion and passes the series through
unchanged.

## What it does

Gradient-echo EPI of the cord is displaced along the phase-encode axis by
susceptibility differences between bone, tissue, CSF and air; in the spinal canal
the static field is shaped mainly by the vertebrae (Beghini et al., 2026). Most
cord fMRI studies reduce distortion at acquisition rather than correct it
afterwards, for example with slice-specific z-shimming (Eippert et al., 2017a;
Kaptan et al., 2023) or a shim volume focused on the cord (Kinany et al., 2022).
Retrospective correction from a reversed phase-encode pair with FSL `topup` was
used for the CoSpine data (Wei et al., 2025).

S5 selects one mode per run from the S1 inventory and the fieldmaps'
`IntendedFor` and `PhaseEncodingDirection`:

`topup`
: Used when a spin-echo EPI pair with opposite phase-encode directions is intended
for the run. `topup` estimates the field from the pair and `applytopup` unwarps the
series (Andersson et al., 2003).

`none`
: The default when no such pair exists. The distortion is measured and reported,
and the series is passed through uncorrected.

`syn`
: Opt-in. The mean functional image is registered non-linearly to the anatomical
reference with ANTs `antsRegistration` (SyN; Avants et al., 2008), restricted to
the crop region. It has no independent measure of the field, and its cord Dice is
partly circular because the registration optimises the alignment that Dice scores.

Gradient-echo fieldmaps (magnitude and phase-difference images) are not used:
FSL `fugue` unwarping is not implemented, so a run with only a gradient-echo
fieldmap is treated as having no fieldmap. When `topup` fails on a run, the run
is treated like a run without a pair and gets `fallback_mode` (`none` by default); the
QC record keeps both the requested mode and the mode that ran, and the `topup` error.

## Parameters

The defaults are in `policy/S5_func_distortion_correction.yaml`
([settings reference](../reference/settings.md#policys5_func_distortion_correctionyaml)).

`distortion_correction.prefer_mode`
: `auto` (default) picks `topup` when a pair exists and `fallback_mode` otherwise;
`topup`, `syn` or `none` force a mode. The `cospi` preset sets `none`.

`distortion_correction.fallback_mode`
: Mode used when no pair exists. Default `none`; `syn` is allowed.

`topup.config`
: Default `b02b0_1.cnf`, which subsamples by 1 at every level. FSL's default
`b02b0.cnf` starts at a subsampling of 2 and requires even image dimensions, which
cropped cord data rarely have.

`topup.apply_method`
: Default `jac` (Jacobian modulation); `lsr` requires both phase-encode directions
of the series itself.

`syn.transform`, `syn.metric`, `syn.shrink`, `syn.smoothing`
: Defaults `SyN[0.1,3,0]`, mutual information with 32 bins, `4x2x1` and
`2x1x0vox`. The deformation is not restricted to the phase-encode axis.

`qc_thresholds`
: The bands below, and `cord_roi_max_level` (default `8`, T1), the lowest
vertebral level scored.

Total readout time is read from `TotalReadoutTime`, or derived from
`EffectiveEchoSpacing` and `ReconMatrixPE`.

## Inputs and outputs

S5 reads the S4 series `<run>_desc-mocoref_bold.nii.gz`, the S2 anatomical
reference and cord segmentation (the T2\*-weighted one when present), and the
fieldmaps listed in the S1 inventory. It writes, under
`derivatives/spineprep/sub-<id>/[ses-<id>/]func/`:

- `<run>_desc-undistorted_bold.nii.gz`: the corrected series, or the S4 series
  unchanged in mode `none`;
- `<run>_desc-undistorted_funcref.nii.gz`: its temporal mean.

The QC record is `logs/S5_func_distortion_correction/<dataset>/qc.json`.

## Quality control

The headline measure follows the CoSpine evaluation (Wei et al., 2025): the
per-slice displacement of the cord centroid along the anterior-posterior
axis between the functional and the anatomical cord, in millimetres. CoSpine
reports a mean displacement of 2.73 mm before and 0.13 mm after field-map
correction. The per-slice trace is smoothed with a Savitzky-Golay filter (window
5, order 2) to damp centroid jitter from
finite voxels, and slices with fewer than five cord voxels are dropped. The
supporting measure is the per-slice Dice overlap between the cord segmented on the
mean BOLD with `sct_deepseg sc_epi` (EPISeg; Banerjee et al., 2025) and the
anatomical cord brought into the BOLD grid. That alignment uses a rigid,
segmentation-driven `sct_register_multimodal` step rather than an intensity-driven
registration, because on cropped EPI the intensity cost is dominated by the
surrounding background. Both measures are taken before and after correction and
only down to T1.

For `topup` and `syn` runs, a run fails when cord Dice after correction is below
0.30 or the mean displacement after correction exceeds 2.0 mm, and when mutual
information falls by more than 10 % without any improvement of the geometric
measures. It warns when Dice is below 0.50, displacement above 1.0 mm, or either
measure is worse after correction than before. A `syn` run above 2.0 mm whose Dice
clears 0.30 is warned as distortion-limited rather than failed, because these
bands describe field-map correction. A `none` run is always warned, with the
measured displacement and Dice in its message, so that a pass is never read as
undistorted data. These bands are SpinePrep's operating points.

Corrected runs have three figures under
`derivatives/spineprep/sub-<id>/[ses-<id>/]figures/`:
`desc-S5_slice_displacement` (per-slice displacement before and after),
`desc-S5_cord_dice_per_slice`, and `desc-S5_distortion_effectiveness` (mean BOLD
before and after with the anatomical cord contour). Runs in mode `none` have no
figures; the measured values are in the QC record.

## Limitations

Without a reversed phase-encode pair the default leaves the distortion in place,
and S6 then registers a distorted cord to the anatomy. Gradient-echo fieldmaps
are ignored. The `syn` mode deforms the cord from anatomy alone; non-linear
warping of cord EPI has been reported to produce "non-optimal twisted warping
fields" at the disc levels (Vahdat et al., 2024). No correction recovers signal
already lost to dropout. Slices below T1 are not scored.

## References

- Andersson JLR, Skare S, Ashburner J (2003). How to correct susceptibility
  distortions in spin-echo echo-planar images: application to diffusion tensor
  imaging. NeuroImage. doi:10.1016/S1053-8119(03)00336-7
- Avants BB, Epstein CL, Grossman M, Gee JC (2008). Symmetric diffeomorphic image
  registration with cross-correlation: evaluating automated labeling of elderly
  and neurodegenerative brain. Medical Image Analysis.
  doi:10.1016/j.media.2007.06.004
- Banerjee R, Kaptan M, Tinnermann A, et al. (2025). EPISeg: Automated
  segmentation of the spinal cord on echo planar images using open-access
  multi-center data. Imaging Neuroscience. doi:10.1162/imag.a.98
- Beghini L, Ponsi BMA-S, Refsholt K, et al. (2026). Towards an anthropomorphic MRI
  phantom mimicking static and dynamic B0 field variations in the human cervical
  spinal cord. MAGMA. doi:10.1007/s10334-026-01349-4
- Eippert F, Kong Y, Jenkinson M, et al. (2017a). Denoising spinal cord fMRI data:
  Approaches to acquisition and analysis. NeuroImage.
  doi:10.1016/j.neuroimage.2016.09.065
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152
- Kinany N, Pirondini E, Mattera L, et al. (2022). Towards reliable spinal cord
  fMRI: Assessment of common imaging protocols. NeuroImage.
  doi:10.1016/j.neuroimage.2022.118964
- Vahdat S, Landelle C, Lungu O, et al. (2024). FASB: an integrated processing
  pipeline for Functional Analysis of simultaneous Spinal cord-Brain fMRI.
  Research Square (preprint). doi:10.21203/rs.3.rs-3889284/v1
- Wei Z, Lin X, Zhang L, et al. (2025). CoSpine open access simultaneous
  cortico-spinal fMRI database of thermal pain and motor tasks. Scientific Data.
  doi:10.1038/s41597-025-05982-x

---
*Checked against `src/spineprep/steps/s5/`,
`policy/S5_func_distortion_correction.yaml` and a 26.1.0 output tree on
2026-10-27.*
