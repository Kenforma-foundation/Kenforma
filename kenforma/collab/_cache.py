"""
kenforma.collab._cache
======================
Where pulled parts live, and who is allowed to pull them there.

Layout, under either root::

    repos/<sha1-of-url>/     bare mirror, one per remote
    parts/<commit>/<path>    extracted source, content-addressed
    index.json               url → mirror, last fetch, recorded pins

**Which root a repository's mirror goes in is decided by the
classification of the repository, not of one part.** A remote that has
ever served a controlled part is a controlled remote, and its whole
mirror lives under ``$KENFORMA_CONTROLLED_CACHE_DIR``. This is not
fastidiousness. A git mirror is not metadata: a blobless clone is a
*promisor* clone, so ``git cat-file`` on a missing blob fetches it and
keeps it, and for transports that do not support filtering at all —
``file://`` among them — the first fetch brings every blob anyway. A
controlled part's bytes therefore end up in the mirror's object store,
compressed inside a pack where no ``ls`` and no ``grep`` will find them,
and they outlive the upstream repository. Decision 2 says controlled
sources must not sit in the ordinary cache; the mirror is where they
used to.

The cache is under the user's home rather than in the consuming repo:
it is not project state, and it must never land in someone's
``git add -A``.

Export control, per Andrew's decisions of 2026-09-06:

* **Controlled parts have no default location.** ``UNCONTROLLED`` parts
  go in the layout above. An ``ITAR CONTROLLED`` or ``CLASSIFIED`` part
  is written only under ``$KENFORMA_CONTROLLED_CACHE_DIR``, and if that
  is unset the pull is refused rather than guessed. A wrong default
  writes controlled data somewhere it should not be, silently; an unset
  one fails loudly.
* **CI refuses controlled parts.** When ``CI`` is set, pulling a
  controlled part is refused unless ``KENFORMA_ALLOW_CONTROLLED_IN_CI``
  is set on that runner by a human. A developer pulling onto their own
  machine has been cleared to hold the data; a runner has not.

Both checks run **before** any controlled bytes reach disk. That is
what the probe exists for: first contact with a commit happens in a
throwaway mirror outside the ordinary cache, the blob is classified
from there, and only then is the mirror installed under the root the
classification chose. See :func:`probe_dir` and
``kenforma.collab._pull.pull_part``.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Optional

from kenforma.collab._errors import (
    CollabError,
    ControlledCacheRootError,
    ControlledCacheUnconfiguredError,
    ControlledPullRefusedError,
)
from kenforma.collab._rmtree import (
    is_symlink_or_junction,
    rmtree as _rmtree,
)

#: Overrides the whole cache root. Set in CI to keep it inside the job.
CACHE_DIR_ENV: str = 'KENFORMA_CACHE_DIR'

#: Where controlled parts may be cached. No default, ever.
CONTROLLED_CACHE_DIR_ENV: str = 'KENFORMA_CONTROLLED_CACHE_DIR'

#: Where first contact with an unknown remote may leave its scratch
#: objects. Optional, and it does not change what is *refused* — it
#: changes where the bytes of an as-yet-unclassified part sit for the
#: duration of one pull. See :func:`probe_dir` and
#: ``docs/collab-probe-residual.md``, which measured what transits.
#:
#: Deliberately an environment variable rather than a ``kenforma.toml``
#: key, like the two roots above: where a machine may hold data is a
#: property of the machine, not of a project that gets cloned onto it.
PROBE_DIR_ENV: str = 'KENFORMA_PROBE_DIR'

#: Set by a human on a runner that is cleared to hold controlled parts.
ALLOW_CONTROLLED_IN_CI_ENV: str = 'KENFORMA_ALLOW_CONTROLLED_IN_CI'

#: Every CI system sets this; it is the one portable signal there is.
CI_ENV: str = 'CI'

_INDEX_NAME = 'index.json'

#: Kenforma-written marker that identifies a managed controlled cache.
#: A root without this file is still kenforma's when it is empty or a
#: pre-sentinel layout whose ``index.json`` parses as a kenforma index.
#: Not a public format: the file is an internal safety latch.
CONTROLLED_CACHE_SENTINEL = '.kenforma-controlled-cache'

#: Where a scratch mirror goes when no controlled root is configured.
#: Only reached on a pull that is about to be refused for that very
#: reason, and removed before the refusal is raised.
_PROBE_PREFIX = 'kenforma-probe-'

#: Directory and file names kenforma itself creates under a cache root.
_LAYOUT_NAMES = frozenset({'repos', 'parts', _INDEX_NAME, CONTROLLED_CACHE_SENTINEL})


def _truthy(value: Optional[str]) -> bool:
    """Environment-variable truth: set and not an explicit falsehood."""
    if value is None:
        return False
    return value.strip().lower() not in ('', '0', 'false', 'no', 'off')


def running_in_ci() -> bool:
    """True when this looks like a CI runner rather than a workstation."""
    return _truthy(os.environ.get(CI_ENV))


def cache_root() -> Path:
    """The uncontrolled cache root, honouring ``KENFORMA_CACHE_DIR``."""
    override = os.environ.get(CACHE_DIR_ENV)
    if override:
        return Path(override).expanduser()
    return Path.home() / '.kenforma' / 'cache'


def _canonical(path) -> str:
    """``normcase(realpath(...))`` so HOME / ancestor / drive-root
    checks cannot be bypassed by a symlinked parent or a Windows
    case variant.
    """
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def _is_filesystem_or_drive_root(path) -> bool:
    """True for ``/`` or a Windows drive root such as ``C:\\``."""
    canon = Path(_canonical(path))
    return canon.parent == canon


def is_controlled_layout_name(name: str) -> bool:
    """True for a cache entry kenforma itself creates under a root.

    ``repos/``, ``parts/``, ``index.json``, the sentinel, and
    ``kenforma-probe-*`` scratch directories. Anything else in the
    root is a stranger and purge must leave it alone.
    """
    return name in _LAYOUT_NAMES or name.startswith(_PROBE_PREFIX)


def write_controlled_cache_sentinel(root: Path) -> Path:
    """Write the marker that identifies a kenforma-managed controlled cache."""
    root.mkdir(parents=True, exist_ok=True)
    marker = root / CONTROLLED_CACHE_SENTINEL
    if not marker.is_file():
        marker.write_text('kenforma controlled cache\n', encoding='utf-8')
    return marker


def controlled_cache_has_sentinel(root: Path) -> bool:
    return (root / CONTROLLED_CACHE_SENTINEL).is_file()


def unrecognized_controlled_root_entries(root: Path) -> list:
    """Child names that are not kenforma cache layout."""
    if not root.is_dir():
        return []
    return sorted(
        child.name for child in root.iterdir()
        if not is_controlled_layout_name(child.name)
    )


def _is_kenforma_index(path: Path) -> bool:
    """True when ``path`` parses as a kenforma cache ``index.json``."""
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    parts = data.get('parts')
    repos = data.get('repos')
    if parts is not None and not isinstance(parts, dict):
        return False
    if repos is not None and not isinstance(repos, dict):
        return False
    return 'parts' in data or 'repos' in data


def is_empty_or_missing_controlled_root(root: Path) -> bool:
    return (not root.exists()) or (
        root.is_dir() and not any(root.iterdir())
    )


def is_pre_sentinel_kenforma_cache(root: Path) -> bool:
    """True for a layout-only root whose ``index.json`` is a kenforma index."""
    if not root.is_dir() or controlled_cache_has_sentinel(root):
        return False
    children = list(root.iterdir())
    if not children:
        return False
    if any(not is_controlled_layout_name(child.name) for child in children):
        return False
    return _is_kenforma_index(root / _INDEX_NAME)


def is_kenforma_managed_controlled_root(root: Path) -> bool:
    """True when this root is kenforma's to write or purge.

    A root is kenforma's only if one of these holds:

    * (a) it carries the sentinel;
    * (b) it is new or empty at the moment of the first write;
    * (c) it is a pre-sentinel kenforma cache: every child is a layout
      name and ``index.json`` parses as a kenforma index.
    """
    if controlled_cache_has_sentinel(root):
        return True
    if is_empty_or_missing_controlled_root(root):
        return True
    return is_pre_sentinel_kenforma_cache(root)


def unmanaged_controlled_root_write_message(root: Path) -> str:
    """Named sentence: write refused, listing unrecognized entries."""
    configured = os.environ.get(CONTROLLED_CACHE_DIR_ENV, str(root))
    strangers = unrecognized_controlled_root_entries(root)
    if strangers:
        shown = ', '.join(strangers)
    else:
        shown = ', '.join(sorted(
            child.name for child in root.iterdir()
        )) if root.is_dir() else str(root)
    return (
        f'{CONTROLLED_CACHE_DIR_ENV}={configured!r} at {root} is not a '
        f'kenforma-managed controlled cache (unrecognized entries: '
        f'{shown}). Refusing to write there. Nothing was written.'
    )


def adopt_kenforma_controlled_root(root: Path) -> Path:
    """Write the sentinel if this root is kenforma's; else refuse.

    Adopts a pre-sentinel kenforma cache (clause (c)) by writing the
    sentinel. A root that already has user files and no sentinel is
    not kenforma's: nothing is written.
    """
    if not is_kenforma_managed_controlled_root(root):
        raise CollabError(unmanaged_controlled_root_write_message(root))
    write_controlled_cache_sentinel(root)
    return root


def missing_controlled_sentinel_message(root: Path) -> str:
    """Named sentence: which path, why purge is refused, how to proceed."""
    marker = root / CONTROLLED_CACHE_SENTINEL
    configured = os.environ.get(CONTROLLED_CACHE_DIR_ENV, str(root))
    return (
        f'{CONTROLLED_CACHE_DIR_ENV}={configured!r} at {root} is not a '
        f'kenforma-managed controlled cache (missing the kenforma-written '
        f'sentinel {marker.name}). Refusing to purge {root}: nothing was '
        f'removed. Create {marker} to mark this directory as a kenforma '
        f'cache, or point {CONTROLLED_CACHE_DIR_ENV} at a kenforma cache.'
    )


def refuse_unsafe_controlled_root(configured: str) -> Path:
    """Return ``configured`` as a Path, or raise :class:`ControlledCacheRootError`.

    Refuses, with a named sentence and no deletion, a root that is
    empty after strip, relative, HOME or an ancestor of HOME, a
    filesystem or drive root, a symlink or junction, or otherwise not
    a safe place to write or purge.

    Symlink and junction refusal uses ``lstat`` on the raw configured
    path. HOME, ancestor, and filesystem-root checks use
    ``normcase(realpath)`` of both sides.
    """
    stripped = configured.strip()
    if not stripped:
        raise ControlledCacheRootError(configured, 'is empty after strip')
    path = Path(stripped).expanduser()
    if not path.is_absolute():
        raise ControlledCacheRootError(configured, 'is a relative path')
    if is_symlink_or_junction(path):
        raise ControlledCacheRootError(configured, 'is a symlink or junction')
    canon_root = _canonical(path)
    if _is_filesystem_or_drive_root(canon_root):
        raise ControlledCacheRootError(
            configured, 'is a filesystem or drive root',
        )
    canon_home = _canonical(Path.home())
    try:
        home_under = os.path.commonpath([canon_home, canon_root])
    except ValueError:
        home_under = None
    if home_under is not None and home_under == canon_root:
        if canon_root == canon_home:
            raise ControlledCacheRootError(configured, 'is HOME')
        raise ControlledCacheRootError(configured, 'is an ancestor of HOME')
    return path


def controlled_cache_root() -> Optional[Path]:
    """The controlled cache root, or None when none is configured.

    Raises
    ------
    ControlledCacheRootError
        The configured path is empty after strip, relative, HOME or an
        ancestor of HOME, a filesystem or drive root, a symlink or
        junction, or otherwise not a safe place to write or purge.
        Nothing is deleted.
    """
    configured = os.environ.get(CONTROLLED_CACHE_DIR_ENV)
    if not configured:
        return None
    return refuse_unsafe_controlled_root(configured)


def mirror_dir(url: str, *, root: Optional[Path] = None) -> Path:
    """The bare mirror directory for ``url``.

    Keyed by a hash of the URL rather than by the URL itself: a URL is
    not a filename, and two remotes that differ only in case or in a
    trailing slash must not collide. The hash is for naming, not
    security.
    """
    base = root or cache_root()
    key = hashlib.sha1(url.strip().rstrip('/').encode('utf-8')).hexdigest()
    return base / 'repos' / key


def existing_mirror(url: str) -> Optional[Path]:
    """The mirror already on disk for ``url``, in whichever root holds it.

    The controlled root is looked at first, so a repository that has
    been promoted is found there rather than at a stale ordinary path.
    ``None`` means first contact — which is the case that has to be
    probed, because nothing yet says where this remote's objects may
    live.
    """
    for root in (controlled_cache_root(), cache_root()):
        if root is None:
            continue
        candidate = mirror_dir(url, root=root)
        if (candidate / 'HEAD').exists():
            return candidate
    return None


def probe_dir() -> Path:
    """A fresh throwaway directory for first contact with a remote.

    Under the controlled root when one is configured, because that is
    the only location on this machine that has been cleared to hold
    controlled data and a probe does not yet know what it is fetching.

    With no controlled root, ``$KENFORMA_PROBE_DIR`` when one is
    named, and a system temporary directory otherwise. That case ends
    in a refusal — :func:`resolve_write_root` raises for anything
    controlled with no root configured — and the caller removes the
    probe before the refusal is raised, so the bytes are transient and
    never under ``$KENFORMA_CACHE_DIR``.

    **Measured, so it is not left to be imagined**
    (``docs/collab-probe-residual.md``): what transits is a real git
    mirror, and an ``ITAR CONTROLLED`` source is readable out of it with
    ``git cat-file`` for the duration of that one pull, on a machine
    that has not been cleared to hold one. Nothing is left behind — the
    caller of :func:`kenforma.collab._pull.pull_part` removes the probe
    in ``except BaseException`` (refusal) or ``else`` (success) — but
    unlinking is not erasing.

    ``$KENFORMA_PROBE_DIR`` is that note's recommendation, built:
    it does not remove the transit, it makes it **placeable**, so an
    operator with an encrypted or memory-backed scratch directory can
    say where first contact happens instead of inheriting whatever
    ``$TMPDIR`` points at. Whether the *default* transit is acceptable
    at all is still Andrew's to rule on; this knob is the answer to
    every ruling he might make, since a stricter one needs somewhere
    cleared to name.

    The order is deliberate: **a configured controlled root wins.** It
    is the location already cleared to hold controlled data, and where
    the objects would be installed anyway, so a hint must not move them
    somewhere less cleared.

    Raises
    ------
    CollabError
        ``$KENFORMA_PROBE_DIR`` is set and cannot be used. It is not
        quietly ignored: a setting that silently falls back to
        ``$TMPDIR`` is worse than no setting, because the operator
        believes they placed the transit and did not.

    The caller owns the directory and must remove it.
    """
    controlled = controlled_cache_root()
    if controlled is not None:
        adopt_kenforma_controlled_root(controlled)
        return Path(tempfile.mkdtemp(prefix=_PROBE_PREFIX, dir=controlled))

    named = os.environ.get(PROBE_DIR_ENV)
    if named and named.strip():
        root = Path(named).expanduser()
        try:
            root.mkdir(parents=True, exist_ok=True)
            return Path(tempfile.mkdtemp(prefix=_PROBE_PREFIX, dir=root))
        except OSError as e:
            raise CollabError(
                f'{PROBE_DIR_ENV} is set to {named!r}, and a scratch '
                f'directory cannot be made there ({type(e).__name__}: '
                f'{e}). Point it somewhere writable or unset it — it is '
                f'not ignored, because a setting that silently falls '
                f'back would place controlled bytes somewhere you did '
                f'not choose.'
            ) from e

    return Path(tempfile.mkdtemp(prefix=_PROBE_PREFIX))


def remove_tree(path: Path) -> None:
    """Remove a probe or other throwaway tree that may hold git objects.

    First contact writes a real mirror into the probe — loose objects
    and pack files, both of them read-only, both of them able to answer
    ``git cat-file`` for a controlled blob. A plain ``shutil.rmtree``
    leaves those files behind on Windows. This is the cleanup the
    caller of :func:`probe_dir` must use. Force-writable retry applies
    only to git object paths; a symlink is refused. Raises if the
    path still lexists afterwards.
    """
    _rmtree(path)
    if os.path.lexists(path):
        raise OSError(f'{path}: still on disk')


# ── The repository classification registry ────────────────────────────────────
#
# What a remote has been found to serve, so a second pull from a known
# controlled repository goes straight to the controlled root instead of
# probing again. It lives in the *ordinary* index for one reason: it has
# to be readable when no controlled root is configured, which is exactly
# when the refusal has to fire. What it holds is a URL and a level —
# metadata the ordinary index already records per part — and never any
# part of a controlled file.

def repo_classification(url: str):
    """What this remote is known to serve, or None if it is unknown.

    An unreadable or absent index reads as unknown, which costs a probe
    and is the fail-safe direction: the probe is what decides where the
    objects land.
    """
    from kenforma.runner import Classification

    recorded = (read_index().get('repos') or {}).get(url)
    if not recorded:
        return None
    try:
        return Classification(recorded)
    except ValueError:
        # A level this version does not know is treated as controlled,
        # the same way `is_controlled` does.
        return Classification.CLASSIFIED


def record_repo_classification(url: str, classification) -> None:
    """Record what a remote serves. Escalates only, never downgrades.

    A repository that has once served a controlled part stays a
    controlled repository even if the next pull from it is an
    uncontrolled file: its mirror holds both, and Andrew's rule is that
    a mixed repository is controlled as a whole.
    """
    from kenforma.runner import most_restrictive

    level = most_restrictive(classification, repo_classification(url))
    index = read_index()
    index.setdefault('repos', {})[url] = level.value
    write_index(index)


def part_cache_path(commit: str, path: str, *, root: Path) -> Path:
    """Where the source extracted at ``commit`` for ``path`` is written."""
    return root / 'parts' / commit / path


def is_controlled(classification) -> bool:
    """True for anything that is not UNCONTROLLED.

    An unrecognised value counts as controlled. A gate treats what it
    does not understand as the thing it must protect. The hosted-model
    gate that used to share this rule was removed before the public
    release (2026-09-26).
    """
    from kenforma.runner import Classification
    return classification is not Classification.UNCONTROLLED


def resolve_write_root(classification, *, part_description: str) -> Path:
    """The cache root a part with this classification may be written to.

    Raises
    ------
    ControlledPullRefusedError
        Controlled, and this is CI without the override.
    ControlledCacheUnconfiguredError
        Controlled, and no controlled cache location is configured.
    """
    if not is_controlled(classification):
        return cache_root()

    value = getattr(classification, 'value', classification)

    if running_in_ci() and not _truthy(
        os.environ.get(ALLOW_CONTROLLED_IN_CI_ENV)
    ):
        raise ControlledPullRefusedError(
            f'Refusing to pull {part_description}: it is {value}, and '
            f'{CI_ENV} is set. A CI runner is not cleared to hold '
            f'controlled parts by default. If this runner is, set '
            f'{ALLOW_CONTROLLED_IN_CI_ENV}=1 on the runner itself — not '
            f'in the repository, and not in the workflow file.'
        )

    root = controlled_cache_root()
    if root is None:
        raise ControlledCacheUnconfiguredError(
            f'Refusing to pull {part_description}: it is {value}, and no '
            f'controlled cache location is configured. Set '
            f'{CONTROLLED_CACHE_DIR_ENV} to a location cleared to hold '
            f'controlled parts. There is deliberately no default: '
            f'guessing one would write controlled data somewhere it does '
            f'not belong, and do it quietly.'
        )
    adopt_kenforma_controlled_root(root)
    return root


# ── The index ─────────────────────────────────────────────────────────────────

def index_path(root: Optional[Path] = None) -> Path:
    return (root or cache_root()) / _INDEX_NAME


def read_index(root: Optional[Path] = None) -> dict:
    """The cache index, or an empty one.

    A corrupt index is not fatal: it is a convenience record, and the
    mirrors and extracted parts on disk are the real state.
    """
    path = index_path(root)
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def write_index(index: dict, root: Optional[Path] = None) -> None:
    path = index_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    target = root or cache_root()
    try:
        controlled = controlled_cache_root()
    except ControlledCacheRootError:
        controlled = None
    if (controlled is not None
            and _canonical(target) == _canonical(controlled)
            and is_kenforma_managed_controlled_root(controlled)):
        write_controlled_cache_sentinel(controlled)
    path.write_text(
        json.dumps(index, indent=2, sort_keys=True) + '\n', encoding='utf-8',
    )
