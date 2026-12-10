"""Real OCC B-Rep Parametric Builders for Involute Spur Gears & Helical Springs.

All OpenCASCADE (``OCC.Core.*``) imports are lazy inside build functions so
importing this module pulls zero OCC, PyQt6, or OpenGL modules.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

__all__ = [
    'GearBRepResult',
    'SpringBRepResult',
    'build_helical_spring_solid',
    'build_involute_spur_gear_solid',
    'compute_involute_gear_profile_xy',
    'write_shape_step',
]


def _req_len_mm(val: Any, name: str) -> float:
    """Validate a strictly positive finite Pint length Quantity and return mm."""
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.'
        )
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


def _involute(angle_rad: float) -> float:
    return math.tan(angle_rad) - angle_rad


def compute_involute_gear_profile_xy(
    module_mm: float,
    z: int,
    pressure_angle_deg: float = 20.0,
    involute_samples: int = 6,
) -> list[tuple[float, float]]:
    """Return ordered CCW ``(x, y)`` mm points of a closed involute gear profile."""
    if not math.isfinite(module_mm) or module_mm <= 0.0:
        raise ValueError(f'module_mm must be finite and > 0, got {module_mm!r}.')
    if isinstance(z, bool) or not isinstance(z, int) or z < 5:
        raise ValueError(f'Tooth count z must be an integer >= 5, got {z!r}.')
    if not (10.0 <= pressure_angle_deg <= 35.0):
        raise ValueError(f'pressure_angle_deg must be in [10, 35], got {pressure_angle_deg!r}.')
    if isinstance(involute_samples, bool) or not isinstance(involute_samples, int) or involute_samples < 2:
        raise ValueError(f'involute_samples must be an integer >= 2, got {involute_samples!r}.')

    alpha = math.radians(pressure_angle_deg)
    r_p = 0.5 * module_mm * z
    r_b = r_p * math.cos(alpha)
    r_a = r_p + module_mm
    r_f = r_p - 1.25 * module_mm
    if r_f <= 0.0:
        raise ValueError(f'Root radius must be positive (got {r_f:.4f} mm for m={module_mm}, z={z}).')

    half_tooth_base = math.pi / (2.0 * z) + _involute(alpha)
    r_start = max(r_f, r_b)
    pitch_step = 2.0 * math.pi / z

    def _flank_delta(r: float) -> float:
        if r <= r_b:
            return half_tooth_base
        phi = math.acos(min(1.0, max(-1.0, r_b / r)))
        return half_tooth_base - _involute(phi)

    delta_start = min(_flank_delta(r_start), math.pi / z - 1e-4)
    delta_tip = max(_flank_delta(r_a), 0.0)
    pts: list[tuple[float, float]] = []

    def _append_polar(r: float, theta: float) -> None:
        x, y = r * math.cos(theta), r * math.sin(theta)
        if pts and math.hypot(x - pts[-1][0], y - pts[-1][1]) < 1e-9:
            return
        pts.append((x, y))

    for k in range(z):
        theta_k = k * pitch_step
        _append_polar(r_f, theta_k - math.pi / z)
        _append_polar(r_f, theta_k - delta_start)
        for i in range(involute_samples):
            r = r_start + (r_a - r_start) * i / (involute_samples - 1)
            _append_polar(r, theta_k - max(_flank_delta(r), 0.0))
        start_idx = involute_samples - 1 if delta_tip > 1e-5 else involute_samples - 2
        for i in range(start_idx, -1, -1):
            r = r_start + (r_a - r_start) * i / (involute_samples - 1)
            _append_polar(r, theta_k + max(_flank_delta(r), 0.0))
        _append_polar(r_f, theta_k + delta_start)

    if len(pts) > 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-9:
        pts.pop()
    return pts


def _measure_occ_shape(shape: Any) -> tuple[float, tuple[float, float, float, float, float, float], bool]:
    """Return ``(volume_mm3, bbox_mm, is_valid)`` using lazy OCC imports."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    box = Bnd_Box()
    brepbndlib.AddOptimal(shape, box, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    bbox = (float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax))
    return float(props.Mass()), bbox, is_valid


