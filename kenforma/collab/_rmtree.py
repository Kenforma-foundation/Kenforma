"""
kenforma.collab._rmtree
=======================
Remove a directory tree that may hold git objects.

Git writes loose objects and pack files without the owner-write bit.
On Windows, ``os.unlink`` of a read-only file raises
``PermissionError: [WinError 5] Access is denied``. Linux ignores the
file's own mode on unlink, so the same tree comes down without this
handler — which is why the Windows leak is invisible on Linux CI
unless a test simulates that ``unlink``.

Force-writable retry applies **only** to git object files under
``repos/*/objects/**`` or ``kenforma-probe-*/mirror/objects/**``. Path
structure decides git-ness; links are never followed. Any other
read-only file keeps main's behaviour: the removal is refused and
listed.

The handler retries only ``os.unlink`` / ``os.remove`` / ``os.rmdir``,
and only when the error is a ``PermissionError`` (EACCES/EPERM).
Anything else (``os.path.islink``, ``os.open``, ``os.scandir``,
``os.lstat``, EIO or another errno) is re-raised as the original
exception. ``python_requires >= 3.12``, so the hook is ``onexc`` only.
"""

from __future__ import annotations

import errno
import os
import shutil
import stat
import sys
import time
from pathlib import Path
from typing import Callable, Optional, Union

PathLike = Union[str, os.PathLike]

#: First-contact scratch prefix. Duplicated here so this module does
#: not import ``_cache`` (``_cache`` imports this module).
_PROBE_PREFIX = 'kenforma-probe-'

#: WinError 32 (sharing violation) and 5 (access denied) on an open
#: handle. Four sleeps, then raise. Windows only.
_WIN_TRANSIENT = (5, 32)
_WIN_BACKOFF_S = (0.05, 0.10, 0.20, 0.40)

_RETRY_ERRNOS = (errno.EACCES, errno.EPERM)


def is_symlink_or_junction(path: PathLike) -> bool:
    """True for a symlink, or a junction when ``os.path.isjunction`` exists."""
    raw = os.fspath(path)
    if os.path.islink(raw):
        return True
    check = getattr(os.path, 'isjunction', None)
    return bool(check is not None and check(raw))


def _original_exc(exc):
    """The exception shutil handed the hook: instance or exc_info[1]."""
    if isinstance(exc, BaseException):
        return exc
    if isinstance(exc, tuple) and len(exc) >= 2 and exc[1] is not None:
        return exc[1]
    return OSError(exc)


def _path_parts(path: str) -> tuple:
    """Path components without resolving links."""
    return Path(os.fsdecode(path)).parts


def _objects_index(parts: tuple) -> Optional[int]:
    """Index of git ``objects/`` in a path-component tuple.

    Git object files are ``repos/<name>/objects/**`` and
    ``kenforma-probe-*/mirror/objects/**``. ``parts`` is the path
    relative to ``tree_root``, optionally prefixed with the nearest
    ``repos`` / probe suffix of ``tree_root`` itself.

    When ``tree_root`` is already ``…/repos/<name>``, that suffix is
    the tree, so an ``objects/`` child still matches. Purge never
    rmtrees the controlled root, so that case is not a write path
    for layout-only delete.
    """
    for index, part in enumerate(parts):
        if part != 'objects':
            continue
        if index >= 2 and parts[index - 2] == 'repos':
            return index
        if (index >= 2 and parts[index - 1] == 'mirror'
                and parts[index - 2].startswith(_PROBE_PREFIX)):
            return index
    return None


def _rel_parts(path: str, root: str) -> Optional[tuple]:
    """Components of ``path`` relative to ``root``, or None if outside."""
    try:
        rel = os.path.relpath(os.path.abspath(path), os.path.abspath(root))
    except ValueError:
        return None
    if rel.startswith('..') or os.path.isabs(rel):
        return None
    if rel in ('.', ''):
        return ()
    return Path(rel).parts


def _nearest_layout_suffix(tree_root: str) -> Optional[tuple]:
    """Parts of ``tree_root`` from the nearest ``repos`` or probe down.

    Walking from the leaf finds the last ``repos`` or
    ``kenforma-probe-*`` component. If ``tree_root`` itself is
    ``…/repos/<name>``, the suffix starts at that ``repos``, so
    ``objects/`` under the tree still matches as a git object path.
    Callers that must ignore an ancestor ``repos/<name>`` in a
    configured vault path pass the child being removed, not the vault.
    """
    parts = _path_parts(os.path.abspath(tree_root))
    for index in range(len(parts) - 1, -1, -1):
        if parts[index] == 'repos' or parts[index].startswith(_PROBE_PREFIX):
            return parts[index:]
    return None


def is_git_object_path(path: PathLike,
                       tree_root: Optional[PathLike] = None) -> bool:
    """True when ``path`` is a git object file or the dir that holds one.

    A symlink is never a git object path, even when its name looks
    like one: we would otherwise chmod through the link.

    When ``tree_root`` is set, ``objects/`` is matched relative to the
    mirror root of that tree, not against the whole absolute path.
    """
    raw = os.fspath(path)
    try:
        if stat.S_ISLNK(os.lstat(raw).st_mode):
            return False
    except OSError:
        pass
    if tree_root is None:
        return _objects_index(_path_parts(raw)) is not None
    rel = _rel_parts(raw, os.fspath(tree_root))
    if rel is None:
        return False
    suffix = _nearest_layout_suffix(os.fspath(tree_root))
    if suffix is None:
        return _objects_index(rel) is not None
    return _objects_index(suffix + rel) is not None


