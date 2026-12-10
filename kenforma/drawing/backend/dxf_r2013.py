"""
kenforma.drawing.backend.dxf_r2013
==================================
DXF R2013 ASCII backend — ``backend='dxf2013'``.

R12 (``backend='dxf'``) stays exploded polylines. This writer uses
true ``DIMENSION`` entities, group 370 lineweights, named layers, and
``$INSUNITS`` 4 / ``$MEASUREMENT`` 1.
"""

from __future__ import annotations

import math
from pathlib import Path

from kenforma.drawing.annotation._dxf_helpers import (
    DXF_LINETYPE_HIDDEN,
    dxf2013_text_encode,
    dxf_draw_text,
    dxf_text_encode,
)
from kenforma.drawing.backend._styles import (
    DASH_HIDDEN,
    SHEET_OUTLINE_STYLE,
    categories_for_view,
    dxf2013_center_pattern,
    dxf2013_pattern_from_dash,
    dxf2013_phantom_pattern,
    r2013_lineweight_thin,
    r2013_lineweight_visible,
)
from kenforma.drawing.backend.dxf import DXFBackend, _dxf_pattern
from kenforma.drawing.layout.lead_rulings import cutting_plane_style_for
from kenforma.drawing.layout.sheet_format import format_for

_CATEGORY_LAYER = {
    'visible_sharp': 'VISIBLE',
    'visible_smooth': 'VISIBLE',
    'visible_outline': 'VISIBLE',
    'hidden_sharp': 'HIDDEN',
    'hidden_smooth': 'HIDDEN',
    'break_marks': 'VISIBLE',
    'break_marks_short': 'VISIBLE',
    'crop_outline': 'VISIBLE',
}

_CATEGORY_LINETYPE = {
    'visible_sharp': 'Continuous',
    'visible_smooth': 'Continuous',
    'visible_outline': 'Continuous',
    'hidden_sharp': 'HIDDEN',
    'hidden_smooth': 'HIDDEN',
}


# DXF HATCH group 92. Outer = external (1) | outermost (16). Hole = 0.
_HATCH_OUTER_PATH = 1 | 16
_HATCH_HOLE_PATH = 0


def _pattern_list(elements: tuple) -> list:
    total = sum(abs(float(part)) for part in elements)
    return [total, *[float(part) for part in elements]]


def _layers():
    visible = r2013_lineweight_visible()
    thin = r2013_lineweight_thin()
    return (
        ('VISIBLE', 'Continuous', visible),
        ('HIDDEN', 'HIDDEN', thin),
        ('CENTER', 'CENTER', thin),
        ('PHANTOM', 'PHANTOM', thin),
        ('CUTTING-PLANE', 'CUTTING-PLANE', visible),
        ('DIMENSIONS', 'Continuous', thin),
        ('HATCH', 'Continuous', thin),
        ('TEXT', 'Continuous', thin),
        ('TITLEBLOCK', 'Continuous', visible),
    )


def _category_lw() -> dict:
    visible = r2013_lineweight_visible()
    thin = r2013_lineweight_thin()
    return {
        'visible_sharp': visible,
        'visible_smooth': thin,
        'visible_outline': visible,
        'hidden_sharp': thin,
        'hidden_smooth': thin,
        'break_marks': thin,
        'break_marks_short': thin,
        'crop_outline': thin,
    }


def layer_for_annotation(annotation) -> str:
    """Layer for a non-DIMENSION annotation.

    Leader- and frame-bearing furniture goes on ``DIMENSIONS``. Notes
    and captions stay on ``TEXT``. A centreline axis stays on
    ``CENTER``; a centre mark is furniture and uses ``DIMENSIONS``.
    """
    from kenforma.drawing.annotation.balloon import Balloon
    from kenforma.drawing.annotation.centerline import Centerline
    from kenforma.drawing.annotation.datum_symbol import (
        DatumFeatureSymbol,
        DatumTarget,
    )
    from kenforma.drawing.annotation.gdt import (
        CompositeFrame,
        FeatureControlFrame,
    )
    from kenforma.drawing.annotation.hole_callout import HoleCallout

    if isinstance(annotation, Centerline):
        if getattr(annotation, 'kind', 'line') == 'mark':
            return 'DIMENSIONS'
        return 'CENTER'
    if isinstance(annotation, (
        Balloon,
        CompositeFrame,
        DatumFeatureSymbol,
        DatumTarget,
        FeatureControlFrame,
        HoleCallout,
    )):
        return 'DIMENSIONS'
    return 'TEXT'


