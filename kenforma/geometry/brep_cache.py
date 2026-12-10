"""
Reuse one evaluated B-rep for parts with the same geometry.

``FeatureEvaluator.evaluate`` walks the feature tree into an OCC solid.
Clash detection used to cache that solid by ``id(part)``, so two inserts
of one file — two ``Part`` objects, one geometry — each paid for a
rebuild. The viewport and the STEP writer call the same evaluator.

The reuse key is :func:`kenforma.geometry.hashing.part_geometry_hash`
as that module computes it. A missing hash, or a hash that raises,
is not cached: that call evaluates exactly as it did before.

Rollback and suppression, on top of that key
---------------------------------------------
An active rollback bar is ``rollback|<index>`` in the hash, and
``feature_geometry_hash`` still appends ``suppressed|true``. Either
change moves the hash, so a memo entry keyed by it misses.
``GEOMETRY_HASH_VERSION`` stays 1. The key still ends with ``|ghv=``
that version.

The key still appends the rollback index and the sorted suppressed
names. The hash already records both, so the fields are harmless
redundancy: they repeat the hash, and they do not replace it. The
same is true of the skipped-copy names and of ``|ghv=``.

The appended fields are:

* the rollback index (``None`` when the bar is clear);
* the suppressed feature names, sorted.

Two inserts of one file at different rollback positions therefore do
not share a solid, and suppressing a feature on one does not reuse the
other's shape. Those fields, plus the skipped-copy names below, are what
:func:`kenforma.part.active.active_feature_nodes` reads. The key
stores the fields, not that helper's list. When
:func:`kenforma.part.active.skipped_dependents` is present, the names
of those copy features are appended as well. An empty skip list does
not change the key.

An ``import_step`` node's stored ``content_hash`` is the digest from
when the part file ran. The key re-hashes the file on disk
(``hash_step_file``). Inside one :func:`kenforma.assembly.insert_memo.run_memo_scope`
that digest is remembered by resolved path, so many instances of one
file do not read it again. A STEP file rewritten during that run
keeps the first digest until the run ends: the key does not move.
The build still reads the new bytes. That body is not stored. The
node's ``content_hash``, and the changed-file warning, no longer
match the digest in the key, and storing the body would serve it to
a later run that restored the old bytes. The memory ends with the
run. The next run, or any call outside a run, reads the file again,
including a same-size rewrite that restored the old mtime. Clash,
export, the viewport, and drawing evaluation after the run re-hash
each instance. ``_placed_solid`` hashes once for its own key and the
wrapper hashes again. That is acceptable until a profile says to
wrap the batch in one scope. A hit must not skip the evaluator's
content-hash check and serve the previous body. ``OSError`` (or a
path that does not resolve) makes the part uncacheable.

Repeated feature names
----------------------
Face identifiers come from the feature name, so two extrudes named
``Rib`` share ``Rib.top``. The suppressed-name suffix is a list of
names and cannot tell those Ribs apart. A repeated name stays
uncacheable until a naming follow-up rejects duplicates, or
``rollback_to`` addresses a feature by identity. Evaluate the part,
do not store it, do not look it up.

Where the key is built
----------------------
:func:`brep_reuse_key` is the only function that builds it.
:func:`_reuse_activity` is the only place that reads the rollback
index, the suppressed names, and ``skipped_dependents``. Do not
grow a second copy of that rule inside ``FeatureEvaluator.evaluate``.

The cached solid is read-only
-----------------------------
A hit returns the same TopoDS shape. Placement copies
(``BRepBuilderAPI_Transform(..., copy=True)``). Section and detail
booleans, and a mesh of a live imported solid, copy first
(:func:`copy_solid`). A raw STEP mesh does not: that shape never
came from this cache. Do not mesh or boolean the cached object in
place. The cache dict is guarded by a lock: ``move_to_end`` raises
``KeyError`` if another thread evicts the key between the get and
the move.

The cache keeps at most :data:`BREP_CACHE_LIMIT` entries (least
recently used). It is in-process only. The on-disk reload cache is
:mod:`kenforma.geometry.disk_cache`.

Scope
-----
In-process only, and only for parts marked by
:meth:`kenforma.part.Part.independent_copy` (the object each memoised
insert receives). A part built any other way evaluates as before, so
this cache does not change one-off exports. ``KENFORMA_INSERT_MEMO=0``
disables reuse as well as the insert memo. On-disk reload is
:mod:`kenforma.geometry.disk_cache`.
"""

