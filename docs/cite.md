# Cite

If you use SpinePrep, cite the software and the tools your run used. Each group-level run writes
a methods paragraph built from the settings and tool versions of that run to
`derivatives/spineprep/methods.md`, with its references in
`derivatives/spineprep/logs/CITATION.{md,tex,html,bib}`. It is released under CC0 and may be
copied into a methods section.

## SpinePrep

```bibtex
@software{spineprep,
  title   = {SpinePrep: a containerised BIDS-App for spinal-cord fMRI preprocessing},
  author  = {Sharifi, Kiomars},
  year    = {2026},
  version = {{{ version }}},
  doi     = {10.5281/zenodo.21294696},
  url     = {https://spineprep.com}
}
```

The DOI [10.5281/zenodo.21294696](https://doi.org/10.5281/zenodo.21294696) always resolves to the
latest release; the Zenodo record lists a separate DOI for each version, to cite the exact release
you ran. The repository's
[`CITATION.cff`](https://github.com/SpinePrep/SpinePrep/blob/main/CITATION.cff) gives the same
information to GitHub's "Cite this repository" button.

## Tools

| Tool | Used in | Reference |
|---|---|---|
| Spinal Cord Toolbox | segmentation, labelling, registration, smoothing (S2 to S9) | De Leener et al., 2017, NeuroImage, [doi:10.1016/j.neuroimage.2016.10.009](https://doi.org/10.1016/j.neuroimage.2016.10.009) |
| PAM50 template | template space (S2, S7, S9) | De Leener et al., 2018, NeuroImage, [doi:10.1016/j.neuroimage.2017.10.041](https://doi.org/10.1016/j.neuroimage.2017.10.041) |
| FSL | topup and physiological noise modelling (S5, S8) | Jenkinson et al., 2012, NeuroImage, [doi:10.1016/j.neuroimage.2011.09.015](https://doi.org/10.1016/j.neuroimage.2011.09.015) |
| topup | distortion correction from a reversed-phase-encoding pair (S5) | Andersson et al., 2003, NeuroImage, [doi:10.1016/S1053-8119(03)00336-7](https://doi.org/10.1016/S1053-8119(03)00336-7) |
| Physiological noise modelling | cardiac and respiratory regressors (S8) | Brooks et al., 2008, NeuroImage, [doi:10.1016/j.neuroimage.2007.09.018](https://doi.org/10.1016/j.neuroimage.2007.09.018) |
| ANTs | SyN distortion correction, when selected (S5) | Avants et al., 2011, NeuroImage, [doi:10.1016/j.neuroimage.2010.09.025](https://doi.org/10.1016/j.neuroimage.2010.09.025) |
| MRtrix3 `dwidenoise` | MP-PCA denoising, when S2B is on | Tournier et al., 2019, NeuroImage, [doi:10.1016/j.neuroimage.2019.116137](https://doi.org/10.1016/j.neuroimage.2019.116137); Veraart et al., 2016, NeuroImage, [doi:10.1016/j.neuroimage.2016.08.016](https://doi.org/10.1016/j.neuroimage.2016.08.016) |

The segmentation and labelling models SCT runs in S2 and S3 have their own references, given on
the [Explanation](methods/overview.md) pages of those steps. The licences of the bundled tools
are recorded in the repository's
[`NOTICE`](https://github.com/SpinePrep/SpinePrep/blob/main/NOTICE).

## Publications using SpinePrep

To have a publication listed here, open an
[issue](https://github.com/SpinePrep/SpinePrep/issues).
