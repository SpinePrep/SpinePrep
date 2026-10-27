---
search:
  boost: 2
---

# S7: Template normalisation

S7 composes each run's transform to the PAM50 template and brings the template's
masks and atlases into the run's native functional space. The 4D series is not
resampled.

## What it does

The S6 BOLD-to-anatomy warp and the S2 anatomy-to-PAM50 warp are concatenated with
`sct_concat_transfo` into one BOLD-to-PAM50 warp, and likewise in the inverse
direction. The inverse is then used by `sct_warp_template` to resample the PAM50
masks and atlases (De Leener et al., 2018) into the native functional grid: masks
and labels with nearest-neighbour interpolation, the functional reference preview
with spline interpolation. The analysis can thus stay in native space with
template regions brought to the data, as in cord studies that carry out
connectivity "in native space" and use `sct_warp_template` for the masks (Kaptan
et al., 2023). An analyst's first-level maps can be moved to PAM50 for group
analysis with the stored warps.

S6 registers to the T2\*-weighted anatomy when there is one, whereas S2 registers
the T1w or T2w anatomy to PAM50. The two warps are composed in scanner
coordinates, which assumes that the subject did not move between those two
anatomical acquisitions. SpinePrep does not estimate the link between them. When
`SPINEPREP_T2LINK_ROOT` points to a folder holding
`sub-<id>/warp_T2star_to_T2w.nii.gz` and `sub-<id>/warp_T2w_to_T2star.nii.gz`,
computed outside SpinePrep, S7 inserts them into the composition.

An optional refinement registers the functional reference directly to `PAM50_t2s`
(`sct_register_multimodal`, initialised by the composed warp: `slicereg` on the
segmentation, then `bsplinesyn` on the image, 5 iterations, gradient step 0.5). It
is off by default, since S6 has already aligned the functional cord to the
anatomy.

## Parameters

The defaults are in `policy/S7_template_normalization.yaml`
([settings reference](../reference/settings.md#policys7_template_normalizationyaml)).

`refinement.enable`
: Run the direct EPI-to-template refinement. Default `false`.

`template.reference_modality`
: PAM50 contrast for refinement and the preview. Default `T2s`.

`atlas.masks_to_emit`
: Template images written in native space. Default: cord, CSF, white matter, grey
matter, spinal levels, vertebral levels and rootlets.

`qc_thresholds.per_level_pass_min`, `per_level_fail_below`, `per_level_broken_below`
: Bands of the per-level gate (below). Defaults `0.90`, `0.85`, `0.50`.

The `cospi` preset does not change S7.

## Inputs and outputs

S7 reads the S6 warps, the S2 warps under `xfm/` and the S2 anatomy, for runs that
passed or warned in both S2 and S6. It writes, under
`derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]func/`:

- `<run>_from-bold_to-PAM50_xfm.nii.gz` (with a JSON sidecar) and
  `<run>_from-PAM50_to-bold_xfm.nii.gz`: the composite warps, as SCT displacement
  fields;
- `<run>_space-PAM50_desc-funcref.nii.gz`: the functional reference in PAM50, for
  QC;
- `<run>_desc-PAM50cord_mask`, `desc-PAM50csf_mask`, `desc-PAM50wm_mask`,
  `desc-PAM50gm_mask`: template masks in native functional space;
- `<run>_desc-PAM50spinallevels` (spinal segments), `desc-PAM50vertlevels`
  (vertebral levels) and `desc-PAM50rootlets`: label images in native space;
- `<run>_desc-PAM50atlas_probseg.nii.gz` with a JSON label table: the PAM50
  probabilistic white- and grey-matter atlas as one 4D image.

The QC record is `logs/S7_template_normalization/<dataset>/qc.json`.

## Quality control

The metric is cord Dice in native functional space, between the PAM50 cord warped
through the composite transform and the functional cord segmentation, computed
for each PAM50 spinal level (the slices that level occupies). The gate is the median over levels: a run passes at
0.90 or above, warns between 0.85 and 0.90 and fails below 0.85; any single level
below 0.50 adds a warning, which usually marks a partial edge slice. A run also
fails when a transform is missing or a command fails. Per-level values are used
because a whole-volume Dice depends on how many levels the acquisition covers;
reporting by segment is common in cord fMRI (Dabbagh et al., 2024), but this gate
and its bands are SpinePrep's own. The whole-volume Dice (pass 0.80, fail below
0.65) is used only when per-level values cannot be computed.

The metric is partly a convergence check, since the BOLD-to-anatomy half of the
transform was driven by the functional cord segmentation. The anatomy-to-template
half never saw that segmentation, so a low value still points to a composition
problem. A centreline round-trip drift is reported without gating.

Two figures under `derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]figures/`
show the result: `desc-S7_pam50_on_func` (the functional reference with the warped
PAM50 cord contour) and `desc-S7_cord_dice_per_level`.

## Limitations

The composite warp carries the errors of both registrations, and the metric cannot
separate them. Motion between the T2\*-weighted and the primary anatomical
acquisitions is not corrected unless link warps are supplied. The atlases cover the
whole cord, but the defaults and gates were set on cervical data.

## References

- Dabbagh A, Horn U, Kaptan M, et al. (2024). Reliability of task-based fMRI in
  the dorsal horn of the human spinal cord. Imaging Neuroscience.
  doi:10.1162/imag_a_00273
- De Leener B, Fonov VS, Collins DL, et al. (2018). PAM50: Unbiased multimodal
  template of the brainstem and spinal cord aligned with the ICBM152 space.
  NeuroImage. doi:10.1016/j.neuroimage.2017.10.041
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152

---
*Checked against `src/spineprep/steps/s7/`, `policy/S7_template_normalization.yaml`
and a 26.1.0 output tree on 2026-10-27.*
