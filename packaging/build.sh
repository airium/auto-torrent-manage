#!/usr/bin/env bash
# Build a self-contained Linux archive from a clean manifest.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
version=$(python -c 'from atm import __version__; print(__version__)')
target="auto-torrent-manage-$version-linux-$(uname -m)"
work="$PWD/build/$target"
mkdir -p "$work" dist
stage=$(mktemp -d "$work/stage.XXXXXXXX")
out="$stage/$target"
mkdir -p "$out"/{examples,docs,packaging}
python -m PyInstaller --onefile --noupx --clean --noconfirm --name atm \
    --exclude-module setuptools --paths "$PWD/src" --collect-data certifi \
    --specpath "$work" --workpath "$work" --distpath "$out" src/atm/__main__.py
cp LICENSE "$out/"
# Keep the manual usable offline, without bundling Sphinx into the executable.
sphinx-build -W -E -q -b html -d "$work/doctrees" docs "$out/docs"
sed -e 's|https://auto-torrent-manage.readthedocs.io/en/latest/)|docs/index.html)|g' \
    -e 's|https://auto-torrent-manage.readthedocs.io/en/latest/|docs/|g' \
    -e 's|docs/development.md|docs/development.html|g' README.md > "$out/README.md"
cp packaging/atm.service "$out/packaging/"
cp examples/{retention,archive,racing,first-task,efficiency,reclaim,bandwidth}.yml "$out/examples/"
(
    cd "$out"
    ./atm --version
    ./atm schema > atm.schema.json
    for example in examples/*.yml; do ./atm validate -c "$example"; done
    find atm README.md LICENSE atm.schema.json docs packaging examples -type f -print0 |
        LC_ALL=C sort -z | xargs -0 sha256sum > SHA256SUMS
)
tar -C "$stage" -czf "dist/$target.tar.gz" "$target"
cd dist
sha256sum "$target.tar.gz" > "$target.tar.gz.sha256"
echo "Built dist/$target.tar.gz"