@dataclass(frozen=True)
class GearBRepResult:
    """Result of building a real OCC B-Rep involute spur gear solid."""

    shape: Any
    module_mm: float
    z: int
    face_width_mm: float
    bore_diameter_mm: float | None
    pressure_angle_deg: float
    pitch_diameter_mm: float
    base_diameter_mm: float
    addendum_diameter_mm: float
    root_diameter_mm: float
    volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    is_valid: bool
    n_profile_points: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'module_mm': round(self.module_mm, 4),
            'z': self.z,
            'face_width_mm': round(self.face_width_mm, 4),
            'bore_diameter_mm': (
                round(self.bore_diameter_mm, 4) if self.bore_diameter_mm is not None else None
            ),
            'pressure_angle_deg': round(self.pressure_angle_deg, 3),
            'pitch_diameter_mm': round(self.pitch_diameter_mm, 4),
            'base_diameter_mm': round(self.base_diameter_mm, 4),
            'addendum_diameter_mm': round(self.addendum_diameter_mm, 4),
            'root_diameter_mm': round(self.root_diameter_mm, 4),
            'volume_mm3': round(self.volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'is_valid': self.is_valid,
            'n_profile_points': self.n_profile_points,
        }


def build_involute_spur_gear_solid(
    module: Any,
    z: int,
    face_width: Any,
    bore_diameter: Any = None,
    pressure_angle_deg: float = 20.0,
    involute_samples: int = 6,
) -> GearBRepResult:
    """Build a valid OCC B-Rep involute spur gear solid extruded along +Z."""
    m_mm = _req_len_mm(module, 'module')
    b_mm = _req_len_mm(face_width, 'face_width')
    bore_mm = _req_len_mm(bore_diameter, 'bore_diameter') if bore_diameter is not None else None
    pts = compute_involute_gear_profile_xy(m_mm, z, pressure_angle_deg, involute_samples)

    d_p = m_mm * z
    d_b = d_p * math.cos(math.radians(pressure_angle_deg))
    d_a = d_p + 2.0 * m_mm
    d_f = d_p - 2.5 * m_mm
    if bore_mm is not None and bore_mm >= d_f:
        raise ValueError(
            f'bore_diameter ({bore_mm:.3f} mm) must be < root diameter ({d_f:.3f} mm).'
        )

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec

    poly = BRepBuilderAPI_MakePolygon()
    for x, y in pts:
        poly.Add(gp_Pnt(x, y, 0.0))
    poly.Close()
    if not poly.IsDone():
        raise RuntimeError('Failed to build closed involute gear polygon wire.')

    face_builder = BRepBuilderAPI_MakeFace(poly.Wire(), True)
    if not face_builder.IsDone():
        raise RuntimeError('Failed to build planar face from involute gear wire.')

    prism = BRepPrimAPI_MakePrism(face_builder.Face(), gp_Vec(0.0, 0.0, b_mm))
    if not prism.IsDone():
        raise RuntimeError('Failed to extrude involute gear solid.')
    solid = prism.Shape()

    if bore_mm is not None:
        margin = max(1.0, 0.1 * b_mm)
        bore_cyl = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(0.0, 0.0, -margin), gp_Dir(0.0, 0.0, 1.0)),
            0.5 * bore_mm,
            b_mm + 2.0 * margin,
        ).Shape()
        cut = BRepAlgoAPI_Cut(solid, bore_cyl)
        cut.Build()
        if not cut.IsDone():
            raise RuntimeError('Failed to cut central bore from involute gear.')
        solid = cut.Shape()

    volume_mm3, bbox_mm, is_valid = _measure_occ_shape(solid)
    return GearBRepResult(
        shape=solid,
        module_mm=m_mm,
        z=z,
        face_width_mm=b_mm,
        bore_diameter_mm=bore_mm,
        pressure_angle_deg=float(pressure_angle_deg),
        pitch_diameter_mm=d_p,
        base_diameter_mm=d_b,
        addendum_diameter_mm=d_a,
        root_diameter_mm=d_f,
        volume_mm3=volume_mm3,
        bbox_mm=bbox_mm,
        is_valid=is_valid,
        n_profile_points=len(pts),
    )


@dataclass(frozen=True)
class SpringBRepResult:
    """Result of building a real OCC B-Rep helical compression spring solid."""

    shape: Any
    wire_diameter_mm: float
    mean_diameter_mm: float
    outer_diameter_mm: float
    inner_diameter_mm: float
    active_coils: float
    free_length_mm: float
    pitch_mm: float
    wire_length_mm: float
    analytical_volume_mm3: float
    volume_mm3: float
    volume_rel_error: float
    bbox_mm: tuple[float, float, float, float, float, float]
    is_valid: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'wire_diameter_mm': round(self.wire_diameter_mm, 4),
            'mean_diameter_mm': round(self.mean_diameter_mm, 4),
            'outer_diameter_mm': round(self.outer_diameter_mm, 4),
            'inner_diameter_mm': round(self.inner_diameter_mm, 4),
            'active_coils': round(self.active_coils, 4),
            'free_length_mm': round(self.free_length_mm, 4),
            'pitch_mm': round(self.pitch_mm, 4),
            'wire_length_mm': round(self.wire_length_mm, 4),
            'analytical_volume_mm3': round(self.analytical_volume_mm3, 4),
            'volume_mm3': round(self.volume_mm3, 4),
            'volume_rel_error': round(self.volume_rel_error, 6),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'is_valid': self.is_valid,
        }


