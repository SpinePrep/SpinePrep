# Group level

The `group` level runs S10. It reads the QC records and figures already in the output folder and
writes the reports; it does not read the BIDS input, and `--participant-label` has no effect on it.

<!-- doc-command -->
```bash
docker run --rm --user "$(id -u):$(id -g)" \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:{{ version }} /bids /out group
```

Run it after the participant level, with the same [preset](presets.md) if one was used. It covers
every run recorded in that output folder, including those of earlier participant runs (see
[Run a subset of subjects](subset.md)). A group-level failure stops with a non-zero exit code.

## What it writes

In `derivatives/spineprep/`:

| File | Content |
|---|---|
| `<dataset>/sub-<label>/sub-<label>_qc_report.html` | one report per subject |
| `group_report_<dataset>.html` | inclusion table, QC metric distributions, per-level views, run attrition, WARN/FAIL by step |
| `release_report.html` | links to every report and release file |
| `group_qc_dashboard.html` | step-by-step QC overview |
| `participants.tsv`, `participants.json` | one row per subject: runs passed, warned and failed, mean FD, median in-cord tSNR, advisory recommendation |
| `metrics_index.tsv`, `metrics_index.jsonl` | one row per QC metric, with its step, run and status |
| `run_inventory.tsv` | per run: steps completed and the worst status |
| `cohort_coverage_matrix.tsv` | per run and spinal level: cord Dice of the template registration |
| `cohort_tsnr_heatmap.tsv` | per run and spinal level: mean tSNR |
| `reproducibility_receipt.json` | tool versions, Python package versions, SpinePrep commit, preset name, hash of each step's settings, host name, operating system and time |
| `methods.md` | methods paragraph for this run (CC0) |
| `logs/CITATION.{md,tex,bib,html}` | the same paragraph with its references |
| `CITATION.cff`, `dataset_description.json` | citation and BIDS-Derivatives description of the output |

The receipt records the host name of the machine that ran the group level; remove it before
sharing the receipt if that matters.

The output folder also gets `spineprep_run_manifest.json`, which each invocation rewrites with its
own level, steps, status and exit code. After the group level it describes the group level only.
All output files are listed in [Outputs](../reference/outputs.md).
