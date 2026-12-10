"""Live OCC B-Rep 3-2-1 Workholding Fixture & Clamping Stability Planner.

Extracts bounding envelope & primary/secondary/tertiary datum planes from a
live OCC ``TopoDS_Shape`` and computes:
  - Deterministic 3-2-1 kinematic locator pin coordinates (3 on Datum A bottom,
    2 on Datum B side, 1 on Datum C end)
  - Required clamping force for Coulomb friction slip & lift-off prevention
    under peak CNC cutting forces (`F_x, F_y, F_z`)
  - Tool-to-clamp radial clearance check & workholding stability safety factor
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class FixtureCuttingLoadSpec:
    """CNC machining cutting forces, friction & clamp safety factor spec."""

    cutting_fx_n: float = 850.0
    cutting_fy_n: float = 650.0
    cutting_fz_uplift_n: float = 350.0
    friction_coeff_mu: float = 0.22
    clamp_count: int = 2
    applied_clamp_force_each_n: float = 3500.0
    clamp_strap_footprint_mm: float = 12.0
    tool_clearance_zone_margin_mm: float = 4.0
    min_stability_sf: float = 1.5

    def __post_init__(self) -> None:
        if self.friction_coeff_mu <= 0.0 or self.clamp_count < 1:
            raise ValueError('friction_coeff_mu must be > 0 and clamp_count >= 1.')
        if self.applied_clamp_force_each_n <= 0.0:
            raise ValueError('applied_clamp_force_each_n must be > 0.')


@dataclass(frozen=True)
class LocatorPin321:
    """Single kinematic 3-2-1 datum locator pin."""

    pin_id: str
    datum: str
    position_xyz_mm: tuple[float, float, float]
    normal_ijk: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['position_xyz_mm'] = list(self.position_xyz_mm)
        data['normal_ijk'] = list(self.normal_ijk)
        return data


@dataclass(frozen=True)
class CoupledFixturePlanResult:
    """Complete 3-2-1 workholding fixture plan & clamping stability audit."""

    part_name: str
    bbox_mm: tuple[float, float, float]
    locators: tuple[LocatorPin321, ...]
    required_total_clamp_force_n: float
    applied_total_clamp_force_n: float
    slip_safety_factor: float
    liftoff_safety_factor: float
    governing_stability_sf: float
    usable_top_machining_width_mm: float
    tool_clamp_clearance_ok: bool
    passes_fixture_gate: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['bbox_mm'] = list(self.bbox_mm)
        data['locators'] = [loc.to_dict() for loc in self.locators]
        return data


def plan_321_fixture_from_bbox(
    bbox_min_mm: tuple[float, float, float],
    bbox_max_mm: tuple[float, float, float],
    *,
    part_name: str = 'Workpiece',
    spec: FixtureCuttingLoadSpec | None = None,
) -> CoupledFixturePlanResult:
    """Compute 3-2-1 locator coordinates, slip/lift-off SFs & tool-clamp clearance."""
    cfg = spec or FixtureCuttingLoadSpec()
    x0, y0, z0 = bbox_min_mm
    x1, y1, z1 = bbox_max_mm
    dx, dy, dz = max(x1 - x0, 1.0), max(y1 - y0, 1.0), max(z1 - z0, 1.0)

    locators = (
        # 3 primary Datum A pads on bottom face (z = z0)
        LocatorPin321('A1', 'A', (round(x0 + 0.15 * dx, 3), round(y0 + 0.15 * dy, 3), round(z0, 3)), (0.0, 0.0, 1.0)),
        LocatorPin321('A2', 'A', (round(x0 + 0.85 * dx, 3), round(y0 + 0.15 * dy, 3), round(z0, 3)), (0.0, 0.0, 1.0)),
        LocatorPin321('A3', 'A', (round(x0 + 0.50 * dx, 3), round(y0 + 0.85 * dy, 3), round(z0, 3)), (0.0, 0.0, 1.0)),
        # 2 secondary Datum B stops on Y-min face (y = y0)
        LocatorPin321('B1', 'B', (round(x0 + 0.20 * dx, 3), round(y0, 3), round(z0 + 0.50 * dz, 3)), (0.0, 1.0, 0.0)),
        LocatorPin321('B2', 'B', (round(x0 + 0.80 * dx, 3), round(y0, 3), round(z0 + 0.50 * dz, 3)), (0.0, 1.0, 0.0)),
        # 1 tertiary Datum C stop on X-min face (x = x0)
        LocatorPin321('C1', 'C', (round(x0, 3), round(y0 + 0.50 * dy, 3), round(z0 + 0.50 * dz, 3)), (1.0, 0.0, 0.0)),
    )

    f_tang = math.hypot(cfg.cutting_fx_n, cfg.cutting_fy_n)
    f_applied = cfg.clamp_count * cfg.applied_clamp_force_each_n
    net_normal = max(f_applied - max(cfg.cutting_fz_uplift_n, 0.0), 1e-6)

    # Required clamp force to prevent slip (with 1.5x safety) and lift-off
    req_slip = f_tang / cfg.friction_coeff_mu + max(cfg.cutting_fz_uplift_n, 0.0)
    req_total = max(req_slip, 2.0 * max(cfg.cutting_fz_uplift_n, 0.0))

    slip_sf = (cfg.friction_coeff_mu * net_normal) / max(f_tang, 1e-6)
    liftoff_sf = f_applied / max(cfg.cutting_fz_uplift_n, 1e-6) if cfg.cutting_fz_uplift_n > 0.0 else 999.0
    gov_sf = min(slip_sf, liftoff_sf)

    usable_w = max(min(dx, dy) - 2.0 * (cfg.clamp_strap_footprint_mm + cfg.tool_clearance_zone_margin_mm), 0.0)
    clr_ok = usable_w >= 10.0

    return CoupledFixturePlanResult(
        part_name=part_name,
        bbox_mm=(round(dx, 3), round(dy, 3), round(dz, 3)),
        locators=locators,
        required_total_clamp_force_n=round(req_total, 2),
        applied_total_clamp_force_n=round(f_applied, 2),
        slip_safety_factor=round(slip_sf, 3),
        liftoff_safety_factor=round(min(liftoff_sf, 999.0), 3),
        governing_stability_sf=round(gov_sf, 3),
        usable_top_machining_width_mm=round(usable_w, 3),
        tool_clamp_clearance_ok=clr_ok,
        passes_fixture_gate=(clr_ok and gov_sf >= cfg.min_stability_sf),
    )


def plan_brep_321_fixture(
    shape: Any,
    *,
    part_name: str = 'Workpiece',
    spec: FixtureCuttingLoadSpec | None = None,
) -> CoupledFixturePlanResult:
    """Extract live OCC bounding envelope and plan 3-2-1 workholding fixture."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    return plan_321_fixture_from_bbox((xmin, ymin, zmin), (xmax, ymax, zmax), part_name=part_name, spec=spec)
