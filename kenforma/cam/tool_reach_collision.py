"""CAM v11: Multi-Setup Tool-Reach / Holder Clearance & Gage-Length Stability Check.

Pure-Python CAM module (zero OCC, PyQt6, or OpenGL imports) evaluating a
stepped/tapered tool-assembly profile (flute, relieved neck, shank, shrink-fit
or ER collet holder) against deep pocket walls and boss obstacles:
- Exact piecewise-linear minimum radial clearance & collision detection
- Required stickout length and ``L/D`` chatter risk grade (carbide vs HSS)
- Minimum 5-axis tilt relief angle to eliminate holder/shank collision.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm

__all__ = [
    'ToolProfileSegment',
    'ToolAssemblySpec',
    'WallObstacleSpec',
    'ObstacleClearanceResult',
    'ToolReachResult',
    'build_tool_profile_segments',
    'check_tool_reach_clearance',
]

VALID_TOOL_MATERIALS = ('carbide', 'hss')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


@dataclass(frozen=True)
class ToolProfileSegment:
    """One cylindrical or conical segment of a rotating tool + holder assembly."""

    name: str
    z_start_mm: float
    z_end_mm: float
    r_start_mm: float
    r_end_mm: float

    def radius_at(self, z_mm: float) -> float:
        span = self.z_end_mm - self.z_start_mm
        if span <= 1e-12:
            return max(self.r_start_mm, self.r_end_mm)
        t = min(1.0, max(0.0, (z_mm - self.z_start_mm) / span))
        return self.r_start_mm + t * (self.r_end_mm - self.r_start_mm)


@dataclass(frozen=True)
class ToolAssemblySpec:
    """Stepped end-mill + shrink-fit/ER collet holder geometry with Pint lengths."""

    tool_diameter: Any
    flute_length: Any
    stickout_length: Any
    neck_diameter: Any = None
    neck_length: Any = 0.0 * mm
    shank_diameter: Any = None
    holder_nose_diameter: Any = 32.0 * mm
    holder_taper_deg: float = 4.5
    holder_length: Any = 60.0 * mm
    material: str = 'carbide'

    def __post_init__(self) -> None:
        d_tool = _req_len_mm(self.tool_diameter, 'tool_diameter')
        l_flute = _req_len_mm(self.flute_length, 'flute_length')
        l_stick = _req_len_mm(self.stickout_length, 'stickout_length')
        l_neck = _req_len_mm(self.neck_length, 'neck_length', allow_zero=True)
        if l_flute + l_neck > l_stick + 1e-9:
            raise ValueError(
                f'flute_length + neck_length ({l_flute + l_neck:.2f} mm) must be <= stickout_length ({l_stick:.2f} mm).'
            )
        if self.neck_diameter is not None:
            d_neck = _req_len_mm(self.neck_diameter, 'neck_diameter')
            if d_neck > d_tool + 1e-9:
                raise ValueError(f'neck_diameter ({d_neck} mm) must be <= tool_diameter ({d_tool} mm).')
        if self.shank_diameter is not None:
            _req_len_mm(self.shank_diameter, 'shank_diameter')
        _req_len_mm(self.holder_nose_diameter, 'holder_nose_diameter')
        taper = _req_num(self.holder_taper_deg, 'holder_taper_deg', allow_zero=True)
        if taper >= 45.0:
            raise ValueError(f'holder_taper_deg must be in [0, 45), got {taper}.')
        _req_len_mm(self.holder_length, 'holder_length')
        if self.material not in VALID_TOOL_MATERIALS:
            raise ValueError(f'material must be one of {VALID_TOOL_MATERIALS}, got {self.material!r}.')


def build_tool_profile_segments(spec: ToolAssemblySpec) -> tuple[ToolProfileSegment, ...]:
    """Expand a :class:`ToolAssemblySpec` into ordered axial profile segments."""
    if not isinstance(spec, ToolAssemblySpec):
        raise TypeError(f'spec must be ToolAssemblySpec, got {type(spec).__name__}.')
    r_tool = 0.5 * _req_len_mm(spec.tool_diameter, 'tool_diameter')
    l_flute = _req_len_mm(spec.flute_length, 'flute_length')
    l_neck = _req_len_mm(spec.neck_length, 'neck_length', allow_zero=True)
    l_stick = _req_len_mm(spec.stickout_length, 'stickout_length')
    r_neck = r_tool if spec.neck_diameter is None else 0.5 * _req_len_mm(spec.neck_diameter, 'neck_diameter')
    r_shank = r_tool if spec.shank_diameter is None else 0.5 * _req_len_mm(spec.shank_diameter, 'shank_diameter')
    r_nose = 0.5 * _req_len_mm(spec.holder_nose_diameter, 'holder_nose_diameter')
    l_holder = _req_len_mm(spec.holder_length, 'holder_length')
    r_top = r_nose + l_holder * math.tan(math.radians(spec.holder_taper_deg))

    segs: list[ToolProfileSegment] = [ToolProfileSegment('flute', 0.0, l_flute, r_tool, r_tool)]
    z_cur = l_flute
    if l_neck > 1e-9:
        segs.append(ToolProfileSegment('neck', z_cur, z_cur + l_neck, r_neck, r_neck))
        z_cur += l_neck
    if l_stick - z_cur > 1e-9:
        segs.append(ToolProfileSegment('shank', z_cur, l_stick, r_shank, r_shank))
    segs.append(ToolProfileSegment('holder', l_stick, l_stick + l_holder, r_nose, r_top))
    return tuple(segs)


@dataclass(frozen=True)
class WallObstacleSpec:
    """Pocket wall or boss obstacle at a radial distance from the tool centerline."""

    name: str
    radial_distance: Any
    z_bottom: Any
    z_top: Any

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('name must be a non-empty string.')
        _req_len_mm(self.radial_distance, 'radial_distance')
        zb = _req_len_mm(self.z_bottom, 'z_bottom', allow_zero=True)
        zt = _req_len_mm(self.z_top, 'z_top')
        if zt <= zb:
            raise ValueError(f'z_top ({zt} mm) must exceed z_bottom ({zb} mm).')

    @property
    def radial_distance_mm(self) -> float:
        return _req_len_mm(self.radial_distance, 'radial_distance')

    @property
    def z_bottom_mm(self) -> float:
        return _req_len_mm(self.z_bottom, 'z_bottom', allow_zero=True)

    @property
    def z_top_mm(self) -> float:
        return _req_len_mm(self.z_top, 'z_top')


@dataclass(frozen=True)
class ObstacleClearanceResult:
    """Minimum radial clearance and required 5-axis tilt relief for one obstacle."""

    obstacle_name: str
    min_clearance_mm: float
    critical_z_mm: float
    governing_segment: str
    collision: bool
    min_tilt_relief_deg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'obstacle_name': self.obstacle_name,
            'min_clearance_mm': round(self.min_clearance_mm, 6),
            'critical_z_mm': round(self.critical_z_mm, 4),
            'governing_segment': self.governing_segment,
            'collision': self.collision,
            'min_tilt_relief_deg': round(self.min_tilt_relief_deg, 4),
        }


@dataclass(frozen=True)
class ToolReachResult:
    """Multi-obstacle tool-reach clearance, gage-length stability & tilt relief report."""

    tool_diameter_mm: float
    stickout_length_mm: float
    gage_length_mm: float
    l_over_d_ratio: float
    chatter_risk_grade: str
    min_clearance_mm: float
    governing_obstacle: str
    governing_segment: str
    critical_z_mm: float
    collision_detected: bool
    required_stickout_mm: float
    min_tilt_relief_deg: float
    obstacle_results: tuple[ObstacleClearanceResult, ...]
    passes_check: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'tool_diameter_mm': round(self.tool_diameter_mm, 4),
            'stickout_length_mm': round(self.stickout_length_mm, 4),
            'gage_length_mm': round(self.gage_length_mm, 4),
            'l_over_d_ratio': round(self.l_over_d_ratio, 4),
            'chatter_risk_grade': self.chatter_risk_grade,
            'min_clearance_mm': round(self.min_clearance_mm, 6),
            'governing_obstacle': self.governing_obstacle,
            'governing_segment': self.governing_segment,
            'critical_z_mm': round(self.critical_z_mm, 4),
            'collision_detected': self.collision_detected,
            'required_stickout_mm': round(self.required_stickout_mm, 4),
            'min_tilt_relief_deg': round(self.min_tilt_relief_deg, 4),
            'obstacle_results': [o.to_dict() for o in self.obstacle_results],
            'passes_check': self.passes_check,
        }


def _tilt_relief_deg(d_obs: float, z_mm: float, r_req: float) -> float:
    """Minimum tilt angle theta in [0, 45] deg such that d_obs*cos(t) + z*sin(t) >= r_req."""
    if d_obs >= r_req - 1e-12:
        return 0.0
    if z_mm <= 1e-9:
        return 45.0
    # Solve d*cos(t) + z*sin(t) = r_req -> R*sin(t + phi) = r_req
    hyp = math.hypot(d_obs, z_mm)
    if r_req >= hyp:
        return 45.0
    phi = math.atan2(d_obs, z_mm)
    theta = math.asin(r_req / hyp) - phi
    return min(45.0, max(0.0, math.degrees(theta)))


def _chatter_grade(l_over_d: float, material: str) -> str:
    lo, hi = (4.0, 6.5) if material == 'carbide' else (3.0, 5.0)
    if l_over_d <= lo:
        return 'LOW'
    if l_over_d <= hi:
        return 'MODERATE'
    return 'HIGH'


def check_tool_reach_clearance(
    assembly: ToolAssemblySpec,
    obstacles: Sequence[WallObstacleSpec],
    *,
    min_required_clearance: Any = 0.5 * mm,
    holder_axial_margin: Any = 2.0 * mm,
) -> ToolReachResult:
    """Audit tool-assembly clearance against pocket walls & bosses and compute tilt relief."""
    segs = build_tool_profile_segments(assembly)
    obs_list = list(obstacles)
    if not obs_list or not all(isinstance(o, WallObstacleSpec) for o in obs_list):
        raise ValueError('obstacles must be a non-empty sequence of WallObstacleSpec.')
    min_clr = _req_len_mm(min_required_clearance, 'min_required_clearance', allow_zero=True)
    ax_margin = _req_len_mm(holder_axial_margin, 'holder_axial_margin', allow_zero=True)

    d_tool = _req_len_mm(assembly.tool_diameter, 'tool_diameter')
    l_stick = _req_len_mm(assembly.stickout_length, 'stickout_length')
    l_holder = _req_len_mm(assembly.holder_length, 'holder_length')
    r_nose = 0.5 * _req_len_mm(assembly.holder_nose_diameter, 'holder_nose_diameter')

    obs_results: list[ObstacleClearanceResult] = []
    req_stickout = l_stick

    for obs in obs_list:
        d_obs = obs.radial_distance_mm
        zb, zt = obs.z_bottom_mm, obs.z_top_mm
        if d_obs < r_nose + min_clr:
            req_stickout = max(req_stickout, zt + ax_margin)

        best_clr = math.inf
        best_z = zb
        best_seg = segs[0].name
        max_tilt = 0.0

        for seg in segs:
            ov_lo = max(zb, seg.z_start_mm)
            ov_hi = min(zt, seg.z_end_mm)
            if ov_hi < ov_lo - 1e-12:
                continue
            for z_pt in (ov_lo, ov_hi):
                r_pt = seg.radius_at(z_pt)
                clr = d_obs - r_pt
                if clr < best_clr:
                    best_clr = clr
                    best_z = z_pt
                    best_seg = seg.name
                if clr < min_clr:
                    max_tilt = max(max_tilt, _tilt_relief_deg(d_obs, z_pt, r_pt + min_clr))

        if math.isinf(best_clr):
            best_clr = d_obs - segs[-1].r_end_mm
            best_z = zt
            best_seg = segs[-1].name

        obs_results.append(ObstacleClearanceResult(
            obstacle_name=obs.name,
            min_clearance_mm=best_clr,
            critical_z_mm=best_z,
            governing_segment=best_seg,
            collision=bool(best_clr < min_clr - 1e-12),
            min_tilt_relief_deg=max_tilt,
        ))

    gov = min(obs_results, key=lambda r: r.min_clearance_mm)
    l_over_d = l_stick / d_tool
    grade = _chatter_grade(l_over_d, assembly.material)
    any_collision = any(o.collision for o in obs_results)
    max_tilt_all = max(o.min_tilt_relief_deg for o in obs_results)

    return ToolReachResult(
        tool_diameter_mm=d_tool,
        stickout_length_mm=l_stick,
        gage_length_mm=l_stick + l_holder,
        l_over_d_ratio=l_over_d,
        chatter_risk_grade=grade,
        min_clearance_mm=gov.min_clearance_mm,
        governing_obstacle=gov.obstacle_name,
        governing_segment=gov.governing_segment,
        critical_z_mm=gov.critical_z_mm,
        collision_detected=any_collision,
        required_stickout_mm=req_stickout,
        min_tilt_relief_deg=max_tilt_all,
        obstacle_results=tuple(obs_results),
        passes_check=bool((not any_collision) and grade != 'HIGH'),
    )
