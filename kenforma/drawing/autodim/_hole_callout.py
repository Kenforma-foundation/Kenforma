"""
kenforma.drawing.autodim._hole_callout
======================================
Suggest dimensions writes one nX ``HoleCallout`` for identical wizard
holes, on the view that looks into the entry face.

A bore that receives that callout, including one that already has a
hand-written or Mark-as ``HoleCallout``, gets no diametral dimension.
Position dimensions are the baseline rule's job and stay.

The entry direction is the bore's catalog axis, signed by the feature's
sketch plane and cut direction. ``Part.hole`` does not stamp an axis
param, and this module does not add one. That signed direction is part
of the group key.

A view where the bore circle is hidden is not a candidate. This PR
does not read hidden-line (HLR) visibility, so the rule is geometric.
A principal view is a hole-callout candidate only if it looks along
the hole axis from the entry side (blind holes), or from either side
(through holes). Section and Detail views are never candidates. An
HLR version is a later unit.
"""

from __future__ import annotations

from dataclasses import dataclass


# Outward normal of the entry face → the principal view that looks at it.
# Look direction is the opposite of that normal, matching
# ``PROJECTION_DIRECTIONS`` (front looks in −Y, so a +Y face is front).
_ENTRY_VIEW = {
    (0.0, 0.0, 1.0): 'top',
    (0.0, 0.0, -1.0): 'bottom',
    (0.0, 1.0, 0.0): 'front',
    (0.0, -1.0, 0.0): 'back',
    (1.0, 0.0, 0.0): 'left',
    (-1.0, 0.0, 0.0): 'right',
}

_PRINCIPAL = frozenset(_ENTRY_VIEW.values())
_NOT_PRINCIPAL = frozenset({'SectionView', 'DetailView'})
# The other principal view that looks along the same axis.
_OPPOSITE_VIEW = {
    'top': 'bottom',
    'bottom': 'top',
    'front': 'back',
    'back': 'front',
    'left': 'right',
    'right': 'left',
}

# Role cuts ``Part.hole`` registers beside the bore. Their walls are
# not the bore, and the callout already letters their diameter.
_SIBLING_ROLES = ('counterbore', 'countersink', 'spotface')


@dataclass(frozen=True)
class HoleCalloutPlan:
    intents: tuple
    skip_faces: frozenset


def choose_entry_view(views, entry_normal, *, through=False) -> str | None:
    """Principal view that looks along the hole axis.

    ``entry_normal`` is the entry face's outward normal. A blind hole
    is a candidate only from that entry side. A through hole is a
    candidate from either side; the entry side wins when both are on
    the sheet. Section and Detail views are never candidates. This is
    geometric: hidden-line removal is a later unit.
    """
    preferred = _ENTRY_VIEW.get(_snap(_unit(entry_normal)))
    available = []
    for view in views:
        if not _is_principal_view(view):
            continue
        name = _view_name(view)
        if name:
            available.append(name)
    if preferred and preferred in available:
        return preferred
    if through and preferred:
        other = _OPPOSITE_VIEW[preferred]
        if other in available:
            return other
    return None


