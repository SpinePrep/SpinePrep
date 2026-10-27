<p align="center">
  <a href="https://spineprep.com"><img src="docs/assets/og.png" alt="SpinePrep" width="820"></a>
</p>

<p align="center">
  <a href="https://github.com/SpinePrep/SpinePrep/actions/workflows/ci.yml"><img src="https://github.com/SpinePrep/SpinePrep/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://pypi.org/project/spineprep/"><img src="https://img.shields.io/pypi/v/spineprep?color=1f6f7f&label=PyPI" alt="PyPI"></a>
  <a href="https://doi.org/10.5281/zenodo.21294696"><img src="https://img.shields.io/badge/DOI-10.5281%2Fzenodo.21294696-1f6f7f" alt="DOI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-green" alt="License"></a>
  <a href="https://spineprep.com/"><img src="https://img.shields.io/badge/docs-spineprep.com-brightgreen" alt="Documentation"></a>
</p>

# SpinePrep

SpinePrep preprocesses human spinal-cord fMRI. It is a containerised BIDS-App: a BIDS dataset goes
in, and preprocessed BOLD, confound tables, PAM50 transforms and masks, and a QC report per
subject come out. The image processing is done by the
[Spinal Cord Toolbox](https://spinalcordtoolbox.com/) (SCT), FSL, ANTs and the PAM50 template, and
by MRtrix3 when denoising is turned on. SpinePrep chains them, records what ran, and checks each
step with its own metric and figure.

Version 26.2.0. Developed and tested on cervical spinal-cord EPI-BOLD at 3 T; input at another
field strength or from a non-EPI sequence is processed with a warning.

Documentation: **[spineprep.com](https://spineprep.com/)**, starting with the
[tutorial](https://spineprep.com/tutorial/).

## Install and run

SpinePrep is distributed as a build recipe rather than a prebuilt image: the image installs FSL,
whose licence you accept directly when you build it.

```bash
git clone https://github.com/SpinePrep/SpinePrep.git
cd SpinePrep
docker build -f Dockerfile.spineprep \
  --build-arg GIT_SHA=$(git rev-parse HEAD) \
  --build-arg GIT_DESCRIBE=$(git describe --always --tags) \
  -t spineprep:26.2.0 .
```

Run the participant level (S1 to S9) for one or more subjects, then the group level (S10), which
writes the QC reports:

```bash
mkdir -p /path/to/out
docker run --rm --user "$(id -u):$(id -g)" \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:26.2.0 /bids /out participant --participant-label 01
docker run --rm --user "$(id -u):$(id -g)" \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:26.2.0 /bids /out group
```

The subject report is `derivatives/spineprep/bidsapp_bids/sub-01/sub-01_qc_report.html` in the
output folder (the dataset is named `bidsapp_` plus the input folder's name). For Apptainer,
presets, physiological recordings and fieldmaps, see the
[how-to guides](https://spineprep.com/howto/presets/).

`pip install spineprep` installs the Python layer only; running the pipeline outside the container
also needs SCT and FSL on the `PATH`, and MRtrix3 when denoising is on.

## Pipeline

`participant` runs S1 to S9; `group` runs S10. Final outputs are under
`derivatives/spineprep/<dataset>/sub-<label>/[ses-<label>/]`; S4 to S6 write under
`derivatives/spineprep/sub-<label>/[ses-<label>/]`, without the dataset level. Each step writes
its QC record to `logs/<step>/<dataset>/qc.json`. The full list is in
[Outputs](https://spineprep.com/reference/outputs/).

| Step | What it does | Input | Output | QC picture |
|---|---|---|---|---|
| S0 | Developer environment check; not run by the BIDS-App | runtime, images, PAM50 | `logs/S0_setup_qc.json` | none (check list) |
| S1 | Inventories and checks the BIDS dataset | BIDS dataset | `work/S1_input_verify/<dataset>/bids_inventory.json` | HTML: counts, subject-by-modality grid, checks |
| S2 | Anatomical cord reference, segmentation, labels, PAM50 registration | anat (S1) | `anat/` cordref, cord seg, labels; `xfm/` warps | montages, crop box, PAM50 overlay |
| S2B | Optional MP-PCA denoising of raw BOLD (off by default; needs MRtrix3 `dwidenoise`) | raw BOLD (S1) | `denoise/<run>/desc-denoised_bold` | noise map, tSNR before/after, residual |
| S3 | Functional reference, outlier frames, crop to cord | BOLD (S1 or S2B), S2 ref | `runs/S3_func_init_and_crop/<run>/` | localisation, frame metrics, crop box |
| S4 | Two-stage cord motion correction | S3 crop, ref, mask | `func/` `desc-mocoref_bold`, `moco_params.tsv` | motion traces, slice-wise shift, tSNR before/after |
| S5 | Distortion correction (topup with a reversed-phase-encoding pair; otherwise none by default) | S4 series, S2 ref, fieldmaps | `func/` `desc-undistorted_bold` | A-P displacement, cord Dice, before/after |
| S6 | Cord-driven BOLD-to-anatomy registration | S5 outputs, S2 ref | `func/` `from-bold_to-anat_xfm`, inverse, mean BOLD | BOLD on anatomy, cord Dice per slice |
| S7 | BOLD-to-PAM50 warps; PAM50 masks and labels in native space | S6 and S2 warps | `func/` `from-bold_to-PAM50_xfm`, PAM50 masks | PAM50 cord on funcref, cord Dice per level |
| S8 | Confound table: motion, FD, DVARS, CSF, physiological regressors, cosine | S3-S7 outputs, physio | `func/` `desc-confounds_timeseries` | carpet, correlations, outliers, physio |
| S9 | Native-space preprocessed BOLD and tSNR (unsmoothed by default) | S5 series, S7 warp | `func/` `desc-preproc_bold`, tSNR maps and table | axial tSNR map, tSNR per level |
| S10 | Aggregates QC and writes the reports | all QC records | HTML reports, metrics index, receipt, methods text | HTML reports, coverage matrix, tSNR heatmap |

## Settings and presets

Every step reads its settings from `policy/<step>.yaml`, each value with the paper it comes from.
A preset in `policy/presets/<name>/` changes some of them and is selected with
`-e SPINEPREP_PRESET=<name>` at both levels; the shipped preset `cospi` turns S2B denoising and S9
smoothing on and sets S5 to `none`. The preset in use is recorded in the reproducibility receipt.
All settings: [Settings](https://spineprep.com/reference/settings/); environment variables:
[Environment variables](https://spineprep.com/reference/environment/).

## Citation

Cite the software and the tools it runs; each group-level run writes a methods paragraph with the
references for that run to `derivatives/spineprep/methods.md`.

```bibtex
@software{spineprep,
  title   = {SpinePrep: a containerised BIDS-App for spinal-cord fMRI preprocessing},
  author  = {Sharifi, Kiomars},
  year    = {2026},
  version = {26.2.0},
  doi     = {10.5281/zenodo.21294696},
  url     = {https://spineprep.com}
}
```

GitHub's "Cite this repository" button reads [`CITATION.cff`](CITATION.cff). The tool references
are on the [Cite](https://spineprep.com/cite/) page.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md). Questions
and bug reports go to the [issue tracker](https://github.com/SpinePrep/SpinePrep/issues).

## Licence

Apache-2.0; see [LICENSE](LICENSE). The tools SpinePrep runs have their own licences; see
[NOTICE](NOTICE).
