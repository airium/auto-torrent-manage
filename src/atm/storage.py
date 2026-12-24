"""Local qBittorrent storage: use file identities, not save-path prefixes."""

import logging
import os
import shutil
import stat
from collections import defaultdict
from pathlib import Path

from .qbittorrent import path_key


def identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino


def completed(torrent):
    return torrent.progress == 1 and torrent.state in {
        "uploading",
        "forcedUP",
        "stalledUP",
        "queuedUP",
        "stoppedUP",
        "pausedUP",
    }


def root(torrent):
    return getattr(torrent, "root_path", None) or torrent.content_path


class LocalStorage:
    """One filesystem per client. Never guess when local evidence is missing."""

    def __init__(self, path):
        if not isinstance(path, str) or not os.path.isabs(path) or not os.path.isdir(path):
            raise ValueError("local_storage needs an existing absolute directory")
        self.path = Path(path)
        self.device = self.path.stat().st_dev
        self.log = logging.getLogger(__name__)
        self.reset()

    def reset(self):
        # Keep the original device pinned for the whole config generation.
        self.descendants = None
        self.unknown = None
        self.visible_files = {}
        self.owners = None

    def check_device(self, path):
        if not os.path.isdir(path) or os.stat(path).st_dev != self.device:
            raise OSError(f"{path} is not on the configured local_storage filesystem")

    def index(self, torrents):
        # Index roots and their ancestors, including aliases through symlinks and
        # bind mounts. Only loose-file packs need an API call to disambiguate.
        self.owners = defaultdict(set)
        self.descendants = defaultdict(set)
        self.unknown = set()
        cache = {}

        def lookup(path):
            if path not in cache:
                try:
                    cache[path] = identity(path)
                except FileNotFoundError:
                    cache[path] = None
            return cache[path]

        for torrent in torrents:
            if not torrent.has_metadata:
                continue
            if root(torrent):
                paths = [root(torrent)]
            else:
                folder = getattr(torrent, "storage_path", None)
                if not folder or not os.path.isabs(folder):
                    raise OSError("Unknown storage path for %s" % torrent.hash)
                folder_id = lookup(Path(folder))
                if not folder_id or folder_id[0] != self.device:
                    continue
                paths = torrent.files
                if not paths:
                    self.unknown.add(folder_id)
                    continue
            for name in paths:
                path = Path(name)
                if not path.is_absolute():
                    raise OSError("Relative content path for %s" % torrent.hash)
                key = lookup(path)
                if key:
                    self.owners[key].add(torrent.hash)
                # Compare names too: incomplete or not yet created files.
                self.owners[(lookup(path.parent), path.name)].add(torrent.hash)
                for parent in path.parents:
                    self.descendants[lookup(parent)].add(torrent.hash)

    def _check_path(self, path, torrent):
        if not path.is_absolute() or ".." in path.parts:
            raise ValueError("invalid path")
        try:
            key = identity(path)
        except FileNotFoundError:
            key = None
        if key:
            if key[0] != self.device or path.is_symlink():
                raise ValueError("different filesystem or symlink")
            if self.descendants[key] - {torrent.hash}:
                raise ValueError("contains another torrent")
        for part in (path, *path.parents):
            try:
                parent_id = identity(part.parent)
            except FileNotFoundError:
                continue
            if parent_id in self.unknown:
                raise ValueError("unresolved loose files")
            owners = self.owners.get((parent_id, part.name), set())
            try:
                owners = owners | self.owners.get(identity(part), set())
            except FileNotFoundError:
                pass
            if owners - {torrent.hash}:
                raise ValueError("shared content")
        return key

    def inspect(self, torrent, torrents):
        """Allocated bytes, or None when any part of the operation is unsafe."""
        if not torrent.has_metadata or torrent.state in {
            "moving",
            "checkingUP",
            "checkingDL",
            "checkingResumeData",
            "missingFiles",
            "error",
            "unknown",
        }:
            return None
        if self.owners is None:
            self.index(torrents)
        try:
            if root(torrent):
                self._check_path(Path(root(torrent)), torrent)
            if not torrent.files:
                raise ValueError("file list unavailable")
            total = 0
            visible = []
            for filename in torrent.files:
                path = Path(filename)
                if not self._check_path(path, torrent):
                    if completed(torrent):
                        raise ValueError("missing file")
                    # A not-yet-downloaded file has no allocation. qBittorrent
                    # may also have appended its incomplete file suffix.
                    path = Path(filename + ".!qB")
                    if not self._check_path(path, torrent):
                        continue
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError("hardlinked or non-regular file")
                visible.append(str(path))
                total += info.st_blocks * 512
            if not total and not completed(torrent):
                # Allow a size rule to reject a newly added download before its
                # first write, but only if the storage directory is known.
                folder = Path(root(torrent)).parent if root(torrent) else Path(torrent.storage_path)
                if folder.stat().st_dev != self.device:
                    raise ValueError("wrong storage device")
            self.visible_files[torrent.hash] = visible
            return total
        except (OSError, ValueError) as error:
            self.log.warning("Skipping %s: %s", torrent.hash, error)
            return None


def check_mount(device, destination):
    # setLocation creates missing paths. Never let it silently write to
    # the SSD when the HDD is unmounted, or merge into existing data.
    if not destination.is_dir() or destination.stat().st_dev == device:
        raise ValueError("destination must exist on another filesystem")


def check_target(item, device, destination):
    check_mount(device, destination)
    source = Path(item.save_path)
    required = 0
    for filename in item.files:
        path = Path(filename)
        relative = path.relative_to(source)
        if not relative.parts or ".." in relative.parts:
            raise ValueError("invalid torrent file path")
        target = destination / relative.parts[0]
        if os.path.lexists(target):
            raise ValueError("destination already contains %s" % target.name)
        required += path.stat().st_size
    if shutil.disk_usage(destination).free < required:
        raise ValueError("insufficient destination free space")


def remote_shared(item, torrents):
    """Conservatively compare remote roots and loose files without opening them locally."""

    def paths(t):
        if root(t):
            return [path_key(root(t))]
        return [path_key(p) for p in t.files or ()]

    own = paths(item)
    if not item.has_metadata or not own:
        return True
    for other in torrents:
        if other.hash == item.hash or not other.has_metadata:
            continue
        theirs = paths(other)
        if not theirs:
            return True
        if any(
            a == b or a.startswith(b.rstrip("/") + "/") or b.startswith(a.rstrip("/") + "/")
            for a in own
            for b in theirs
        ):
            return True
    return False
