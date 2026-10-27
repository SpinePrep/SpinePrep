# Physiological recordings

When a run has cardiac or respiratory recordings, or both, S8 adds RETROICOR-type regressors from
FSL's physiological noise modelling (`popp` and `pnm_evs`) to the confound table. Without
recordings S8 still runs, and the participant level prints a warning for each subject that has
none.

## What S8 looks for

Recordings are read from the run's `func/` folder, next to the BOLD file, following BIDS:

```text
sub-01/func/sub-01_task-rest_bold.nii.gz
sub-01/func/sub-01_task-rest_physio.tsv.gz
sub-01/func/sub-01_task-rest_physio.json
```

Separate files per signal, `*_recording-<label>_physio.tsv.gz` each with its own JSON, are also
accepted and merged.

The JSON sidecar must give `SamplingFrequency` and `Columns`; `StartTime` is read when present and
taken as 0 otherwise. A column is used as the cardiac signal when its name is `cardiac`, `pulse`,
`puls`, `ecg`, `ppg` or `pulseox`, and as the respiratory signal when it is `respiratory`, `resp`,
`breath` or `breathing`; a `trigger` column marks volume onsets. Files in the Siemens PMU log
format (a single line with embedded trigger markers) are also read, with the channel taken from
the `recording-` label.

The BOLD sidecar's `RepetitionTime`, and `SliceTiming` when it matches the number of slices after
cropping, set the timing of the regressors. Initial volumes removed by S3 are removed from the
recording as well.

## Check the result

The confound sidecar (`desc-confounds_timeseries.json`) records `PhysioPresent` and the number of
columns in each family. The S8 figure `desc-S8_pnm_peaks.png` shows the detected cardiac peaks and
the respiratory phase; check that they follow the waveform. The method and its references are in
[S8 Confounds](../methods/S8_confounds.md).
