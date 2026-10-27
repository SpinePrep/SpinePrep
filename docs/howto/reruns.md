# Reruns and reuse

Running the participant level again into the same output folder repeats every step for the
selected subjects and replaces their outputs and their entries in the QC records; other subjects'
entries stay. Two steps reuse earlier work:

- S3 reuses a run's functional reference and frame metrics when all three files are present in its
  work folder (`runs/S3_func_init_and_crop/<run>/`) and readable; otherwise it recomputes them.
- S9 reuses a run's earlier result when its final derivative exists and the earlier record was made
  by the same S9 code and the same S9 settings. Any change to either recomputes it. Set
  `SPINEPREP_S9_FORCE=1` to recompute S9 regardless.

The other steps recompute their outputs, although some intermediate files in `work/` may be kept
between runs. When S2's vertebral labelling (TotalSpineSeg) fails, S2 reports the failure and does
not fall back to labels left by an earlier run.

## Start clean

To be certain that nothing from an earlier run is reused, write to a new, empty output folder.
This is also the way to compare two settings or two versions: one output folder each, and compare
their `reproducibility_receipt.json` files to see what differs.

## Rerun after a failure

When one step fails for some runs, the participant level continues with the runs that passed and
the reports show which runs stopped where and why. It stops only when a step crashed without
writing its QC record, or when every run failed that step. After fixing the cause (a missing
sidecar field, a fieldmap, a setting), rerun the participant level for the same subjects and then
the group level.
