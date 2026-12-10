"""Parametric sheet-metal forming die tools with springback & punch-table metadata.

Supports louvers, lances, embosses, dimples, and bridge lances with elastic
springback estimation, tearing/spacing DFM checks, punch tonnage sizing,
and flat-pattern turret punch-table export.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum
from typing import Sequence


class FormingToolKind(str, Enum):
    """Supported sheet-metal forming tool geometries."""

    LOUVER = "louver"
    LANCE = "lance"
    EMBOSS = "emboss"
    DIMPLE = "dimple"
    BRIDGE_LANCE = "bridge_lance"


@dataclass(frozen=True)
class SheetMaterialSpec:
    """Mechanical properties of the sheet blank."""

    name: str = "AL-5052-H32"
    thickness_mm: float = 1.5
    yield_strength_mpa: float = 193.0
    ultimate_shear_mpa: float = 138.0
    youngs_modulus_gpa: float = 70.3
    elongation_pct: float = 12.0
    k_factor: float = 0.42

    def __post_init__(self) -> None:
        if self.thickness_mm <= 0.0:
            raise ValueError("thickness_mm must be strictly positive.")
        if self.yield_strength_mpa <= 0.0 or self.youngs_modulus_gpa <= 0.0:
            raise ValueError("Strength and modulus must be strictly positive.")
        if self.elongation_pct <= 0.0:
            raise ValueError("elongation_pct must be strictly positive.")


@dataclass(frozen=True)
class FormingToolSpec:
    """Parametric specification of a single sheet-metal forming feature."""

    tool_id: str
    kind: FormingToolKind
    center_xy_mm: tuple[float, float]
    length_mm: float
    width_mm: float
    height_mm: float
    orientation_deg: float = 0.0
    die_radius_mm: float = 2.5
    wall_angle_deg: float = 60.0

    def __post_init__(self) -> None:
        if not self.tool_id:
            raise ValueError("tool_id must be non-empty.")
        if self.length_mm <= 0.0 or self.width_mm <= 0.0 or self.height_mm <= 0.0:
            raise ValueError("Tool dimensions must be strictly positive.")
        if self.die_radius_mm <= 0.0:
            raise ValueError("die_radius_mm must be strictly positive.")
        if not (10.0 <= self.wall_angle_deg <= 90.0):
            raise ValueError("wall_angle_deg must be in [10, 90] degrees.")


@dataclass(frozen=True)
class FormingViolation:
    """Single DFM rule violation for a forming tool or tool pair."""

    code: str
    tool_id: str
    severity: str
    message: str


@dataclass(frozen=True)
class PunchTableRow:
    """Flat-pattern CNC turret/press punch-table metadata row."""

    tool_id: str
    kind: str
    punch_code: str
    x_mm: float
    y_mm: float
    orientation_deg: float
    cut_length_mm: float
    springback_deg: float
    overbend_angle_deg: float
    tonnage_kn: float
    peak_strain_pct: float


@dataclass(frozen=True)
class FormingDiePlan:
    """Aggregated flat-pattern forming die plan and DFM report."""

    sheet_material: SheetMaterialSpec
    blank_size_mm: tuple[float, float]
    rows: tuple[PunchTableRow, ...]
    violations: tuple[FormingViolation, ...]
    total_tonnage_kn: float
    dfm_passed: bool
    sha256: str

    def to_csv(self) -> str:
        header = (
            "tool_id,kind,punch_code,x_mm,y_mm,orientation_deg,"
            "cut_length_mm,springback_deg,overbend_angle_deg,tonnage_kn,peak_strain_pct"
        )
        lines = [header]
        for r in self.rows:
            lines.append(
                f"{r.tool_id},{r.kind},{r.punch_code},{r.x_mm:.3f},{r.y_mm:.3f},"
                f"{r.orientation_deg:.2f},{r.cut_length_mm:.3f},{r.springback_deg:.2f},"
                f"{r.overbend_angle_deg:.2f},{r.tonnage_kn:.3f},{r.peak_strain_pct:.2f}"
            )
        return "\n".join(lines) + "\n"


def compute_springback_deg(
    bend_angle_deg: float,
    die_radius_mm: float,
    material: SheetMaterialSpec,
) -> float:
    """Estimate elastic springback angle via Gardiner's formula."""
    e_mpa = material.youngs_modulus_gpa * 1000.0
    ratio = (die_radius_mm * material.yield_strength_mpa) / (e_mpa * material.thickness_mm)
    k_sb = 1.0 - 3.0 * ratio + 4.0 * (ratio ** 3)
    k_sb = max(0.5, min(1.0, k_sb))
    return float(bend_angle_deg * (1.0 - k_sb))


