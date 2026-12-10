"""Automated DFM & CAM manufacturability analysis engine (Phase 4).

Lazy-OCC analyzers with deterministic JSON serialization and strict Pint validation:
- :func:`analyze_draft`: draft & undercut classification against pull direction.
- :func:`analyze_wall_thickness`: inward-normal ray probing (``thin_wall``/``thick_wall``).
- :func:`analyze_internal_corners`: sharp concave edges & undersized internal fillets.
- :func:`run_dfm_report`: unified :class:`DFMReport` with ``.to_dict()``.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.units import degree, mm


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 1.0 * mm), got {type(val).__name__}.')
    try:
        return float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc


def _req_ang_deg(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires an angle Quantity (e.g. 1.0 * degree), got {type(val).__name__}.')
    try:
        return float(val.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be an angle Quantity: {exc}') from exc


def _unit_vec3(vec: tuple[float, float, float], name: str = 'pull_direction') -> tuple[float, float, float]:
    if len(vec) != 3:
        raise ValueError(f'{name} must be a 3-tuple, got length {len(vec)}')
    x, y, z = float(vec[0]), float(vec[1]), float(vec[2])
    mag = math.sqrt(x * x + y * y + z * z)
    if mag <= 1e-12 or not math.isfinite(mag):
        raise ValueError(f'{name} must be a finite non-zero 3-vector, got {vec!r}')
    return x / mag, y / mag, z / mag


def _resolve_occ_shape(part_or_shape: Any) -> Any:
    """Resolve a ``Part`` or ``TopoDS_Shape`` into a non-null OCC shape."""
    if part_or_shape is None:
        raise ValueError('part_or_shape must not be None.')
    if hasattr(part_or_shape, 'ShapeType') and hasattr(part_or_shape, 'IsNull'):
        if part_or_shape.IsNull():
            raise ValueError('TopoDS_Shape is null.')
        return part_or_shape
    if hasattr(part_or_shape, '_features'):
        from kenforma.export._step.evaluator import FeatureEvaluator
        compound, _solids = FeatureEvaluator(part_or_shape).evaluate(use_cache=False)
        if compound is None or compound.IsNull():
            raise ValueError('Part evaluated to a null solid.')
        return compound
    raise TypeError(
        f'Expected a Kenforma Part or OCC TopoDS_Shape, got {type(part_or_shape).__name__}.'
    )


def _unique_faces(shape: Any) -> list[Any]:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    fmap = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        fmap.Add(walk.Current())
        walk.Next()
    return [topods.Face(fmap.FindKey(i)) for i in range(1, fmap.Size() + 1)]


def _face_area_mm2(face: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return float(props.Mass())


def _sample_face_points_normals(
    face: Any, max_samples: int = 5
) -> list[tuple[tuple[float, float, float], tuple[float, float, float]]]:
    """Sample interior ``(point_mm, unit_outward_normal)`` pairs on ``face``."""
    from OCC.Core.BRepGProp import BRepGProp_Face
    from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt, gp_Pnt2d, gp_Vec

    gface = BRepGProp_Face(face)
    u1, u2, v1, v2 = gface.Bounds()
    if not all(math.isfinite(x) for x in (u1, u2, v1, v2)):
        return []

    fclass = BRepTopAdaptor_FClass2d(face, 1e-6)
    fracs = (0.5,) if max_samples <= 1 else (0.5, 0.25, 0.75)
    grid = [(0.5, 0.5)]
    if max_samples > 1:
        for fu in fracs:
            for fv in fracs:
                if (fu, fv) != (0.5, 0.5):
                    grid.append((fu, fv))

    samples: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    for fu, fv in grid:
        if len(samples) >= max_samples:
            break
        u = u1 + fu * (u2 - u1)
        v = v1 + fv * (v2 - v1)
        state = fclass.Perform(gp_Pnt2d(u, v))
        if state not in (TopAbs_IN, TopAbs_ON):
            continue
        p, n = gp_Pnt(), gp_Vec()
        gface.Normal(u, v, p, n)
        mag = n.Magnitude()
        if mag <= 1e-12:
            continue
        samples.append(((p.X(), p.Y(), p.Z()), (n.X() / mag, n.Y() / mag, n.Z() / mag)))

    if not samples:
        u, v = 0.5 * (u1 + u2), 0.5 * (v1 + v2)
        p, n = gp_Pnt(), gp_Vec()
        gface.Normal(u, v, p, n)
        mag = n.Magnitude()
        if mag > 1e-12:
            samples.append(((p.X(), p.Y(), p.Z()), (n.X() / mag, n.Y() / mag, n.Z() / mag)))
    return samples


# ---------------------------------------------------------------------------
# Draft & Undercut Analysis
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DFMDraftFace:
    face_index: int
    classification: str  # positive_draft | negative_draft | neutral_draft | planar_cap
    min_draft_deg: float
    max_draft_deg: float
    area_mm2: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'face_index': self.face_index,
            'classification': self.classification,
            'min_draft_deg': round(self.min_draft_deg, 4),
            'max_draft_deg': round(self.max_draft_deg, 4),
            'area_mm2': round(self.area_mm2, 4),
        }


@dataclass(frozen=True)
class DFMDraftResult:
    pull_direction: tuple[float, float, float]
    min_draft_angle_deg: float
    faces: tuple[DFMDraftFace, ...]
    positive_faces: tuple[int, ...]
    negative_faces: tuple[int, ...]
    neutral_faces: tuple[int, ...]
    planar_cap_faces: tuple[int, ...]

    @property
    def passed(self) -> bool:
        return not self.negative_faces and not self.neutral_faces

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed': self.passed,
            'pull_direction': [round(c, 6) for c in self.pull_direction],
            'min_draft_angle_deg': round(self.min_draft_angle_deg, 4),
            'positive_count': len(self.positive_faces),
            'negative_count': len(self.negative_faces),
            'neutral_count': len(self.neutral_faces),
            'planar_cap_count': len(self.planar_cap_faces),
            'faces': [f.to_dict() for f in self.faces],
        }


def analyze_draft(
    part_or_shape: Any,
    pull_direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
    *,
    min_draft_angle: Any = 1.0 * degree,
) -> DFMDraftResult:
    """Classify every solid face against ``pull_direction`` for mold release."""
    min_deg = _req_ang_deg(min_draft_angle, 'min_draft_angle')
    if min_deg < 0.0 or min_deg >= 85.0:
        raise ValueError(f'min_draft_angle must be in [0, 85) degrees, got {min_deg}')
    dx, dy, dz = _unit_vec3(pull_direction, 'pull_direction')
    shape = _resolve_occ_shape(part_or_shape)

    results, pos_idx, neg_idx, neu_idx, cap_idx = [], [], [], [], []
    for idx, face in enumerate(_unique_faces(shape)):
        samples = _sample_face_points_normals(face, max_samples=5)
        if not samples:
            continue
        angles = [
            math.degrees(math.asin(max(-1.0, min(1.0, nx * dx + ny * dy + nz * dz))))
            for _p, (nx, ny, nz) in samples
        ]
        min_a, max_a = min(angles), max(angles)
        if all(abs(a) >= 85.0 for a in angles):
            cls, bucket = 'planar_cap', cap_idx
        elif min_a <= -min_deg:
            cls, bucket = 'negative_draft', neg_idx
        elif min_a >= min_deg:
            cls, bucket = 'positive_draft', pos_idx
        else:
            cls, bucket = 'neutral_draft', neu_idx
        bucket.append(idx)
        results.append(DFMDraftFace(idx, cls, min_a, max_a, _face_area_mm2(face)))

    return DFMDraftResult(
        (dx, dy, dz), min_deg, tuple(results),
        tuple(pos_idx), tuple(neg_idx), tuple(neu_idx), tuple(cap_idx),
    )


# ---------------------------------------------------------------------------
# Wall Thickness Ray-Probing Analysis
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class WallThicknessFace:
    face_index: int
    min_thickness_mm: float
    max_thickness_mm: float
    sample_count: int
    violation: str | None  # 'thin_wall' | 'thick_wall' | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'face_index': self.face_index,
            'min_thickness_mm': round(self.min_thickness_mm, 4),
            'max_thickness_mm': round(self.max_thickness_mm, 4),
            'sample_count': self.sample_count,
            'violation': self.violation,
        }


@dataclass(frozen=True)
class WallThicknessResult:
    min_thickness_limit_mm: float
    max_thickness_limit_mm: float | None
    global_min_mm: float | None
    global_max_mm: float | None
    faces: tuple[WallThicknessFace, ...]
    thin_wall_faces: tuple[int, ...]
    thick_wall_faces: tuple[int, ...]

    @property
    def passed(self) -> bool:
        return not self.thin_wall_faces and not self.thick_wall_faces

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed': self.passed,
            'min_thickness_limit_mm': round(self.min_thickness_limit_mm, 4),
            'max_thickness_limit_mm': None if self.max_thickness_limit_mm is None else round(self.max_thickness_limit_mm, 4),
            'global_min_mm': None if self.global_min_mm is None else round(self.global_min_mm, 4),
            'global_max_mm': None if self.global_max_mm is None else round(self.global_max_mm, 4),
            'thin_wall_count': len(self.thin_wall_faces),
            'thick_wall_count': len(self.thick_wall_faces),
            'faces': [f.to_dict() for f in self.faces],
        }


def analyze_wall_thickness(
    part_or_shape: Any,
    *,
    min_thickness: Any = 1.0 * mm,
    max_thickness: Any | None = None,
    samples_per_face: int = 5,
) -> WallThicknessResult:
    """Probe solid wall thickness by casting inward-normal rays from each face."""
    min_t = _req_len_mm(min_thickness, 'min_thickness')
    if min_t <= 0.0:
        raise ValueError(f'min_thickness must be > 0, got {min_t}')
    max_t = None if max_thickness is None else _req_len_mm(max_thickness, 'max_thickness')
    if max_t is not None and max_t <= min_t:
        raise ValueError(f'max_thickness ({max_t}) must exceed min_thickness ({min_t}).')
    if samples_per_face < 1:
        raise ValueError(f'samples_per_face must be >= 1, got {samples_per_face}')

    shape = _resolve_occ_shape(part_or_shape)
    from OCC.Core.IntCurvesFace import IntCurvesFace_ShapeIntersector
    from OCC.Core.gp import gp_Dir, gp_Lin, gp_Pnt

    inter = IntCurvesFace_ShapeIntersector()
    inter.Load(shape, 1e-5)
    eps = 1e-3
    face_rows, thin_idx, thick_idx, all_hits = [], [], [], []

    for idx, face in enumerate(_unique_faces(shape)):
        hits = []
        for (px, py, pz), (nx, ny, nz) in _sample_face_points_normals(face, samples_per_face):
            ray = gp_Lin(gp_Pnt(px - eps * nx, py - eps * ny, pz - eps * nz), gp_Dir(-nx, -ny, -nz))
            inter.Perform(ray, 0.0, 1e6)
            if not inter.IsDone() or inter.NbPnt() == 0:
                continue
            ws = [float(inter.WParameter(i)) for i in range(1, inter.NbPnt() + 1) if inter.WParameter(i) > eps]
            if ws:
                hits.append(min(ws) + eps)
        if not hits:
            continue
        f_min, f_max = min(hits), max(hits)
        all_hits.extend(hits)
        violation: str | None = None
        if f_min < min_t - 1e-4:
            violation = 'thin_wall'
            thin_idx.append(idx)
        elif max_t is not None and f_max > max_t + 1e-4:
            violation = 'thick_wall'
            thick_idx.append(idx)
        face_rows.append(WallThicknessFace(idx, f_min, f_max, len(hits), violation))

    return WallThicknessResult(
        min_t, max_t, min(all_hits) if all_hits else None, max(all_hits) if all_hits else None,
        tuple(face_rows), tuple(thin_idx), tuple(thick_idx),
    )


# ---------------------------------------------------------------------------
# Internal Corner & Minimum Radius Analysis
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InternalCornerIssue:
    kind: str  # 'sharp_internal_edge' | 'undersized_internal_fillet'
    entity_index: int
    actual_radius_mm: float
    dihedral_angle_deg: float
    location_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'kind': self.kind,
            'entity_index': self.entity_index,
            'actual_radius_mm': round(self.actual_radius_mm, 4),
            'dihedral_angle_deg': round(self.dihedral_angle_deg, 2),
            'location_mm': [round(c, 4) for c in self.location_mm],
        }


@dataclass(frozen=True)
class InternalCornersResult:
    min_radius_limit_mm: float
    issues: tuple[InternalCornerIssue, ...]

    @property
    def passed(self) -> bool:
        return len(self.issues) == 0

    def to_dict(self) -> dict[str, Any]:
        return {
            'passed': self.passed,
            'min_radius_limit_mm': round(self.min_radius_limit_mm, 4),
            'issue_count': len(self.issues),
            'issues': [i.to_dict() for i in self.issues],
        }


def _face_normal_at_point(face: Any, pt: Any) -> tuple[float, float, float] | None:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepGProp import BRepGProp_Face
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_Surface
    from OCC.Core.gp import gp_Pnt, gp_Vec

    surf = BRep_Tool.Surface(face)
    uv = ShapeAnalysis_Surface(surf).ValueOfUV(pt, 1e-4)
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(face).Normal(uv.X(), uv.Y(), p, n)
    mag = n.Magnitude()
    if mag <= 1e-12:
        return None
    return n.X() / mag, n.Y() / mag, n.Z() / mag


def _local_in_face_dir(
    face: Any, p_mid: Any, normal: tuple[float, float, float], tangent: tuple[float, float, float]
) -> tuple[float, float, float] | None:
    """Unit vector tangent to ``face`` at ``p_mid`` pointing strictly into ``face``."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepTopAdaptor import BRepTopAdaptor_FClass2d
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_Surface
    from OCC.Core.TopAbs import TopAbs_IN
    from OCC.Core.gp import gp_Pnt

    nx, ny, nz = normal
    tx, ty, tz = tangent
    bx, by, bz = ny * tz - nz * ty, nz * tx - nx * tz, nx * ty - ny * tx
    bmag = math.sqrt(bx * bx + by * by + bz * bz)
    if bmag <= 1e-12:
        return None
    bx, by, bz = bx / bmag, by / bmag, bz / bmag
    sas = ShapeAnalysis_Surface(BRep_Tool.Surface(face))
    fclass = BRepTopAdaptor_FClass2d(face, 1e-6)
    for sign in (1.0, -1.0):
        probe = gp_Pnt(p_mid.X() + sign * 0.05 * bx, p_mid.Y() + sign * 0.05 * by, p_mid.Z() + sign * 0.05 * bz)
        if fclass.Perform(sas.ValueOfUV(probe, 1e-4)) == TopAbs_IN:
            return sign * bx, sign * by, sign * bz
    return None


