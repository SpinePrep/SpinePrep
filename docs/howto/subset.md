# Run a subset of subjects

Without `--participant-label`, the participant level processes every `sub-*` folder in the
dataset. To process some of them, list their labels, with or without the `sub-` prefix:

<!-- doc-command -->
```bash
docker run --rm --user "$(id -u):$(id -g)" \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:{{ version }} /bids /out participant --participant-label 01 07 12
```

A label that does not exist stops the run before any processing and lists the subjects that do.
SpinePrep builds a filtered view of the dataset in `.bids_view/` inside the output folder, made of
links to the selected subjects' files, and runs the chain on it.

## Parallel processing

`--batch-workers N` lets a step process up to N subjects or runs at a time (default 1). Some steps
process their runs one after another regardless. Set N to the number of cores you can give the job.

## Several participant runs into one output folder

Participant runs made one after another into the same output folder add up: each step's QC record
(`logs/<step>/<dataset>/qc.json`) keeps the runs of earlier invocations and replaces only the runs
it processes again, and the group level reports all of them. The S1 input check's run log
(`runs.jsonl`) adds up the same way; its `qc.json` status and checks describe the most recent
invocation, and `subjects_all_invocations` lists every subject checked so far.

Only one SpinePrep run can use an output folder at a time: a second run started while the first is
working stops with an error. To process batches in parallel, give each batch its own output folder
and run the group level in each.
