---
search:
  boost: 2
---

# S2B: Functional denoising (optional)

S2B removes thermal noise from the raw BOLD series with Marchenko-Pastur principal
component analysis (MP-PCA). It is off by default.

## What it does

MP-PCA (Veraart et al., 2016) slides a small 3D window through the image, takes
the principal components of each window's voxel-by-time matrix, and discards the
components whose eigenvalues fall within the Marchenko-Pastur distribution
expected from noise of constant level. The method was developed for diffusion
MRI. In cervical cord fMRI, adding MP-PCA before motion correction raised grey
matter tSNR in Kaptan et al. (2023).

S2B runs `dwidenoise` from MRtrix3 (Tournier et al., 2019) on each run's raw 4D
BOLD, before any other functional step. The noise model assumes that the noise is
independent between voxels, which holds only before interpolation, so the series
is denoised before S3 crops it and S4 resamples it. When `dwidenoise` fails on a
run, the run is marked FAIL in the S2B record and S3 reads its raw series; when it
fails on every run (for example because `dwidenoise` is not installed), the
participant level stops after S2B.

When the step is off it writes nothing, reports PASS, and S3 reads the raw BOLD.

## Parameters

The defaults are in `policy/S2B_func_denoise.yaml`
([settings reference](../reference/settings.md#policys2b_func_denoiseyaml)).

`enabled`
: Run the step. Default `false`. The `cospi` preset sets `true`.

`extent`
: Window size as `x,y,z`. Default unset, which lets `dwidenoise` choose the
smallest isotropic window with more voxels than the series has volumes (7×7×7 for
up to 343 volumes).

`nthreads`
: Threads for `dwidenoise`, which ignores `OMP_NUM_THREADS`. Default `1`; the
`cospi` preset sets `8`.

`qc_thresholds.warn_residual_corr`, `fail_residual_corr`
: Bands of the residual-structure check (below). Defaults `0.4` and `0.6`.

`qc_thresholds.warn_min_tsnr_gain_pct`
: A tSNR change below this percentage warns. Default `0.0`.

## Inputs and outputs

The input is each run's raw 4D BOLD, found through the S1 inventory. Per run, S2B
writes `denoise/<run_id>/desc-denoised_bold.nii.gz`, which S3 reads when present,
and the estimated noise map `denoise/<run_id>/work/denoise_noise_map.nii.gz`. The
QC record is `logs/S2B_func_denoise/<dataset>/qc.json`.

## Quality control

Two measures are recorded per run. The tSNR change is the percentage change of the
median tSNR (temporal mean over temporal standard deviation) in a coarse tissue
mask, the voxels whose temporal mean exceeds the 60th percentile of non-zero
voxels; it is not restricted to the cord. A change below 0 % warns. The residual
structure is the Pearson correlation, over the brighter half of the image, between
the temporal standard deviation of the removed signal (raw minus denoised) and the
temporal mean image. Removed noise should carry no anatomy, so a run warns above
0.4 and fails above 0.6.

Three figures, under `derivatives/spineprep/<dataset>/sub-<id>/figures/`, show the
result: `desc-S2B_noise_sigma` (the noise map, expected to be smooth and free of
anatomy), `desc-S2B_tsnr_before_after` (tSNR on matched slices), and
`desc-S2B_residual_structure` (the temporal standard deviation of the removed
signal; visible cord or CSF here means signal was removed).

## Limitations

Magnitude images have a Rician noise floor, and `dwidenoise` does not correct the
resulting bias (Veraart et al., 2016, treat it separately). MP-PCA denoising of
fMRI can spread activation in space, by an amount that depends on tSNR (Fernandes
et al., 2023, in rodent data). Its effect on the boundary between the small cord
and the surrounding CSF has not been characterised, which is why the residual
check exists and why the step is off by default. The tSNR change is measured over
the whole tissue mask, not the cord.

## References

- Fernandes FF, Olesen JL, Jespersen SN, et al. (2023). MP-PCA denoising of fMRI
  time-series data can lead to artificial activation "spreading". NeuroImage.
  doi:10.1016/j.neuroimage.2023.120118
- Kaptan M, Horn U, Vannesjo SJ, et al. (2023). Reliability of resting-state
  functional connectivity in the human spinal cord: Assessing the impact of
  distinct noise sources. NeuroImage. doi:10.1016/j.neuroimage.2023.120152
- Tournier J-D, Smith R, Raffelt D, et al. (2019). MRtrix3: A fast, flexible and
  open software framework for medical image processing and visualisation.
  NeuroImage. doi:10.1016/j.neuroimage.2019.116137
- Veraart J, Novikov DS, Christiaens D, et al. (2016). Denoising of diffusion MRI
  using random matrix theory. NeuroImage. doi:10.1016/j.neuroimage.2016.08.016

---
*Checked against `src/spineprep/steps/s2b/`, `src/spineprep/lib/denoise.py`,
`policy/S2B_func_denoise.yaml` and a 26.1.0 output tree on 2026-10-27.*
