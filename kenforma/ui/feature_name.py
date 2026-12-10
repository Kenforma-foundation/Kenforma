"""
kenforma.ui.feature_name
========================
Whether a name the user is about to give a feature is free.

One helper. The feature tree's rename editor and the place dialogs
call :func:`feature_name_message` and show the sentence it returns.
Nothing here writes the file, the Part, or an undo stack.

What the kernel does
--------------------
Comparison is exact and case-sensitive. ``Part.sketch`` refuses a
second sketch with ``f.name == sketch_name``. Names are not stripped
and not casefolded. This helper follows that: ``Rib1`` and ``rib1``
are different names.

``Part.get_feature`` raises ``AmbiguousFeatureName`` when the name
is repeated, so it is not a list of every row. Callers pass the
feature list (:func:`names_in_use` reads ``Part.features``) so a
document that already contains two ``Rib1`` rows still sees both.
The duplicate sentence is
``kenforma.part.feature_names.DUPLICATE_FEATURE_NAME_SENTENCE``.
:func:`feature_name_message` decides a clash with
:func:`~kenforma.part.feature_names.proposed_name_clash`.

Loading is not this module's job. A file that already has duplicates
opens as it does today; only an interactive create or rename asks.
"""

from __future__ import annotations

from typing import Optional, Sequence

from kenforma.hole import hole_spec
from kenforma.part._hole import _size_token
from kenforma.part.feature_names import (
    DUPLICATE_FEATURE_NAME_SENTENCE,
    auto_prefix,
    derived_companion_names,
    proposed_name_clash,
)


# ── Decision 5 — strings that promise a behaviour ────────────────────────────
#: What the rename editor and the place dialogs show for a blank name.
EMPTY_FEATURE_NAME = 'A feature name cannot be empty.'


def duplicate_feature_name(name: str) -> str:
    """The inline sentence for a name some other feature already has.

    The spelling is :data:`DUPLICATE_FEATURE_NAME_SENTENCE`. There is
    no second copy of that sentence in the UI.
    """
    return DUPLICATE_FEATURE_NAME_SENTENCE.format(name=name)


def names_in_use(part) -> tuple[str, ...]:
    """Feature names on ``part``, in tree order.

    Every row, including one parked below the rollback bar and one
    that shares its name with a neighbour. Reference planes are not
    features and are not included. ``None`` is no part yet.
    """
    return tuple(row[0] for row in features_in_use(part))


# Method → the counter ``Part._auto_name`` consumes. ``revolve`` and
# ``cut_revolve`` share ``Revolve``. A hole's counter is
# ``{Hole|CBore|CSink|Tap}_{size}``, not ``Cut``.
_METHOD_PREFIX = {
    'extrude': 'Boss',
    'cut_extrude': 'Cut',
    'fillet': 'Fillet',
    'fillet_variable': 'FilletVar',
    'chamfer': 'Chamfer',
    'draft': 'Draft',
    'shell': 'Skin',
    'thicken': 'Thicken',
    'offset_face': 'Offset',
    'delete_face': 'DeleteFace',
    'move_face': 'MoveFace',
    'rotate_face': 'RotateFace',
    'loft': 'Loft',
    'cut_loft': 'Loft',
    'boundary': 'Boundary',
    'mirror': 'Mir',
    'pattern_linear': 'Pat',
    'pattern_circular': 'CPat',
    'pattern_curve': 'CrvPat',
    'pattern_sketch': 'SkPat',
    'pattern_fill': 'FillPat',
    'revolve': 'Revolve',
    'cut_revolve': 'Revolve',
    'sweep': 'Sweep',
    'cut_sweep': 'CutSweep',
    'union': 'Union',
    'difference': 'Diff',
    'intersection': 'Inter',
    'smooth_union': 'SmoothUnion',
    'import_step': 'Import',
    'import_iges': 'Import',
    'rib': 'Rib',
    'reference_axis': 'Axis',
    'reference_point': 'Point',
    'coordinate_system': 'CSys',
}

_HOLE_KIND_PREFIX = {
    'simple': 'Hole',
    'tapped': 'Tap',
    'counterbore': 'CBore',
    'countersink': 'CSink',
}

# These register several nodes for one source call. They are not
# folded into ``Revolve`` or ``Cut``; an empty counter means the
# call is a row the zip will not guess.
_LIBRARY_METHODS = frozenset({
    'thread_bolt', 'sae_port', 'oring_groove', 'oring_groove_radial',
    'flange',
})


def hole_counter_prefix(kind: str, size: str) -> str:
    """``Hole_M8`` for a simple M8 hole. The numbered name is this plus ``n``.

    ``kind`` is stripped and lowercased, as ``Part.hole`` does.
    ``size`` is the chart's canonical size (``M8x1.25`` → ``M8``,
    ``#10-24`` → ``#10``) run through the kernel's ``_size_token``.
    An unknown kind or size is ``''``: the call stays opaque.
    """
    kind = (kind or 'simple').strip().lower()
    prefix = _HOLE_KIND_PREFIX.get(kind)
    if not prefix:
        return ''
    try:
        canonical = hole_spec(str(size), kind=kind).size
    except (TypeError, ValueError):
        return ''
    return f"{prefix}_{_size_token(canonical)}"


