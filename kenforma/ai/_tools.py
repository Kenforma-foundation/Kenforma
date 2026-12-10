"""
kenforma.ai._tools
==================
The CAD tool registry the JARVIS-class loop executes against a
``Part`` (or an ``Assembly``, for component patterns and mates).

The provider registry was removed before the public release
(2026-09-26). This file maps a *tool name* to a handler that mutates
or inspects an in-memory part. It does not construct a model client.

Handlers take a ``Part`` or ``Assembly`` plus JSON-shaped keyword
arguments (numbers and strings). They wrap lengths in the target's
unit — or an explicit ``unit`` argument — before they touch
``Sketch`` / ``Part`` / ``Assembly``, so a tool call cannot smuggle
a bare float past the strict-units boundary.

No free Python interpreter is a tool (docs/jarvis-tool-loop-2026-09-13.md §2). Adding a tool is a ToolSpec and a test.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Optional

from kenforma.ai._inspect import inspect_part
from kenforma.geometry import FaceNotActiveError
from kenforma.units import cm, degree, ft, inch, meter, mm, radian


class UnknownToolError(ValueError):
    """``ToolRegistry.execute`` was given a name nothing is registered under."""


#: Length names a tool call may spell. Unknown names raise.
_LENGTH_UNITS = {
    'mm': mm,
    'millimeter': mm,
    'millimetre': mm,
    'cm': cm,
    'centimeter': cm,
    'm': meter,
    'meter': meter,
    'metre': meter,
    'inch': inch,
    'in': inch,
    'ft': ft,
    'foot': ft,
}


_PLANES = {
    'xy': 'XY_plane',
    'xy_plane': 'XY_plane',
    'xz': 'XZ_plane',
    'xz_plane': 'XZ_plane',
    'yz': 'YZ_plane',
    'yz_plane': 'YZ_plane',
}


#: Angle names a tool call may spell. Same closed set as lengths —
#: unknown names raise rather than being read as ambient.
_ANGLE_UNITS = {
    'deg': degree,
    'degree': degree,
    'degrees': degree,
    'rad': radian,
    'radian': radian,
    'radians': radian,
}


#: Principal axes a revolve or circular pattern may name.
_AXES = {
    'x': 'X',
    'y': 'Y',
    'z': 'Z',
}


#: House-inventory names after centered that are not first-class
#: JARVIS tools. Assembly / AIDL aliases, not Sketch residuals.
INVENTED_CONSTRAIN_AFTER_CENTERED = frozenset({
    'constrain_below',
    'constrain_right_of',
    'constrain_in_front',
    'constrain_behind',
    'constrain_wider',
    'constrain_shorter',
    'constrain_contains',
    'constrain_centered_with',
    'constrain_horizontally_centered',
    'constrain_vertically_centered',
    'constrain_on_front',
    'constrain_atop',
    'constrain_transversely_aligned',
    'constrain_aligned_with',
    'constrain_inside_with',
    'constrain_contains_with',
})


#: Linear-pattern directions. Bare X/Y/Z mean the positive side.
_DIRECTIONS = {
    '+x': '+X',
    '-x': '-X',
    '+y': '+Y',
    '-y': '-Y',
    '+z': '+Z',
    '-z': '-Z',
    'x': '+X',
    'y': '+Y',
    'z': '+Z',
}


#: Canonical ``PartInstance.face`` names. Distinct from ``_DIRECTIONS``:
#: a mate face is ``+X`` / ``-Z``, never a bare ``X`` (that is an axis).
_FACE_NAMES = {
    '+x': '+X',
    '-x': '-X',
    '+y': '+Y',
    '-y': '-Y',
    '+z': '+Z',
    '-z': '-Z',
}


@dataclass(frozen=True)
class ToolSpec:
    """One CAD tool the planner may call.

    ``input_schema`` is the JSON-schema object ``Provider.chat`` already
    accepts on each tool dict. ``handler`` is ``(part, **arguments)``
    and must return a JSON-shaped dict. ``mutates`` is documentation
    for a later gym, not a lock — inspect runs after every tool either
    way.
    """

    name: str
    description: str
    input_schema: dict
    handler: Callable
    mutates: bool = False


class ToolRegistry:
    """Name → ``ToolSpec``. Fresh instances, so a test can add one."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        """Register ``spec``, replacing any existing entry of that name."""
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        try:
            return self._tools[name]
        except KeyError:
            raise UnknownToolError(
                f'Unknown CAD tool {name!r}. Available: '
                f'{", ".join(self.names())}.'
            ) from None

    def names(self) -> tuple:
        """Registered tool names, sorted."""
        return tuple(sorted(self._tools))

    def schemas(self) -> list:
        """The ``tools=`` list ``Provider.chat`` expects."""
        return [
            {
                'name': spec.name,
                'description': spec.description,
                'input_schema': spec.input_schema,
            }
            for spec in self._tools.values()
        ]

    def execute(self, part, name: str, arguments: Optional[dict] = None) -> dict:
        """Run ``name`` against ``part`` and return the handler's dict.

        Raises
        ------
        UnknownToolError
            Nothing is registered under ``name``.
        """
        spec = self.get(name)
        return spec.handler(part, **dict(arguments or {}))


def cad_tool_registry() -> ToolRegistry:
    """The builtin CAD tools, on a new registry each call.

    A caller that wants a smaller set builds its own ``ToolRegistry``.
    Tests that register extras start from this and add, so they cannot
    leak into the next test via a module-level dict.
    """
    registry = ToolRegistry()
    for spec in _BUILTIN_SPECS:
        registry.register(spec)
    return registry


# ── Argument helpers ──────────────────────────────────────────────────────────

def _unit_system(target):
    """``Part.units`` or ``Assembly._units``. Refuse a missing system."""
    units = getattr(target, 'units', None)
    if units is not None:
        return units
    units = getattr(target, '_units', None)
    if units is not None:
        return units
    raise ValueError('This target has no unit system.')


def _length_qty(target, value, unit_name: Optional[str] = None):
    """``value`` × an explicit unit, or the target's display length unit."""
    if unit_name is None or unit_name == '':
        return float(value) * _unit_system(target).length
    key = str(unit_name).lower()
    try:
        unit = _LENGTH_UNITS[key]
    except KeyError:
        raise ValueError(
            f'Unknown length unit {unit_name!r}. Known: '
            f'{", ".join(sorted(_LENGTH_UNITS))}.'
        ) from None
    return float(value) * unit


def _plane_of(
    part,
    name: Optional[str],
    offset=None,
    unit: Optional[str] = None,
):
    """XY / XZ / YZ, or an ``offset_plane`` of one when ``offset`` is set.

    A loft needs two sections on different planes. Offset planes are
    not features — ``Part.offset_plane`` returns a ``ReferencePlane``
    — so the offset lives on the sketch call, not a second tool.
    """
    key = 'xy' if not name else str(name).lower().replace(' ', '_')
    try:
        attr = _PLANES[key]
    except KeyError:
        raise ValueError(
            f'Unknown sketch plane {name!r}. Use XY, XZ, or YZ.'
        ) from None
    base = getattr(part, attr)
    if offset is None:
        return base
    return part.offset_plane(base, _length_qty(part, offset, unit))


def _angle_qty(target, value, unit_name: Optional[str] = None):
    """``value`` × an explicit angle unit, or the target's display angle."""
    if unit_name is None or unit_name == '':
        return float(value) * _unit_system(target).angle
    key = str(unit_name).lower()
    try:
        unit = _ANGLE_UNITS[key]
    except KeyError:
        raise ValueError(
            f'Unknown angle unit {unit_name!r}. Known: '
            f'{", ".join(sorted(_ANGLE_UNITS))}.'
        ) from None
    return float(value) * unit


def _axis_of(name: Optional[str], *, default: str = 'Z') -> str:
    """Principal axis X / Y / Z. Default ``Z`` matches ``Part.revolve``."""
    raw = default if not name else str(name)
    key = raw.lower().replace(' ', '').replace('+', '').replace('-', '')
    if key.startswith('axis.'):
        key = key[len('axis.'):]
    try:
        return _AXES[key]
    except KeyError:
        raise ValueError(
            f'Unknown axis {name!r}. Use X, Y, or Z.'
        ) from None


def _direction_of(name: Optional[str], *, default: str = '+X') -> str:
    key = default.lower() if not name else str(name).lower().replace(' ', '')
    try:
        return _DIRECTIONS[key]
    except KeyError:
        raise ValueError(
            f'Unknown direction {name!r}. Use +X, -X, +Y, -Y, +Z, or -Z.'
        ) from None


def _as_bool(value, *, name: str, default: Optional[bool] = None) -> bool:
    """JSON boolean only. A string or number is refused, not coerced."""
    if value is None:
        if default is None:
            raise ValueError(f'{name} needs a boolean.')
        return default
    if isinstance(value, bool):
        return value
    raise ValueError(f'{name} must be a boolean, got {value!r}.')


def _int_count(value, *, name: str = 'count', minimum: int = 2) -> int:
    try:
        count = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f'{name} must be an integer, got {value!r}.'
        ) from None
    if count != value:
        raise ValueError(f'{name} must be an integer, got {value!r}.')
    if count < minimum:
        raise ValueError(
            f'{name} must be >= {minimum}, got {count}.'
        )
    return count


def _skip_indices(skip) -> list:
    if skip is None:
        return []
    if not isinstance(skip, (list, tuple)):
        raise ValueError('skip must be a list of instance indices.')
    out = []
    for item in skip:
        try:
            index = int(item)
        except (TypeError, ValueError):
            raise ValueError(
                f'skip entries must be integers, got {item!r}.'
            ) from None
        if index != item:
            raise ValueError(
                f'skip entries must be integers, got {item!r}.'
            )
        out.append(index)
    return out


def _feature_of(part, name: str):
    from kenforma.part.feature_names import (
        AmbiguousFeatureName, ambiguous_name_message, ranked_face_stems,
    )
    try:
        node = part.get_feature(name)
    except AmbiguousFeatureName as exc:
        raise ValueError(ambiguous_name_message(exc)) from exc
    if node is None:
        stems = [stem for _feat, stem in ranked_face_stems(part.features)]
        hint = (
            f' Known: {", ".join(stems)}.' if stems
            else ' This part has no features yet.'
        )
        raise ValueError(f'No feature named {name!r}.{hint}')
    return node


def _is_assembly(target) -> bool:
    return (
        hasattr(target, 'instances')
        and hasattr(target, 'pattern')
        and not hasattr(target, 'features')
    )


def _require_part(target, *, method: str):
    if _is_assembly(target):
        raise ValueError(
            f'{method} is a Part tool. Pass a Part, not an Assembly.'
        )
    return target


def _require_assembly(target, *, method: str):
    if not _is_assembly(target):
        raise ValueError(
            f'{method} is an Assembly tool. Pass an Assembly, not a Part.'
        )
    return target


def _instance_of(assembly, name: str):
    for inst in assembly.instances:
        if inst.name == name:
            return inst
    known = [i.name for i in assembly.instances]
    hint = (
        f' Known: {", ".join(known)}.'
        if known
        else ' This assembly has no instances yet.'
    )
    raise ValueError(f'No instance named {name!r}.{hint}')


def _canonical_face_name(name) -> Optional[str]:
    """``+X`` / ``-Z`` or ``None`` if this is not a canonical face."""
    if not isinstance(name, str) or not name.strip():
        return None
    key = name.strip().replace(' ', '')
    return _FACE_NAMES.get(key.lower())


def _canonical_axis_name(name) -> Optional[str]:
    """``X`` / ``Y`` / ``Z`` or ``axis.X``. Does not strip signs — ``+X`` is a face."""
    if not isinstance(name, str) or not name.strip():
        return None
    key = name.strip().replace(' ', '')
    lowered = key.lower()
    if lowered.startswith('axis.'):
        lowered = lowered[len('axis.'):]
    return _AXES.get(lowered)


def _face_ref_of(instance, name, *, method: str):
    """``PartInstance.face`` for face-side mates (distance / parallel / coincident / perpendicular / tangent / hinge / midplane)."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f'{method} needs a face name (+X, -Z, or a named planar face).'
        )
    if _canonical_axis_name(name) and not _canonical_face_name(name):
        raise ValueError(
            f'{name!r} is an axis. {method} takes two faces '
            f'(+X, -Z, or a named planar face), not an axis.'
        )
    resolved = _canonical_face_name(name) or name.strip()
    try:
        return instance.face(resolved)
    except FaceNotActiveError as exc:
        raise ValueError(str(exc)) from exc


def _axis_ref_of(instance, name, *, method: str):
    """``PartInstance.axis`` for ``mate_aligned`` / ``mate_coaxial`` / ``mate_tangent`` (axes only)."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f'{method} needs an axis name (X, axis.X, or a named cylinder).'
        )
    if _canonical_face_name(name) and not _canonical_axis_name(name):
        raise ValueError(
            f'{name!r} is a face. {method} takes two axes '
            f'(X, axis.X, or a named cylinder), not a face.'
        )
    resolved = _canonical_axis_name(name) or name.strip()
    try:
        return instance.axis(resolved)
    except FaceNotActiveError as exc:
        raise ValueError(str(exc)) from exc


def _directed_ref_of(instance, name, *, method: str):
    """Face normal or axis direction for ``mate_angle``.

    Canonical faces (``+Z``) go to ``face``; canonical axes (``X``,
    ``axis.X``) go to ``axis``. Anything else tries a named face,
    then a named cylinder axis — the same two forms
    ``PartInstance.face`` / ``.axis`` already accept.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f'{method} needs a face (+Z) or axis (X / axis.X) name.'
        )
    face_name = _canonical_face_name(name)
    if face_name is not None:
        try:
            return instance.face(face_name)
        except FaceNotActiveError as exc:
            raise ValueError(str(exc)) from exc
    axis_name = _canonical_axis_name(name)
    if axis_name is not None:
        return instance.axis(axis_name)
    raw = name.strip()
    try:
        return instance.face(raw)
    except FaceNotActiveError as exc:
        raise ValueError(str(exc)) from exc
    except ValueError as face_exc:
        try:
            return instance.axis(raw)
        except ValueError:
            raise ValueError(
                f'{method} entity {name!r} is not a face normal or '
                f'axis direction on instance {instance.name!r}.'
            ) from face_exc


def _sketch_of(part, name: str):
    node = part.get_feature(name)
    if node is None or node.kind != 'sketch':
        raise ValueError(
            f'No sketch named {name!r} on this part. '
            f'Call create_sketch first, or pass a new name to '
            f'create_sketch_entity and it will create one.'
        )
    sketch = (node.params or {}).get('sketch')
    if sketch is None:
        raise ValueError(f'Sketch {name!r} has no stored Sketch object.')
    return sketch


def _ensure_sketch(
    part,
    name: str,
    plane: Optional[str] = None,
    offset=None,
    unit: Optional[str] = None,
):
    """Return the named sketch, creating an empty one on ``plane`` if needed."""
    node = part.get_feature(name)
    if node is not None:
        if node.kind != 'sketch':
            raise ValueError(
                f'{name!r} is a {node.kind} feature, not a sketch.'
            )
        sketch = (node.params or {}).get('sketch')
        if sketch is None:
            raise ValueError(f'Sketch {name!r} has no stored Sketch object.')
        return sketch

    plane_obj = _plane_of(part, plane, offset, unit)

    @part.sketch(plane_obj, name=name)
    def _cad_sketch(sk):
        return sk

    return _cad_sketch()


# ── Handlers ──────────────────────────────────────────────────────────────────

def _create_sketch(
    part,
    name: str,
    plane: str = 'XY',
    offset=None,
    unit: Optional[str] = None,
) -> dict:
    if part.get_feature(name) is not None:
        raise ValueError(f'A feature named {name!r} already exists.')
    sketch = _ensure_sketch(part, name, plane, offset, unit)
    node = part.get_feature(name)
    plane_obj = (node.params or {}).get('plane_obj')
    return {
        'name': name,
        'plane': getattr(plane_obj, 'name', plane),
        'plane_offset_si': float(getattr(plane_obj, 'offset', 0.0) or 0.0),
        'n_entities': sketch.n_entities,
    }


def _create_sketch_entity(
    part,
    sketch: str,
    kind: str,
    name: Optional[str] = None,
    plane: str = 'XY',
    offset=None,
    unit: Optional[str] = None,
    x=None,
    y=None,
    x2=None,
    y2=None,
    cx=None,
    cy=None,
    radius=None,
    points=None,
) -> dict:
    sk = _ensure_sketch(part, sketch, plane, offset, unit)
    kind_key = str(kind).lower()
    created: dict

    if kind_key == 'point':
        if x is None or y is None:
            raise ValueError('point requires x and y.')
        entity = sk.point(
            _length_qty(part, x, unit),
            _length_qty(part, y, unit),
            name=name,
        )
        created = {'name': entity.name, 'kind': 'point'}
    elif kind_key == 'line':
        if x is None or y is None or x2 is None or y2 is None:
            raise ValueError('line requires x, y, x2, and y2.')
        start_name = f'{name}_start' if name else None
        end_name = f'{name}_end' if name else None
        start = sk.point(
            _length_qty(part, x, unit),
            _length_qty(part, y, unit),
            name=start_name,
        )
        end = sk.point(
            _length_qty(part, x2, unit),
            _length_qty(part, y2, unit),
            name=end_name,
        )
        entity = sk.line(start, end, name=name)
        created = {'name': entity.name, 'kind': 'line'}
    elif kind_key == 'circle':
        if cx is None or cy is None or radius is None:
            raise ValueError('circle requires cx, cy, and radius.')
        centre_name = f'{name}_centre' if name else None
        centre = sk.point(
            _length_qty(part, cx, unit),
            _length_qty(part, cy, unit),
            name=centre_name,
        )
        entity = sk.circle(
            centre,
            _length_qty(part, radius, unit),
            name=name,
        )
        created = {'name': entity.name, 'kind': 'circle'}
    elif kind_key == 'polyline':
        if not points:
            raise ValueError('polyline requires a non-empty points list.')
        qty_points = []
        for row in points:
            if not isinstance(row, (list, tuple)) or len(row) != 2:
                raise ValueError(
                    'Each polyline point must be a [x, y] pair of numbers.'
                )
            qty_points.append((
                _length_qty(part, row[0], unit),
                _length_qty(part, row[1], unit),
            ))
        entity = sk.polyline(qty_points, name=name)
        created = {'name': entity.name, 'kind': 'polyline'}
    else:
        raise ValueError(
            f'Unknown sketch entity kind {kind!r}. '
            f'Use point, circle, polyline, or line.'
        )

    return {
        'sketch': sketch,
        'created': created,
        'n_entities': sk.n_entities,
    }


def _sketch_entity_of(sketch, name, *, method: str):
    """Named ``Sketch`` entity. Unknown names refuse with the known list."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f'{method} needs an entity name.')
    raw = name.strip()
    if raw in ('origin', 'sk.origin'):
        return sketch.origin
    entity = sketch.get_entity(raw)
    if entity is None:
        known = [
            getattr(e, 'name', '')
            for e in getattr(sketch, 'entities', ())
            if getattr(e, 'name', '')
        ]
        hint = (
            f' Known: {", ".join(known)}.'
            if known
            else ' This sketch has no named entities yet.'
        )
        raise ValueError(f'No entity named {raw!r} on this sketch.{hint}')
    return entity


