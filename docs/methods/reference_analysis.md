---
search:
  boost: 1
---

# Reference analysis (demonstration)

This page shows one way to use SpinePrep's derivatives. It is not part of the
pipeline, never runs during a `participant` or `group` call, and is not validated.
SpinePrep stops at the derivatives; the analysis is the user's.

!!! warning "Known issue"
    In the current version the command does not run. `spineprep reference-analysis`
    stops with an error before reaching the analysis, and the code looks for its
    inputs under `derivatives/spineprep/sub-<id>/func/`, whereas S7 to S9 write them
    under `derivatives/spineprep/<dataset>/sub-<id>/func/`. The method below is what
    the code implements.

## What it does

For one run, the example computes connectivity between PAM50 spinal levels in
native functional space. Kaptan et al. (2023) likewise estimated cord connectivity
in native space with template regions brought to the data, though between
grey-matter horns rather than levels. The example:

1. It reads the S9 `desc-preproc_bold`, the S8 `desc-confounds_timeseries.tsv` and
   the S7 `desc-PAM50spinallevels` and `desc-PAM50cord_mask`, all in native
   functional space.
2. It regresses the confounds out slice by slice. Each slice is fitted with the
   columns that apply to every slice (motion, outlier indicators, RETROICOR,
   cosine drift) plus its own `csf_sliceNN_pcK` columns, in one simultaneous
   least-squares fit. Fitting drift and censoring in one model avoids the
   reintroduction of artefacts that filtering before censoring can cause (Carp,
   2013).
3. It averages the residual time series within the cord for each spinal level.
4. It computes the Pearson correlation between levels.

It writes `reference_analysis/sub-<id>/<run>_desc-levelconnectivity_matrix.tsv`,
`<run>_desc-levelconnectivity_heatmap.png` and `<run>_reference_analysis.json`,
which records the inputs, the columns used and the number of regressors per slice.
Every output is labelled as a demonstration.

Fitting all columns of the S8 table at once, rather than slice by slice, would use
every slice's CSF columns in every slice's model; the design can then approach or
exceed the number of volumes.

The choice of confounds, regions and connectivity measure is the analyst's. The
example runs no task model, no group statistics and no thresholding, and moves
nothing to template space.

## Usage

```bash
spineprep reference-analysis <out_dir> --subject <id> --run-id <run> [--session <ses>]
```

`<run>` is the file-name prefix of the S9 `desc-preproc_bold`, for example
`sub-01_task-rest_run-01`.

## References

- Carp J (2013). Optimizing the order of operations for movement scrubbing:
  Comment on Power et al. NeuroImage. doi:10.1016/j.neuroimage.2011.12.061
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152

---
*Checked against `src/spineprep/reference_analysis.py` and `src/spineprep/cli.py`
on 2026-10-27.*
