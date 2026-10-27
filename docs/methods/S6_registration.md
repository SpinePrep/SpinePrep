---
search:
  boost: 2
---

# S6: Functional-to-anatomical registration

S6 registers each run's mean functional image to the subject's anatomical cord
reference and stores the warp in both directions; the functional series itself is
not resampled.

## What it does

The S5 functional reference is registered to the S2 anatomical reference, the
T2\*-weighted one when present and otherwise the primary T1w or T2w reference. The
registration is one `sct_register_multimodal` call (De Leener et al., 2017) with
the functional image as moving image and the anatomy as destination. Every stage
uses the cord segmentations as its cost (`type=seg`, MeanSquares), on the EPISeg
segmentation of the corrected functional reference from S5 and the anatomical
cord segmentation from S2. Because only the cord outline enters the cost, the same
settings work for T1w, T2w and T2\*-weighted anatomy, and the cost is not dominated
by the background of the cropped EPI. Before registration the anatomy is cropped
to its cord segmentation dilated by 10 voxels in each direction.

The three stages are standard SCT algorithms: `centermassrot` (slice-wise centre of
mass and rotation, for oblique acquisitions), `columnwise` (right-left scaling and
anterior-posterior deformation slice by slice) and `bsplinesyn` (slice-wise
non-linear B-spline refinement, 20 iterations). The composition and the iteration
count are SpinePrep's settings for cropped EPI, not a published recipe.

S7 combines the S6 warp with the S2 anatomy-to-template warp, and S8 uses the
inverse to bring anatomical masks into functional space.

## Parameters

The defaults are in `policy/S6_func_to_anat_registration.yaml`
([settings reference](../reference/settings.md#policys6_func_to_anat_registrationyaml)).

`registration.step1.algo`, `step2.algo`, `step3.algo`
: Defaults `centermassrot`, `columnwise`, `bsplinesyn`.

`registration.step3.iter`
: B-spline iterations. Default `20`.

`registration.anat_crop.dilate`
: Dilation of the anatomical cord mask used for cropping. Default `10x10x10`.

`registration.interpolation`
: Resampling for the QC images. Default `spline`.

`qc_thresholds.pass_dice_min`, `pass_dice_min_syn_fallback`, `fail_dice_below`
: Bands of the cord Dice gate (below). Defaults `0.85`, `0.80`, `0.65`.

The `cospi` preset does not change S6.

## Inputs and outputs

S6 reads the S5 outputs `<run>_desc-undistorted_funcref.nii.gz` and
`<run>_desc-undistorted_bold.nii.gz`, the S5 EPI cord segmentation, and the S2
`desc-cordref_<mod>` and `desc-cord_dseg_<mod>`. It writes, under
`derivatives/spineprep/sub-<id>/[ses-<id>/]func/`:

- `<run>_from-bold_to-anat_xfm.nii.gz`, with a JSON sidecar recording the policy
  hash, source, method, parameters and software versions;
- `<run>_from-anat_to-bold_xfm.nii.gz`;
- `<run>_space-anat_desc-mean_bold.nii.gz`: the mean BOLD in the anatomical grid,
  for QC;
- `<run>_desc-tsnr_funcref.nii.gz`: the tSNR map of the series.

The QC record is `logs/S6_func_to_anat_registration/<dataset>/qc.json`.

## Quality control

The gate is the 3D Dice overlap between the functional cord warped to the anatomy
and the anatomical cord. Because the registration maximises this overlap, a high
value mainly shows that the optimiser converged; it hardly changes when the cord is
shifted along its own axis. A run passes at 0.85 or above (0.80 when S5 used
`syn`), warns between that and 0.65, and fails below 0.65. These are SpinePrep's
operating points, not published values.

Four further measures are reported and can only warn. Mutual information between
the functional and the warped anatomical intensities within the functional cord
segmentation is a quantity the registration does not optimise, so it reflects
alignment of the cord tissue rather than of the outline. The 95th-percentile
Hausdorff distance (warns above 4 mm) flags a few cord voxels far from the anatomy;
it is coarse at EPI slice thickness and sensitive to one missing end slice. The
average symmetric surface distance gives the mean boundary disagreement. The
centreline round-trip drift (forward then inverse warp) is non-zero even for a good
registration, because `bsplinesyn` estimates the two directions separately.

Two figures under `derivatives/spineprep/sub-<id>/[ses-<id>/]figures/` show the
result: `desc-S6_bold_on_anat` (the BOLD and the anatomy with the cord contour,
axial and sagittal) and `desc-S6_cord_dice_per_slice`. A contour off the cord, or a
cord that rises or falls relative to the anatomy, indicates a failed registration;
a few low slices point to an end-slice problem, and uniformly middling values to a
global one.

## Limitations

Cord Dice cannot certify the registration alone; the overlay is the check. Each
slice is optimised separately, so an under-segmented or nearly circular cord can
admit deformation that varies from slice to slice. The result depends on the S2
and S5 cord segmentations. Distortion left in place by S5 (mode `none`) enters this
registration. When the anatomy used here (T2\*-weighted) differs from the one S2
registered to the template (T1w or T2w), S7 combines the two warps as if both
images were in the same position; see [S7](S7_normalization.md).

## References

- De Leener B, Lévy S, Dupont SM, et al. (2017). SCT: Spinal Cord Toolbox, an
  open-source software for processing spinal cord MRI data. NeuroImage.
  doi:10.1016/j.neuroimage.2016.10.009

---
*Checked against `src/spineprep/steps/s6/`,
`policy/S6_func_to_anat_registration.yaml` and a 26.1.0 output tree on
2026-10-27.*
