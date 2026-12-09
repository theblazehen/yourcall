# Contributing

```sh
mise run test     # pytest
mise run lint     # ruff check and format check
```

CI runs both on every push and pull request (Linux with Python 3.11 to 3.13, and macOS), and
builds the Nix flake on Linux and macOS.

## Screenshots

`docs/demo/screenshots.sh` renders the README screenshots from the invented questions in
`docs/demo/` with headless Chromium:

```sh
uv run bash docs/demo/screenshots.sh
```

## Releases

The version lives in one place, `version` in `pyproject.toml`; the flake reads it from there.
To release:

1. Set the new version: `uv version 0.2.0` (this also updates `uv.lock`), and commit.
2. Tag the commit with the same version and push the tag:
   `git tag v0.2.0 && git push origin v0.2.0`.

The release workflow checks that the tag matches `pyproject.toml`, runs the tests, builds the
sdist and wheel with `uv build`, and attaches them to a GitHub release with generated notes.

yourcall isn't published to PyPI. Adding that later needs a PyPI project with this repository's
release workflow as a trusted publisher, and a `uv publish` step after the build.
