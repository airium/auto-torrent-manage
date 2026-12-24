import os
from types import SimpleNamespace

import pytest

from atm.storage import LocalStorage, check_target, remote_shared


def torrent(file, key="test"):
    return SimpleNamespace(
        hash=key,
        content_path=str(file),
        save_path=str(file.parent),
        has_metadata=True,
        state="stalledUP",
        progress=1.0,
        files=[str(file)],
    )


def test_allocated_bytes_and_partial_file(tmp_path):
    storage = LocalStorage(str(tmp_path))
    item = torrent(tmp_path / "file")
    item.state = "downloading"
    item.progress = 0.5
    partial = tmp_path / "file.!qB"
    partial.write_bytes(b"x" * 32768)
    assert storage.inspect(item, [item]) == partial.stat().st_blocks * 512
    assert storage.visible_files[item.hash] == [str(partial)]


@pytest.mark.parametrize(
    "reason",
    [
        "alias",
        "hardlink",
        "symlink",
        "missing",
        "unknown",
        "moving",
        "checking",
        "parent",
        "child",
        "loose",
    ],
)
def test_storage_rejects_unsafe_candidates(tmp_path, reason):
    root = tmp_path / "single"
    root.write_bytes(b"original")
    item = torrent(root)
    items = [item]
    if reason == "alias":
        alias = tmp_path / "alias"
        alias.symlink_to(tmp_path)
        items.append(torrent(alias / root.name, "other"))
    elif reason == "hardlink":
        os.link(root, tmp_path / "other")
    elif reason == "symlink":
        alias = tmp_path / "symlink"
        alias.symlink_to(root)
        items = [torrent(alias)]
    elif reason == "missing":
        root.unlink()
    elif reason == "unknown":
        item.files = None
    elif reason == "parent":
        items.append(torrent(tmp_path, "pack"))
    elif reason == "child":
        items = [torrent(tmp_path, "pack"), item]
        items[0].files = [str(root)]
    elif reason == "loose":
        other = torrent(root, "loose")
        other.content_path = None
        other.storage_path = str(tmp_path)
        items.append(other)
    else:
        item.state = "checkingUP" if reason == "checking" else reason
    storage = LocalStorage(str(tmp_path))
    assert storage.inspect(items[0], items) is None


def test_destination_guards(tmp_path):
    item = torrent(tmp_path / "data")
    (tmp_path / "data").write_text("payload")
    with pytest.raises(ValueError, match="another filesystem"):
        check_target(item, tmp_path.stat().st_dev, tmp_path)
    with pytest.raises(ValueError, match="already contains"):
        check_target(item, -1, tmp_path)
    with pytest.raises(ValueError, match="another filesystem"):
        check_target(item, -1, tmp_path / "missing")


def test_remote_overlap_is_component_aware(tmp_path):
    a = torrent(tmp_path / "a")
    assert not remote_shared(a, [a, torrent(tmp_path / "ab", "other")])
    assert remote_shared(a, [a, torrent(tmp_path / "a" / "file", "other")])