def plan_hole_callouts(features, views, *, existing=(), drawing_var='d',
                       view_var_map=None, cylinders=(), sketches=None,
                       catalog_bbox=None, units='mm') -> HoleCalloutPlan:
    """Group identical wizard bores into one callout intent each.

    ``units`` is accepted and ignored: snippets inherit the drawing's
    ``DimUnits`` and no longer emit ``units=``.
    """
    del units
    from kenforma.drawing.autodim._rules import (
        DimensionIntent, _compute_diametral_pos,
    )

    view_var_map = view_var_map or {}
    sketches = sketches or {}
    holes = [f for f in features if is_wizard_bore(f)]
    existing_by_name = _existing_by_feature(existing)
    groups: dict = {}
    for feature in holes:
        key = _group_key(feature, cylinders=cylinders, sketches=sketches)
        groups.setdefault(key, []).append(feature)

    intents = []
    skip = set()
    slots: dict = {}
    bbox = catalog_bbox or (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
    for members in groups.values():
        suppressed = any(
            existing_by_name.get(_feature_name(m), 0) > 1 for m in members
        )
        if suppressed:
            for member in members:
                _remember_skip(skip, _feature_name(member))
            continue
        kept = [
            m for m in members
            if existing_by_name.get(_feature_name(m), 0) != 1
        ]
        for member in members:
            if _feature_name(member) in existing_by_name:
                _remember_skip(skip, _feature_name(member))
        if not kept:
            continue
        kept.sort(key=_feature_name)
        representative = kept[0]
        entry = _entry_normal(
            representative, cylinders=cylinders, sketches=sketches)
        through = bool((representative.params or {}).get('hole_through'))
        view_name = choose_entry_view(views, entry, through=through)
        if view_name is None:
            continue
        view_var = _var_for(views, view_name, view_var_map)
        view = _principal_named(views, view_name)
        slot = slots.get(view_var, 0)
        slots[view_var] = slot + 1
        pos = _compute_diametral_pos(
            catalog_bbox=bbox, view=view, slot_index=slot)
        count = len(kept)
        code = _callout_code(
            drawing_var=drawing_var,
            view_var=view_var,
            name=_feature_name(representative),
            pos=pos,
            count=count,
        )
        intents.append(DimensionIntent(
            kind='hole_callout',
            feature_refs=(f'{_feature_name(representative)}.wall',),
            view_name=view_var,
            priority=1,
            suggested_pos=(float(pos[0]), float(pos[1])),
            rationale=(
                f'{count}× {_feature_name(representative)} '
                f'on {view_name}'
            ),
            suggested_code=code,
        ))
        for member in kept:
            _remember_skip(skip, _feature_name(member))
    return HoleCalloutPlan(intents=tuple(intents), skip_faces=frozenset(skip))


def hole_callout_plan(part, drawing, *, drawing_var='d', view_var_map=None,
                      catalog=None) -> HoleCalloutPlan:
    features = list(getattr(part, '_features', None) or ())
    views = list(getattr(drawing, 'views', None) or ())
    existing = list(getattr(drawing, 'annotations', None) or ())
    cylinders = tuple(getattr(catalog, 'cylinders', ()) or ())
    return plan_hole_callouts(
        features, views, existing=existing, drawing_var=drawing_var,
        view_var_map=view_var_map, cylinders=cylinders,
        sketches=_sketches_of(part),
        catalog_bbox=getattr(catalog, 'bbox', None),
    )


def is_wizard_bore(feature) -> bool:
    """True for a ``Part.hole`` bore, not a counterbore or countersink sibling."""
    params = getattr(feature, 'params', None) or {}
    if not params.get('hole_kind'):
        return False
    return params.get('hole_role') in (None, 'bore')


def wizard_bore_face_names(part) -> set:
    """``.wall`` / ``.bore`` names of ``part.hole`` bores."""
    names = set()
    features = getattr(part, '_features', None) or ()
    for feature in features:
        if not is_wizard_bore(feature):
            continue
        names.add(f'{feature.name}.wall')
        names.add(f'{feature.name}.bore')
    return names


def _feature_name(feature) -> str:
    return str(getattr(feature, 'name', '') or '')


def _group_key(feature, *, cylinders=(), sketches=None):
    """What the callout prints, plus the face it enters.

    Depth is part of a blind callout and not of ``THRU``. Two through
    holes in slabs of different thickness letter the same text.
    """
    params = feature.params or {}
    through = bool(params.get('hole_through'))
    depth = None if through else _round(params.get('hole_depth_si'))
    entry = _snap(_entry_normal(
        feature, cylinders=cylinders, sketches=sketches))
    return (
        params.get('hole_kind'),
        params.get('thread_spec'),
        params.get('thread_hand') or 'right',
        through,
        depth,
        _round(params.get('hole_diameter_si')),
        _round(params.get('hole_counterbore_dia_si')),
        _round(params.get('hole_counterbore_depth_si')),
        _round(params.get('hole_countersink_dia_si')),
        _round(params.get('hole_countersink_angle_deg')),
        _round(params.get('hole_spotface_dia_si')),
        _round(params.get('hole_spotface_depth_si')),
        entry,
    )


def _entry_normal(feature, *, cylinders=(), sketches=None):
    """Outward normal of the face the hole enters.

    The catalog cylinder axis is unsigned. The sketch plane and the
    cut direction (``'-Z'`` along the plane's negative normal) pick
    the entry side. No ``hole_axis`` param.
    """
    signed = _entry_from_plane(feature, sketches or {})
    axis = _cylinder_axis(feature, cylinders)
    if signed is not None:
        return signed
    if axis is not None:
        return axis
    return (0.0, 0.0, 1.0)


def _entry_from_plane(feature, sketches):
    plane = _plane_of(feature, sketches)
    if plane is None:
        return None
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    frame = sketch_plane_frame(plane)
    if frame is None:
        return None
    normal = _unit(frame.normal)
    direction = str((getattr(feature, 'params', None) or {}).get(
        'direction') or '-Z').strip()
    # '+…' cuts along the plane normal, so the tool enters the
    # opposite face. The default '-Z' enters the face the plane sits on.
    if direction.startswith('+'):
        return tuple(-component for component in normal)
    return normal


def _plane_of(feature, sketches):
    params = getattr(feature, 'params', None) or {}
    if params.get('plane') is not None:
        return params.get('plane')
    sketch = sketches.get(params.get('sketch'))
    if sketch is None:
        return None
    stored = getattr(sketch, 'params', None) or {}
    return stored.get('plane_obj') or stored.get('plane')


def _cylinder_axis(feature, cylinders):
    name = _feature_name(feature)
    wanted = {f'{name}.wall', f'{name}.bore'}
    for cyl in cylinders or ():
        faces = set(getattr(cyl, 'named_faces', ()) or ())
        if faces & wanted:
            axis = getattr(cyl, 'axis', None)
            if axis:
                return _unit(axis)
    return None


def _sketches_of(part) -> dict:
    found = {}
    for feature in getattr(part, '_features', None) or ():
        if getattr(feature, 'kind', '') == 'sketch':
            found[feature.name] = feature
    return found


def _remember_skip(skip: set, name: str) -> None:
    skip.add(f'{name}.wall')
    skip.add(f'{name}.bore')
    for role in _SIBLING_ROLES:
        skip.add(f'{name}_{role}.wall')
        skip.add(f'{name}_{role}.bore')


def _callout_code(*, drawing_var, view_var, name, pos, count) -> str:
    """Multi-line snippet. ``_regenerate_snippet`` rewrites the ``pos=`` line.

    No ``units=``: the pasted callout inherits the drawing's
    ``DimUnits``. Existing ``.kendraw`` files that already name
    ``units=`` keep that keyword; this planner does not rewrite them.
    """
    return (
        f'{drawing_var}.annotate(HoleCallout.of(\n'
        f'    {view_var}, {name!r},\n'
        f'    pos=({pos[0]:.3f}, {pos[1]:.3f}),\n'
        f'    count={count},\n'
        f'))'
    )


def _existing_by_feature(annotations) -> dict:
    from kenforma.drawing.annotation.hole_callout import HoleCallout

    found = {}
    for ann in annotations:
        if not isinstance(ann, HoleCallout):
            continue
        name = _callout_feature_name(ann)
        if not name:
            continue
        count = int(getattr(ann, 'count', 1) or 1)
        found[str(name)] = max(found.get(str(name), 0), count)
    return found


def _callout_feature_name(ann) -> str:
    feature = getattr(ann, 'feature', None)
    if isinstance(feature, str):
        return feature
    if isinstance(feature, dict):
        named = feature.get('name') or feature.get('feature_name')
        if named:
            return str(named)
    else:
        named = getattr(feature, 'name', None)
        if named:
            return str(named)
    circle = getattr(ann, 'circle', None)
    ident = getattr(getattr(circle, 'geom_ref', None), 'identifier', '') or ''
    for suffix in ('.wall', '.bore'):
        if ident.endswith(suffix):
            return ident[: -len(suffix)]
    return ''


def _is_principal_view(view) -> bool:
    if any(cls.__name__ in _NOT_PRINCIPAL for cls in type(view).__mro__):
        return False
    return _view_name(view) in _PRINCIPAL


def _view_name(view) -> str:
    if isinstance(view, str):
        return view
    return str(getattr(view, 'projection', '') or getattr(view, 'name', '') or '')


def _principal_named(views, view_name):
    for view in views:
        if _is_principal_view(view) and _view_name(view) == view_name:
            return view
    return None


def _var_for(views, view_name, view_var_map) -> str:
    from kenforma.drawing.autodim._rules import _fallback_view_var

    for index, view in enumerate(views):
        if _is_principal_view(view) and _view_name(view) == view_name:
            return view_var_map.get(id(view), _fallback_view_var(index))
    return _fallback_view_var(0)


def _round(value):
    if value is None:
        return None
    try:
        return round(float(value), 9)
    except (TypeError, ValueError):
        return None


def _unit(vector):
    x, y, z = (float(vector[0]), float(vector[1]), float(vector[2]))
    mag = (x * x + y * y + z * z) ** 0.5
    if mag < 1e-12:
        return (0.0, 0.0, 1.0)
    return (x / mag, y / mag, z / mag)


def _snap(vector):
    snapped = []
    for value in vector:
        if abs(value) < 1e-6:
            snapped.append(0.0)
        elif abs(abs(value) - 1.0) < 1e-6:
            snapped.append(1.0 if value > 0 else -1.0)
        else:
            snapped.append(value)
    return tuple(snapped)