def _estimate_cut_length_mm(tool: FormingToolSpec) -> float:
    if tool.kind == FormingToolKind.LOUVER:
        return tool.length_mm
    if tool.kind == FormingToolKind.LANCE:
        return tool.length_mm + 2.0 * tool.width_mm
    if tool.kind == FormingToolKind.BRIDGE_LANCE:
        return 2.0 * tool.length_mm
    return 0.0


def _estimate_peak_strain_pct(tool: FormingToolSpec, t: float) -> float:
    """Estimate peak membrane + bending engineering strain (%) during forming."""
    bend_strain = t / (2.0 * (tool.die_radius_mm + 0.5 * t))
    if tool.kind in (FormingToolKind.EMBOSS, FormingToolKind.DIMPLE):
        span = max(tool.width_mm, 1e-6)
        stretch = math.sqrt(span * span + 4.0 * tool.height_mm * tool.height_mm) / span - 1.0
    else:
        stretch = 0.25 * (tool.height_mm / max(tool.length_mm, 1e-6))
    return float((bend_strain + stretch) * 100.0)


def _estimate_tonnage_kn(tool: FormingToolSpec, material: SheetMaterialSpec) -> float:
    """Estimate press force (kN) = shear cutting force + forming/bending force."""
    t = material.thickness_mm
    cut_len = _estimate_cut_length_mm(tool)
    shear_n = cut_len * t * material.ultimate_shear_mpa
    # Bending/drawing perimeter contribution
    form_len = 2.0 * (tool.length_mm + tool.width_mm) - cut_len
    form_n = max(0.0, form_len) * t * material.yield_strength_mpa * 0.35
    return float((shear_n + form_n) / 1000.0)


def _punch_code(tool: FormingToolSpec) -> str:
    prefix = {
        FormingToolKind.LOUVER: "LVR",
        FormingToolKind.LANCE: "LNC",
        FormingToolKind.EMBOSS: "EMB",
        FormingToolKind.DIMPLE: "DMP",
        FormingToolKind.BRIDGE_LANCE: "BRL",
    }[tool.kind]
    return f"{prefix}-{int(round(tool.length_mm))}x{int(round(tool.width_mm))}-H{int(round(tool.height_mm))}"