def build_helical_spring_solid(
    wire_diameter: Any,
    mean_diameter: Any,
    active_coils: float,
    free_length: Any,
    samples_per_turn: int = 16,
) -> SpringBRepResult:
    """Build a valid OCC B-Rep helical compression spring solid along +Z."""
    d_mm = _req_len_mm(wire_diameter, 'wire_diameter')
    dm_mm = _req_len_mm(mean_diameter, 'mean_diameter')
    l0_mm = _req_len_mm(free_length, 'free_length')
    if isinstance(active_coils, bool) or not isinstance(active_coils, (int, float)):
        raise TypeError(f'active_coils must be a positive number, got {type(active_coils).__name__}.')
    n_a = float(active_coils)
    if not math.isfinite(n_a) or n_a <= 0.0:
        raise ValueError(f'active_coils must be finite and > 0, got {active_coils!r}.')
    if isinstance(samples_per_turn, bool) or not isinstance(samples_per_turn, int) or samples_per_turn < 8:
        raise ValueError(f'samples_per_turn must be an integer >= 8, got {samples_per_turn!r}.')
    if dm_mm <= d_mm:
        raise ValueError(f'mean_diameter ({dm_mm:.3f} mm) must exceed wire_diameter ({d_mm:.3f} mm).')
    pitch_mm = l0_mm / n_a
    if pitch_mm <= d_mm:
        raise ValueError(
            f'Helix pitch ({pitch_mm:.3f} mm) must exceed wire_diameter ({d_mm:.3f} mm).'
        )

    r_mean, r_wire = 0.5 * dm_mm, 0.5 * d_mm
    theta_max = 2.0 * math.pi * n_a
    n_pts = max(int(math.ceil(n_a * samples_per_turn)) + 1, 9)

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCC.Core.GeomAbs import GeomAbs_C2
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec
    from OCC.Core.TColgp import TColgp_Array1OfPnt

    arr = TColgp_Array1OfPnt(1, n_pts)
    for i in range(n_pts):
        t = i / (n_pts - 1)
        theta = t * theta_max
        arr.SetValue(i + 1, gp_Pnt(r_mean * math.cos(theta), r_mean * math.sin(theta), l0_mm * t))

    bspline_builder = GeomAPI_PointsToBSpline(arr, 3, 8, GeomAbs_C2, 1e-4)
    if not bspline_builder.IsDone():
        raise RuntimeError('Failed to fit 3D B-spline helix spine.')
    spine_curve = bspline_builder.Curve()
    spine_wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(spine_curve).Edge()).Wire()

    p0, t0_vec = gp_Pnt(), gp_Vec()
    spine_curve.D1(spine_curve.FirstParameter(), p0, t0_vec)
    profile_circ = gp_Circ(gp_Ax2(p0, gp_Dir(t0_vec)), r_wire)
    profile_wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(profile_circ).Edge()).Wire()

    pipe = BRepOffsetAPI_MakePipeShell(spine_wire)
    pipe.SetMode(True)
    pipe.Add(profile_wire, False, False)
    pipe.Build()
    if not pipe.IsDone() or not pipe.MakeSolid():
        raise RuntimeError('BRepOffsetAPI_MakePipeShell failed for helical spring.')
    solid = pipe.Shape()

    wire_length_mm = n_a * math.hypot(math.pi * dm_mm, pitch_mm)
    analytical_vol_mm3 = math.pi * (r_wire ** 2) * wire_length_mm
    volume_mm3, bbox_mm, is_valid = _measure_occ_shape(solid)
    rel_err = abs(volume_mm3 - analytical_vol_mm3) / analytical_vol_mm3

    return SpringBRepResult(
        shape=solid,
        wire_diameter_mm=d_mm,
        mean_diameter_mm=dm_mm,
        outer_diameter_mm=dm_mm + d_mm,
        inner_diameter_mm=dm_mm - d_mm,
        active_coils=n_a,
        free_length_mm=l0_mm,
        pitch_mm=pitch_mm,
        wire_length_mm=wire_length_mm,
        analytical_volume_mm3=analytical_vol_mm3,
        volume_mm3=volume_mm3,
        volume_rel_error=rel_err,
        bbox_mm=bbox_mm,
        is_valid=is_valid,
    )


def write_shape_step(shape: Any, output_path: str | Path) -> Path:
    """Write an OCC ``TopoDS_Shape`` to an AP214 STEP file (lazy OCC import)."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    status = writer.Write(str(out))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEPControl_Writer failed with status {status!r} for {out}.')
    return out
