---
search:
  boost: 2
---

# S8: Confounds

S8 builds one confound table per run in native functional space. It regresses
nothing out of the data; the table is for the analyst's model.

## What it does

The table, `desc-confounds_timeseries.tsv`, has one row per volume of the S9
series and these column families:

Motion
: `trans_x`, `trans_y` (mm): the S4 bulk translation plus the mean over slices of
the slice-wise translation; their first derivatives (`*_derivative1`); and
`framewise_displacement` as computed in [S4](S4_motion_correction.md).

Frame metrics and outliers
: `dvars` and `ref_rms` from S3, and one indicator column `motion_outlier_NN` per
flagged volume. A volume is flagged when DVARS or refRMS exceeds the box-plot fence
of its run (75th percentile plus 1.5 interquartile ranges). The cord studies that
flag on the same two metrics use the run mean plus two (Kaptan et al., 2023) or
three (Dabbagh et al., 2024) standard deviations. Framewise displacement does not
flag volumes by default (see S4).

CSF
: `csf_sliceNN_pcK`: per slice, the first five principal components of the CSF
time series, computed with FSL `fslmeants --eig` after removing a constant and a
linear trend per voxel (CompCor; Behzadi et al., 2007). The CSF mask is the S2
spinal canal minus the S2 cord, brought into functional space with the S6 inverse
warp, or the PAM50 CSF mask from S7 when those are not available. Slices with fewer
than five CSF voxels, or with no acquired signal, get no columns. A per-slice PCA
of CSF voxels follows Barry et al. (2014); Kaptan et al. (2023) instead derive one
slice-specific CSF regressor from the voxels of highest variance. The number of
components, five, is SpinePrep's choice.

Physiological noise (RETROICOR)
: When the BIDS dataset has `_physio.tsv.gz` recordings and slice timing, cardiac
and respiratory regressors are built with FSL PNM (`popp`, then `pnm_evs`), which
models physiological noise slice by slice for the spinal cord (Brooks et al., 2008)
following RETROICOR (Glover et al., 2000). With fourth-order cardiac and respiratory
terms and their interactions there are 32 regressors per slice, the set used by
Kaptan et al. (2023). For runs of fewer than 200 volumes the interaction terms are
dropped, leaving 16. Each regressor is averaged over slices into one column
(`retroicor_evevNNN`). Heart rate and respiratory volume per time (`heart_rate`,
`rvt`) are added as two further columns. The recordings are aligned to the series
after the S3 volume removal. When `SliceTiming` does not match the number of
slices, a uniform interleaved order is assumed.

Cosine drift
: `cosine_NN`: a discrete cosine basis up to 0.01 Hz (a 100 s period), the
high-pass cut-off used in cord fMRI (Eippert et al., 2017b; Kaptan et al., 2023).
The series itself is not filtered.

SpinalCompCor
: Components from the tissue around the cord (Hemmerling et al., 2026). Off by
default.

The JSON sidecar lists every column, the family of each and the number of columns
per family, whether physiological recordings were used, and the policy hash.

## Parameters

The defaults are in `policy/S8_confounds.yaml`
([settings reference](../reference/settings.md#policys8_confoundsyaml)).

`motion.fd_outlier_threshold_mm`
: Adds framewise displacement to the outlier rule. Default `null` (off).

`motion.dvars_outlier_iqr_k`, `motion.refrms_outlier_iqr_k`
: Fence multipliers. Default `1.5`.

`csf_slicewise.n_components`, `csf_slicewise.mask_source`
: Defaults `5` and `S2_canal_minus_cord`.

`retroicor.cardiac_order`, `respiratory_order`, `interaction_order`, `aggregation`
: Defaults `4`, `4`, `2`, `slice_mean`; `slicewise` keeps one column per slice.

`retroicor.hr_rvt_enabled`
: Heart rate and RVT columns. Default `true`.

`cosine.enabled`, `cosine.cutoff_hz`
: Defaults `true` and `0.01`.

`spinalcompcor.enabled`
: Default `false`.

The `cospi` preset does not change S8.

## Inputs and outputs

S8 reads the S5 series, the S6 inverse warp, the S2 canal and cord segmentations,
the S7 CSF mask, the S4 slice-wise translations, the S3 frame metrics and the BIDS
physiological recordings. It writes, under
`derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]func/`,
`<run>_desc-confounds_timeseries.tsv` and its JSON sidecar. The QC record is
`logs/S8_confounds_and_physio_regressors/<dataset>/qc.json`.

## Quality control

The metric is the condition number of the design each slice would use: the global
columns plus that slice's CSF columns, with the worst slice reported. A run passes
at 1000 or below, warns up to 10 000 and fails above, or when the design is exactly
singular; these bands are a heuristic, not a cord calibration. The numerical rank
of the design is also reported. A run warns when more than 20 % of volumes are
flagged as outliers, with a stronger message above 40 %; it never fails on that.

Five figures under `derivatives/spineprep/<dataset>/sub-<id>/[ses-<id>/]figures/`
show the table: `desc-S8_carpet_plot` (cord voxel intensities over time),
`desc-S8_confound_columns` (column counts per family), `desc-S8_correlation_heatmap`
(correlations between columns), `desc-S8_fd_dvars_outliers` (FD, DVARS and refRMS
with the flagged volumes) and `desc-S8_pnm_peaks` (the detected cardiac and
respiratory peaks).

## Limitations

The table is wide. Used all at once, its columns can approach or exceed the number
of volumes; it is built for a slice-wise model in which each slice uses the global
columns and its own CSF columns (see the [reference analysis](reference_analysis.md)).
Averaging the RETROICOR regressors over slices removes their slice-specific timing;
the `slicewise` aggregation keeps it. Peak detection on the physiological
recordings is not checked automatically; the peaks figure is the check.

In 26.1.0 the heart-rate and RVT columns were silently missing; this is fixed in
later versions.

## References

- Barry RL, Smith SA, Dula AN, Gore JC (2014). Resting state functional
  connectivity in the human spinal cord. eLife. doi:10.7554/eLife.02812
- Behzadi Y, Restom K, Liau J, Liu TT (2007). A component based noise correction
  method (CompCor) for BOLD and perfusion based fMRI. NeuroImage.
  doi:10.1016/j.neuroimage.2007.04.042
- Brooks JCW, Beckmann CF, Miller KL, et al. (2008). Physiological noise modelling
  for spinal functional magnetic resonance imaging studies. NeuroImage.
  doi:10.1016/j.neuroimage.2007.09.018
- Dabbagh A, Horn U, Kaptan M, et al. (2024). Reliability of task-based fMRI in
  the dorsal horn of the human spinal cord. Imaging Neuroscience.
  doi:10.1162/imag_a_00273
- Eippert F, Kong Y, Winkler AM, et al. (2017b). Investigating resting-state
  functional connectivity in the cervical spinal cord at 3T. NeuroImage.
  doi:10.1016/j.neuroimage.2016.12.072
- Glover GH, Li T-Q, Ress D (2000). Image-based method for retrospective correction
  of physiological motion effects in fMRI: RETROICOR. Magnetic Resonance in
  Medicine. doi:10.1002/1522-2594(200007)44:1<162::AID-MRM23>3.0.CO;2-E
- Hemmerling KJ, Vigotsky AD, Glanville C, et al. (2026). Data-driven denoising in
  spinal cord fMRI with principal component analysis. Imaging Neuroscience.
  doi:10.1162/imag.a.1143
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152

---
*Checked against `src/spineprep/steps/s8/`, `policy/S8_confounds.yaml` and a
26.1.0 output tree on 2026-10-27.*
