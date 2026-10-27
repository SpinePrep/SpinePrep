# Tutorial: preprocess one subject

This tutorial builds the SpinePrep container, preprocesses one subject of a public dataset with
the default settings, opens the QC report and finds the citation text. It uses Docker; for
Apptainer, see [Apptainer on HPC](howto/apptainer.md).

## What you need

- Docker, git, Python 3 with `pip`, and about 21 GB of free disk: 19 GB for the image, 0.5 GB for
  the subject's data and about 1 GB for the outputs.

The example is subject `sub-01` of the CoSpine motor dataset,
[OpenNeuro ds005884](https://openneuro.org/datasets/ds005884)
([doi:10.18112/openneuro.ds005884.v1.1.0](https://doi.org/10.18112/openneuro.ds005884.v1.1.0),
CC0). It has a T1-weighted image, a reversed-phase-encoding fieldmap pair for each task, and two
motor task runs (`task-motorL`, `task-motorR`), each with pulse and respiratory recordings.

SpinePrep was developed and tested on cervical spinal-cord EPI-BOLD at 3 T. Data at another field
strength, or from a sequence that does not look like EPI, are processed with a warning. Your own
dataset needs, for each subject, at least one functional run (`func/*_bold.nii.gz` with its JSON
sidecar) and one anatomical image of the cervical cord (`anat/*_T2w`, `*_T1w` or `*_T2star`);
physiological recordings and fieldmaps are used when present.

## 1. Build the image

SpinePrep is distributed as a build recipe rather than a prebuilt image: the image installs FSL,
whose licence you accept directly when you build it.

<!-- doc-command -->
```bash
git clone https://github.com/SpinePrep/SpinePrep.git
cd SpinePrep
git checkout v{{ version }}
docker build -f Dockerfile.spineprep \
  --build-arg GIT_SHA=$(git rev-parse HEAD) \
  --build-arg GIT_DESCRIBE=$(git describe --always --tags) \
  -t spineprep:{{ version }} .
```

The build downloads the Spinal Cord Toolbox (SCT), FSL, MRtrix3 and the SCT segmentation models,
and takes tens of minutes. The two `--build-arg` values record the SpinePrep commit in the
reproducibility receipt; without them the receipt says `unknown`.

Check the image:

<!-- doc-command -->
```bash
docker run --rm spineprep:{{ version }} --version
```

Then leave the clone; the rest of the tutorial runs in its parent folder:

<!-- doc-command -->
```bash
cd ..
```

## 2. Download the example subject

[openneuro-py](https://github.com/hoechenberger/openneuro-py) downloads part of an OpenNeuro
dataset. `--include` limits the download to one subject; the dataset's top-level BIDS files are
always downloaded as well.

<!-- doc-command -->
```bash
pip install openneuro-py
openneuro-py download --dataset=ds005884 --include=sub-01 --target-dir=ds005884
```

## 3. Run one subject

The `participant` level runs steps S1 to S9 for the subjects you name. Labels are given without
the `sub-` prefix.

<!-- doc-command -->
```bash
mkdir -p out
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/ds005884":/bids:ro -v "$PWD/out":/out \
  spineprep:{{ version }} /bids /out participant --participant-label 01
```

`--user` makes the output files yours instead of root's. Create the output folder first: if it does not exist, Docker creates it owned by root and SpinePrep cannot write to it. If files in the BIDS folder are symbolic
links to another location, mount that location as well, read-only and at the same path inside the
container, or the links will not resolve.

SpinePrep first checks the input and stops with a list of every problem it found (no subjects, an
unknown label, a subject without functional or anatomical data, an unreadable NIfTI). Warnings,
for example a subject without physiological recordings, do not stop the run. Each step then prints
one line, and a step that fails QC for some runs reports them and continues with the rest.

For this subject, S5 finds the fieldmap pairs and corrects both runs with FSL `topup`, and S8 adds
the physiological regressors. With 8 CPU cores the participant level took about 30 minutes, and
the image build about 10 minutes.

The output folder now contains `derivatives/spineprep/`, `logs/`, `work/` and a few other folders
described in [Outputs](reference/outputs.md).

## 4. Run the group level

The QC reports are written by the `group` level (S10), which reads everything already in the
output folder. Run it after the participant level:

<!-- doc-command -->
```bash
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/ds005884":/bids:ro -v "$PWD/out":/out \
  spineprep:{{ version }} /bids /out group
```

## 5. Read the QC report

SpinePrep names the dataset after the input folder: `bidsapp_` followed by the folder name in lower
case. Mounted at `/bids`, the dataset is `bidsapp_bids`, and the subject report is

```text
out/derivatives/spineprep/bidsapp_bids/sub-01/sub-01_qc_report.html
```

Open it in a browser; it needs no server. The report has four parts.

Summary
:   An advisory recommendation (`include`, `review` or `exclude`) with its reason, the mean
    framewise displacement, the median in-cord tSNR, and one PASS/WARN/FAIL chip per step. A run
    that failed a step, or a median in-cord tSNR below the floor set in
    `policy/S10_qc_aggregation_and_release.yaml`, moves the subject to `review`. The
    recommendation does not remove anything.

Anatomical reference (S2)
:   The cord segmentation, vertebral labels and PAM50 registration. The cord outline should follow
    the cord on every slice, and the template levels should land on the matching vertebrae.

Functional runs
:   One card per run with the step chips, the headline figures of S4, S5 and S9, a table of
    metrics, and a note naming the step and reason for any run that did not pass.

Confound model (S8)
:   The columns of the confound table to use in a GLM.

![S2 cord segmentation montage: sagittal view with the cord mask in red and axial slices along the cord](assets/qc/S2_cordmask_montage_example.png){ width="320" }

Each figure in the report is also a PNG, named after the run and the step (for example
`sub-01_task-motorL_desc-S4_motion_traces.png`). Figures of S3 to S6 are in
`derivatives/spineprep/sub-01/figures/`; those of S2 and S7 to S9 are in
`derivatives/spineprep/bidsapp_bids/sub-01/figures/`. The per-step reasoning
behind each figure is in the [Explanation](methods/overview.md) pages.

The group level also writes `group_report_bidsapp_bids.html` (inclusion table, metric
distributions, per-level views, run attrition through the chain) and `release_report.html`, which
links every report, in `derivatives/spineprep/`.

## 6. Use the outputs

For a first-level analysis in native space, each run has

- `desc-preproc_bold.nii.gz`: motion- and distortion-corrected BOLD, not smoothed by default;
- `desc-confounds_timeseries.tsv` and its JSON sidecar describing every column;
- `desc-PAM50cord_mask`, `desc-PAM50spinallevels` and the other template masks, already in the
  run's native space;
- `from-bold_to-PAM50_xfm.nii.gz` and its inverse, to move results to and from the PAM50 template.

They are under `derivatives/spineprep/bidsapp_bids/sub-01/func/`, named after the input run, for
example `sub-01_task-motorL_desc-preproc_bold.nii.gz`. The full list is in
[Outputs](reference/outputs.md).

## 7. Cite

The group level writes a methods paragraph for this run, built from the settings it used and the
tool versions it recorded, to `derivatives/spineprep/methods.md`; the same text and its references
are in `derivatives/spineprep/logs/CITATION.{md,tex,html,bib}`. It is released under CC0 and may be
copied into a methods section. How to cite SpinePrep
itself is on the [Cite](cite.md) page.

## Next

- [Use a preset](howto/presets.md) to run with a study's settings.
- [Run a subset of subjects](howto/subset.md) and [the group level](howto/group.md) for a full
  dataset.
- [Command line](reference/cli.md) for every option.