def _inside_tree(path: str, tree_root: str) -> bool:
    """True when ``path`` is ``tree_root`` or a descendant, by prefix.

    Uses ``abspath``, not ``realpath``: a link in the path must not
    walk us out of the tree being removed.
    """
    abs_path = os.path.abspath(path)
    abs_root = os.path.abspath(tree_root)
    try:
        common = os.path.commonpath([abs_path, abs_root])
    except ValueError:
        return False
    return common == abs_root


def _chmod_writable(path: str) -> None:
    """Add ``S_IWRITE`` via ``lstat``; ``S_IXUSR`` on directories only."""
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode):
            return
        mode = info.st_mode | stat.S_IWRITE
        if stat.S_ISDIR(info.st_mode):
            mode |= stat.S_IXUSR
        os.chmod(path, mode)
    except OSError:
        pass


def _raise_if_symlink_tree(root: str) -> None:
    """Refuse a tree whose root is a link, or that contains one."""
    if is_symlink_or_junction(root):
        raise OSError(f'{root}: is a symlink; refusing to follow or remove it')
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            child = os.path.join(dirpath, name)
            if is_symlink_or_junction(child):
                raise OSError(
                    f'{child}: is a symlink; refusing to follow or remove it'
                )


def _retry_func(func: Callable[..., object], path: str) -> None:
    """Call ``func(path)``; on Windows, back off on WinError 32/5."""
    attempts = (0.0,) + (_WIN_BACKOFF_S if sys.platform == 'win32' else ())
    last: Optional[BaseException] = None
    for delay in attempts:
        if delay:
            time.sleep(delay)
        try:
            func(path)
            return
        except FileNotFoundError:
            return
        except OSError as exc:
            last = exc
            winerr = getattr(exc, 'winerror', None)
            if sys.platform != 'win32' or winerr not in _WIN_TRANSIENT:
                raise
    if last is not None:
        raise last


def _is_retryable(func, exc) -> bool:
    """Retry only unlink/remove/rmdir, and only EACCES/EPERM PermissionError.

    The functions are read from ``os`` at the call, not at import: a
    test (or a later patch) may have replaced ``os.unlink``, and
    shutil's onexc callback is that same object.
    """
    if func not in (os.unlink, os.remove, os.rmdir):
        return False
    if not isinstance(exc, PermissionError):
        return False
    return getattr(exc, 'errno', None) in _RETRY_ERRNOS


def _force_writable(func: Callable[..., object], path: str, exc,
                    tree_root: Optional[str] = None) -> None:
    """``shutil.rmtree`` onexc hook.

    Retries only ``unlink`` / ``remove`` / ``rmdir`` on a git object
    path, and only for ``PermissionError`` (EACCES/EPERM). Re-raises
    the original exception otherwise — including shutil's symlink
    refusal, a failed ``os.open`` / ``os.scandir`` / ``os.lstat``, and
    EIO.
    """
    original = _original_exc(exc)
    if (not _is_retryable(func, original)
            or not is_git_object_path(path, tree_root=tree_root)):
        raise original
    try:
        if stat.S_ISLNK(os.lstat(path).st_mode):
            raise original
    except OSError:
        raise original
    _chmod_writable(path)
    if tree_root is not None:
        parent = os.path.dirname(path)
        if parent and _inside_tree(parent, tree_root):
            _chmod_writable(parent)
    _retry_func(func, path)


def _handler_for(tree_root: str):
    def handler(func, path, exc):
        _force_writable(func, path, exc, tree_root=tree_root)
    return handler


def rmtree(path: PathLike) -> None:
    """Remove ``path`` and everything under it.

    Missing paths are a no-op. A symlink or junction at the root or
    inside the tree is refused (never followed, never chmod'd).
    Anything still present after one chmod-and-retry of a qualifying
    git object raises ``OSError``. Never swallows that.

    ``python_requires >= 3.12``, so this uses ``onexc`` only — the
    3.11 ``onerror`` branch is dropped, not pinned.
    """
    target = os.fspath(path)
    if not os.path.lexists(target):
        return
    _raise_if_symlink_tree(target)
    hook = _handler_for(os.path.abspath(target))
    shutil.rmtree(target, onexc=hook)
    if os.path.lexists(target):
        raise OSError(f'{target}: still on disk')


def unlink(path: PathLike) -> None:
    """Remove one file. A symlink or junction is refused, not followed."""
    target = os.fspath(path)
    if not os.path.lexists(target):
        return
    if is_symlink_or_junction(target):
        raise OSError(f'{target}: is a symlink; refusing to follow or remove it')
    try:
        os.unlink(target)
    except OSError as exc:
        _force_writable(os.unlink, target, exc,
                        tree_root=os.path.dirname(os.path.abspath(target)))
    if os.path.lexists(target):
        raise OSError(f'{target}: still on disk')


def remove(path: PathLike) -> None:
    """Remove a file or a real directory tree.

    A symlink or junction is never treated as a tree and is never
    followed: it is refused so a relocated cache cannot look purged
    while the target still answers ``git cat-file``.
    """
    candidate = Path(path)
    if is_symlink_or_junction(candidate):
        raise OSError(
            f'{candidate}: is a symlink; refusing to follow or remove it'
        )
    if candidate.is_dir():
        rmtree(candidate)
    else:
        unlink(candidate)
