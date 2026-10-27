# Fieldmaps and distortion correction

S5 chooses a mode for each run from the files in the subject's `fmap/` folder:

`topup`
:   Used when two spin-echo EPI fieldmaps with opposite phase-encoding directions apply to the run.
    FSL `topup` estimates the field and `applytopup` corrects the BOLD.

`none`
:   Used when no such pair exists (the default). The distortion is measured and reported, and the
    BOLD is passed on unchanged.

`syn`
:   Image-based correction against the anatomy with ANTs SyN. It is used only when selected in the
    settings.

## Prepare a reversed-phase-encoding pair

Store the pair as BIDS `epi` fieldmaps:

```text
sub-01/fmap/sub-01_dir-AP_epi.nii.gz
sub-01/fmap/sub-01_dir-AP_epi.json
sub-01/fmap/sub-01_dir-PA_epi.nii.gz
sub-01/fmap/sub-01_dir-PA_epi.json
```

The phase-encoding direction is read from `PhaseEncodingDirection` in the sidecar, or else from the
`dir-` entity (`AP`, `PA`, `LR`, `RL`, `IS`, `SI`). Give `TotalReadoutTime` in each sidecar; S1
warns when either field is missing. When a sidecar carries `IntendedFor`, the fieldmap is used only
for the runs listed there; without `IntendedFor`, it is used for every run of the same subject and
session.

## Gradient-echo fieldmaps

Gradient-echo fieldmaps (magnitude and phase difference) are not used: S5 has no FUGUE path. Runs
with only gradient-echo fieldmaps are processed as if no fieldmap existed. S1 may still warn that
such a fieldmap lacks `PhaseEncodingDirection` and `TotalReadoutTime`; those fields are needed only
for topup.

## Choose the mode yourself

Two keys in `policy/S5_func_distortion_correction.yaml` control the choice, and a
[preset](presets.md) can change either:

- `distortion_correction.prefer_mode`: `auto` (default), or `topup`, `syn` or `none` to force a mode;
- `distortion_correction.fallback_mode`: what `auto` does without a pair, `none` (default) or `syn`.

The S5 figures (`desc-S5_distortion_effectiveness`, `desc-S5_slice_displacement`,
`desc-S5_cord_dice_per_slice`) show the displacement and the cord overlap before and after. The
reasons for the defaults are in [S5 Distortion correction](../methods/S5_distortion_correction.md).
