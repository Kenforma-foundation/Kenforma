"""The one active-feature rule.

A feature is in the rebuild only when all three of these are true:

* it is not suppressed (``FeatureNode.suppressed``);
* it sits at or before the rollback bar (``Part._rollback_index``,
  the index ``Part.rollback_to`` writes). ``None`` means there is
  no bar, so the bar does not exclude anything;
* none of its sources are inactive. A pattern or mirror (anything
  in :data:`_COPY_KINDS`) whose ``params['feature']`` is suppressed,
  past the bar, or itself skipped is skipped entirely. The warning
  names that source and the one cause that applies. The walk is
  one forward pass, so an inactive link in the middle of the chain
  drops every copy further out: a pattern of a suppressed pattern,
  a mirror of a suppressed pattern, a pattern of a suppressed
  mirror, a mirror of a pattern whose seed is suppressed.

Sources precede dependents in the tree, so the live set is
transitive. Membership is the occurrence, not the shared name: a
pattern of a suppressed Rib is skipped even when a later Rib with
that name is live. A source that is not in the tree at all is left
in the active list: the evaluator already names that error.

``Part.active_features`` returns the active list. The OCC evaluator
and the viewport compiler call the same functions rather than
restating the test. Each skipped dependent is one warning, from
:func:`skipped_dependents`.

:func:`has_active_solid` is the empty-rebuild check. A sketch or a
datum plane does not make a solid. Export, clash, drawings and the
viewport all ask it, so a bar parked on a sketch is an empty solid
in every one of them.

The face registry is not one of those consumers. Propagation
honours suppression and skip, and deliberately ignores the bar: a
rolled-back part keeps every named face of a feature that is not
suppressed and not skipped
(``test_the_rollback_bar_is_not_suppression_and_leaves_faces_alone``).

Booleans follow the U5 table. A difference whose tool is inactive
is skipped and the base stands. A difference whose base is inactive
drops the tool as well. An intersection drops both operands. A
union with two or more bodies still active stays active and omits
the rest. ``smooth_union`` is not in that table.
"""

from __future__ import annotations

import contextvars
import logging


_COPY_KINDS = (
    'pattern_linear', 'pattern_circular', 'mirror',
    'pattern_curve', 'pattern_sketch', 'pattern_fill',
)

#: Kinds that do not produce or consume a solid. Anything else in
#: the active list means the rebuild has a body.
_NON_SOLID_KINDS = frozenset({
    'sketch',
    'plane',
    'datum',
    'datum_plane',
    'axis',
    'point',
    'helix',
    'polyline_path',
    'sketch_3d',
    'reference_axis',
    'reference_point',
    'coordinate_system',
    'surface_extrude',
    'surface_revolve',
    'surface_offset',
    'planar_surface',
    'surface_trim',
    'surface_extend',
    'derived_sketch',
})


class NoActiveSolid(Exception):
    """The active set contains no feature that produces or consumes a solid.

    The bar is before any solid, or every solid-producing feature is
    suppressed. Nothing failed to build.
    """


_IN_SOURCE_RUN = contextvars.ContextVar(
    'kenforma_in_source_run', default=False)

#: Parts whose face registries were marked dirty in the current
#: ``source_run``. Nested runs each own a list so an inner ``insert``
#: flushes the child before the caller reads it.
_DIRTY_FACE_REGISTRIES = contextvars.ContextVar(
    'kenforma_dirty_face_registries', default=None)

#: Test-only: rebuild the face registry on every ``_register_feature``,
#: matching the pre-deferral path. Production code leaves this off.
_FORCE_FULL_REGISTRY_REBUILD = contextvars.ContextVar(
    'kenforma_force_full_registry_rebuild', default=False)


class source_run:
    """A ``.kenforma`` file is executing.

    ``Part.suppress("name")`` records a miss as pending inside this
    block. The same call outside it raises at once.

    Face-registry rebuilds are deferred while the file runs: each
    ``_register_feature`` marks the part dirty, and the first read
    or this context's exit rebuilds once — including when the run
    raises. A flush error does not replace that exception. Nested
    runs flush only the parts they dirtied.
    """

    def __enter__(self):
        self._token = _IN_SOURCE_RUN.set(True)
        self._dirty_token = _DIRTY_FACE_REGISTRIES.set([])
        return self

    def __exit__(self, exc_type, exc, tb):
        parts = list(_DIRTY_FACE_REGISTRIES.get() or ())
        _DIRTY_FACE_REGISTRIES.reset(self._dirty_token)
        _IN_SOURCE_RUN.reset(self._token)
        try:
            flush_dirty_face_registries(parts)
        except Exception:
            if exc_type is None:
                raise
        return False


