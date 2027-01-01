"""
On-disk B-rep reload cache.

A second evaluate of the same geometry used to walk the feature tree
again. This module stores the finished solid next to a JSON sidecar of
named-face fingerprints, keyed by the in-memory reuse key plus the
runtime that built it.

Store
-----
``${XDG_CACHE_HOME:-~/.cache}/kenforma/brep/<k[:2]>/<k>.kbc`` plus
``<k>.json``. The default is outside the repository. ``KENFORMA_BREP_CACHE_DIR``
overrides the root. ``KENFORMA_LOCAL_CACHE=1`` writes
``<part-dir>/.kenforma-cache/brep/`` next to the source file; that
directory is gitignored and is never the default.

The payload is ``BinTools.Write`` with triangles off. The file packs
the evaluate solid plus each ``_imported_shapes`` slot (the
step_tessellate overlay); a hit restores both and returns
``[current_solid]``, not one shape per solid, so a non-solid import
stays. Writes use a ``*.tmp.<pid>.<tid>.<uuid>`` name then
``os.replace``. A body that fails ``BRepCheck``, or whose booleans
emitted warnings, is not stored. A write that raises logs
``logging.warning`` once and still returns the built solid. The JSON
sidecar is a corruption guard (``kbc_sha256``, bound-face fingerprints
plus ``n_faces``), not a geometry check; correctness comes from the
key. ``clear_cache`` / ``prune_cache`` follow #3347: they refuse HOME
and its ancestors (``normcase(realpath)``), a filesystem root, and a
symlinked root (``lstat``); they delete only ``<2hex>/<64hex>.kbc|.json``
and ``rmdir`` only the 2-hex dirs.

Per-feature checkpoints
-----------------------
The same store also holds the unposed accumulator after each solid
feature, keyed by a hash of that feature and everything upstream
(:func:`disk_checkpoint_key`). Editing feature *N* therefore misses
from *N* onward and reuses every earlier prefix. ``KENFORMA_FEATURE_CHECKPOINTS=0``
turns checkpoints off and leaves the whole-part entry alone. This is
not a second cache.

The last active solid is not stored: that shape is the whole-part
entry. A checkpoint sidecar does **not** bind named faces — that
walk is whole-part and would make a cold build O(N²) in feature
count (KR-A B3). It also does not run ``BRepCheck_Analyzer``:
validating the growing solid after every feature is O(faces)
per prefix (the 1.9× compressor cold-build tax on a loaded
host). The guard is ``n_faces`` plus ``kbc_sha256``;
``store_evaluated`` still binds faces and BRepChecks once for
the finished solid.
``store_checkpoint`` queues the prefix (shape handles + sidecar
fields) and does **not** BinTools-write during a cold evaluate.
``load_latest_checkpoint`` flushes that queue before it probes,
so the first edit after a cold build still resumes. Process
exit also flushes (``atexit``), so a one-shot CLI evaluate
persists prefixes for the next process. Prefix I/O on the
cold apply path was the leftover 1.46× compressor tax under
``-n 8`` (hw-full 38491604201).
``load_latest_checkpoint`` probes only active indices at or
before the last live feature, so a rollback bar or a suppressed
source cannot restore a solid the user turned off.
``prefix_reuse_key`` is ``None`` for a prefix past the bar (the bar
parks on the last included feature). Skip warnings are not stored;
``evaluate`` re-emits the current skip set and then extends the
prefix's apply warnings. The default LRU cap is
:data:`DEFAULT_LIMIT_BYTES` (1 GB), override
``KENFORMA_BREP_CACHE_BYTES``.

Key
---
``sha256(brep_reuse_key ‖ kenforma version+git sha ‖ source identity ‖
OCC.VERSION ‖ GEOMETRY_HASH_VERSION ‖ CACHE_FORMAT_VERSION)``. The
source identity is a once-per-process content digest of
``kenforma/**/*.py``, or ``git status --porcelain`` dirtiness when the
tree cannot be hashed. The cache stays off when neither is available,
so an uncommitted evaluator edit or a git-less install cannot serve a
solid built by older code. Rollback, suppression and live STEP digests
already sit in ``brep_reuse_key``. A missing key (repeated names,
unreadable STEP, a hash that raised, a controlled part) is a skip, not
a guess.

ITAR / CLASSIFIED
-----------------
A controlled part is never read from or written to this cache. The
files are unencrypted BinTools solids in the ordinary user cache;
``kenforma pull --purge-controlled`` does not know this directory.
Classification is the same check STEP export uses.

Audit of inputs outside ``part_geometry_hash``
----------------------------------------------
* ``import_step`` — the node's ``content_hash`` is in the feature
  digest. ``brep_reuse_key`` also re-hashes the file on disk. An
  unreadable path makes the key ``None`` and this cache stays off.
* Imported meshes — kenforma has no mesh-import feature. A node whose
  kind or path looks like one (``.stl``, ``.obj``, ``.msh``,
  ``import_mesh``) is treated as uncacheable so a later importer cannot
  silently reuse a solid.
* Environment — no env var is an input to the hasher or the
  evaluator's solid. ``OCC.VERSION`` and the kenforma identity go in
  the disk key. ``KENFORMA_NO_CACHE=1`` disables the cache entirely.

pytest sets ``PYTEST_CURRENT_TEST``. Unless a test also sets
``KENFORMA_BREP_CACHE_DIR``, the cache stays off so the suite does not
write into the user cache or change identity checks that expect a
fresh evaluate.
"""

from __future__ import annotations

import atexit
import hashlib
import json
import logging
import os
import re
import stat
import subprocess
import sys
import threading
import uuid
from pathlib import Path
from typing import Optional

_LOG = logging.getLogger(__name__)

#: Bump when the sidecar schema or the BinTools flags change.
#: 3: checkpoint snapshot also packs ``FeatureEvaluator._surface_bodies``.
#: 4: ``_surface_bodies`` keys are face stems (``Wall.occ_2``), not
#: only the bare feature name.
#: 5: the whole-part entry packs ``_surface_bodies`` too, so a warm hit
#:    no longer returns an empty surface-body map.
CACHE_FORMAT_VERSION = 5

#: Layout-only names under the cache root: ``<2hex>/<64hex>.kbc|.json``.
_HEX2 = re.compile(r'^[0-9a-f]{2}$')
_HEX64_KBC = re.compile(r'^[0-9a-f]{64}\.kbc$')
_HEX64_JSON = re.compile(r'^[0-9a-f]{64}\.json$')
_TMP_MARK = '.tmp.'

#: Default LRU cap. Override with ``KENFORMA_BREP_CACHE_BYTES``.
DEFAULT_LIMIT_BYTES = 1_000_000_000

NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
CACHE_DIR_ENV = 'KENFORMA_BREP_CACHE_DIR'
CACHE_BYTES_ENV = 'KENFORMA_BREP_CACHE_BYTES'
LOCAL_CACHE_ENV = 'KENFORMA_LOCAL_CACHE'
CHECKPOINTS_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'

#: Kinds that never write a checkpoint (no accumulator change).
_CHECKPOINT_SKIP_KINDS = frozenset({
    'sketch',
    'wrapped_section',
    'helix',
    'polyline_path',
    'sketch_3d',
    'plane',
    'datum',
    'datum_plane',
    'axis',
    'point',
})

#: Directory name next to a ``.kenforma`` when local cache is opted in.
LOCAL_CACHE_DIRNAME = '.kenforma-cache'

_BOOLEAN_WARNING_MARK = 'BRepAlgoAPI'
_BOOLEAN_WARNING_TEXT = 'reported warnings'

_MESH_KINDS = frozenset({'import_mesh', 'import_stl', 'import_obj'})
_MESH_SUFFIXES = frozenset({'.stl', '.obj', '.msh', '.ply', '.off'})

_lock = threading.Lock()
_hits = 0
_misses = 0
_stores = 0
_checkpoint_hits = 0
_checkpoint_stores = 0
_checkpoint_resume_through: Optional[int] = None
_identity: Optional[str] = None
_UNSET = object()
_source_identity = _UNSET
_write_failure_logged = False
_cached_bytes: Optional[int] = None
_pending_lock = threading.Lock()
_pending_checkpoints: list = []
_exit_flush_registered = False


def hits() -> int:
    """Disk-cache hits since :func:`reset_stats`."""
    return _hits


def misses() -> int:
    """Disk-cache misses since :func:`reset_stats`."""
    return _misses


def stores() -> int:
    """Successful disk writes since :func:`reset_stats`."""
    return _stores


def checkpoint_hits() -> int:
    """Prefix-checkpoint resumes since :func:`reset_stats`."""
    return _checkpoint_hits


