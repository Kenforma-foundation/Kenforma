"""
kenforma.analysis.clearance
===========================
Minimum clearance and interference of two or more solid bodies.

What this is
------------
A pairwise query on assembly solids. ``analyze`` takes two or more
OCC solids, :class:`~kenforma.part.Part` objects, placed
:class:`~kenforma.assembly.PartInstance` objects, or one
:class:`~kenforma.assembly.Assembly`. Each pair reports:

* the minimum clearance (``BRepExtrema_DistShapeShape``) and one
  closest point pair, in millimetres;
* the overlap volume of ``BRepAlgoAPI_Common``, in mm³;
* the faces that participate in contact or interference.

A gap is a positive clearance and empty contact. Flush faces are
contact: distance 0, volume 0, and the shared faces. Shared volume
is interference.

What this is not
----------------
* :func:`kenforma.assembly.clash.clash`. That query answers volume
  overlap yes/no and does not call a boolean. This module does call
  ``BRepAlgoAPI_Common`` so it can report the overlap volume.
* A UI. There is no dock, highlight, or command in this slice.
* A solver. Transforms are read, not written.

Honesty
-------
pythonocc-core is required. Without it the query raises
:class:`AnalysisUnavailableError` rather than guessing from boxes.
A face, shell, wire, or a part with no solid raises
:class:`AnalysisError` with code ``not_a_solid``. Fewer than two
bodies is ``too_few_bodies``. A failed ``BRepAlgoAPI_Common``
raises ``boolean_failed`` — it is never reported as contact or
clearance. Suppressed assembly instances are dropped, the same
way :func:`kenforma.assembly.clash.find_clashes` drops them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Sequence, Tuple

from kenforma.analysis.contract import (
    NO_SOLUTION,
    OCC_UNAVAILABLE,
    TOO_FEW_BODIES,
    boolean_failed,
    build_failed,
    contact_faces_failed,
    not_a_solid,
)

_Point = Tuple[float, float, float]

#: Faces this close (mm) count as contact. Same width as the clash
#: contact band: well above OCC modelling precision and well below
#: any feature anyone machines.
_CONTACT_BAND_MM = 1e-4

#: Common volume at or under this (mm³) is treated as no overlap.
#: A touching pair must stay at 0; a 5×10×10 mm overlap is 500.
_VOLUME_ZERO_MM3 = 1e-4

KIND_CLEARANCE = 'clearance'
KIND_CONTACT = 'contact'
KIND_INTERFERENCE = 'interference'


class AnalysisError(Exception):
    """A clearance query that cannot be answered.

    ``code`` is the stable contract. Tests pin that, not the sentence.
    """

    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


class AnalysisUnavailableError(AnalysisError):
    """pythonocc-core is not installed."""

    def __init__(self, message: str = OCC_UNAVAILABLE):
        super().__init__('occ_unavailable', message)


@dataclass(frozen=True)
class Clearance:
    """Minimum distance, in millimetres, and one closest point pair."""

    distance: float
    point_a: _Point
    point_b: _Point


@dataclass(frozen=True)
class ContactFace:
    """A face that participates in contact or interference.

    ``body`` is the body name passed to :func:`analyze`. ``face`` is a
    named-face identifier when the body is a Part, else ``face_<N>``
    in ``TopExp`` order. A face whose extrema against the other
    solid is at or under the contact band is listed — including a
    face that lies inside the other solid (a contained body).
    """

    body: str
    face: str


@dataclass(frozen=True)
class Interference:
    """Overlap volume (mm³) and the faces that meet or cross."""

    volume: float
    contact_faces: Tuple[ContactFace, ...]


@dataclass(frozen=True)
class PairResult:
    """Clearance and interference of one pair of solids."""

    a: str
    b: str
    kind: str
    clearance: Clearance
    interference: Interference


@dataclass(frozen=True)
class AnalysisReport:
    """Every pair of the bodies handed to :func:`analyze`.

    ``minimum_clearance`` is the smallest pair distance. It is 0 when
    any pair contacts or the crossing pair's boundaries meet.
    """

    pairs: Tuple[PairResult, ...]

    @property
    def minimum_clearance(self) -> Optional[Clearance]:
        if not self.pairs:
            return None
        return min(self.pairs, key=lambda row: row.clearance.distance).clearance

    @property
    def contacting(self) -> Tuple[PairResult, ...]:
        return tuple(row for row in self.pairs if row.kind == KIND_CONTACT)

    @property
    def interfering(self) -> Tuple[PairResult, ...]:
        return tuple(
            row for row in self.pairs if row.kind == KIND_INTERFERENCE
        )


def analyze(*bodies, names: Optional[Sequence[str]] = None) -> AnalysisReport:
    """Clearance and interference of two or more solid bodies.

    Each argument is an OCC solid, a :class:`~kenforma.part.Part`, a
    :class:`~kenforma.assembly.PartInstance`, or an
    :class:`~kenforma.assembly.Assembly` (expanded to its instances).
    A single sequence argument is unpacked the same way.

    Distances and points are millimetres. Overlap volume is mm³.
    """
    resolved = _resolve_bodies(bodies, names)
    pairs = []
    for i, left in enumerate(resolved):
        for right in resolved[i + 1:]:
            pairs.append(_analyze_pair(left, right))
    return AnalysisReport(tuple(pairs))


def clearance(a, b, *, name_a: str = 'a', name_b: str = 'b') -> Clearance:
    """Minimum clearance and closest points of two solids."""
    report = analyze(a, b, names=(name_a, name_b))
    return report.pairs[0].clearance


def interference(a, b, *, name_a: str = 'a', name_b: str = 'b') -> Interference:
    """Overlap volume and contact faces of two solids."""
    report = analyze(a, b, names=(name_a, name_b))
    return report.pairs[0].interference


def _resolve_bodies(bodies, names) -> list:
    items = list(bodies)
    from_assembly = False
    if len(items) == 1 and _is_assembly(items[0]):
        from_assembly = True
        items = _live_instances(items[0])
    elif len(items) == 1 and _is_body_sequence(items[0]):
        items = list(items[0])
    if len(items) < 2:
        if from_assembly:
            return []
        raise AnalysisError('too_few_bodies', TOO_FEW_BODIES)
    labels = _body_names(items, names)
    for item, name in zip(items, labels):
        _refuse_nonsolid_authoring(item, name)
    return [
        _resolve_body(item, labels[index])
        for index, item in enumerate(items)
    ]


def _refuse_nonsolid_authoring(item, name: str) -> None:
    """Refuse a non-solid Part or a non-shape before OCC is required."""
    from kenforma.part.active import has_active_solid

    if _is_instance(item):
        part = item.part
        if part is None or not has_active_solid(part):
            raise AnalysisError('not_a_solid', not_a_solid(name))
        return
    if _is_part(item):
        if not has_active_solid(item):
            raise AnalysisError('not_a_solid', not_a_solid(name))
        return
    if _is_occ_shape(item) or _is_assembly(item):
        return
    raise AnalysisError('not_a_solid', not_a_solid(name))


def _body_names(items, names) -> list[str]:
    if names is None:
        raw = [_default_name(item, index) for index, item in enumerate(items)]
    else:
        given = list(names)
        if len(given) != len(items):
            raise AnalysisError(
                'bad_names',
                f'names has {len(given)} entries; there are {len(items)} bodies.',
            )
        raw = [str(name) for name in given]
    used: dict[str, int] = {}
    unique = []
    for name in raw:
        count = used.get(name, 0) + 1
        used[name] = count
        unique.append(name if count == 1 else f'{name}_{count}')
    return unique


def _default_name(item, index: int) -> str:
    if isinstance(item, str) and item.strip():
        return item.strip()
    name = getattr(item, 'name', None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    return f'body_{index}'


def _is_body_sequence(obj) -> bool:
    if isinstance(obj, (str, bytes)):
        return False
    if _is_occ_shape(obj) or _is_part(obj) or _is_instance(obj):
        return False
    return hasattr(obj, '__iter__')


def _live_instances(assembly) -> list:
    """Instance list for analysis: skip suppressed and part-less slots.

    Same filter :func:`kenforma.assembly.clash.find_clashes` uses.
    A suppressed overlapping body must not appear as a pair.
    """
    return [
        inst for inst in assembly.instances
        if getattr(inst, 'part', None) is not None
        and not bool(getattr(inst, 'suppressed', False))
    ]


def _is_assembly(obj) -> bool:
    return (
        obj is not None
        and hasattr(obj, 'instances')
        and hasattr(obj, 'n_instances')
        and callable(getattr(obj, 'clashes', None))
    )


def _is_instance(obj) -> bool:
    return (
        obj is not None
        and getattr(obj, 'part', None) is not None
        and hasattr(obj, 'transform')
        and hasattr(obj, 'source_path')
    )


def _is_part(obj) -> bool:
    return (
        obj is not None
        and callable(getattr(obj, 'named_faces', None))
        and hasattr(obj, 'active_features')
    )


def _is_occ_shape(obj) -> bool:
    return (
        obj is not None
        and callable(getattr(obj, 'ShapeType', None))
        and callable(getattr(obj, 'IsNull', None))
    )


def _resolve_body(item, name: str):
    if _is_instance(item):
        return _body_from_instance(item, name)
    if _is_part(item):
        return _body_from_part(item, name)
    if _is_occ_shape(item):
        _require_occ()
        if not _has_solid(item):
            raise AnalysisError('not_a_solid', not_a_solid(name))
        return _Body(name, item, _fallback_faces(item, name))
    raise AnalysisError('not_a_solid', not_a_solid(name))


@dataclass
class _Body:
    name: str
    shape: object
    faces: Tuple[Tuple[str, object], ...]


def _body_from_part(part, name: str) -> _Body:
    from kenforma.part.active import has_active_solid

    if not has_active_solid(part):
        raise AnalysisError('not_a_solid', not_a_solid(name))
    shape, faces = _evaluate_part(part, name)
    return _Body(name, shape, faces)


def _body_from_instance(inst, name: str) -> _Body:
    from kenforma.part.active import has_active_solid

    part = inst.part
    if part is None or not has_active_solid(part):
        raise AnalysisError('not_a_solid', not_a_solid(name))
    shape, faces = _evaluate_part(part, name)
    placed = _place_instance(shape, inst)
    placed_faces = tuple(
        (ident, _place_instance(face, inst)) for ident, face in faces
    )
    return _Body(name, placed, placed_faces or _fallback_faces(placed, name))


def _evaluate_part(part, name: str):
    _require_occ()
    from kenforma.export.step import ExportUnavailableError, FeatureEvaluator

    try:
        compound, solids = FeatureEvaluator(part).evaluate()
    except AnalysisError:
        raise
    except ExportUnavailableError as exc:
        raise AnalysisUnavailableError(str(exc) or OCC_UNAVAILABLE) from exc
    except Exception as exc:
        raise AnalysisError('build_failed', build_failed(name, exc)) from exc
    if solids:
        shape = solids[0] if len(solids) == 1 else _compound(solids)
    else:
        shape = compound
    if shape is None or not _has_solid(shape):
        raise AnalysisError('not_a_solid', not_a_solid(name))
    faces = _named_faces(part, name) or _fallback_faces(shape, name)
    return shape, faces


def _named_faces(part, name: str) -> Tuple[Tuple[str, object], ...]:
    from kenforma.geometry.face import FaceStatus

    try:
        candidates = list(part.named_faces())
    except Exception as exc:
        raise AnalysisError(
            'contact_faces', contact_faces_failed(name, exc),
        ) from exc
    found = []
    for face in candidates:
        if getattr(face, 'status', None) not in (None, FaceStatus.ACTIVE):
            continue
        ident = getattr(face, 'identifier', None) or getattr(face, 'alias', None)
        if not ident:
            continue
        try:
            occs = face.occ_faces()
        except Exception as exc:
            raise AnalysisError(
                'contact_faces',
                contact_faces_failed(f'{name}.{ident}', exc),
            ) from exc
        for occ in occs or ():
            if occ is not None:
                found.append((str(ident), occ))
    return tuple(found)


def _fallback_faces(shape, name: str) -> Tuple[Tuple[str, object], ...]:
    return tuple(
        (f'{name}.face_{index}', face)
        for index, face in enumerate(_iter_faces(shape))
    )


def _place_instance(shape, inst):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

    xform = BRepBuilderAPI_Transform(
        shape, _gp_trsf(_transform_mm(inst.transform)), True,
    )
    return xform.Shape()


def _transform_mm(transform) -> list:
    """Instance 4×4 with its translation converted to millimetres.

    Same convention as :mod:`kenforma.assembly.clash`: FeatureEvaluator
    solids are millimetres; ``PartInstance.transform`` is SI metres.
    """
    return [
        [float(transform[r][0]), float(transform[r][1]),
         float(transform[r][2]),
         float(transform[r][3]) * 1000.0 if r < 3 else float(transform[r][3])]
        for r in range(4)
    ]


def _gp_trsf(matrix):
    from OCC.Core.gp import gp_Trsf

    trsf = gp_Trsf()
    trsf.SetValues(
        matrix[0][0], matrix[0][1], matrix[0][2], matrix[0][3],
        matrix[1][0], matrix[1][1], matrix[1][2], matrix[1][3],
        matrix[2][0], matrix[2][1], matrix[2][2], matrix[2][3],
    )
    return trsf


def _analyze_pair(left: _Body, right: _Body) -> PairResult:
    distance, point_a, point_b = _closest_points(left.shape, right.shape)
    if _bbox_distance_mm(left.shape, right.shape) > _CONTACT_BAND_MM:
        volume = 0.0
    else:
        volume = _common_volume_mm3(
            left.shape, right.shape, name_a=left.name, name_b=right.name,
        )
    if volume > _VOLUME_ZERO_MM3:
        kind = KIND_INTERFERENCE
    elif distance <= _CONTACT_BAND_MM:
        kind = KIND_CONTACT
    else:
        kind = KIND_CLEARANCE
    faces = ()
    if kind != KIND_CLEARANCE:
        faces = _contact_faces(left, right)
    return PairResult(
        left.name,
        right.name,
        kind,
        Clearance(distance, point_a, point_b),
        Interference(volume if volume > _VOLUME_ZERO_MM3 else 0.0, faces),
    )


def _closest_points(shape_a, shape_b) -> tuple:
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    try:
        extrema = BRepExtrema_DistShapeShape(shape_a, shape_b)
        extrema.Perform()
    except Exception as exc:
        raise AnalysisError('no_solution', NO_SOLUTION) from exc
    if not extrema.IsDone() or extrema.NbSolution() < 1:
        raise AnalysisError('no_solution', NO_SOLUTION)
    point_a = extrema.PointOnShape1(1)
    point_b = extrema.PointOnShape2(1)
    return (
        max(0.0, float(extrema.Value())),
        (float(point_a.X()), float(point_a.Y()), float(point_a.Z())),
        (float(point_b.X()), float(point_b.Y()), float(point_b.Z())),
    )


def _common_volume_mm3(shape_a, shape_b, *, name_a='a', name_b='b') -> float:
    common = _common_shape(
        shape_a, shape_b, name_a=name_a, name_b=name_b,
    )
    if common is None:
        return 0.0
    return max(0.0, _volume_mm3(common))


def _common_shape(shape_a, shape_b, *, name_a='a', name_b='b'):
    """Intersection solid, or ``None`` when Common succeeds and is empty.

    A failed boolean raises :class:`AnalysisError` ``boolean_failed``.
    It is never treated as zero volume: that would classify a real
    overlap as contact or clearance.
    """
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.TopTools import TopTools_ListOfShape

    try:
        op = BRepAlgoAPI_Common()
        args = TopTools_ListOfShape()
        args.Append(shape_a)
        tools = TopTools_ListOfShape()
        tools.Append(shape_b)
        op.SetArguments(args)
        op.SetTools(tools)
        setter = getattr(op, 'SetNonDestructive', None)
        if callable(setter):
            setter(True)
        op.Build()
    except AnalysisError:
        raise
    except Exception as exc:
        raise AnalysisError(
            'boolean_failed', boolean_failed(name_a, name_b, exc),
        ) from exc
    report = _common_report(op)
    if hasattr(op, 'HasErrors') and op.HasErrors():
        raise AnalysisError(
            'boolean_failed', boolean_failed(name_a, name_b, report or 'HasErrors'),
        )
    if not op.IsDone():
        raise AnalysisError(
            'boolean_failed',
            boolean_failed(name_a, name_b, report or 'not IsDone'),
        )
    try:
        shape = op.Shape()
    except Exception as exc:
        raise AnalysisError(
            'boolean_failed', boolean_failed(name_a, name_b, exc),
        ) from exc
    if shape is None:
        return None
    try:
        if shape.IsNull():
            return None
    except Exception as exc:
        raise AnalysisError(
            'boolean_failed', boolean_failed(name_a, name_b, exc),
        ) from exc
    return shape


def _common_report(op) -> str:
    dumper = getattr(op, 'DumpErrorsToString', None)
    if callable(dumper):
        try:
            text = str(dumper()).strip()
            if text:
                return text
        except Exception:
            pass
    return ''


def _bbox_distance_mm(shape_a, shape_b) -> float:
    """Gap between OCC AABBs, millimetres. 0 when the boxes meet or overlap.

    A void box returns 0 so Common still runs — a missing box is not
    a clearance.
    """
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box_a = Bnd_Box()
    box_b = Bnd_Box()
    brepbndlib.Add(shape_a, box_a)
    brepbndlib.Add(shape_b, box_b)
    if box_a.IsVoid() or box_b.IsVoid():
        return 0.0
    distance = getattr(box_a, 'Distance', None)
    if callable(distance):
        return max(0.0, float(distance(box_b)))
    return _aabb_gap_mm(box_a.Get(), box_b.Get())


def _aabb_gap_mm(box_a, box_b) -> float:
    ax0, ay0, az0, ax1, ay1, az1 = (float(v) for v in box_a)
    bx0, by0, bz0, bx1, by1, bz1 = (float(v) for v in box_b)
    dx = max(0.0, ax0 - bx1, bx0 - ax1)
    dy = max(0.0, ay0 - by1, by0 - ay1)
    dz = max(0.0, az0 - bz1, bz0 - az1)
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def _contact_faces(left: _Body, right: _Body) -> Tuple[ContactFace, ...]:
    found = []
    seen = set()
    for ident, face in left.faces:
        if _face_touches(face, right.shape) and ident not in seen:
            seen.add(ident)
            found.append(ContactFace(left.name, ident))
    for ident, face in right.faces:
        if _face_touches(face, left.shape) and ident not in seen:
            seen.add(ident)
            found.append(ContactFace(right.name, ident))
    return tuple(found)


def _face_touches(face, other_shape) -> bool:
    distance, _a, _b = _closest_points(face, other_shape)
    return distance <= _CONTACT_BAND_MM


def _has_solid(shape) -> bool:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    if shape is None:
        return False
    try:
        if shape.IsNull():
            return False
    except Exception:
        return False
    if int(shape.ShapeType()) == int(TopAbs_SOLID):
        return True
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    return bool(walk.More())


def _iter_faces(shape) -> Iterable:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        yield topods.Face(explorer.Current())
        explorer.Next()


def _compound(shapes):
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _require_occ() -> None:
    try:
        import OCC.Core.BRepExtrema  # noqa: F401
        import OCC.Core.BRepAlgoAPI  # noqa: F401
    except ImportError as exc:
        raise AnalysisUnavailableError(OCC_UNAVAILABLE) from exc