def in_source_run() -> bool:
    return bool(_IN_SOURCE_RUN.get())


def force_full_registry_rebuild_enabled() -> bool:
    """True when tests have pinned the per-register rebuild path."""
    return bool(_FORCE_FULL_REGISTRY_REBUILD.get())


class force_full_registry_rebuild:
    """Rebuild the face registry on every feature registration.

    Test-only switch so the deferred path can be compared with the
    old per-register ``propagate_all`` pair. Not a public authoring
    API.
    """

    def __enter__(self):
        self._token = _FORCE_FULL_REGISTRY_REBUILD.set(True)
        return self

    def __exit__(self, exc_type, exc, tb):
        _FORCE_FULL_REGISTRY_REBUILD.reset(self._token)
        return False


def note_dirty_part(part) -> None:
    """Record ``part`` so the current ``source_run`` can flush it."""
    bag = _DIRTY_FACE_REGISTRIES.get()
    if bag is None:
        return
    if not any(item is part for item in bag):
        bag.append(part)


def flush_dirty_face_registries(parts=None) -> None:
    """Rebuild any still-dirty face registries.

    ``parts`` defaults to the current ``source_run`` bag. A part
    whose ``_ensure_face_registry`` is a no-op (already clean) is
    skipped. Each part is flushed on its own: the first exception
    is kept, the rest still run, and that first exception is
    re-raised.
    """
    if parts is None:
        parts = list(_DIRTY_FACE_REGISTRIES.get() or ())
    first = None
    for part in parts:
        ensure = getattr(part, '_ensure_face_registry', None)
        if not callable(ensure):
            continue
        try:
            ensure()
        except Exception as exc:
            if first is None:
                first = exc
            else:
                logging.getLogger('kenforma.part').warning(
                    'face-registry flush failed for a later part; '
                    'keeping the first error',
                    exc_info=exc,
                )
    if first is not None:
        raise first


def raise_if_suppress_pending(namespace) -> None:
    """Raise when a file finished with a suppress name still unknown."""
    from kenforma.part.feature_names import FeatureNameError

    if not isinstance(namespace, dict):
        return
    for value in namespace.values():
        pending = getattr(value, '_pending_suppress', None) or ()
        if pending:
            raise FeatureNameError(
                f"No feature is named {pending[0]!r}.")


def _features_of(part):
    feats = getattr(part, '_features', None)
    if feats is None:
        feats = getattr(part, 'features', None) or ()
    return feats


def _copy_source(node, feats):
    """The occurrence a pattern or mirror copies, or ``None``.

    ``children`` and a ``params['feature']`` that is the node itself
    name one occurrence. A bare name names the only non-sketch with
    that name, or the first non-sketch when several share it. A
    sketch is used only when nothing else has the name, the same
    rule as ``OccurrenceFeatureIndex._name_slots``. A live namesake
    must not keep a copy of a suppressed occurrence active.
    """
    params = getattr(node, 'params', None) or {}
    raw = params.get('feature')
    children = list(getattr(node, 'children', None) or ())
    index = _index_for(feats)
    for candidate in (*children, raw):
        if index.contains(candidate):
            return candidate
    name = getattr(raw, 'name', raw)
    if not isinstance(name, str) or not name:
        return None
    matches = index.by_name.get(name) or ()
    if not matches:
        return None
    from kenforma.part.feature_names import counts_toward_face_stem
    solid = [item for item in matches if counts_toward_face_stem(item)]
    return (solid or matches)[0]


_BOOLEAN_KINDS = ('union', 'difference', 'intersection')

#: Param values that are termination words, not feature names.
_NOT_A_FEATURE = frozenset({'next', 'all', ''})

#: Per-walk identity / name tables. Set only for the duration of
#: ``_walk`` so ``feature_sources`` and the resolvers reuse one
#: ranked-stem pass instead of rescanning the feature list per
#: parameter. Not a persistent Part cache: the next walk rebuilds.
_WALK_INDEX = contextvars.ContextVar(
    'kenforma_walk_index', default=None)