class DXFR2013Backend(DXFBackend):
    """Render a Drawing to a single R2013 ASCII DXF file."""

    ascii_glyphs: bool = True
    encode_text = staticmethod(dxf2013_text_encode)

    def begin_drawing(self, drawing, out_path: Path) -> None:
        import ezdxf

        from kenforma.drawing.annotation._dxf2013_helpers import (
            STYLE_NAME,
            ensure_dimstyle,
            style_font_basename,
        )

        self.doc = ezdxf.new('R2013', setup=True)
        self.doc.header['$INSUNITS'] = 4
        self.doc.header['$MEASUREMENT'] = 1
        self.doc.header['$LWDISPLAY'] = 1
        self.modelspace = self.doc.modelspace()
        self._skip_notices = []
        self.dxf_layer = 'VISIBLE'
        self.dxf_lineweight = r2013_lineweight_visible()
        self._sheet = drawing.sheet

        font = style_font_basename()
        if STYLE_NAME in self.doc.styles:
            self.doc.styles.get(STYLE_NAME).dxf.font = font
        else:
            self.doc.styles.add(STYLE_NAME, font=font)
        if 'Standard' in self.doc.styles:
            self.doc.styles.get('Standard').dxf.font = font

        center = dxf2013_center_pattern(drawing.sheet)
        phantom = dxf2013_phantom_pattern(drawing.sheet)
        style = cutting_plane_style_for(drawing.sheet)
        cutting = dxf2013_pattern_from_dash(style.dash)
        if DXF_LINETYPE_HIDDEN not in self.doc.linetypes:
            self.doc.linetypes.add(
                DXF_LINETYPE_HIDDEN,
                pattern=_dxf_pattern(DASH_HIDDEN),
                description='Hidden line (kenforma _styles DASH_HIDDEN)')
        self._replace_linetype(
            'CENTER', center,
            'CENTRELINE_RULES.chain_dash')
        self._replace_linetype(
            'PHANTOM', phantom,
            'ISO 128-2:2022 05.1; Table 4 dot not verified, encoded 0')
        self._replace_linetype(
            'CUTTING-PLANE', cutting,
            f'cutting_plane_style_for {style.standard}')
        if _sheet_is_inch(drawing.sheet):
            self.doc.linetypes.get('PHANTOM').dxf.description = (
                'ASME Y14.2 clause 4.12 transcribed PHANTOM')

        for name, linetype, weight in _layers():
            if name in self.doc.layers:
                layer = self.doc.layers.get(name)
                layer.dxf.linetype = linetype
                layer.dxf.lineweight = weight
            else:
                self.doc.layers.add(
                    name, linetype=linetype, lineweight=weight)

        ensure_dimstyle(self, drawing)

    def _replace_linetype(self, name: str, elements: tuple, description: str) -> None:
        pattern = _pattern_list(elements)
        if name in self.doc.linetypes:
            self.doc.linetypes.remove(name)
        self.doc.linetypes.add(name, pattern=pattern, description=description)

    def render_sheet(self, sheet) -> None:
        self.dxf_layer = 'TITLEBLOCK'
        self.dxf_lineweight = r2013_lineweight_visible()
        w, h = sheet.width_mm, sheet.height_mm
        self._add_lwpolyline(
            [(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)],
            close=True,
            linetype='Continuous',
            lineweight=int(round(SHEET_OUTLINE_STYLE['stroke_width'] * 100)),
        )

    def render_view(self, view) -> None:
        data = view.hidden_line_data()
        if data.bbox is None:
            return

        scale = view.effective_scale
        to_sheet = view.to_sheet

        for category in categories_for_view(view):
            polylines = getattr(data, category, None)
            if not polylines:
                continue
            layer = _CATEGORY_LAYER.get(category, 'VISIBLE')
            linetype = _CATEGORY_LINETYPE.get(category, 'Continuous')
            lineweight = _category_lw().get(category, r2013_lineweight_visible())
            self.dxf_layer = layer
            self.dxf_lineweight = lineweight

            for polyline in polylines:
                curve = getattr(polyline, 'curve', None)
                kind = getattr(curve, 'kind', None)
                attribs = {
                    'layer': layer,
                    'linetype': linetype,
                    'lineweight': lineweight,
                }
                if kind == 'circle':
                    radius = curve.radius * scale
                    if radius <= 0:
                        continue
                    centre = to_sheet(curve.center)
                    self.modelspace.add_circle(
                        (centre[0], centre[1]),
                        radius,
                        dxfattribs=attribs)
                    continue
                if kind == 'arc':
                    radius = curve.radius * scale
                    if radius <= 0:
                        continue
                    centre = to_sheet(curve.center)
                    self.modelspace.add_arc(
                        (centre[0], centre[1]),
                        radius,
                        curve.start_angle, curve.end_angle,
                        dxfattribs=attribs)
                    continue
                if kind == 'line':
                    a, b = to_sheet(curve.start), to_sheet(curve.end)
                    self.modelspace.add_line(a, b, dxfattribs=attribs)
                    continue
                if kind == 'ellipse':
                    if self._add_ellipse(curve, scale, to_sheet, attribs):
                        continue
                if kind == 'spline':
                    if self._add_spline(curve, to_sheet, attribs):
                        continue
                points = [to_sheet(p) for p in polyline]
                self._add_lwpolyline(
                    points, close=False, linetype=linetype,
                    lineweight=lineweight)

        from kenforma.drawing.view.detail import DetailView
        from kenforma.drawing.view.section import SectionView
        if isinstance(view, SectionView) and view.hatch_enabled:
            self._render_section_hatching(view, scale, to_sheet)
        if isinstance(view, SectionView):
            self._render_section_label(view)
        if isinstance(view, DetailView):
            self._render_detail_label(view)

    def _add_ellipse(self, curve, scale: float, to_sheet, attribs) -> bool:
        """True ``ELLIPSE`` from HLR identity. Invalid data is skipped.

        ``major_axis`` goes through ``to_sheet`` as a vector — the same
        linear map (scale and any view rotation) as the centre — not a
        raw ``major * scale``.
        """
        del scale
        centre = getattr(curve, 'center', None)
        major = getattr(curve, 'major_axis', None)
        ratio = float(getattr(curve, 'ratio', 0.0) or 0.0)
        if centre is None or major is None or ratio <= 0.0:
            return False
        cx, cy = to_sheet(centre)
        tip = to_sheet((centre[0] + major[0], centre[1] + major[1]))
        mx, my = tip[0] - cx, tip[1] - cy
        if math.hypot(mx, my) <= 0.0:
            return False
        params = {}
        start = getattr(curve, 'start_param', None)
        end = getattr(curve, 'end_param', None)
        if start is not None and end is not None:
            params['start_param'] = float(start)
            params['end_param'] = float(end)
        self.modelspace.add_ellipse(
            (cx, cy), (mx, my), ratio, dxfattribs=attribs, **params)
        return True

    def _add_spline(self, curve, to_sheet, attribs) -> bool:
        """True ``SPLINE`` from HLR identity. Invalid data is skipped."""
        poles = getattr(curve, 'control_points', None) or ()
        degree = int(getattr(curve, 'degree', 0) or 0)
        if len(poles) < 2 or degree < 1:
            return False
        points = [to_sheet(p) for p in poles]
        knots = list(getattr(curve, 'knots', None) or ())
        weights = getattr(curve, 'weights', None)
        entity = self.modelspace.add_spline(dxfattribs=attribs)
        entity.control_points = points
        entity.dxf.degree = degree
        if getattr(curve, 'periodic', False):
            try:
                entity.dxf.flags = int(entity.dxf.flags) | 2
            except Exception:
                pass
        if knots:
            entity.knots = knots
        if weights:
            entity.weights = list(weights)
        return True

    def _add_lwpolyline(self, points, *, close: bool, linetype: str,
                        lineweight: int) -> None:
        pts = [(float(x), float(y)) for x, y in points]
        if len(pts) < 2:
            return
        self.modelspace.add_lwpolyline(
            pts, close=close,
            dxfattribs={
                'layer': self.dxf_layer,
                'linetype': linetype,
                'lineweight': lineweight,
            })

    def _render_section_hatching(self, view, scale: float, to_sheet) -> None:
        if scale <= 0:
            return
        cut_regions = view.cut_face_regions_2d()
        if not cut_regions:
            return
        import math

        from kenforma.drawing.view._hatching import (
            DEFAULT_HATCH_SPACING_MM, hatch_fill_plan,
        )

        raw_spacing = getattr(view, 'hatch_spacing_mm', None)
        spacing = float(DEFAULT_HATCH_SPACING_MM
                        if raw_spacing is None else raw_spacing)
        if spacing <= 0:
            spacing = float(DEFAULT_HATCH_SPACING_MM)
        raw_angle = getattr(view, 'hatch_angle_deg', None)
        preferred = 45.0 if raw_angle is None else float(raw_angle)
        self.dxf_layer = 'HATCH'
        self.dxf_lineweight = r2013_lineweight_thin()
        for polygon, holes in cut_regions:
            # Same angle and thin-wall fill the SVG/PDF strokes use
            # (#4212): hatch_fill_plan is generate_hatch_segments' own
            # body-wide angle and thin-wall quads, in view-frame mm.
            angle, quads = hatch_fill_plan(
                polygon, holes, preferred, spacing / scale)
            rad = math.radians(angle)
            offset = (-math.sin(rad) * spacing, math.cos(rad) * spacing)
            outer = [to_sheet(p) for p in polygon]
            hatch = self.modelspace.add_hatch(
                dxfattribs={'layer': 'HATCH', 'lineweight': r2013_lineweight_thin()})
            # Group 41 is the spacing. The definition line uses the same
            # sheet-mm offset; do not pass definition= here or ezdxf
            # would scale it by group 41 a second time.
            hatch.set_pattern_fill(
                'USER', angle=angle, scale=spacing, style=0, pattern_type=0)
            hatch.set_pattern_definition([
                [angle, (0.0, 0.0), offset, []],
            ])
            # Group 92: bit 0 external, bit 4 outermost. A hole is the
            # default (neither bit). ezdxf ORs the polyline bit.
            hatch.paths.add_polyline_path(
                outer, is_closed=True, flags=_HATCH_OUTER_PATH)
            for hole in holes or ():
                hatch.paths.add_polyline_path(
                    [to_sheet(p) for p in hole],
                    is_closed=True, flags=_HATCH_HOLE_PATH)
            for quad in quads:
                solid = self.modelspace.add_hatch(
                    dxfattribs={'layer': 'HATCH',
                                'lineweight': r2013_lineweight_thin()})
                solid.set_solid_fill(style=0)
                solid.paths.add_polyline_path(
                    [to_sheet(p) for p in quad], is_closed=True,
                    flags=_HATCH_OUTER_PATH)

    def _render_section_label(self, view) -> None:
        from kenforma.drawing.view.section import (
            _chain_strokes,
            cutting_plane_geometry,
        )

        geom = cutting_plane_geometry(view)
        if geom is None:
            self._render_view_caption(view)
            return
        style = geom['style']
        chain = geom['segments'][0]
        ticks = geom.get('arrows') or geom['segments'][1:]
        texts = geom['texts']
        self.dxf_layer = 'CUTTING-PLANE'
        self.dxf_lineweight = int(round(style.width_mm * 100))
        strokes = _chain_strokes(chain, style)
        chain_entity = None
        for (a, b), width, dash in strokes:
            attribs = {
                'layer': 'CUTTING-PLANE',
                'lineweight': int(round(width * 100)),
            }
            if dash:
                attribs['linetype'] = 'CUTTING-PLANE'
                chain_entity = self.modelspace.add_line(a, b, dxfattribs=attribs)
            else:
                attribs['linetype'] = 'Continuous'
                self.modelspace.add_line(a, b, dxfattribs=attribs)
        if chain_entity is None:
            # ASME: one thick phantom stroke is the chain.
            a, b = chain
            self.modelspace.add_line(
                a, b,
                dxfattribs={
                    'layer': 'CUTTING-PLANE',
                    'linetype': 'CUTTING-PLANE',
                    'lineweight': int(round(style.width_mm * 100)),
                })
        for (a, b) in ticks:
            self.modelspace.add_line(
                a, b,
                dxfattribs={
                    'layer': 'CUTTING-PLANE',
                    'linetype': 'Continuous',
                    'lineweight': int(round(style.end_width_mm * 100)),
                })
        self.dxf_layer = 'TEXT'
        for x, y, text in texts:
            dxf_draw_text(self, x, y, text, size=3.0, anchor='middle')
        self._render_view_caption(view)

    def _render_view_caption(self, view) -> None:
        args = view.label_draw_args()
        if args is None:
            return
        self.dxf_layer = 'TEXT'
        x, y, text, size = args
        dxf_draw_text(self, x, y, dxf_text_encode(text),
                      size=size, anchor='middle', bold=True)

    def render_annotation(self, annotation, drawing) -> None:
        from kenforma.drawing.annotation._dxf2013_helpers import emit_dimension
        from kenforma.drawing.annotation.centerline import Centerline
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        if emit_dimension(self, annotation, drawing):
            return
        if isinstance(annotation, Centerline):
            self._render_centerline(annotation, drawing)
            return
        render_dxf = getattr(annotation, 'render_dxf', None)
        if render_dxf is None:
            raise AnnotationUnsupported(
                f'{type(annotation).__name__} has no render_dxf() method, so '
                f'the R2013 DXF backend cannot draw it.')
        self.dxf_layer = layer_for_annotation(annotation)
        self.dxf_lineweight = r2013_lineweight_thin()
        render_dxf(self, drawing)

    def draw_phantom_stroke(self, a, b) -> None:
        """A PHANTOM-layer stroke. Fold lines and check 3 use this."""
        self.dxf_layer = 'PHANTOM'
        self.dxf_lineweight = r2013_lineweight_thin()
        self.modelspace.add_line(
            a, b,
            dxfattribs={
                'layer': 'PHANTOM',
                'linetype': 'PHANTOM',
                'lineweight': r2013_lineweight_thin(),
            })

    def _render_centerline(self, annotation, drawing) -> None:
        layer = layer_for_annotation(annotation)
        self.dxf_layer = layer
        self.dxf_lineweight = r2013_lineweight_thin()
        for (a, b) in annotation.segments(drawing, self):
            self.modelspace.add_line(
                a, b,
                dxfattribs={
                    'layer': layer,
                    'linetype': 'CENTER',
                    'lineweight': r2013_lineweight_thin(),
                })

    def render_title_block(self, drawing) -> None:
        self.dxf_layer = 'TITLEBLOCK'
        self.dxf_lineweight = r2013_lineweight_visible()
        super().render_title_block(drawing)

    def finalize(self, out_path: Path) -> None:
        if self.doc is None:
            raise RuntimeError('DXFR2013Backend.finalize called before '
                               'begin_drawing.')
        self.dxf_layer = 'TEXT'
        self._draw_skip_notice()
        self.doc.saveas(str(out_path))
        self.doc = None
        self.modelspace = None


def _sheet_is_inch(sheet) -> bool:
    unit = (format_for(sheet).linear_unit or 'MM').strip().upper()
    return unit in ('IN', 'INCH', 'INCHES')


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as R2013 DXF."""
    return drawing.export(
        path, backend='dxf2013', strict=strict, compile=compile)