def _unwrap_sketch_entity(entity):
    """Construction wrappers unwrap to the underlying geom."""
    raw = entity
    while True:
        underlying = getattr(raw, 'underlying', None)
        if underlying is None or underlying is raw:
            break
        raw = underlying
    return raw


def _sketch_entity_kind_name(entity) -> str:
    kind = type(entity).__name__
    if kind.startswith('Sketch'):
        kind = kind[len('Sketch'):].lower() or 'entity'
    else:
        kind = kind.lower() or 'entity'
    return kind


def _require_sketch_point(entity, *, method: str, arg: str):
    """Two-point coincident only. Mixed line/circle is not a residual."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_sketch_line(entity, *, method: str, arg: str, pair: bool = False):
    """Unary H/V or two-line parallel / perpendicular / equal. Point / circle is not a residual."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    takes = 'two lines' if pair else 'a line'
    extra = (
        'Mixed point/circle is not a residual.'
        if pair
        else 'Point/circle is not a residual.'
    )
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes {takes}, not a {kind}. '
        f'{extra}'
    )


def _require_midpoint_point(entity, *, method: str, arg: str):
    """Point-at-line-midpoint: first operand is a point."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a point and a line, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_midpoint_line(entity, *, method: str, arg: str):
    """Point-at-line-midpoint: second operand is a line."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a point and a line, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_sketch_circle(entity, *, method: str, arg: str):
    """Two-circle concentric. Point / line is not a residual."""
    from kenforma.sketch import SketchArc, SketchCircle

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, (SketchCircle, SketchArc)):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two circles, not a {kind}. '
        f'Mixed line/point is not a residual.'
    )


def _require_symmetric_point(entity, *, method: str, arg: str):
    """Two-entity about-line: first / second operand is a point."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points about a line, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_symmetric_about_line(entity, *, method: str, arg: str):
    """Two-entity about-line: about is a line."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points about a line, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_distance_point(entity, *, method: str, arg: str):
    """Two-entity distance: both operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_length_line(entity, *, method: str, arg: str):
    """One-line length: the operand is a line."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a line and a length, not a {kind}. '
        f'Point/circle is not a residual.'
    )


def _require_angle_line(entity, *, method: str, arg: str):
    """Two-line angle: both operands are lines."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two lines and an angle, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_radius_circle(entity, *, method: str, arg: str):
    """One-circle radius: the operand is a circle (or arc)."""
    from kenforma.sketch import SketchArc, SketchCircle

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, (SketchCircle, SketchArc)):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a circle and a radius, not a {kind}. '
        f'Point/line is not a residual.'
    )


def _is_tangent_circle(entity) -> bool:
    from kenforma.sketch import SketchArc, SketchCircle

    return isinstance(
        _unwrap_sketch_entity(entity), (SketchCircle, SketchArc),
    )


def _is_tangent_line(entity) -> bool:
    from kenforma.sketch import SketchLine

    return isinstance(_unwrap_sketch_entity(entity), SketchLine)


def _require_tangent_curve(entity, *, method: str, arg: str):
    """Circle–line or two-circle tangent. Point is not a residual."""
    if _is_tangent_circle(entity) or _is_tangent_line(entity):
        return entity
    kind = _sketch_entity_kind_name(_unwrap_sketch_entity(entity))
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a circle and a line (or two circles), '
        f'not a {kind}. Point / two-line is not a residual.'
    )


def _require_tangent_pair(entity_a, entity_b, *, method: str):
    """Circle–line or two circles. Two lines are not a residual."""
    _require_tangent_curve(entity_a, method=method, arg='entity_a')
    _require_tangent_curve(entity_b, method=method, arg='entity_b')
    if _is_tangent_line(entity_a) and _is_tangent_line(entity_b):
        raise ValueError(
            f'{method} takes a circle and a line (or two '
            f'circles), not two lines. Line-line is not a residual.'
        )
    return entity_a, entity_b


def _require_on_curve_point(entity, *, method: str, arg: str):
    """Point-on-curve: first operand is a point."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a point and a line or circle, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _is_on_curve_curve(entity) -> bool:
    from kenforma.sketch import SketchArc, SketchCircle, SketchLine

    return isinstance(
        _unwrap_sketch_entity(entity),
        (SketchLine, SketchCircle, SketchArc),
    )


def _require_on_curve_curve(entity, *, method: str, arg: str):
    """Point-on-curve: second operand is a line or circle."""
    if _is_on_curve_curve(entity):
        return entity
    kind = _sketch_entity_kind_name(_unwrap_sketch_entity(entity))
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a point and a line or circle, not a {kind}. '
        f'Two-point / polyline is not a residual.'
    )


def _require_horizontally_symmetric_point(entity, *, method: str, arg: str):
    """Two-point horizontally-symmetric: both operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_vertically_symmetric_point(entity, *, method: str, arg: str):
    """Two-point vertically-symmetric: both operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_equal_angle_line(entity, *, method: str, arg: str):
    """Four-line equal-angle: all four operands are lines."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes four lines, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_equal_point_line_distance_point(
    entity, *, method: str, arg: str,
):
    """Two point–line pairs: point operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two point–line pairs, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_equal_point_line_distance_line(
    entity, *, method: str, arg: str,
):
    """Two point–line pairs: line operands are lines."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two point–line pairs, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_length_ratio_line(entity, *, method: str, arg: str):
    """Two-line length ratio: both operands are lines."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two lines and a unitless ratio, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_length_difference_line(entity, *, method: str, arg: str):
    """Two-line length difference: both operands are lines."""
    from kenforma.sketch import SketchLine

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchLine):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two lines and a non-zero length '
        f'difference, not a {kind}. '
        f'Mixed point/circle is not a residual.'
    )


def _require_fixed_point(entity, *, method: str, arg: str):
    """Unary fixed point: the operand is a point."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes a point, not a {kind}. '
        f'Line/circle is not a residual.'
    )


def _require_above_point(entity, *, method: str, arg: str):
    """Two-point above: both operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _require_left_of_point(entity, *, method: str, arg: str):
    """Two-point left_of: both operands are points."""
    from kenforma.sketch import SketchPoint

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, SketchPoint):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two points, not a {kind}. '
        f'Mixed line/circle is not a residual.'
    )


def _is_taller_line(entity) -> bool:
    from kenforma.sketch import SketchLine

    return isinstance(_unwrap_sketch_entity(entity), SketchLine)


def _is_taller_circle(entity) -> bool:
    from kenforma.sketch import SketchArc, SketchCircle

    return isinstance(
        _unwrap_sketch_entity(entity), (SketchCircle, SketchArc),
    )


def _require_taller_entity(entity, *, method: str, arg: str):
    """Two-line or two-circle taller: operand is a line or circle."""
    if _is_taller_line(entity) or _is_taller_circle(entity):
        return entity
    kind = _sketch_entity_kind_name(_unwrap_sketch_entity(entity))
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two lines or two circles, not a {kind}. '
        f'Point / mixed is not a residual.'
    )


def _require_taller_pair(entity_a, entity_b, *, method: str):
    """Two lines or two circles. Mixed / point is not a residual."""
    _require_taller_entity(entity_a, method=method, arg='entity_a')
    _require_taller_entity(entity_b, method=method, arg='entity_b')
    if _is_taller_line(entity_a) != _is_taller_line(entity_b):
        raise ValueError(
            f'{method} takes two lines or two circles, not a mixed pair. '
            f'Mixed line/circle is not a residual.'
        )
    return entity_a, entity_b


def _require_inside_circle(entity, *, method: str, arg: str):
    """Two-circle inside: both operands are circles."""
    from kenforma.sketch import SketchArc, SketchCircle

    raw = _unwrap_sketch_entity(entity)
    if isinstance(raw, (SketchCircle, SketchArc)):
        return entity
    kind = _sketch_entity_kind_name(raw)
    raise ValueError(
        f'{arg} {getattr(entity, "name", "")!r} is a {kind}. '
        f'{method} takes two circles, not a {kind}. '
        f'Line / point / mixed is not a residual.'
    )


def _require_centered_pair(entity_a, entity_b, *, method: str):
    """Two lines or two circles. Mixed / point is not a residual."""
    _require_taller_entity(entity_a, method=method, arg='entity_a')
    _require_taller_entity(entity_b, method=method, arg='entity_b')
    if _is_taller_line(entity_a) != _is_taller_line(entity_b):
        raise ValueError(
            f'{method} takes two lines or two circles, not a mixed pair. '
            f'Mixed line/circle is not a residual.'
        )
    return entity_a, entity_b


