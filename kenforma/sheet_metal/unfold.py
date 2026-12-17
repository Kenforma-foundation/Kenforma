"""2D flat-pattern unfolding and bend-allowance/deduction math for sheet metal."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


def to_mm(val: Any) -> float:
    """Convert a float/int (assumed mm) or pint length Quantity to float mm."""
    if hasattr(val, "to"):
        return float(val.to("mm").magnitude)
    return float(val)


def to_deg(val: Any) -> float:
    """Convert a float/int (assumed deg) or pint angle Quantity to float degrees."""
    if hasattr(val, "to"):
        return float(val.to("degree").magnitude)
    return float(val)


def compute_bend_allowance(
    angle_deg: float,
    radius: float,
    thickness: float,
    k_factor: float = 0.44,
) -> float:
    """Compute arc length along the neutral axis: BA = theta_rad * (R + K * t)."""
    if angle_deg <= 0.0 or angle_deg > 270.0:
        raise ValueError(f"angle_deg must be in (0, 270], got {angle_deg}")
    if radius < 0.0:
        raise ValueError(f"radius must be >= 0, got {radius}")
    if thickness <= 0.0:
        raise ValueError(f"thickness must be > 0, got {thickness}")
    if not (0.0 <= k_factor <= 1.0):
        raise ValueError(f"k_factor must be in [0, 1], got {k_factor}")
    return math.radians(angle_deg) * (radius + k_factor * thickness)


def compute_outside_setback(
    angle_deg: float,
    radius: float,
    thickness: float,
) -> float:
    """Compute outside setback OSSB (mm).

    For bend angle theta < 180 deg: OSSB = (R + t) * tan(theta / 2).
    For theta >= 180 deg — 180 deg closed/open hem and 225 deg teardrop —
    OSSB = R + t, because the fold's outer extreme sits on the base mold line.
    """
    if angle_deg <= 0.0 or angle_deg > 270.0:
        raise ValueError(f"angle_deg must be in (0, 270], got {angle_deg}")
    if radius < 0.0:
        raise ValueError(f"radius must be >= 0, got {radius}")
    if thickness <= 0.0:
        raise ValueError(f"thickness must be > 0, got {thickness}")
    if angle_deg >= 180.0:
        return radius + thickness
    return (radius + thickness) * math.tan(0.5 * math.radians(angle_deg))


def compute_bend_deduction(
    angle_deg: float,
    radius: float,
    thickness: float,
    k_factor: float = 0.44,
) -> float:
    """Compute bend deduction: BD = 2 * OSSB - BA."""
    ba = compute_bend_allowance(angle_deg, radius, thickness, k_factor)
    ossb = compute_outside_setback(angle_deg, radius, thickness)
    return 2.0 * ossb - ba


@dataclass(frozen=True)
class BendLine:
    """Metadata for a single bend line on a 2D flat pattern."""

    start: tuple[float, float]
    end: tuple[float, float]
    angle_deg: float
    direction: str
    radius: float
    k_factor: float
    bend_allowance: float
    bend_deduction: float
    edge: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": list(self.start),
            "end": list(self.end),
            "angle_deg": round(self.angle_deg, 6),
            "direction": self.direction,
            "radius": round(self.radius, 6),
            "k_factor": round(self.k_factor, 6),
            "bend_allowance": round(self.bend_allowance, 6),
            "bend_deduction": round(self.bend_deduction, 6),
            "edge": self.edge,
        }


@dataclass
class FlatPattern:
    """Unfolded 2D flat pattern with outer contour polygon and bend-line metadata."""

    outer_contour: list[tuple[float, float]]
    bend_lines: list[BendLine] = field(default_factory=list)
    thickness: float = 1.5
    width: float = 0.0
    height: float = 0.0
    area: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "outer_contour": [list(pt) for pt in self.outer_contour],
            "bend_lines": [bl.to_dict() for bl in self.bend_lines],
            "thickness": round(self.thickness, 6),
            "width": round(self.width, 6),
            "height": round(self.height, 6),
            "area": round(self.area, 6),
        }

    def to_occ_face(self):
        """Build a 2D OCC TopoDS_Face (on Z=0) from the flat-pattern outer contour."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.GC import GC_MakeSegment
        from OCC.Core.gp import gp_Pnt

        wb = BRepBuilderAPI_MakeWire()
        pts = self.outer_contour
        n = len(pts)
        for i in range(n):
            p1 = pts[i]
            p2 = pts[(i + 1) % n]
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-6:
                continue
            seg = GC_MakeSegment(
                gp_Pnt(p1[0], p1[1], 0.0), gp_Pnt(p2[0], p2[1], 0.0)
            ).Value()
            wb.Add(BRepBuilderAPI_MakeEdge(seg).Edge())
        return BRepBuilderAPI_MakeFace(wb.Wire()).Face()

    def export_dxf(
        self,
        path: Any = None,
        *,
        etch_notes: tuple[Any, ...] | list[Any] = (),
    ):
        """Export this flat pattern as a production DXF R2013 (AC1027) CAM file."""
        from pathlib import Path
        from kenforma.export.dxf_cam_layers import (
            CamBendLine,
            CamEtchNote,
            CamPolylineLoop,
            export_dxf_cam_flat_pattern,
        )

        outer = CamPolylineLoop(
            tuple((float(pt[0]), float(pt[1])) for pt in self.outer_contour),
            closed=True,
        )
        bends = tuple(
            CamBendLine(
                start_xy_mm=(float(bl.start[0]), float(bl.start[1])),
                end_xy_mm=(float(bl.end[0]), float(bl.end[1])),
                direction="DOWN" if str(getattr(bl, "direction", "up")).lower() == "down" else "UP",
            )
            for bl in self.bend_lines
        )
        notes = tuple(etch_notes)
        if not notes and self.outer_contour:
            cx = sum(float(p[0]) for p in self.outer_contour) / len(self.outer_contour)
            cy = sum(float(p[1]) for p in self.outer_contour) / len(self.outer_contour)
            notes = (CamEtchNote(f"T={self.thickness:.2f}mm", (cx, cy)),)

        res = export_dxf_cam_flat_pattern(outer, bend_lines=bends, etch_notes=notes)
        if path is not None:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(res.dxf_text, encoding="utf-8")
        return res


