"""Live OCC B-Rep DFM Advisor: Thin-Wall Raycast, Internal Radii, Draft & Hole L/D.

Inspects live OCC ``TopoDS_Shape`` solids directly and emits actionable DFM
findings + fix suggestions:
  - Opposing-face / raycast minimum wall thickness audit
  - Internal concave cylindrical fillet radius check (CNC endmill accessibility)
  - Draft angle & undercut face map relative to a pull direction
  - Cylindrical hole aspect-ratio (L/D) drillability check
  - Deterministic DFM manufacturability score (0..100) & JSON serialization
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class DFMProcessRules:
    """Manufacturing process DFM rule thresholds."""

    process: str = 'cnc_3axis'
    min_wall_mm: float = 1.5
    min_internal_radius_mm: float = 1.5
    min_draft_deg: float = 0.0
    max_hole_ld_ratio: float = 6.0
    pull_direction: tuple[float, float, float] = (0.0, 0.0, 1.0)

    def __post_init__(self) -> None:
        if self.min_wall_mm <= 0.0:
            raise ValueError('min_wall_mm must be > 0.')
        if self.min_internal_radius_mm < 0.0:
            raise ValueError('min_internal_radius_mm must be >= 0.')
        if self.min_draft_deg < 0.0:
            raise ValueError('min_draft_deg must be >= 0.')
        if self.max_hole_ld_ratio <= 0.0:
            raise ValueError('max_hole_ld_ratio must be > 0.')
        px, py, pz = self.pull_direction
        if math.hypot(px, py, pz) < 1e-9:
            raise ValueError('pull_direction must be non-zero.')


@dataclass(frozen=True)
class DFMFinding:
    """Single actionable DFM violation or warning with fix suggestion."""

    rule_id: str
    severity: str
    measured_value: float
    limit_value: float
    units: str
    message: str
    fix_suggestion: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CoupledDFMReport:
    """Complete live B-Rep DFM audit report."""

    part_name: str
    process: str
    min_wall_mm: float
    min_internal_radius_mm: float | None
    max_hole_ld_ratio: float
    undercut_face_count: int
    low_draft_face_count: int
    hole_count: int
    score_0_100: float
    passed: bool
    findings: tuple[DFMFinding, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['findings'] = [f.to_dict() for f in self.findings]
        return data


def _normalize(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.hypot(v[0], v[1], v[2])
    return v[0] / n, v[1] / n, v[2] / n


def _face_unit_normal_and_center(face: Any) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomLProp import GeomLProp_SLProps
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_REVERSED

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(face, sp)
    c = sp.CentreOfMass()
    center = (float(c.X()), float(c.Y()), float(c.Z()))

    surf = BRepAdaptor_Surface(face)
    u_mid = 0.5 * (surf.FirstUParameter() + surf.LastUParameter())
    v_mid = 0.5 * (surf.FirstVParameter() + surf.LastVParameter())
    props = GeomLProp_SLProps(surf.Surface().Surface(), u_mid, v_mid, 1, 1e-6)
    if props.IsNormalDefined():
        n = props.Normal()
        nx, ny, nz = float(n.X()), float(n.Y()), float(n.Z())
    else:
        nx, ny, nz = 0.0, 0.0, 1.0
    if face.Orientation() == TopAbs_REVERSED:
        nx, ny, nz = -nx, -ny, -nz
    return _normalize((nx, ny, nz)), center


def _raycast_min_wall_mm(shape: Any, planar_faces: list[tuple[tuple[float, float, float], tuple[float, float, float]]]) -> float:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepIntCurveSurface import BRepIntCurveSurface_Inter
    from OCC.Core.gp import gp_Dir, gp_Lin, gp_Pnt

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    min_dim = min(max(xmax - xmin, 0.0), max(ymax - ymin, 0.0), max(zmax - zmin, 0.0))
    best_wall = min_dim

    for (nx, ny, nz), (cx, cy, cz) in planar_faces:
        # Cast ray inward (-n) from slightly inside the face center
        eps = 1e-3
        origin = gp_Pnt(cx - eps * nx, cy - eps * ny, cz - eps * nz)
        inward = gp_Dir(-nx, -ny, -nz)
        inter = BRepIntCurveSurface_Inter()
        inter.Init(shape, gp_Lin(origin, inward), 1e-5)
        hits: list[float] = []
        while inter.More():
            w = float(inter.W())
            if w > 0.05:
                hits.append(w + eps)
            inter.Next()
        if hits:
            nearest = min(hits)
            if nearest < best_wall:
                best_wall = nearest
    return max(best_wall, 0.0)


def inspect_brep_dfm(
    shape: Any,
    *,
    part_name: str = 'Part',
    rules: DFMProcessRules | None = None,
) -> CoupledDFMReport:
    """Inspect a live OCC TopoDS_Shape for thin walls, internal radii, draft & hole L/D."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    cfg = rules or DFMProcessRules()
    pull = _normalize(cfg.pull_direction)

    planar_faces: list[tuple[tuple[float, float, float], tuple[float, float, float]]] = []
    internal_radii: list[float] = []
    hole_ld_ratios: list[float] = []
    undercut_faces = 0
    low_draft_faces = 0

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        normal, center = _face_unit_normal_and_center(face)

        if stype == GeomAbs_Plane:
            planar_faces.append((normal, center))
            dot_pull = normal[0] * pull[0] + normal[1] * pull[1] + normal[2] * pull[2]
            # Vertical / near-vertical walls (not top/bottom caps)
            if abs(dot_pull) < 0.98:
                draft_deg = math.degrees(math.asin(min(abs(dot_pull), 1.0)))
                if cfg.min_draft_deg > 0.0 and draft_deg < cfg.min_draft_deg:
                    low_draft_faces += 1
                if cfg.min_draft_deg > 0.0 and dot_pull < -0.05:
                    undercut_faces += 1
        elif stype == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            r = float(cyl.Radius())
            umin, umax, vmin, vmax = breptools.UVBounds(face)
            u_span = abs(umax - umin)
            depth = abs(vmax - vmin)
            is_concave = face.Orientation() == TopAbs_REVERSED
            if is_concave:
                if u_span >= 1.8 * math.pi:
                    # Full cylindrical hole
                    hole_ld_ratios.append(depth / max(2.0 * r, 1e-6))
                else:
                    # Concave internal corner fillet
                    internal_radii.append(r)
        exp.Next()

    min_wall = _raycast_min_wall_mm(shape, planar_faces)
    min_int_r = min(internal_radii) if internal_radii else None
    max_ld = max(hole_ld_ratios) if hole_ld_ratios else 0.0

    findings: list[DFMFinding] = []
    if min_wall < cfg.min_wall_mm:
        findings.append(
            DFMFinding(
                rule_id='DFM-WALL-01',
                severity='ERROR',
                measured_value=round(min_wall, 3),
                limit_value=cfg.min_wall_mm,
                units='mm',
                message=f'Minimum wall thickness {min_wall:.2f} mm < {cfg.min_wall_mm:.2f} mm.',
                fix_suggestion=f'Thicken thin wall section to >= {cfg.min_wall_mm:.2f} mm.',
            )
        )
    if min_int_r is not None and min_int_r < cfg.min_internal_radius_mm:
        findings.append(
            DFMFinding(
                rule_id='DFM-RAD-02',
                severity='WARNING',
                measured_value=round(min_int_r, 3),
                limit_value=cfg.min_internal_radius_mm,
                units='mm',
                message=f'Internal concave radius {min_int_r:.2f} mm < {cfg.min_internal_radius_mm:.2f} mm.',
                fix_suggestion=f'Increase internal pocket fillet to >= {cfg.min_internal_radius_mm:.2f} mm.',
            )
        )
    if max_ld > cfg.max_hole_ld_ratio:
        findings.append(
            DFMFinding(
                rule_id='DFM-HOLE-03',
                severity='ERROR',
                measured_value=round(max_ld, 2),
                limit_value=cfg.max_hole_ld_ratio,
                units='L/D',
                message=f'Deep hole L/D = {max_ld:.2f} exceeds {cfg.max_hole_ld_ratio:.1f}.',
                fix_suggestion='Increase hole diameter, reduce depth, or specify gun-drilling.',
            )
        )
    if low_draft_faces > 0:
        findings.append(
            DFMFinding(
                rule_id='DFM-DRAFT-04',
                severity='WARNING',
                measured_value=float(low_draft_faces),
                limit_value=cfg.min_draft_deg,
                units='faces',
                message=f'{low_draft_faces} side face(s) have draft < {cfg.min_draft_deg:.1f} deg.',
                fix_suggestion=f'Apply >= {cfg.min_draft_deg:.1f} deg draft along pull axis.',
            )
        )

    penalty = sum(25.0 if f.severity == 'ERROR' else 10.0 for f in findings)
    score = max(0.0, 100.0 - penalty)
    passed = not any(f.severity == 'ERROR' for f in findings)

    return CoupledDFMReport(
        part_name=part_name,
        process=cfg.process,
        min_wall_mm=round(min_wall, 4),
        min_internal_radius_mm=round(min_int_r, 4) if min_int_r is not None else None,
        max_hole_ld_ratio=round(max_ld, 4),
        undercut_face_count=undercut_faces,
        low_draft_face_count=low_draft_faces,
        hole_count=len(hole_ld_ratios),
        score_0_100=score,
        passed=passed,
        findings=tuple(findings),
    )
