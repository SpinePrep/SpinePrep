# S1: Input verify

S1 inventories the BIDS dataset, checks that it is complete and readable, and
writes the inventory every later step reads. It writes no images.

## What it does

Every file under the dataset root, excluding `derivatives/`, is listed and assigned
a modality from its BIDS folder and suffix: a NIfTI under `func/` whose name
contains `bold` is a functional run, any NIfTI under `anat/` is anatomical, any
NIfTI under `fmap/` is a fieldmap, and a `_physio.tsv[.gz]` file is a physiological
recording. All anatomical contrasts are kept, including T2\*-weighted and
multi-echo gradient-echo images, because S2 uses them. For each functional and
fieldmap run the sidecar fields are read following the BIDS inheritance principle
(Gorgolewski et al., 2016): the sidecar next to the file first, then each parent
folder up to the dataset root, so a top-level `task-rest_bold.json` applies to
every matching run. A fixed set of checks is then run and the dataset takes the
status of its worst check.

S1 has no settings file; its checks follow the BIDS specification.

Before S1, the BIDS-App runs a lightweight structural check of the input folder
and warns when a BOLD sidecar gives a field strength other than 3 T or a sequence
that does not look like EPI; the imaged cord region is not checked. Neither replaces
the BIDS validator, which should be run on the dataset beforehand.

## Checks

| Check | Severity | Condition |
|---|---|---|
| `any_runs_present` | FAIL | at least one run is found |
| `<sub>_<ses>_func_present` | FAIL | the session has a BOLD run |
| `<sub>_<ses>_anat_present` | WARN | the session has an anatomical image |
| `fmap_expected` | WARN | an expected fieldmap's `IntendedFor` matches a BOLD run |
| `physio_expected` | WARN | expected physiological recordings are found |
| `bold_repetition_time_present` | WARN | every BOLD run declares `RepetitionTime` |
| per-file integrity | FAIL | the file exists, is not empty and is not truncated (a compressed file is decompressed to check) |
| per-run NIfTI | FAIL / WARN | the BOLD is 4D; affine and voxel sizes are finite (FAIL); qform or sform code is set (WARN) |
| per-run fieldmap | WARN | `PhaseEncodingDirection` and `TotalReadoutTime` are present |
| per-run physiology | WARN | the sidecar declares `SamplingFrequency` |

The fieldmap fields are those topup needs to estimate the field from a
reversed phase-encode pair (Andersson et al., 2003). A gradient-echo fieldmap
(magnitude and phase images) does not carry them, so it raises this warning even
though nothing is wrong with it; S5 does not use gradient-echo fieldmaps.

## Inputs and outputs

The input is the read-only BIDS dataset. S1 writes:

- `work/S1_input_verify/<dataset>/bids_inventory.json`: files and runs with their
  acquisition metadata;
- `work/S1_input_verify/<dataset>/fix_plan.yaml`: the issues found, per file;
- `logs/S1_input_verify/<dataset>/runs.jsonl` and `qc.json`: per-run records and
  the step QC record.

## Quality control

`qc.json` records the number of checks passed, warned and failed, the number of
runs total, valid and flagged, and the number of functional, anatomical and
fieldmap runs.

The report is an HTML page,
`derivatives/spineprep/_S1/<dataset>/reports/<dataset>_desc-S1_dataset_summary.html`,
with three tables: a count summary, a subject-by-modality grid of file counts, and
the check table. A missing modality shows as an empty cell in the grid.

## Limitations

S1 checks file presence, header geometry and sidecar metadata, not image quality.
Whether a functional run covers the cord is decided in S3, where cord localisation
fails on a run without cord in the field of view.

## References

- Andersson JLR, Skare S, Ashburner J (2003). How to correct susceptibility
  distortions in spin-echo echo-planar images: application to diffusion tensor
  imaging. NeuroImage. doi:10.1016/S1053-8119(03)00336-7
- Gorgolewski KJ, Auer T, Calhoun VD, et al. (2016). The brain imaging data
  structure, a format for organizing and describing outputs of neuroimaging
  experiments. Scientific Data. doi:10.1038/sdata.2016.44

---
*Checked against `src/spineprep/steps/s1/` and a 26.1.0 output tree on 2026-10-27.*