def analyze_internal_corners(
    part_or_shape: Any,
    *,
    min_radius: Any = 1.0 * mm,
) -> InternalCornersResult:
    """Detect sharp concave internal edges and undersized concave internal fillets."""
    min_r = _req_len_mm(min_radius, 'min_radius')
    if min_r <= 0.0:
        raise ValueError(f'min_radius must be > 0, got {min_r}')
    shape = _resolve_occ_shape(part_or_shape)

    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    from OCC.Core.gp import gp_Pnt, gp_Vec

    issues: list[InternalCornerIssue] = []

    e2f = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, e2f)
    for idx in range(1, e2f.Size() + 1):
        edge = topods.Edge(e2f.FindKey(idx))
        if BRep_Tool.Degenerated(edge):
            continue
        flist = list(e2f.FindFromIndex(idx))
        if len(flist) != 2:
            continue
        f1, f2 = topods.Face(flist[0]), topods.Face(flist[1])
        if f1.IsSame(f2):
            continue
        curve = BRepAdaptor_Curve(edge)
        u_mid = 0.5 * (curve.FirstParameter() + curve.LastParameter())
        p_mid, t_vec = gp_Pnt(), gp_Vec()
        curve.D1(u_mid, p_mid, t_vec)
        if t_vec.Magnitude() <= 1e-12:
            continue
        t_vec.Normalize()
        n1, n2 = _face_normal_at_point(f1, p_mid), _face_normal_at_point(f2, p_mid)
        if n1 is None or n2 is None:
            continue
        dot = max(-1.0, min(1.0, n1[0] * n2[0] + n1[1] * n2[1] + n1[2] * n2[2]))
        dihedral_deg = math.degrees(math.acos(dot))
        if dihedral_deg < 10.0:
            continue
        u1 = _local_in_face_dir(f1, p_mid, n1, (t_vec.X(), t_vec.Y(), t_vec.Z()))
        if u1 is not None and (u1[0] * n2[0] + u1[1] * n2[1] + u1[2] * n2[2]) > 1e-3:
            issues.append(InternalCornerIssue(
                'sharp_internal_edge', idx - 1, 0.0, dihedral_deg,
                (p_mid.X(), p_mid.Y(), p_mid.Z()),
            ))

    # 2. Concave cylindrical faces with radius < min_radius.
    for fidx, face in enumerate(_unique_faces(shape)):
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() != GeomAbs_Cylinder:
            continue
        cyl = surf.Cylinder()
        rad = float(cyl.Radius())
        if rad >= min_r - 1e-4:
            continue
        samples = _sample_face_points_normals(face, max_samples=1)
        if not samples:
            continue
        (px, py, pz), (nx, ny, nz) = samples[0]
        ax_loc, ax_dir = cyl.Location(), cyl.Axis().Direction()
        vx, vy, vz = px - ax_loc.X(), py - ax_loc.Y(), pz - ax_loc.Z()
        proj = vx * ax_dir.X() + vy * ax_dir.Y() + vz * ax_dir.Z()
        rx, ry, rz = vx - proj * ax_dir.X(), vy - proj * ax_dir.Y(), vz - proj * ax_dir.Z()
        if nx * rx + ny * ry + nz * rz < 0.0:
            issues.append(InternalCornerIssue('undersized_internal_fillet', fidx, rad, 0.0, (px, py, pz)))

    return InternalCornersResult(min_radius_limit_mm=min_r, issues=tuple(issues))


