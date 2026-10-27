---
search:
  boost: 1
---

# S0: Developer environment check

S0 is a maintainer utility for a repository checkout. It is not part of the
BIDS-App: the `participant` level runs S1 to S9 and the `group` level runs S10.
Users processing their own data do not need it.

S0 reports PASS or FAIL; there is no warning state, and the message names the
first failed check. It reads no imaging data and writes no derivatives.

## Checks

The dataset registry the maintainers use for their test datasets
(`policy/datasets.yaml`) is validated against its schema: required fields, unique
dataset keys, valid selection constraints and boolean flags. A dataset processed
through the BIDS-App does not use this registry.

A container runtime is located by searching for `docker`, then `apptainer`. Image
checks are implemented for docker only; on an apptainer-only host they fail with
"Image checks require docker; apptainer path not implemented". Each image is
inspected with `docker image inspect` (presence and repository digest) and a
version command is run inside it:

- the image named by `SPINEPREP_IMAGE` (no default): `spineprep --version`, `python --version`;
- `vnmd/spinalcordtoolbox_7.2:20251215`: `sct_version`;
- `vnmd/fsl_6.0.7.18_20250928`: `fslversion`;
- `vnmd/ants_2.6.0_20250424`: `antsRegistration --version`.

These are the developer images. The SpinePrep container itself is built from
`Dockerfile.spineprep` with SCT 7.1 and FSL 6.0.7.9, so S0 does not check the
versions that the released image runs.

The PAM50 template directory is searched in the order `PAM50_PATH`,
`$SCT_DIR/data/PAM50`, `~/sct_7.1/data/PAM50`; the first that exists is recorded.

## Outputs

`logs/S0_setup_qc.json` lists every check with its outcome and the collected
information (runtime version, image digests). `state/setup_state.yaml` records the
registry fingerprint, runtime, image digests and template path.

## Limitations

S0 confirms that tools are present and report a version, not that they compute
correctly. An apptainer-only host fails the image check even when the pipeline
runs.

---
*Checked against `src/spineprep/S0_setup.py` and `Dockerfile.spineprep` on
2026-10-27.*
