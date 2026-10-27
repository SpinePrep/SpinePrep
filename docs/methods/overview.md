# Methods overview

SpinePrep preprocesses spinal cord fMRI from a BIDS dataset to native-space,
GLM-ready derivatives, with a quality-control record and a visual report for every
step. The methods are those of the tools it runs: the Spinal Cord Toolbox (SCT;
De Leener et al., 2017), FSL (Jenkinson et al., 2012), MRtrix3 (Tournier et al.,
2019) and the PAM50 template (De Leener et al., 2018). SpinePrep chooses their
settings, chains them, and checks each result.

## The chain

The pipeline runs as a BIDS-App (Gorgolewski et al., 2017). The `participant`
level runs S1 to S9 for each subject; the `group` level runs S10 over everything
in the output directory.

| Step | Name | What it produces |
|---|---|---|
| [S1](S1_input_verify.md) | Input verify | inventory of the BIDS dataset and checks of its completeness |
| [S2](S2_anat_cordref.md) | Anatomical cord reference | cord, canal, vertebral and rootlet segmentations; anatomy-to-PAM50 warps |
| [S2B](S2B_func_denoise.md) | Functional denoising | MP-PCA thermal-noise denoising of the raw BOLD; off by default |
| [S3](S3_func_init_and_crop.md) | Functional initialisation and crop | functional reference, frame metrics, cord-centred crop |
| [S4](S4_motion_correction.md) | Motion correction | in-plane bulk then slice-wise motion correction |
| [S5](S5_distortion_correction.md) | Distortion correction | topup when a reversed phase-encode pair exists; otherwise the distortion is measured and left uncorrected |
| [S6](S6_registration.md) | Functional-to-anatomical registration | cord-segmentation-driven warps between BOLD and anatomy |
| [S7](S7_normalization.md) | Template normalisation | composite BOLD-to-PAM50 warps; PAM50 masks and atlases in native functional space |
| [S8](S8_confounds.md) | Confounds | per-run confound table: motion, outlier frames, CSF, RETROICOR, cosine drift |
| [S9](S9_primary_functional_derivatives.md) | Functional derivatives | preprocessed BOLD in native space, tSNR maps and per-level tSNR |
| [S10](S10_qc_aggregation_and_release.md) | QC aggregation | subject and group reports, metric tables, reproducibility receipt, methods text |

Each step reads the QC record of the step before it and processes only the runs
that step passed or warned. A failed run stops at the step that failed it; the
other runs continue. S0 is a developer environment check and does not run in the
BIDS-App ([S0](S0_setup.md)).

The functional series is resampled in space by S4 (motion correction) and, when a
correction is applied, by S5. It is never resampled into the anatomical or template
grid: S6 and S7 store transforms, and S7 brings the template masks into the native
functional grid instead. No slice-timing correction is applied; slice timing is
read only by S8, to build the RETROICOR regressors, and an analyst who needs it for
an event-related design must model it in the analysis. No high-pass filter,
confound regression or smoothing is applied to the primary derivative; S8 supplies
the regressors and S9 can add a smoothed copy on request.

## Settings and presets

Every tunable value lives in a YAML file per step under `policy/`, versioned with
the code; the [settings reference](../reference/settings.md) shows each file with
its comments. A preset changes a few defaults without editing the files: set
`SPINEPREP_PRESET=<name>` at both the participant and the group level. The one
shipped preset, `cospi`, changes three values.

| Step | Setting | Default | `cospi` |
|---|---|---|---|
| S2B | `enabled` | `false` | `true`, with `nthreads: 8` |
| S5 | `distortion_correction.prefer_mode` | `auto` | `none` |
| S9 | `smoothing.enabled` | `false` | `true` (σ 1, 1, 5 mm) |

## Where outputs go

All paths below are relative to the output directory given to the BIDS-App.
`<dataset>` is `bidsapp_` followed by the name of the input BIDS folder (a dataset
mounted at `/bids` in a container becomes `bidsapp_bids`).

`derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]`
: S2 anatomy (`anat/`, `xfm/`) and the S7, S8 and S9 functional outputs (`func/`),
with the S2, S2B and S7 to S9 figures (`figures/`) and the subject report.

`derivatives/spineprep/sub-<id>/[ses-<id>/]`
: The S4, S5 and S6 functional outputs (`func/`) and the S3 to S6 figures
(`figures/`). These steps write without the `<dataset>` level.

`derivatives/spineprep/`
: The S10 group reports, tables and receipt.

`runs/`, `denoise/`, `work/`, `logs/`
: Intermediate files of S3, S2B and the other steps, and each step's QC record at
`logs/<step>/<dataset>/qc.json`.

## References

- De Leener B, Lévy S, Dupont SM, et al. (2017). SCT: Spinal Cord Toolbox, an
  open-source software for processing spinal cord MRI data. NeuroImage.
  doi:10.1016/j.neuroimage.2016.10.009
- De Leener B, Fonov VS, Collins DL, et al. (2018). PAM50: Unbiased multimodal
  template of the brainstem and spinal cord aligned with the ICBM152 space.
  NeuroImage. doi:10.1016/j.neuroimage.2017.10.041
- Gorgolewski KJ, Alfaro-Almagro F, Auer T, et al. (2017). BIDS apps: Improving
  ease of use, accessibility, and reproducibility of neuroimaging data analysis
  methods. PLoS Computational Biology. doi:10.1371/journal.pcbi.1005209
- Jenkinson M, Beckmann CF, Behrens TE, et al. (2012). FSL. NeuroImage.
  doi:10.1016/j.neuroimage.2011.09.015
- Tournier J-D, Smith R, Raffelt D, et al. (2019). MRtrix3: A fast, flexible and
  open software framework for medical image processing and visualisation.
  NeuroImage. doi:10.1016/j.neuroimage.2019.116137

---
*Checked against `src/spineprep/bids_app.py`, `policy/` and a 26.1.0 output tree
on 2026-10-27.*