# ---------------------------------------------------------------------------
# Unified DFM Report
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DFMReport:
    """Unified DFM & CAM manufacturability report with deterministic JSON output."""

    draft: DFMDraftResult
    wall_thickness: WallThicknessResult
    internal_corners: InternalCornersResult

    @property
    def passed(self) -> bool:
        return self.draft.passed and self.wall_thickness.passed and self.internal_corners.passed

    def to_dict(self) -> dict[str, Any]:
        return {
            'schema_version': 1,
            'passed': self.passed,
            'draft': self.draft.to_dict(),
            'wall_thickness': self.wall_thickness.to_dict(),
            'internal_corners': self.internal_corners.to_dict(),
        }


def run_dfm_report(
    part_or_shape: Any,
    *,
    pull_direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
    min_draft_angle: Any = 1.0 * degree,
    min_thickness: Any = 1.0 * mm,
    max_thickness: Any | None = None,
    min_internal_radius: Any = 1.0 * mm,
    samples_per_face: int = 5,
) -> DFMReport:
    """Run all automated DFM checks and return a structured :class:`DFMReport`."""
    shape = _resolve_occ_shape(part_or_shape)
    return DFMReport(
        draft=analyze_draft(shape, pull_direction=pull_direction, min_draft_angle=min_draft_angle),
        wall_thickness=analyze_wall_thickness(
            shape, min_thickness=min_thickness, max_thickness=max_thickness, samples_per_face=samples_per_face,
        ),
        internal_corners=analyze_internal_corners(shape, min_radius=min_internal_radius),
    )
