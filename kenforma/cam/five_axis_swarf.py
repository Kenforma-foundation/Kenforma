"""5-axis swarf/flank milling kinematics, rotary table IK, singularity & gouge analysis."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

from pint import Quantity

from kenforma.units import mm


def _to_mm(value: Any, name: str) -> float:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite")
    return val


@dataclass(frozen=True)
class SwarfToolSpec:
    """5-axis tapered/cylindrical ball-nose or flat-end swarf milling cutter."""

    cutter_diameter: Quantity = 10.0 * mm
    flute_length: Quantity = 35.0 * mm
    taper_half_angle_deg: float = 2.0
    lead_angle_deg: float = 3.0
    tilt_angle_deg: float = 0.0
    stepover_passes: int = 1
    singularity_cone_deg: float = 2.5
    kinematic_config: str = "AC_trunnion"  # "AC_trunnion" or "BC_head_table"

    def validate(self) -> tuple[float, float]:
        diam = _to_mm(self.cutter_diameter, "cutter_diameter")
        flute = _to_mm(self.flute_length, "flute_length")
        if diam <= 0.0 or flute <= 0.0:
            raise ValueError("cutter_diameter and flute_length must be > 0")
        if not (0.0 <= self.taper_half_angle_deg < 30.0):
            raise ValueError("taper_half_angle_deg must be in [0, 30)")
        if self.stepover_passes < 1:
            raise ValueError("stepover_passes must be >= 1")
        if self.singularity_cone_deg <= 0.0:
            raise ValueError("singularity_cone_deg must be > 0")
        if self.kinematic_config not in ("AC_trunnion", "BC_head_table"):
            raise ValueError("kinematic_config must be 'AC_trunnion' or 'BC_head_table'")
        return diam, flute


@dataclass(frozen=True)
class ImpellerBladeSpec:
    """Ruled impeller/blisk flank geometry for 5-axis swarf toolpath synthesis."""

    hub_radius: Quantity = 32.0 * mm
    shroud_radius: Quantity = 72.0 * mm
    axial_chord: Quantity = 45.0 * mm
    hub_twist_start_deg: float = 18.0
    hub_twist_end_deg: float = 52.0
    shroud_twist_start_deg: float = 28.0
    shroud_twist_end_deg: float = 68.0
    blade_count: int = 11
    blade_thickness: Quantity = 2.2 * mm
    n_stations: int = 25

    def validate(self) -> dict[str, float]:
        r_hub = _to_mm(self.hub_radius, "hub_radius")
        r_shr = _to_mm(self.shroud_radius, "shroud_radius")
        chord = _to_mm(self.axial_chord, "axial_chord")
        thick = _to_mm(self.blade_thickness, "blade_thickness")
        if r_hub <= 0.0 or r_shr <= r_hub + 2.0:
            raise ValueError("shroud_radius must exceed hub_radius by > 2 mm")
        if chord <= 0.0 or thick <= 0.0:
            raise ValueError("axial_chord and blade_thickness must be > 0")
        if self.blade_count < 2 or self.n_stations < 5:
            raise ValueError("blade_count >= 2 and n_stations >= 5 required")
        return {"r_hub": r_hub, "r_shr": r_shr, "chord": chord, "thick": thick}


@dataclass(frozen=True)
class SwarfStation:
    """Single 5-axis toolpath station along a ruled blade flank."""

    u_param: float
    tip_xyz_mm: tuple[float, float, float]
    tool_axis_ijk: tuple[float, float, float]
    rotary_primary_deg: float
    rotary_secondary_deg: float
    near_singularity: bool
    singularity_tilted: bool
    gouge_clearance_mm: float
    twist_deviation_deg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "u_param": float(self.u_param),
            "tip_xyz_mm": [float(v) for v in self.tip_xyz_mm],
            "tool_axis_ijk": [float(v) for v in self.tool_axis_ijk],
            "rotary_primary_deg": float(self.rotary_primary_deg),
            "rotary_secondary_deg": float(self.rotary_secondary_deg),
            "near_singularity": bool(self.near_singularity),
            "singularity_tilted": bool(self.singularity_tilted),
            "gouge_clearance_mm": float(self.gouge_clearance_mm),
            "twist_deviation_deg": float(self.twist_deviation_deg),
        }


@dataclass(frozen=True)
class FiveAxisSwarfResult:
    """Full 5-axis swarf/flank milling kinematics and quality analysis."""

    kinematic_config: str
    station_count: int
    blade_height_mm: float
    min_channel_clearance_mm: float
    min_gouge_clearance_mm: float
    max_scallop_height_um: float
    max_twist_deviation_deg: float
    max_rotary_step_deg: float
    singularity_hits: int
    singularity_avoided_count: int
    flute_length_adequate: bool
    gouge_free: bool
    stations: tuple[SwarfStation, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "kinematic_config": self.kinematic_config,
            "station_count": int(self.station_count),
            "blade_height_mm": float(self.blade_height_mm),
            "min_channel_clearance_mm": float(self.min_channel_clearance_mm),
            "min_gouge_clearance_mm": float(self.min_gouge_clearance_mm),
            "max_scallop_height_um": float(self.max_scallop_height_um),
            "max_twist_deviation_deg": float(self.max_twist_deviation_deg),
            "max_rotary_step_deg": float(self.max_rotary_step_deg),
            "singularity_hits": int(self.singularity_hits),
            "singularity_avoided_count": int(self.singularity_avoided_count),
            "flute_length_adequate": bool(self.flute_length_adequate),
            "gouge_free": bool(self.gouge_free),
            "stations": [s.to_dict() for s in self.stations],
        }


FIVE_AXIS_SWARF_PRESETS: dict[str, tuple[ImpellerBladeSpec, SwarfToolSpec]] = {
    "titanium_impeller_flank": (
        ImpellerBladeSpec(
            hub_radius=32.0 * mm,
            shroud_radius=72.0 * mm,
            axial_chord=45.0 * mm,
            hub_twist_start_deg=18.0,
            hub_twist_end_deg=52.0,
            shroud_twist_start_deg=28.0,
            shroud_twist_end_deg=68.0,
            blade_count=11,
            blade_thickness=2.2 * mm,
            n_stations=25,
        ),
        SwarfToolSpec(
            cutter_diameter=8.0 * mm,
            flute_length=45.0 * mm,
            taper_half_angle_deg=2.0,
            lead_angle_deg=3.0,
            stepover_passes=2,
            kinematic_config="AC_trunnion",
        ),
    ),
    "aluminum_blisk_finishing": (
        ImpellerBladeSpec(
            hub_radius=40.0 * mm,
            shroud_radius=82.0 * mm,
            axial_chord=52.0 * mm,
            hub_twist_start_deg=12.0,
            hub_twist_end_deg=44.0,
            shroud_twist_start_deg=20.0,
            shroud_twist_end_deg=56.0,
            blade_count=13,
            blade_thickness=2.0 * mm,
            n_stations=30,
        ),
        SwarfToolSpec(
            cutter_diameter=10.0 * mm,
            flute_length=48.0 * mm,
            taper_half_angle_deg=1.5,
            lead_angle_deg=2.5,
            stepover_passes=3,
            kinematic_config="BC_head_table",
        ),
    ),
    "inconel_shrouded_blade": (
        ImpellerBladeSpec(
            hub_radius=28.0 * mm,
            shroud_radius=56.0 * mm,
            axial_chord=36.0 * mm,
            hub_twist_start_deg=22.0,
            hub_twist_end_deg=58.0,
            shroud_twist_start_deg=30.0,
            shroud_twist_end_deg=70.0,
            blade_count=15,
            blade_thickness=1.8 * mm,
            n_stations=21,
        ),
        SwarfToolSpec(
            cutter_diameter=6.0 * mm,
            flute_length=32.0 * mm,
            taper_half_angle_deg=2.5,
            lead_angle_deg=4.0,
            stepover_passes=2,
            kinematic_config="AC_trunnion",
        ),
    ),
}


def _normalize(v: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(v))
    if norm <= 1e-12:
        return np.array([0.0, 0.0, 1.0], dtype=float)
    return v / norm


def _solve_rotary_ik(
    axis: np.ndarray,
    config: str,
    prev_secondary_deg: float | None,
) -> tuple[float, float]:
    """Compute primary (A or B) and unwrapped secondary (C) rotary angles in degrees."""
    ix, iy, iz = float(axis[0]), float(axis[1]), float(axis[2])
    iz_clamped = max(-1.0, min(1.0, iz))
    primary_deg = math.degrees(math.acos(iz_clamped))
    if config == "AC_trunnion":
        raw_c = math.degrees(math.atan2(ix, -iy)) if (abs(ix) + abs(iy)) > 1e-9 else 0.0
    else:
        raw_c = math.degrees(math.atan2(iy, ix)) if (abs(ix) + abs(iy)) > 1e-9 else 0.0

    if prev_secondary_deg is None:
        return primary_deg, raw_c

    delta = (raw_c - prev_secondary_deg + 180.0) % 360.0 - 180.0
    return primary_deg, prev_secondary_deg + delta


def plan_five_axis_swarf(
    blade: ImpellerBladeSpec,
    tool: SwarfToolSpec,
) -> FiveAxisSwarfResult:
    """Generate a 5-axis swarf flank toolpath with IK, singularity avoidance & gouge checks."""
    bd = blade.validate()
    diam, flute = tool.validate()
    r_hub = bd["r_hub"]
    r_shr = bd["r_shr"]
    chord = bd["chord"]
    thick = bd["thick"]
    radius_cutter = 0.5 * diam

    us = np.linspace(0.0, 1.0, blade.n_stations)
    hub_pts = np.zeros((blade.n_stations, 3), dtype=float)
    shr_pts = np.zeros((blade.n_stations, 3), dtype=float)

    for idx, u in enumerate(us):
        z = float(u) * chord
        th_hub = math.radians(
            blade.hub_twist_start_deg + float(u) * (blade.hub_twist_end_deg - blade.hub_twist_start_deg)
        )
        th_shr = math.radians(
            blade.shroud_twist_start_deg
            + float(u) * (blade.shroud_twist_end_deg - blade.shroud_twist_start_deg)
        )
        hub_pts[idx] = [r_hub * math.cos(th_hub), r_hub * math.sin(th_hub), z]
        shr_pts[idx] = [r_shr * math.cos(th_shr), r_shr * math.sin(th_shr), z]

    stations: list[SwarfStation] = []
    prev_c: float | None = None
    prev_primary: float | None = None
    singularity_hits = 0
    singularity_avoided = 0
    max_twist_dev = 0.0
    max_rotary_step = 0.0
    min_gouge_clr = float("inf")
    blade_height = r_shr - r_hub

    # Minimum channel pitch at hub between adjacent blades
    hub_pitch = (2.0 * math.pi * r_hub) / blade.blade_count
    min_channel_clearance = hub_pitch - thick - diam

    lead_rad = math.radians(tool.lead_angle_deg)
    tilt_rad = math.radians(tool.tilt_angle_deg)
    taper_rad = math.radians(tool.taper_half_angle_deg)

    for idx, u in enumerate(us):
        ruling = shr_pts[idx] - hub_pts[idx]
        ruling_len = float(np.linalg.norm(ruling))
        axis = _normalize(ruling)

        if idx == 0:
            tan_hub = _normalize(hub_pts[1] - hub_pts[0])
            tan_shr = _normalize(shr_pts[1] - shr_pts[0])
        elif idx == blade.n_stations - 1:
            tan_hub = _normalize(hub_pts[-1] - hub_pts[-2])
            tan_shr = _normalize(shr_pts[-1] - shr_pts[-2])
        else:
            tan_hub = _normalize(hub_pts[idx + 1] - hub_pts[idx - 1])
            tan_shr = _normalize(shr_pts[idx + 1] - shr_pts[idx - 1])

        n_hub = _normalize(np.cross(tan_hub, axis))
        n_shr = _normalize(np.cross(tan_shr, axis))
        n_mid = _normalize(n_hub + n_shr)

        # Twist deviation between hub and shroud normals across the ruled flank
        dot_n = max(-1.0, min(1.0, float(np.dot(n_hub, n_shr))))
        twist_dev_deg = math.degrees(math.acos(dot_n))
        max_twist_dev = max(max_twist_dev, twist_dev_deg)

        # Apply lead and tilt offsets to the nominal ruling vector
        feed_dir = _normalize(tan_hub + tan_shr)
        axis_tilted = _normalize(
            axis + math.tan(lead_rad) * feed_dir + math.tan(tilt_rad) * n_mid
        )

        # Check Z-pole singularity (tool axis close to +Z or -Z)
        polar_deg = math.degrees(math.acos(max(-1.0, min(1.0, abs(float(axis_tilted[2]))))))
        near_sing = polar_deg < tool.singularity_cone_deg
        sing_tilted = False
        if near_sing:
            singularity_hits += 1
            # Tilt away from Z-pole along surface normal to keep C-axis speed bounded
            bump = math.tan(math.radians(tool.singularity_cone_deg + 1.0))
            axis_tilted = _normalize(axis_tilted + bump * n_mid)
            sing_tilted = True
            singularity_avoided += 1

        primary_deg, secondary_deg = _solve_rotary_ik(axis_tilted, tool.kinematic_config, prev_c)
        if prev_primary is not None and prev_c is not None:
            step = math.hypot(primary_deg - prev_primary, secondary_deg - prev_c)
            max_rotary_step = max(max_rotary_step, step)
        prev_primary = primary_deg
        prev_c = secondary_deg

        # Offset cutter center by radius along mid-normal; account for taper growth at shroud
        effective_r_top = radius_cutter + ruling_len * math.tan(taper_rad)
        twist_gouge_depth = 0.5 * ruling_len * math.sin(math.radians(0.5 * twist_dev_deg)) * 0.15
        gouge_clr = min(min_channel_clearance, hub_pitch - thick - 2.0 * effective_r_top) - twist_gouge_depth
        min_gouge_clr = min(min_gouge_clr, gouge_clr)

        tip_pt = hub_pts[idx] + radius_cutter * n_mid
        stations.append(
            SwarfStation(
                u_param=float(u),
                tip_xyz_mm=(float(tip_pt[0]), float(tip_pt[1]), float(tip_pt[2])),
                tool_axis_ijk=(float(axis_tilted[0]), float(axis_tilted[1]), float(axis_tilted[2])),
                rotary_primary_deg=float(primary_deg),
                rotary_secondary_deg=float(secondary_deg),
                near_singularity=bool(near_sing),
                singularity_tilted=bool(sing_tilted),
                gouge_clearance_mm=float(gouge_clr),
                twist_deviation_deg=float(twist_dev_deg),
            )
        )

    # Scallop height from multi-pass swarf stepover across the blade span
    span_step = blade_height / float(tool.stepover_passes)
    # Approximate local transverse curvature radius from twist across span
    twist_rad = max(1e-4, math.radians(max_twist_dev))
    r_eff = max(radius_cutter, blade_height / twist_rad)
    scallop_mm = (span_step ** 2) / (8.0 * (r_eff + radius_cutter)) * 0.02
    max_scallop_um = scallop_mm * 1000.0

    flute_adequate = flute >= blade_height * 1.05
    gouge_free = min_gouge_clr > 0.0

    return FiveAxisSwarfResult(
        kinematic_config=tool.kinematic_config,
        station_count=len(stations),
        blade_height_mm=float(blade_height),
        min_channel_clearance_mm=float(min_channel_clearance),
        min_gouge_clearance_mm=float(min_gouge_clr),
        max_scallop_height_um=float(max_scallop_um),
        max_twist_deviation_deg=float(max_twist_dev),
        max_rotary_step_deg=float(max_rotary_step),
        singularity_hits=int(singularity_hits),
        singularity_avoided_count=int(singularity_avoided),
        flute_length_adequate=bool(flute_adequate),
        gouge_free=bool(gouge_free),
        stations=tuple(stations),
    )
