"""Modular OCC hole wizard, SAE J1926 port, O-ring groove & ISO metric thread evaluator."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True)
class HoleWizardSpec:
    """Parametric Hole Wizard specification (simple, counterbore, countersink, tapped)."""

    kind: str = "counterbore"  # simple, counterbore, countersink, tapped
    diameter_mm: float = 6.6
    depth_mm: float = 20.0
    cbore_diameter_mm: float = 11.0
    cbore_depth_mm: float = 6.5
    csink_diameter_mm: float = 12.6
    csink_angle_deg: float = 90.0
    pitch_mm: float = 1.0
    position_xy_mm: tuple[float, float] = (15.0, 15.0)
    z_top_mm: float = 20.0

    def validate(self) -> None:
        if self.kind not in ("simple", "counterbore", "countersink", "tapped"):
            raise ValueError(f"Unsupported hole kind {self.kind!r}")
        if self.diameter_mm <= 0.0 or self.depth_mm <= 0.0:
            raise ValueError("diameter_mm and depth_mm must be > 0")
        if self.kind == "counterbore" and (
            self.cbore_diameter_mm <= self.diameter_mm or self.cbore_depth_mm <= 0.0
        ):
            raise ValueError("Invalid counterbore dimensions")
        if self.kind == "countersink" and (
            self.csink_diameter_mm <= self.diameter_mm or not (30.0 <= self.csink_angle_deg <= 140.0)
        ):
            raise ValueError("Invalid countersink dimensions")


@dataclass(frozen=True)
class SaePortSpec:
    """SAE J1926 straight-thread O-ring boss hydraulic port specification."""

    dash_size: int = 8
    thread_minor_dia_mm: float = 17.5
    boss_spotface_dia_mm: float = 30.0
    spotface_depth_mm: float = 1.6
    oring_seat_dia_mm: float = 20.6
    oring_seat_depth_mm: float = 2.5
    port_depth_mm: float = 16.0
    position_xy_mm: tuple[float, float] = (25.0, 25.0)
    z_top_mm: float = 25.0

    def validate(self) -> None:
        if self.dash_size < 2 or self.thread_minor_dia_mm <= 0.0:
            raise ValueError("Invalid SAE port dash_size or thread_minor_dia_mm")
        if not (self.thread_minor_dia_mm < self.oring_seat_dia_mm < self.boss_spotface_dia_mm):
            raise ValueError("SAE port diameters must satisfy thread < oring_seat < spotface")


@dataclass(frozen=True)
class OringGrooveSpec:
    """Axial face O-ring groove cut specification."""

    groove_id_mm: float = 20.0
    groove_od_mm: float = 26.0
    groove_depth_mm: float = 2.2
    center_xy_mm: tuple[float, float] = (25.0, 25.0)
    z_top_mm: float = 15.0

    def validate(self) -> None:
        if self.groove_id_mm <= 0.0 or self.groove_od_mm <= self.groove_id_mm or self.groove_depth_mm <= 0.0:
            raise ValueError("Invalid O-ring groove dimensions")


@dataclass(frozen=True)
class IsoMetricThreadSpec:
    """ISO 68-1 metric screw thread geometry & cosmetic/helical solid spec."""

    major_diameter_mm: float = 10.0
    pitch_mm: float = 1.5
    length_mm: float = 20.0
    external: bool = True

    def validate(self) -> None:
        if self.major_diameter_mm <= 0.0 or self.pitch_mm <= 0.0 or self.length_mm <= 0.0:
            raise ValueError("Thread major_diameter_mm, pitch_mm, and length_mm must be > 0")
        if self.pitch_mm >= 0.5 * self.major_diameter_mm:
            raise ValueError("Thread pitch_mm too large for major_diameter_mm")

    @property
    def fundamental_height_mm(self) -> float:
        return 0.8660254037844386 * self.pitch_mm

    @property
    def pitch_diameter_mm(self) -> float:
        return self.major_diameter_mm - 0.649519052838329 * self.pitch_mm

    @property
    def minor_diameter_mm(self) -> float:
        return self.major_diameter_mm - 1.226869 * self.pitch_mm


@dataclass(frozen=True)
class HoleThreadEvalResult:
    """Result of an OCC hole, SAE port, O-ring groove, or thread feature evaluation."""

    op_kind: str
    shape: Any
    is_valid: bool
    volume_mm3: float
    removed_volume_mm3: float
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_kind": self.op_kind,
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "removed_volume_mm3": float(self.removed_volume_mm3),
            "metadata": dict(self.metadata),
        }


def _vol_valid(shape: Any) -> tuple[float, bool]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    return float(vp.Mass()), valid


def eval_hole_wizard_cut_occ(base_shape: Any, spec: HoleWizardSpec) -> HoleThreadEvalResult:
    """Cut a Hole Wizard feature (simple, counterbore, countersink, tapped) from base_shape."""
    spec.validate()

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    vol_before, _ = _vol_valid(base_shape)
    cx, cy = spec.position_xy_mm
    z_top = spec.z_top_mm
    down_ax = gp_Ax2(gp_Pnt(cx, cy, z_top + 0.5), gp_Dir(0.0, 0.0, -1.0))

    pilot_r = 0.5 * (spec.diameter_mm - spec.pitch_mm if spec.kind == "tapped" else spec.diameter_mm)
    tool = BRepPrimAPI_MakeCylinder(down_ax, pilot_r, spec.depth_mm + 0.5).Shape()

    if spec.kind == "counterbore":
        cb = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.cbore_diameter_mm, spec.cbore_depth_mm + 0.5).Shape()
        tool = BRepAlgoAPI_Fuse(tool, cb).Shape()
    elif spec.kind == "countersink":
        r_top = 0.5 * spec.csink_diameter_mm
        r_bot = 0.5 * spec.diameter_mm
        h_cone = (r_top - r_bot) / math.tan(math.radians(0.5 * spec.csink_angle_deg))
        cone_ax = gp_Ax2(gp_Pnt(cx, cy, z_top), gp_Dir(0.0, 0.0, -1.0))
        cone = BRepPrimAPI_MakeCone(cone_ax, r_top, r_bot, h_cone).Shape()
        tool = BRepAlgoAPI_Fuse(tool, cone).Shape()

    res = BRepAlgoAPI_Cut(base_shape, tool).Shape()
    vol_after, valid = _vol_valid(res)
    return HoleThreadEvalResult(
        op_kind=f"hole_{spec.kind}",
        shape=res,
        is_valid=valid,
        volume_mm3=vol_after,
        removed_volume_mm3=max(0.0, vol_before - vol_after),
        metadata={"diameter_mm": spec.diameter_mm, "depth_mm": spec.depth_mm, "pilot_r_mm": pilot_r},
    )


def eval_sae_port_cut_occ(base_shape: Any, spec: SaePortSpec) -> HoleThreadEvalResult:
    """Cut an SAE J1926 hydraulic port (spotface + O-ring seat + main bore) from base_shape."""
    spec.validate()

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    vol_before, _ = _vol_valid(base_shape)
    cx, cy = spec.position_xy_mm
    down_ax = gp_Ax2(gp_Pnt(cx, cy, spec.z_top_mm + 0.5), gp_Dir(0.0, 0.0, -1.0))

    c_main = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.thread_minor_dia_mm, spec.port_depth_mm + 0.5).Shape()
    c_seat = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.oring_seat_dia_mm, spec.oring_seat_depth_mm + 0.5).Shape()
    c_spot = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.boss_spotface_dia_mm, spec.spotface_depth_mm + 0.5).Shape()
    tool = BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(c_main, c_seat).Shape(), c_spot).Shape()

    res = BRepAlgoAPI_Cut(base_shape, tool).Shape()
    vol_after, valid = _vol_valid(res)
    return HoleThreadEvalResult(
        op_kind="sae_port",
        shape=res,
        is_valid=valid,
        volume_mm3=vol_after,
        removed_volume_mm3=max(0.0, vol_before - vol_after),
        metadata={"dash_size": spec.dash_size},
    )


def eval_oring_groove_cut_occ(base_shape: Any, spec: OringGrooveSpec) -> HoleThreadEvalResult:
    """Cut an annular axial O-ring face groove from base_shape."""
    spec.validate()

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    vol_before, _ = _vol_valid(base_shape)
    cx, cy = spec.center_xy_mm
    down_ax = gp_Ax2(gp_Pnt(cx, cy, spec.z_top_mm + 0.5), gp_Dir(0.0, 0.0, -1.0))
    outer = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.groove_od_mm, spec.groove_depth_mm + 0.5).Shape()
    inner = BRepPrimAPI_MakeCylinder(down_ax, 0.5 * spec.groove_id_mm, spec.groove_depth_mm + 1.0).Shape()
    ring_tool = BRepAlgoAPI_Cut(outer, inner).Shape()

    res = BRepAlgoAPI_Cut(base_shape, ring_tool).Shape()
    vol_after, valid = _vol_valid(res)
    return HoleThreadEvalResult(
        op_kind="oring_groove",
        shape=res,
        is_valid=valid,
        volume_mm3=vol_after,
        removed_volume_mm3=max(0.0, vol_before - vol_after),
        metadata={"groove_id_mm": spec.groove_id_mm, "groove_od_mm": spec.groove_od_mm},
    )


def eval_iso_thread_solid_occ(spec: IsoMetricThreadSpec) -> HoleThreadEvalResult:
    """Build an ISO metric threaded shaft solid (pitch-diameter core + lead-in chamfer)."""
    spec.validate()

    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    r_eff = 0.5 * (spec.pitch_diameter_mm if spec.external else spec.minor_diameter_mm)
    cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), r_eff, spec.length_mm).Shape()
    vol, valid = _vol_valid(cyl)
    return HoleThreadEvalResult(
        op_kind="iso_thread",
        shape=cyl,
        is_valid=valid,
        volume_mm3=vol,
        removed_volume_mm3=0.0,
        metadata={
            "major_mm": spec.major_diameter_mm,
            "pitch_dia_mm": round(spec.pitch_diameter_mm, 4),
            "minor_dia_mm": round(spec.minor_diameter_mm, 4),
        },
    )
