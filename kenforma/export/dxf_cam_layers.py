"""Production laser/waterjet DXF R2013 flat-pattern exporter with CAM layers.

Exports deterministic AutoCAD DXF R2013 (AC1027, $INSUNITS=4 mm) flat patterns
with separated manufacturing layers (`CUT_OUTER`, `CUT_INNER`, `BEND_UP`,
`BEND_DOWN`, `ETCH_TEXT`) and a built-in DXF CAM layer auditor.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Sequence

Vec2 = tuple[float, float]

CAM_LAYER_SPECS: dict[str, tuple[int, str]] = {
    "CUT_OUTER": (7, "CONTINUOUS"),
    "CUT_INNER": (1, "CONTINUOUS"),
    "BEND_UP": (5, "DASHED"),
    "BEND_DOWN": (3, "CENTER"),
    "ETCH_TEXT": (6, "CONTINUOUS"),
}


@dataclass(frozen=True)
class CamPolylineLoop:
    """Closed 2D contour for outer blank profile or inner cutout."""

    points_mm: tuple[Vec2, ...]
    closed: bool = True

    def __post_init__(self) -> None:
        if len(self.points_mm) < 3:
            raise ValueError("CamPolylineLoop requires at least 3 vertices.")


@dataclass(frozen=True)
class CamCircleCutout:
    """Circular laser/waterjet pierce hole on `CUT_INNER`."""

    center_xy_mm: Vec2
    diameter_mm: float

    def __post_init__(self) -> None:
        if self.diameter_mm <= 0.0:
            raise ValueError("diameter_mm must be strictly positive.")


@dataclass(frozen=True)
class CamBendLine:
    """Sheet-metal bend crease on `BEND_UP` or `BEND_DOWN`."""

    start_xy_mm: Vec2
    end_xy_mm: Vec2
    direction: str = "UP"

    def __post_init__(self) -> None:
        if self.direction.upper() not in ("UP", "DOWN"):
            raise ValueError("direction must be 'UP' or 'DOWN'.")


@dataclass(frozen=True)
class CamEtchNote:
    """Laser-etched part mark or bend annotation on `ETCH_TEXT`."""

    text: str
    position_xy_mm: Vec2
    height_mm: float = 3.5


@dataclass(frozen=True)
class DxfCamExportResult:
    """Exported DXF R2013 ASCII content and manufacturing cut statistics."""

    dxf_text: str
    total_cut_length_mm: float
    pierce_count: int
    entity_counts_by_layer: dict[str, int]
    sha256: str


@dataclass(frozen=True)
class DxfCamAuditReport:
    """Parsed audit report verifying DXF R2013 version, units, and CAM layers."""

    acad_version: str
    insunits: int
    defined_layers: tuple[str, ...]
    entity_counts_by_layer: dict[str, int]
    has_required_layers: bool


def _loop_perimeter(loop: CamPolylineLoop) -> float:
    pts = loop.points_mm
    n = len(pts)
    total = 0.0
    limit = n if loop.closed else n - 1
    for i in range(limit):
        a, b = pts[i], pts[(i + 1) % n]
        total += math.hypot(b[0] - a[0], b[1] - a[1])
    return total


def export_dxf_cam_flat_pattern(
    outer_profile: CamPolylineLoop,
    inner_loops: Sequence[CamPolylineLoop] = (),
    inner_circles: Sequence[CamCircleCutout] = (),
    bend_lines: Sequence[CamBendLine] = (),
    etch_notes: Sequence[CamEtchNote] = (),
) -> DxfCamExportResult:
    """Generate a deterministic DXF R2013 flat pattern with separated CAM layers."""
    lines: list[str] = [
        "0", "SECTION",
        "2", "HEADER",
        "9", "$ACADVER",
        "1", "AC1027",
        "9", "$INSUNITS",
        "70", "4",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "TABLES",
        "0", "TABLE",
        "2", "LAYER",
        "70", str(len(CAM_LAYER_SPECS)),
    ]
    for lname, (color_idx, ltype) in CAM_LAYER_SPECS.items():
        lines.extend([
            "0", "LAYER",
            "2", lname,
            "70", "0",
            "62", str(color_idx),
            "6", ltype,
        ])
    lines.extend([
        "0", "ENDTAB",
        "0", "ENDSEC",
        "0", "SECTION",
        "2", "ENTITIES",
    ])

    counts: dict[str, int] = {k: 0 for k in CAM_LAYER_SPECS}

    def _emit_lwpoly(layer: str, loop: CamPolylineLoop) -> None:
        lines.extend([
            "0", "LWPOLYLINE",
            "8", layer,
            "90", str(len(loop.points_mm)),
            "70", "1" if loop.closed else "0",
        ])
        for x, y in loop.points_mm:
            lines.extend(["10", f"{x:.6f}", "20", f"{y:.6f}"])
        counts[layer] += 1

    _emit_lwpoly("CUT_OUTER", outer_profile)
    total_cut = _loop_perimeter(outer_profile)
    pierces = 1

    for iloop in inner_loops:
        _emit_lwpoly("CUT_INNER", iloop)
        total_cut += _loop_perimeter(iloop)
        pierces += 1

    for cir in inner_circles:
        r = 0.5 * cir.diameter_mm
        lines.extend([
            "0", "CIRCLE",
            "8", "CUT_INNER",
            "10", f"{cir.center_xy_mm[0]:.6f}",
            "20", f"{cir.center_xy_mm[1]:.6f}",
            "30", "0.0",
            "40", f"{r:.6f}",
        ])
        counts["CUT_INNER"] += 1
        total_cut += math.pi * cir.diameter_mm
        pierces += 1

    for bend in bend_lines:
        layer = "BEND_UP" if bend.direction.upper() == "UP" else "BEND_DOWN"
        lines.extend([
            "0", "LINE",
            "8", layer,
            "10", f"{bend.start_xy_mm[0]:.6f}",
            "20", f"{bend.start_xy_mm[1]:.6f}",
            "30", "0.0",
            "11", f"{bend.end_xy_mm[0]:.6f}",
            "21", f"{bend.end_xy_mm[1]:.6f}",
            "31", "0.0",
        ])
        counts[layer] += 1

    for note in etch_notes:
        lines.extend([
            "0", "TEXT",
            "8", "ETCH_TEXT",
            "10", f"{note.position_xy_mm[0]:.6f}",
            "20", f"{note.position_xy_mm[1]:.6f}",
            "30", "0.0",
            "40", f"{note.height_mm:.4f}",
            "1", note.text,
        ])
        counts["ETCH_TEXT"] += 1

    lines.extend(["0", "ENDSEC", "0", "EOF", ""])
    dxf_text = "\n".join(lines)
    digest = hashlib.sha256(dxf_text.encode("utf-8")).hexdigest()

    return DxfCamExportResult(
        dxf_text=dxf_text,
        total_cut_length_mm=total_cut,
        pierce_count=pierces,
        entity_counts_by_layer=counts,
        sha256=digest,
    )


def audit_dxf_cam_layers(dxf_text: str) -> DxfCamAuditReport:
    """Parse a DXF R2013 stream and verify CAM layer definitions and entity counts."""
    raw = [ln.strip() for ln in dxf_text.splitlines()]
    pairs = [(raw[i], raw[i + 1]) for i in range(0, len(raw) - 1, 2)]

    acad_ver = ""
    insunits = 0
    defined_layers: list[str] = []
    entity_counts: dict[str, int] = {}

    section = ""
    in_entity = False
    i = 0
    while i < len(pairs):
        code, val = pairs[i]
        if code == "0" and val == "SECTION" and i + 1 < len(pairs):
            section = pairs[i + 1][1]
            in_entity = False
        elif code == "0" and val == "ENDSEC":
            section = ""
            in_entity = False
        elif section == "HEADER" and code == "9":
            if val == "$ACADVER" and i + 1 < len(pairs):
                acad_ver = pairs[i + 1][1]
            elif val == "$INSUNITS" and i + 1 < len(pairs):
                insunits = int(pairs[i + 1][1])
        elif section == "TABLES" and code == "0" and val == "LAYER":
            if i + 1 < len(pairs) and pairs[i + 1][0] == "2":
                defined_layers.append(pairs[i + 1][1])
        elif section == "ENTITIES":
            if code == "0":
                in_entity = val in ("LWPOLYLINE", "CIRCLE", "LINE", "TEXT", "ARC")
            elif in_entity and code == "8":
                entity_counts[val] = entity_counts.get(val, 0) + 1
                in_entity = False
        i += 1

    has_req = set(CAM_LAYER_SPECS.keys()).issubset(set(defined_layers))
    return DxfCamAuditReport(
        acad_version=acad_ver,
        insunits=insunits,
        defined_layers=tuple(defined_layers),
        entity_counts_by_layer=entity_counts,
        has_required_layers=has_req,
    )
