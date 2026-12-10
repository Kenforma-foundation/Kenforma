"""
kenforma.geometry.measure
=========================
Measurements on a built part, addressed by the names the part already has.

Faces answer to the identifier :meth:`kenforma.part.Part.named_face`
accepts (``Block.top``, an alias) and to a suffix when exactly one
active face carries it (``top``, ``bore``). Edges answer to
``<face>.edge_<N>``, and the face half of that selector uses the same
rule, so ``top.edge_0`` and ``Block.top.edge_0`` are one edge.

Numbers are the solid's own, in the millimetres OpenCASCADE works in.
The seat that shows them (:mod:`kenforma.ui.measure_tool`) converts
into the document's units. This module does not.

``distance`` is ``BRepExtrema_DistShapeShape``: the minimum distance
and the two closest points. ``angle`` is the smaller angle between two
planar faces or two straight edges. A face that is not a plane raises
:class:`MeasureError` with code ``not_planar``. A name nothing has
raises ``unknown_entity``.

Not offered yet: a radius or a diameter, a distance that starts from a
point or a vertex, and the angle between a line and a plane. The angle
between a face and an edge raises ``incompatible_pair``. Distance
between that pair does not.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, Tuple

from kenforma.geometry.edge import NamedEdge
from kenforma.geometry.face import NamedFace

_Point = Tuple[float, float, float]


class MeasureError(Exception):
    """A measurement that cannot be answered.

    ``code`` is the stable contract. Tests pin that, not the sentence.
    """

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class Distance:
    """Minimum distance, in millimetres, and the two closest points."""

    value: float
    point_a: _Point
    point_b: _Point


@dataclass(frozen=True)
class MassProperties:
    """Volume, surface area, and centre of mass of the built solid.

    ``volume`` is mm³, ``surface_area`` is mm², and ``centre_of_mass``
    is millimetres in the part's modelling frame. ``mass`` is kilograms
    and is present only when ``density`` (kg/m³) was passed to
    :func:`mass_properties`.
    """

    volume: float
    surface_area: float
    centre_of_mass: _Point
    mass: Optional[float] = None


def distance(part, a: str, b: str) -> Distance:
    """Minimum distance between two named faces or edges.

    The points are on the entities, in millimetres, and are one closest
    pair — a parallel pair has many.
    """
    entity_a = resolve_entity(part, a)
    entity_b = resolve_entity(part, b)
    shape_a = _shape_of(entity_a, a)
    shape_b = _shape_of(entity_b, b)
    try:
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

        extrema = BRepExtrema_DistShapeShape(shape_a, shape_b)
        extrema.Perform()
    except MeasureError:
        raise
    except Exception as exc:
        raise MeasureError(
            'no_solution',
            f'No minimum distance between {a!r} and {b!r}.',
        ) from exc
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        raise MeasureError(
            'no_solution',
            f'No minimum distance between {a!r} and {b!r}.',
        )
    point_a = extrema.PointOnShape1(1)
    point_b = extrema.PointOnShape2(1)
    return Distance(
        max(0.0, float(extrema.Value())),
        (float(point_a.X()), float(point_a.Y()), float(point_a.Z())),
        (float(point_b.X()), float(point_b.Y()), float(point_b.Z())),
    )


def angle(part, a: str, b: str) -> float:
    """Smaller angle, in degrees, between two planes or two lines.

    Zero is parallel. A right corner is 90. The result stays in
    ``[0, 90]``: opposite face normals are the same plane.
    """
    entity_a = resolve_entity(part, a)
    entity_b = resolve_entity(part, b)
    if isinstance(entity_a, NamedFace) and isinstance(entity_b, NamedFace):
        normal_a = _plane_normal(_shape_of(entity_a, a))
        if normal_a is None:
            raise MeasureError('not_planar', f'{a!r} is not a planar face.')
        normal_b = _plane_normal(_shape_of(entity_b, b))
        if normal_b is None:
            raise MeasureError('not_planar', f'{b!r} is not a planar face.')
        return _angle_deg(normal_a, normal_b)
    if isinstance(entity_a, NamedEdge) and isinstance(entity_b, NamedEdge):
        direction_a = _line_direction(_shape_of(entity_a, a))
        if direction_a is None:
            raise MeasureError('not_linear', f'{a!r} is not a straight edge.')
        direction_b = _line_direction(_shape_of(entity_b, b))
        if direction_b is None:
            raise MeasureError('not_linear', f'{b!r} is not a straight edge.')
        return _angle_deg(direction_a, direction_b)
    raise MeasureError(
        'incompatible_pair',
        'Angle needs two planar faces or two straight edges.',
    )


def length(part, edge: str) -> float:
    """Arc length of a named edge, in millimetres."""
    entity = resolve_entity(part, edge)
    if not isinstance(entity, NamedEdge):
        raise MeasureError('not_an_edge', f'{edge!r} is a face, not an edge.')
    return _gprop_mass(_shape_of(entity, edge), 'linear')


def area(part, face: str) -> float:
    """Area of a named face, in square millimetres.

    A name that owns several OpenCASCADE faces — a bore split at the
    cylinder seam — is the sum of those faces.
    """
    entity = resolve_entity(part, face)
    if isinstance(entity, NamedEdge):
        raise MeasureError('not_a_face', f'{face!r} is an edge, not a face.')
    return _gprop_mass(_shape_of(entity, face), 'surface')


def mass_properties(part, density=None) -> MassProperties:
    """Volume, surface area, and centre of mass of the built solid.

    These are part-local (Lead ruling): ``Part.set_pose`` does not
    change them. The evaluator runs with ``posed=False``.

    ``density`` is kilograms per cubic metre. Omit it and ``mass`` is
    None; pass it and ``mass`` is kilograms.
    """
    shape = _built_solid(part)
    volume, centre = _volume_and_centre(shape)
    surface = _gprop_mass(shape, 'surface')
    mass = None
    if density is not None:
        try:
            density_kg_m3 = float(density)
        except (TypeError, ValueError) as exc:
            raise MeasureError(
                'bad_density',
                'density must be a number of kg/m³, or omitted.',
            ) from exc
        if density_kg_m3 < 0.0 or not math.isfinite(density_kg_m3):
            raise MeasureError(
                'bad_density',
                'density must be a non-negative finite number of kg/m³.',
            )
        mass = density_kg_m3 * volume * 1e-9
    return MassProperties(volume, surface, centre, mass)


def resolve_entity(part, name: str):
    """The :class:`NamedFace` or :class:`NamedEdge` ``name`` addresses.

    Raises :class:`MeasureError` ``unknown_entity`` when nothing active
    has that name, ``ambiguous_entity`` when a short name hits more than
    one face, and ``not_active`` when the face is in the registry but
    no longer on the boundary.
    """
    token = str(name).strip()
    if not token:
        raise MeasureError('unknown_entity', 'No face or edge was named.')

    face_token, separator, index_text = token.rpartition('.edge_')
    if separator and face_token and index_text.isdigit():
        face = _resolve_face(part, face_token)
        _require_occ()
        canonical = f'{face.identifier}.edge_{int(index_text)}'
        try:
            return part.named_edge(canonical)
        except (KeyError, ValueError, IndexError, RuntimeError) as exc:
            raise MeasureError(
                'unknown_entity',
                f'No edge named {token!r}.',
            ) from exc

    return _resolve_face(part, token)


def _resolve_face(part, name: str) -> NamedFace:
    from kenforma.geometry.registry import FaceNotActiveError

    try:
        face = part.named_face(name)
    except FaceNotActiveError as exc:
        raise MeasureError('not_active', str(exc)) from exc
    except KeyError:
        face = None
    if isinstance(face, NamedFace):
        return face

    matches = [
        candidate for candidate in part.named_faces()
        if _suffix(candidate.identifier) == name
        or (candidate.alias or '') == name
    ]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        idents = ', '.join(sorted(item.identifier for item in matches))
        raise MeasureError(
            'ambiguous_entity',
            f'{name!r} matches more than one face: {idents}.',
        )
    raise MeasureError('unknown_entity', f'No face or edge named {name!r}.')


def _suffix(identifier: str) -> str:
    return identifier.rsplit('.', 1)[-1]


def _require_occ() -> None:
    try:
        import OCC.Core.BRepGProp  # noqa: F401
    except ImportError as exc:
        raise MeasureError(
            'occ_unavailable',
            'OpenCASCADE is not available, so this measurement cannot '
            'be computed.',
        ) from exc


def _shape_of(entity, name: str):
    _require_occ()
    if isinstance(entity, NamedEdge):
        shape = entity.occ_edge()
        if shape is None:
            raise MeasureError(
                'unbound',
                f'{name!r} did not bind to an edge on the built solid.',
            )
        return shape
    faces = entity.occ_faces()
    if not faces:
        raise MeasureError(
            'unbound',
            f'{name!r} did not bind to a face on the built solid.',
        )
    if len(faces) == 1:
        return faces[0]
    return _compound(faces)


def _built_solid(part):
    _require_occ()
    from kenforma.export.step import ExportUnavailableError, FeatureEvaluator

    try:
        compound, solids = FeatureEvaluator(part, posed=False).evaluate()
    except MeasureError:
        raise
    except ExportUnavailableError as exc:
        raise MeasureError('occ_unavailable', str(exc)) from exc
    except Exception as exc:
        raise MeasureError(
            'build_failed',
            f'The part did not build: {exc}',
        ) from exc
    from kenforma.export._step.surfaces import shape_has_solid
    from kenforma.part.surfaces import (
        MASS_PROPERTIES_SURFACE_BODY,
        MASS_PROPERTIES_SURFACE_BODY_CODE,
    )

    true_solids = [item for item in (solids or []) if shape_has_solid(item)]
    if true_solids:
        if len(true_solids) == 1:
            return true_solids[0]
        return _compound(true_solids)
    if compound is not None and shape_has_solid(compound):
        return compound
    if _looks_like_surface_body(compound, solids):
        raise MeasureError(
            MASS_PROPERTIES_SURFACE_BODY_CODE,
            MASS_PROPERTIES_SURFACE_BODY,
        )
    if compound is None:
        raise MeasureError('build_failed', 'The part built no solid.')
    return compound


def _looks_like_surface_body(compound, shapes) -> bool:
    """True when the build produced faces/shells and no solid."""
    from kenforma.export._step.surfaces import shape_has_solid

    candidates = [item for item in ((shapes or []) + [compound]) if item is not None]
    if not candidates:
        return False
    if any(shape_has_solid(item) for item in candidates):
        return False
    return True


def _compound(shapes):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _gprop_mass(shape, kind: str) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    if kind == 'linear':
        brepgprop.LinearProperties(shape, props)
    elif kind == 'surface':
        brepgprop.SurfaceProperties(shape, props)
    else:
        brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _volume_and_centre(shape) -> tuple:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    centre = props.CentreOfMass()
    return float(props.Mass()), (
        float(centre.X()), float(centre.Y()), float(centre.Z()),
    )


def _iter_faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        yield topods.Face(explorer.Current())
        explorer.Next()


def _plane_normal(shape) -> Optional[_Point]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane

    normal = None
    any_face = False
    for face in _iter_faces(shape):
        any_face = True
        adaptor = BRepAdaptor_Surface(face, True)
        if adaptor.GetType() != GeomAbs_Plane:
            return None
        direction = adaptor.Plane().Axis().Direction()
        unit = _unit((direction.X(), direction.Y(), direction.Z()))
        if unit is None:
            return None
        if normal is None:
            normal = unit
        elif abs(_dot(normal, unit)) < 1.0 - 1e-6:
            return None
    if not any_face:
        return None
    return normal


def _line_direction(shape) -> Optional[_Point]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    curve = BRepAdaptor_Curve(shape)
    if curve.GetType() != GeomAbs_Line:
        return None
    direction = curve.Line().Direction()
    return _unit((direction.X(), direction.Y(), direction.Z()))


def _unit(triple) -> Optional[_Point]:
    values = [float(item) for item in triple]
    span = math.sqrt(sum(item * item for item in values))
    if span <= 1e-12:
        return None
    return (values[0] / span, values[1] / span, values[2] / span)


def _dot(left: _Point, right: _Point) -> float:
    return left[0] * right[0] + left[1] * right[1] + left[2] * right[2]


def _cross(left: _Point, right: _Point) -> _Point:
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _angle_deg(left: _Point, right: _Point) -> float:
    """Smaller angle, in degrees, in ``[0, 90]``.

    ``atan2`` of the cross-product magnitude and the absolute dot
    product. ``acos`` of the dot product collapses a 1e-8 radian
    misalignment to 0.
    """
    crossed = _cross(left, right)
    sine = math.sqrt(_dot(crossed, crossed))
    cosine = abs(_dot(left, right))
    return math.degrees(math.atan2(sine, cosine))