def checkpoint_stores() -> int:
    """Successful prefix-checkpoint queues/writes since :func:`reset_stats`."""
    return _checkpoint_stores


def pending_checkpoints() -> int:
    """Prefix jobs queued and not yet flushed to disk."""
    with _pending_lock:
        return len(_pending_checkpoints)


def last_checkpoint_resume() -> Optional[int]:
    """``through`` index of the last resume, or None."""
    return _checkpoint_resume_through


def reset_stats() -> None:
    """Zero the process counters. Does not delete files."""
    global _hits, _misses, _stores, _write_failure_logged, _cached_bytes
    global _checkpoint_hits, _checkpoint_stores, _checkpoint_resume_through
    with _lock:
        _hits = 0
        _misses = 0
        _stores = 0
        _checkpoint_hits = 0
        _checkpoint_stores = 0
        _checkpoint_resume_through = None
        _write_failure_logged = False
        _cached_bytes = None


def _truthy(value: Optional[str]) -> bool:
    if value is None:
        return False
    return value.strip().lower() not in ('', '0', 'false', 'no', 'off')


def cache_enabled() -> bool:
    """False when the cache must not read or write."""
    if _truthy(os.environ.get(NO_CACHE_ENV)):
        return False
    if os.environ.get('PYTEST_CURRENT_TEST') and not os.environ.get(CACHE_DIR_ENV):
        return False
    if source_identity() is None:
        return False
    return True


def checkpoints_enabled() -> bool:
    """False when per-feature checkpoints must not read or write.

    Follows :func:`cache_enabled`. ``KENFORMA_FEATURE_CHECKPOINTS=0``
    turns only checkpoints off; the whole-part entry still works.
    """
    if not cache_enabled():
        return False
    raw = os.environ.get(CHECKPOINTS_ENV)
    if raw is None:
        return True
    return _truthy(raw)


def default_cache_root() -> Path:
    """``${XDG_CACHE_HOME:-~/.cache}/kenforma/brep`` (Unix)."""
    xdg = (os.environ.get('XDG_CACHE_HOME') or '').strip()
    base = Path(xdg) if xdg else Path.home() / '.cache'
    return base / 'kenforma' / 'brep'


def cache_root(part=None) -> Path:
    """Directory that holds ``<k[:2]>/<k>.kbc`` files.

    ``KENFORMA_BREP_CACHE_DIR`` wins. ``KENFORMA_LOCAL_CACHE=1`` with a
    part that has ``_source_path`` uses ``.kenforma-cache/brep`` next to
    that file. Otherwise the XDG root.
    """
    override = (os.environ.get(CACHE_DIR_ENV) or '').strip()
    if override:
        return Path(override).expanduser()
    if _truthy(os.environ.get(LOCAL_CACHE_ENV)) and part is not None:
        source = getattr(part, '_source_path', None)
        if source:
            return Path(source).resolve().parent / LOCAL_CACHE_DIRNAME / 'brep'
    return default_cache_root()


def cache_limit_bytes() -> int:
    """LRU cap in bytes. Default 1 GB. ``0`` means no cap."""
    raw = (os.environ.get(CACHE_BYTES_ENV) or '').strip()
    if not raw:
        return DEFAULT_LIMIT_BYTES
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_LIMIT_BYTES
    return max(0, value)


def _canonical(path) -> str:
    """``normcase(realpath(...))`` so HOME / ancestor / drive-root
    checks cannot be bypassed by a symlinked parent or a case variant.
    """
    return os.path.normcase(os.path.realpath(os.fspath(path)))


def _is_symlink_or_junction(path) -> bool:
    """True for a symlink, or a junction when ``os.path.isjunction`` exists."""
    raw = os.fspath(path)
    if os.path.islink(raw):
        return True
    check = getattr(os.path, 'isjunction', None)
    return bool(check is not None and check(raw))


def _is_filesystem_or_drive_root(path) -> bool:
    """True for ``/`` or a Windows drive root such as ``C:\\``."""
    canon = Path(_canonical(path))
    return canon.parent == canon


def _is_home_or_ancestor(path) -> bool:
    """True when ``path`` is HOME or an ancestor of HOME."""
    canon_root = _canonical(path)
    canon_home = _canonical(Path.home())
    try:
        home_under = os.path.commonpath([canon_home, canon_root])
    except ValueError:
        return False
    return home_under == canon_root


def cache_root_is_safe(root: Path) -> bool:
    """False for HOME, an ancestor of HOME, a filesystem root, or a symlink.

    ``clear_cache`` and ``prune_cache`` return 0 without walking when
    this is False. A child of HOME (the default XDG root) is allowed.
    """
    if _is_symlink_or_junction(root):
        return False
    if _is_filesystem_or_drive_root(root):
        return False
    if _is_home_or_ancestor(root):
        return False
    return True