from __future__ import annotations

import threading
from collections import OrderedDict
from typing import Optional

from kenforma.assembly.insert_memo import memo_enabled


#: How many evaluated solids this process keeps. A loop of 40 edits
#: must not retain 40 entries. Least recently used is dropped.
BREP_CACHE_LIMIT = 32

# compound, solids, warnings, imported shapes
_CacheEntry = tuple
_cache: OrderedDict[str, _CacheEntry] = OrderedDict()
_builds = 0
_installed = False
_lock = threading.Lock()


def builds() -> int:
    """Uncached ``FeatureEvaluator.evaluate`` calls since :func:`clear`."""
    return _builds


def cache_size() -> int:
    """How many solids the cache holds right now."""
    return len(_cache)


def clear() -> None:
    """Drop cached solids and zero :func:`builds`.

    Tests use this so a solid built earlier in the process is not a
    hit. It does not touch the on-disk reload cache.
    """
    global _builds
    from kenforma.assembly.insert_memo import current_step_digests
    digests = current_step_digests()
    with _lock:
        _cache.clear()
        _builds = 0
        if digests is not None:
            digests.clear()


def _remember(key: str, entry: _CacheEntry) -> None:
    """Store ``entry`` and drop the least recently used past the cap."""
    with _lock:
        _cache[key] = entry
        _cache.move_to_end(key)
        while len(_cache) > BREP_CACHE_LIMIT:
            oldest = next(iter(_cache))
            del _cache[oldest]


def _lookup(key: str):
    """The cached entry, or None. A hit becomes the most recently used."""
    with _lock:
        hit = _cache.get(key)
        if hit is not None:
            _cache.move_to_end(key)
        return hit


def _reuse_activity(part) -> Optional[str]:
    """``|rollback=…|suppressed=…`` for ``part``, or None if unreadable.

    The key records the rollback index and the sorted suppressed
    names. The geometry hash already includes both, so these fields
    are harmless redundancy. Those fields, plus the skipped-copy
    names, are the inputs
    :func:`kenforma.part.active.active_feature_nodes` uses.
    This function does not call that helper. The list it would return
    is already fixed by the fields stored here, and
    ``skipped_dependents`` walks the same tree: a raise there makes
    the part uncacheable.

    When the same module exports ``skipped_dependents``, those copy
    features are appended, sorted. Each entry is a node or a
    ``(node, reason)`` pair. An empty list leaves the key unchanged,
    so a part with no skipped copies keeps the rollback-and-suppressed
    form. A helper that does not export the function does the same.
    """
    from kenforma.part import active as active_mod

    try:
        skipped_fn = getattr(active_mod, 'skipped_dependents', None)
        skipped = skipped_fn(part) if callable(skipped_fn) else None
        if hasattr(part, 'rollback_index'):
            index = part.rollback_index
        else:
            index = getattr(part, '_rollback_index', None)
        features = getattr(part, '_features', None)
        if features is None:
            features = getattr(part, 'features', ()) or ()
        names = sorted(
            str(getattr(feature, 'name', ''))
            for feature in features
            if getattr(feature, 'suppressed', False)
        )
        skipped_names = []
        if skipped:
            for item in skipped:
                node = item[0] if isinstance(item, tuple) else item
                skipped_names.append(str(getattr(node, 'name', node)))
            skipped_names.sort()
    except Exception:
        return None
    text = f'|rollback={index!r}|suppressed={",".join(names)}'
    if skipped_names:
        text += f'|skipped={",".join(skipped_names)}'
    return text


