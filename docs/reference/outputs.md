# Outputs

Paths are relative to the output folder given on the command line. The names use these
placeholders:

`<dataset>`
:   `bidsapp_` followed by the input folder's name in lower case, with every run of characters
    other than letters and digits replaced by `_`. A dataset mounted at `/bids` is `bidsapp_bids`.

`<sub>`
:   `sub-<label>`, followed by `/ses-<label>` when the dataset has sessions.

`<source>`
:   the name of the input BOLD file without `_bold.nii.gz`, for example `sub-01_task-rest_run-01`.

`<anat>`
:   the suffix of the anatomical image S2 used as the cord reference: `T2w`, `T1w` or `T2star`.

The layout was read from a participant and group run with the `cospi` preset (S2B on, S5 `none`,
S9 smoothing on). Files written only by other settings are marked.

## Top level

| Path | Content |
|---|---|
| `derivatives/spineprep/` | the BIDS-Derivatives dataset: final outputs, figures and reports |
| `logs/<step>/<dataset>/qc.json` | each step's QC record; fields in [QC records](qc-schemas.md) |
| `logs/S10_qc_aggregation_and_release/qc.json` | the group level's QC record |
| `work/<step>/` | intermediate files; `work/S1_input_verify/<dataset>/bids_inventory.json` is the input inventory |
| `runs/S3_func_init_and_crop/<source>/` | S3's functional reference, cropped series, cord mask and frame metrics |
| `denoise/<source>/desc-denoised_bold.nii.gz` | S2B denoised BOLD (S2B on); the noise map is in `denoise/<source>/work/` |
| `dashboard/index.html` | step list linking every figure |
| `spineprep_run_manifest.json` | level, steps, status and exit code of the last invocation |
| `.bids_view/` | links to the selected subjects' input files (with `--participant-label`) |
| `.spineprep.lock` | held while a run uses the folder, so a second run stops instead of overlapping |

## Anatomical: `derivatives/spineprep/<dataset>/<sub>/anat/` (S2)

| File | Content |
|---|---|
| `<sub>_desc-cordref_<anat>.nii.gz` | anatomical cord reference |
| `<sub>_desc-cord_dseg_<anat>.nii.gz` | cord segmentation, with JSON sidecar |
| `<sub>_desc-canal_dseg_<anat>.nii.gz` | spinal canal segmentation |
| `<sub>_desc-totalspineseg_dseg_<anat>.nii.gz`, `_desc-tss_vertebrae_dseg_`, `_desc-tss_discs_dseg_` | TotalSpineSeg labels |
| `<sub>_desc-vertebral_labels_<anat>.nii.gz`, `<sub>_desc-disc_labels_<anat>.nii.gz` | vertebral and disc labels |
| `<sub>_desc-rootlets_dseg_<anat>.nii.gz` | spinal rootlets |

A T2\*-weighted image, when present, also gets `_desc-cordref_T2star` and `_desc-cord_dseg_T2star`.
The anatomical-to-template warps are in `derivatives/spineprep/<dataset>/<sub>/xfm/`:
`<sub>_from-cordref_to-PAM50_warp.nii.gz` and `<sub>_from-PAM50_to-cordref_warp.nii.gz`.

## Functional, S4 to S6: `derivatives/spineprep/<sub>/func/`

These steps write without the `<dataset>` level.

| File | Step | Content |
|---|---|---|
| `<source>_desc-mocoref_bold.nii.gz` | S4 | motion-corrected BOLD |
| `<source>_moco_params.tsv` | S4 | motion parameters per volume |
| `<source>_desc-undistorted_bold.nii.gz`, `_desc-undistorted_funcref.nii.gz` | S5 | distortion-corrected BOLD and reference (unchanged in `none` mode) |
| `<source>_from-bold_to-anat_xfm.nii.gz` (with JSON), `_from-anat_to-bold_xfm.nii.gz` | S6 | functional-anatomical transforms |
| `<source>_space-anat_desc-mean_bold.nii.gz` | S6 | mean BOLD in anatomical space |
| `<source>_desc-tsnr_funcref.nii.gz` | S6 | tSNR map of the functional reference |

