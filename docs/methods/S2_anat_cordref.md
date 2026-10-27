# S2: Anatomical cord reference

S2 builds a native-space anatomical cord reference for each subject (and session),
segments the cord, spine and rootlets on it, and registers it to the PAM50
template. Its warps anchor template normalisation in S7.

## What it does

The primary reference is chosen by contrast, T2w before T1w. It should cover the
upper cervical spine, because vertebral labelling starts from the upper discs; a
T2\*-weighted image, which usually covers only a short cord segment, is not used as
the primary reference. When a T2\*-weighted image is also present, a second reference is
built in that contrast for the functional-to-anatomical registration in S5 and S6,
where it matches the contrast of gradient-echo EPI. A multi-echo gradient-echo
acquisition is combined into one image by the root-mean-square across echoes and
the mean across runs, after a rigid alignment of the runs
(`sct_register_multimodal`). Each reference is reoriented to RPI.

The cord is segmented with `sct_deepseg spinalcord`, the contrast-agnostic model of
Bédard et al. (2025), which was trained to give soft segmentations that are stable
across MRI contrasts. The reference is then cropped to a 60 mm region around the
cord centreline. Vertebrae, discs, spinal canal and cord are labelled in one pass
with TotalSpineSeg (`sct_deepseg totalspineseg`;
[repository](https://github.com/neuropoly/totalspineseg)). The disc labels are reduced to the
single-voxel points `sct_register_to_template` expects, placed at the posterior tip
of each disc at its mid superior-inferior level. The disc sequence is checked:
labels must be contiguous over the imaged span and ordered monotonically along the
superior-inferior axis, and a subject that fails this check is warned.

On T2w and T1w references, dorsal cervical rootlets are segmented with
`sct_deepseg rootlets` (Valošek et al., 2024). The reference is registered to PAM50
(De Leener et al., 2018) with `sct_register_to_template` at its default parameters,
using the rootlets and discs when rootlets are available and the discs alone
otherwise or when the rootlet-driven registration fails. Rootlets mark the spinal
segments, which vertebral levels only approximate; registration driven by rootlets
gave larger activation clusters and higher Z scores in a task fMRI comparison
(Bédard et al., 2025b). A missing interior rootlet level (at most two in a row) is
filled in the registration input by interpolating between its neighbours, because
`sct_register_to_template` in SCT 7.1 fails on a non-contiguous sequence; the
written rootlet segmentation is left as found, and the QC record notes the
interpolation.

## Parameters

The defaults are in `policy/S2_anat_cordref.yaml`
([settings reference](../reference/settings.md#policys2_anat_cordrefyaml)).

`selection.preference`
: Contrast order for the primary reference. Default `T2w`, then `T1w`.

`selection.secondary_cordref_preference`
: Contrast of the second reference used by S5 and S6. Default `T2star`.

`megre_synthesis.echo_combine`, `megre_synthesis.run_combine`
: Multi-echo combination. Defaults `rms` across echoes, `mean` across runs.

`segmentation.cord_method`
: Cord model. Default `contrast_agnostic`; `totalspineseg` takes the cord from the
TotalSpineSeg output instead.

`crop.mask_diameter_mm`
: Size of the crop around the cord. Default `60`.

`registration.prefer_rootlets`
: Use the rootlets for template registration when available. Default `true`.

`qc_thresholds.per_level_pass_min`, `per_level_fail_below`
: Bands of the registration gate (below). Defaults `0.90` and `0.85`.

The `cospi` preset does not change S2.

## Inputs and outputs

The input is the subject's anatomical images from the S1 inventory. Under
`derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]`, S2 writes, with `<mod>` the
reference contrast (`T2w`, `T1w` or `T2star`):

- `anat/sub-<id>_desc-cordref_<mod>.nii.gz`: the cropped reference;
- `anat/sub-<id>_desc-cord_dseg_<mod>.nii.gz` (with a JSON sidecar): the cord
  segmentation;
- `anat/sub-<id>_desc-canal_dseg_<mod>`, `desc-vertebral_labels_<mod>`,
  `desc-disc_labels_<mod>`, `desc-totalspineseg_dseg_<mod>`,
  `desc-tss_vertebrae_dseg_<mod>`, `desc-tss_discs_dseg_<mod>`: the TotalSpineSeg
  outputs and the derived labels;
- `anat/sub-<id>_desc-rootlets_dseg_<mod>.nii.gz`: the rootlets, when segmented;
- `xfm/sub-<id>_from-cordref_to-PAM50_warp.nii.gz` and
  `xfm/sub-<id>_from-PAM50_to-cordref_warp.nii.gz`.

The QC record is `logs/S2_anat_cordref/<dataset>/qc.json`.

## Quality control

The step metric is the median, over vertebral levels, of the Dice overlap between
the PAM50 cord warped into native space and the native cord segmentation. A level-wise
median is used because a whole-cord Dice depends on how much of the cord the
image covers and hardly changes when a tube is shifted along its own axis. A
subject passes at 0.90 or above, warns between 0.85 and 0.90 and fails below 0.85.
A single level below 0.50 adds a warning. These bands are SpinePrep's operating
points, not published values. A failure here removes the whole subject, since every
run is normalised through this registration. The whole-cord Dice is reported and
used only when per-level values cannot be computed (pass 0.80, fail below 0.60).

Five figures under `figures/` support the metric: `desc-S2_cordmask_montage`,
`desc-S2_totalspineseg_montage` (vertebrae, discs, cord and canal),
`desc-S2_rootlets_montage`, `desc-S2_crop_box_sagittal` and
`desc-S2_pam50_reg_overlay` (the warped PAM50 cord on the native anatomy). The
overlay shows whether the template cord follows the native cord in cross-section
and along its length; the TotalSpineSeg montage shows whether the levels are
labelled correctly.

## Limitations

The cord segmentation anchors registration and is not meant as a morphometric
measurement. Vertebral labelling depends on one network; the disc-order check
catches gross mislabelling but not a labelling shifted by one level throughout. A
field of view that misses the upper cervical spine cannot be labelled. Rootlets are
segmented on T2w and T1w references only.

## References

- Bédard S, Karthik EN, Tsagkas C, et al. (2025). Towards contrast-agnostic soft
  segmentation of the spinal cord. Medical Image Analysis.
  doi:10.1016/j.media.2025.103473
- Bédard S, Valošek J, Oliva V, et al. (2025b). Rootlets-based registration to the
  PAM50 spinal cord template. Imaging Neuroscience. doi:10.1162/imag.a.123
- De Leener B, Fonov VS, Collins DL, et al. (2018). PAM50: Unbiased multimodal
  template of the brainstem and spinal cord aligned with the ICBM152 space.
  NeuroImage. doi:10.1016/j.neuroimage.2017.10.041
- Valošek J, Mathieu T, Schlienger R, et al. (2024). Automatic segmentation of the
  spinal cord nerve rootlets. Imaging Neuroscience. doi:10.1162/imag_a_00218

---
*Checked against `src/spineprep/steps/s2/`, `policy/S2_anat_cordref.yaml` and a
26.1.0 output tree on 2026-10-27.*
