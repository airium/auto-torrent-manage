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

## Linux build

```sh
packaging/build.sh
```

The PyInstaller archive and SHA-256 checksum go in `dist/`. The build includes
only the executable, documentation, examples, schema, service unit, license
and manifest. Build on a system compatible with your target architecture and
glibc. The executable bundles Python; it is not a fully static ELF.

Set `ATM_TEST_EXECUTABLE` to the absolute path of the extracted `atm` binary
to run the daemon and optional integration tests against the bundle.

## Layout

- `config`, `vocabulary`, `expression`: validate and compile policies before login.
- `runner`, `runtime`: schedule clients, share snapshots and revalidate mutations.
- `qbittorrent`, `rolling`: read client state and maintain bounded counter history.
- `planner`: rank and select candidates for both online execution and offline replay.
- `storage`, `actions`, `removal`: check ownership and perform or verify operations.
- `cli`, `audit`, `replay`: commands, decision logs and recordings.