def evaluate_forming_die_plan(
    tools: Sequence[FormingToolSpec],
    material: SheetMaterialSpec,
    blank_size_mm: tuple[float, float] = (200.0, 150.0),
) -> FormingDiePlan:
    """Validate forming tools, compute springback/tonnage, and emit punch-table metadata."""
    if blank_size_mm[0] <= 0.0 or blank_size_mm[1] <= 0.0:
        raise ValueError("blank_size_mm must be strictly positive.")
    t = material.thickness_mm
    rows: list[PunchTableRow] = []
    violations: list[FormingViolation] = []

    for tool in tools:
        sb = compute_springback_deg(tool.wall_angle_deg, tool.die_radius_mm, material)
        overbend = min(90.0, tool.wall_angle_deg + sb)
        cut_len = _estimate_cut_length_mm(tool)
        tonnage = _estimate_tonnage_kn(tool, material)
        strain = _estimate_peak_strain_pct(tool, t)

        # DFM checks
        min_r = 1.0 * t
        if tool.die_radius_mm < min_r:
            violations.append(
                FormingViolation(
                    code="DIE_RADIUS_TOO_SMALL",
                    tool_id=tool.tool_id,
                    severity="error",
                    message=f"die_radius_mm ({tool.die_radius_mm:.2f}) < 1.0*t ({min_r:.2f})",
                )
            )
        max_h = 4.0 * t if tool.kind in (FormingToolKind.EMBOSS, FormingToolKind.DIMPLE) else 5.0 * t
        if tool.height_mm > max_h:
            violations.append(
                FormingViolation(
                    code="FORM_HEIGHT_EXCESSIVE",
                    tool_id=tool.tool_id,
                    severity="error",
                    message=f"height_mm ({tool.height_mm:.2f}) exceeds recommended max {max_h:.2f}",
                )
            )
        flc_limit = material.elongation_pct * 2.2
        if strain > flc_limit:
            violations.append(
                FormingViolation(
                    code="TEARING_STRAIN_RISK",
                    tool_id=tool.tool_id,
                    severity="error",
                    message=f"peak strain {strain:.1f}% exceeds FLC limit {flc_limit:.1f}%",
                )
            )

        # Blank edge clearance >= 3*t
        margin = 3.0 * t
        cx, cy = tool.center_xy_mm
        hx, hy = 0.5 * tool.length_mm, 0.5 * tool.width_mm
        if (
            cx - hx < margin
            or cy - hy < margin
            or cx + hx > blank_size_mm[0] - margin
            or cy + hy > blank_size_mm[1] - margin
        ):
            violations.append(
                FormingViolation(
                    code="EDGE_CLEARANCE_LOW",
                    tool_id=tool.tool_id,
                    severity="error",
                    message=f"Tool bounding box closer than 3*t ({margin:.2f} mm) to blank edge",
                )
            )

        rows.append(
            PunchTableRow(
                tool_id=tool.tool_id,
                kind=tool.kind.value,
                punch_code=_punch_code(tool),
                x_mm=cx,
                y_mm=cy,
                orientation_deg=tool.orientation_deg,
                cut_length_mm=cut_len,
                springback_deg=sb,
                overbend_angle_deg=overbend,
                tonnage_kn=tonnage,
                peak_strain_pct=strain,
            )
        )

    # Pairwise spacing check (>= 3*t between bounding radii)
    min_gap = 3.0 * t
    for i in range(len(tools)):
        for j in range(i + 1, len(tools)):
            a, b = tools[i], tools[j]
            dx = a.center_xy_mm[0] - b.center_xy_mm[0]
            dy = a.center_xy_mm[1] - b.center_xy_mm[1]
            dist = math.hypot(dx, dy)
            ra = 0.5 * math.hypot(a.length_mm, a.width_mm)
            rb = 0.5 * math.hypot(b.length_mm, b.width_mm)
            if dist - (ra + rb) < min_gap:
                violations.append(
                    FormingViolation(
                        code="TOOL_TO_TOOL_SPACING",
                        tool_id=f"{a.tool_id}:{b.tool_id}",
                        severity="warning",
                        message=f"Clearance between {a.tool_id} and {b.tool_id} below {min_gap:.2f} mm",
                    )
                )

    total_tonnage = float(sum(r.tonnage_kn for r in rows))
    dfm_passed = not any(v.severity == "error" for v in violations)
    payload = {
        "material": material.name,
        "blank_size_mm": list(blank_size_mm),
        "rows": [r.__dict__ for r in rows],
        "violations": [v.__dict__ for v in violations],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return FormingDiePlan(
        sheet_material=material,
        blank_size_mm=blank_size_mm,
        rows=tuple(rows),
        violations=tuple(violations),
        total_tonnage_kn=total_tonnage,
        dfm_passed=dfm_passed,
        sha256=digest,
    )