def _poly_area(pts: list[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(0.5 * acc)


def _one_flange_per_edge(flanges: list[Any]) -> dict[str, Any]:
    """Map edge name to its single flange. A second flange on one edge is refused."""
    by_edge: dict[str, Any] = {}
    for fl in flanges:
        if fl.edge not in ("left", "right", "front", "back"):
            raise ValueError(
                f"Unsupported edge {fl.edge!r}; expected one of "
                f"{('left', 'right', 'front', 'back')}"
            )
        if fl.edge in by_edge:
            raise ValueError(
                f"The {fl.edge} edge already has a flange; "
                "one flange or hem per edge for now."
            )
        by_edge[fl.edge] = fl
    return by_edge


def relief_u_span(fl: Any, rel: Any, thickness: float) -> tuple[float, float]:
    """Return (u_in, u_out) of a rectangular relief in outward coords from the OML.

    u = 0 is the base mold line, u > 0 is onto the flange, u < 0 is into the base.
    The notch runs from ``u_in = -depth`` (base side) through the bend zone to
    the far tangent ``u_out = -OSSB + BA``.
    """
    ossb = compute_outside_setback(fl.angle_deg, fl.radius, thickness)
    ba = compute_bend_allowance(fl.angle_deg, fl.radius, thickness, fl.k_factor)
    return -rel.depth, -ossb + ba


def validate_relief_type(relief_type: str) -> str:
    """Only rectangular reliefs are implemented; refuse the other names until they exist."""
    rt = relief_type.lower()
    if rt != "rectangular":
        raise ValueError(
            f"relief type '{rt}' is not supported yet; use 'rectangular'"
        )
    return rt


def validate_bend_relief(fl: Any, rel: Any, thickness: float) -> None:
    """Refuse reliefs on obtuse bends and depths shorter than the outside setback."""
    if fl.angle_deg > 90.0 + 1e-9:
        raise ValueError("Bend relief needs a bend of 90 degrees or less.")
    ossb = compute_outside_setback(fl.angle_deg, fl.radius, thickness)
    if rel.depth + 1e-9 < ossb:
        raise ValueError(
            f"Bend relief depth ({rel.depth} mm) must be at least "
            f"the outside setback ({ossb:.3f} mm)."
        )


# start/end of a relief on this edge is the corner shared with this neighbour.
_RELIEF_END_NEIGHBOR = {
    "right": {"start": "front", "end": "back"},
    "left": {"start": "front", "end": "back"},
    "front": {"start": "left", "end": "right"},
    "back": {"start": "left", "end": "right"},
}

_SHARED_CORNER_RELIEF_MSG = (
    "bend relief at a corner shared with another flange is not supported; "
    "the corner is already filled"
)


def validate_relief_width(
    rel: Any,
    edge_len: float,
    flanged_edges: set[str] | frozenset[str] | None = None,
) -> None:
    """Refuse a relief that would consume the whole edge (splitting the solid).

    Also refuse a relief end that lands on a corner already occupied by
    another flange; the 3D corner cube already fills that spot.
    """
    n_ends = 2 if rel.position == "both" else 1
    if rel.width * n_ends + 1e-12 >= edge_len:
        raise ValueError(
            f"Bend relief width ({rel.width} mm) on {n_ends} end(s) must be "
            f"less than the {rel.edge} edge length ({edge_len} mm)."
        )
    if not flanged_edges:
        return
    adj = _RELIEF_END_NEIGHBOR.get(rel.edge)
    if adj is None:
        return
    which_ends = ("start", "end") if rel.position == "both" else (rel.position,)
    for which in which_ends:
        neighbor = adj.get(which)
        if neighbor is not None and neighbor in flanged_edges:
            raise ValueError(_SHARED_CORNER_RELIEF_MSG)


def _wants_relief(rel: Any | None, which: str) -> bool:
    if rel is None:
        return False
    pos = rel.position
    return pos == "both" or pos == which


def unfold_sheet_metal(
    base_origin: tuple[float, float, float],
    base_width: float,
    base_length: float,
    thickness: float,
    flanges: list[Any],
    reliefs: list[Any] | None = None,
) -> FlatPattern:
    """Compute exact 2D flat-pattern outer contour and bend lines for a flanged base sheet."""
    x0, y0, _ = base_origin
    x1 = x0 + base_width
    y1 = y0 + base_length

    by_edge = _one_flange_per_edge(flanges)

    relief_by_edge: dict[str, Any] = {}
    for r in reliefs or []:
        relief_by_edge[r.edge] = r

    flanged_edges = set(by_edge)
    for edge, rel in relief_by_edge.items():
        fl = by_edge.get(edge)
        if fl is not None:
            validate_bend_relief(fl, rel, thickness)
        edge_len = base_width if edge in ("front", "back") else base_length
        validate_relief_width(rel, edge_len, flanged_edges)

    ext: dict[str, float] = {"left": 0.0, "right": 0.0, "front": 0.0, "back": 0.0}
    os_edge: dict[str, float] = {"left": 0.0, "right": 0.0, "front": 0.0, "back": 0.0}
    bend_lines: list[BendLine] = []

    for edge, fl in by_edge.items():
        ba = compute_bend_allowance(fl.angle_deg, fl.radius, thickness, fl.k_factor)
        ossb = compute_outside_setback(fl.angle_deg, fl.radius, thickness)
        os_edge[edge] = ossb
        bd = 2.0 * ossb - ba
        bend_center_out = -ossb + 0.5 * ba
        if edge == "right":
            bx = x1 + bend_center_out
            bend_lines.append(
                BendLine(
                    start=(bx, y0),
                    end=(bx, y1),
                    angle_deg=fl.angle_deg,
                    direction=fl.direction,
                    radius=fl.radius,
                    k_factor=fl.k_factor,
                    bend_allowance=ba,
                    bend_deduction=bd,
                    edge=edge,
                )
            )
        elif edge == "left":
            bx = x0 - bend_center_out
            bend_lines.append(
                BendLine(
                    start=(bx, y0),
                    end=(bx, y1),
                    angle_deg=fl.angle_deg,
                    direction=fl.direction,
                    radius=fl.radius,
                    k_factor=fl.k_factor,
                    bend_allowance=ba,
                    bend_deduction=bd,
                    edge=edge,
                )
            )
        elif edge == "back":
            by = y1 + bend_center_out
            bend_lines.append(
                BendLine(
                    start=(x0, by),
                    end=(x1, by),
                    angle_deg=fl.angle_deg,
                    direction=fl.direction,
                    radius=fl.radius,
                    k_factor=fl.k_factor,
                    bend_allowance=ba,
                    bend_deduction=bd,
                    edge=edge,
                )
            )
        elif edge == "front":
            by = y0 - bend_center_out
            bend_lines.append(
                BendLine(
                    start=(x0, by),
                    end=(x1, by),
                    angle_deg=fl.angle_deg,
                    direction=fl.direction,
                    radius=fl.radius,
                    k_factor=fl.k_factor,
                    bend_allowance=ba,
                    bend_deduction=bd,
                    edge=edge,
                )
            )
        ext[edge] = max(0.0, fl.length - bd)

    fx0 = x0 - ext["left"]
    fx1 = x1 + ext["right"]
    fy0 = y0 - ext["front"]
    fy1 = y1 + ext["back"]

    def _u_coords(edge: str) -> tuple[float, float, float] | None:
        """(coord_in, coord_out, width) in the across-bend axis, or None."""
        fl = by_edge.get(edge)
        rel = relief_by_edge.get(edge)
        if fl is None or rel is None:
            return None
        u_in, u_out = relief_u_span(fl, rel, thickness)
        if edge == "right":
            return x1 + u_in, x1 + u_out, rel.width
        if edge == "left":
            return x0 - u_in, x0 - u_out, rel.width
        if edge == "back":
            return y1 + u_in, y1 + u_out, rel.width
        return y0 - u_in, y0 - u_out, rel.width

    pts: list[tuple[float, float]] = []

    def _add(px: float, py: float) -> None:
        if not pts or math.hypot(px - pts[-1][0], py - pts[-1][1]) > 1e-6:
            pts.append((round(px, 6), round(py, 6)))

    front_rel = _u_coords("front")
    back_rel = _u_coords("back")
    left_rel = _u_coords("left")
    right_rel = _u_coords("right")
    rel_front = relief_by_edge.get("front")
    rel_back = relief_by_edge.get("back")
    rel_left = relief_by_edge.get("left")
    rel_right = relief_by_edge.get("right")

    # Bottom-left corner (x0, y0). Adjacent flanges inset each arm by the
    # other's outside setback so the 2D cutout matches the 3D flange ends.
    if ext["left"] > 0.0 and ext["front"] > 0.0:
        _add(fx0, y0 + os_edge["front"])
        _add(x0, y0 + os_edge["front"])
        _add(x0, y0)
        _add(x0 + os_edge["left"], y0)
        _add(x0 + os_edge["left"], fy0)
    elif ext["left"] > 0.0:
        _add(fx0, y0)
        if left_rel is not None and _wants_relief(rel_left, "start"):
            x_in, x_out, rw = left_rel
            _add(x_out, y0)
            _add(x_out, y0 + rw)
            _add(x_in, y0 + rw)
            _add(x_in, y0)
        else:
            _add(x0, y0)
    elif ext["front"] > 0.0:
        if front_rel is not None and _wants_relief(rel_front, "start"):
            y_in, y_out, rw = front_rel
            _add(x0, y_in)
            _add(x0 + rw, y_in)
            _add(x0 + rw, y_out)
            _add(x0, y_out)
        else:
            _add(x0, y0)
        _add(x0, fy0)
    else:
        _add(x0, y0)

    # Bottom-right corner (x1, y0)
    if ext["right"] > 0.0 and ext["front"] > 0.0:
        _add(x1 - os_edge["right"], fy0)
        _add(x1 - os_edge["right"], y0)
        _add(x1, y0)
        _add(x1, y0 + os_edge["front"])
        _add(fx1, y0 + os_edge["front"])
    elif ext["front"] > 0.0:
        _add(x1, fy0)
        if front_rel is not None and _wants_relief(rel_front, "end"):
            y_in, y_out, rw = front_rel
            _add(x1, y_out)
            _add(x1 - rw, y_out)
            _add(x1 - rw, y_in)
            _add(x1, y_in)
        else:
            _add(x1, y0)
    elif ext["right"] > 0.0:
        if right_rel is not None and _wants_relief(rel_right, "start"):
            x_in, x_out, rw = right_rel
            _add(x_in, y0)
            _add(x_in, y0 + rw)
            _add(x_out, y0 + rw)
            _add(x_out, y0)
        else:
            _add(x1, y0)
        _add(fx1, y0)
    else:
        _add(x1, y0)

    # Top-right corner (x1, y1)
    if ext["right"] > 0.0 and ext["back"] > 0.0:
        _add(fx1, y1 - os_edge["back"])
        _add(x1, y1 - os_edge["back"])
        _add(x1, y1)
        _add(x1 - os_edge["right"], y1)
        _add(x1 - os_edge["right"], fy1)
    elif ext["right"] > 0.0:
        if right_rel is not None and _wants_relief(rel_right, "end"):
            x_in, x_out, rw = right_rel
            _add(fx1, y1)
            _add(x_out, y1)
            _add(x_out, y1 - rw)
            _add(x_in, y1 - rw)
            _add(x_in, y1)
        else:
            _add(fx1, y1)
            _add(x1, y1)
    elif ext["back"] > 0.0:
        if back_rel is not None and _wants_relief(rel_back, "end"):
            y_in, y_out, rw = back_rel
            _add(x1, y_in)
            _add(x1 - rw, y_in)
            _add(x1 - rw, y_out)
            _add(x1, y_out)
        else:
            _add(x1, y1)
        _add(x1, fy1)
    else:
        _add(x1, y1)

    # Top-left corner (x0, y1)
    if ext["left"] > 0.0 and ext["back"] > 0.0:
        _add(x0 + os_edge["left"], fy1)
        _add(x0 + os_edge["left"], y1)
        _add(x0, y1)
        _add(x0, y1 - os_edge["back"])
        _add(fx0, y1 - os_edge["back"])
    elif ext["back"] > 0.0:
        _add(x0, fy1)
        if back_rel is not None and _wants_relief(rel_back, "start"):
            y_in, y_out, rw = back_rel
            _add(x0, y_out)
            _add(x0 + rw, y_out)
            _add(x0 + rw, y_in)
            _add(x0, y_in)
        else:
            _add(x0, y1)
    elif ext["left"] > 0.0:
        if left_rel is not None and _wants_relief(rel_left, "end"):
            x_in, x_out, rw = left_rel
            _add(x_in, y1)
            _add(x_in, y1 - rw)
            _add(x_out, y1 - rw)
            _add(x_out, y1)
        else:
            _add(x0, y1)
        _add(fx0, y1)
    else:
        _add(x0, y1)

    if len(pts) > 1 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 1e-6:
        pts.pop()

    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return FlatPattern(
        outer_contour=pts,
        bend_lines=bend_lines,
        thickness=thickness,
        width=round(max(xs) - min(xs), 6) if xs else 0.0,
        height=round(max(ys) - min(ys), 6) if ys else 0.0,
        area=round(_poly_area(pts), 6),
    )