## Functional, S7 to S9: `derivatives/spineprep/<dataset>/<sub>/func/`

| File | Step | Content |
|---|---|---|
| `<source>_from-bold_to-PAM50_xfm.nii.gz` (with JSON), `_from-PAM50_to-bold_xfm.nii.gz` | S7 | functional-template warps |
| `<source>_desc-PAM50cord_mask`, `_desc-PAM50csf_mask`, `_desc-PAM50gm_mask`, `_desc-PAM50wm_mask` | S7 | template masks in the run's native space |
| `<source>_desc-PAM50spinallevels`, `_desc-PAM50vertlevels`, `_desc-PAM50rootlets` | S7 | template level and rootlet labels in native space |
| `<source>_desc-PAM50atlas_probseg.nii.gz` (with JSON) | S7 | PAM50 probabilistic tract atlas in native space; one volume per parcel, named in the sidecar |
| `<source>_space-PAM50_desc-funcref.nii.gz` | S7 | functional reference in template space |
| `<source>_desc-confounds_timeseries.tsv` (with JSON) | S8 | confound table; the sidecar lists every column and its family |
| `<source>_desc-preproc_bold.nii.gz` (with JSON) | S9 | preprocessed BOLD in native space, not smoothed |
| `<source>_desc-smoothed_bold.nii.gz` (with JSON) | S9 | cord-smoothed BOLD (smoothing on) |
| `<source>_desc-preproc_funcref.nii.gz`, `_space-PAM50_desc-preproc_funcref.nii.gz` | S9 | mean of the preprocessed BOLD, native and template space |
| `<source>_desc-tsnr_native.nii.gz`, `_space-PAM50_desc-tsnr.nii.gz` | S9 | tSNR maps |
| `<source>_desc-tsnr_per_level.tsv` | S9 | tSNR per spinal level (PAM50 atlas) |

Unless stated otherwise, NIfTI files end in `.nii.gz`.

## Figures

Each step's figures are PNG files named `<source>_desc-<step>_<name>.png` (S2:
`<sub>_desc-S2_<name>.png`). S3 to S6 figures are in `derivatives/spineprep/<sub>/figures/`;
S2, S2B and S7 to S9 figures in `derivatives/spineprep/<dataset>/<sub>/figures/`. The S1
summary is `derivatives/spineprep/_S1/<dataset>/reports/<dataset>_desc-S1_dataset_summary.html`.

| Step | Figures |
|---|---|
| S2 | `cordmask_montage`, `crop_box_sagittal`, `pam50_reg_overlay`, `rootlets_montage`, `totalspineseg_montage` |
| S2B | `noise_sigma`, `residual_structure`, `tsnr_before_after` (S2B on) |
| S3 | `func_localization`, `funcref_montage`, `frame_metrics`, `crop_box_sagittal`, `t2_to_func_overlay` |
| S4 | `motion_traces`, `slicewise_heatmap`, `tsnr_comparison` |
| S5 | `distortion_effectiveness`, `slice_displacement`, `cord_dice_per_slice` (not observed in `none` mode) |
| S6 | `bold_on_anat`, `cord_dice_per_slice` |
| S7 | `pam50_on_func`, `cord_dice_per_level` |
| S8 | `carpet_plot`, `confound_columns`, `correlation_heatmap`, `fd_dvars_outliers`, `pnm_peaks` |
| S9 | `tsnr_map_axial`, `tsnr_per_level`, `smoothness_summary` |

## Group level (S10)

Reports and tables in `derivatives/spineprep/`, listed in [Group level](../howto/group.md): the
subject reports (`<dataset>/<sub>/<sub>_qc_report.html`), `group_report_<dataset>.html`,
`release_report.html`, `group_qc_dashboard.html`, `participants.tsv`, `metrics_index.*`,
`run_inventory.*`, `cohort_coverage_matrix.*`, `cohort_tsnr_heatmap.*`,
`reproducibility_receipt.json`, `methods.md`, `logs/CITATION.*`, `CITATION.cff` and `dataset_description.json`,
plus the figures `attrition_<dataset>.png`, `dist_<dataset>.png` and
`group_qc_metric_distributions.png`.