def _hole_counter(params: dict, method: str) -> str:
    """The hole counter, or ``''`` when the stamps are not enough."""
    if method == 'thread_hole' and not params.get('hole_kind'):
        # ``thread_hole`` consumes ``Tap_{spec.name}`` and only
        # rewrites ``/``. ``#6-32`` stays ``#6-32``; ``_size_token``
        # would turn that into ``n6-32`` and split the counter.
        spec = params.get('thread_spec') or ''
        if not spec:
            return ''
        return 'Tap_' + str(spec).replace('/', '_')
    kind = params.get('hole_kind') or (
        'tapped' if method == 'thread_hole' else '')
    size = params.get('hole_size') or params.get('thread_spec') or ''
    if not kind or not size:
        return ''
    return hole_counter_prefix(str(kind), str(size))


def classify_counter(feature):
    """The counter this live node zips against, or None to skip it.

    ``None`` is an internal sketch or a sibling cut (counterbore,
    countersink, SAE counterbore). ``''`` is a real row whose
    counter this cannot name (a flange, a bolt). A string is the
    prefix ``Part._auto_name`` consumed, including ``Hole_M8`` and
    ``CutSweep``.
    """
    method = getattr(feature, 'method', '') or ''
    kind = getattr(feature, 'kind', '') or ''
    params = getattr(feature, 'params', None) or {}
    if method == 'internal':
        return None
    if kind == 'sketch':
        return 'sketch' if method in ('', 'sketch') else None
    role = params.get('hole_role')
    if role in ('counterbore', 'countersink'):
        return None
    if params.get('port_role') == 'counterbore':
        return None
    if method in ('hole', 'thread_hole') or role == 'bore':
        if kind == 'cut_extrude' or method in ('hole', 'thread_hole'):
            return _hole_counter(params, method)
    if method in _LIBRARY_METHODS:
        return ''
    if method == 'cut_sweep' or (
            kind == 'sweep' and params.get('hollow') and method != 'sweep'):
        return 'CutSweep'
    if method == 'sweep':
        return 'Sweep'
    if method in _METHOD_PREFIX:
        return _METHOD_PREFIX[method]
    if kind:
        return auto_prefix(kind)
    return ''


def features_in_use(part) -> tuple:
    """``(name, kind, counter)`` for every source row, in tree order.

    Internal sketches and sibling cuts are left out: they are not
    calls in the file. ``counter`` is the prefix the zip uses
    (``Boss``, ``Hole_M8``, ``CutSweep``, ``sketch``). ``''`` means
    the node is real but its counter is not one call per node.
    ``None`` is no part yet. A ``(name, kind)`` pair from an older
    caller still works: the counter is read off the kind.
    """
    if part is None:
        return ()
    features = getattr(part, 'features', None)
    if not features:
        return ()
    rows = []
    for feature in features:
        counter = classify_counter(feature)
        if counter is None:
            continue
        rows.append((
            str(getattr(feature, 'name', '') or ''),
            getattr(feature, 'kind', None),
            counter,
        ))
    return tuple(rows)


def _wizard_sibling_parent(feature, live_bases) -> Optional[str]:
    """The live wizard parent that created ``feature``, or None.

    Provenance is ``hole_role`` / ``port_role`` on the sibling, plus
    a name the hole or SAE-port wizard derives from a live parent.
    A user-authored feature that happens to be named
    ``Pad_counterbore`` has neither role and is left out.
    """
    params = getattr(feature, 'params', None) or {}
    role = params.get('hole_role')
    if role not in ('counterbore', 'countersink'):
        if params.get('port_role') != 'counterbore':
            return None
    name = getattr(feature, 'name', None)
    if not isinstance(name, str) or not name:
        return None
    for base in live_bases:
        if name in derived_companion_names(base):
            return base
    return None


def rename_taken_names(part) -> tuple:
    """``features_in_use`` plus siblings the hole / SAE-port wizard created.

    Sibling cuts are not source calls, so :func:`features_in_use`
    leaves them out. Each extra is ``(name, None, None, parent)``:
    ``parent`` is the live feature whose wizard registered that
    sibling. ``apply_rename`` rewrites those names only when they
    appear here as wizard-marked rows. A user-named
    ``Pad_counterbore`` is a source row, not a wizard sibling, and
    is not marked.
    """
    live = list(features_in_use(part))
    seen = {row[0] for row in live}
    extras = []
    for feature in getattr(part, 'features', None) or ():
        name = getattr(feature, 'name', None)
        if not isinstance(name, str) or name in seen:
            continue
        parent = _wizard_sibling_parent(feature, seen)
        if parent is None:
            continue
        extras.append((name, None, None, parent))
        seen.add(name)
    return tuple(live) + tuple(extras)


def feature_name_message(
    names: Sequence[str],
    proposed,
    *,
    current: Optional[str] = None,
    allow_blank: bool = False,
) -> Optional[str]:
    """The inline refusal, or None when the name may be applied.

    ``current`` is the feature's present name. Proposing that exact
    string is allowed — a rename to the name the row already has is
    a no-op, including when another row shares it.

    A completely empty string is allowed when ``allow_blank`` is set.
    Place dialogs use that for "leave it blank and let the kernel
    auto-name". Whitespace that is not empty is still a refusal.
    Create and rename both refuse a name some other feature has.

    ``names`` is compared with ``==``. One occurrence of ``current``
    is the feature being renamed and is not a collision with itself.
    A name some other feature already has is
    :func:`~kenforma.part.feature_names.proposed_name_clash`, which
    uses :data:`DUPLICATE_FEATURE_NAME_SENTENCE`.
    """
    text = '' if proposed is None else str(proposed)
    if current is not None and text == str(current):
        return None
    if text == '' and allow_blank:
        return None
    if text.strip() == '':
        return EMPTY_FEATURE_NAME
    return proposed_name_clash(names, text, current=current)
