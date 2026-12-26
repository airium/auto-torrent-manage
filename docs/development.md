# Development

Use Python 3.11+ in an isolated environment. Install test and build tools
from the project root:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test,bundle]'
ruff check .
ruff format --check .
pytest
```

The tests use synthetic snapshots, mock HTTP responses and a loopback WebUI.
No configured seedbox is needed. To exercise the actual qBittorrent Web API,
set `ATM_TEST_QBITTORRENT` to the absolute path of a qBittorrent 5.x headless
executable. The integration test creates its own temporary profile and files.
Optionally set `ATM_TEST_VOLUME` to a writable directory on another filesystem
to include cross-device relocation. The test creates a temporary directory there.

## Documentation

Use Python 3.13 and install the project as above. From the repository root:

```sh
python -m pip install -r docs/requirements.txt
sphinx-build -W --keep-going -E -b html docs build/docs
```

Open `build/docs/index.html`. The same Markdown sources, Furo theme and
build-time helpers power Read the Docs and the offline manual. The
[hosted guide](https://auto-torrent-manage.readthedocs.io/en/latest/)
tracks `master` under `latest`. The first tag **containing** the configuration
can also be built as `stable`.

- Put runnable policies in `examples/`. Include the YAML with MyST
  `literalinclude` and provide a download link instead of duplicating it.
- Keep workflow snippets small. Tests validate YAML in the README, examples
  and Markdown pages. The walkthrough uses the actual planner on synthetic data.
- When adding a keyword, update the descriptions in `docs/_ext/atm_docs.py`.
  Missing or obsolete entries fail the build.

## Linux build

```sh
packaging/build.sh
```

Install the documentation requirements first. The PyInstaller archive and
SHA-256 checksum go in `dist/`. The archive includes the executable, examples,
schema, service unit, license, manifest and a browsable offline manual.
Open `docs/index.html` after extraction. Build on a system compatible with your target architecture and
glibc. The executable bundles Python; it is not a fully static ELF.

Set `ATM_TEST_EXECUTABLE` to the absolute path of the extracted `atm` binary
to run the daemon and optional integration tests against the bundle.

## Releases

Change `__version__` in `src/atm/__init__.py` to the next `X.Y.Z` and push
to `master`. After CI passes, the release job builds and tests the Linux
x86-64 PyInstaller archive, tags that commit as `vX.Y.Z` and publishes
the archive and its SHA-256 checksum. A matching version tag push also
triggers the job. Existing tags are never moved.

Only the latest published release is retained. Before deleting previous
releases and their assets, the job downloads the new archive, checks its
checksum and confirms GitHub marks it latest. Drafts and Git tags are kept.
Rerun the release job if cleanup is interrupted. A superseded version cannot
replace a newer published version.

## Layout

- `config`, `vocabulary`, `expression`: validate and compile policies before login.
- `runner`, `runtime`: schedule clients, share snapshots and revalidate mutations.
- `qbittorrent`, `rolling`: read client state and maintain bounded counter history.
- `planner`: rank and select candidates for both online execution and offline replay.
- `storage`, `actions`, `removal`: check ownership and perform or verify operations.
- `cli`, `audit`, `replay`: commands, decision logs and recordings.
