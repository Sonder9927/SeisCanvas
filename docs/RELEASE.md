# Release and distribution guide (v0.1.0)

**Current disposition: v0.1.0 was released on 2026-12-20** through the
[GitHub Release](https://github.com/Sonder9927/SeisCanvas/releases/tag/v0.1.0), with the wheel, sdist, `SHA256SUMS` and bilingual
release notes as assets. Main, the `v0.1.0` tag and the release were published
The owner later deleted and recreated the GitHub repository to clear the old
public history; the final release comes from a fresh single root commit of the
cleaned source snapshot and has no inherited Git history or objects. **The
final acceptance record is**
[`validation/v0.1.0/RELEASE-VALIDATION.md`](validation/v0.1.0/RELEASE-VALIDATION.md).
The owner’s real-model trial is acknowledged but its private data and paths are
not part of the repo/distribution; automated acceptance uses the labelled
synthetic suite.

## Version and content gates

- Version `0.1.0` agrees in [`pyproject.toml`](../pyproject.toml),
  [`src/seiscanvas/__init__.py`](../src/seiscanvas/__init__.py),
  [`frontend/package.json`](../frontend/package.json) and
  `frontend/package-lock.json`; UI/CLI read the same package version.
- The frozen design baseline remains
  `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`.
- The final entry is `docs/validation/v0.1.0/RELEASE-VALIDATION.md`; all earlier
  reports are dated history and are indexed from
  [`validation/v0.1.0/README.md`](validation/v0.1.0/README.md).
- `CHANGELOG.md`, README and both release-note languages describe the shipped
  behaviour and honest limits, not a future plan or unverified data.
- The released `v0.1.0` tag is the commit containing the final validation report.

## Local pre-release checklist

```bash
# clean committed worktree
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run ruff check src tests scripts
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q

cd frontend
npm run typecheck && npm test && npm run build
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
cd ..

SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q

UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
git diff --check && git status --short
```

The opt-in packaging test builds a wheel, installs it outside the repository
into a fresh venv (without Node.js on PATH), starts the installed launcher,
exercises bundled UI/API plus query, and checks sdist contents and forbidden
development artifacts. A skipped opt-in test is not a pass.

## Build artifacts

```bash
rm -rf dist
UV_CACHE_DIR="$PWD/.cache/uv" uv build            # wheel + sdist in dist/
cd dist && shasum -a 256 seiscanvas-0.1.0-py3-none-any.whl seiscanvas-0.1.0.tar.gz > SHA256SUMS
cp ../docs/release-notes/v0.1.0.md RELEASE_NOTES.md
cp ../docs/release-notes/v0.1.0.zh-CN.md RELEASE_NOTES.zh-CN.md
```

The final build is captured in `dist/`: `seiscanvas-0.1.0-py3-none-any.whl`,
`seiscanvas-0.1.0.tar.gz`, `SHA256SUMS`, and the English/Chinese release notes.
`dist/` is git-ignored and is not committed. Rebuild after any source/doc change
and re-verify hashes.

Check:

- wheel: `seiscanvas/web/dist/index.html`, hashed JS/CSS assets, favicon,
  `seiscanvas/project/defaults.toml`, metadata version 0.1.0, license/readme;
  no `frontend/`, tests, docs build caches or `.venv`/`.cache` artifacts.
- sdist: pyproject, README, LICENSE, CHANGELOG, final validation and release
  notes, source, frontend source/lock, docs text, scripts, examples, synthetic
  validation data; no historical image corpus, node_modules, test-results,
  `.cache`, `.venv`, `.git`, `__pycache__`, `.pyc`, private research data, names or paths.
- name/license: `seiscanvas`, author `Sonder M. W.`, MIT (LICENSE file); these
  are repository declarations, not proof of exclusive PyPI name ownership.
  Check name availability only after the owner authorizes publishing.

The SHA-256 file is a local release artifact. It is not embedded inside the
sdist (a checksum cannot contain its own digest); the report records the
checksum-file location and verification command. No signing key exists.

## Cross-platform and data scope

Actual installed-wheel validation is on **macOS arm64**, Python 3.12.11,
Node 24.24.0, Chrome Playwright. Windows and Linux were not actually run on this
host; the workflow in `.github/workflows/final-validation.yml` is configured but
its remote result is not claimed. These limits are recorded in
`RELEASE-VALIDATION.md` and both release notes. Do not turn an unexecuted matrix
entry into a pass.

Private real-model trial data must stay outside Git and every distribution
artifact; only its de-identified acceptance statement may appear in prose.

## Publication (do not run without explicit owner approval)

1. Confirm the final commit and final validation report; do not modify code or
   docs after the recorded checks.
2. Rebuild wheel+sdist from that commit, recompute hashes, verify the clean
   install and offline map/model/export smoke again.
3. Confirm the name, copyright/license and any provider attribution. Verify the
   release-note language and any GitHub Release draft text.
4. Only then decide the tag name (for example `v0.1.0`) and upload through the
   approved channel: GitHub Release assets and, if approved, PyPI/TestPyPI.
5. Verify the published files match the recorded SHA-256 and note the URL in a
   follow-up record. There is no upload script by design; publication is an
   explicit human action, never a test side effect.
