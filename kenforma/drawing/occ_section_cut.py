"""Real OCC B-Rep 2D section-cut slicer and hatched engineering SVG bridge.

Bridges ``kenforma.additive.export_3mf_stl.tessellate_occ_shape`` and
``kenforma.drawing.section_detail.generate_mesh_section_view`` to slice any
OpenCASCADE ``TopoDS_Shape`` along an arbitrary plane, compute exact
cross-sectional area (including hollow voids), generate ISO/ASME section hatch
lines, and emit XML-valid ``SECTION <label>-<label>`` SVG.

Zero OCC, PyQt6, or OpenGL imports at module load (lazy imports only).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence


@dataclass(frozen=True)
class OCCSectionCutResult:
    """Result of slicing an OpenCASCADE B-Rep solid with a cutting plane."""

    section_label: str
    area_mm2: float
    segment_count: int
    hatch_line_count: int
    svg: str
    triangle_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'section_label': self.section_label,
            'area_mm2': round(self.area_mm2, 6),
            'segment_count': self.segment_count,
            'hatch_line_count': self.hatch_line_count,
            'triangle_count': self.triangle_count,
            'has_svg': bool(self.svg),
        }

    def write_svg(self, path: str | Path) -> Path:
        """Write the hatched section-cut SVG to ``path`` (UTF-8)."""
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(self.svg, encoding='utf-8')
        return out


def slice_occ_shape_section(
    shape: Any,
    plane_origin_mm: Sequence[float],
    plane_normal: Sequence[float],
    section_label: str = 'A',
    hatch_spacing_mm: float = 3.0,
    hatch_angle_deg: float = 45.0,
    linear_deflection_mm: float = 0.1,
) -> OCCSectionCutResult:
    """Tessellate an OCC ``TopoDS_Shape`` and slice it into a hatched 2D section view.

    Parameters
    ----------
    shape:
        OpenCASCADE ``TopoDS_Shape`` to tessellate and section.
    plane_origin_mm:
        3D point ``(x, y, z)`` in mm lying on the section cutting plane.
    plane_normal:
        Non-zero 3D normal vector ``(nx, ny, nz)`` of the cutting plane.
    section_label:
        Section callout label (e.g. ``'A'`` renders ``SECTION A-A``).
    hatch_spacing_mm:
        Spacing between parallel cross-hatch lines in mm (must be > 0).
    hatch_angle_deg:
        Angle of cross-hatch lines in degrees (default ``45.0``).
    linear_deflection_mm:
        OCC ``BRepMesh_IncrementalMesh`` linear deflection in mm (must be > 0).
    """
    if shape is None:
        raise ValueError('shape must not be None.')

    defl = float(linear_deflection_mm)
    if not math.isfinite(defl) or defl <= 0.0:
        raise ValueError(f'linear_deflection_mm must be finite and > 0, got {linear_deflection_mm!r}.')

    spacing = float(hatch_spacing_mm)
    if not math.isfinite(spacing) or spacing <= 0.0:
        raise ValueError(f'hatch_spacing_mm must be finite and > 0, got {hatch_spacing_mm!r}.')

    angle = float(hatch_angle_deg)
    if not math.isfinite(angle):
        raise ValueError(f'hatch_angle_deg must be finite, got {hatch_angle_deg!r}.')

    label = str(section_label).strip()
    if not label:
        raise ValueError('section_label must be a non-empty string.')

    origin = tuple(float(v) for v in plane_origin_mm)
    normal = tuple(float(v) for v in plane_normal)
    if len(origin) != 3 or not all(math.isfinite(v) for v in origin):
        raise ValueError('plane_origin_mm must contain 3 finite numbers.')
    if len(normal) != 3 or not all(math.isfinite(v) for v in normal):
        raise ValueError('plane_normal must contain 3 finite numbers.')
    if math.sqrt(normal[0] ** 2 + normal[1] ** 2 + normal[2] ** 2) <= 1e-12:
        raise ValueError('plane_normal must be a non-zero vector.')

    from kenforma.additive.export_3mf_stl import tessellate_occ_shape
    from kenforma.drawing.section_detail import generate_mesh_section_view

    vertices, triangles = tessellate_occ_shape(shape, linear_deflection_mm=defl)
    sec = generate_mesh_section_view(
        vertices=vertices,
        triangles=triangles,
        plane_origin_mm=origin,
        plane_normal=normal,
        hatch_spacing_mm=spacing,
        hatch_angle_deg=angle,
        section_label=label,
    )
    return OCCSectionCutResult(
        section_label=sec.section_label,
        area_mm2=float(sec.area_mm2),
        segment_count=len(sec.segments_2d_mm),
        hatch_line_count=len(sec.hatch_lines_mm),
        svg=sec.to_svg(),
        triangle_count=int(len(triangles)),
    )
