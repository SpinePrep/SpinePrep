# Apptainer on HPC

Most clusters run Apptainer (formerly Singularity) instead of Docker. Build the Docker image on a
machine with Docker, as in the [tutorial](../tutorial.md), and convert it there:

<!-- doc-command -->
```bash
apptainer build spineprep-{{ version }}.sif docker-daemon://spineprep:{{ version }}
```

Copy the `.sif` file to the cluster and run both levels:

<!-- doc-command -->
```bash
apptainer run --cleanenv --writable-tmpfs --pwd /app \
  --bind /path/to/bids:/bids:ro --bind /path/to/out:/out \
  spineprep-{{ version }}.sif /bids /out participant --participant-label 01
apptainer run --cleanenv --writable-tmpfs --pwd /app \
  --bind /path/to/bids:/bids:ro --bind /path/to/out:/out \
  spineprep-{{ version }}.sif /bids /out group
```

Both options are needed. `--pwd /app` starts the pipeline in the folder that holds its settings
(`policy/`), which it reads relative to the working directory; Apptainer otherwise starts in your
current directory. `--writable-tmpfs` gives a writable layer over the read-only image, because some
SCT tools write temporary files into the working directory. The SCT segmentation models are part
of the image, so no network access is needed at run time.

`--cleanenv` keeps your shell environment out of the container. Pass SpinePrep variables
explicitly, for example `--env SPINEPREP_PRESET=cospi` for a [preset](presets.md).

## On a scheduler

Participant jobs into one output folder must not run at the same time (see
[Run a subset of subjects](subset.md)). SpinePrep refuses a second run into a folder in use, but on
a shared network filesystem it may not see a job running on another node, so do not rely on it. For a single group report, submit one job that runs the
participant level for all its subjects with `--batch-workers` set to the cores the job has, then
the group level. One job per subject also works if each job writes to its own output folder and
runs its own group level. Apptainer runs as your user, so `--user` is not needed.
