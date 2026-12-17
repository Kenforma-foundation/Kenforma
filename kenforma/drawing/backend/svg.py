"""
kenforma.drawing.backend.svg
============================
The SVG backend for kenforma drawings. Hand-written SVG strings;
no external dependency.

The output is a single self-contained ``.svg`` file. Coordinates
are millimeters throughout — the SVG ``viewBox`` matches the sheet
in mm, the ``width``/``height`` attributes are in ``mm`` units, so
browsers and vector editors render the file at true size.

Engineering-convention Y (lower-left origin, Y up) is achieved via
a single outer ``<g transform="translate(0, sheet_h) scale(1, -1)">``.
Everything inside that group uses lower-left-origin mm coordinates.
Text and other backend output that needs to render right-side-up
locally re-flips with a nested ``scale(1, -1)`` (see the title-block
template for the pattern).

Backends accumulate ``self._lines`` (a list of strings) and dump at
finalize. Simple, fast, predictable for visual regression tests.

See ``docs/phase-d2-drawings-design.md`` §Commit 4.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

from kenforma.drawing.backend._backend_base import Backend
from kenforma.drawing.backend._styles import (
    categories_for_view,
    category_style,
    SHEET_OUTLINE_STYLE,
    fmt,
    view_group_style,
)
from kenforma.drawing.layout.title_block import (  # noqa: F401
    TITLE_BLOCK_HEIGHT_MM,
    TITLE_BLOCK_WIDTH_MM,
    load_template,
    render as render_template,
    slots_for_drawing,
    title_block_drawn_em,
    title_block_placed_runs,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing, Annotation
    from kenforma.drawing.sheet import Sheet
    from kenforma.drawing.view.orthographic import OrthographicView

logger = logging.getLogger(__name__)


# ── Constants ─────────────────────────────────────────────────────────────────

#: Title-block inset, mm. The sheet-format border's margin, so the
#: block sits on the inside of the border rather than across it.
#: Width and height come from ``layout/title_block.py``.
from kenforma.drawing.layout.sheet_format import (  # noqa: E402
    DEFAULT_MARGIN_MM as TITLE_BLOCK_MARGIN_MM,
)


def _svg_sheet_font() -> str:
    from kenforma.drawing.backend._styles import SHEET_FONT_FAMILY
    return SHEET_FONT_FAMILY


# ── SVGBackend ────────────────────────────────────────────────────────────────

class SVGBackend(Backend):
    """Render a Drawing to a single SVG file."""

    #: Backend identifier used by the symbol registry in
    #: ``annotation/_symbols.py`` to pick the right glyph for cross-
    #: backend characters like the diameter sign.
    name: str = 'svg'

    def __init__(self):
        self._lines: list = []
        self._sheet_height_mm: float = 0.0
        self._detail_clip_seq: int = 0

    # ── begin_drawing ────────────────────────────────────────────────────────

    def begin_drawing(self, drawing: 'Drawing', out_path: Path) -> None:
        """Open the SVG document and the outer Y-flip group."""
        self._lines = []
        self._detail_clip_seq = 0
        sheet = drawing.sheet
        self._sheet = sheet
        self._sheet_height_mm = sheet.height_mm
        w_s = fmt(sheet.width_mm)
        h_s = fmt(sheet.height_mm)

        self._lines.append('<?xml version="1.0" encoding="UTF-8"?>')
        self._lines.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{w_s}mm" height="{h_s}mm" '
            f'viewBox="0 0 {w_s} {h_s}">'
        )

        title = drawing.metadata.title or '(untitled drawing)'
        self._lines.append(f'  <title>{_xml_escape(title)}</title>')
        self._lines.append(
            f'  <desc>Kenforma drawing — {drawing.sheet.scale} '
            f'{drawing.sheet.projection}.</desc>'
        )

        # Outer Y-flip group — engineering convention inside this.
        self._lines.append(
            f'  <g transform="translate(0,{h_s}) scale(1,-1)">'
        )

    # ── render_sheet ─────────────────────────────────────────────────────────

    def render_sheet(self, sheet: 'Sheet') -> None:
        """Sheet outline as a thin rectangle."""
        style = SHEET_OUTLINE_STYLE
        self._lines.append(
            f'    <rect x="0" y="0" '
            f'width="{fmt(sheet.width_mm)}" height="{fmt(sheet.height_mm)}" '
            f'fill="{style["fill"]}" stroke="{style["stroke"]}" '
            f'stroke-width="{fmt(style["stroke_width"])}"/>'
        )

    # ── render_view ──────────────────────────────────────────────────────────

    def render_view(self, view: 'OrthographicView') -> None:
        """Render one orthographic view's projected geometry.

        Triggers the view's HLR pipeline (lazy — cached on view) and
        emits each polyline category as an SVG ``<g>`` styled per
        Y14.2. The view's local coordinates (HLR output, in view-frame
        mm) are translated to ``view.pos`` on the sheet.

        Positioning: ``view.pos`` is the **sheet position where the
        projected geometry's bbox center lands.** The view group is
        translated to that point, then the geometry inside is centered
        on the bbox center so the math works out.

        Scale: ``view.scale`` if set, else ``drawing.sheet.scale_ratio``
        — but the latter we don't have direct access to from here; the
        backend uses ``view.scale or 1.0`` since global sheet scale is
        a D3+ concern. D2 ships with views drawn at 1:1 to whatever
        OCC produced.
        """
        data = view.hidden_line_data()
        if data.bbox is None:
            # No visible geometry — emit nothing for this view.
            return

        xmin, ymin, xmax, ymax = data.bbox
        # Center of the projected bbox in view-local coords.
        bx = (xmin + xmax) / 2.0
        by = (ymin + ymax) / 2.0
        px, py = view.pos
        scale = view.effective_scale

        from kenforma.drawing.view.detail import DetailView
        is_detail = isinstance(view, DetailView)
        clip_id = ''
        r_sheet = 0.0
        if is_detail:
            self._detail_clip_seq += 1
            clip_id = f'detail-clip-{self._detail_clip_seq}'
            r_sheet = float(view.radius_3d) * scale
            self._lines.append('    <defs>')
            self._lines.append(f'      <clipPath id="{clip_id}">')
            self._lines.append(
                f'        <circle cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(r_sheet)}"/>'
            )
            self._lines.append('      </clipPath>')
            self._lines.append('    </defs>')
            self._lines.append(
                f'    <g class="detail-view" clip-path="url(#{clip_id})">'
            )

        # Open a group at the view's sheet position, then a nested
        # group that scales and centers the view-local geometry.
        # transform applies right-to-left:
        #   translate(px, py)   — move to view's sheet position
        #   scale(scale)        — apply view scale (1.0 default)
        #   translate(-bx, -by) — center view-local bbox at origin
        self._lines.append(
            f'    <g class="view" '
            f'transform="translate({fmt(px)},{fmt(py)}) '
            f'scale({fmt(scale)}) '
            f'translate({fmt(-bx)},{fmt(-by)})">'
        )

        for category in categories_for_view(view):
            polylines = getattr(data, category, None)
            if not polylines:
                continue
            style = view_group_style(
                category_style(category, getattr(self, '_sheet', None)),
                scale,
            )
            dash_attr = ''
            if style['dasharray']:
                dash_attr = f' stroke-dasharray="{style["dasharray"]}"'
            # Sheet-mm stroke and dash, divided by the view scale so
            # the group's ``scale(s)`` leaves the paper weight and
            # period unchanged. Do not use ``vector-effect``: it
            # does not scale the dash, and some rasterisers ignore it.
            self._lines.append(
                f'      <g class="{category}" '
                f'stroke="{style["stroke"]}" '
                f'stroke-width="{fmt(style["stroke_width"])}" '
                f'fill="none" stroke-linecap="round" '
                f'stroke-linejoin="round"{dash_attr}>'
            )
            for polyline in polylines:
                path_d = _polyline_to_path_d(polyline)
                if path_d:
                    self._lines.append(f'        <path d="{path_d}"/>')
            self._lines.append('      </g>')

        # ── SectionView hatching pass ────────────────────────────────────
        # If this is a SectionView with hatching enabled, draw hatching
        # lines on each cut face. The hatching lives inside the view
        # group so it inherits the same translate/scale/centre transform
        # stack as the HLR output. Hatching density is scale-invariant
        # by engineering convention: spacing is in drawing-mm, but
        # we're inside a scale(s) wrapper, so we divide spacing by s
        # before passing to the generator so the rendered density is
        # exactly hatch_spacing_mm regardless of view scale.
        from kenforma.drawing.view.section import SectionView
        if isinstance(view, SectionView) and view.hatch_enabled:
            self._render_section_hatching(view, scale)

        self._lines.append('    </g>')
        if is_detail:
            self._lines.append('    </g>')
            self._lines.append(
                f'    <circle class="detail-boundary" cx="{fmt(px)}" cy="{fmt(py)}" '
                f'r="{fmt(r_sheet)}" fill="none" stroke="#000000" stroke-width="0.35"/>'
            )

        # Caption sits in sheet mm, outside the view's scale() group,
        # so a half-scale view still gets a 4 mm SECTION A-A / DETAIL A.
        if isinstance(view, SectionView):
            self._render_section_label(view)
        if is_detail:
            self._render_detail_label(view)

    def _render_section_hatching(self, view, scale: float) -> None:
        """Emit hatching line segments inside the current view group.

        Called from ``render_view`` for ``SectionView`` instances with
        ``hatch_enabled``. Walks ``view.cut_face_polylines_2d()`` —
        triggers HLR if not already cached — and generates parallel
        hatching segments per face, then emits them as SVG paths.

        Hatching spacing is interpreted in drawing-mm (post-scale),
        not view-frame mm (pre-scale). The view group is wrapped in
        ``scale(s)``, so to get a rendered spacing of
        ``view.hatch_spacing_mm`` we must request a spacing of
        ``hatch_spacing_mm / s`` in view-frame mm. This keeps the
        cross-hatching at a constant visual density independent of
        the view's scale, which is the engineering-drawing convention.

        Style: thin black solid lines per Y14.2 §6.3.4.
        """
        from kenforma.drawing.view._hatching import (
            HATCH_LINE_WIDTH_MM, generate_hatch_segments,
        )

        cut_regions = view.cut_face_regions_2d()
        if not cut_regions:
            return

        # Convert drawing-mm spacing to view-frame mm. The view group
        # wraps everything in scale(s), so a 2mm-rendered hatching line
        # corresponds to 2/s mm in view-frame.
        if scale <= 0:
            return
        effective_spacing = view.hatch_spacing_mm / scale

        self._lines.append(
            f'      <g class="hatching" '
            f'stroke="black" '
            f'stroke-width="{fmt(HATCH_LINE_WIDTH_MM / scale)}" '
            f'fill="none" stroke-linecap="butt">'
        )
        for polygon, holes in cut_regions:
            try:
                segments = generate_hatch_segments(
                    polygon,
                    holes=holes,
                    angle_deg=view.hatch_angle_deg,
                    spacing_mm=effective_spacing,
                )
            except ValueError:
                # Degenerate polygon (< 3 vertices, or bad spacing) —
                # skip this face. Should not happen in practice; the
                # cut-face identifier filters degenerate faces upstream.
                continue
            for (p0, p1) in segments:
                self._lines.append(
                    f'        <line x1="{fmt(p0[0])}" y1="{fmt(p0[1])}" '
                    f'x2="{fmt(p1[0])}" y2="{fmt(p1[1])}"/>'
                )
        self._lines.append('      </g>')

    def _render_section_label(self, view) -> None:
        """Emit the cutting plane and ``SECTION A-A``, or neither."""
        from kenforma.drawing.view.section import draw_cutting_plane
        draw_cutting_plane(self, view)
        self._render_view_caption(view, 'section-label')

    def _render_detail_label(self, view) -> None:
        """Emit ``DETAIL A`` under the view, in sheet millimetres."""
        self._render_view_caption(view, 'detail-label')

    def _render_view_caption(self, view, css_class: str) -> None:
        """Emit a view title under the view, in sheet millimetres."""
        from kenforma.drawing.layout.lead_rulings import caption_emit_lines

        lines = caption_emit_lines(view)
        if not lines:
            return
        x, y, _text, _size = lines[0]
        self._lines.append(
            f'    <g class="{css_class}" '
            f'transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
        )
        for _x, line_y, text, size in lines:
            self._lines.append(
                f'      <text x="0" y="{fmt(y - line_y)}" text-anchor="middle" '
                f'font-family="{_svg_sheet_font()}" '
                f'font-size="{fmt(size)}" '
                f'font-weight="bold">'
                f'{_xml_escape(text)}</text>'
            )
        self._lines.append('    </g>')

    # ── render_annotation ───────────────────────────────────────────────────

    def render_annotation(self, annotation, drawing: 'Drawing') -> None:
        """Render a single annotation.

        An annotation type with no ``render`` method raises
        ``AnnotationUnsupported`` rather than returning quietly, so it
        is recorded as a skip like any other.

        The failure modes that cost one annotation rather than the
        drawing — an unimplemented renderer, an anchor whose face
        doesn't project in the view — are caught by ``Backend.render``,
        which is shared with every other backend. This method used to
        catch them itself, which is why the same bad anchor produced a
        silent skip here and a dead render in PDF.
        """
        from kenforma.drawing.backend._backend_base import AnnotationUnsupported

        render_method = getattr(annotation, 'render', None)
        if render_method is None or not callable(render_method):
            raise AnnotationUnsupported(
                f'{type(annotation).__name__} has no render() method, so the '
                f'SVG backend cannot draw it.'
            )
        render_method(self, drawing)

    def note_skipped_annotation(self, skip) -> None:
        """Leave a placeholder comment where the annotation would have been.

        Second channel alongside the log: logging can be reconfigured
        out from under a caller, the file on disk cannot.
        """
        self.emit_line(
            f'    <!-- skipped {skip.annotation_type}: '
            f'{_xml_escape(skip.reason)} -->'
        )

    # ── render_title_block ──────────────────────────────────────────────────

    def render_title_block(self, drawing: 'Drawing') -> None:
        """Substitute slots into the title-block template and place it
        in the lower-right corner of the sheet."""
        sheet = drawing.sheet
        template_path = sheet.title_block
        if not template_path.is_file():
            # No template — silently skip (the user explicitly opted
            # out by pointing at a nonexistent path).
            return

        try:
            template_text = load_template(template_path)
        except OSError:
            return

        slots = slots_for_drawing(drawing, backend_name=self.name)
        runs = title_block_placed_runs(
            drawing, backend_name=self.name, slots=slots)
        # XML-escape every slot value before substitution so user-provided
        # strings (titles, notes, drawing numbers) can't break the SVG.
        escaped_slots = {k: (_xml_escape(v) if isinstance(v, str) else v)
                         for k, v in slots.items()}
        filled = render_template(template_text, escaped_slots)
        filled = _apply_fitted_title_runs(filled, runs)

        from kenforma.drawing.layout.sheet_format import title_block_origin
        tx, ty = title_block_origin(sheet)
        self._lines.append(
            f'    <g class="title-block-wrapper" '
            f'transform="translate({fmt(tx)},{fmt(ty)})">'
        )
        # Indent the template content by 6 spaces for readability;
        # purely cosmetic since SVG ignores whitespace between tags.
        for line in filled.splitlines():
            if line.strip():
                self._lines.append('      ' + line)
        self._lines.append('    </g>')

    # ── finalize ────────────────────────────────────────────────────────────

    def finalize(self, out_path: Path) -> None:
        """Close the outer Y-flip group and the SVG root, write to disk."""
        self._lines.append('  </g>')
        self._lines.append('</svg>')
        out_path.write_text('\n'.join(self._lines) + '\n', encoding='utf-8')

    # ── Helpers shared with annotation renderers (Commit 5) ──────────────────

    def emit_line(self, line: str) -> None:
        """Append a raw line to the SVG output. Used by annotation
        ``render`` methods to add their own elements between sheet
        and title block. The line is appended at the current
        nesting level (inside the outer Y-flip group)."""
        self._lines.append(line)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _polyline_to_path_d(polyline: list) -> str:
    """Convert a polyline ``[(x, y), ...]`` into an SVG path ``d`` string.

    Returns empty string for degenerate polylines (<2 points), which
    the caller filters out.
    """
    if not polyline or len(polyline) < 2:
        return ''
    parts = []
    for i, (x, y) in enumerate(polyline):
        cmd = 'M' if i == 0 else 'L'
        parts.append(f'{cmd} {fmt(x)} {fmt(y)}')
    return ' '.join(parts)


_TITLE_GROUP_RE = re.compile(
    r'(<g transform="translate\((-?[\d.]+), *(-?[\d.]+)\) '
    r'scale\(1, *-1\)">)(.*?)(</g>)',
    re.DOTALL,
)
_TITLE_TEXT_RE = re.compile(
    r'<text x="0" y="(-?[\d.]+)" font-size="([\d.]+)"([^>]*)>(.*?)</text>',
    re.DOTALL,
)


def _apply_fitted_title_runs(fragment: str, runs) -> str:
    """Write the shared placement into the template's text nodes.

    A nominal line is patched with the same ``y``, ``font-size`` and
    body the template already has, so the bytes do not move. A shrunk
    line changes ``font-size``. A second line is inserted in the same
    group, at the baseline the placement chose. A run whose nominal
    point matches no text node is logged: a custom template that does
    not use these coordinates would otherwise skip the fit and
    disagree with PDF, LaTeX and DXF.
    """
    grouped = {}
    for run in runs:
        key = (round(float(run.nominal_x), 3),
               round(float(run.nominal_baseline), 3))
        grouped.setdefault(key, []).append(run)

    def _patch(tag, run, group_top, old_body):
        local_y = fmt(group_top - run.baseline)
        font = fmt(title_block_drawn_em(run.size_mm, capital=run.capital))
        body = _xml_escape(run.text)
        updated = re.sub(r'y="[^"]*"', f'y="{local_y}"', tag, count=1)
        updated = re.sub(
            r'font-size="[^"]*"', f'font-size="{font}"', updated, count=1)
        if body != old_body:
            # The body is typed text and may contain a backslash (a path,
            # a part number). A function replacement keeps re.sub from
            # reading it as an escape or a group reference.
            updated = re.sub(
                r'>.*?</text>', lambda _match: f'>{body}</text>', updated,
                count=1, flags=re.DOTALL)
        return updated

    def _new_tag(run, group_top, attrs):
        local_y = fmt(group_top - run.baseline)
        font = fmt(title_block_drawn_em(run.size_mm, capital=run.capital))
        body = _xml_escape(run.text)
        return (f'<text x="0" y="{local_y}" font-size="{font}"'
                f'{attrs}>{body}</text>')

    def _rewrite_body(gx, gy, body):
        pieces = []
        last = 0
        for match in _TITLE_TEXT_RE.finditer(body):
            pieces.append(body[last:match.start()])
            local_y = float(match.group(1))
            baseline = round(gy - local_y, 3)
            key = (round(gx, 3), baseline)
            fitted = grouped.get(key)
            tag = match.group(0)
            if not fitted:
                pieces.append(tag)
            else:
                pieces.append(_patch(tag, fitted[0], gy, match.group(4)))
                if len(fitted) > 1:
                    start = match.start()
                    line_start = body.rfind('\n', 0, start) + 1
                    indent = body[line_start:start]
                    for extra in fitted[1:]:
                        pieces.append(
                            '\n' + indent
                            + _new_tag(extra, gy, match.group(3)))
            last = match.end()
        pieces.append(body[last:])
        return ''.join(pieces)

    consumed = set()

    def _sub(match):
        gx = float(match.group(2))
        gy = float(match.group(3))
        body = match.group(4)
        for text_match in _TITLE_TEXT_RE.finditer(body):
            local_y = float(text_match.group(1))
            baseline = round(gy - local_y, 3)
            consumed.add((round(gx, 3), baseline))
        body = _rewrite_body(gx, gy, body)
        return match.group(1) + body + match.group(5)

    filled = _TITLE_GROUP_RE.sub(_sub, fragment)
    for key, fitted in grouped.items():
        if key in consumed:
            continue
        for run in fitted:
            logger.warning(
                'title block %s has no SVG text node at (%.3f, %.3f); '
                'the shared placement was not applied',
                run.name, run.nominal_x, run.nominal_baseline,
            )
    return filled


def _xml_escape(s) -> str:
    """Minimal XML attribute / text escaping.

    Handles ``&`` ``<`` ``>`` ``"``. Sufficient for everything that
    goes into the SVG via slots; the SVG path d-strings use only
    numeric characters and don't need escaping.
    """
    if s is None:
        return ''
    s = str(s)
    return (
        s.replace('&', '&amp;')
         .replace('<', '&lt;')
         .replace('>', '&gt;')
         .replace('"', '&quot;')
    )


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as SVG.

    Same signature as the PDF, DXF and DWG entry points: ``path`` plus
    ``strict`` and ``compile``. ``compile`` is only meaningful for the
    LaTeX backend; passing it here raises the same ``ValueError``
    ``Drawing.export`` raises.
    """
    return drawing.export(path, backend='svg', strict=strict, compile=compile)