class _WalkIndex:
    """Identity and name tables for one feature-list walk.

    ``_walk`` builds one index, stores it in ``_WALK_INDEX`` for that
    call, and resets the token in ``finally``. Lookups keep object
    identity and the same name-resolution order as the linear scans
    they replace: first sketch of that name, else the first ranked
    face stem from
    :func:`kenforma.part.feature_names.ranked_face_stems`. Discarded
    when the walk returns, so an in-place edit is visible on the
    next walk.

    A standalone ``feature_sources`` call does not install this
    index in the ContextVar. ``_index_for`` then builds a fresh
    table for that helper, and ``_copy_source``,
    ``_boolean_operands``, and ``_resolve_value`` may each
    construct another for the same list. Reuse is the ``_walk``
    hot path, not a promise that one standalone call builds once.
    """

    __slots__ = (
        'feats', 'ids', 'pos', 'first_sketch', 'stem_feature', 'by_name',
    )

    def __init__(self, feats):
        from kenforma.part.feature_names import ranked_face_stems

        self.feats = feats if isinstance(feats, list) else list(feats or ())
        self.ids = {id(item) for item in self.feats}
        self.pos = {id(item): index for index, item in enumerate(self.feats)}
        self.first_sketch = {}
        self.by_name = {}
        for item in self.feats:
            key = getattr(item, 'name', None)
            bucket = self.by_name.get(key)
            if bucket is None:
                self.by_name[key] = [item]
            else:
                bucket.append(item)
            kind = getattr(item, 'kind', None)
            if kind in ('sketch', 'derived_sketch'):
                name = _node_name(item)
                if name and name not in self.first_sketch:
                    self.first_sketch[name] = item
        self.stem_feature = {}
        for feat, stem in ranked_face_stems(self.feats):
            self.stem_feature.setdefault(stem, feat)

    def matches(self, feats) -> bool:
        if feats is self.feats:
            return True
        if feats is None:
            return False
        try:
            if len(feats) != len(self.feats):
                return False
        except TypeError:
            return False
        return all(left is right for left, right in zip(feats, self.feats))

    def contains(self, item) -> bool:
        return id(item) in self.ids

    def earlier(self, node, other) -> bool:
        node_at = self.pos.get(id(node))
        other_at = self.pos.get(id(other))
        if node_at is None or other_at is None:
            return False
        return other_at < node_at

    def resolve_named(self, name):
        if not isinstance(name, str) or name in _NOT_A_FEATURE:
            return None
        from kenforma.part.feature_names import split_selector

        if '.' in name:
            stem, _rest = split_selector(name)
            return self.stem_feature.get(stem)
        sketch = self.first_sketch.get(name)
        if sketch is not None:
            return sketch
        return self.stem_feature.get(name)


def _index_for(feats) -> _WalkIndex:
    """Reuse the current walk's index when it matches ``feats``.

    Inside ``_walk`` the ContextVar holds that table. Outside a
    walk this builds a new index and does not publish it, so a
    standalone ``feature_sources`` (and the resolvers it calls)
    may construct more than one table for the same list.
    """
    current = _WALK_INDEX.get()
    if current is not None and current.matches(feats):
        return current
    if feats is not None and not isinstance(feats, (list, tuple)):
        feats = _features_of(feats)
    return _WalkIndex(list(feats or ()))


def _node_name(node) -> str:
    name = getattr(node, 'name', None)
    return name if isinstance(name, str) else ''


def _earlier(full, node, other) -> bool:
    return _index_for(full).earlier(node, other)


def _resolve_named(name, feats):
    """The feature ``name`` refers to, or None.

    A sketch wins when the string is that sketch's name, so a
    profile is not hidden by an extrude that reused it. A face
    selector (``Boss.top``, ``Rib.occ_2.top``) is the owning
    feature via :func:`feature_for_stem`. ``next`` and ``all`` are
    not features.
    """
    return _index_for(feats).resolve_named(name)


