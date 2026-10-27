# S10: QC aggregation and reports

S10 runs at the BIDS-App `group` level. It reads the QC records and figures of S1
to S9 and writes the subject and group reports, the metric tables, a
reproducibility receipt and a methods text. It processes no images.

## What it does

Every step's `qc.json` under `logs/` is collected into one table of runs, steps,
statuses and metrics. From it S10 builds a report per subject, linking one figure
per step; a group dashboard with one distribution per metric and one point per
subject, coloured by dataset, in the manner of group image-quality reports
(Esteban et al., 2017); and two cord-specific views: which spinal levels each
subject's data cover (C1 to T1) and the tSNR per spinal level across subjects,
from the S9 tables.

The reproducibility receipt records the time, host name, operating system, Python
version, the versions of SCT, FSL, ANTs and MRtrix3, the Python package versions,
the SpinePrep git commit and description, the preset in use, and a SHA-256 hash of
each step's settings. The host name is written into a file meant to be shared;
remove it before publishing if needed.

The methods text describes what ran, with the settings read from the policy files
in use, and comes with a bibliography. `participants.tsv` gives per subject the
number of runs, sessions and runs passed, warned and failed, the mean framewise
displacement, the median in-cord tSNR, and a recommendation: `review` when any run
failed or the tSNR is below 5, otherwise `include`. Framewise displacement does
not enter the recommendation.

## Parameters

The defaults are in `policy/S10_qc_aggregation_and_release.yaml`
([settings reference](../reference/settings.md#policys10_qc_aggregation_and_releaseyaml)).

`aggregation.group_dashboard.metric_distributions`
: Metrics shown on the group dashboard. Default: S4 mean FD, S6 cord Dice, S7 cord
Dice in functional space, S9 median tSNR.

`publication.participants_tsv.include_threshold_tsnr`
: tSNR below which a subject is marked `review`. Default `5.0`.

`qc_thresholds`
: The bands below.

The preset named by `SPINEPREP_PRESET` must also be set at the group level, so that
the methods text and the receipt describe the settings that ran.

## Inputs and outputs

S10 reads the QC records under `logs/` and the figures and tSNR tables under
`derivatives/spineprep/`. It writes, under `derivatives/spineprep/`:

- `release_report.html`: the entry page;
- `group_report_<dataset>.html`, `group_qc_dashboard.html`,
  `group_qc_metric_distributions.png`, `attrition_<dataset>.png`,
  `dist_<dataset>.png`: the group reports;
- `<dataset>/sub-<id>/sub-<id>_qc_report.html`: one report per subject;
- `metrics_index.tsv` and `.jsonl` (one row per step, run and metric),
  `run_inventory.tsv` and `.png` (steps completed and worst status per run);
- `cohort_coverage_matrix.tsv` and `.png`, `cohort_tsnr_heatmap.tsv` and `.png`;
- `participants.tsv` with `participants.json`, `dataset_description.json`
  (BIDS-Derivatives, `DatasetType: derivative`, with `GeneratedBy`), `CITATION.cff`;
- `reproducibility_receipt.json`;
- `logs/CITATION.md`, `.tex`, `.html` (the methods text) and `logs/CITATION.bib`.

The QC record is `logs/S10_qc_aggregation_and_release/qc.json`, without a dataset
level.

## Quality control

S10 checks the completeness of the output, not image quality. It fails when more
than 20 % of runs failed upstream or fewer than half the subjects have a report. It
warns when more than 5 % of runs failed, when more than 5 % of the expected
run-step QC records are missing, or when fewer than 80 % of subjects have a report.
The group reports are what the reviewer reads.

## Limitations

S10 reports what the steps recorded and adds no check of its own on the images.
Both cohort views use the spinal (segmental) levels of the PAM50 atlas, not
vertebral levels; the coverage metric keeps its older name, `vertebral_level_coverage`.

## References

- Esteban O, Birman D, Schaer M, et al. (2017). MRIQC: Advancing the automatic
  prediction of image quality in MRI from unseen sites. PLoS ONE.
  doi:10.1371/journal.pone.0184661

---
*Checked against `src/spineprep/steps/s10/`,
`policy/S10_qc_aggregation_and_release.yaml` and a 26.1.0 output tree on
2026-10-27.*
