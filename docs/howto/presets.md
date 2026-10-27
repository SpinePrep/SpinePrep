# Use a preset

Every step reads its settings from `policy/<step>.yaml`. A preset changes some of them without
editing those files: `policy/presets/<name>/` holds, for each step it changes, a YAML file with only
the keys it changes. Nested keys are merged one by one; any other value replaces the default.

## Run with a shipped preset

Select a preset with the `SPINEPREP_PRESET` environment variable, at both levels:

<!-- doc-command -->
```bash
docker run --rm --user "$(id -u):$(id -g)" -e SPINEPREP_PRESET=cospi \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:{{ version }} /bids /out participant --participant-label 01
docker run --rm --user "$(id -u):$(id -g)" -e SPINEPREP_PRESET=cospi \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:{{ version }} /bids /out group
```

The group level records the preset name in `reproducibility_receipt.json` (`policy_preset`) next
to a hash of every step's resolved settings, so pass it there too. A name with no matching folder
stops the run.

## Shipped presets

`cospi` holds the settings of the CoSpi study:

| Step | Setting | Default | `cospi` |
|---|---|---|---|
| S2B | MP-PCA denoising (`enabled`) | off | on, 8 threads |
| S5 | distortion correction (`distortion_correction.prefer_mode`) | `auto` | `none` |
| S9 | cord-aware smoothing (`smoothing.enabled`) | off | on, default sigma 1/1/5 mm |

S2B runs MRtrix3 `dwidenoise`, which the container includes. With smoothing on, S9 writes
`desc-smoothed_bold` next to the unsmoothed `desc-preproc_bold`.

## Write your own preset

1. Create a folder named after the preset, for example `mypreset/`.
2. For each step to change, add a file with the same name as the step's policy file, for example
   `mypreset/S9_primary_functional_derivatives.yaml`, containing only the changed keys. The keys
   and their defaults are listed in [Settings](../reference/settings.md).
3. Mount the folder into the image's preset folder and name it in `SPINEPREP_PRESET`; no rebuild
   is needed:

<!-- doc-command -->
```bash
docker run --rm --user "$(id -u):$(id -g)" \
  -v "$PWD/mypreset":/app/policy/presets/mypreset:ro -e SPINEPREP_PRESET=mypreset \
  -v /path/to/bids:/bids:ro -v /path/to/out:/out \
  spineprep:{{ version }} /bids /out participant
```

Use the same mount and variable for the group level. To keep a preset with the code instead, add it
under `policy/presets/<name>/` in a clone and rebuild the image.

For the S9 smoothing kernel alone, `--smoothing-sigma-mm RL AP SI` overrides the sigma without a
preset; it has an effect only when smoothing is on.