def _resolve_value(value, feats):
    """Features a parameter value points at."""
    found = []
    if value is None or isinstance(value, (bool, int, float)):
        return found
    index = _index_for(feats)
    if index.contains(value):
        return [value]
    if getattr(value, 'source_kind', None) == 'host':
        return found
    source_face = getattr(value, 'source_face', None)
    if isinstance(source_face, str) and source_face:
        owner = index.resolve_named(source_face)
        if owner is not None:
            found.append(owner)
        return found
    if isinstance(value, str):
        owner = index.resolve_named(value)
        if owner is not None:
            found.append(owner)
        return found
    if isinstance(value, (list, tuple)):
        have_ids = set()
        for item in value:
            for owner in _resolve_value(item, feats):
                oid = id(owner)
                if oid not in have_ids:
                    have_ids.add(oid)
                    found.append(owner)
    return found


def _boolean_operands(node, feats):
    """Operand nodes, by identity when ``children`` names them.

    :func:`boolean_operand_names` is role and order. Repeated names
    are not an identity: the child list is.
    """
    from kenforma.geometry._propagation import boolean_operand_names

    names = boolean_operand_names(node)
    index = _index_for(feats)
    children = [
        child for child in (getattr(node, 'children', None) or ())
        if index.contains(child)
    ]
    kind = getattr(node, 'kind', None)
    if children and (
            len(children) == len(names)
            or (kind == 'union' and len(children) >= 2)):
        return children
    found = []
    for name in names:
        owner = index.resolve_named(name)
        if owner is not None:
            found.append(owner)
    return found


def feature_sources(node, feats=None):
    """Features this node was built from, by identity.

    Patterns and mirrors reuse :func:`_copy_source`. A mirror also
    reads ``plane_source_face``. Every other reference the
    evaluator stores is walked: sketch planes, ``up_to``,
    selectors, draft faces, shell openings, loft sections, sweep
    spines, and boolean operands.

    When ``_WALK_INDEX`` is set (inside ``_walk``), lookups reuse
    that table. This function does not publish an index of its
    own, so a call outside a walk rebuilds via :func:`_index_for`
    and nested resolvers may rebuild again.
    """
    if feats is not None and not isinstance(feats, (list, tuple)):
        feats = _features_of(feats)
    index = _index_for(feats)
    found = []
    seen = set()

    def add(item):
        if item is None or id(item) in seen:
            return
        if not index.contains(item):
            return
        seen.add(id(item))
        found.append(item)

    kind = getattr(node, 'kind', None)
    params = getattr(node, 'params', None) or {}
    if kind in _COPY_KINDS:
        add(_copy_source(node, feats))
    if getattr(node, 'source_kind', None) != 'host':
        face = getattr(node, 'plane_source_face', None)
        if isinstance(face, str) and face:
            add(index.resolve_named(face))
    if kind in _BOOLEAN_KINDS:
        for operand in _boolean_operands(node, feats):
            add(operand)
    for value in params.values():
        if kind in _BOOLEAN_KINDS and isinstance(value, str):
            # Role names. Identity came from ``children``.
            continue
        for owner in _resolve_value(value, feats):
            add(owner)
    return found


def _has_live_solid(active) -> bool:
    return any(
        getattr(node, 'kind', None) not in _NON_SOLID_KINDS
        for node in active
    )


def _nothing_to_cut_name(full) -> str | None:
    solids = [
        node for node in full
        if getattr(node, 'suppressed', False)
        and getattr(node, 'kind', None) not in _NON_SOLID_KINDS
    ]
    if solids:
        return _node_name(solids[-1])
    flagged = [node for node in full if getattr(node, 'suppressed', False)]
    if flagged:
        return _node_name(flagged[-1])
    return None


def _cause(why_inactive, node) -> str:
    return why_inactive.get(id(node), 'skipped')


def _retire(node, active, live, why_inactive) -> bool:
    if id(node) not in live:
        return False
    active[:] = [item for item in active if item is not node]
    live.discard(id(node))
    why_inactive[id(node)] = 'skipped'
    return True


def _retire_dependents(origin, active, live, dropped, why_inactive, full):
    pending = [origin]
    while pending:
        src = pending.pop()
        for node in list(active):
            if not any(item is src for item in feature_sources(node, full)):
                continue
            if not _retire(node, active, live, why_inactive):
                continue
            dropped.append((
                node, f"its source '{_node_name(src)}' is skipped"))
            pending.append(node)


