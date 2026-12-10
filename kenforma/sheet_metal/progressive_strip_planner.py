"""Multi-station progressive-die strip layout and center-of-pressure planner.

Plans pilot-hole, pierce, lance, bend, form, and cutoff stations along a sheet
coil strip, computes per-station and total press tonnage, material utilization,
and die center-of-pressure (CoP) balance with deterministic SHA-256 output.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Sequence


class StationOpKind(str, Enum):
    """Progressive die station operation types."""

    PILOT = "pilot"
    PIERCE = "pierce"
    LANCE = "lance"
    BEND = "bend"
    FORM = "form"
    CUTOFF = "cutoff"


@dataclass(frozen=True)
class StripCoilSpec:
    """Sheet coil geometry and mechanical properties for progressive stamping."""

    material_name: str = "CRS-1008"
    thickness_mm: float = 1.2
    strip_width_mm: float = 80.0
    pitch_mm: float = 45.0
    part_flat_area_mm2: float = 2400.0
    shear_strength_mpa: float = 290.0
    yield_strength_mpa: float = 240.0
    carrier_web_mm: float = 6.0

    def __post_init__(self) -> None:
        if self.thickness_mm <= 0.0 or self.strip_width_mm <= 0.0 or self.pitch_mm <= 0.0:
            raise ValueError("Strip thickness, width, and pitch must be strictly positive.")
        if self.part_flat_area_mm2 <= 0.0:
            raise ValueError("part_flat_area_mm2 must be strictly positive.")


@dataclass(frozen=True)
class DieStationOp:
    """Single punch or forming operation placed at a progressive-die station."""

    op_id: str
    station_index: int
    kind: StationOpKind
    local_xy_mm: tuple[float, float] = (0.0, 0.0)
    cut_perimeter_mm: float = 0.0
    bend_length_mm: float = 0.0
    die_opening_mm: float = 10.0

    def __post_init__(self) -> None:
        if not self.op_id:
            raise ValueError("op_id must be non-empty.")
        if self.station_index < 1:
            raise ValueError("station_index must be >= 1.")
        if self.cut_perimeter_mm < 0.0 or self.bend_length_mm < 0.0:
            raise ValueError("cut_perimeter_mm and bend_length_mm must be non-negative.")


@dataclass(frozen=True)
class StationForceSummary:
    """Computed global position and tonnage for one progressive-die operation."""

    op_id: str
    station_index: int
    kind: str
    global_x_mm: float
    global_y_mm: float
    force_kn: float


@dataclass(frozen=True)
class ProgressiveStripPlan:
    """Complete progressive-die strip plan with tonnage and CoP balance report."""

    n_stations: int
    die_length_mm: float
    strip_width_mm: float
    material_utilization_pct: float
    total_tonnage_kn: float
    recommended_press_tonnage_kn: float
    center_of_pressure_xy_mm: tuple[float, float]
    die_center_xy_mm: tuple[float, float]
    cop_offset_xy_mm: tuple[float, float]
    cop_balanced: bool
    has_pilot_station: bool
    station_forces: tuple[StationForceSummary, ...]
    warnings: tuple[str, ...]
    sha256: str


def _op_force_kn(op: DieStationOp, coil: StripCoilSpec) -> float:
    t = coil.thickness_mm
    shear_n = op.cut_perimeter_mm * t * coil.shear_strength_mpa
    # V-bending / forming force: F = 1.33 * UTS * L * t^2 / W_die
    bend_n = 0.0
    if op.bend_length_mm > 0.0:
        w_die = max(op.die_opening_mm, 6.0 * t)
        bend_n = 1.33 * coil.yield_strength_mpa * op.bend_length_mm * (t * t) / w_die
    # Stripping force (~10% of cutting force)
    strip_n = 0.10 * shear_n
    return float((shear_n + bend_n + strip_n) / 1000.0)


def plan_progressive_strip(
    coil: StripCoilSpec,
    ops: Sequence[DieStationOp],
    max_cop_offset_pct: float = 12.0,
) -> ProgressiveStripPlan:
    """Evaluate a multi-station progressive die strip layout and CoP balance."""
    if not ops:
        raise ValueError("At least one DieStationOp is required.")

    n_stations = max(op.station_index for op in ops)
    die_len = n_stations * coil.pitch_mm
    die_cx = 0.5 * die_len
    die_cy = 0.0

    summaries: list[StationForceSummary] = []
    sum_f = 0.0
    sum_fx = 0.0
    sum_fy = 0.0
    has_pilot = False

    for op in sorted(ops, key=lambda o: (o.station_index, o.op_id)):
        if op.kind == StationOpKind.PILOT:
            has_pilot = True
        gx = (op.station_index - 0.5) * coil.pitch_mm + op.local_xy_mm[0]
        gy = op.local_xy_mm[1]
        f_kn = _op_force_kn(op, coil)
        sum_f += f_kn
        sum_fx += f_kn * gx
        sum_fy += f_kn * gy
        summaries.append(
            StationForceSummary(
                op_id=op.op_id,
                station_index=op.station_index,
                kind=op.kind.value,
                global_x_mm=gx,
                global_y_mm=gy,
                force_kn=f_kn,
            )
        )

    cop_x = (sum_fx / sum_f) if sum_f > 1e-9 else die_cx
    cop_y = (sum_fy / sum_f) if sum_f > 1e-9 else die_cy
    off_x = cop_x - die_cx
    off_y = cop_y - die_cy

    x_limit = die_len * (max_cop_offset_pct / 100.0)
    y_limit = coil.strip_width_mm * (max_cop_offset_pct / 100.0)
    cop_ok = abs(off_x) <= x_limit and abs(off_y) <= y_limit

    warnings: list[str] = []
    if not has_pilot:
        warnings.append("Missing dedicated PILOT station for strip registration.")
    if not cop_ok:
        warnings.append(
            f"Center of pressure offset ({off_x:.1f}, {off_y:.1f} mm) exceeds {max_cop_offset_pct:.1f}% balance limit."
        )

    strip_cell_area = coil.pitch_mm * coil.strip_width_mm
    util_pct = min(100.0, coil.part_flat_area_mm2 / strip_cell_area * 100.0)
    rec_press_kn = sum_f * 1.30

    payload = {
        "n_stations": n_stations,
        "total_kn": round(sum_f, 4),
        "cop": [round(cop_x, 3), round(cop_y, 3)],
        "util_pct": round(util_pct, 3),
        "ops": [s.op_id for s in summaries],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return ProgressiveStripPlan(
        n_stations=n_stations,
        die_length_mm=die_len,
        strip_width_mm=coil.strip_width_mm,
        material_utilization_pct=util_pct,
        total_tonnage_kn=sum_f,
        recommended_press_tonnage_kn=rec_press_kn,
        center_of_pressure_xy_mm=(cop_x, cop_y),
        die_center_xy_mm=(die_cx, die_cy),
        cop_offset_xy_mm=(off_x, off_y),
        cop_balanced=cop_ok,
        has_pilot_station=has_pilot,
        station_forces=tuple(summaries),
        warnings=tuple(warnings),
        sha256=digest,
    )