def _git_checkout_root() -> Optional[Path]:
    """Git toplevel only when it owns this ``kenforma/`` package.

    An install sitting inside an unrelated checkout must not pick up
    that repository's HEAD or dirtiness.
    """
    pkg = Path(__file__).resolve().parent.parent
    try:
        ran = subprocess.run(
            ['git', 'rev-parse', '--show-toplevel'],
            capture_output=True, text=True, check=False,
            timeout=5, cwd=str(pkg),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if ran.returncode != 0:
        return None
    top = Path((ran.stdout or '').strip()).resolve()
    try:
        if (top / 'kenforma').resolve() != pkg.resolve():
            return None
    except OSError:
        return None
    return top


def _git_sha() -> str:
    """``git rev-parse HEAD`` from the kenforma checkout, or empty."""
    root = _git_checkout_root()
    if root is None:
        return ''
    try:
        ran = subprocess.run(
            ['git', 'rev-parse', 'HEAD'],
            capture_output=True, text=True, check=False,
            timeout=5, cwd=str(root),
        )
    except (OSError, subprocess.TimeoutExpired):
        return ''
    if ran.returncode != 0:
        return ''
    return (ran.stdout or '').strip()


def kenforma_identity() -> str:
    """``<version>+<git sha>``. Cached for the process."""
    global _identity
    if _identity is None:
        from kenforma import __version__
        _identity = f'{__version__}+{_git_sha()}'
    return _identity


def reset_identity() -> None:
    """Drop the cached identity so a test can change version or sha."""
    global _identity, _source_identity
    _identity = None
    _source_identity = _UNSET


def _package_py_digest() -> str:
    """Sha256 of ``kenforma/**/*.py`` relative paths and bytes, or empty."""
    try:
        import kenforma as pkg
        root = Path(pkg.__file__).resolve().parent
        files = sorted(
            path for path in root.rglob('*.py')
            if '__pycache__' not in path.parts
        )
        if not files:
            return ''
        hasher = hashlib.sha256()
        for path in files:
            hasher.update(path.relative_to(root).as_posix().encode('utf-8'))
            hasher.update(b'\0')
            hasher.update(path.read_bytes())
            hasher.update(b'\0')
        return hasher.hexdigest()
    except Exception:
        return ''


def _git_dirtiness() -> Optional[str]:
    """Hash of ``HEAD`` plus ``git status --porcelain``, or None."""
    root = _git_checkout_root()
    if root is None:
        return None
    try:
        ran = subprocess.run(
            ['git', 'status', '--porcelain'],
            capture_output=True, text=True, check=False,
            timeout=5, cwd=str(root),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if ran.returncode != 0:
        return None
    payload = f'{_git_sha()}\n{ran.stdout or ""}'
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def source_identity() -> Optional[str]:
    """Once-per-process tree digest, or None when the cache must stay off.

    Prefers a content hash of the installed ``kenforma/**/*.py``. When
    that tree cannot be read, falls back to git dirtiness. Neither
    available means uncommitted evaluator edits (or a git-less install)
    would reuse a solid built by older code, so the cache stays off.
    """
    global _source_identity
    if _source_identity is _UNSET:
        digest = _package_py_digest()
        if digest:
            _source_identity = f'py={digest}'
        else:
            dirty = _git_dirtiness()
            _source_identity = f'git={dirty}' if dirty is not None else None
    return _source_identity  # type: ignore[return-value]


def occ_version() -> str:
    """``OCC.VERSION``, or empty when pythonocc is missing."""
    try:
        import OCC
    except ImportError:
        return ''
    return str(getattr(OCC, 'VERSION', '') or getattr(OCC, '__version__', '') or '')


def _features(part):
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ()) or ()
    return features


def _controlled_classification(part):
    """``Classification.ITAR`` / ``CLASSIFIED``, or None.

    Same read STEP export uses: public ``classification``, then the
    backing ``_classification``.
    """
    from kenforma.runner import Classification

    classification = getattr(part, 'classification', None)
    if classification is None:
        classification = getattr(part, '_classification', None)
    if classification in (Classification.ITAR, Classification.CLASSIFIED):
        return classification
    return None


def cache_skip_reason(part, posed: bool = True) -> Optional[str]:
    """Why ``part`` must not be cached, or None.

    A missing :func:`brep_reuse_key` already covers repeated names, a
    hash that raised, and an ``import_step`` file that cannot be
    digested. This function names the extra cases: a controlled
    (ITAR / CLASSIFIED) part, and a mesh-like import that the hasher
    does not yet treat as content.
    """
    from kenforma.geometry.brep_cache import brep_reuse_key

    if _controlled_classification(part) is not None:
        return 'controlled classification is not cached'
    for feature in _features(part):
        kind = str(getattr(feature, 'kind', '') or '')
        if kind in _MESH_KINDS:
            return f'mesh import {kind!r} is outside the geometry hash'
        try:
            params = getattr(feature, 'params', None) or {}
            path = params.get('path')
        except Exception:
            continue
        if path and Path(str(path)).suffix.lower() in _MESH_SUFFIXES and kind != 'import_step':
            return f'mesh file {path!r} is outside the geometry hash'
    if brep_reuse_key(part, posed=posed) is None:
        return 'brep_reuse_key is None'
    return None


def disk_cache_key(part, posed: bool = True) -> Optional[str]:
    """Hex digest for the on-disk filename, or None if uncacheable."""
    from kenforma.geometry.brep_cache import brep_reuse_key
    from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION

    if cache_skip_reason(part, posed=posed) is not None:
        return None
    source = source_identity()
    if source is None:
        return None
    reuse = brep_reuse_key(part, posed=posed)
    if reuse is None:
        return None
    payload = '\0'.join((
        reuse,
        kenforma_identity(),
        source,
        occ_version(),
        str(GEOMETRY_HASH_VERSION),
        str(CACHE_FORMAT_VERSION),
    ))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def checkpoint_skip_reason(part, through: int, *, prefix_hash: Optional[str] = None
                           ) -> Optional[str]:
    """Why prefix ``through`` must not be cached, or None."""
    from kenforma.geometry.brep_cache import prefix_reuse_key

    if _controlled_classification(part) is not None:
        return 'controlled classification is not cached'
    features = list(_features(part))[: through + 1]
    for feature in features:
        kind = str(getattr(feature, 'kind', '') or '')
        if kind in _MESH_KINDS:
            return f'mesh import {kind!r} is outside the geometry hash'
        try:
            params = getattr(feature, 'params', None) or {}
            path = params.get('path')
        except Exception:
            continue
        if path and Path(str(path)).suffix.lower() in _MESH_SUFFIXES and kind != 'import_step':
            return f'mesh file {path!r} is outside the geometry hash'
    if prefix_reuse_key(part, through, prefix_hash=prefix_hash) is None:
        return 'prefix_reuse_key is None'
    return None


def disk_checkpoint_key(part, through: int, *, prefix_hash: Optional[str] = None
                        ) -> Optional[str]:
    """Hex digest for the prefix-checkpoint filename, or None."""
    from kenforma.geometry.brep_cache import prefix_reuse_key
    from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION

    if not checkpoints_enabled():
        return None
    if checkpoint_skip_reason(part, through, prefix_hash=prefix_hash) is not None:
        return None
    source = source_identity()
    if source is None:
        return None
    reuse = prefix_reuse_key(part, through, prefix_hash=prefix_hash)
    if reuse is None:
        return None
    payload = '\0'.join((
        reuse,
        kenforma_identity(),
        source,
        occ_version(),
        str(GEOMETRY_HASH_VERSION),
        str(CACHE_FORMAT_VERSION),
        f'checkpoint|{through}',
    ))
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def entry_paths(key: str, part=None) -> tuple[Path, Path]:
    """``(kbc, json)`` for ``key`` under :func:`cache_root`."""
    root = cache_root(part)
    folder = root / key[:2]
    return folder / f'{key}.kbc', folder / f'{key}.json'


_STATS_FILENAME = 'stats.json'
_STAT_KEYS = ('hits', 'misses', 'stores', 'checkpoint_hits', 'checkpoint_stores')


def _read_persisted_stats(root: Path) -> dict[str, int]:
    """Read cumulative cross-process stats from ``<root>/stats.json``."""
    out = {k: 0 for k in _STAT_KEYS}
    stats_path = root / _STATS_FILENAME
    try:
        raw = json.loads(stats_path.read_text(encoding='utf-8'))
        if isinstance(raw, dict):
            for k in _STAT_KEYS:
                val = raw.get(k, 0)
                if isinstance(val, int) and val >= 0:
                    out[k] = val
    except Exception:
        pass
    return out


def _bump_persisted_stat(key: str, root: Optional[Path] = None) -> None:
    """Atomically increment one counter in ``<root>/stats.json`` (best-effort)."""
    if not cache_enabled():
        return
    try:
        target_root = root or cache_root()
        if not cache_root_is_safe(target_root):
            return
        target_root.mkdir(parents=True, exist_ok=True)
        data = _read_persisted_stats(target_root)
        data[key] = data.get(key, 0) + 1
        tmp = target_root / (
            f'{_STATS_FILENAME}{_TMP_MARK}{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex[:8]}'
        )
        tmp.write_text(json.dumps(data, sort_keys=True), encoding='utf-8')
        os.replace(tmp, target_root / _STATS_FILENAME)
    except Exception:
        pass


def _record_hit() -> None:
    global _hits
    with _lock:
        _hits += 1
        _bump_persisted_stat('hits')


def _record_miss() -> None:
    global _misses
    with _lock:
        _misses += 1
        _bump_persisted_stat('misses')


def _record_store() -> None:
    global _stores
    with _lock:
        _stores += 1
        _bump_persisted_stat('stores')


def _record_checkpoint_hit(through: int) -> None:
    global _checkpoint_hits, _checkpoint_resume_through
    with _lock:
        _checkpoint_hits += 1
        _checkpoint_resume_through = through
        _bump_persisted_stat('checkpoint_hits')


def _record_checkpoint_store() -> None:
    global _checkpoint_stores
    with _lock:
        _checkpoint_stores += 1
        _bump_persisted_stat('checkpoint_stores')


def _indexed_faces(shape):
    """``TopTools_IndexedMapOfShape`` of faces, ``MapShapes`` order."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    faces = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_FACE, faces)
    return faces


def _face_at(indexed, index: int):
    from OCC.Core.TopoDS import topods
    return topods.Face(indexed.FindKey(index))


def face_fingerprint(occ_face) -> dict:
    """``type``, ``area``, rounded ``centroid`` — the sidecar record."""
    from kenforma.geometry.step_import import face_sort_key, surface_kind_name

    kind = surface_kind_name(occ_face)
    area, cx, cy, cz = face_sort_key(occ_face)
    return {
        'type': kind,
        'area': round(float(area), 6),
        'centroid': [
            round(float(cx), 4),
            round(float(cy), 4),
            round(float(cz), 4),
        ],
    }


def _fingerprints_match(stored: dict, occ_face) -> bool:
    got = face_fingerprint(occ_face)
    if got['type'] != stored.get('type'):
        return False
    if got['area'] != stored.get('area'):
        return False
    return list(got['centroid']) == list(stored.get('centroid') or ())


def _sidecar_faces(compound, part) -> list[dict]:
    """Name → index rows with fingerprints, or empty on bind failure."""
    from kenforma.export.step import _bind_active_faces

    indexed = _indexed_faces(compound)
    extent = int(indexed.Size())
    try:
        bindings = _bind_active_faces(compound, part)
    except Exception:
        return []
    rows = []
    for name in sorted(bindings):
        occ_faces = bindings[name]
        if not occ_faces:
            continue
        face = occ_faces[0]
        try:
            index = int(indexed.FindIndex(face))
        except Exception:
            continue
        if index < 1 or index > extent:
            continue
        row = {'name': name, 'index': index}
        row.update(face_fingerprint(face))
        rows.append(row)
    return rows


def _faces_sha256(rows: list) -> str:
    """Deterministic SHA-256 digest of sidecar ``faces`` rows."""
    blob = json.dumps(rows, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()


def verify_sidecar(
    compound,
    sidecar: dict,
    part=None,
    *,
    brep_bytes: Optional[bytes] = None,
) -> bool:
    """True when the stored integrity check still matches ``compound``.

    When ``brep_bytes`` is supplied and the sidecar carries ``brep_sha256``,
    verifies the SHA-256 of ``brep_bytes`` (and ``faces_sha256`` if present)
    plus ``format``, ``n_faces``, and index bounds — skipping the slow
    per-face ``face_sort_key`` / ``BRepGProp`` loop. Falls back to
    ``_fingerprints_match`` when ``brep_bytes`` or ``brep_sha256`` is absent.
    """
    if int(sidecar.get('format', -1)) != CACHE_FORMAT_VERSION:
        return False
    rows = sidecar.get('faces')
    if not isinstance(rows, list):
        return False
    try:
        indexed = _indexed_faces(compound)
        extent = int(indexed.Size())
    except Exception:
        return False
    if sidecar.get('n_faces') not in (None, extent):
        return False
    expected_brep = sidecar.get('brep_sha256')
    if brep_bytes is not None and isinstance(expected_brep, str) and expected_brep:
        if hashlib.sha256(brep_bytes).hexdigest() != expected_brep:
            return False
        expected_faces = sidecar.get('faces_sha256')
        faces_intact = (
            not isinstance(expected_faces, str)
            or not expected_faces
            or _faces_sha256(rows) == expected_faces
        )
        if faces_intact:
            for row in rows:
                try:
                    index = int(row['index'])
                except (KeyError, TypeError, ValueError):
                    return False
                if index < 1 or index > extent:
                    return False
            return True
    for row in rows:
        try:
            index = int(row['index'])
        except (KeyError, TypeError, ValueError):
            return False
        if index < 1 or index > extent:
            return False
        try:
            face = _face_at(indexed, index)
        except Exception:
            return False
        if not _fingerprints_match(row, face):
            return False
    return True


def _shape_missing(shape) -> bool:
    """True when there is no OCC shape to pack. No BRepCheck."""
    if shape is None:
        return True
    try:
        return bool(shape.IsNull())
    except Exception:
        return True


def _shape_invalid(shape) -> bool:
    if _shape_missing(shape):
        return True
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    try:
        return not bool(BRepCheck_Analyzer(shape).IsValid())
    except Exception:
        return True


def _has_boolean_warning(warnings) -> bool:
    for warning in warnings or ():
        text = str(warning)
        if _BOOLEAN_WARNING_MARK in text and _BOOLEAN_WARNING_TEXT in text:
            return True
    return False


def _has_apply_failure_warning(warnings) -> bool:
    """True when a feature warned-and-continued (not a skip line).

    ``FeatureEvaluator`` records those as
    ``Feature '{name}' (kind={kind}): {exc}``. A checkpoint through
    that index would skip the failed feature on resume.
    """
    for warning in warnings or ():
        text = str(warning)
        if ' skipped: ' in text:
            continue
        if " (kind=" in text and '): ' in text:
            return True
    return False


def _immediate_children(shape) -> list:
    """Immediate children of a compound, every type (not just solids)."""
    from OCC.Core.TopoDS import TopoDS_Iterator

    children = []
    iterator = TopoDS_Iterator(shape)
    while iterator.More():
        children.append(iterator.Value())
        iterator.Next()
    return children


def _pack_shapes(shapes) -> object:
    """Compound ``shapes`` in order so a hit can unpack the same list."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    packed = TopoDS_Compound()
    builder.MakeCompound(packed)
    for shape in shapes:
        if shape is not None:
            builder.Add(packed, shape)
    return packed


def _wrap_like_evaluate(current_solid):
    """The evaluate wrapper: a compound whose only child is ``current_solid``."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    if current_solid is not None:
        builder.Add(compound, current_solid)
    return compound


def _imported_slots(evaluator) -> list:
    """``_imported_shapes`` including consumed (``None``) slots."""
    return list(getattr(evaluator, '_imported_shapes', []) or [])


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open(mode='rb') as handle:
        for chunk in iter(lambda: handle.read(65536), b''):
            hasher.update(chunk)
    return hasher.hexdigest()


def _temp_beside(dest: Path) -> Path:
    """Unique sibling of ``dest``: ``<name>.tmp.<pid>.<tid>.<uuid>``."""
    token = f'{os.getpid()}.{threading.get_ident()}.{uuid.uuid4().hex}'
    return dest.with_name(dest.name + f'{_TMP_MARK}{token}')


def _bintools():
    """The pythonocc static wrapper. OCCT 8 renames it ``bintools``."""
    from OCC.Core import BinTools as mod
    tools = getattr(mod, 'bintools', None) or getattr(mod, 'BinTools', None)
    if tools is None:
        raise ImportError('OCC.Core.BinTools has neither bintools nor BinTools')
    return tools


def _bintools_write(shape, path: Path) -> None:
    """BinTools write, triangles off when the wrapper accepts the flag.

    pythonocc-core 8.0.1 (``%rename(bintools) BinTools``) has no
    four-argument file write. Triangles-off is
    ``Write(shape, file, False, False, CURRENT)``.
    """
    tools = _bintools()
    target = str(path)
    try:
        from OCC.Core.BinTools import BinTools_FormatVersion_CURRENT
        ok = tools.Write(
            shape, target, False, False, BinTools_FormatVersion_CURRENT,
        )
    except (TypeError, AttributeError, ImportError):
        try:
            ok = tools.Write(shape, target, False, False)
        except TypeError:
            ok = tools.Write(shape, target)
    if ok is False:
        raise OSError(f'BinTools.Write failed for {path}')


def _bintools_read(path: Path):
    from OCC.Core.TopoDS import TopoDS_Shape

    shape = TopoDS_Shape()
    ok = _bintools().Read(shape, str(path))
    if ok is False or shape.IsNull():
        raise OSError(f'BinTools.Read failed for {path}')
    return shape


_ACTIVE_WRITE_LOCK = threading.Lock()
_ACTIVE_TEMP_PATHS: set[Path] = set()
_ACTIVE_SHARDS: dict[Path, int] = {}
_ACTIVE_STEMS: dict[str, int] = {}


class _ActiveWriteGuard:
    """Protect active temp files, sidecar stems, and shard dirs from sibling sweeps."""

    def __init__(self, kbc: Path, tmp_kbc: Path, tmp_json: Path) -> None:
        self._shard = kbc.parent
        self._stem = kbc.stem
        self._tmps = (tmp_kbc, tmp_json)

    def __enter__(self) -> '_ActiveWriteGuard':
        with _ACTIVE_WRITE_LOCK:
            for p in self._tmps:
                _ACTIVE_TEMP_PATHS.add(p)
            _ACTIVE_SHARDS[self._shard] = _ACTIVE_SHARDS.get(self._shard, 0) + 1
            _ACTIVE_STEMS[self._stem] = _ACTIVE_STEMS.get(self._stem, 0) + 1
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        for tmp in self._tmps:
            try:
                tmp.unlink()
            except OSError:
                pass
        with _ACTIVE_WRITE_LOCK:
            for p in self._tmps:
                _ACTIVE_TEMP_PATHS.discard(p)
            rem_shard = _ACTIVE_SHARDS.get(self._shard, 0) - 1
            if rem_shard <= 0:
                _ACTIVE_SHARDS.pop(self._shard, None)
            else:
                _ACTIVE_SHARDS[self._shard] = rem_shard
            rem_stem = _ACTIVE_STEMS.get(self._stem, 0) - 1
            if rem_stem <= 0:
                _ACTIVE_STEMS.pop(self._stem, None)
            else:
                _ACTIVE_STEMS[self._stem] = rem_stem


def _atomic_replace(tmp: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            os.replace(tmp, dest)
            return
        except PermissionError:
            if dest.is_file():
                try:
                    tmp.unlink()
                except OSError:
                    pass
                return
            if attempt == 2:
                raise


def _touch(path: Path) -> None:
    try:
        os.utime(path, None)
    except OSError:
        pass


def _scan_shard_dirs(root: Path):
    """Yield 2-hex subdirs of ``root`` without following prefix symlinks."""
    if not root.is_dir() or _is_symlink_or_junction(root):
        return
    try:
        children = os.scandir(root)
    except OSError:
        return
    with children:
        for entry in children:
            if not _HEX2.match(entry.name):
                continue
            try:
                if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            yield Path(entry.path)


def _shard_files(shard: Path):
    """Regular files in a 2-hex dir; does not follow file or dir symlinks."""
    try:
        children = os.scandir(shard)
    except OSError:
        return
    with children:
        for entry in children:
            try:
                if entry.is_symlink() or not entry.is_file(follow_symlinks=False):
                    continue
            except OSError:
                continue
            yield Path(entry.path), entry.name


def _unlink_regular(path: Path) -> Optional[int]:
    """Unlink a regular file. Returns size freed, or None if the delete failed."""
    try:
        info = os.lstat(path)
        if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
            return None
        os.unlink(path)
        return int(info.st_size)
    except OSError:
        return None


def _freed_unlink(path: Path) -> int:
    """Bytes actually unlinked. A failed delete does not count as freed."""
    dropped = _unlink_regular(path)
    return 0 if dropped is None else dropped


def _is_layout_kbc(name: str) -> bool:
    return bool(_HEX64_KBC.match(name))


def _is_layout_json(name: str) -> bool:
    return bool(_HEX64_JSON.match(name))


def _is_tmp_name(name: str) -> bool:
    return _TMP_MARK in name


def _iter_entries(root: Path) -> list[tuple[Path, Path, int, float]]:
    """``(kbc, json, bytes, mtime)`` for every complete ``<2hex>/<64hex>`` pair."""
    found = []
    if not root.is_dir():
        return found
    for shard in _scan_shard_dirs(root):
        kbcs: dict[str, Path] = {}
        jsons: dict[str, Path] = {}
        for path, name in _shard_files(shard):
            if _is_layout_kbc(name):
                kbcs[name[:-4]] = path
            elif _is_layout_json(name):
                jsons[name[:-5]] = path
        for key, kbc in kbcs.items():
            sidecar = jsons.get(key)
            if sidecar is None:
                continue
            try:
                kbc_stat = os.lstat(kbc)
                side_stat = os.lstat(sidecar)
                size = int(kbc_stat.st_size) + int(side_stat.st_size)
                mtime = max(kbc_stat.st_mtime, side_stat.st_mtime)
            except OSError:
                continue
            found.append((kbc, sidecar, size, mtime))
    return found


def _sweep_junk(root: Path) -> int:
    """Delete leftover temps and orphan sidecars. Returns bytes actually unlinked."""
    with _ACTIVE_WRITE_LOCK:
        active_tmps = set(_ACTIVE_TEMP_PATHS)
        active_stems = set(_ACTIVE_STEMS)
    freed = 0
    for shard in _scan_shard_dirs(root):
        present_kbc: set[str] = set()
        orphans: list[Path] = []
        temps: list[Path] = []
        for path, name in _shard_files(shard):
            if _is_tmp_name(name):
                if path not in active_tmps:
                    temps.append(path)
                continue
            if _is_layout_kbc(name):
                present_kbc.add(name[:-4])
                continue
            if _is_layout_json(name):
                orphans.append(path)
        for path in temps:
            with _ACTIVE_WRITE_LOCK:
                if path in _ACTIVE_TEMP_PATHS:
                    continue
            freed += _freed_unlink(path)
        for path in orphans:
            stem = path.name[:-5]
            if stem not in present_kbc and stem not in active_stems:
                with _ACTIVE_WRITE_LOCK:
                    if stem in _ACTIVE_STEMS:
                        continue
                freed += _freed_unlink(path)
    return freed


def _rmdir_hex_shards(root: Path) -> None:
    """Remove empty 2-hex directories only."""
    with _ACTIVE_WRITE_LOCK:
        active_shards = set(_ACTIVE_SHARDS)
    for shard in _scan_shard_dirs(root):
        if shard in active_shards:
            continue
        try:
            shard.rmdir()
        except OSError:
            pass


def prune_cache(root: Optional[Path] = None, *, keep: Optional[Path] = None) -> int:
    """Drop oldest entries until ``root`` is under the cap. Returns bytes freed.

    Refuses HOME, an ancestor of HOME, a filesystem root, and a
    symlinked root. A failed unlink is not counted as freed space.
    Leftover ``*.tmp.*`` files and orphan sidecars are swept first.
    """
    root = root or cache_root()
    if not cache_root_is_safe(root):
        return 0
    freed = _sweep_junk(root)
    limit = cache_limit_bytes()
    if limit <= 0:
        _rmdir_hex_shards(root)
        return freed
    entries = _iter_entries(root)
    total = sum(item[2] for item in entries)
    if total <= limit:
        _rmdir_hex_shards(root)
        return freed
    entries.sort(key=lambda item: item[3])
    keep_resolved = None
    if keep is not None:
        try:
            keep_resolved = keep.resolve()
        except OSError:
            keep_resolved = None
    for kbc, sidecar, _size, _mtime in entries:
        if total <= limit:
            break
        if keep_resolved is not None:
            try:
                if kbc.resolve() == keep_resolved:
                    continue
            except OSError:
                pass
        for path in (kbc, sidecar):
            dropped = _freed_unlink(path)
            total -= dropped
            freed += dropped
    _rmdir_hex_shards(root)
    return freed


def _prune_if_over_cap(root: Path, *, keep: Path, added: int) -> None:
    """Glob the cache tree only when the running total exceeds the cap."""
    global _cached_bytes
    limit = cache_limit_bytes()
    if limit <= 0:
        return
    if _cached_bytes is None:
        _cached_bytes = sum(item[2] for item in _iter_entries(root))
    else:
        _cached_bytes += added
    if _cached_bytes > limit:
        prune_cache(root, keep=keep)
        _cached_bytes = sum(item[2] for item in _iter_entries(root))


def cache_stats(root: Optional[Path] = None) -> dict:
    """On-disk totals plus persistent cross-process hit/miss/store counts."""
    root = root or cache_root()
    entries = _iter_entries(root)
    persisted = _read_persisted_stats(root)
    return {
        'root': str(root),
        'entries': len(entries),
        'bytes': sum(item[2] for item in entries),
        'limit_bytes': cache_limit_bytes(),
        'hits': max(hits(), persisted['hits']),
        'misses': max(misses(), persisted['misses']),
        'stores': max(stores(), persisted['stores']),
        'checkpoint_hits': max(checkpoint_hits(), persisted['checkpoint_hits']),
        'checkpoint_stores': max(checkpoint_stores(), persisted['checkpoint_stores']),
        'enabled': cache_enabled(),
        'checkpoints': checkpoints_enabled(),
    }


def format_stats(stats: Optional[dict] = None) -> str:
    """Human lines for ``kenforma cache stats``."""
    stats = stats if stats is not None else cache_stats()
    limit = stats['limit_bytes']
    limit_text = 'none' if limit <= 0 else f'{limit:,} bytes'
    enabled = 'yes' if stats['enabled'] else 'no'
    checkpoints = 'yes' if stats.get('checkpoints', False) else 'no'
    return '\n'.join((
        f"root: {stats['root']}",
        f"enabled: {enabled}",
        f"checkpoints: {checkpoints}",
        f"entries: {stats['entries']}",
        f"bytes: {stats['bytes']:,}",
        f"limit: {limit_text}",
        f"hits: {stats['hits']}",
        f"misses: {stats['misses']}",
        f"stores: {stats['stores']}",
        f"checkpoint_hits: {stats.get('checkpoint_hits', 0)}",
        f"checkpoint_stores: {stats.get('checkpoint_stores', 0)}",
    ))


def clear_cache(root: Optional[Path] = None) -> int:
    """Delete every ``<2hex>/<64hex>.kbc|.json`` pair. Returns entries removed.

    Refuses HOME, an ancestor of HOME, a filesystem root, and a
    symlinked root. Does not follow a symlinked prefix dir. Leftover
    temps and orphan sidecars are swept. Only empty 2-hex dirs are
    removed.
    """
    root = root or cache_root()
    if not cache_root_is_safe(root):
        return 0
    drop_pending_checkpoints()
    _sweep_junk(root)
    entries = _iter_entries(root)
    removed = 0
    for kbc, sidecar, _size, _mtime in entries:
        kbc_ok = _unlink_regular(kbc) is not None or not os.path.lexists(kbc)
        side_ok = (
            _unlink_regular(sidecar) is not None
            or not os.path.lexists(sidecar)
        )
        if kbc_ok and side_ok:
            removed += 1
    _rmdir_hex_shards(root)
    _unlink_regular(root / _STATS_FILENAME)
    reset_stats()
    return removed


def _restore_imported(children: list, sidecar: dict) -> Optional[list]:
    """Rebuild ``_imported_shapes``, preserving consumed ``None`` slots."""
    try:
        n_imported = int(sidecar.get('n_imported', 0))
    except (TypeError, ValueError):
        return None
    if n_imported < 0:
        return None
    none_raw = sidecar.get('imported_none') or []
    if not isinstance(none_raw, list):
        return None
    try:
        none_slots = {int(index) for index in none_raw}
    except (TypeError, ValueError):
        return None
    if any(index < 0 or index >= n_imported for index in none_slots):
        return None
    n_present = n_imported - len(none_slots)
    if len(children) != 1 + n_present:
        return None
    present = children[1:]
    restored: list = []
    cursor = 0
    for index in range(n_imported):
        if index in none_slots:
            restored.append(None)
            continue
        restored.append(present[cursor])
        cursor += 1
    return restored


def load_evaluated(evaluator) -> Optional[tuple]:
    """Cached ``(compound, shapes)`` for this evaluate, or None.

    A hit restores the evaluate return value (the wrapper compound and
    ``[current_solid]``, not one shape per solid), ``evaluator.warnings``,
    ``evaluator._imported_shapes`` (the step_tessellate overlay,
    including consumed ``None`` slots), and ``evaluator._surface_bodies``
    (format 5; an entry without its surface rows is a miss). Sidecar
    fingerprints and
    ``kbc_sha256`` are a corruption guard. Any read, parse, hash, or
    fingerprint failure is a miss.
    """
    if not cache_enabled():
        return None
    part = getattr(evaluator, '_part', None)
    if part is None:
        return None
    if _controlled_classification(part) is not None:
        return None
    posed = bool(getattr(evaluator, '_posed', True))
    key = disk_cache_key(part, posed=posed)
    if key is None:
        _record_miss()
        return None
    kbc, sidecar_path = entry_paths(key, part)
    if not kbc.is_file() or not sidecar_path.is_file():
        _record_miss()
        return None
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding='utf-8'))
        brep_bytes = kbc.read_bytes()
        expected = sidecar.get('kbc_sha256')
        if expected and hashlib.sha256(brep_bytes).hexdigest() != expected:
            _record_miss()
            return None
        packed = _bintools_read(kbc)
        children = _immediate_children(packed)
        n_head = 1 + int(sidecar.get('n_imported', 0)) - len(
            sidecar.get('imported_none') or [])
        imported = _restore_imported(children[:n_head], sidecar)
        surfaces = _restore_surfaces(children[n_head:], sidecar)
        if imported is None or surfaces is None or not children:
            _record_miss()
            return None
        current_solid = children[0]
        compound = _wrap_like_evaluate(current_solid)
    except Exception:
        _record_miss()
        return None
    if not verify_sidecar(compound, sidecar, part, brep_bytes=brep_bytes):
        _record_miss()
        return None
    evaluator._warnings = list(sidecar.get('warnings') or [])
    evaluator._imported_shapes = imported
    evaluator._surface_bodies = surfaces
    _touch(kbc)
    _touch(sidecar_path)
    _record_hit()
    return compound, [current_solid]


def store_evaluated(evaluator, compound, shapes) -> bool:
    """Write the solid, imported overlay, and sidecar.

    False when the body must not be cached. The BinTools file packs
    ``current_solid`` plus each present imported shape so a hit can
    restore the overlay without splitting a compound into solids.
    """
    if not cache_enabled():
        return False
    part = getattr(evaluator, '_part', None)
    if part is None or compound is None:
        return False
    if _controlled_classification(part) is not None:
        return False
    posed = bool(getattr(evaluator, '_posed', True))
    warnings = list(getattr(evaluator, '_warnings', []) or [])
    if _has_boolean_warning(warnings):
        return False
    if not shapes or _shape_invalid(compound):
        return False
    compound_children = _immediate_children(compound)
    for shape in shapes:
        already_checked = any(
            getattr(child, 'IsSame', None) and child.IsSame(shape)
            for child in compound_children
        )
        if not already_checked and _shape_invalid(shape):
            return False
    imported = _imported_slots(evaluator)
    present = [shape for shape in imported if shape is not None]
    if any(_shape_invalid(shape) for shape in present):
        return False
    surfaces = _surface_items(evaluator)
    present_surfaces = [
        (name, shape) for name, shape in surfaces if shape is not None
    ]
    if any(_shape_missing(shape) for _name, shape in present_surfaces):
        return False
    key = disk_cache_key(part, posed=posed)
    if key is None:
        return False
    current_solid = shapes[0]
    try:
        from kenforma.geometry.brep_cache import copy_solid

        # Import-only evaluate reuses the overlay shape as current_solid.
        # Adding the same TopoDS twice can collapse the compound to one
        # child; copies keep the overlay unpackable.
        packed = _pack_shapes(
            [
                current_solid,
                *(copy_solid(shape) for shape in present),
                *(copy_solid(shape) for _name, shape in present_surfaces),
            ],
        )
        faces = _sidecar_faces(compound, part)
        kbc, sidecar_path = entry_paths(key, part)
        tmp_kbc = _temp_beside(kbc)
        tmp_json = _temp_beside(sidecar_path)
        added = 0
        with _ActiveWriteGuard(kbc, tmp_kbc, tmp_json):
            kbc.parent.mkdir(parents=True, exist_ok=True)
            _bintools_write(packed, tmp_kbc)
            kbc_digest = _sha256_file(tmp_kbc)
            payload = {
                'format': CACHE_FORMAT_VERSION,
                'n_faces': int(_indexed_faces(compound).Size()),
                'n_imported': len(imported),
                'imported_none': [
                    index for index, shape in enumerate(imported)
                    if shape is None
                ],
                'surfaces': [
                    {'name': str(name), 'none': shape is None}
                    for name, shape in surfaces
                ],
                'kbc_sha256': kbc_digest,
                'brep_sha256': kbc_digest,
                'faces_sha256': _faces_sha256(faces),
                'faces': faces,
                'warnings': warnings,
            }
            tmp_json.write_text(
                json.dumps(payload, indent=2, sort_keys=True) + '\n',
                encoding='utf-8',
            )
            _atomic_replace(tmp_json, sidecar_path)
            _atomic_replace(tmp_kbc, kbc)
            try:
                added = kbc.stat().st_size + sidecar_path.stat().st_size
            except OSError:
                added = 0
        root = cache_root(part)
        if cache_root_is_safe(root):
            _sweep_junk(root)
        _prune_if_over_cap(root, keep=kbc, added=added)
    except Exception as exc:
        _warn_write_failure(exc)
        return False
    _record_store()
    return True


def _encode_seed_key(key) -> list:
    if isinstance(key, int):
        return ['index', int(key)]
    if isinstance(key, tuple) and len(key) == 2 and key[0] == 'name':
        return ['name', str(key[1])]
    return ['repr', repr(key)]


def _decode_seed_key(row):
    if not isinstance(row, list) or len(row) != 2:
        return None
    kind, value = row
    if kind == 'index':
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    if kind == 'name':
        return ('name', str(value))
    return None


def _seed_key_sort(key):
    if isinstance(key, int):
        return (0, key, '')
    if isinstance(key, tuple):
        return (1, 0, str(key))
    return (2, 0, str(key))


def _seed_items(evaluator) -> list:
    """``(key, shape, additive)`` in stable order, including ``None`` shapes."""
    cache = getattr(evaluator, '_seed_shapes', None) or {}
    items = []
    for key in sorted(cache, key=_seed_key_sort):
        value = cache[key]
        if isinstance(value, tuple) and len(value) == 2:
            shape, additive = value
        else:
            shape, additive = value, True
        items.append((key, shape, bool(additive)))
    return items


def _surface_items(evaluator) -> list:
    """``(name, shape)`` in stable order, including ``None`` shapes."""
    cache = getattr(evaluator, '_surface_bodies', None) or {}
    items = []
    for name in sorted(cache, key=lambda n: str(n)):
        items.append((str(name), cache[name]))
    return items


_SKIP_WARNING_MARK = ' skipped: '


def _without_skip_warnings(warnings) -> list:
    """Apply-feature warnings only. Skip lines are re-emitted by evaluate."""
    return [
        warning for warning in (warnings or [])
        if _SKIP_WARNING_MARK not in str(warning)
    ]


def _rollback_index_of(part):
    from kenforma.geometry.brep_cache import _rollback_index_of as rollback_of
    return rollback_of(part)


def _active_solid_indices(part) -> list:
    """``occurrence_of`` indices for active solid features, tree order."""
    from kenforma.part.active import active_feature_nodes
    from kenforma.part.feature_names import occurrence_of

    indices = []
    for node in active_feature_nodes(part):
        kind = str(getattr(node, 'kind', '') or '')
        if kind in _CHECKPOINT_SKIP_KINDS:
            continue
        index = occurrence_of(part, node)
        if index is not None:
            indices.append(index)
    return indices


def _drop_checkpoint_entry(kbc: Path, sidecar_path: Path) -> None:
    for path in (kbc, sidecar_path):
        try:
            path.unlink()
        except OSError:
            pass


def drop_pending_checkpoints() -> int:
    """Forget queued prefix writes. Returns how many were dropped."""
    global _pending_checkpoints
    with _pending_lock:
        n = len(_pending_checkpoints)
        _pending_checkpoints = []
    return n


def _atexit_flush_pending() -> None:
    """Persist queued prefixes when the process exits.

    A one-shot evaluate (CLI run, a worker that builds once) never
    reaches a second ``evaluate`` / ``load_latest_checkpoint``.
    Without this flush those prefixes stay in memory and vanish.
    Errors are swallowed: atexit must not raise.
    """
    try:
        flush_pending_checkpoints()
    except Exception:
        pass


def _ensure_exit_flush() -> None:
    """Register :func:`flush_pending_checkpoints` for process exit once."""
    global _exit_flush_registered
    if _exit_flush_registered:
        return
    atexit.register(_atexit_flush_pending)
    _exit_flush_registered = True


def flush_pending_checkpoints() -> int:
    """Write every queued prefix to disk. Returns how many succeeded."""
    global _pending_checkpoints
    with _pending_lock:
        jobs = list(_pending_checkpoints)
        _pending_checkpoints = []
    written = 0
    for job in jobs:
        if _write_queued_checkpoint(job):
            written += 1
    return written


def _write_queued_checkpoint(job: dict) -> bool:
    """BinTools-write one job from :func:`store_checkpoint`."""
    try:
        from kenforma.geometry.brep_cache import copy_solid

        current_solid = job['current_solid']
        current_none = job['current_none']
        packed_shapes = []
        if not current_none:
            packed_shapes.append(current_solid)
        packed_shapes.extend(
            copy_solid(shape) for shape in job['present_imported']
        )
        packed_shapes.extend(
            copy_solid(shape) for _key, shape, _add in job['present_seeds']
        )
        packed_shapes.extend(
            copy_solid(shape) for _name, shape in job['present_surfaces']
        )
        packed = _pack_shapes(packed_shapes)
        if current_none:
            n_faces = 0
        else:
            n_faces = int(_indexed_faces(current_solid).Size())
        faces = []
        kbc = job['kbc']
        sidecar_path = job['sidecar']
        tmp_kbc = _temp_beside(kbc)
        tmp_json = _temp_beside(sidecar_path)
        added = 0
        with _ActiveWriteGuard(kbc, tmp_kbc, tmp_json):
            kbc.parent.mkdir(parents=True, exist_ok=True)
            _bintools_write(packed, tmp_kbc)
            kbc_digest = _sha256_file(tmp_kbc)
            payload = {
                'format': CACHE_FORMAT_VERSION,
                'role': 'checkpoint',
                'through': job['through'],
                'current_none': current_none,
                'n_faces': n_faces,
                'n_imported': len(job['imported']),
                'imported_none': [
                    index for index, shape in enumerate(job['imported'])
                    if shape is None
                ],
                'imported_consumed_by': {
                    str(index): str(name)
                    for index, name in job['consumed'].items()
                },
                'seeds': [
                    {
                        'key': _encode_seed_key(key),
                        'additive': additive,
                        'none': shape is None,
                    }
                    for key, shape, additive in job['seeds']
                ],
                'surfaces': [
                    {
                        'name': str(name),
                        'none': shape is None,
                    }
                    for name, shape in job['surfaces']
                ],
                'kbc_sha256': kbc_digest,
                'brep_sha256': kbc_digest,
                'faces_sha256': _faces_sha256(faces),
                'faces': faces,
                'warnings': job['warnings'],
            }
            tmp_json.write_text(
                json.dumps(payload, indent=2, sort_keys=True) + '\n',
                encoding='utf-8',
            )
            _atomic_replace(tmp_json, sidecar_path)
            _atomic_replace(tmp_kbc, kbc)
            try:
                added = kbc.stat().st_size + sidecar_path.stat().st_size
            except OSError:
                added = 0
        root = job['root']
        _prune_if_over_cap(root, keep=kbc, added=added)
    except Exception as exc:
        _warn_write_failure(exc)
        return False
    return True


def store_checkpoint(evaluator, current_solid, through: int,
                     *, prefix_hashes=None) -> bool:
    """Queue the unposed accumulator after feature ``through``.

    Same store as :func:`store_evaluated`: one ``.kbc`` + sidecar under
    :func:`disk_checkpoint_key`. Packs ``current_solid`` (unless None),
    present imported shapes, then present seed shapes, then present
    surface bodies (``_surface_bodies``). False when the prefix must
    not be cached. The last active solid is not stored — that shape
    is the whole-part entry. A prefix past the rollback bar is not
    stored. Named faces are not bound here, and the growing solid is
    not BRepChecked: both belong on the whole-part entry. The sidecar
    stores ``n_faces`` and the kbc digest only.

    The BinTools write is deferred until
    :func:`flush_pending_checkpoints` / :func:`load_latest_checkpoint`
    / process exit, so a cold evaluate is not charged for every
    prefix. A one-shot process still persists the queue.
    """
    if not checkpoints_enabled():
        return False
    part = getattr(evaluator, '_part', None)
    if part is None:
        return False
    if _controlled_classification(part) is not None:
        return False
    bar = _rollback_index_of(part)
    if bar is not None and through > bar:
        return False
    try:
        active = _active_solid_indices(part)
    except Exception:
        active = []
    if active and through not in active:
        return False
    if active and through == active[-1]:
        return False
    warnings = _without_skip_warnings(
        list(getattr(evaluator, '_warnings', []) or []),
    )
    if _has_boolean_warning(warnings) or _has_apply_failure_warning(warnings):
        return False
    if current_solid is not None and _shape_missing(current_solid):
        return False
    imported = _imported_slots(evaluator)
    present_imported = [shape for shape in imported if shape is not None]
    if any(_shape_missing(shape) for shape in present_imported):
        return False
    seeds = _seed_items(evaluator)
    present_seeds = [
        (key, shape, additive) for key, shape, additive in seeds
        if shape is not None
    ]
    if any(_shape_missing(shape) for _key, shape, _add in present_seeds):
        return False
    surfaces = _surface_items(evaluator)
    present_surfaces = [
        (name, shape) for name, shape in surfaces
        if shape is not None
    ]
    if any(_shape_missing(shape) for _name, shape in present_surfaces):
        return False
    if (
        current_solid is None
        and not present_imported
        and not present_seeds
        and not present_surfaces
    ):
        return False
    prefix_hash = None
    if prefix_hashes is not None and 0 <= through < len(prefix_hashes):
        prefix_hash = prefix_hashes[through]
    key = disk_checkpoint_key(part, through, prefix_hash=prefix_hash)
    if key is None:
        return False
    kbc, sidecar_path = entry_paths(key, part)
    consumed = getattr(evaluator, '_imported_consumed_by', {}) or {}
    job = {
        'through': through,
        'current_solid': current_solid,
        'current_none': current_solid is None,
        'imported': list(imported),
        'present_imported': list(present_imported),
        'seeds': list(seeds),
        'present_seeds': list(present_seeds),
        'surfaces': list(surfaces),
        'present_surfaces': list(present_surfaces),
        'consumed': dict(consumed),
        'warnings': list(warnings),
        'kbc': kbc,
        'sidecar': sidecar_path,
        'root': cache_root(part),
    }
    with _pending_lock:
        _pending_checkpoints.append(job)
    _ensure_exit_flush()
    _record_checkpoint_store()
    return True


def _restore_seeds(children: list, sidecar: dict) -> Optional[dict]:
    rows = sidecar.get('seeds') or []
    if not isinstance(rows, list):
        return None
    none_count = 0
    decoded = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        key = _decode_seed_key(row.get('key'))
        if key is None:
            return None
        none = bool(row.get('none'))
        additive = bool(row.get('additive', True))
        decoded.append((key, none, additive))
        if none:
            none_count += 1
    n_present = len(decoded) - none_count
    if len(children) != n_present:
        return None
    restored = {}
    cursor = 0
    for key, none, additive in decoded:
        if none:
            restored[key] = (None, additive)
            continue
        restored[key] = (children[cursor], additive)
        cursor += 1
    return restored


def _present_sidecar_rows(rows) -> Optional[int]:
    """How many packed shapes a seeds/surfaces sidecar list names."""
    if not isinstance(rows, list):
        return None
    present = 0
    for row in rows:
        if not isinstance(row, dict):
            return None
        if not bool(row.get('none')):
            present += 1
    return present


def _restore_surfaces(children: list, sidecar: dict) -> Optional[dict]:
    """Rebuild ``_surface_bodies`` from packed present shapes + sidecar names."""
    rows = sidecar.get('surfaces') or []
    if not isinstance(rows, list):
        return None
    none_count = 0
    decoded = []
    for row in rows:
        if not isinstance(row, dict):
            return None
        name = row.get('name')
        if not isinstance(name, str) or not name:
            return None
        none = bool(row.get('none'))
        decoded.append((name, none))
        if none:
            none_count += 1
    n_present = len(decoded) - none_count
    if len(children) != n_present:
        return None
    restored = {}
    cursor = 0
    for name, none in decoded:
        if none:
            continue
        restored[name] = children[cursor]
        cursor += 1
    return restored


def _restore_imported_prefix(children: list, sidecar: dict) -> Optional[list]:
    """Like :func:`_restore_imported`, but ``children`` is imports only."""
    dummy = [None, *children]
    # _restore_imported wants ``[current_solid, *present_imported]``
    # and checks ``len(children) == 1 + n_present``. A dummy head
    # makes the imported-only slice satisfy that contract.
    return _restore_imported(dummy, sidecar)


def load_checkpoint(evaluator, through: int, *, prefix_hash: Optional[str] = None):
    """Hit as ``(current_solid, warnings)`` after feature ``through``.

    ``current_solid`` may itself be None (import-only prefix). A hit
    restores ``_imported_shapes``, ``_imported_consumed_by``,
    ``_seed_shapes`` and ``_surface_bodies``. It does **not** assign
    ``evaluator._warnings``; the caller extends after it has appended
    this call's skip set. Missing files are not a counted miss — the
    caller probes prefixes from the tail. A corrupt entry is dropped
    so the next probe does not retry it.
    """
    if not checkpoints_enabled():
        return None
    part = getattr(evaluator, '_part', None)
    if part is None:
        return None
    if _controlled_classification(part) is not None:
        return None
    key = disk_checkpoint_key(part, through, prefix_hash=prefix_hash)
    if key is None:
        return None
    kbc, sidecar_path = entry_paths(key, part)
    if not kbc.is_file() or not sidecar_path.is_file():
        return None
    try:
        sidecar = json.loads(sidecar_path.read_text(encoding='utf-8'))
        try:
            fmt = int(sidecar.get('format', -1))
        except (TypeError, ValueError):
            return None
        if fmt != CACHE_FORMAT_VERSION:
            return None
        if sidecar.get('role') != 'checkpoint':
            return None
        if int(sidecar.get('through', -1)) != through:
            return None
        if _has_apply_failure_warning(
                _without_skip_warnings(sidecar.get('warnings') or [])):
            return None
        brep_bytes = kbc.read_bytes()
        expected = sidecar.get('kbc_sha256')
        if expected and hashlib.sha256(brep_bytes).hexdigest() != expected:
            _drop_checkpoint_entry(kbc, sidecar_path)
            return None
        packed = _bintools_read(kbc)
        children = _immediate_children(packed)
        current_none = bool(sidecar.get('current_none'))
        cursor = 0
        if current_none:
            current_solid = None
        else:
            if not children:
                return None
            current_solid = children[0]
            cursor = 1
        try:
            n_imported = int(sidecar.get('n_imported', 0))
        except (TypeError, ValueError):
            return None
        none_raw = sidecar.get('imported_none') or []
        if not isinstance(none_raw, list):
            return None
        none_slots = {int(index) for index in none_raw}
        n_present = n_imported - len(none_slots)
        if n_present < 0 or cursor + n_present > len(children):
            return None
        imported_children = children[cursor: cursor + n_present]
        imported = _restore_imported_prefix(imported_children, sidecar)
        if imported is None:
            return None
        cursor += n_present
        n_seed_present = _present_sidecar_rows(sidecar.get('seeds') or [])
        if n_seed_present is None or cursor + n_seed_present > len(children):
            return None
        seed_children = children[cursor: cursor + n_seed_present]
        seeds = _restore_seeds(seed_children, sidecar)
        if seeds is None:
            return None
        cursor += n_seed_present
        n_surf_present = _present_sidecar_rows(sidecar.get('surfaces') or [])
        if n_surf_present is None or cursor + n_surf_present != len(children):
            return None
        surface_children = children[cursor:]
        surfaces = _restore_surfaces(surface_children, sidecar)
        if surfaces is None:
            return None
        if not current_none:
            compound = _wrap_like_evaluate(current_solid)
            if not verify_sidecar(compound, sidecar, part, brep_bytes=brep_bytes):
                _drop_checkpoint_entry(kbc, sidecar_path)
                return None
        elif sidecar.get('n_faces') not in (None, 0):
            return None
    except Exception as exc:
        _LOG.debug(
            'checkpoint through=%s unreadable (%s); dropping', through, exc,
        )
        _drop_checkpoint_entry(kbc, sidecar_path)
        return None
    consumed_raw = sidecar.get('imported_consumed_by') or {}
    consumed = {}
    if isinstance(consumed_raw, dict):
        for key_text, name in consumed_raw.items():
            try:
                consumed[int(key_text)] = str(name)
            except (TypeError, ValueError):
                continue
    warnings = _without_skip_warnings(sidecar.get('warnings') or [])
    evaluator._imported_shapes = imported
    evaluator._imported_consumed_by = consumed
    evaluator._seed_shapes = seeds
    evaluator._surface_bodies = surfaces
    _touch(kbc)
    _touch(sidecar_path)
    return (current_solid, warnings)


def load_latest_checkpoint(evaluator, *, prefix_hashes=None,
                           through_at_most=None) -> Optional[tuple]:
    """Longest matching *active* prefix.

    ``(through, current_solid, warnings)`` or None. Probes only
    indices in :func:`kenforma.part.active.active_feature_nodes`,
    from the last active solid backward. A prefix past the rollback
    bar has no key. A missing file is not a miss. Pass
    ``prefix_hashes`` from one :func:`prefix_geometry_hashes` walk
    so a long tree is not hashed once per probe. Flushes queued
    prefix writes from the previous evaluate first.
    """
    flush_pending_checkpoints()
    if not checkpoints_enabled():
        return None
    part = getattr(evaluator, '_part', None)
    if part is None:
        return None
    try:
        active = _active_solid_indices(part)
    except Exception:
        return None
    if not active:
        return None
    if prefix_hashes is None:
        from kenforma.geometry.hashing import prefix_geometry_hashes
        prefix_hashes = prefix_geometry_hashes(part)
    features = list(_features(part))
    active_set = set(active)
    last = active[-1]
    if through_at_most is not None:
        last = min(last, int(through_at_most))
    for through in range(last, -1, -1):
        if through not in active_set:
            continue
        if through >= len(features):
            continue
        kind = str(getattr(features[through], 'kind', '') or '')
        if kind in _CHECKPOINT_SKIP_KINDS:
            continue
        prefix_hash = (
            prefix_hashes[through] if through < len(prefix_hashes) else None
        )
        hit = load_checkpoint(evaluator, through, prefix_hash=prefix_hash)
        if hit is None:
            continue
        _record_checkpoint_hit(through)
        return through, hit[0], hit[1]
    return None


def _warn_write_failure(exc: BaseException) -> None:
    """Log a failed write once per process (cleared by :func:`reset_stats`)."""
    global _write_failure_logged
    with _lock:
        if _write_failure_logged:
            return
        _write_failure_logged = True
    _LOG.warning(
        'on-disk B-rep cache write failed (%s); evaluate still returns the built solid',
        exc,
    )


def add_cache_subparser(subparsers) -> None:
    """Register ``kenforma cache clear|stats``."""
    parser = subparsers.add_parser(
        'cache',
        help='Inspect or clear the on-disk B-rep reload cache',
        description=(
            'The B-rep cache lives in '
            '${XDG_CACHE_HOME:-~/.cache}/kenforma/brep by default. '
            'It is never written next to a .kenforma file unless '
            'KENFORMA_LOCAL_CACHE=1. KENFORMA_NO_CACHE=1 disables it.'
        ),
    )
    action = parser.add_subparsers(dest='cache_command', required=True)
    action.add_parser(
        'stats',
        help='Print the cache root, entry count, and byte size',
    )
    action.add_parser(
        'clear',
        help='Delete every cached B-rep and sidecar',
    )


def run_cache_subcommand(args) -> int:
    """CLI body for ``kenforma cache``."""
    command = getattr(args, 'cache_command', None)
    if command == 'stats':
        print(format_stats())
        return 0
    if command == 'clear':
        removed = clear_cache()
        print(f'cleared {removed} cache entr{"y" if removed == 1 else "ies"}')
        return 0
    print('kenforma cache: expected clear or stats', file=sys.stderr)
    return 2