def _apply_boolean(node, full, active, dropped, omits, live, why_inactive):
    """True when the boolean was decided here and must not be appended."""
    kind = getattr(node, 'kind', None)
    operands = _boolean_operands(node, full)
    if kind == 'union':
        live_ops = [op for op in operands if id(op) in live]
        dead_ops = [op for op in operands if id(op) not in live]
        if not dead_ops:
            return False
        if len(live_ops) >= 2:
            for dead in dead_ops:
                omits.append((
                    node,
                    f"omits body '{_node_name(dead)}': "
                    f"it is {_cause(why_inactive, dead)}",
                ))
            return False
        dead = dead_ops[0]
        dropped.append((
            node,
            f"its body '{_node_name(dead)}' is {_cause(why_inactive, dead)}",
        ))
        why_inactive[id(node)] = 'skipped'
        return True
    if kind == 'difference' and len(operands) >= 2:
        base, tools = operands[0], operands[1:]
        if id(base) not in live:
            cause = _cause(why_inactive, base)
            if len(tools) == 1:
                consumed_phrase = (
                    f"so '{_node_name(tools[0])}' is consumed with it")
            else:
                named = ', '.join(f"'{_node_name(tool)}'" for tool in tools)
                consumed_phrase = f"so {named} are consumed with it"
            dropped.append((
                node,
                f"its base '{_node_name(base)}' is {cause}, "
                f"{consumed_phrase}",
            ))
            why_inactive[id(node)] = 'skipped'
            for tool in tools:
                if _retire(tool, active, live, why_inactive):
                    dropped.append((
                        tool,
                        f"consumed by '{_node_name(node)}', whose base "
                        f"'{_node_name(base)}' is {cause}",
                    ))
                    _retire_dependents(
                        tool, active, live, dropped, why_inactive, full)
            return True
        for tool in tools:
            if id(tool) not in live:
                dropped.append((
                    node,
                    f"its tool '{_node_name(tool)}' is "
                    f"{_cause(why_inactive, tool)}",
                ))
                why_inactive[id(node)] = 'skipped'
                return True
        return False
    if kind == 'intersection' and len(operands) >= 2:
        first, second = operands[0], operands[1]
        if id(first) in live and id(second) in live:
            return False
        if id(first) not in live:
            gone, other = first, second
        else:
            gone, other = second, first
        cause = _cause(why_inactive, gone)
        dropped.append((
            node,
            f"its operand '{_node_name(gone)}' is {cause}, "
            f"so '{_node_name(other)}' is consumed with it",
        ))
        why_inactive[id(node)] = 'skipped'
        if _retire(other, active, live, why_inactive):
            dropped.append((
                other,
                f"consumed by '{_node_name(node)}', whose operand "
                f"'{_node_name(gone)}' is {cause}",
            ))
            _retire_dependents(
                other, active, live, dropped, why_inactive, full)
        return True
    return False


def _walk(part, *, honor_bar: bool = True):
    """``(active, dropped, omits)`` in tree order.

    ``dropped`` is ``[(node, reason), ...]``. Suppressed nodes are
    absent from both lists. With ``honor_bar``, nodes past the
    rollback bar are absent too. Without it, those nodes stay,
    which is the face registry: the bar is not suppression.

    A dependent is tracked by the occurrence it was given, not by
    the shared name.
    """
    full = list(_features_of(part))
    index = _WalkIndex(full)
    token = _WALK_INDEX.set(index)
    try:
        return _walk_body(part, full, index, honor_bar=honor_bar)
    finally:
        _WALK_INDEX.reset(token)


def _walk_body(part, full, index, *, honor_bar: bool):
    rollback = getattr(part, '_rollback_index', None)
    bar = None
    if honor_bar and rollback is not None:
        bar = int(rollback)
        feats = full[: bar + 1]
    else:
        feats = full
    why_inactive = {}
    for feat_index, node in enumerate(full):
        if getattr(node, 'suppressed', False):
            why_inactive[id(node)] = 'suppressed'
        elif bar is not None and feat_index > bar:
            why_inactive[id(node)] = 'past the rollback bar'
    active, dropped, omits, live = [], [], [], set()
    for node in feats:
        if getattr(node, 'suppressed', False):
            continue
        kind = getattr(node, 'kind', None)
        if kind == 'smooth_union':
            active.append(node)
            live.add(id(node))
            continue
        if kind in _BOOLEAN_KINDS and _apply_boolean(
                node, full, active, dropped, omits, live, why_inactive):
            continue
        if kind not in _BOOLEAN_KINDS:
            inactive = []
            for src in feature_sources(node, full):
                if id(src) in live:
                    continue
                if id(src) in why_inactive or index.earlier(node, src):
                    inactive.append(src)
            if inactive:
                src = inactive[0]
                dropped.append((
                    node,
                    f"its source '{_node_name(src)}' is {_cause(why_inactive, src)}",
                ))
                why_inactive[id(node)] = 'skipped'
                continue
            if kind == 'cut_extrude' and not _has_live_solid(active):
                named = _nothing_to_cut_name(full)
                if named:
                    dropped.append((
                        node, f"nothing to cut: '{named}' is suppressed"))
                    why_inactive[id(node)] = 'skipped'
                    continue
        active.append(node)
        live.add(id(node))
    return active, dropped, omits


