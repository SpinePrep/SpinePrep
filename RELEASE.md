# Release procedure

SpinePrep uses calendar versioning (`YY.MINOR.PATCH`). A release publishes the Python package to
PyPI, archives the source on Zenodo, and rebuilds the documentation.

## 1. Prepare

1. Set the version in `pyproject.toml` and in `CITATION.cff` (`version`, `date-released`); a test
   fails when the two differ. The documentation reads the version from `pyproject.toml`.
2. Update the version in `README.md` (the build and run commands and the BibTeX entry).
3. Move the `[Unreleased]` entries of `CHANGELOG.md` under the new version and date.
4. Regenerate the reference pages: `PYTHONPATH=src python scripts/gen_reference.py`.
5. Check:

   ```bash
   poetry run pytest -q
   poetry run mkdocs build --strict
   ```

## 2. Check the container

Build the image from the release commit and run one subject through both levels:

```bash
docker build -f Dockerfile.spineprep \
  --build-arg GIT_SHA=$(git rev-parse HEAD) \
  --build-arg GIT_DESCRIBE=$(git describe --always --tags) \
  -t spineprep:<version> .
scripts/container_smoke_test.sh spineprep:<version> /path/to/bids <subject>
```

## 3. Publish

1. Commit, tag `v<version>` and push the commit and the tag.
2. Create a GitHub Release for the tag (`gh release create v<version> --generate-notes`). This
   starts:
   - `.github/workflows/release.yml`, which builds the sdist and wheel and uploads them to PyPI
     through Trusted Publishing (a manual run uploads to TestPyPI instead);
   - the Zenodo GitHub integration, which archives the release and mints its version DOI;
   - `.github/workflows/docs.yml`, which deploys the documentation to spineprep.com.
3. Add the new version DOI to `CITATION.cff` under `identifiers`.

## 4. Optional

- Container image on GHCR: run `.github/workflows/container.yml` by hand with `push` set. A pushed
  image redistributes FSL under its non-commercial terms (see `NOTICE`).
- conda-forge: update `recipe/meta.yaml` (version and the sdist `sha256`); see `recipe/README.md`.
