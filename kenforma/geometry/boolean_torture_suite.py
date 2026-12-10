"""Deterministic OCC boolean torture suite: coplanar, tangent, Steinmetz & sliver cases."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BooleanTortureCaseResult:
    """Result of one deterministic OCC boolean torture case."""

    case_id: str
    op: str
    passed: bool
    is_valid: bool
    volume_mm3: float
    expected_min_vol_mm3: float
    expected_max_vol_mm3: float
    used_fuzzy_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "op": self.op,
            "passed": bool(self.passed),
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "expected_min_vol_mm3": float(self.expected_min_vol_mm3),
            "expected_max_vol_mm3": float(self.expected_max_vol_mm3),
            "used_fuzzy_mm": float(self.used_fuzzy_mm),
        }


@dataclass(frozen=True)
class BooleanTortureSuiteReport:
    """Aggregated report across all OCC boolean torture cases."""

    total_cases: int
    passed_cases: int
    all_passed: bool
    cases: tuple[BooleanTortureCaseResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_cases": int(self.total_cases),
            "passed_cases": int(self.passed_cases),
            "all_passed": bool(self.all_passed),
            "cases": [c.to_dict() for c in self.cases],
        }


TORTURE_CASE_IDS: tuple[str, ...] = (
    "coplanar_box_fuse",
    "coplanar_pocket_cut",
    "tangent_cylinder_fuse",
    "steinmetz_crossed_cylinders_common",
    "sliver_wedge_cut",
)


def run_boolean_torture_suite() -> BooleanTortureSuiteReport:
    """Execute all 5 canonical OCC boolean torture cases via boolean_healing."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeWedge
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    from kenforma.geometry.boolean_healing import BooleanHealConfig, execute_healed_boolean

    def _vol(shape: Any) -> float:
        vp = GProp_GProps()
        brepgprop.VolumeProperties(shape, vp)
        return float(vp.Mass())

    cfg = BooleanHealConfig(unify_same_domain=True)

    # 1. Coplanar touching/overlapping boxes (exact coplanar Z=0..10 & Y=0..20)
    b1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    b2 = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()

    # 2. Coplanar top-face pocket cut (tool Z=5..10 coplanar with stock Z=10)
    stock = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 30.0, 30.0, 10.0).Shape()
    pocket = BRepPrimAPI_MakeBox(gp_Pnt(5.0, 5.0, 5.0), 20.0, 20.0, 5.0).Shape()

    # 3. Cylinder tangent/flush to box side & top/bottom coplanar
    box_t = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 20.0, 20.0, 10.0).Shape()
    cyl_t = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(20.0, 10.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 10.0, 10.0).Shape()

    # 4. Steinmetz solid: intersection of two equal-radius orthogonal cylinders (V = 16/3 * R^3)
    c_z = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, -20.0), gp_Dir(0.0, 0.0, 1.0)), 10.0, 40.0).Shape()
    c_x = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-20.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)), 10.0, 40.0).Shape()

    # 5. Sliver wedge cut into a block
    blk = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 30.0, 20.0, 15.0).Shape()
    wedge = BRepPrimAPI_MakeWedge(12.0, 10.0, 15.0, 2.0).Shape()

    scenarios = [
        ("coplanar_box_fuse", "fuse", b1, b2, 5950.0, 6050.0),
        ("coplanar_pocket_cut", "cut", stock, pocket, 6950.0, 7050.0),
        ("tangent_cylinder_fuse", "fuse", box_t, cyl_t, 5500.0, 5650.0),
        ("steinmetz_crossed_cylinders_common", "common", c_z, c_x, 5300.0, 5370.0),
        ("sliver_wedge_cut", "cut", blk, wedge, 7500.0, 8600.0),
    ]

    results: list[BooleanTortureCaseResult] = []
    for cid, op, sa, sb, vmin, vmax in scenarios:
        res = execute_healed_boolean(op, sa, sb, config=cfg)
        vol = _vol(res.shape) if res.shape is not None else 0.0
        ok = bool(res.is_valid and vmin <= vol <= vmax)
        results.append(
            BooleanTortureCaseResult(
                case_id=cid,
                op=op,
                passed=ok,
                is_valid=bool(res.is_valid),
                volume_mm3=vol,
                expected_min_vol_mm3=vmin,
                expected_max_vol_mm3=vmax,
                used_fuzzy_mm=float(getattr(res, "fuzzy_value_mm", 0.0)),
            )
        )

    passed_n = sum(1 for r in results if r.passed)
    return BooleanTortureSuiteReport(
        total_cases=len(results),
        passed_cases=passed_n,
        all_passed=(passed_n == len(results)),
        cases=tuple(results),
    )