def _step_file_key(part, through: Optional[int] = None) -> Optional[str]:
    """Live content hashes of ``import_step`` files, or None if unreadable.

    ``''`` when the part imports nothing. The digest is the file on
    disk now, not ``params['content_hash']`` from when the part ran.
    ``through`` limits the walk to ``features[0..through]`` so a
    checkpoint key does not re-hash a later import.
    """
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ()) or ()
    if through is not None:
        features = list(features)[: through + 1]
    imports = [
        feature for feature in features
        if getattr(feature, 'kind', None) in ('import_step', 'import_iges')
    ]
    if not imports:
        return ''
    from kenforma.geometry.step_import import (
        StepImportError,
        resolve_step_path,
    )
    pieces = []
    for feature in imports:
        params = getattr(feature, 'params', None) or {}
        path = params.get('path')
        if not path:
            return None
        try:
            resolved = resolve_step_path(path, part)
            digest = _cached_step_digest(resolved)
        except (OSError, StepImportError):
            return None
        pieces.append(f'{getattr(feature, "name", "")}={digest}')
    pieces.sort()
    return '|step=' + ','.join(pieces)


def _cached_step_digest(resolved) -> str:
    """``hash_step_file`` once per path inside the current run.

    The dict is :func:`kenforma.assembly.insert_memo.current_step_digests`.
    It lives for one ``run_memo_scope`` and is keyed by resolved path
    only. A second instance in that run does not read the file again.
    The next run, and a call outside a run, reads it again. A same-size
    rewrite that restores the old mtime therefore misses.
    """
    from kenforma.assembly.insert_memo import current_step_digests
    from kenforma.geometry.step_import import hash_step_file

    cache = current_step_digests()
    if cache is None:
        return hash_step_file(resolved)
    key = str(resolved)
    with _lock:
        hit = cache.get(key)
    if hit is not None:
        return hit
    digest = hash_step_file(resolved)
    with _lock:
        existing = cache.get(key)
        if existing is not None:
            return existing
        cache[key] = digest
    return digest


def _features_in_tree(part):
    """Feature nodes the reuse key can see, each object once.

    The flat ``_features`` list is what ``part_geometry_hash`` and
    :func:`_reuse_activity` walk. Nested ``children`` that are not
    already in that list are included too, so a repeated name on a
    child still makes the part uncacheable.
    """
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ()) or ()
    seen = set()
    ordered = []

    def visit(node):
        if node is None or id(node) in seen:
            return
        seen.add(id(node))
        ordered.append(node)
        for child in getattr(node, 'children', ()) or ():
            visit(child)

    for node in features:
        visit(node)
    return ordered


def _feature_names_repeat(part) -> bool:
    """True when two features in the tree share a name.

    Face identifiers come from the feature name, so two extrudes
    named ``Rib`` share ``Rib.top``. The suppressed-name list is
    also keyed by name, so it cannot tell those Ribs apart. A
    repeated name stays uncacheable until a naming follow-up rejects
    duplicates, or ``rollback_to`` addresses a feature by identity.
    """
    seen = set()
    for node in _features_in_tree(part):
        name = str(getattr(node, 'name', ''))
        if name in seen:
            return True
        seen.add(name)
    return False


#: Decimal places (SI metres / rotation) for the ``|pose=`` suffix.
#: Two poses that agree after ``round(x, POSE_REUSE_DECIMALS)`` share
#: a cache entry; a difference at this scale does not. 1e-12 m is
#: 1e-9 mm, below OCC's 1e-7 mm tolerance.
POSE_REUSE_DECIMALS = 12


def _pose_reuse_token(pose) -> str:
    """Canonical 3×4 for ``|pose=``.

    The bottom row of a rigid transform is ``0 0 0 1`` and is omitted.
    Each remaining entry is ``repr(round(float(x), POSE_REUSE_DECIMALS))``
    so the key is a fixed, documented tolerance rather than a hash
    helper's ``.Ng`` format.
    """
    import numpy as np
    T = np.asarray(pose, dtype=float)
    return ','.join(
        repr(round(float(T[row, col]), POSE_REUSE_DECIMALS))
        for row in range(3) for col in range(4)
    )



