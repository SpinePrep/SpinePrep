# Contribute

Bug reports, fixes and new settings are welcome through the
[issue tracker](https://github.com/SpinePrep/SpinePrep/issues) and pull requests.

## Report a problem

Open an issue with the command you ran, the SpinePrep version (`spineprep --version`), the
container runtime, the failing step's `logs/<step>/<dataset>/qc.json`, and the step's figure if it
shows the problem. The QC report names the step and the reason for every run that did not pass.

## Development setup

<!-- doc-command -->
```bash
git clone https://github.com/SpinePrep/SpinePrep.git
cd SpinePrep
pip install poetry
poetry install --with dev
poetry run pytest -q
```

Running the pipeline also needs SCT and FSL (and MRtrix3 for denoising), which the container
provides.
`spineprep run S0_SETUP --project-root .` checks a development machine for them; see
[S0](methods/S0_setup.md).

Besides the BIDS-App, `spineprep run <STEP>` and `spineprep check <STEP>` run or check a single
step; their options are in the [command-line reference](reference/cli.md).

## Documentation

<!-- doc-command -->
```bash
poetry install --with docs
poetry run mkdocs serve
```

The command-line, settings and QC-record reference pages are generated from the code with
`PYTHONPATH=src python scripts/gen_reference.py`, and a test fails when they are out of date.
Edit the code, then regenerate; do not edit those pages by hand. The release version on every page
comes from `pyproject.toml`, filled in by `docs/overrides/hooks.py`.

## How a step is built

Each step has an entry module `src/spineprep/S<n>_<name>.py` and its code under
`src/spineprep/steps/s<n>/`, its settings in
`policy/<step>.yaml` (each value with the paper it comes from), and a QC record schema in
`schemas/`. A step measures itself with one metric that does not depend on later steps, and draws
one figure that shows what failed and why. The participant chain is the list `PARTICIPANT_STEPS`
in `src/spineprep/bids_app.py`. A change to a step keeps its metric and its figure, and comes with
a test.

## Pull requests

1. Branch from `main` (`feat/…`, `fix/…`, `docs/…`) and keep the pull request to one change.
2. Write the reason for the change in the commit message.
3. `poetry run pytest -q` passes, with a test for any change in behaviour.
4. Update the documentation and, for a change users will notice, `CHANGELOG.md`.

Contributions are licensed under the project's
[Apache-2.0 licence](https://github.com/SpinePrep/SpinePrep/blob/main/LICENSE). Participation
follows the
[Code of Conduct](https://github.com/SpinePrep/SpinePrep/blob/main/CODE_OF_CONDUCT.md).
