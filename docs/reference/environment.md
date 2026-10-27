# Environment variables

The [command-line reference](cli.md#environment-variables) lists every `SPINEPREP_*` variable the
code reads, generated from the source. This page says what each one does. In a container, pass a
variable with `docker run -e NAME=value` or `apptainer run --env NAME=value`.

## Settings for a run

`SPINEPREP_PRESET`
:   Name of a folder in `policy/presets/` whose settings are laid over the defaults (shipped:
    `cospi`). Unset: the defaults. A name with no folder stops the run. Pass it to both levels; see
    [Use a preset](../howto/presets.md).

`SPINEPREP_SIGMA_MM`
:   S9 smoothing sigma in mm, R-L A-P S-I, as three numbers separated by commas or spaces
    (`1,1,5`). The BIDS-App option `--smoothing-sigma-mm` sets it. Any other value stops S9. It
    has an effect only when smoothing is on.

`SPINEPREP_T2LINK_ROOT`
:   For data where S6 registers the BOLD to a T2\*-weighted image while S2 registered a T2-weighted
    image to the template. A folder holding `sub-<label>/warp_T2star_to_T2w.nii.gz` and
    `sub-<label>/warp_T2w_to_T2star.nii.gz`, computed outside SpinePrep; S7 composes them between the
    two warps. Unset, or either file missing for a subject: S7 composes the two warps directly. In a
    container, mount the folder read-only and give its path inside the container.

`SPINEPREP_S9_FORCE`
:   `1` makes S9 recompute every run instead of reusing an earlier result; see
    [Reruns and reuse](../howto/reruns.md).

`SPINEPREP_ONLY_SUBJECTS`
:   Comma-separated subject labels, with or without `sub-`. S6, S7, S8 and S9 process only these
    subjects' runs. Intended for the per-step development commands; for the BIDS-App use
    `--participant-label`.

## Shared GPU

`SPINEPREP_GPU_SLOTS`
:   Maximum number of segmentation calls (`sct_deepseg`) that may use the GPU at once, across all
    SpinePrep processes on the machine. Unset or `0`: no limit.

`SPINEPREP_GPU_SLOT_DIR`
:   Folder for the lock files that enforce `SPINEPREP_GPU_SLOTS`. Default `/tmp/spineprep_gpu_slots`.

## Set by the image or by SpinePrep

`SPINEPREP_GIT_SHA`, `SPINEPREP_GIT_DESCRIBE`
:   The SpinePrep commit, written into `reproducibility_receipt.json`. The image sets them from the
    `GIT_SHA` and `GIT_DESCRIBE` build arguments; outside the image the receipt queries git.

`SPINEPREP_N_WORKERS`
:   Set by the steps to the `--batch-workers` value and recorded in each run's timing record. Do not
    set it yourself.

`SPINEPREP_BENCHMARK`
:   A free-text label recorded as `benchmark_mode` in each run's timing record.

`SPINEPREP_IMAGE`
:   Docker image checked by the developer environment check `spineprep run S0_SETUP`; not used by
    the BIDS-App.

## Other variables

`SCT_DIR`
:   Spinal Cord Toolbox installation; S9 finds the PAM50 template under it. The image sets it to
    `/opt/sct`.

`FSLDIR`
:   FSL installation. The image sets it to `/opt/fsl`.

`HOME`, `MPLCONFIGDIR`
:   Set to `/tmp` and `/tmp/matplotlib` in the image, so that a run under `docker run --user` has a
    writable place for font and plotting caches.
