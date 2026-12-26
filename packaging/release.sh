#!/usr/bin/env bash
# Called by the serialized release job after its package tests pass.
set -euo pipefail
tag="v${VERSION:?}"
archive="auto-torrent-manage-$VERSION-linux-x86_64.tar.gz"
api="repos/${GITHUB_REPOSITORY:?}/releases"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Snapshot all pages before publishing. Never delete drafts, Git tags or a
# release created while we were uploading. Ignore reruns of superseded builds.
gh api --paginate "$api?per_page=100" |
    jq -s '[.[][] | select(.draft == false) | {id, tag_name, published_at}]' > "$work/previous"
highest=$(jq -r --arg tag "$tag" '$tag, (.[] | .tag_name | select(test("^v[0-9]+[.][0-9]+[.][0-9]+$")))' \
    "$work/previous" | sort -V | tail -1)
if [[ $highest != "$tag" ]]; then
    echo "$highest supersedes $tag; nothing to publish"
    exit 0
fi

if ! jq -e --arg tag "$tag" 'any(.[]; .tag_name == $tag)' "$work/previous" >/dev/null; then
    # gh stages both files on a draft before publishing the release.
    gh release create "$tag" --target "${GITHUB_SHA:?}" --latest --generate-notes \
        --title "Auto Torrent Manage $tag" "dist/$archive" "dist/$archive.sha256"
fi

# Also handles a rerun after an interrupted cleanup without replacing assets.
gh release download "$tag" --dir "$work" --pattern "$archive" --pattern "$archive.sha256"
(cd "$work" && sha256sum "$archive" | cmp - "$archive.sha256")
gh api "$api/latest" > "$work/latest"
jq -e --arg tag "$tag" '.tag_name == $tag and .draft == false and .prerelease == false' \
    "$work/latest" >/dev/null
jq -r --slurpfile keep "$work/latest" '.[] | select(.id != $keep[0].id and
    .published_at <= $keep[0].published_at) | .id' "$work/previous" > "$work/delete"
while read -r id; do
    echo "Deleting previous release $id (keeping its tag)"
    gh api --method DELETE "$api/$id"
done < "$work/delete"