def publishing_feature_nodes(part) -> list:
    """Features that publish faces.

    The same suppression and skip rules as :func:`active_feature_nodes`,
    and not the rollback bar.
    """
    return _walk(part, honor_bar=False)[0]


def active_feature_nodes(part) -> list:
    """Features included in the next rebuild, in tree order.

    Reads ``_features`` and ``_rollback_index`` off ``part``. An
    object that has no ``_features`` is asked for ``features``
    instead, so a stand-in that only exposes the public list still
    gets the suppression, rollback and source-chain filters.
    """
    return _walk(part)[0]


def skipped_dependents(part) -> list:
    """Features left out because a source is inactive.

    Each entry is ``(node, reason)``. One warning per entry. The
    reason names the direct source and why that source is inactive
    (suppressed, past the rollback bar, or itself skipped). A
    consumed boolean operand is in this list too. An omitted union
    body is not: the union stayed active.
    """
    return _walk(part)[1]


def rebuild_notices(part) -> list:
    """Skip and omit sentences, each once, in walk order."""
    _active, dropped, omits = _walk(part)
    sentences = []
    seen = set()
    for node, why in dropped:
        text = f"Feature '{_node_name(node)}' skipped: {why}"
        if text not in seen:
            seen.add(text)
            sentences.append(text)
    for node, why in omits:
        text = f"Feature '{_node_name(node)}' {why}"
        if text not in seen:
            seen.add(text)
            sentences.append(text)
    return sentences


def has_active_solid(part) -> bool:
    """True when the rebuild includes a feature that makes or edits a solid.

    Sketches and datum planes do not count. An empty active list
    does not. Callers that would otherwise build, export, clash or
    draw treat ``False`` as an empty solid.
    """
    return any(
        getattr(node, 'kind', None) not in _NON_SOLID_KINDS
        for node in active_feature_nodes(part)
    )


def _no_bar_sentence(names: list) -> str:
    if not names:
        return 'no active solid: the part has no features'
    if len(names) == 1:
        return f"no active solid: {names[0]!r} is suppressed"
    if len(names) == 2:
        return f"no active solid: {names[0]!r}, {names[1]!r} are suppressed"
    head = ', '.join(repr(name) for name in names[:3])
    if len(names) == 3:
        return f"no active solid: {head} are suppressed"
    extra = len(names) - 3
    return f"no active solid: {head} and {extra} more are suppressed"


def no_active_solid_error(part) -> NoActiveSolid:
    """The typed error for a rebuild that has no solid.

    With a bar, the message names where the bar sits, how many
    features are past it, and how many are suppressed. That
    sentence is unchanged. With no bar, the message names the
    suppressed features that left no solid, in tree order, of any
    kind, including sketches. A skipped feature whose own flag is
    false is not in the list. Lowercase, no period.

    UI pins this text in ``tests/test_ui_selected_feature.py``.
    Plain-words mapping is a UI follow-up and is not part of this
    row.
    """
    feats = list(_features_of(part))
    rollback = getattr(part, '_rollback_index', None)
    if rollback is None:
        names = [
            _node_name(node) for node in feats
            if getattr(node, 'suppressed', False)
        ]
        return NoActiveSolid(_no_bar_sentence(names))
    if 0 <= int(rollback) < len(feats):
        bar_name = getattr(feats[int(rollback)], 'name', None)
    else:
        bar_name = None
    past = max(0, len(feats) - int(rollback) - 1)
    suppressed = sum(
        1 for node in feats if getattr(node, 'suppressed', False)
    )
    return NoActiveSolid(
        f"no solid at this rollback position: bar after {bar_name!r}; "
        f"{past} features past the bar, {suppressed} suppressed"
    )
