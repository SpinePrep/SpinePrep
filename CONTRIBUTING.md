# Contributing to SpinePrep

The contributor guide is at [spineprep.com/contributing](https://spineprep.com/contributing/)
(source: [`docs/contributing.md`](docs/contributing.md)). In short:

- Bugs and questions: the [issue tracker](https://github.com/SpinePrep/SpinePrep/issues). Include
  the command, `spineprep --version`, the failing step's `qc.json` and its figure.
- Setup: `poetry install --with dev`, then `poetry run pytest -q`.
- One change per pull request, the reason in the commit message, a test for any change in
  behaviour, and the documentation updated with it.

Contributions are licensed under [Apache-2.0](LICENSE); participation follows the
[Code of Conduct](CODE_OF_CONDUCT.md).
