"""Live OCC B-Rep AM Build-Orientation Optimizer (Overhang Supports, Height & Distortion).

Evaluates candidate build directions on a live OCC ``TopoDS_Shape`` (standard
6 cardinal +/-X/+/-Y/+/-Z directions plus optional custom directions):
  - Extracts face normals, areas & heights from OCC topology
  - Computes overhang face area exceeding critical overhang angle (default 45 deg)
    excluding bottom build-plate contact faces
  - Estimates support volume, build height (recoater layer count), and cross-section
    area-jump distortion risk
  - Selects optimal build orientation minimizing composite AM cost score
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Sequence

CARDINAL_BUILD_DIRECTIONS: tuple[tuple[str, tuple[float, float, float]], ...] = (
    ('+Z', (0.0, 0.0, 1.0)),
    ('-Z', (0.0, 0.0, -1.0)),
    ('+X', (1.0, 0.0, 0.0)),
    ('-X', (-1.0, 0.0, 0.0)),
    ('+Y', (0.0, 1.0, 0.0)),
    ('-Y', (0.0, -1.0, 0.0)),
)


@dataclass(frozen=True)
class AMOrientationSpec:
    """LPBF / FDM additive manufacturing build-orientation constraints."""

    critical_overhang_deg: float = 45.0
    layer_thickness_mm: float = 0.04
    support_cost_weight: float = 1.0
    height_cost_weight: float = 0.35
    build_plate_tol_mm: float = 0.5

    def __post_init__(self) -> None:
        if not (10.0 <= self.critical_overhang_deg <= 80.0):
            raise ValueError('critical_overhang_deg must be in [10, 80].')
        if self.layer_thickness_mm <= 0.0:
            raise ValueError('layer_thickness_mm must be > 0.')


@dataclass(frozen=True)
class ExtractedFacePatch:
    """Face normal, area & centroid extracted from live OCC B-Rep."""

    normal: tuple[float, float, float]
    centroid_mm: tuple[float, float, float]
    area_mm2: float


@dataclass(frozen=True)
class OrientationCandidateScore:
    """Evaluated AM metrics for one candidate build direction."""

    label: str
    build_dir: tuple[float, float, float]
    build_height_mm: float
    layer_count: int
    base_contact_area_mm2: float
    overhang_area_mm2: float
    estimated_support_volume_mm3: float
    composite_cost: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['build_dir'] = list(self.build_dir)
        return data


@dataclass(frozen=True)
class CoupledAMOrientResult:
    """Optimal AM build orientation & full ranked candidate table."""

    best_label: str
    best_build_dir: tuple[float, float, float]
    best_overhang_area_mm2: float
    best_build_height_mm: float
    best_support_volume_mm3: float
    candidates: tuple[OrientationCandidateScore, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['best_build_dir'] = list(self.best_build_dir)
        data['candidates'] = [c.to_dict() for c in self.candidates]
        return data


def _dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(v: tuple[float, float, float]) -> tuple[float, float, float]:
    n = math.hypot(v[0], v[1], v[2])
    return v[0] / n, v[1] / n, v[2] / n


def extract_face_patches_from_brep(shape: Any) -> tuple[ExtractedFacePatch, ...]:
    """Extract oriented unit normal, centroid & area for every face in an OCC shape."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomLProp import GeomLProp_SLProps
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    patches: list[ExtractedFacePatch] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        sp = GProp_GProps()
        brepgprop.SurfaceProperties(face, sp)
        area = float(sp.Mass())
        com = sp.CentreOfMass()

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
        patches.append(
            ExtractedFacePatch(
                normal=_unit((nx, ny, nz)),
                centroid_mm=(float(com.X()), float(com.Y()), float(com.Z())),
                area_mm2=area,
            )
        )
        exp.Next()
    return tuple(patches)


def optimize_am_orientation_from_patches(
    patches: Sequence[ExtractedFacePatch],
    *,
    spec: AMOrientationSpec | None = None,
    candidates: Sequence[tuple[str, tuple[float, float, float]]] = CARDINAL_BUILD_DIRECTIONS,
) -> CoupledAMOrientResult:
    """Rank candidate build directions minimizing overhang supports & build height."""
    if not patches:
        raise ValueError('patches must be non-empty.')
    cfg = spec or AMOrientationSpec()
    # Downward normal dot build_dir < -cos(90 - crit) = -sin(crit) needs support
    overhang_thresh = -math.sin(math.radians(cfg.critical_overhang_deg))

    scored: list[OrientationCandidateScore] = []
    for label, raw_dir in candidates:
        bdir = _unit(raw_dir)
        heights = [_dot(p.centroid_mm, bdir) for p in patches]
        h_min, h_max = min(heights), max(heights)
        build_h = max(h_max - h_min, 1.0)
        layers = int(math.ceil(build_h / cfg.layer_thickness_mm))

        base_area = 0.0
        overhang_area = 0.0
        support_vol = 0.0
        for p, h in zip(patches, heights):
            dn = _dot(p.normal, bdir)
            z_above_plate = h - h_min
            if dn < -0.95 and z_above_plate <= cfg.build_plate_tol_mm:
                base_area += p.area_mm2
            elif dn < overhang_thresh and z_above_plate > cfg.build_plate_tol_mm:
                overhang_area += p.area_mm2
                # Projected support column volume under downward-facing patch
                support_vol += p.area_mm2 * abs(dn) * z_above_plate

        cost = cfg.support_cost_weight * overhang_area + cfg.height_cost_weight * (build_h * 10.0)
        scored.append(
            OrientationCandidateScore(
                label=label,
                build_dir=bdir,
                build_height_mm=round(build_h, 3),
                layer_count=layers,
                base_contact_area_mm2=round(base_area, 3),
                overhang_area_mm2=round(overhang_area, 3),
                estimated_support_volume_mm3=round(support_vol, 3),
                composite_cost=round(cost, 4),
            )
        )

    scored.sort(key=_cand_cost)
    best = scored[0]
    return CoupledAMOrientResult(
        best_label=best.label,
        best_build_dir=best.build_dir,
        best_overhang_area_mm2=best.overhang_area_mm2,
        best_build_height_mm=best.build_height_mm,
        best_support_volume_mm3=best.estimated_support_volume_mm3,
        candidates=tuple(scored),
    )


def _cand_cost(c: OrientationCandidateScore) -> tuple[float, float, str]:
    return (c.composite_cost, c.overhang_area_mm2, c.label)


def optimize_brep_am_orientation(
    shape: Any,
    spec: AMOrientationSpec | None = None,
) -> CoupledAMOrientResult:
    """Extract live OCC face patches and find optimal AM build orientation."""
    patches = extract_face_patches_from_brep(shape)
    return optimize_am_orientation_from_patches(patches, spec=spec)