def _constrain_coincident(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch points coincident.

    Same call as ``Sketch.coincident`` plus ``Sketch.constrain``.
    Both sides are points — a line, circle, or polyline is refused.
    Inspect records ``kind: coincident`` on the sketch row. Does
    not run the solver.
    """
    part = _require_part(part, method='constrain_coincident')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_coincident')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_coincident')
    _require_sketch_point(ref_a, method='constrain_coincident', arg='entity_a')
    _require_sketch_point(ref_b, method='constrain_coincident', arg='entity_b')
    sk.constrain(sk.coincident(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'coincident',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_horizontal(
    part,
    sketch: str,
    entity: str,
) -> dict:
    """Hold a named sketch line horizontal.

    Same call as ``Sketch.horizontal`` plus ``Sketch.constrain``.
    The operand is a line — a point, circle, or polyline is refused.
    Residual is ``ay − by`` (start y equals end y). Inspect records
    ``kind: horizontal`` on the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_horizontal')
    sk = _sketch_of(part, sketch)
    ref = _sketch_entity_of(sk, entity, method='constrain_horizontal')
    _require_sketch_line(ref, method='constrain_horizontal', arg='entity')
    sk.constrain(sk.horizontal(ref))
    return {
        'sketch': sketch,
        'kind': 'horizontal',
        'entity': ref.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_vertical(
    part,
    sketch: str,
    entity: str,
) -> dict:
    """Hold a named sketch line vertical.

    Same call as ``Sketch.vertical`` plus ``Sketch.constrain``.
    The operand is a line — a point, circle, or polyline is refused.
    Residual is ``ax − bx`` (start x equals end x). Inspect records
    ``kind: vertical`` on the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_vertical')
    sk = _sketch_of(part, sketch)
    ref = _sketch_entity_of(sk, entity, method='constrain_vertical')
    _require_sketch_line(ref, method='constrain_vertical', arg='entity')
    sk.constrain(sk.vertical(ref))
    return {
        'sketch': sketch,
        'kind': 'vertical',
        'entity': ref.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_parallel(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch lines parallel.

    Same call as ``Sketch.parallel`` plus ``Sketch.constrain``.
    Both sides are lines — a point, circle, or polyline is refused.
    Residual is ``da_x·db_y − da_y·db_x`` (2D cross of directions).
    Inspect records ``kind: parallel`` on the sketch row. Does
    not run the solver.
    """
    part = _require_part(part, method='constrain_parallel')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_parallel')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_parallel')
    _require_sketch_line(
        ref_a, method='constrain_parallel', arg='entity_a', pair=True,
    )
    _require_sketch_line(
        ref_b, method='constrain_parallel', arg='entity_b', pair=True,
    )
    sk.constrain(sk.parallel(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'parallel',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_perpendicular(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch lines perpendicular.

    Same call as ``Sketch.perpendicular`` plus ``Sketch.constrain``.
    Both sides are lines — a point, circle, or polyline is refused.
    Residual is ``da_x·db_x + da_y·db_y`` (2D dot of directions).
    Inspect records ``kind: perpendicular`` on the sketch row. Does
    not run the solver.
    """
    part = _require_part(part, method='constrain_perpendicular')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_perpendicular')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_perpendicular')
    _require_sketch_line(
        ref_a, method='constrain_perpendicular', arg='entity_a', pair=True,
    )
    _require_sketch_line(
        ref_b, method='constrain_perpendicular', arg='entity_b', pair=True,
    )
    sk.constrain(sk.perpendicular(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'perpendicular',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_equal(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch lines equal-length.

    Same call as ``Sketch.equal`` plus ``Sketch.constrain``.
    Both sides are lines — a point, circle, or polyline is refused.
    Residual is ``len2_a − len2_b`` (squared lengths). Inspect
    records ``kind: equal`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_equal')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_equal')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_equal')
    _require_sketch_line(
        ref_a, method='constrain_equal', arg='entity_a', pair=True,
    )
    _require_sketch_line(
        ref_b, method='constrain_equal', arg='entity_b', pair=True,
    )
    sk.constrain(sk.equal(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'equal',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_midpoint(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold a named sketch point at a named line's midpoint.

    Same call as ``Sketch.midpoint`` plus ``Sketch.constrain``.
    ``entity_a`` is a point and ``entity_b`` is a line — mixed
    line/circle or two points is refused. Residual is
    ``px − (ax+bx)/2, py − (ay+by)/2``. Inspect records
    ``kind: midpoint`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_midpoint')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_midpoint')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_midpoint')
    _require_midpoint_point(
        ref_a, method='constrain_midpoint', arg='entity_a',
    )
    _require_midpoint_line(
        ref_b, method='constrain_midpoint', arg='entity_b',
    )
    sk.constrain(sk.midpoint(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'midpoint',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_concentric(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch circles concentric.

    Same call as ``Sketch.concentric`` plus ``Sketch.constrain``.
    Both sides are circles — a point, line, or polyline is refused.
    Residual is ``ax − bx, ay − by`` (shared centre; radii are
    not this residual). Inspect records ``kind: concentric`` on
    the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_concentric')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_concentric')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_concentric')
    _require_sketch_circle(
        ref_a, method='constrain_concentric', arg='entity_a',
    )
    _require_sketch_circle(
        ref_b, method='constrain_concentric', arg='entity_b',
    )
    sk.constrain(sk.concentric(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'concentric',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_symmetric(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    about: str,
) -> dict:
    """Hold two named sketch points symmetric about a named line.

    Same call as ``Sketch.symmetric`` plus ``Sketch.constrain``.
    ``entity_a`` / ``entity_b`` are points and ``about`` is a line —
    a line, circle, or polyline as either entity, or a point,
    circle, or polyline as the about-line, is refused. Residual is
    ``(mx − lx1)·ldy − (my − ly1)·ldx, (bx − ax)·ldx + (by − ay)·ldy``
    (midpoint of AB on the about-line; AB ⊥ about). Inspect records
    ``kind: symmetric`` on the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_symmetric')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_symmetric')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_symmetric')
    ref_about = _sketch_entity_of(sk, about, method='constrain_symmetric')
    _require_symmetric_point(
        ref_a, method='constrain_symmetric', arg='entity_a',
    )
    _require_symmetric_point(
        ref_b, method='constrain_symmetric', arg='entity_b',
    )
    _require_symmetric_about_line(
        ref_about, method='constrain_symmetric', arg='about',
    )
    sk.constrain(sk.symmetric(ref_a, ref_b, ref_about))
    return {
        'sketch': sketch,
        'kind': 'symmetric',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'about': ref_about.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_distance(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    distance=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold two named sketch points a declared distance apart.

    Same call as ``Sketch.distance`` plus ``Sketch.constrain``
    (``sk.distance(a, b) == value``). Both sides are points — a
    line, circle, or polyline is refused. Residual is
    ``dx² + dy² − target²``. A missing value is not a residual.
    Inspect records ``kind: distance`` on the sketch row. Does
    not run the solver.
    """
    part = _require_part(part, method='constrain_distance')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_distance')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_distance')
    _require_distance_point(
        ref_a, method='constrain_distance', arg='entity_a',
    )
    _require_distance_point(
        ref_b, method='constrain_distance', arg='entity_b',
    )
    if distance is None:
        raise ValueError(
            'constrain_distance takes two points and a distance. '
            'A missing value is not a residual.'
        )
    qty = _length_qty(part, distance, unit)
    sk.constrain(sk.distance(ref_a, ref_b) == qty)
    return {
        'sketch': sketch,
        'kind': 'distance',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'distance_si': float(qty.to_base_units().magnitude),
        'n_constraints': sk.n_constraints,
    }


def _constrain_length(
    part,
    sketch: str,
    entity: str,
    length=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold a named sketch line a declared length.

    Same call as ``Sketch.length`` plus ``Sketch.constrain``
    (``sk.length(line) == value``). The operand is a line — a
    point, circle, or polyline is refused. Residual is
    ``(bx − ax)² + (by − ay)² − target²``. A missing value is
    not a residual. Inspect records ``kind: length`` on the
    sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_length')
    sk = _sketch_of(part, sketch)
    ref = _sketch_entity_of(sk, entity, method='constrain_length')
    _require_length_line(ref, method='constrain_length', arg='entity')
    if length is None:
        raise ValueError(
            'constrain_length takes a line and a length. '
            'A missing value is not a residual.'
        )
    qty = _length_qty(part, length, unit)
    sk.constrain(sk.length(ref) == qty)
    return {
        'sketch': sketch,
        'kind': 'length',
        'entity': ref.name,
        'length_si': float(qty.to_base_units().magnitude),
        'n_constraints': sk.n_constraints,
    }


def _constrain_angle(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    angle=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold two named sketch lines a declared angle apart.

    Same call as ``Sketch.angle`` plus ``Sketch.constrain``
    (``sk.angle(a, b) == value``). Both sides are lines — a
    point, circle, or polyline is refused. Residual is
    ``(da_x·db_y − da_y·db_x)·cos(θ) − (da_x·db_x + da_y·db_y)·sin(θ)``.
    A missing value is not a residual. Unary from-+X is not
    this leftover. Inspect records ``kind: angle`` on the
    sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_angle')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_angle')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_angle')
    _require_angle_line(ref_a, method='constrain_angle', arg='entity_a')
    _require_angle_line(ref_b, method='constrain_angle', arg='entity_b')
    if angle is None:
        raise ValueError(
            'constrain_angle takes two lines and an angle. '
            'A missing value is not a residual.'
        )
    qty = _angle_qty(part, angle, unit)
    sk.constrain(sk.angle(ref_a, ref_b) == qty)
    return {
        'sketch': sketch,
        'kind': 'angle',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'angle_rad': float(qty.to_base_units().magnitude),
        'n_constraints': sk.n_constraints,
    }


def _constrain_radius(
    part,
    sketch: str,
    entity: str,
    radius=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold a named sketch circle a declared radius.

    Same call as ``Sketch.radius`` plus ``Sketch.constrain``
    (``sk.radius(circle) == value``). The operand is a circle
    (or arc) — a point, line, or polyline is refused. Residual
    is ``r − target``. A missing value is not a residual.
    Inspect records ``kind: radius`` on the sketch row. Does
    not run the solver.
    """
    part = _require_part(part, method='constrain_radius')
    sk = _sketch_of(part, sketch)
    ref = _sketch_entity_of(sk, entity, method='constrain_radius')
    _require_radius_circle(ref, method='constrain_radius', arg='entity')
    if radius is None:
        raise ValueError(
            'constrain_radius takes a circle and a radius. '
            'A missing value is not a residual.'
        )
    qty = _length_qty(part, radius, unit)
    sk.constrain(sk.radius(ref) == qty)
    return {
        'sketch': sketch,
        'kind': 'radius',
        'entity': ref.name,
        'radius_si': float(qty.to_base_units().magnitude),
        'n_constraints': sk.n_constraints,
    }


def _constrain_tangent(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold a named sketch circle tangent to a line (or two circles).

    Same call as ``Sketch.tangent`` plus ``Sketch.constrain``.
    The pair is a circle (or arc) and a line, or two circles —
    a point, two lines, or a polyline is refused. Residual is
    ``dist² − r²`` (circle–line) or ``d² − (r1 + r2)²``
    (two-circle, external). Inspect records ``kind: tangent``
    on the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_tangent')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_tangent')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_tangent')
    _require_tangent_pair(ref_a, ref_b, method='constrain_tangent')
    sk.constrain(sk.tangent(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'tangent',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_on_curve(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold a named sketch point on a named line or circle.

    Same call as ``Sketch.on_curve`` plus ``Sketch.constrain``.
    ``entity_a`` is a point and ``entity_b`` is a line or
    circle (or arc) — a line or circle as the point, or a
    point or polyline as the curve, is refused. Residual is
    ``(px − ax)(by − ay) − (py − ay)(bx − ax)`` (point on
    line) or ``|P−O|² − r²`` (point on circle). Equation
    ``SketchCurve`` is not this leftover. Inspect records
    ``kind: on_curve`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_on_curve')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_on_curve')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_on_curve')
    _require_on_curve_point(
        ref_a, method='constrain_on_curve', arg='entity_a',
    )
    _require_on_curve_curve(
        ref_b, method='constrain_on_curve', arg='entity_b',
    )
    sk.constrain(sk.on_curve(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'on_curve',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_horizontally_symmetric(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch points horizontally symmetric.

    Same call as ``Sketch.horizontally_symmetric`` plus
    ``Sketch.constrain``. Both sides are points — a line,
    circle, or polyline is refused. Residual is ``ax + bx,
    ay − by`` (mirror across the sketch v-axis / ``x=0``).
    An about-line is not invented — that is
    ``constrain_symmetric``. Inspect records
    ``kind: horizontally_symmetric`` on the sketch row.
    Does not run the solver.
    """
    part = _require_part(part, method='constrain_horizontally_symmetric')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(
        sk, entity_a, method='constrain_horizontally_symmetric',
    )
    ref_b = _sketch_entity_of(
        sk, entity_b, method='constrain_horizontally_symmetric',
    )
    _require_horizontally_symmetric_point(
        ref_a, method='constrain_horizontally_symmetric', arg='entity_a',
    )
    _require_horizontally_symmetric_point(
        ref_b, method='constrain_horizontally_symmetric', arg='entity_b',
    )
    sk.constrain(sk.horizontally_symmetric(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'horizontally_symmetric',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_vertically_symmetric(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
) -> dict:
    """Hold two named sketch points vertically symmetric.

    Same call as ``Sketch.vertically_symmetric`` plus
    ``Sketch.constrain``. Both sides are points — a line,
    circle, or polyline is refused. Residual is ``ay + by,
    ax − bx`` (mirror across the sketch h-axis / ``y=0``).
    An about-line is not invented — that is
    ``constrain_symmetric``. Inspect records
    ``kind: vertically_symmetric`` on the sketch row.
    Does not run the solver.
    """
    part = _require_part(part, method='constrain_vertically_symmetric')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(
        sk, entity_a, method='constrain_vertically_symmetric',
    )
    ref_b = _sketch_entity_of(
        sk, entity_b, method='constrain_vertically_symmetric',
    )
    _require_vertically_symmetric_point(
        ref_a, method='constrain_vertically_symmetric', arg='entity_a',
    )
    _require_vertically_symmetric_point(
        ref_b, method='constrain_vertically_symmetric', arg='entity_b',
    )
    sk.constrain(sk.vertically_symmetric(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'vertically_symmetric',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_equal_angle(
    part,
    sketch: str,
    entity_a1: str,
    entity_b1: str,
    entity_a2: str,
    entity_b2: str,
) -> dict:
    """Hold two named line-pairs at equal signed angle.

    Same call as ``Sketch.equal_angle`` plus
    ``Sketch.constrain``. All four operands are lines —
    a point, circle, or polyline is refused. Residual is
    ``cross1·dot2 − dot1·cross2`` (``|a1||b1||a2||b2| ·
    sin(θ1 − θ2)``). A valued two-line pair is not
    invented — that is ``constrain_angle``. Two-line /
    unary / mixed is not a residual. Inspect records
    ``kind: equal_angle`` on the sketch row. Does not
    run the solver.
    """
    part = _require_part(part, method='constrain_equal_angle')
    sk = _sketch_of(part, sketch)
    ref_a1 = _sketch_entity_of(
        sk, entity_a1, method='constrain_equal_angle',
    )
    ref_b1 = _sketch_entity_of(
        sk, entity_b1, method='constrain_equal_angle',
    )
    ref_a2 = _sketch_entity_of(
        sk, entity_a2, method='constrain_equal_angle',
    )
    ref_b2 = _sketch_entity_of(
        sk, entity_b2, method='constrain_equal_angle',
    )
    _require_equal_angle_line(
        ref_a1, method='constrain_equal_angle', arg='entity_a1',
    )
    _require_equal_angle_line(
        ref_b1, method='constrain_equal_angle', arg='entity_b1',
    )
    _require_equal_angle_line(
        ref_a2, method='constrain_equal_angle', arg='entity_a2',
    )
    _require_equal_angle_line(
        ref_b2, method='constrain_equal_angle', arg='entity_b2',
    )
    sk.constrain(sk.equal_angle(ref_a1, ref_b1, ref_a2, ref_b2))
    return {
        'sketch': sketch,
        'kind': 'equal_angle',
        'entity_a1': ref_a1.name,
        'entity_b1': ref_b1.name,
        'entity_a2': ref_a2.name,
        'entity_b2': ref_b2.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_equal_point_line_distance(
    part,
    sketch: str,
    point_a: str,
    line_a: str,
    point_b: str,
    line_b: str,
) -> dict:
    """Hold two named point–line pairs at equal signed distance.

    Same call as ``Sketch.equal_point_line_distance`` plus
    ``Sketch.constrain``. Operands are point, line, point,
    line — a circle or polyline is refused. Residual is
    ``cross1·|L2| − cross2·|L1|``. A valued two-arg
    point–line pair is not invented — that is
    ``constrain_distance`` / ``constrain_on_curve``.
    Two-line / unary / mixed is not a residual. Inspect
    records ``kind: equal_point_line_distance`` on the
    sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_equal_point_line_distance')
    sk = _sketch_of(part, sketch)
    ref_pa = _sketch_entity_of(
        sk, point_a, method='constrain_equal_point_line_distance',
    )
    ref_la = _sketch_entity_of(
        sk, line_a, method='constrain_equal_point_line_distance',
    )
    ref_pb = _sketch_entity_of(
        sk, point_b, method='constrain_equal_point_line_distance',
    )
    ref_lb = _sketch_entity_of(
        sk, line_b, method='constrain_equal_point_line_distance',
    )
    _require_equal_point_line_distance_point(
        ref_pa, method='constrain_equal_point_line_distance', arg='point_a',
    )
    _require_equal_point_line_distance_line(
        ref_la, method='constrain_equal_point_line_distance', arg='line_a',
    )
    _require_equal_point_line_distance_point(
        ref_pb, method='constrain_equal_point_line_distance', arg='point_b',
    )
    _require_equal_point_line_distance_line(
        ref_lb, method='constrain_equal_point_line_distance', arg='line_b',
    )
    sk.constrain(
        sk.equal_point_line_distance(ref_pa, ref_la, ref_pb, ref_lb),
    )
    return {
        'sketch': sketch,
        'kind': 'equal_point_line_distance',
        'point_a': ref_pa.name,
        'line_a': ref_la.name,
        'point_b': ref_pb.name,
        'line_b': ref_lb.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_length_ratio(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    ratio=None,
) -> dict:
    """Hold two named sketch lines at a declared length ratio.

    Same call as ``Sketch.length_ratio`` plus
    ``Sketch.constrain`` (``sk.length_ratio(a, b, ratio)``).
    Both sides are lines — a point, circle, or polyline is
    refused. Residual is ``|L2|² − ratio²·|L1|²`` (length of
    L2 is ratio times L1). A missing or non-positive ratio is
    not a residual. A two-line pair is not invented — that is
    ``constrain_equal``. A valued length is not invented —
    that is ``constrain_length``. Inspect records
    ``kind: length_ratio`` on the sketch row. Does not run
    the solver.
    """
    part = _require_part(part, method='constrain_length_ratio')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(
        sk, entity_a, method='constrain_length_ratio',
    )
    ref_b = _sketch_entity_of(
        sk, entity_b, method='constrain_length_ratio',
    )
    _require_length_ratio_line(
        ref_a, method='constrain_length_ratio', arg='entity_a',
    )
    _require_length_ratio_line(
        ref_b, method='constrain_length_ratio', arg='entity_b',
    )
    if ratio is None:
        raise ValueError(
            'constrain_length_ratio takes two lines and a '
            'positive unitless ratio. A missing value is not '
            'a residual.'
        )
    try:
        ratio_f = float(ratio)
    except (TypeError, ValueError):
        raise ValueError(
            'constrain_length_ratio takes two lines and a '
            'positive unitless ratio. A missing value is not '
            'a residual.'
        ) from None
    if not math.isfinite(ratio_f) or ratio_f <= 0.0:
        raise ValueError(
            'constrain_length_ratio takes two lines and a '
            'positive unitless ratio. A missing or '
            'non-positive ratio is not a residual.'
        )
    sk.constrain(sk.length_ratio(ref_a, ref_b, ratio_f))
    return {
        'sketch': sketch,
        'kind': 'length_ratio',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'ratio': ratio_f,
        'n_constraints': sk.n_constraints,
    }


def _constrain_length_difference(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    difference=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold two named sketch lines at a declared length difference.

    Same call as ``Sketch.length_difference`` plus
    ``Sketch.constrain`` (``sk.length_difference(a, b,
    difference)``). Both sides are lines — a point, circle,
    or polyline is refused. Residual is
    ``|L1| − |L2| − difference`` (length of L1 minus length
    of L2 equals the authored length Quantity). A missing or
    zero difference is not a residual. A two-line pair is
    not invented — that is ``constrain_equal``. A unitless
    ratio is not invented — that is ``constrain_length_ratio``.
    A valued one-line length is not invented — that is
    ``constrain_length``. Inspect records
    ``kind: length_difference`` on the sketch row. Does not
    run the solver.
    """
    part = _require_part(part, method='constrain_length_difference')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(
        sk, entity_a, method='constrain_length_difference',
    )
    ref_b = _sketch_entity_of(
        sk, entity_b, method='constrain_length_difference',
    )
    _require_length_difference_line(
        ref_a, method='constrain_length_difference', arg='entity_a',
    )
    _require_length_difference_line(
        ref_b, method='constrain_length_difference', arg='entity_b',
    )
    if difference is None:
        raise ValueError(
            'constrain_length_difference takes two lines and '
            'a non-zero length difference. A missing value '
            'is not a residual.'
        )
    qty = _length_qty(part, difference, unit)
    delta_si = float(qty.to_base_units().magnitude)
    if not math.isfinite(delta_si) or delta_si == 0.0:
        raise ValueError(
            'constrain_length_difference takes two lines and '
            'a non-zero length difference. A missing or '
            'zero difference is not a residual.'
        )
    sk.constrain(sk.length_difference(ref_a, ref_b, qty))
    return {
        'sketch': sketch,
        'kind': 'length_difference',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'difference_si': delta_si,
        'n_constraints': sk.n_constraints,
    }


def _constrain_fixed_point(
    part,
    sketch: str,
    entity: str,
) -> dict:
    """Hold a named sketch point at its current position.

    Same call as ``Sketch.fixed_point`` plus ``Sketch.constrain``.
    The operand is a point — a line, circle, or polyline is
    refused. Residual is ``px − x0, py − y0`` (current SI
    position). A two-point pair is not invented — that is
    ``constrain_coincident``. A valued two-point span is not
    invented — that is ``constrain_distance``. A point-on-curve
    is not invented — that is ``constrain_on_curve``. Inspect
    records ``kind: fixed_point`` on the sketch row. Does not
    run the solver.
    """
    part = _require_part(part, method='constrain_fixed_point')
    sk = _sketch_of(part, sketch)
    ref = _sketch_entity_of(sk, entity, method='constrain_fixed_point')
    _require_fixed_point(ref, method='constrain_fixed_point', arg='entity')
    sk.constrain(sk.fixed_point(ref))
    return {
        'sketch': sketch,
        'kind': 'fixed_point',
        'entity': ref.name,
        'n_constraints': sk.n_constraints,
    }


def _constrain_above(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    gap=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold named point A above named point B.

    Same call as ``Sketch.above`` plus ``Sketch.constrain``
    (``sk.above(a, b)`` / ``sk.above(a, b, gap)``). Both
    sides are points — a line, circle, or polyline is
    refused. Residual is ``max(0, by + gap − ay)``. Two-arg
    is the flush hinge (``ay ≥ by``). An authored length is
    a min-gap (``ay ≥ by + gap``). The gap is never invented
    — a missing third argument stays flush. A two-point
    coincidence is not invented — that is
    ``constrain_coincident``. A valued two-point span is not
    invented — that is ``constrain_distance``. A one-line
    vertical is not invented — that is
    ``constrain_vertical``. Inspect records ``kind: above``
    on the sketch row. Does not run the solver.
    """
    part = _require_part(part, method='constrain_above')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_above')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_above')
    _require_above_point(ref_a, method='constrain_above', arg='entity_a')
    _require_above_point(ref_b, method='constrain_above', arg='entity_b')
    qty = None if gap is None else _length_qty(part, gap, unit)
    sk.constrain(sk.above(ref_a, ref_b, qty))
    out = {
        'sketch': sketch,
        'kind': 'above',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }
    if qty is not None:
        out['gap_si'] = float(qty.to_base_units().magnitude)
    return out


def _constrain_left_of(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    gap=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold named point A left of named point B.

    Same call as ``Sketch.left_of`` plus ``Sketch.constrain``
    (``sk.left_of(a, b)`` / ``sk.left_of(a, b, gap)``). Both
    sides are points — a line, circle, or polyline is
    refused. Residual is ``max(0, ax + gap − bx)``. Two-arg
    is the flush hinge (``ax ≤ bx``). An authored length is
    a min-gap (``ax + gap ≤ bx``). The gap is never invented
    — a missing third argument stays flush. A two-point
    coincidence is not invented — that is
    ``constrain_coincident``. A valued two-point span is not
    invented — that is ``constrain_distance``. A one-line
    horizontal is not invented — that is
    ``constrain_horizontal``. Inspect records
    ``kind: left_of`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_left_of')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_left_of')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_left_of')
    _require_left_of_point(ref_a, method='constrain_left_of', arg='entity_a')
    _require_left_of_point(ref_b, method='constrain_left_of', arg='entity_b')
    qty = None if gap is None else _length_qty(part, gap, unit)
    sk.constrain(sk.left_of(ref_a, ref_b, qty))
    out = {
        'sketch': sketch,
        'kind': 'left_of',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }
    if qty is not None:
        out['gap_si'] = float(qty.to_base_units().magnitude)
    return out


def _constrain_taller(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    delta=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold named entity A taller than named entity B.

    Same call as ``Sketch.taller`` plus ``Sketch.constrain``
    (``sk.taller(a, b)`` / ``sk.taller(a, b, delta)``). Both
    sides are lines or both are circles — a point, polyline,
    or mixed pair is refused. Two lines: Y-span hinge
    ``|Δay| ≥ |Δby| + delta`` (bbox height, not chord
    length). Two circles: ``r_a ≥ r_b + delta``. Two-arg
    is the flush size hinge. An authored length is a min
    size-delta. The delta is never invented — a missing
    third argument stays two-arg. A two-line pair is not
    invented — that is ``constrain_equal``. A valued
    one-line length is not invented — that is
    ``constrain_length``. A valued two-line chord
    difference is not invented — that is
    ``constrain_length_difference``. A valued one-circle
    radius is not invented — that is
    ``constrain_radius``. Inspect records
    ``kind: taller`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_taller')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_taller')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_taller')
    _require_taller_pair(ref_a, ref_b, method='constrain_taller')
    qty = None if delta is None else _length_qty(part, delta, unit)
    sk.constrain(sk.taller(ref_a, ref_b, qty))
    out = {
        'sketch': sketch,
        'kind': 'taller',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }
    if qty is not None:
        out['delta_si'] = float(qty.to_base_units().magnitude)
    return out


def _constrain_inside(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    clearance=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold named circle A inside named circle B.

    Same call as ``Sketch.inside`` plus ``Sketch.constrain``
    (``sk.inside(a, b)`` / ``sk.inside(a, b, clearance)``).
    Both sides are circles — a line, point, polyline, or
    mixed pair is refused. Residual is
    ``d + r_a + clearance ≤ r_b`` (planar combo
    HorizontallyInside + VerticallyInside). Two-arg is
    the flush nest. An authored length is a min clearance.
    The clearance is never invented — a missing third
    argument stays two-arg. A two-circle centre pair is
    not invented — that is ``constrain_concentric``. A
    valued one-circle radius is not invented — that is
    ``constrain_radius``. A two-circle size hinge is not
    invented — that is ``constrain_taller``. A circle+line
    or two-circle contact is not invented — that is
    ``constrain_tangent``. Inspect records
    ``kind: inside`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_inside')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_inside')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_inside')
    _require_inside_circle(ref_a, method='constrain_inside', arg='entity_a')
    _require_inside_circle(ref_b, method='constrain_inside', arg='entity_b')
    qty = None if clearance is None else _length_qty(part, clearance, unit)
    sk.constrain(sk.inside(ref_a, ref_b, qty))
    out = {
        'sketch': sketch,
        'kind': 'inside',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }
    if qty is not None:
        out['clearance_si'] = float(qty.to_base_units().magnitude)
    return out


def _constrain_centered(
    part,
    sketch: str,
    entity_a: str,
    entity_b: str,
    size=None,
) -> dict:
    """Hold named entity A centered with named entity B.

    Same call as ``Sketch.centered`` plus ``Sketch.constrain``.
    Two circles: centre coincidence (``ax = bx``, ``ay = by``).
    Two lines: midpoint coincidence (bbox midplanes). A point,
    polyline, or mixed pair is refused. AIDL ``Centered`` is
    midplane equality (``has_val=False``). A size / offset is
    not invented — an authored third argument is refused. A
    two-circle centre pair is not invented as concentric —
    that is ``constrain_concentric`` (same residual for two
    circles, different inspect kind). A two-point coincidence
    is not invented — that is ``constrain_coincident``. A
    two-line midpoint-on-line is not invented — that is
    ``constrain_midpoint``. Inspect records
    ``kind: centered`` on the sketch row. Does not run the
    solver.
    """
    part = _require_part(part, method='constrain_centered')
    sk = _sketch_of(part, sketch)
    ref_a = _sketch_entity_of(sk, entity_a, method='constrain_centered')
    ref_b = _sketch_entity_of(sk, entity_b, method='constrain_centered')
    _require_centered_pair(ref_a, ref_b, method='constrain_centered')
    if size is not None:
        raise TypeError(
            'constrain_centered is AIDL planar Centered '
            '(HorizontallyCentered + VerticallyCentered); '
            'a size-distance is not invented'
        )
    sk.constrain(sk.centered(ref_a, ref_b))
    return {
        'sketch': sketch,
        'kind': 'centered',
        'entity_a': ref_a.name,
        'entity_b': ref_b.name,
        'n_constraints': sk.n_constraints,
    }


def _extrude_sketch(
    part,
    sketch: str,
    depth,
    name: Optional[str] = None,
    direction: str = '+Z',
    unit: Optional[str] = None,
) -> dict:
    sk = _sketch_of(part, sketch)
    node = part.extrude(
        sk,
        depth=_length_qty(part, depth, unit),
        direction=direction,
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'sketch': sketch,
        'depth_si': node.params.get('depth_si'),
        'direction': node.params.get('direction'),
    }


def _cut_extrude(
    part,
    sketch: str,
    depth,
    name: Optional[str] = None,
    direction: str = '-Z',
    symmetric: bool = False,
    unit: Optional[str] = None,
) -> dict:
    """Cut a named sketch through the solid. Same units wrap as extrude.

    Default ``direction`` is ``-Z``, matching ``Part.cut_extrude``. A
    slab extruded +Z from XY needs ``direction='+Z'`` (or a sketch on
    the entry face) or the tool sits under the body and removes
    nothing.
    """
    sk = _sketch_of(part, sketch)
    node = part.cut_extrude(
        sk,
        depth=_length_qty(part, depth, unit),
        direction=direction,
        symmetric=bool(symmetric),
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'sketch': sketch,
        'depth_si': node.params.get('depth_si'),
        'direction': node.params.get('direction'),
        'symmetric': bool(node.params.get('symmetric')),
    }


def _revolve_sketch(
    part,
    sketch: str,
    name: Optional[str] = None,
    angle=None,
    axis: str = 'Z',
    unit: Optional[str] = None,
) -> dict:
    """Revolve a named sketch. Default angle is a full turn (360°).

    The profile is usually on XZ: sketch x is radius from the axis,
    sketch y is axial. Same units wrap as extrude — ``angle`` is a
    number; ``unit`` is degree or radian, else the part display angle.
    """
    sk = _sketch_of(part, sketch)
    axis_name = _axis_of(axis)
    angle_qty = (
        None if angle is None else _angle_qty(part, angle, unit)
    )
    node = part.revolve(
        sk,
        name=name,
        angle=angle_qty,
        axis=axis_name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'sketch': sketch,
        'angle_deg': node.params.get('angle_deg'),
        'axis': node.params.get('axis'),
    }


def _pattern_linear(
    part,
    feature: str,
    spacing,
    direction: str = '+X',
    count: int = 2,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    direction_2: Optional[str] = None,
    spacing_2=None,
    count_2: Optional[int] = None,
) -> dict:
    """Linear (or 2-D grid) pattern of a named feature.

    ``spacing`` is required — a pattern with no pitch is a no-op in
    the kernel. ``count`` is a bare integer. The second axis is
    optional and only tiles when direction, spacing, and count > 1
    are all present (``linear_pattern_extent``).
    """
    seed = _feature_of(part, feature)
    n = _int_count(count, name='count', minimum=2)
    dir_1 = _direction_of(direction)
    kwargs = {
        'direction': dir_1,
        'spacing': _length_qty(part, spacing, unit),
        'count': n,
        'name': name,
    }
    if direction_2 is not None or spacing_2 is not None or count_2 is not None:
        if direction_2 is None or spacing_2 is None or count_2 is None:
            raise ValueError(
                'A second pattern axis needs direction_2, spacing_2, '
                'and count_2 together.'
            )
        kwargs['direction_2'] = _direction_of(direction_2)
        kwargs['spacing_2'] = _length_qty(part, spacing_2, unit)
        kwargs['count_2'] = _int_count(count_2, name='count_2', minimum=2)
    node = part.pattern_linear(seed, **kwargs)
    return {
        'name': node.name,
        'kind': node.kind,
        'feature': feature,
        'direction': node.params.get('direction'),
        'spacing_si': node.params.get('spacing_si'),
        'count': node.params.get('count'),
        'direction_2': node.params.get('direction_2'),
        'spacing_2_si': node.params.get('spacing_2_si'),
        'count_2': node.params.get('count_2'),
    }


def _pattern_circular(
    part,
    feature: str,
    count: int = 4,
    name: Optional[str] = None,
    axis: str = 'Z',
    angle=None,
    skip=None,
    symmetric: bool = False,
    unit: Optional[str] = None,
) -> dict:
    """Circular pattern of a named feature around X, Y, or Z.

    Default ``count`` is 4 and default ``angle`` is a full turn,
    matching ``Part.pattern_circular``. ``skip`` is a list of
    instance indices the evaluator omits (not instance 0).
    """
    seed = _feature_of(part, feature)
    n = _int_count(count, name='count', minimum=2)
    axis_name = _axis_of(axis)
    angle_qty = None if angle is None else _angle_qty(part, angle, unit)
    node = part.pattern_circular(
        seed,
        axis=axis_name,
        count=n,
        angle=angle_qty,
        symmetric=bool(symmetric),
        skip=_skip_indices(skip),
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'feature': feature,
        'axis': str(node.params.get('axis')),
        'count': node.params.get('count'),
        'angle_rad': node.params.get('angle_rad'),
        'symmetric': bool(node.params.get('symmetric')),
        'skip': list(node.params.get('skip') or []),
    }


def _sweep(
    part,
    path=None,
    profile=None,
    sketches=None,
    length=None,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    spine: Optional[str] = None,
) -> dict:
    """Sweep a solid between a path sketch and a profile sketch.

    Same call as ``Part.sweep``: a frustum / reducer, optionally
    along a named ``spine`` sketch (line / line chain / arc).
    ``profile`` is the start section; ``path`` is the end section.
    Both must be named sketches that each contain one circle.
    Extra ``sketches`` names are loft guides, not a sweep.

    ``sketches`` is the loft-shaped spelling: a two-name list
    ``[profile, path]``. One section or an empty list is refused.
    """
    profile_name, path_name = _sweep_section_names(
        path=path, profile=profile, sketches=sketches,
    )
    if length is None:
        raise ValueError(
            'sweep needs a length — the straight spine between the '
            'profile and path sections.'
        )
    length_qty = _length_qty(part, length, unit)
    if float(length_qty.to(meter).magnitude) <= 0.0:
        raise ValueError(
            'sweep length must be positive — a zero or negative '
            'spine is not a sweep.'
        )
    spine_sk = None
    if spine is not None:
        if not isinstance(spine, str) or not spine:
            raise ValueError(
                'sweep spine must be a non-empty sketch name.'
            )
        spine_sk = _sketch_of(part, spine)
    node = part.sweep(
        _sketch_of(part, profile_name),
        _sketch_of(part, path_name),
        length=length_qty,
        name=name,
        spine=spine_sk,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'profile': profile_name,
        'path': path_name,
        'sketch_start': node.params.get('sketch_start'),
        'sketch_end': node.params.get('sketch_end'),
        'length_si': node.params.get('length_si'),
        'r_start': node.params.get('r_start'),
        'r_end': node.params.get('r_end'),
        'spine': node.params.get('spine'),
    }


def _sweep_section_names(*, path, profile, sketches):
    """Resolve path + profile sketch names. One / empty refused."""
    if sketches is not None:
        if path is not None or profile is not None:
            raise ValueError(
                'sweep takes path+profile or sketches, not both.'
            )
        if isinstance(sketches, str):
            raise ValueError(
                'sweep needs a list of path and profile sketch names, '
                'not a single string.'
            )
        if not isinstance(sketches, (list, tuple)) or len(sketches) < 2:
            raise ValueError(
                'sweep needs a path sketch and a profile sketch — '
                'one section is not a sweep, and an empty list is '
                'refused.'
            )
        if len(sketches) > 2:
            raise ValueError(
                'sweep takes exactly two sketches (profile then path). '
                'Extra sections are loft guides, not a sweep.'
            )
        for i, raw in enumerate(sketches):
            if not isinstance(raw, str) or not raw:
                raise ValueError(
                    f'sweep sketches[{i}] must be a non-empty sketch name.'
                )
        return sketches[0], sketches[1]

    def _required(raw, which: str) -> str:
        if not isinstance(raw, str) or not raw:
            raise ValueError(
                'sweep needs a path sketch and a profile sketch — '
                f'one section or an empty {which} is refused.'
            )
        return raw

    return _required(profile, 'profile'), _required(path, 'path')


def _loft(
    part,
    sketches,
    name: Optional[str] = None,
    guides=None,
) -> dict:
    """Loft a solid through two or more named closed sketches.

    Same call as ``Part.loft``. The sections are taken in list order.
    A typical pair is a sketch on XY and another on the same plane
    with ``offset=`` (``create_sketch_entity``). Optional ``guides``
    are named open-curve sketches. One section is refused — that is
    an extrude with no depth.
    """
    if isinstance(sketches, str):
        raise ValueError(
            'loft needs a list of at least two sketch names, '
            'not a single string.'
        )
    if not isinstance(sketches, (list, tuple)) or len(sketches) < 2:
        raise ValueError(
            'loft needs at least two sketch names — a loft through '
            'one section is an extrude with no depth.'
        )
    resolved = []
    for i, raw in enumerate(sketches):
        if not isinstance(raw, str) or not raw:
            raise ValueError(
                f'loft sketches[{i}] must be a non-empty sketch name.'
            )
        resolved.append(_sketch_of(part, raw))
    guide_sketches = []
    if guides is not None:
        if isinstance(guides, str):
            guides = [guides]
        if not isinstance(guides, (list, tuple)):
            raise ValueError(
                'loft guides must be a sketch name or a list of names.'
            )
        for i, raw in enumerate(guides):
            if not isinstance(raw, str) or not raw:
                raise ValueError(
                    f'loft guides[{i}] must be a non-empty sketch name.'
                )
            guide_sketches.append(_sketch_of(part, raw))
    node = part.loft(
        *resolved, name=name,
        guides=guide_sketches or None,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'sketches': list(node.params.get('sketches') or []),
        'guides': list(node.params.get('guides') or []),
    }


def _shell(
    part,
    thickness,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    openings=None,
) -> dict:
    """Hollow the current solid. Optional named-face openings.

    Same wrap as extrude depth. Zero or negative thickness is
    refused by ``Part.shell``. ``openings`` is a face identifier or
    a list of them; omit for a closed hollow body.
    """
    opening_arg = openings
    if isinstance(openings, str):
        opening_arg = openings
    node = part.shell(
        _length_qty(part, thickness, unit),
        openings=opening_arg,
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'thickness_si': node.params.get('thickness_si'),
        'openings': list(node.params.get('openings') or []),
    }


def _named_face_selector(part, face, *, method: str) -> str:
    """Resolve a face identifier or alias the way ``Part.fillet`` does.

    ``KeyError`` and ``FaceNotActiveError`` become ``ValueError`` so
    the loop reports them in-band, the same way
    ``query_named_faces`` does for a missing name. The identifier
    string is what the feature stores — not a resolved edge list.
    """
    if not isinstance(face, str) or not face:
        raise ValueError(
            f'{method} needs a face identifier or alias string. '
            f'v1 rounds every edge of one named face.'
        )
    try:
        named = part.named_face(face)
    except KeyError:
        known = [f.identifier for f in part.named_faces()]
        hint = (
            f' Known: {", ".join(known)}.'
            if known
            else ' This part has no named faces yet.'
        )
        raise ValueError(f'No named face {face!r}.{hint}') from None
    except FaceNotActiveError as exc:
        raise ValueError(str(exc)) from exc
    return named.identifier


def _fillet(
    part,
    face: str = None,
    radius=None,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    edges=None,
) -> dict:
    """Round a named face or named edges.

    ``face`` is an identifier or alias (whole-face). ``edges`` is an
    edge identifier or a list of them. Pass one or the other.
    ``radius`` is a number; pass ``unit`` or the part display unit
    is used.
    """
    target = _rounding_tool_target(part, face, edges, method='fillet')
    node = part.fillet(
        target,
        radius=_length_qty(part, radius, unit),
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'selector': node.params.get('selector'),
        'selectors': list(node.params.get('selectors') or []),
        'selector_kind': node.params.get('selector_kind'),
        'whole_face': bool(node.params.get('whole_face')),
        'radius_si': node.params.get('radius_si'),
    }


def _rounding_tool_target(part, face, edges, *, method: str):
    """Face string or edge identifier(s) for the fillet/chamfer tool."""
    from kenforma.geometry.rounding_select import is_edge_identifier

    if edges is not None and face is not None:
        raise ValueError(
            f'{method} takes face= or edges=, not both.'
        )
    if edges is not None:
        items = list(edges) if isinstance(edges, (list, tuple)) else [edges]
        if not items:
            raise ValueError(f'{method} edges= needs at least one identifier.')
        out = []
        for raw in items:
            if not isinstance(raw, str) or not raw:
                raise ValueError(
                    f'{method} edges= needs edge identifier strings '
                    f"such as 'Block.top.edge_0'."
                )
            if is_edge_identifier(raw):
                out.append(raw)
            else:
                raise ValueError(
                    f'{method} edges= {raw!r} is not an edge identifier.'
                )
        return out if len(out) > 1 else out[0]
    if face is None:
        raise ValueError(f'{method} needs a face or edges identifier.')
    return _named_face_selector(part, face, method=method)


def _chamfer(
    part,
    face: str = None,
    distance=None,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    edges=None,
) -> dict:
    """Chamfer a named face or named edges, at 45°.

    ``distance`` is a number; pass ``unit`` or the part display unit
    is used. Two-distance / distance-and-angle forms are deferred —
    ``distance=`` alone means 45°, matching ``Part.chamfer``.
    """
    target = _rounding_tool_target(part, face, edges, method='chamfer')
    node = part.chamfer(
        target,
        distance=_length_qty(part, distance, unit),
        name=name,
    )
    return {
        'name': node.name,
        'kind': node.kind,
        'selector': node.params.get('selector'),
        'selector_kind': node.params.get('selector_kind'),
        'whole_face': bool(node.params.get('whole_face')),
        'distance_si': node.params.get('distance_si'),
    }


def _vec3(value) -> list:
    """JSON triple from a frame axis or origin."""
    return [float(value[0]), float(value[1]), float(value[2])]


def _reference_plane_row(plane) -> dict:
    """JSON for a ``ReferencePlane``. Frame axes are SI metres."""
    frame = getattr(plane, 'frame', None)
    plane_enum = getattr(plane, 'plane', None)
    row = {
        'name': plane.name,
        'kind': 'reference_plane',
        'source_face': getattr(plane, 'source_face', None),
        'plane': getattr(plane_enum, 'value', plane_enum),
        'offset_si': float(getattr(plane, 'offset', 0.0) or 0.0),
    }
    if frame is not None:
        row['origin_si'] = _vec3(frame.origin)
        row['normal'] = _vec3(frame.normal)
        row['ax_x'] = _vec3(frame.ax_x)
        row['ax_y'] = _vec3(frame.ax_y)
    return row


def _plane_from_face(part, face: str, name: Optional[str] = None) -> dict:
    """A ``ReferencePlane`` sitting on a named planar face.

    Same call as ``Part.plane_from_face`` (#522). The plane is not a
    feature — inspect does not grow a node — and a cylinder or other
    non-planar surface is ``FeatureBuildError``, the same refusal the
    kernel already owns. Missing handles are ``ValueError`` so the
    loop reports them in-band, same as ``query_named_faces``.
    """
    if face is None or str(face).strip() == '':
        raise ValueError(
            'plane_from_face needs a named planar face handle '
            "(for example 'Block.top')."
        )
    handle = str(face)
    try:
        plane = part.plane_from_face(handle, name=name)
    except KeyError as exc:
        known = [f.identifier for f in part.named_faces()]
        hint = (
            f' Known: {", ".join(known)}.'
            if known
            else ' This part has no named faces yet.'
        )
        raise ValueError(f'No named face {handle!r}.{hint}') from exc
    return _reference_plane_row(plane)


def _query_pattern(part, name: str) -> dict:
    """List a pattern's buildable instances and their named faces.

    Inspect only records the pattern feature. Instance identifiers
    (``Grid.instance_1.Hole.wall``) live here — the same
    ``PatternRef`` the kernel already uses, so skip and 2-D extent
    cannot drift from what was built.
    """
    try:
        ref = part.pattern(name)
    except KeyError as exc:
        known = [
            f.name for f in part.features
            if f.kind in ('pattern_linear', 'pattern_circular')
        ]
        hint = (
            f' Known patterns: {", ".join(known)}.'
            if known
            else ' This part has no patterns yet.'
        )
        raise ValueError(f'No pattern named {name!r}.{hint}') from exc

    instances = []
    for inst in ref.instances():
        faces = [_face_row(f) for f in inst.faces()]
        instances.append({
            'index': inst.index,
            'cell': [int(inst.cell[0]), int(inst.cell[1])],
            'prefix': inst.prefix,
            'n_faces': len(faces),
            'faces': faces,
        })
    return {
        'name': ref.name,
        'kind': ref.kind,
        'features': list(ref.features),
        'count': ref.count,
        'grid': [int(ref.grid[0]), int(ref.grid[1])],
        'skipped': sorted(int(i) for i in ref.skipped),
        'n_instances': len(instances),
        'instances': instances,
    }


def _mirror(
    part,
    feature: str,
    plane: str = 'XZ',
    name: Optional[str] = None,
    offset=None,
    unit: Optional[str] = None,
) -> dict:
    """Mirror a named feature about XY / XZ / YZ (or an offset of one).

    Default plane is ``XZ``, matching ``Part.mirror``. A face used as
    a plane is not a tool argument — guessed geometry is worse than a
    named refusal. ``Part.bbox_si`` does not expand mirrors; inspect
    records the feature and named faces.
    """
    part = _require_part(part, method='mirror')
    seed = _feature_of(part, feature)
    plane_obj = _plane_of(part, plane, offset, unit)
    node = part.mirror(seed, plane=plane_obj, name=name)
    return {
        'name': node.name,
        'kind': node.kind,
        'feature': feature,
        'plane': str(node.params.get('plane')),
        'plane_kind': node.params.get('plane_kind'),
        'plane_offset_si': float(node.params.get('plane_offset_si') or 0.0),
    }


def _component_pattern_linear(
    assembly,
    instance: str,
    spacing,
    direction: str = '+X',
    count: int = 2,
    name: Optional[str] = None,
    unit: Optional[str] = None,
    direction_2: Optional[str] = None,
    spacing_2=None,
    count_2: Optional[int] = None,
) -> dict:
    """Linear (or 2-D grid) pattern of a named PartInstance.

    Same call as ``Assembly.pattern_linear``. Instance 0 keeps the
    insert name; copies are ``<name>.instance_<i>``. ``spacing`` is
    required — a pattern with no pitch is a no-op in the kernel.
    """
    assembly = _require_assembly(assembly, method='component_pattern_linear')
    seed = _instance_of(assembly, instance)
    n = _int_count(count, name='count', minimum=2)
    kwargs = {
        'direction': _direction_of(direction),
        'spacing': _length_qty(assembly, spacing, unit),
        'count': n,
        'name': name,
    }
    if direction_2 is not None or spacing_2 is not None or count_2 is not None:
        if direction_2 is None or spacing_2 is None or count_2 is None:
            raise ValueError(
                'A second pattern axis needs direction_2, spacing_2, '
                'and count_2 together.'
            )
        kwargs['direction_2'] = _direction_of(direction_2)
        kwargs['spacing_2'] = _length_qty(assembly, spacing_2, unit)
        kwargs['count_2'] = _int_count(count_2, name='count_2', minimum=2)
    pattern = assembly.pattern_linear(seed, **kwargs)
    return {
        'name': pattern.name,
        'kind': pattern.kind,
        'instance': instance,
        'direction': pattern.params.get('direction'),
        'spacing_si': pattern.params.get('spacing_si'),
        'count': pattern.params.get('count'),
        'direction_2': pattern.params.get('direction_2'),
        'spacing_2_si': pattern.params.get('spacing_2_si'),
        'count_2': pattern.params.get('count_2'),
        'n_instances': len(pattern.instances),
    }


def _component_pattern_circular(
    assembly,
    instance: str,
    count: int = 4,
    name: Optional[str] = None,
    axis: str = 'Z',
    angle=None,
    skip=None,
    unit: Optional[str] = None,
) -> dict:
    """Circular pattern of a named PartInstance around X, Y, or Z.

    Same call as ``Assembly.pattern_circular``. Default ``count`` is
    4 and default ``angle`` is a full turn. ``skip`` is instance
    indices that are not built (not instance 0). No ``symmetric`` —
    the assembly API does not have one.
    """
    assembly = _require_assembly(assembly, method='component_pattern_circular')
    seed = _instance_of(assembly, instance)
    n = _int_count(count, name='count', minimum=2)
    angle_qty = None if angle is None else _angle_qty(assembly, angle, unit)
    pattern = assembly.pattern_circular(
        seed,
        axis=_axis_of(axis),
        count=n,
        angle=angle_qty,
        skip=_skip_indices(skip),
        name=name,
    )
    return {
        'name': pattern.name,
        'kind': pattern.kind,
        'instance': instance,
        'axis': str(pattern.params.get('axis')),
        'count': pattern.params.get('count'),
        'angle_rad': pattern.params.get('angle_rad'),
        'skip': list(pattern.params.get('skip') or []),
        'n_instances': len(pattern.instances),
    }


def _query_component_pattern(assembly, name: str) -> dict:
    """List a component pattern's built instances and placements.

    Inspect records pattern names. Instance identifiers
    (``Bolts.instance_1``) live here — the same
    ``ComponentPattern`` the kernel already uses, so skip and 2-D
    extent cannot drift from what was built.
    """
    assembly = _require_assembly(assembly, method='query_component_pattern')
    try:
        ref = assembly.pattern(name)
    except KeyError as exc:
        known = list(getattr(assembly, '_patterns', {}))
        hint = (
            f' Known patterns: {", ".join(known)}.'
            if known
            else ' This assembly has no component patterns yet.'
        )
        raise ValueError(f'No component pattern named {name!r}.{hint}') from exc

    instances = []
    skipped = []
    for index in range(ref.count):
        try:
            inst = ref.instance(index)
        except IndexError:
            skipped.append(index)
            continue
        origin = inst.transform[:3, 3]
        instances.append({
            'index': index,
            'name': inst.name,
            'origin_si': [float(origin[0]), float(origin[1]), float(origin[2])],
        })
    return {
        'name': ref.name,
        'kind': ref.kind,
        'seed': ref.seed.name,
        'count': ref.count,
        'skipped': skipped,
        'n_instances': len(instances),
        'instances': instances,
    }


def _mate_kind_name(mate) -> str:
    kind = getattr(mate, 'kind', None)
    return str(getattr(kind, 'name', kind) or '').lower()


def _mate_entity_name(entity) -> str:
    return str(getattr(entity, 'name', '') or '')


def _mate_instance_name(entity) -> str:
    inst = getattr(entity, 'instance', None)
    return str(getattr(inst, 'name', '') or '')


def _mate_entity_kind(entity) -> str:
    type_name = type(entity).__name__
    if type_name == 'FaceRef':
        return 'face'
    if type_name == 'AxisRef':
        return 'axis'
    return type_name.lower() or 'entity'


def _mate_row(mate) -> dict:
    """JSON row for one ``MateConstraint``. Residual is current pose."""
    return {
        'name': str(getattr(mate, 'name', '') or ''),
        'kind': _mate_kind_name(mate),
        'instance_a': _mate_instance_name(getattr(mate, 'entity_a', None)),
        'entity_a': _mate_entity_name(getattr(mate, 'entity_a', None)),
        'entity_a_kind': _mate_entity_kind(getattr(mate, 'entity_a', None)),
        'instance_b': _mate_instance_name(getattr(mate, 'entity_b', None)),
        'entity_b': _mate_entity_name(getattr(mate, 'entity_b', None)),
        'entity_b_kind': _mate_entity_kind(getattr(mate, 'entity_b', None)),
        'distance_si': float(getattr(mate, 'offset_si', 0.0) or 0.0),
        'angle_rad': float(getattr(mate, 'angle_rad', 0.0) or 0.0),
        'radius_si': float(getattr(mate, 'radius_si', 0.0) or 0.0),
        'residual': float(mate.residual()),
    }


def _mate_distance(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    distance,
    name: Optional[str] = None,
    unit: Optional[str] = None,
) -> dict:
    """Hold two instance faces a signed distance apart.

    Same call as ``Assembly.mate_distance``. Positive ``distance``
    separates the faces along ``face_a``'s normal. Both sides are
    faces — an axis name is refused. Length is a number; pass
    ``unit`` or the assembly display unit is used.
    """
    assembly = _require_assembly(assembly, method='mate_distance')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_distance')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_distance')
    mate = assembly.mate_distance(
        ref_a,
        ref_b,
        distance=_length_qty(assembly, distance, unit),
        name=name or '',
    )
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'distance_si': row['distance_si'],
        'residual': row['residual'],
    }


def _mate_angle(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    angle,
    name: Optional[str] = None,
    unit: Optional[str] = None,
) -> dict:
    """Hold two directed entities at a specified angle.

    Same call as ``Assembly.mate_angle``. ``face_a`` / ``face_b``
    keep the kernel names: each side is a face normal (``+Z``) or
    an axis / edge direction (``X``, ``axis.X``). Mixed face+axis
    is ok. Angle is a number; pass ``unit`` or the assembly display
    angle is used. Residual is ``dot(dir_a, dir_b) − cos(angle)``.
    """
    assembly = _require_assembly(assembly, method='mate_angle')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _directed_ref_of(inst_a, face_a, method='mate_angle')
    ref_b = _directed_ref_of(inst_b, face_b, method='mate_angle')
    mate = assembly.mate_angle(
        ref_a,
        ref_b,
        angle=_angle_qty(assembly, angle, unit),
        name=name or '',
    )
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'face_a_kind': row['entity_a_kind'],
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'face_b_kind': row['entity_b_kind'],
        'angle_rad': row['angle_rad'],
        'residual': row['residual'],
    }


def _mate_parallel(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold two instance faces parallel, at whatever gap they have.

    Same call as ``Assembly.mate_parallel``. Both sides are faces —
    an axis name is refused. Residual is ``||na × nb||`` of the two
    face normals (#578): zero when they are parallel or anti-parallel.
    Separation stays free. Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_parallel')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_parallel')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_parallel')
    mate = assembly.mate_parallel(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'residual': row['residual'],
    }


def _mate_coincident(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold two instance faces flush (coplanar, zero gap).

    Same call as ``Assembly.mate_coincident``. Both sides are faces —
    an axis name is refused. Residual is the signed separation of
    ``face_b`` from ``face_a`` along ``face_a``'s normal: zero when
    they share a plane. Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_coincident')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_coincident')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_coincident')
    mate = assembly.mate_coincident(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'residual': row['residual'],
    }


def _mate_coaxial(
    assembly,
    instance_a: str,
    axis_a: str,
    instance_b: str,
    axis_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold two instance axes on the same line.

    Same call as ``Assembly.mate_concentric`` — the kernel spelling
    for coaxial axes (ROADMAP: distance / coincident / coaxial).
    Both sides are axes — a face name is refused. Residual is the
    hypot of direction cross-product and point-to-axis offset: zero
    when the axes share a line. Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_coaxial')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _axis_ref_of(inst_a, axis_a, method='mate_coaxial')
    ref_b = _axis_ref_of(inst_b, axis_b, method='mate_coaxial')
    mate = assembly.mate_concentric(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'axis_a': ref_a.name,
        'instance_b': inst_b.name,
        'axis_b': ref_b.name,
        'residual': row['residual'],
    }


def _mate_perpendicular(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold two instance faces at 90°, at whatever gap they have.

    Same call as ``Assembly.mate_perpendicular``. Both sides are
    faces — an axis name is refused. Residual is ``|dot(na, nb)|``
    of the two face normals (#627): zero when they are perpendicular,
    1.0 when they are parallel or anti-parallel. Separation stays
    free. Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_perpendicular')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_perpendicular')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_perpendicular')
    mate = assembly.mate_perpendicular(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'residual': row['residual'],
    }


def _mate_tangent(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    axis_b: str,
    radius,
    name: Optional[str] = None,
    unit: Optional[str] = None,
) -> dict:
    """Hold a plane tangent to a cylinder (shaft on a face).

    Same call as ``Assembly.mate_tangent``. ``face_a`` is the plane;
    ``axis_b`` is the cylinder centreline. An axis name on the face
    side or a face name on the axis side is refused. ``radius`` is a
    number; pass ``unit`` or the assembly display unit is used. A
    zero or negative radius is the kernel's coincidence refusal.
    Residual is ``hypot(skew, gap)``: axis-to-plane parallel, and
    the axis ``radius`` off the plane along ``face_a``'s +normal.
    Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_tangent')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_tangent')
    ref_b = _axis_ref_of(inst_b, axis_b, method='mate_tangent')
    mate = assembly.mate_tangent(
        ref_a,
        ref_b,
        radius=_length_qty(assembly, radius, unit),
        name=name or '',
    )
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'axis_b': ref_b.name,
        'radius_si': row['radius_si'],
        'residual': row['residual'],
    }


def _mate_fixed(
    assembly,
    instance: str,
    name: Optional[str] = None,
) -> dict:
    """Anchor a part instance at the assembly origin.

    Same call as ``Assembly.mate_fixed``. Resets the instance
    transform to identity. Residual is always ``0.0`` — the kernel
    treats FIXED as satisfied by construction. Default name is the
    instance name. Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_fixed')
    inst = _instance_of(assembly, instance)
    mate = assembly.mate_fixed(inst, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance': inst.name,
        'residual': row['residual'],
    }


def _mate_aligned(
    assembly,
    instance_a: str,
    axis_a: str,
    instance_b: str,
    axis_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold two instance axes parallel, at whatever offset they have.

    Same call as ``Assembly.mate_aligned``. Both sides are axes —
    a face name is refused. Residual is ``||da × db||`` of the two
    axis directions: zero when they are parallel or anti-parallel.
    Offset stays free (not coaxial). Does not run the solver.
    """
    assembly = _require_assembly(assembly, method='mate_aligned')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _axis_ref_of(inst_a, axis_a, method='mate_aligned')
    ref_b = _axis_ref_of(inst_b, axis_b, method='mate_aligned')
    mate = assembly.mate_aligned(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'axis_a': ref_a.name,
        'instance_b': inst_b.name,
        'axis_b': ref_b.name,
        'residual': row['residual'],
    }


def _mate_hinge(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    name: Optional[str] = None,
    clearance=None,
    unit: Optional[str] = None,
) -> dict:
    """Hold a one-sided plane gap: ``face_b`` is on or behind ``face_a``.

    Same call as ``Assembly.mate_hinge``. Both sides are faces —
    an axis name is refused. Residual is ``max(0, sep − offset)``
    with OFFSET's sign (``sep = dot(b − a, n_a)``). Two-arg is the
    flush nest (``offset = 0``): already-satisfied (``sep ≤ 0``) is
    inactive — no invented gap. An authored ``clearance`` is a
    number; pass ``unit`` or the assembly display unit is used.
    The kernel stores ``offset = −clearance``. Does not run the
    solver.
    """
    assembly = _require_assembly(assembly, method='mate_hinge')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_hinge')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_hinge')
    kwargs = {'name': name or ''}
    if clearance is not None:
        kwargs['clearance'] = _length_qty(assembly, clearance, unit)
    mate = assembly.mate_hinge(ref_a, ref_b, **kwargs)
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'distance_si': row['distance_si'],
        'residual': row['residual'],
    }


def _mate_midplane(
    assembly,
    instance_a: str,
    face_a: str,
    instance_b: str,
    face_b: str,
    name: Optional[str] = None,
) -> dict:
    """Hold midplanes of two instances along one canonical axis.

    Same call as ``Assembly.mate_midplane``. Both sides are faces —
    an axis name is refused. Residual is ``dot(mid_b − mid_a, n₊)``
    where ``mid`` is the midpoint of each instance's ``+axis`` /
    ``−axis`` faces and ``n₊`` is the plus-face normal. Both faces
    must name the same axis (``+X``/``-X``, ``+Y``/``-Y``, or
    ``+Z``/``-Z``). Different spans stay free — AIDL has no size
    argument, so the plus-face gap is not invented. Does not run
    the solver.
    """
    assembly = _require_assembly(assembly, method='mate_midplane')
    inst_a = _instance_of(assembly, instance_a)
    inst_b = _instance_of(assembly, instance_b)
    ref_a = _face_ref_of(inst_a, face_a, method='mate_midplane')
    ref_b = _face_ref_of(inst_b, face_b, method='mate_midplane')
    mate = assembly.mate_midplane(ref_a, ref_b, name=name or '')
    row = _mate_row(mate)
    return {
        'name': row['name'],
        'kind': row['kind'],
        'instance_a': inst_a.name,
        'face_a': ref_a.name,
        'instance_b': inst_b.name,
        'face_b': ref_b.name,
        'residual': row['residual'],
    }


def _query_mates(assembly, name: Optional[str] = None) -> dict:
    """List declared mates, or look up one by name.

    Inspect records mate names and kinds. Residuals, entity
    identifiers, and ``radius_si`` live here — the same
    ``MateConstraint`` objects the kernel already stores. Does not
    run the solver.
    """
    assembly = _require_assembly(assembly, method='query_mates')
    mates = list(assembly.mates)
    if name:
        mates = [m for m in mates if m.name == name]
        if not mates:
            known = [m.name for m in assembly.mates if m.name]
            hint = (
                f' Known: {", ".join(known)}.'
                if known
                else ' This assembly has no named mates yet.'
            )
            raise ValueError(f'No mate named {name!r}.{hint}')
    rows = [_mate_row(m) for m in mates]
    out = {
        'n_mates': len(rows),
        'mates': rows,
    }
    if name:
        out['name'] = name
    return out


def _face_row(face) -> dict:
    """JSON row for one ``NamedFace``. No OCC walk — identifiers only."""
    status = getattr(face, 'status', None)
    status_value = getattr(status, 'value', None)
    if status_value is None:
        status_value = str(status) if status is not None else ''
    return {
        'identifier': face.identifier,
        'alias': face.alias,
        'status': status_value,
        'created_by': face.created_by,
        'display_name': face.display_name,
    }


def _query_named_faces(part, name: Optional[str] = None) -> dict:
    """List active named faces, or look up one identifier / alias.

    ``name`` omitted → every ACTIVE face, sorted the way
    ``Part.named_faces`` already sorts. ``name`` set → that one face
    from ``all_named_faces`` (so a consumed face still answers with
    its status instead of raising). Missing names are ``ValueError``
    so the loop reports them in-band.
    """
    if name:
        match = None
        for face in part.all_named_faces():
            if face.identifier == name or face.alias == name:
                match = face
                break
        if match is None:
            known = [f.identifier for f in part.named_faces()]
            hint = (
                f' Known: {", ".join(known)}.'
                if known
                else ' This part has no named faces yet.'
            )
            raise ValueError(f'No named face {name!r}.{hint}')
        return {
            'name': name,
            'n_faces': 1,
            'faces': [_face_row(match)],
        }

    faces = [_face_row(f) for f in part.named_faces()]
    return {
        'n_faces': len(faces),
        'faces': faces,
    }


def _suppress_feature(
    part,
    feature: str,
    suppressed: Optional[bool] = None,
) -> dict:
    """Exclude a named feature from rebuild, or restore it.

    Same call as ``Part.suppress`` / ``Part.unsuppress``. Inspect
    already reports ``suppressed`` on every feature row; this tool
    is the leftover write path for that flag. Default
    ``suppressed=true``. Does not delete the feature. Does not
    invent a new rollback bar.
    """
    part = _require_part(part, method='suppress_feature')
    node = _feature_of(part, feature)
    want = _as_bool(suppressed, name='suppressed', default=True)
    if want:
        part.suppress(node)
    else:
        part.unsuppress(node)
    return {
        'name': node.name,
        'kind': node.kind,
        'suppressed': bool(node.suppressed),
    }


def _list_features(part) -> dict:
    return {
        'n_features': part.n_features,
        'features': [f.to_dict() for f in part.features],
    }


def _query_bbox(part) -> dict:
    lo, hi = part._unposed_bbox_si()
    return {
        'bbox_min_si': [float(lo[0]), float(lo[1]), float(lo[2])],
        'bbox_max_si': [float(hi[0]), float(hi[1]), float(hi[2])],
        'unit': 'm',
    }


def _query_volume(part) -> dict:
    state = inspect_part(part)
    return {
        'aabb_volume_si': state.aabb_volume_si,
        'volume_kind': 'aabb',
        'unit': 'm3',
        'note': (
            'Axis-aligned bounding-box volume from Part._unposed_bbox_si, not an '
            'OCC solid integral. Empty or sketch-only parts are 0.0.'
        ),
    }


_BUILTIN_SPECS: tuple = (
    ToolSpec(
        name='create_sketch',
        description=(
            'Create an empty named sketch on XY, XZ, or YZ. Optional '
            'offset (a number; pass unit) places it on an offset_plane '
            'of that principal plane — the second section of a loft. '
            'The sketch origin already exists. Add geometry with '
            'create_sketch_entity.'
        ),
        input_schema={
            'type': 'object',
            'properties': {
                'name': {
                    'type': 'string',
                    'description': 'Feature name. Must be unique on the part.',
                },
                'plane': {
                    'type': 'string',
                    'description': 'XY, XZ, or YZ. Default XY.',
                    'default': 'XY',
                },
                'offset': {
                    'type': 'number',
                    'description': (
                        'Offset along the plane normal, in unit. '
                        'Omit for the principal plane.'
                    ),
                },
                'unit': {'type': 'string'},
            },
            'required': ['name'],
        },
        handler=_create_sketch,
        mutates=True,
    ),
    ToolSpec(
        name='create_sketch_entity',
        description=(
            'Add a point, line, circle, or closed polyline to a named '
            'sketch. Creates the sketch on XY (or plane=) if it does '
            'not exist. Pass offset= to create it on an offset_plane '
            '(loft sections). Lengths are numbers; pass unit (mm, '
            'inch, …) or the part display unit is used. A line takes '
            'x, y, x2, y2 and names start/end points.'
        ),
        input_schema={
            'type': 'object',
            'properties': {
                'sketch': {
                    'type': 'string',
                    'description': 'Sketch feature name.',
                },
                'kind': {
                    'type': 'string',
                    'description': 'point, line, circle, or polyline.',
                },
                'name': {
                    'type': 'string',
                    'description': 'Optional entity name.',
                },
                'plane': {
                    'type': 'string',
                    'description': 'Used only when the sketch is created.',
                    'default': 'XY',
                },
                'offset': {
                    'type': 'number',
                    'description': (
                        'Used only when the sketch is created: offset '
                        'along the plane normal, in unit.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': 'mm, inch, m, cm, ft. Default: part units.',
                },
                'x': {'type': 'number', 'description': 'point / line start: x'},
                'y': {'type': 'number', 'description': 'point / line start: y'},
                'x2': {'type': 'number', 'description': 'line: end x'},
                'y2': {'type': 'number', 'description': 'line: end y'},
                'cx': {'type': 'number', 'description': 'circle: centre x'},
                'cy': {'type': 'number', 'description': 'circle: centre y'},
                'radius': {'type': 'number', 'description': 'circle: radius'},
                'points': {
                    'type': 'array',
                    'description': 'polyline: [[x, y], …] in unit.',
                    'items': {
                        'type': 'array',
                        'items': {'type': 'number'},
                        'minItems': 2,
                        'maxItems': 2,
                    },
                },
            },
            'required': ['sketch', 'kind'],
        },
        handler=_create_sketch_entity,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_coincident',
        description=(
            'Hold two named sketch points coincident '
            '(Sketch.coincident + Sketch.constrain). sketch names '
            'the feature; entity_a / entity_b name the points. A '
            'line, circle, or polyline is refused — mixed is not a '
            'residual. Inspect records kind: coincident on the '
            'sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First point name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second point name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_coincident,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_horizontal',
        description=(
            'Hold a named sketch line horizontal '
            '(Sketch.horizontal + Sketch.constrain). sketch names '
            'the feature; entity names the line. A point, circle, '
            'or polyline is refused — point/circle is not a '
            'residual (ay − by). Inspect records kind: horizontal '
            'on the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity'],
        },
        handler=_constrain_horizontal,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_vertical',
        description=(
            'Hold a named sketch line vertical '
            '(Sketch.vertical + Sketch.constrain). sketch names '
            'the feature; entity names the line. A point, circle, '
            'or polyline is refused — point/circle is not a '
            'residual (ax − bx). Inspect records kind: vertical '
            'on the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity'],
        },
        handler=_constrain_vertical,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_parallel',
        description=(
            'Hold two named sketch lines parallel '
            '(Sketch.parallel + Sketch.constrain). sketch names '
            'the feature; entity_a / entity_b name the lines. A '
            'point, circle, or polyline is refused — mixed is not '
            'a residual (da_x·db_y − da_y·db_x). Inspect records '
            'kind: parallel on the sketch row. Does not run the '
            'solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First line name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_parallel,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_perpendicular',
        description=(
            'Hold two named sketch lines perpendicular '
            '(Sketch.perpendicular + Sketch.constrain). sketch names '
            'the feature; entity_a / entity_b name the lines. A '
            'point, circle, or polyline is refused — mixed is not '
            'a residual (da_x·db_x + da_y·db_y). Inspect records '
            'kind: perpendicular on the sketch row. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First line name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_perpendicular,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_equal',
        description=(
            'Hold two named sketch lines equal-length '
            '(Sketch.equal + Sketch.constrain). sketch names '
            'the feature; entity_a / entity_b name the lines. A '
            'point, circle, or polyline is refused — mixed is not '
            'a residual (len2_a − len2_b). Inspect records '
            'kind: equal on the sketch row. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First line name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_equal,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_midpoint',
        description=(
            'Hold a named sketch point at a named line midpoint '
            '(Sketch.midpoint + Sketch.constrain). sketch names '
            'the feature; entity_a names the point; entity_b '
            'names the line. A line, circle, or polyline as the '
            'point, or a point, circle, or polyline as the line, '
            'is refused — mixed is not a residual '
            '(px − (ax+bx)/2, py − (ay+by)/2). Inspect records '
            'kind: midpoint on the sketch row. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Point name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_midpoint,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_concentric',
        description=(
            'Hold two named sketch circles concentric '
            '(Sketch.concentric + Sketch.constrain). sketch names '
            'the feature; entity_a / entity_b name the circles. A '
            'point, line, or polyline is refused — mixed is not '
            'a residual (ax − bx, ay − by; radii are not this '
            'residual). Inspect records kind: concentric on the '
            'sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First circle name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second circle name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_concentric,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_symmetric',
        description=(
            'Hold two named sketch points symmetric about a named '
            'line (Sketch.symmetric + Sketch.constrain). sketch '
            'names the feature; entity_a / entity_b name the '
            'points; about names the line. A line, circle, or '
            'polyline as either entity, or a point, circle, or '
            'polyline as the about-line, is refused — mixed is '
            'not a residual ((mx − lx1)·ldy − (my − ly1)·ldx, '
            '(bx − ax)·ldx + (by − ay)·ldy). Inspect records '
            'kind: symmetric on the sketch row. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First point name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second point name on the sketch.',
                },
                'about': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'About-line name on the sketch.',
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b', 'about'],
        },
        handler=_constrain_symmetric,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_distance',
        description=(
            'Hold two named sketch points a declared distance '
            'apart (Sketch.distance + Sketch.constrain; '
            'sk.distance(a, b) == value). sketch names the '
            'feature; entity_a / entity_b name the points; '
            'distance is a number; pass unit or the part display '
            'unit is used. A line, circle, or polyline is refused '
            '— mixed is not a residual (dx² + dy² − target²). A '
            'missing value is not a residual. Inspect records '
            'kind: distance on the sketch row. Does not run the '
            'solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First point name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second point name on the sketch.',
                },
                'distance': {
                    'type': 'number',
                    'description': 'Span between the two points, in unit.',
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b', 'distance'],
        },
        handler=_constrain_distance,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_length',
        description=(
            'Hold a named sketch line a declared length '
            '(Sketch.length + Sketch.constrain; '
            'sk.length(line) == value). sketch names the '
            'feature; entity names the line; length is a '
            'number; pass unit or the part display unit is '
            'used. A point, circle, or polyline is refused — '
            'point/circle is not a residual '
            '((bx − ax)² + (by − ay)² − target²). A missing '
            'value is not a residual. Inspect records '
            'kind: length on the sketch row. Does not run the '
            'solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Line name on the sketch.',
                },
                'length': {
                    'type': 'number',
                    'description': 'Span of the line, in unit.',
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity', 'length'],
        },
        handler=_constrain_length,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_angle',
        description=(
            'Hold two named sketch lines a declared angle '
            'apart (Sketch.angle + Sketch.constrain; '
            'sk.angle(a, b) == value). sketch names the '
            'feature; entity_a / entity_b name the lines; '
            'angle is a number; pass unit or the part display '
            'angle is used. A point, circle, or polyline is '
            'refused — mixed is not a residual '
            '((da_x·db_y − da_y·db_x)·cos(θ) − '
            '(da_x·db_x + da_y·db_y)·sin(θ)). A missing '
            'value is not a residual. Unary from-+X is not '
            'this leftover. Inspect records kind: angle on '
            'the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First line name on the sketch.',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second line name on the sketch.',
                },
                'angle': {
                    'type': 'number',
                    'description': 'Angle from entity_a to entity_b, in unit.',
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'deg, degree, rad, radian. Default: part angle.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b', 'angle'],
        },
        handler=_constrain_angle,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_radius',
        description=(
            'Hold a named sketch circle a declared radius '
            '(Sketch.radius + Sketch.constrain; '
            'sk.radius(circle) == value). sketch names the '
            'feature; entity names the circle; radius is a '
            'number; pass unit or the part display unit is '
            'used. A point, line, or polyline is refused — '
            'point/line is not a residual (r − target). A '
            'missing value is not a residual. Inspect records '
            'kind: radius on the sketch row. Does not run the '
            'solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Circle name on the sketch.',
                },
                'radius': {
                    'type': 'number',
                    'description': 'Radius of the circle, in unit.',
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity', 'radius'],
        },
        handler=_constrain_radius,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_tangent',
        description=(
            'Hold a named sketch circle tangent to a named '
            'line, or two named circles tangent '
            '(Sketch.tangent + Sketch.constrain; '
            'sk.tangent(a, b)). sketch names the feature; '
            'entity_a / entity_b name the circle and line '
            '(order does not matter) or the two circles. A '
            'point, two lines, or a polyline is refused — '
            'point / two-line is not a residual (dist² − r² '
            '/ d² − (r1 + r2)²). Inspect records kind: '
            'tangent on the sketch row. Does not run the '
            'solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Circle or line name on the sketch.'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle name on the sketch.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_tangent,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_on_curve',
        description=(
            'Hold a named sketch point on a named line or '
            'circle (Sketch.on_curve + Sketch.constrain; '
            'sk.on_curve(point, curve)). sketch names the '
            'feature; entity_a names the point; entity_b '
            'names the line or circle. A line or circle as '
            'the point, or a point or polyline as the '
            'curve, is refused — two-point / polyline is '
            'not a residual ((px − ax)(by − ay) − '
            '(py − ay)(bx − ax) / |P−O|² − r²). Equation '
            'SketchCurve is not this leftover. Inspect '
            'records kind: on_curve on the sketch row. '
            'Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Point name on the sketch.'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle name on the sketch.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_on_curve,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_horizontally_symmetric',
        description=(
            'Hold two named sketch points horizontally '
            'symmetric (Sketch.horizontally_symmetric + '
            'Sketch.constrain; sk.horizontally_symmetric(a, '
            'b)). sketch names the feature; entity_a / '
            'entity_b name the points. A line, circle, or '
            'polyline is refused — mixed is not a residual '
            '(ax + bx, ay − by; mirror across the sketch '
            'v-axis / x=0). An about-line is not invented — '
            'that is constrain_symmetric. Inspect records '
            'kind: horizontally_symmetric on the sketch '
            'row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First point name on the sketch.'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second point name on the sketch.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_horizontally_symmetric,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_vertically_symmetric',
        description=(
            'Hold two named sketch points vertically '
            'symmetric (Sketch.vertically_symmetric + '
            'Sketch.constrain; sk.vertically_symmetric(a, '
            'b)). sketch names the feature; entity_a / '
            'entity_b name the points. A line, circle, or '
            'polyline is refused — mixed is not a residual '
            '(ay + by, ax − bx; mirror across the sketch '
            'h-axis / y=0). An about-line is not invented — '
            'that is constrain_symmetric. Inspect records '
            'kind: vertically_symmetric on the sketch '
            'row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First point name on the sketch.'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second point name on the sketch.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_vertically_symmetric,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_equal_angle',
        description=(
            'Hold two named sketch line-pairs at equal '
            'signed angle (Sketch.equal_angle + '
            'Sketch.constrain; sk.equal_angle(a1, b1, '
            'a2, b2)). sketch names the feature; '
            'entity_a1 / entity_b1 / entity_a2 / '
            'entity_b2 name the four lines. A point, '
            'circle, or polyline is refused — mixed is '
            'not a residual (cross1·dot2 − '
            'dot1·cross2; |a1||b1||a2||b2| · '
            'sin(θ1 − θ2)). A valued two-line pair is '
            'not invented — that is constrain_angle. '
            'Two-line / unary is not this leftover. '
            'Inspect records kind: equal_angle on the '
            'sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a1': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First line of the first pair.'
                    ),
                },
                'entity_b1': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second line of the first pair.'
                    ),
                },
                'entity_a2': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First line of the second pair.'
                    ),
                },
                'entity_b2': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second line of the second pair.'
                    ),
                },
            },
            'required': [
                'sketch',
                'entity_a1',
                'entity_b1',
                'entity_a2',
                'entity_b2',
            ],
        },
        handler=_constrain_equal_angle,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_equal_point_line_distance',
        description=(
            'Hold two named sketch point–line pairs at '
            'equal signed distance '
            '(Sketch.equal_point_line_distance + '
            'Sketch.constrain; '
            'sk.equal_point_line_distance(point_a, '
            'line_a, point_b, line_b)). sketch names '
            'the feature; point_a / line_a / point_b / '
            'line_b name the two pairs. A circle or '
            'polyline is refused — mixed is not a '
            'residual (cross1·|L2| − cross2·|L1|). A '
            'valued two-arg point–line pair is not '
            'invented — that is constrain_distance / '
            'constrain_on_curve. Two-line / unary is '
            'not this leftover. Inspect records kind: '
            'equal_point_line_distance on the sketch '
            'row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'point_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First point of the first pair.'
                    ),
                },
                'line_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First line of the first pair.'
                    ),
                },
                'point_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second point of the second pair.'
                    ),
                },
                'line_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second line of the second pair.'
                    ),
                },
            },
            'required': [
                'sketch',
                'point_a',
                'line_a',
                'point_b',
                'line_b',
            ],
        },
        handler=_constrain_equal_point_line_distance,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_length_ratio',
        description=(
            'Hold two named sketch lines at a declared '
            'length ratio (Sketch.length_ratio + '
            'Sketch.constrain; sk.length_ratio(a, b, '
            'ratio)). sketch names the feature; entity_a / '
            'entity_b name the lines; ratio is a positive '
            'unitless number (length of entity_b is ratio '
            'times entity_a). A point, circle, or polyline '
            'is refused — mixed is not a residual '
            '(|L2|² − ratio²·|L1|²). A missing or '
            'non-positive ratio is not a residual. A '
            'two-line pair is not invented — that is '
            'constrain_equal. A valued length is not '
            'invented — that is constrain_length. Inspect '
            'records kind: length_ratio on the sketch '
            'row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First line name on the sketch (L1).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second line name on the sketch (L2).'
                    ),
                },
                'ratio': {
                    'type': 'number',
                    'description': (
                        'Unitless length(L2) / length(L1). '
                        'Must be positive and finite.'
                    ),
                },
            },
            'required': [
                'sketch',
                'entity_a',
                'entity_b',
                'ratio',
            ],
        },
        handler=_constrain_length_ratio,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_length_difference',
        description=(
            'Hold two named sketch lines at a declared '
            'length difference (Sketch.length_difference + '
            'Sketch.constrain; sk.length_difference(a, b, '
            'difference)). sketch names the feature; '
            'entity_a / entity_b name the lines; difference '
            'is a number; pass unit or the part display '
            'unit is used (length of entity_a minus length '
            'of entity_b). A point, circle, or polyline is '
            'refused — mixed is not a residual '
            '(|L1| − |L2| − difference). A missing or '
            'zero difference is not a residual. A two-line '
            'pair is not invented — that is constrain_equal. '
            'A unitless ratio is not invented — that is '
            'constrain_length_ratio. A valued one-line '
            'length is not invented — that is '
            'constrain_length. Inspect records '
            'kind: length_difference on the sketch row. '
            'Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'First line name on the sketch (L1).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Second line name on the sketch (L2).'
                    ),
                },
                'difference': {
                    'type': 'number',
                    'description': (
                        'Signed length(L1) − length(L2), '
                        'in unit. Must be non-zero and '
                        'finite.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': [
                'sketch',
                'entity_a',
                'entity_b',
                'difference',
            ],
        },
        handler=_constrain_length_difference,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_fixed_point',
        description=(
            'Hold a named sketch point at its current position '
            '(Sketch.fixed_point + Sketch.constrain; '
            'sk.fixed_point(point)). sketch names the feature; '
            'entity names the point. A line, circle, or polyline '
            'is refused — line/circle is not a residual '
            '(px − x0, py − y0). A two-point pair is not '
            'invented — that is constrain_coincident. A valued '
            'two-point span is not invented — that is '
            'constrain_distance. A point-on-curve is not '
            'invented — that is constrain_on_curve. Inspect '
            'records kind: fixed_point on the sketch row. '
            'Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Point name on the sketch.',
                },
            },
            'required': ['sketch', 'entity'],
        },
        handler=_constrain_fixed_point,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_above',
        description=(
            'Hold named sketch point A above named point B '
            '(Sketch.above + Sketch.constrain; '
            'sk.above(a, b) / sk.above(a, b, gap)). sketch '
            'names the feature; entity_a / entity_b name the '
            'points. A line, circle, or polyline is refused — '
            'mixed line/circle is not a residual '
            '(max(0, by + gap − ay)). Two-arg is the flush '
            'hinge (ay ≥ by). An authored length is a min-gap '
            '(ay ≥ by + gap). The gap is never invented — a '
            'missing third argument stays flush. A two-point '
            'coincidence is not invented — that is '
            'constrain_coincident. A valued two-point span is '
            'not invented — that is constrain_distance. A '
            'one-line vertical is not invented — that is '
            'constrain_vertical. Inspect records kind: above '
            'on the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Point A (the one that sits above).',
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Point B (the one A sits above).',
                },
                'gap': {
                    'type': 'number',
                    'description': (
                        'Optional authored min-gap, in unit. '
                        'Omitted stays the flush hinge. Never '
                        'invented.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_above,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_left_of',
        description=(
            'Hold named sketch point A left of named point B '
            '(Sketch.left_of + Sketch.constrain; '
            'sk.left_of(a, b) / sk.left_of(a, b, gap)). sketch '
            'names the feature; entity_a / entity_b name the '
            'points. A line, circle, or polyline is refused — '
            'mixed line/circle is not a residual '
            '(max(0, ax + gap − bx)). Two-arg is the flush '
            'hinge (ax ≤ bx). An authored length is a min-gap '
            '(ax + gap ≤ bx). The gap is never invented — a '
            'missing third argument stays flush. A two-point '
            'coincidence is not invented — that is '
            'constrain_coincident. A valued two-point span is '
            'not invented — that is constrain_distance. A '
            'one-line horizontal is not invented — that is '
            'constrain_horizontal. Inspect records kind: '
            'left_of on the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Point A (the one that sits left of B).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Point B (the one A sits left of).'
                    ),
                },
                'gap': {
                    'type': 'number',
                    'description': (
                        'Optional authored min-gap, in unit. '
                        'Omitted stays the flush hinge. Never '
                        'invented.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_left_of,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_taller',
        description=(
            'Hold named sketch entity A taller than named '
            'entity B (Sketch.taller + Sketch.constrain; '
            'sk.taller(a, b) / sk.taller(a, b, delta)). sketch '
            'names the feature; entity_a / entity_b name two '
            'lines or two circles. A point, polyline, or mixed '
            'pair is refused — mixed is not a residual. Two '
            'lines: Y-span hinge (|Δay| ≥ |Δby| + delta; bbox '
            'height, not chord length). Two circles: r_a ≥ '
            'r_b + delta. Two-arg is the flush size hinge. An '
            'authored length is a min size-delta. The delta is '
            'never invented — a missing third argument stays '
            'two-arg. A two-line pair is not invented — that '
            'is constrain_equal. A valued one-line length is '
            'not invented — that is constrain_length. A valued '
            'two-line chord difference is not invented — that '
            'is constrain_length_difference. A valued '
            'one-circle radius is not invented — that is '
            'constrain_radius. Inspect records kind: taller on '
            'the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle A (the taller one).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle B (the one A is taller than).'
                    ),
                },
                'delta': {
                    'type': 'number',
                    'description': (
                        'Optional authored min size-delta, in '
                        'unit. Omitted stays the flush size '
                        'hinge. Never invented.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_taller,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_inside',
        description=(
            'Hold named sketch circle A inside named '
            'circle B (Sketch.inside + Sketch.constrain; '
            'sk.inside(a, b) / sk.inside(a, b, clearance)). '
            'sketch names the feature; entity_a / entity_b '
            'name two circles. A line, point, polyline, or '
            'mixed pair is refused — mixed is not a residual. '
            'Residual is d + r_a + clearance ≤ r_b (planar '
            'combo HorizontallyInside + VerticallyInside). '
            'Two-arg is the flush nest. An authored length is '
            'a min clearance. The clearance is never invented '
            '— a missing third argument stays two-arg. A '
            'two-circle centre pair is not invented — that is '
            'constrain_concentric. A valued one-circle radius '
            'is not invented — that is constrain_radius. A '
            'two-circle size hinge is not invented — that is '
            'constrain_taller. A circle+line or two-circle '
            'contact is not invented — that is '
            'constrain_tangent. Inspect records kind: inside '
            'on the sketch row. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Circle A (the one that sits inside).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Circle B (the host A sits inside).'
                    ),
                },
                'clearance': {
                    'type': 'number',
                    'description': (
                        'Optional authored min clearance, in '
                        'unit. Omitted stays the flush nest. '
                        'Never invented.'
                    ),
                },
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: part units.'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_inside,
        mutates=True,
    ),
    ToolSpec(
        name='constrain_centered',
        description=(
            'Hold named sketch entity A centered with named '
            'entity B (Sketch.centered + Sketch.constrain; '
            'sk.centered(a, b)). sketch names the feature; '
            'entity_a / entity_b name two lines or two '
            'circles. A point, polyline, or mixed pair is '
            'refused — mixed is not a residual. Two circles: '
            'centre coincidence (ax = bx, ay = by). Two '
            'lines: midpoint coincidence (bbox midplanes). '
            'AIDL Centered is midplane equality '
            '(has_val=False). A size / offset is not invented '
            '— there is no third argument. A two-circle '
            'centre pair is not invented as concentric — that '
            'is constrain_concentric. A two-point coincidence '
            'is not invented — that is constrain_coincident. '
            'A two-line midpoint-on-line is not invented — '
            'that is constrain_midpoint. Inspect records '
            'kind: centered on the sketch row. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Sketch feature name.',
                },
                'entity_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle A (the one that is '
                        'centered with B).'
                    ),
                },
                'entity_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Line or circle B (the host A is '
                        'centered with).'
                    ),
                },
            },
            'required': ['sketch', 'entity_a', 'entity_b'],
        },
        handler=_constrain_centered,
        mutates=True,
    ),
    ToolSpec(
        name='extrude_sketch',
        description=(
            'Extrude a named sketch into a solid. Depth is a number; '
            'pass unit or the part display unit is used.'
        ),
        input_schema={
            'type': 'object',
            'properties': {
                'sketch': {'type': 'string'},
                'depth': {'type': 'number'},
                'name': {'type': 'string', 'description': 'Feature name.'},
                'direction': {
                    'type': 'string',
                    'description': '+Z, -Z, +X, -X, +Y, -Y. Default +Z.',
                    'default': '+Z',
                },
                'unit': {'type': 'string'},
            },
            'required': ['sketch', 'depth'],
        },
        handler=_extrude_sketch,
        mutates=True,
    ),
    ToolSpec(
        name='cut_extrude',
        description=(
            'Cut (subtract) a named sketch from the solid. Depth is a '
            'number; pass unit or the part display unit is used. Default '
            'direction is -Z (Part.cut_extrude). A body extruded +Z from '
            'XY needs direction=+Z, or the cut sits under the slab.'
        ),
        input_schema={
            'type': 'object',
            'properties': {
                'sketch': {'type': 'string'},
                'depth': {'type': 'number'},
                'name': {'type': 'string', 'description': 'Feature name.'},
                'direction': {
                    'type': 'string',
                    'description': '+Z, -Z, +X, -X, +Y, -Y. Default -Z.',
                    'default': '-Z',
                },
                'symmetric': {
                    'type': 'boolean',
                    'description': (
                        'Span ±depth/2 from the sketch plane. Default false.'
                    ),
                    'default': False,
                },
                'unit': {'type': 'string'},
            },
            'required': ['sketch', 'depth'],
        },
        handler=_cut_extrude,
        mutates=True,
    ),
    ToolSpec(
        name='sweep',
        description=(
            'Sweep a solid between a named profile sketch and a named '
            'path sketch (Part.sweep: frustum / reducer, optional '
            'curved spine= sketch). profile is the start circle; path '
            'is the end circle; length is the straight-spine length. '
            'Both sketches must contain one circle. sketches='
            '[profile, path] is the same pair. One section or an empty '
            'list is refused. Extra sketches names are loft guides, '
            'not a sweep. Length is a number; pass unit or the part '
            'display unit is used.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'path': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'End-section sketch name. Must contain one circle.'
                    ),
                },
                'profile': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Start-section sketch name. Must contain one circle.'
                    ),
                },
                'sketches': {
                    'type': 'array',
                    'minItems': 2,
                    'maxItems': 2,
                    'items': {'type': 'string', 'minLength': 1},
                    'description': (
                        'Profile then path sketch names. Same as '
                        'profile= / path=.'
                    ),
                },
                'length': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Straight spine length, in unit.',
                },
                'spine': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Optional path sketch name (line, line chain, '
                        'or arc). The circles follow this curve.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'unit': {'type': 'string'},
            },
            'required': ['length'],
        },
        handler=_sweep,
        mutates=True,
    ),
    ToolSpec(
        name='loft',
        description=(
            'Loft a solid through two or more named closed sketches, '
            'in list order. Typical pair: one sketch on XY and another '
            'on the same plane with offset= (create_sketch_entity). '
            'Section centres may be offset in-plane (eccentric '
            'reducer). Optional guides is a named open-curve sketch '
            'or a list of them. A single sketch is refused.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketches': {
                    'type': 'array',
                    'minItems': 2,
                    'items': {'type': 'string', 'minLength': 1},
                    'description': 'Sketch feature names, in loft order.',
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'guides': {
                    'description': (
                        'Optional named guide-curve sketch, or a list '
                        'of them (line, line chain, or arc).'
                    ),
                    'oneOf': [
                        {'type': 'string', 'minLength': 1},
                        {
                            'type': 'array',
                            'items': {'type': 'string', 'minLength': 1},
                        },
                    ],
                },
            },
            'required': ['sketches'],
        },
        handler=_loft,
        mutates=True,
    ),
    ToolSpec(
        name='shell',
        description=(
            'Hollow the current solid with a uniform wall thickness. '
            'Optional openings is a named-face identifier or a list of '
            'them — those faces are removed so the cavity opens. '
            'Thickness is a number; pass unit or the part display unit '
            'is used. Zero or negative is refused. Names Skin.inner / '
            'Skin.outer (or name=.inner / .outer).'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'thickness': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Wall thickness, in unit.',
                },
                'openings': {
                    'description': (
                        'Named-face identifier, or a list of them, '
                        'to open. Omit for a closed hollow body.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'unit': {'type': 'string'},
            },
            'required': ['thickness'],
        },
        handler=_shell,
        mutates=True,
    ),
    ToolSpec(
        name='fillet',
        description=(
            'Round a named face (every edge) or named edges. '
            'face is an identifier or alias from query_named_faces. '
            'edges is an edge identifier such as Block.top.edge_0, '
            'or a list of them. Pass face or edges, not both. '
            'radius is a number; pass unit or the part display unit '
            'is used. The feature stores the selector, not resolved edges.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'face': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Named-face identifier or alias, e.g. Block.top.'
                    ),
                },
                'edges': {
                    'description': (
                        'Edge identifier or list, e.g. Block.top.edge_0.'
                    ),
                },
                'radius': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Fillet radius, in unit.',
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'unit': {
                    'type': 'string',
                    'description': 'mm, inch, m, cm, ft. Default: part units.',
                },
            },
            'required': ['radius'],
        },
        handler=_fillet,
        mutates=True,
    ),
    ToolSpec(
        name='chamfer',
        description=(
            'Chamfer a named face (every edge) or named edges, at 45°. '
            'face is an identifier or alias from query_named_faces. '
            'edges is an edge identifier such as Block.top.edge_0, '
            'or a list of them. Pass face or edges, not both. '
            'distance is a number; pass unit or the part display unit '
            'is used. Two-distance / distance-and-angle forms are '
            'deferred — distance= alone means 45°.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'face': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Named-face identifier or alias, e.g. Block.top.'
                    ),
                },
                'edges': {
                    'description': (
                        'Edge identifier or list, e.g. Block.top.edge_0.'
                    ),
                },
                'distance': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Chamfer distance, in unit. 45°.',
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'unit': {
                    'type': 'string',
                    'description': 'mm, inch, m, cm, ft. Default: part units.',
                },
            },
            'required': ['face', 'distance'],
        },
        handler=_chamfer,
        mutates=True,
    ),
    ToolSpec(
        name='revolve_sketch',
        description=(
            'Revolve a named sketch into a solid of revolution. The '
            'profile is usually on XZ: sketch x is radius from the '
            'axis, sketch y is axial. Angle is a number; pass unit '
            '(degree, radian) or the part display angle is used. '
            'Default angle is a full turn. Axis is X, Y, or Z '
            '(default Z).'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'sketch': {'type': 'string'},
                'name': {'type': 'string', 'description': 'Feature name.'},
                'angle': {
                    'type': 'number',
                    'description': 'Revolution angle. Default 360 degrees.',
                },
                'axis': {
                    'type': 'string',
                    'enum': ['X', 'Y', 'Z', 'x', 'y', 'z'],
                    'description': 'X, Y, or Z. Default Z.',
                    'default': 'Z',
                },
                'unit': {
                    'type': 'string',
                    'enum': [
                        'deg', 'degree', 'degrees',
                        'rad', 'radian', 'radians',
                    ],
                    'description': (
                        'Angle unit for angle=. Default: part units.'
                    ),
                },
            },
            'required': ['sketch'],
        },
        handler=_revolve_sketch,
        mutates=True,
    ),
    ToolSpec(
        name='pattern_linear',
        description=(
            'Linear pattern of a named feature (typically a cut or '
            'extrude). Spacing is a number; pass unit or the part '
            'display unit is used. count is a bare integer (>= 2). '
            'A second axis (direction_2, spacing_2, count_2) tiles a '
            'grid; all three must be given together. Patterns are not '
            'expanded in query_bbox — read instances with '
            'query_pattern.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'feature': {
                    'type': 'string',
                    'description': 'Name of the feature to pattern.',
                },
                'spacing': {
                    'type': 'number',
                    'description': 'Pitch along direction, in unit.',
                },
                'direction': {
                    'type': 'string',
                    'enum': [
                        '+X', '-X', '+Y', '-Y', '+Z', '-Z',
                        'X', 'Y', 'Z',
                    ],
                    'description': '+X, -X, +Y, -Y, +Z, or -Z. Default +X.',
                    'default': '+X',
                },
                'count': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Instances including the seed. Default 2.',
                    'default': 2,
                },
                'name': {'type': 'string', 'description': 'Pattern name.'},
                'unit': {'type': 'string'},
                'direction_2': {
                    'type': 'string',
                    'enum': [
                        '+X', '-X', '+Y', '-Y', '+Z', '-Z',
                        'X', 'Y', 'Z',
                    ],
                    'description': 'Second-axis direction for a grid.',
                },
                'spacing_2': {
                    'type': 'number',
                    'description': 'Pitch along direction_2, in unit.',
                },
                'count_2': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Second-axis instance count.',
                },
            },
            'required': ['feature', 'spacing'],
        },
        handler=_pattern_linear,
        mutates=True,
    ),
    ToolSpec(
        name='pattern_circular',
        description=(
            'Circular pattern of a named feature around X, Y, or Z. '
            'count is a bare integer (>= 2, default 4). Angle is a '
            'number; pass unit (degree, radian) or the part display '
            'angle is used. Default angle is a full turn. skip is a '
            'list of instance indices to omit (not instance 0).'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'feature': {
                    'type': 'string',
                    'description': 'Name of the feature to pattern.',
                },
                'count': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Instances including the seed. Default 4.',
                    'default': 4,
                },
                'name': {'type': 'string', 'description': 'Pattern name.'},
                'axis': {
                    'type': 'string',
                    'enum': ['X', 'Y', 'Z', 'x', 'y', 'z'],
                    'description': 'X, Y, or Z. Default Z.',
                    'default': 'Z',
                },
                'angle': {
                    'type': 'number',
                    'description': 'Sweep angle. Default 360 degrees.',
                },
                'skip': {
                    'type': 'array',
                    'items': {'type': 'integer', 'minimum': 1},
                    'description': (
                        'Instance indices to omit. Instance 0 is the seed.'
                    ),
                },
                'symmetric': {
                    'type': 'boolean',
                    'description': 'Mirror the sweep. Default false.',
                    'default': False,
                },
                'unit': {
                    'type': 'string',
                    'enum': [
                        'deg', 'degree', 'degrees',
                        'rad', 'radian', 'radians',
                    ],
                    'description': (
                        'Angle unit for angle=. Default: part units.'
                    ),
                },
            },
            'required': ['feature'],
        },
        handler=_pattern_circular,
        mutates=True,
    ),
    ToolSpec(
        name='plane_from_face',
        description=(
            'Turn a named planar face (Boss.top, or an alias) into a '
            'ReferencePlane a sketch can sit on. Origin is on the '
            'face; X/Y come from the face frame when it has one. A '
            'cylinder or other non-planar surface is refused — a '
            'cylinder has an axis, not a plane. The plane is not a '
            'feature; inspect does not grow a node.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'face': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Named planar face handle or alias '
                        "(for example 'Block.top')."
                    ),
                },
                'name': {
                    'type': 'string',
                    'description': (
                        'Optional ReferencePlane name. Default PlaneN.'
                    ),
                },
            },
            'required': ['face'],
        },
        handler=_plane_from_face,
        mutates=False,
    ),
    ToolSpec(
        name='query_pattern',
        description=(
            'List a linear or circular pattern\'s buildable instances '
            'and the ACTIVE named faces on each. Instance 0 keeps the '
            'seed feature\'s identifiers; later instances are '
            'Pattern.instance_N.… Inspect does not expand patterns.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'name': {
                    'type': 'string',
                    'description': 'Pattern feature name.',
                },
            },
            'required': ['name'],
        },
        handler=_query_pattern,
        mutates=False,
    ),
    ToolSpec(
        name='mirror',
        description=(
            'Mirror a named feature about XY, XZ, or YZ. Default plane '
            'is XZ (Part.mirror). Optional offset (a number; pass unit) '
            'uses an offset_plane of that principal plane. A face as a '
            'plane is refused. Part.bbox_si does not expand the copy; '
            'named faces are <name>.<source>…'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'feature': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Feature name to mirror.',
                },
                'plane': {
                    'type': 'string',
                    'description': 'XY, XZ, or YZ. Default XZ.',
                    'default': 'XZ',
                },
                'offset': {
                    'type': 'number',
                    'description': (
                        'Offset along the plane normal, in unit. '
                        'Omit for the principal plane.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Feature name.'},
                'unit': {
                    'type': 'string',
                    'description': 'mm, inch, m, cm, ft. Default: part units.',
                },
            },
            'required': ['feature'],
        },
        handler=_mirror,
        mutates=True,
    ),
    ToolSpec(
        name='component_pattern_linear',
        description=(
            'Linear (or 2-D grid) pattern of a named PartInstance on '
            'an Assembly. Instance 0 keeps its insert name; copies are '
            '<name>.instance_<i>. spacing is required. Same wrap as '
            'Assembly.pattern_linear. Distinct from pattern_linear, '
            'which patterns a Part feature.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Seed PartInstance name.',
                },
                'spacing': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Pitch along direction, in unit.',
                },
                'direction': {
                    'type': 'string',
                    'description': '+X, -X, +Y, -Y, +Z, -Z. Default +X.',
                    'default': '+X',
                },
                'count': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Number of instances including the seed.',
                    'default': 2,
                },
                'direction_2': {
                    'type': 'string',
                    'description': 'Optional second-axis direction.',
                },
                'spacing_2': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': 'Optional second-axis pitch, in unit.',
                },
                'count_2': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Optional second-axis count.',
                },
                'name': {'type': 'string', 'description': 'Pattern name.'},
                'unit': {
                    'type': 'string',
                    'description': 'mm, inch, m, cm, ft. Default: assembly units.',
                },
            },
            'required': ['instance', 'spacing'],
        },
        handler=_component_pattern_linear,
        mutates=True,
    ),
    ToolSpec(
        name='component_pattern_circular',
        description=(
            'Circular pattern of a named PartInstance on an Assembly '
            'around X, Y, or Z. Default count is 4 and default angle '
            'is a full turn (Assembly.pattern_circular). skip is a '
            'list of instance indices that are not built. No symmetric '
            'flag — the assembly API does not have one. Distinct from '
            'pattern_circular, which patterns a Part feature.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Seed PartInstance name.',
                },
                'count': {
                    'type': 'integer',
                    'minimum': 2,
                    'description': 'Slots including the seed. Default 4.',
                    'default': 4,
                },
                'axis': {
                    'type': 'string',
                    'description': 'X, Y, or Z. Default Z.',
                    'default': 'Z',
                },
                'angle': {
                    'type': 'number',
                    'exclusiveMinimum': 0,
                    'description': (
                        'Sweep angle. Omit for a full turn (360°).'
                    ),
                },
                'skip': {
                    'type': 'array',
                    'description': 'Instance indices to omit (not 0).',
                    'items': {'type': 'integer', 'minimum': 1},
                },
                'name': {'type': 'string', 'description': 'Pattern name.'},
                'unit': {
                    'type': 'string',
                    'description': (
                        'Angle unit when angle= is set: degree or '
                        'radian. Default: assembly angle unit.'
                    ),
                },
            },
            'required': ['instance'],
        },
        handler=_component_pattern_circular,
        mutates=True,
    ),
    ToolSpec(
        name='query_component_pattern',
        description=(
            'List a component pattern\'s built instances (index, name, '
            'origin_si) and skipped slots. Inspect records the pattern '
            'name; instance identifiers live here.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'name': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Component pattern name.',
                },
            },
            'required': ['name'],
        },
        handler=_query_component_pattern,
        mutates=False,
    ),
    ToolSpec(
        name='mate_distance',
        description=(
            'Hold two instance faces a signed distance apart '
            '(Assembly.mate_distance). instance_a / face_a and '
            'instance_b / face_b name the faces. face is +X / -Z or a '
            'named planar face — not an axis. Positive distance '
            'separates the faces along face_a\'s normal. Distance is a '
            'number; pass unit or the assembly display unit is used. '
            'Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z, or a named planar face.'
                    ),
                },
                'distance': {
                    'type': 'number',
                    'description': (
                        'Signed gap along face_a\'s normal, in unit.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: assembly units.'
                    ),
                },
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b', 'distance',
            ],
        },
        handler=_mate_distance,
        mutates=True,
    ),
    ToolSpec(
        name='mate_angle',
        description=(
            'Hold two directed entities at a specified angle '
            '(Assembly.mate_angle). face_a / face_b keep the kernel '
            'names: each is a face normal (+Z) or an axis / edge '
            'direction (X, axis.X). Mixed face+axis is ok. Residual is '
            'dot(dir_a, dir_b) − cos(angle). Angle is a number; pass '
            'unit or the assembly display angle is used. Does not run '
            'the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face normal (+Z) or axis (X / axis.X) on instance_a.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face normal (+Z) or axis (X / axis.X) on instance_b.'
                    ),
                },
                'angle': {
                    'type': 'number',
                    'description': 'Angle between the two directions.',
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
                'unit': {
                    'type': 'string',
                    'enum': [
                        'deg', 'degree', 'degrees',
                        'rad', 'radian', 'radians',
                    ],
                    'description': (
                        'Angle unit for angle=. Default: assembly units.'
                    ),
                },
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b', 'angle',
            ],
        },
        handler=_mate_angle,
        mutates=True,
    ),
    ToolSpec(
        name='mate_parallel',
        description=(
            'Hold two instance faces parallel, at whatever separation '
            'they have (Assembly.mate_parallel). instance_a / face_a '
            'and instance_b / face_b name the faces. face is +X / -Z '
            'or a named planar face — not an axis. Residual is '
            '||na × nb|| of the two face normals: zero when they are '
            'parallel or anti-parallel. Separation stays free (not '
            'coincident). Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z, or a named planar face.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b',
            ],
        },
        handler=_mate_parallel,
        mutates=True,
    ),
    ToolSpec(
        name='mate_coincident',
        description=(
            'Hold two instance faces flush — coplanar, zero gap '
            '(Assembly.mate_coincident). instance_a / face_a and '
            'instance_b / face_b name the faces. face is +X / -Z or a '
            'named planar face — not an axis. Residual is the signed '
            'separation of face_b from face_a along face_a\'s normal: '
            'zero when they share a plane. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z, or a named planar face.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b',
            ],
        },
        handler=_mate_coincident,
        mutates=True,
    ),
    ToolSpec(
        name='mate_coaxial',
        description=(
            'Hold two instance axes on the same line '
            '(Assembly.mate_concentric — coaxial). instance_a / axis_a '
            'and instance_b / axis_b name the axes. axis is X / axis.X '
            'or a named cylinder — not a face. Residual is the hypot of '
            '||da × db|| and the point-to-axis offset: zero when the '
            'axes share a line. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'axis_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Axis on instance_a: X, axis.X, or a named cylinder.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'axis_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Axis on instance_b: X, axis.X, or a named cylinder.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'axis_a', 'instance_b', 'axis_b',
            ],
        },
        handler=_mate_coaxial,
        mutates=True,
    ),
    ToolSpec(
        name='mate_perpendicular',
        description=(
            'Hold two instance faces at 90°, at whatever separation '
            'they have (Assembly.mate_perpendicular). instance_a / '
            'face_a and instance_b / face_b name the faces. face is '
            '+X / -Z or a named planar face — not an axis. Residual '
            'is |dot(na, nb)| of the two face normals: zero at 90°, '
            '1.0 when they are parallel or anti-parallel. Separation '
            'stays free (not coincident). Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z, or a named planar face.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b',
            ],
        },
        handler=_mate_perpendicular,
        mutates=True,
    ),
    ToolSpec(
        name='mate_tangent',
        description=(
            'Hold a plane tangent to a cylinder '
            '(Assembly.mate_tangent). instance_a / face_a names the '
            'plane (+X / -Z or a named planar face). instance_b / '
            'axis_b names the cylinder centreline (X, axis.X, or a '
            'named cylinder). radius is a number; pass unit or the '
            'assembly display unit is used. Residual is '
            'hypot(skew, gap): the axis parallel to the plane, and '
            'the axis radius off it along face_a\'s +normal (same '
            'sign as mate_distance). Zero or negative radius is '
            'refused. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'PartInstance that owns the plane.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'PartInstance that owns the axis.',
                },
                'axis_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Axis on instance_b: X, axis.X, or a named cylinder.'
                    ),
                },
                'radius': {
                    'type': 'number',
                    'description': (
                        'Cylinder radius, in unit. Must be positive.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: assembly units.'
                    ),
                },
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'axis_b', 'radius',
            ],
        },
        handler=_mate_tangent,
        mutates=True,
    ),
    ToolSpec(
        name='mate_fixed',
        description=(
            'Anchor a part instance at the assembly origin '
            '(Assembly.mate_fixed). instance names the PartInstance. '
            'Resets its transform to identity. Residual is always 0.0 '
            '(satisfied by construction). Default name is the instance '
            'name. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'PartInstance to anchor at the origin.',
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': ['instance'],
        },
        handler=_mate_fixed,
        mutates=True,
    ),
    ToolSpec(
        name='mate_aligned',
        description=(
            'Hold two instance axes parallel, at whatever offset '
            'they have (Assembly.mate_aligned). instance_a / axis_a '
            'and instance_b / axis_b name the axes. axis is X / axis.X '
            'or a named cylinder — not a face. Residual is ||da × db|| '
            'of the two axis directions: zero when they are parallel '
            'or anti-parallel. Offset stays free (not coaxial). Does '
            'not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'axis_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Axis on instance_a: X, axis.X, or a named cylinder.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'axis_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Axis on instance_b: X, axis.X, or a named cylinder.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'axis_a', 'instance_b', 'axis_b',
            ],
        },
        handler=_mate_aligned,
        mutates=True,
    ),
    ToolSpec(
        name='mate_hinge',
        description=(
            'Hold a one-sided plane gap: face_b is on or behind '
            'face_a (Assembly.mate_hinge). instance_a / face_a and '
            'instance_b / face_b name the faces. face is +X / -Z or a '
            'named planar face — not an axis. Residual is '
            'max(0, sep − offset) with OFFSET\'s sign '
            '(sep = dot(b − a, n_a)). Two-arg is the flush nest '
            '(offset = 0): already-satisfied (sep ≤ 0) is inactive — '
            'no invented gap. Optional clearance is a number; pass '
            'unit or the assembly display unit is used. The kernel '
            'stores offset = −clearance. Does not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z, or a named planar face.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z, or a named planar face.'
                    ),
                },
                'clearance': {
                    'type': 'number',
                    'description': (
                        'Optional nest inward distance, in unit. '
                        'Omitted is the flush nest (offset = 0).'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
                'unit': {
                    'type': 'string',
                    'description': (
                        'mm, inch, m, cm, ft. Default: assembly units.'
                    ),
                },
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b',
            ],
        },
        handler=_mate_hinge,
        mutates=True,
    ),
    ToolSpec(
        name='mate_midplane',
        description=(
            'Hold midplanes of two instances along one canonical '
            'axis (Assembly.mate_midplane). instance_a / face_a and '
            'instance_b / face_b name the faces. face is +X / -Z — '
            'not an axis. Residual is dot(mid_b − mid_a, n₊) where '
            'mid is the midpoint of each instance +axis / −axis and '
            'n₊ is the plus-face normal. Both faces must name the '
            'same axis (+X/-X, +Y/-Y, or +Z/-Z). Different spans '
            'stay free — the plus-face gap is not invented. Does '
            'not run the solver.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'instance_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'First PartInstance name.',
                },
                'face_a': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_a: +X, -Z. Same canonical '
                        'axis as face_b.'
                    ),
                },
                'instance_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Second PartInstance name.',
                },
                'face_b': {
                    'type': 'string',
                    'minLength': 1,
                    'description': (
                        'Face on instance_b: +X, -Z. Same canonical '
                        'axis as face_a.'
                    ),
                },
                'name': {'type': 'string', 'description': 'Mate name.'},
            },
            'required': [
                'instance_a', 'face_a', 'instance_b', 'face_b',
            ],
        },
        handler=_mate_midplane,
        mutates=True,
    ),
    ToolSpec(
        name='query_mates',
        description=(
            'List declared mates (name, kind, instances, entities, '
            'distance_si / angle_rad / radius_si, residual at the '
            'current pose), or look up one mate by name when name= '
            'is set. Does not run the solver. Inspect records the '
            'same rows.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'name': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Optional mate name. Omit to list every mate.',
                },
            },
        },
        handler=_query_mates,
        mutates=False,
    ),
    ToolSpec(
        name='query_named_faces',
        description=(
            'List ACTIVE named faces (identifier, alias, status, '
            'created_by), or look up one face by identifier or alias '
            'when name= is set. Identifiers only — no OCC edges.'
        ),
        input_schema={
            'type': 'object',
            'properties': {
                'name': {
                    'type': 'string',
                    'description': (
                        'Optional identifier or alias. Omit to list every '
                        'ACTIVE face.'
                    ),
                },
            },
        },
        handler=_query_named_faces,
        mutates=False,
    ),
    ToolSpec(
        name='suppress_feature',
        description=(
            'Suppress or restore a named feature '
            '(Part.suppress / Part.unsuppress). Inspect already '
            'reports suppressed on each feature. Default '
            'suppressed=true excludes the feature from rebuild; '
            'suppressed=false restores it. Does not delete the '
            'feature. Does not invent a rollback bar.'
        ),
        input_schema={
            'type': 'object',
            'additionalProperties': False,
            'properties': {
                'feature': {
                    'type': 'string',
                    'minLength': 1,
                    'description': 'Feature name on the part.',
                },
                'suppressed': {
                    'type': 'boolean',
                    'default': True,
                    'description': (
                        'true = Part.suppress; false = Part.unsuppress. '
                        'Default true.'
                    ),
                },
            },
            'required': ['feature'],
        },
        handler=_suppress_feature,
        mutates=True,
    ),
    ToolSpec(
        name='list_features',
        description='List the part feature tree (name, kind, params).',
        input_schema={'type': 'object', 'properties': {}},
        handler=_list_features,
        mutates=False,
    ),
    ToolSpec(
        name='query_bbox',
        description=(
            'Approximate axis-aligned bounding box of the part, in SI '
            'metres. Sketch-only parts are all zeros.'
        ),
        input_schema={'type': 'object', 'properties': {}},
        handler=_query_bbox,
        mutates=False,
    ),
    ToolSpec(
        name='query_volume',
        description=(
            'AABB volume from query_bbox (m³), not an OCC solid volume. '
            'Sketch-only and empty parts are 0.'
        ),
        input_schema={'type': 'object', 'properties': {}},
        handler=_query_volume,
        mutates=False,
    ),
)
