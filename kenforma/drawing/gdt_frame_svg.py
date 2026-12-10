"""ASME Y14.5-2018 single/composite Feature Control Frame & datum target SVG generator.

Pure-Python vector SVG generator for GD&T feature control frames (all 14
ASME Y14.5 geometric characteristic symbols rendered as deterministic SVG
paths), material condition modifiers (MMC/LMC/P/F/T/U), composite two-tier
frames with shared symbol compartment, and ASME Y14.5 datum target symbols.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
import xml.etree.ElementTree as ET

from kenforma.units import mm

VALID_CHARACTERISTICS = (
    "flatness",
    "straightness",
    "circularity",
    "cylindricity",
    "profile_line",
    "profile_surface",
    "perpendicularity",
    "angularity",
    "parallelism",
    "position",
    "concentricity",
    "symmetry",
    "circular_runout",
    "total_runout",
)

MODIFIER_LETTERS: Dict[str, str] = {
    "MMC": "M",
    "LMC": "L",
    "P": "P",
    "F": "F",
    "T": "T",
    "U": "U",
}


def _to_mm(value: object, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, "to"):
        raise TypeError(f"{name} must be a pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if val <= 0.0:
        raise ValueError(f"{name} must be positive, got {val} mm")
    return val


@dataclass(frozen=True)
class DatumRef:
    letter: str
    modifier: Optional[str] = None

    def validate(self) -> None:
        if not self.letter or not self.letter.strip().isalpha():
            raise ValueError(f"Invalid datum letter: {self.letter!r}")
        if self.modifier is not None and self.modifier not in MODIFIER_LETTERS:
            raise ValueError(f"Unsupported datum modifier: {self.modifier!r}")


@dataclass(frozen=True)
class FcfSegment:
    tolerance: object
    diameter_zone: bool = False
    modifier: Optional[str] = None
    datums: Tuple[DatumRef, ...] = ()

    def validate(self) -> float:
        tol_mm = _to_mm(self.tolerance, "tolerance")
        if self.modifier is not None and self.modifier not in MODIFIER_LETTERS:
            raise ValueError(f"Unsupported tolerance modifier: {self.modifier!r}")
        if len(self.datums) > 3:
            raise ValueError("ASME Y14.5 FCF supports at most 3 datum references per segment")
        for d in self.datums:
            d.validate()
        return tol_mm


@dataclass(frozen=True)
class FeatureControlFrame:
    characteristic: str
    tolerance: object
    diameter_zone: bool = False
    modifier: Optional[str] = None
    datums: Tuple[DatumRef, ...] = ()
    upper_text: Optional[str] = None
    lower_text: Optional[str] = None


@dataclass(frozen=True)
class CompositeFeatureControlFrame:
    characteristic: str
    segments: Tuple[FcfSegment, ...]


@dataclass(frozen=True)
class DatumTarget:
    datum_letter: str
    target_index: int
    shape: str = "circle"
    diameter: Optional[object] = None
    width: Optional[object] = None
    height: Optional[object] = None


@dataclass(frozen=True)
class SvgFrameResult:
    svg: str
    width_mm: float
    height_mm: float
    compartment_count: int


def _fmt(v: float) -> str:
    return f"{v:.3f}".rstrip("0").rstrip(".") or "0"


def _draw_characteristic_glyph(
    parent: ET.Element,
    char: str,
    cx: float,
    cy: float,
    size: float,
    stroke: str = "#111",
    sw: float = 0.35,
) -> None:
    r = size * 0.36
    base = {"fill": "none", "stroke": stroke, "stroke-width": _fmt(sw), "stroke-linecap": "round"}
    if char == "flatness":
        pts = f"{_fmt(cx-r)},{_fmt(cy+r*0.5)} {_fmt(cx-r*0.3)},{_fmt(cy-r*0.5)} {_fmt(cx+r)},{_fmt(cy-r*0.5)} {_fmt(cx+r*0.3)},{_fmt(cy+r*0.5)}"
        ET.SubElement(parent, "polygon", {**base, "points": pts})
    elif char == "straightness":
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r), "y1": _fmt(cy), "x2": _fmt(cx + r), "y2": _fmt(cy)})
    elif char == "circularity":
        ET.SubElement(parent, "circle", {**base, "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r * 0.85)})
    elif char == "cylindricity":
        ET.SubElement(parent, "circle", {**base, "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r * 0.65)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx - r * 0.2), "y2": _fmt(cy - r * 0.8)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx + r * 0.2), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx + r), "y2": _fmt(cy - r * 0.8)})
    elif char in ("profile_line", "profile_surface"):
        d = f"M {_fmt(cx - r)} {_fmt(cy + r * 0.4)} A {_fmt(r)} {_fmt(r)} 0 0 1 {_fmt(cx + r)} {_fmt(cy + r * 0.4)}"
        if char == "profile_surface":
            d += " Z"
        ET.SubElement(parent, "path", {**base, "d": d})
    elif char == "perpendicularity":
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx + r), "y2": _fmt(cy + r * 0.8)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx), "y2": _fmt(cy - r * 0.8)})
    elif char == "angularity":
        d = f"M {_fmt(cx + r)} {_fmt(cy + r * 0.7)} L {_fmt(cx - r)} {_fmt(cy + r * 0.7)} L {_fmt(cx + r * 0.8)} {_fmt(cy - r * 0.7)}"
        ET.SubElement(parent, "path", {**base, "d": d})
    elif char == "parallelism":
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r * 0.7), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx - r * 0.1), "y2": _fmt(cy - r * 0.8)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx + r * 0.1), "y1": _fmt(cy + r * 0.8), "x2": _fmt(cx + r * 0.7), "y2": _fmt(cy - r * 0.8)})
    elif char == "position":
        ET.SubElement(parent, "circle", {**base, "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r * 0.65)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r), "y1": _fmt(cy), "x2": _fmt(cx + r), "y2": _fmt(cy)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx), "y1": _fmt(cy - r), "x2": _fmt(cx), "y2": _fmt(cy + r)})
    elif char == "concentricity":
        ET.SubElement(parent, "circle", {**base, "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r * 0.85)})
        ET.SubElement(parent, "circle", {**base, "cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r * 0.45)})
    elif char == "symmetry":
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r), "y1": _fmt(cy), "x2": _fmt(cx + r), "y2": _fmt(cy)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r * 0.6), "y1": _fmt(cy - r * 0.55), "x2": _fmt(cx + r * 0.6), "y2": _fmt(cy - r * 0.55)})
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r * 0.6), "y1": _fmt(cy + r * 0.55), "x2": _fmt(cx + r * 0.6), "y2": _fmt(cy + r * 0.55)})
    elif char in ("circular_runout", "total_runout"):
        ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r * 0.6), "y1": _fmt(cy + r * 0.7), "x2": _fmt(cx + r * 0.3), "y2": _fmt(cy - r * 0.7)})
        if char == "total_runout":
            ET.SubElement(parent, "line", {**base, "x1": _fmt(cx + r * 0.1), "y1": _fmt(cy + r * 0.7), "x2": _fmt(cx + r), "y2": _fmt(cy - r * 0.7)})
            ET.SubElement(parent, "line", {**base, "x1": _fmt(cx - r * 0.6), "y1": _fmt(cy + r * 0.7), "x2": _fmt(cx + r * 0.1), "y2": _fmt(cy + r * 0.7)})


def _draw_modifier(parent: ET.Element, mod: str, cx: float, cy: float, h: float, stroke: str = "#111") -> None:
    letter = MODIFIER_LETTERS[mod]
    r = h * 0.24
    ET.SubElement(parent, "circle", {"cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r), "fill": "none", "stroke": stroke, "stroke-width": "0.3"})
    t = ET.SubElement(
        parent,
        "text",
        {"x": _fmt(cx), "y": _fmt(cy + h * 0.11), "text-anchor": "middle", "font-family": "sans-serif", "font-size": _fmt(h * 0.32), "fill": stroke},
    )
    t.text = letter


def _segment_cells(seg: FcfSegment, cell_h: float) -> Tuple[List[Tuple[float, str, Optional[str]]], float]:
    tol_mm = seg.validate()
    prefix = "Ø" if seg.diameter_zone else ""
    tol_text = f"{prefix}{tol_mm:.3f}".rstrip("0").rstrip(".")
    tol_w = max(cell_h * 1.6, len(tol_text) * cell_h * 0.32 + (cell_h * 0.7 if seg.modifier else cell_h * 0.4))
    cells: List[Tuple[float, str, Optional[str]]] = [(tol_w, tol_text, seg.modifier)]
    for d in seg.datums:
        dw = cell_h * (1.35 if d.modifier else 0.95)
        cells.append((dw, d.letter.strip().upper(), d.modifier))
    return cells, sum(c[0] for c in cells)


def _render_segment_row(
    parent: ET.Element,
    cells: Sequence[Tuple[float, str, Optional[str]]],
    x0: float,
    y0: float,
    cell_h: float,
) -> None:
    x = x0
    for w, text, mod in cells:
        ET.SubElement(parent, "rect", {"x": _fmt(x), "y": _fmt(y0), "width": _fmt(w), "height": _fmt(cell_h), "fill": "#fff", "stroke": "#111", "stroke-width": "0.35"})
        tx = x + (w * 0.38 if mod else w * 0.5)
        t = ET.SubElement(
            parent,
            "text",
            {"x": _fmt(tx), "y": _fmt(y0 + cell_h * 0.66), "text-anchor": "middle", "font-family": "sans-serif", "font-size": _fmt(cell_h * 0.46), "fill": "#111"},
        )
        t.text = text
        if mod:
            _draw_modifier(parent, mod, x + w - cell_h * 0.34, y0 + cell_h * 0.5, cell_h)
        x += w


def render_fcf_svg(frame: FeatureControlFrame, cell_height_mm: float = 8.0) -> SvgFrameResult:
    if frame.characteristic not in VALID_CHARACTERISTICS:
        raise ValueError(f"Unknown geometric characteristic {frame.characteristic!r}")
    if cell_height_mm <= 0.0:
        raise ValueError("cell_height_mm must be positive")

    seg = FcfSegment(frame.tolerance, frame.diameter_zone, frame.modifier, frame.datums)
    cells, row_w = _segment_cells(seg, cell_height_mm)
    sym_w = cell_height_mm
    pad = 1.0
    extra_top = cell_height_mm * 0.55 if frame.upper_text else 0.0
    extra_bot = cell_height_mm * 0.55 if frame.lower_text else 0.0
    total_w = sym_w + row_w + 2.0 * pad
    total_h = cell_height_mm + extra_top + extra_bot + 2.0 * pad

    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": f"{_fmt(total_w)}mm", "height": f"{_fmt(total_h)}mm", "viewBox": f"0 0 {_fmt(total_w)} {_fmt(total_h)}"})
    y_frame = pad + extra_top
    if frame.upper_text:
        ut = ET.SubElement(svg, "text", {"x": _fmt(pad), "y": _fmt(y_frame - 1.2), "font-family": "sans-serif", "font-size": _fmt(cell_height_mm * 0.42), "fill": "#111"})
        ut.text = frame.upper_text

    ET.SubElement(svg, "rect", {"x": _fmt(pad), "y": _fmt(y_frame), "width": _fmt(sym_w), "height": _fmt(cell_height_mm), "fill": "#fff", "stroke": "#111", "stroke-width": "0.35"})
    _draw_characteristic_glyph(svg, frame.characteristic, pad + sym_w * 0.5, y_frame + cell_height_mm * 0.5, cell_height_mm)
    _render_segment_row(svg, cells, pad + sym_w, y_frame, cell_height_mm)

    if frame.lower_text:
        lt = ET.SubElement(svg, "text", {"x": _fmt(pad), "y": _fmt(y_frame + cell_height_mm + cell_height_mm * 0.45), "font-family": "sans-serif", "font-size": _fmt(cell_height_mm * 0.42), "fill": "#111"})
        lt.text = frame.lower_text

    return SvgFrameResult(ET.tostring(svg, encoding="unicode"), total_w, total_h, 1 + len(cells))


def render_composite_fcf_svg(frame: CompositeFeatureControlFrame, cell_height_mm: float = 8.0) -> SvgFrameResult:
    if frame.characteristic not in VALID_CHARACTERISTICS:
        raise ValueError(f"Unknown geometric characteristic {frame.characteristic!r}")
    if len(frame.segments) < 2:
        raise ValueError("CompositeFeatureControlFrame requires at least 2 segments")

    tols = [seg.validate() for seg in frame.segments]
    for i in range(1, len(tols)):
        if tols[i] > tols[i - 1]:
            raise ValueError("Composite FCF lower segment tolerance must be <= upper segment tolerance")

    rows = [_segment_cells(seg, cell_height_mm) for seg in frame.segments]
    max_row_w = max(r[1] for r in rows)
    sym_w = cell_height_mm * 1.15
    pad = 1.0
    total_w = sym_w + max_row_w + 2.0 * pad
    total_h = cell_height_mm * len(frame.segments) + 2.0 * pad

    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": f"{_fmt(total_w)}mm", "height": f"{_fmt(total_h)}mm", "viewBox": f"0 0 {_fmt(total_w)} {_fmt(total_h)}"})
    ET.SubElement(svg, "rect", {"x": _fmt(pad), "y": _fmt(pad), "width": _fmt(sym_w), "height": _fmt(cell_height_mm * len(frame.segments)), "fill": "#fff", "stroke": "#111", "stroke-width": "0.35"})
    _draw_characteristic_glyph(svg, frame.characteristic, pad + sym_w * 0.5, pad + cell_height_mm * len(frame.segments) * 0.5, cell_height_mm * 1.1)

    compartments = 1
    for idx, (cells, _rw) in enumerate(rows):
        _render_segment_row(svg, cells, pad + sym_w, pad + idx * cell_height_mm, cell_height_mm)
        compartments += len(cells)

    return SvgFrameResult(ET.tostring(svg, encoding="unicode"), total_w, total_h, compartments)


def render_datum_target_svg(target: DatumTarget, circle_diameter_mm: float = 12.0) -> SvgFrameResult:
    if not target.datum_letter or not target.datum_letter.strip().isalpha():
        raise ValueError(f"Invalid datum_letter {target.datum_letter!r}")
    if target.target_index < 1:
        raise ValueError("target_index must be >= 1")
    if target.shape not in ("circle", "point", "line", "area"):
        raise ValueError(f"Unsupported datum target shape {target.shape!r}")

    upper_label = ""
    if target.shape == "circle" and target.diameter is not None:
        d_mm = _to_mm(target.diameter, "diameter")
        upper_label = f"Ø{d_mm:.2f}".rstrip("0").rstrip(".")
    elif target.shape == "area" and target.width is not None and target.height is not None:
        w_mm = _to_mm(target.width, "width")
        h_mm = _to_mm(target.height, "height")
        upper_label = f"{w_mm:.1f}x{h_mm:.1f}"

    pad = 1.0
    r = circle_diameter_mm * 0.5
    cx, cy = pad + r, pad + r
    size = circle_diameter_mm + 2.0 * pad

    svg = ET.Element("svg", {"xmlns": "http://www.w3.org/2000/svg", "width": f"{_fmt(size)}mm", "height": f"{_fmt(size)}mm", "viewBox": f"0 0 {_fmt(size)} {_fmt(size)}"})
    ET.SubElement(svg, "circle", {"cx": _fmt(cx), "cy": _fmt(cy), "r": _fmt(r), "fill": "#fff", "stroke": "#111", "stroke-width": "0.35"})
    ET.SubElement(svg, "line", {"x1": _fmt(cx - r), "y1": _fmt(cy), "x2": _fmt(cx + r), "y2": _fmt(cy), "stroke": "#111", "stroke-width": "0.35"})

    if upper_label:
        ut = ET.SubElement(svg, "text", {"x": _fmt(cx), "y": _fmt(cy - r * 0.25), "text-anchor": "middle", "font-family": "sans-serif", "font-size": _fmt(r * 0.45), "fill": "#111"})
        ut.text = upper_label
    lt = ET.SubElement(svg, "text", {"x": _fmt(cx), "y": _fmt(cy + r * 0.58), "text-anchor": "middle", "font-family": "sans-serif", "font-size": _fmt(r * 0.52), "fill": "#111"})
    lt.text = f"{target.datum_letter.strip().upper()}{target.target_index}"

    return SvgFrameResult(ET.tostring(svg, encoding="unicode"), size, size, 2)
