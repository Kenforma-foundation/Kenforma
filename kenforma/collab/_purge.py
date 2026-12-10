"""
kenforma.collab._purge
======================
Phase C1.d — ``kenforma pull --purge-controlled``.

The last piece of C1.d. Decision 2 chose *where* a controlled part may
be cached; this is how an operator takes it back off the machine.

What it removes
---------------
1. Kenforma-layout children under ``$KENFORMA_CONTROLLED_CACHE_DIR``:
   ``repos/``, ``parts/``, ``index.json``, ``kenforma-probe-*``, and the
   kenforma-written sentinel. That root is purged only when it is
   kenforma's: it carries the sentinel, it is empty, or it is a
   pre-sentinel kenforma cache (layout names only, and ``index.json``
   parses as a kenforma index). Anything else in the root is left
   untouched and reported as skipped — a configured ``~/Documents``
   must not lose user files. The ordinary-cache legacy sweep still
   runs when the controlled root is missing, empty, or refused.

2. A **legacy sweep** of the ordinary cache, for machines whose caches
   were filled before controlled mirrors moved.

Why the mirrors matter, and why they are now inside the root
------------------------------------------------------------
``ensure_mirror`` makes a blobless partial clone (``--filter=blob:none``),
which makes it tempting to say the mirrors carry only metadata. They do
not. A blobless clone is a *promisor* clone: ``git cat-file`` on a
missing blob lazily fetches it **and keeps it** — and a transport that
does not implement filtering at all, ``file://`` among them, brings
every blob on the first fetch regardless. So a mirror of a repository
that serves a controlled part holds that part's bytes, packed and
compressed, and holds them after the upstream repository is deleted.

That is checkable and is checked in ``tests/test_collab_purge.py``:
delete the upstream repository entirely, then ask the mirror for the
blob. A byte-level grep of the cache does *not* find it — pack objects
are zlib-compressed — which is precisely why grepping is the wrong
instrument and an earlier draft of this module reached the opposite,
wrong conclusion.

**Until round nine this was a live defect**, not merely something to
purge: an ordinary ``kenforma pull`` of a controlled part left
controlled bytes in the uncontrolled cache the moment it ran, whether
or not anyone purged. Andrew's decision was to fix it at the source
rather than sweep up after it, so a remote known to serve controlled
parts is now mirrored under the controlled root and first contact with
an unknown remote happens in a throwaway probe. See
``kenforma/collab/_cache.py``. This command purges what that layout
puts in one place, and sweeps the other for caches that predate it.

Removal goes through ``kenforma.collab._rmtree``. Force-writable retry
applies only to git object files under a ``repos/`` mirror or a
``kenforma-probe-*`` probe. Any other read-only path keeps main's
behaviour: it is refused and listed. A symlink is never followed.
A path that still lexists is listed, ``removed`` stays False, and the
command exits non-zero. The report never says the root was already
empty when something remains.

The legacy sweep
----------------
A cache filled by an older kenforma has controlled mirrors under
``$KENFORMA_CACHE_DIR``. Two records can name them: the ordinary
cache's repository registry (``repos`` in its index — a URL and a
level, which is what the new layout consults on every pull), and the
controlled root's own index of what was pulled. Both are read, because
an older cache has the second and not the first.

If the controlled root holds parts and neither record names a URL, the
mirrors cannot be identified — and the purge says so and exits non-zero
rather than reporting a success it cannot stand behind. A mirror that
served both controlled and uncontrolled parts is removed too: it is
re-fetchable, and erring toward removal is the safe direction here.

What it leaves alone
--------------------
The uncontrolled parts, their mirrors, and the ordinary index. Nothing
controlled is written among them — ``resolve_write_root`` refuses
before the write, and the mirror of a controlled remote is not there to
begin with — so removing them would delete uncontrolled work for no
gain. The repository registry is left in place as well: it is a URL and
a level, and forgetting that a remote is controlled would send the next
pull back through a probe.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from kenforma.collab import _cache
from kenforma.collab._errors import ControlledCacheRootError
from kenforma.collab._rmtree import is_symlink_or_junction
from kenforma.collab._rmtree import remove as _remove
from kenforma.collab._rmtree import rmtree as _rmtree


@dataclass
class PurgeResult:
    """What a purge found and what it managed to remove."""

    root:       Path = None
    parts:      list = field(default_factory=list)   # controlled sources
    mirrors:    list = field(default_factory=list)   # mirror dirs removed
    removed:    bool = False
    remaining:  list = field(default_factory=list)
    skipped:    list = field(default_factory=list)   # non-layout strangers
    errors:     list = field(default_factory=list)

    @property
    def configured(self) -> bool:
        return self.root is not None

    def describe(self) -> str:
        if not self.configured:
            if self.errors:
                return '\n'.join(self.errors)
            return (f'No controlled cache configured '
                    f'({_cache.CONTROLLED_CACHE_DIR_ENV} is unset), so '
                    f'there is nothing to purge.')
        leftover_on_disk = False
        if self.root is not None and self.root.is_dir():
            leftover_on_disk = any(self.root.iterdir())
        if (not self.parts and not self.mirrors and self.removed
                and not self.remaining and not leftover_on_disk
                and not self.errors):
            return f'Controlled cache at {self.root} was already empty.'

        lines = [f'Controlled cache at {self.root}:']
        lines += [f'  removed {p}' for p in self.parts]
        for mirror in self.mirrors:
            lines.append(f'  removed git mirror {mirror} '
                         f'(it held the controlled blob)')
        if self.remaining:
            lines.append(f'  {len(self.remaining)} path(s) could NOT be '
                         f'removed:')
            lines += [f'    {p}' for p in self.remaining]
        if self.skipped:
            lines.append(f'  {len(self.skipped)} path(s) skipped (not a '
                         f'kenforma cache layout):')
            lines += [f'    {p}' for p in self.skipped]
        lines += [f'  {e}' for e in self.errors]
        lines.append(
            f'{len(self.parts)} controlled part(s) and '
            f'{len(self.mirrors)} mirror(s) purged.'
            if self.removed else
            'PURGE INCOMPLETE — controlled data is still on disk.')
        return '\n'.join(lines)


def _unlink_links_no_follow(root: Path) -> None:
    """Unlink symlink and junction entries under *root* without following.

    The prompt walk skips those entries so a junction cannot inflate
    the count. Removal still has to take the entries themselves, or a
    purge would leave links behind under ``parts/`` (N2).
    """
    if is_symlink_or_junction(root) or not root.is_dir():
        return
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                children = list(entries)
        except OSError:
            continue
        for entry in children:
            path = Path(entry.path)
            if is_symlink_or_junction(path):
                try:
                    os.unlink(path)
                except OSError:
                    try:
                        os.rmdir(path)
                    except OSError:
                        continue
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
            except OSError:
                continue


def _iter_files_no_follow(root: Path):
    """Files under *root*, skipping symlinks and Windows junctions.

    ``Path.rglob`` follows a directory junction, so a link under
    ``parts\\`` would count (and list) files kenforma did not write.
    The purge prompt uses this walk; it must not follow.
    """
    if is_symlink_or_junction(root) or not root.is_dir():
        return
    stack = [root]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                children = list(entries)
        except OSError:
            continue
        for entry in children:
            path = Path(entry.path)
            if is_symlink_or_junction(path):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    stack.append(path)
                elif entry.is_file(follow_symlinks=False):
                    yield path
            except OSError:
                continue


def controlled_parts_on_disk(root: Path) -> list:
    """Every extracted part under a controlled cache root, sorted.

    Reads the tree rather than the index: the index is a convenience
    record and a purge has to answer for what is actually there.
    Symlinks and junctions under ``parts/`` are not followed.
    """
    parts_dir = root / 'parts'
    if is_symlink_or_junction(parts_dir) or not parts_dir.is_dir():
        return []
    return sorted(_iter_files_no_follow(parts_dir))


def controlled_mirrors_in_root(root: Path) -> list:
    """Every git mirror inside the controlled root, sorted.

    These are removed by emptying the root, like everything else in it;
    listing them is so the report can say a mirror went, which is the
    part an operator is least likely to have expected to be there.
    """
    repos = root / 'repos'
    if not repos.is_dir():
        return []
    return sorted(p for p in repos.iterdir() if p.is_dir())


def controlled_mirror_urls(root: Path) -> list:
    """URLs whose mirror may be sitting in the *ordinary* cache.

    Two records, because they cover different vintages of cache:

    * the ordinary cache's repository registry, which every pull writes
      and which is what decides the mirror's root today;
    * the controlled root's index of parts pulled, which is all an
      older cache has.

    Empty when neither record exists — which the caller must not read as
    "no mirrors to remove". See :func:`purge_controlled`.
    """
    urls = set()

    registry = (_cache.read_index().get('repos') or {})
    for url, level in registry.items():
        if level != 'UNCONTROLLED':
            urls.add(url)

    index = _cache.read_index(root)
    for entry in (index.get('parts') or {}).values():
        url = entry.get('url')
        if url:
            urls.add(url)

    return sorted(urls)


def purge_controlled() -> PurgeResult:
    """Remove the controlled cache, and the mirrors that hold its blobs.

    Returns a :class:`PurgeResult` rather than raising: an unset root is
    a legitimate "nothing to do", and a partial failure has to be
    reported item by item rather than collapsed into one exception.
    """
    try:
        root = _cache.controlled_cache_root()
    except ControlledCacheRootError as exc:
        result = PurgeResult(root=None, removed=False)
        result.errors.append(str(exc))
        return result
    if root is None:
        return PurgeResult(root=None)

    result = PurgeResult(root=root)

    # The ordinary-cache sweep is independent of the controlled root's
    # state: missing, empty, or refused under the kenforma-root
    # predicate. It only touches kenforma's own $KENFORMA_CACHE_DIR.
    urls = controlled_mirror_urls(root)
    for url in urls:
        # mirror_dir is cache_root()/repos/<key> by construction.
        mirror = _cache.mirror_dir(url, root=_cache.cache_root())
        if not os.path.lexists(mirror):
            continue
        _attempt_remove(mirror, result, as_mirror=True)

    if _cache.is_empty_or_missing_controlled_root(root):
        result.removed = (not result.remaining and not result.errors)
        return result

    if not _cache.is_kenforma_managed_controlled_root(root):
        result.errors.append(_cache.missing_controlled_sentinel_message(root))
        result.removed = False
        return result

    # Adopt a pre-sentinel kenforma cache before deleting children, so
    # a partial wipe that removes index.json first cannot lock out the
    # retry. Sentinel-last then keeps this marker until the rest is gone.
    if not _cache.controlled_cache_has_sentinel(root):
        _cache.write_controlled_cache_sentinel(root)

    children = sorted(root.iterdir()) if root.is_dir() else []
    found_parts = controlled_parts_on_disk(root)
    found_vault_mirrors = controlled_mirrors_in_root(root)

    # Read the records before emptying the root: on a cache filled by an
    # older kenforma a controlled mirror may still be in the ordinary
    # cache, and these are what name it. The sweep above already ran;
    # this is the "cannot identify" refusal when parts remain and no
    # URL names a leftover ordinary mirror.
    if found_parts and not urls:
        result.errors.append(
            f'Neither the repository registry in {_cache.index_path()} nor '
            f'the controlled index at {_cache.index_path(root)} names a '
            f'remote for these parts, so a mirror of theirs left in '
            f'{_cache.cache_root()} by an older kenforma could not be '
            f'identified. Nothing was removed; resolve this by hand.'
        )
        result.removed = False
        result.parts = found_parts
        result.remaining = list(found_parts)
        return result

    sentinel = root / _cache.CONTROLLED_CACHE_SENTINEL
    for child in children:
        if child.name == _cache.CONTROLLED_CACHE_SENTINEL:
            continue
        if not _cache.is_controlled_layout_name(child.name):
            result.skipped.append(child)
            continue
        if child.name == 'parts':
            _unlink_links_no_follow(child)
        _attempt_remove(child, result, as_mirror=False)

    for mirror in found_vault_mirrors:
        if not os.path.lexists(mirror):
            if mirror not in result.mirrors:
                result.mirrors.append(mirror)
            continue
        if mirror not in result.remaining:
            result.remaining.append(mirror)
        _note_error(result, mirror, 'still on disk')

    result.parts = [p for p in found_parts if not os.path.lexists(p)]
    for leftover in controlled_parts_on_disk(root):
        if leftover not in result.remaining:
            result.remaining.append(leftover)
    leftovers = []
    if root.is_dir():
        leftovers = [
            p for p in root.iterdir()
            if _cache.is_controlled_layout_name(p.name)
            and p.name != _cache.CONTROLLED_CACHE_SENTINEL
        ]
    for leftover in leftovers:
        if leftover not in result.remaining:
            result.remaining.append(leftover)
    clean = (not result.remaining and not leftovers and not result.errors)
    if clean and sentinel.is_file():
        try:
            _remove(sentinel)
        except OSError as exc:
            _note_error(result, sentinel, str(exc))
            if sentinel not in result.remaining:
                result.remaining.append(sentinel)
            clean = False
    result.removed = clean
    return result


def _note_error(result: PurgeResult, path, detail: str) -> None:
    text = f'{path}: {detail}'
    if text not in result.errors and not any(
        str(path) in existing for existing in result.errors
    ):
        result.errors.append(text)


def _attempt_remove(path, result: PurgeResult, *, as_mirror: bool) -> None:
    """Remove one path. Record it as gone only when it no longer lexists."""
    if is_symlink_or_junction(path):
        _note_error(
            result, path,
            'is a symlink; refusing to follow or remove it',
        )
        if path not in result.remaining:
            result.remaining.append(path)
        return
    try:
        if path.is_dir():
            _rmtree(path)
        else:
            _remove(path)
    except OSError as exc:
        _note_error(result, path, str(exc))
        if os.path.lexists(path) and path not in result.remaining:
            result.remaining.append(path)
        return
    if not os.path.lexists(path):
        if as_mirror and path not in result.mirrors:
            result.mirrors.append(path)
        return
    _note_error(result, path, 'still on disk')
    if path not in result.remaining:
        result.remaining.append(path)