def brep_reuse_key(part, posed: bool = True) -> Optional[str]:
    """Cache key, or None when ``part`` must be evaluated fresh.

    The base is ``part_geometry_hash``. A raise on that call is
    uncacheable, and so is a raise from :func:`_reuse_activity`. The
    rollback index and the sorted suppressed-feature names are
    appended as well. The hash already carries both, so those fields
    are harmless redundancy. A repeated feature name is uncacheable:
    face identifiers collide (two Ribs share ``Rib.top``) and the
    suppressed-name list cannot tell them apart.

    ``posed`` defaults to True so a bare ``brep_reuse_key(part)``
    pairs with the default (posed) :class:`FeatureEvaluator`. The
    ``|pose=`` suffix is appended after ``|ghv=`` only when
    ``posed`` is True and the part's pose is not identity. Each of
    the twelve 3×4 numbers is ``repr(round(x, POSE_REUSE_DECIMALS))``
    so equal poses (at that documented SI tolerance) reuse a cache
    entry and a larger difference does not.
    """
    try:
        if _feature_names_repeat(part):
            return None
    except Exception:
        return None

    try:
        from kenforma.geometry.hashing import part_geometry_hash
        base = part_geometry_hash(part)
    except Exception:
        return None

    activity = _reuse_activity(part)
    if activity is None:
        return None
    step_files = _step_file_key(part)
    if step_files is None:
        return None
    try:
        from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION
    except Exception:
        return None
    # The digest's header already names the version. ``|ghv=`` repeats
    # it, the same harmless redundancy as the rollback fields.
    key = base + activity + step_files + f'|ghv={GEOMETRY_HASH_VERSION}'
    if posed:
        pose = getattr(part, '_pose', None)
        if pose is not None:
            import numpy as np
            if not np.array_equal(np.asarray(pose, dtype=float), np.eye(4)):
                key += '|pose=' + _pose_reuse_token(pose)
    return key


def _rollback_index_of(part):
    """Last included feature index, or None when the bar is up."""
    if hasattr(part, 'rollback_index'):
        index = part.rollback_index
    else:
        index = getattr(part, '_rollback_index', None)
    if index is None:
        return None
    try:
        return int(index)
    except (TypeError, ValueError):
        return None


def prefix_reuse_key(part, through: int, *, prefix_hash: Optional[str] = None
                     ) -> Optional[str]:
    """Reuse key for the solid after feature ``through``, or None.

    Same skip rules as :func:`brep_reuse_key` (repeated names in this
    prefix, a hash that raised, an unreadable STEP in the prefix),
    but the geometry is :func:`prefix_geometry_hash` — features
    ``0..through`` only, no faces, no pose. ``through`` is the same
    index :func:`kenforma.part.feature_names.occurrence_of` and
    :func:`prefix_geometry_hashes` use (``part._features`` order).

    The rollback bar is not folded into this digest — a downstream
    edit must not move an earlier prefix. A prefix *past* the bar
    (``through > rollback_index``; the bar parks on the last included
    feature) has no key, so a stored fillet cannot serve a part
    rolled back to the extrude. Suppression is already in each
    feature's own digest.
    """
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ()) or ()
    features = list(features)
    if through < 0 or through >= len(features):
        return None
    bar = _rollback_index_of(part)
    if bar is not None and through > bar:
        return None
    try:
        seen = set()
        for node in features[: through + 1]:
            name = str(getattr(node, 'name', ''))
            if name in seen:
                return None
            seen.add(name)
    except Exception:
        return None

    try:
        from kenforma.geometry.hashing import (
            GEOMETRY_HASH_VERSION,
            prefix_geometry_hash,
        )
        base = prefix_hash if prefix_hash is not None else prefix_geometry_hash(
            part, through,
        )
    except Exception:
        return None

    step_files = _step_file_key(part, through=through)
    if step_files is None:
        return None
    return base + step_files + f'|ghv={GEOMETRY_HASH_VERSION}|prefix|{through}'


def copy_solid(shape):
    """A shape the caller may mesh or boolean.

    The object in the cache is read-only and shared by every instance
    with that key. This copy is not cached.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
    return BRepBuilderAPI_Copy(shape).Shape()


def _step_digests_in_key(key: str) -> dict:
    """``import_step`` name → digest, from the ``|step=`` field."""
    marker = '|step='
    if marker not in key:
        return {}
    rest = key.split(marker, 1)[1]
    if '|ghv=' in rest:
        rest = rest.split('|ghv=', 1)[0]
    found = {}
    for piece in rest.split(','):
        if '=' not in piece:
            continue
        name, digest = piece.split('=', 1)
        found[name] = digest
    return found


def _built_step_matches_key(part, key: str, warnings) -> bool:
    """False when this build read a different STEP than ``key`` names.

    The key's digest is the one remembered at the start of the run.
    ``check_content_hash`` then reads the file again. A rewrite during
    the run updates the node's ``content_hash`` and appends
    ``StepContentChangedWarning`` as text. The new body must not be
    stored under the old digest.
    """
    for warning in warnings:
        text = str(warning)
        if 'Building with the new file' in text:
            return False
    keyed = _step_digests_in_key(key)
    features = getattr(part, '_features', None)
    if features is None:
        features = getattr(part, 'features', ()) or ()
    for feature in features:
        if getattr(feature, 'kind', None) not in ('import_step', 'import_iges'):
            continue
        name = str(getattr(feature, 'name', ''))
        digest = (getattr(feature, 'params', None) or {}).get('content_hash')
        if name in keyed and digest and digest != keyed[name]:
            return False
    return True


def install() -> None:
    """Install a thin cache in front of ``FeatureEvaluator.evaluate``.

    The method body and its feature loop stay in
    ``kenforma.export.step``. This assigns a wrapper that either
    returns the cached compound or calls that original function.
    Safe to call more than once. If the export module was reloaded and
    the wrapper is gone, this installs it again. Parts without
    ``_kenforma_share_brep`` (everything that did not come from an
    insert memo copy) still call the original evaluator.     When the
    memo is off, the evaluator is left unpatched.
    """
    global _installed
    if not memo_enabled():
        return
    from kenforma.export.step import FeatureEvaluator

    current = FeatureEvaluator.evaluate
    if getattr(current, '_kenforma_brep_reuse', False):
        _installed = True
        return

    original = current

    def evaluate(self, *args, **kwargs):
        global _builds
        part = self._part
        if (kwargs.get('stop_after') is not None
                or getattr(self, '_track_history', False)
                or kwargs.get('should_cancel') is not None
                or getattr(self, '_should_cancel', None) is not None):
            _builds += 1
            return original(self, *args, **kwargs)
        if (not memo_enabled()
                or not getattr(part, '_kenforma_share_brep', False)):
            _builds += 1
            return original(self, *args, **kwargs)
        key = brep_reuse_key(part, posed=getattr(self, '_posed', True))
        if key is None:
            _builds += 1
            return original(self, *args, **kwargs)
        hit = _lookup(key)
        if hit is not None:
            compound, shapes, warnings, imported = hit
            self._warnings = list(warnings)
            self._imported_shapes = list(imported)
            # Same TopoDS solids. A new list so a caller can append
            # without growing the cached one. The solids are read-only.
            return compound, list(shapes)
        # ``evaluate`` appends. A reused evaluator already holds the
        # previous call's warnings and imports, so this call starts
        # from an empty import list and the cache keeps only this
        # call's warnings.
        n = len(self._warnings)
        _builds += 1
        self._imported_shapes = []
        compound, shapes = original(self, *args, **kwargs)
        imported = list(getattr(self, '_imported_shapes', []) or [])
        fresh_warnings = list(self._warnings[n:])
        if _built_step_matches_key(part, key, fresh_warnings):
            _remember(
                key,
                (compound, list(shapes), fresh_warnings, imported),
            )
        return compound, shapes

    evaluate._kenforma_brep_reuse = True
    evaluate._kenforma_brep_original = original
    FeatureEvaluator.evaluate = evaluate
    _installed = True


def uninstall() -> None:
    """Remove the wrapper :func:`install` put on ``FeatureEvaluator``.

    The next ``evaluate`` is the original method. :func:`install` can
    put the wrapper back. A no-op when the wrapper is not installed,
    including after ``kenforma.export.step`` was reloaded and the
    method on the new class is no longer ours — ``_installed`` is
    cleared so the next :func:`install` wraps that class.
    """
    global _installed
    if not _installed:
        return
    from kenforma.export.step import FeatureEvaluator

    current = FeatureEvaluator.evaluate
    original = getattr(current, '_kenforma_brep_original', None)
    if original is not None and getattr(current, '_kenforma_brep_reuse', False):
        FeatureEvaluator.evaluate = original
    _installed = False
