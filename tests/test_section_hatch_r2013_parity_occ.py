"""#4212 follow-ups: DXF R2013 hatch parity, and SVG/PDF export pins.

#4212 gave the SVG, PDF, LaTeX and R12 DXF strokes one body-wide hatch
angle (15° on Andrew's #4209 branch manifold) and a solid fill on the
1 mm branch walls. The R2013 backend writes a pattern ``HATCH`` instead
of strokes and still wrote the view's 45° with no fill. These pins hold
R2013 to the stroke backends, and pin the stroke backends' own export
output (FU3: the #4209 export pin passed on main without asserting
either the angle or the fill).
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.view._hidden_line import _occ_available

pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_available(),
        reason='pythonocc-core is required for section OCC paths.',
    ),
]

from kenforma.drawing.view.section import SectionView
from tests.test_section_fused_branch_tubes_occ import (
    CLOCKS_DEG,
    _branch_xy,
    _in_material,
    _point_in_polygon,
    make_branch_manifold,
    make_plain_tube,
)

#: The body-wide angle #4212 ruled for the #4209 manifold.
BODY_ANGLE_DEG = 15.0
#: Branch wall mid-thickness: OD 13 / ID 11, so r = 6.0 either side.
WALL_PERP_MM = 6.0


def _drawing(part, scale='1:1'):
    from kenforma.drawing.document import Drawing, DrawingMetadata
    from kenforma.drawing.sheet import Sheet

    drawing = Drawing(
        sheet=Sheet.B(scale=scale),
        metadata=DrawingMetadata(title='4212 parity'),
    )
    view = drawing.view(SectionView(
        part=part,
        projection='top',
        cutting_plane_point=(0.0, 0.0, 0.0),
        cutting_plane_normal=(0.0, 0.0, 1.0),
        pos=(180.0, 150.0),
    ))
    return drawing, view


def _wall_points():
    return [_branch_xy(ang, 50.0, side * WALL_PERP_MM)
            for ang in CLOCKS_DEG for side in (-1.0, 1.0)]


def _dir_deg(x0, y0, x1, y1) -> float:
    return math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0


def _delta(a, b) -> float:
    d = abs((a - b) % 180.0)
    return min(d, 180.0 - d)


def _dist_to_segment(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / span))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _r2013_hatches(drawing, tmp_path, name):
    ezdxf = pytest.importorskip('ezdxf')
    path = tmp_path / name
    drawing.export(str(path), backend='dxf2013')
    doc = ezdxf.readfile(str(path))
    pattern, solid = [], []
    for hatch in doc.modelspace().query('HATCH'):
        if hatch.dxf.solid_fill:
            solid.append(hatch)
        else:
            pattern.append(hatch)
    return pattern, solid


def _outer_vertices(hatch):
    path = hatch.paths[0]
    return [(float(v[0]), float(v[1])) for v in path.vertices]


@pytest.fixture(scope='module')
def manifold():
    drawing, view = _drawing(make_branch_manifold())
    view.hidden_line_data()
    return drawing, view


class TestR2013HatchParity:

    def test_pattern_angle_is_the_body_angle(self, manifold, tmp_path):
        drawing, _view = manifold
        pattern, _solid = _r2013_hatches(drawing, tmp_path, 'm.dxf')
        assert pattern, 'R2013 export wrote no pattern HATCH'
        angles = sorted({round(float(h.dxf.pattern_angle), 6)
                         for h in pattern})
        assert angles == [BODY_ANGLE_DEG], (
            f'R2013 pattern angle {angles}, SVG/PDF strokes use the '
            f'body-wide {BODY_ANGLE_DEG}°'
        )
        for hatch in pattern:
            (line,) = hatch.pattern.lines
            assert _delta(float(line.angle), BODY_ANGLE_DEG) < 1e-6, (
                f'R2013 pattern definition line at {line.angle}°'
            )

    def test_thin_branch_walls_are_solid_filled(self, manifold, tmp_path):
        drawing, view = manifold
        _pattern, solid = _r2013_hatches(drawing, tmp_path, 'm.dxf')
        quads = [_outer_vertices(h) for h in solid]
        for wall in _wall_points():
            target = view.to_sheet(wall)
            assert any(_point_in_polygon(q, target) for q in quads), (
                f'R2013 export leaves the 1 mm branch wall at view '
                f'{wall} unfilled (no SOLID HATCH covers it)'
            )

    def test_solid_fill_stays_in_material(self, manifold, tmp_path):
        drawing, view = manifold
        _pattern, solid = _r2013_hatches(drawing, tmp_path, 'm.dxf')
        assert solid, 'R2013 export wrote no SOLID HATCH'
        regions = [([view.to_sheet(p) for p in outer],
                    [[view.to_sheet(p) for p in h] for h in holes])
                   for outer, holes in view.cut_face_regions_2d()]
        for hatch in solid:
            quad = _outer_vertices(hatch)
            for u in (0.1, 0.5, 0.9):
                for w in (0.1, 0.5, 0.9):
                    p0, p1, p2, p3 = quad[:4]
                    x = ((1 - w) * ((1 - u) * p0[0] + u * p1[0])
                         + w * ((1 - u) * p3[0] + u * p2[0]))
                    y = ((1 - w) * ((1 - u) * p0[1] + u * p1[1])
                         + w * ((1 - u) * p3[1] + u * p2[1]))
                    assert _in_material(regions, (x, y)), (
                        f'R2013 SOLID HATCH covers non-material at {(x, y)}'
                    )

    def test_plain_tube_unchanged(self, tmp_path):
        drawing, view = _drawing(make_plain_tube())
        view.hidden_line_data()
        pattern, solid = _r2013_hatches(drawing, tmp_path, 't.dxf')
        assert pattern and not solid, (
            f'plain tube: {len(pattern)} pattern / {len(solid)} solid hatches'
        )
        assert {round(float(h.dxf.pattern_angle), 6) for h in pattern} == {
            45.0}


    def test_fill_threshold_follows_view_scale(self, tmp_path):
        """At 4:1 a 1 mm wall is 4 mm on paper: two hatch lines fit.

        The stroke backends test wall thickness against the view-frame
        spacing (2 mm / 4 = 0.5 mm), so they do not fill it; R2013 must
        not either.
        """
        drawing, view = _drawing(make_branch_manifold(), scale='4:1')
        view.hidden_line_data()
        pattern, solid = _r2013_hatches(drawing, tmp_path, 'm4.dxf')
        assert pattern
        assert not solid, (
            f'R2013 at 4:1 wrote {len(solid)} SOLID HATCH on walls the '
            f'SVG/PDF strokes leave as plain hatching'
        )


class TestStrokeExportPins:
    """FU3: the #4209 export pin, asserting angle and fill on the file."""

    @staticmethod
    def _check(segments, label):
        assert segments, f'{label} export has no hatch strokes'
        bad = [s for s in segments
               if _delta(_dir_deg(*s[0], *s[1]), BODY_ANGLE_DEG) > 0.5]
        assert not bad, (
            f'{label}: {len(bad)}/{len(segments)} hatch strokes are not '
            f'at the body angle {BODY_ANGLE_DEG}°, e.g. {bad[:2]}'
        )
        for wall in _wall_points():
            near = [s for s in segments
                    if _dist_to_segment(wall, s[0], s[1]) <= 0.5]
            assert len(near) >= 3, (
                f'{label}: only {len(near)} strokes within 0.5 mm of the '
                f'1 mm branch wall at {wall}; it should be solid-filled'
            )

    def test_svg_export(self, manifold, tmp_path):
        import re

        drawing, _view = manifold
        path = tmp_path / 'm.svg'
        drawing.export(str(path), backend='svg')
        svg = path.read_text(encoding='utf-8')
        group = svg.split('class="hatching"', 1)[1].split('</g>', 1)[0]
        segments = [((float(a), float(b)), (float(c), float(d)))
                    for a, b, c, d in re.findall(
                        r'<line x1="([^"]+)" y1="([^"]+)" '
                        r'x2="([^"]+)" y2="([^"]+)"/>', group)]
        self._check(segments, 'SVG')

    def test_pdf_export(self, manifold, tmp_path, monkeypatch):
        pytest.importorskip(
            'reportlab', reason='reportlab is required for PDF export')
        from reportlab.pdfgen.canvas import Canvas

        from kenforma.drawing.backend import pdf as pdf_backend

        drawing, _view = manifold
        segments = []
        active = []
        real_line = Canvas.line

        def spy_line(self, x1, y1, x2, y2):
            if active:
                segments.append(((x1, y1), (x2, y2)))
            return real_line(self, x1, y1, x2, y2)

        backend_cls = next(
            obj for obj in vars(pdf_backend).values()
            if isinstance(obj, type)
            and '_render_section_hatching' in vars(obj))
        real_hatch = backend_cls._render_section_hatching

        def spy_hatch(self, *args, **kwargs):
            active.append(True)
            try:
                return real_hatch(self, *args, **kwargs)
            finally:
                active.pop()

        monkeypatch.setattr(Canvas, 'line', spy_line)
        monkeypatch.setattr(backend_cls, '_render_section_hatching', spy_hatch)
        path = tmp_path / 'm.pdf'
        drawing.export(str(path), backend='pdf')
        assert path.is_file() and path.stat().st_size > 0
        self._check(segments, 'PDF')


class TestSvgPdfBytesMatchMain:
    """The helper adds no hatch rule. SVG/PDF bytes stay pre-#4226 (frozen copy)."""

    @staticmethod
    def _main_hatching():
        """The frozen pre-#4226 ``_hatching`` (#4226 FU1), not git."""
        from tests import _hatching_pre4226

        return _hatching_pre4226

    def test_reference_is_the_frozen_pre_4226_copy(self):
        """#4226 FU1: the reference is not head and not read from git."""
        ref = self._main_hatching()
        assert not hasattr(ref, 'hatch_fill_plan'), (
            'reference hatching already has hatch_fill_plan: it is head '
            '(origin/main after #4226), not the pre-#4226 copy'
        )
        assert ref.__name__ == 'tests._hatching_pre4226', ref.__name__

    def _assert_match(self, drawing, tmp_path, stem, monkeypatch):
        from tests._stable_export import stable_export_bytes

        import kenforma.drawing.view._hatching as head_h

        pytest.importorskip(
            'reportlab', reason='reportlab is required for PDF export')
        svg_head = tmp_path / f'{stem}-head.svg'
        pdf_head = tmp_path / f'{stem}-head.pdf'
        drawing.export(str(svg_head), backend='svg')
        drawing.export(str(pdf_head), backend='pdf')

        view = drawing.views[0]
        regions = view.cut_face_regions_2d()
        main_h = self._main_hatching()
        main_h.bind_body_hatch_angle(regions, view.hatch_angle_deg)
        monkeypatch.setattr(
            head_h, 'generate_hatch_segments', main_h.generate_hatch_segments)

        svg_main = tmp_path / f'{stem}-main.svg'
        pdf_main = tmp_path / f'{stem}-main.pdf'
        drawing.export(str(svg_main), backend='svg')
        drawing.export(str(pdf_main), backend='pdf')
        assert svg_head.read_bytes() == svg_main.read_bytes(), (
            f'{stem} SVG bytes moved vs the pre-#4226 generate_hatch_segments'
        )
        assert (stable_export_bytes(pdf_head.read_bytes())
                == stable_export_bytes(pdf_main.read_bytes())), (
            f'{stem} PDF bytes moved vs the pre-#4226 generate_hatch_segments'
        )

    def test_4209_manifold(self, manifold, tmp_path, monkeypatch):
        drawing, _view = manifold
        self._assert_match(drawing, tmp_path, '4209', monkeypatch)

    def test_bracket_section(self, tmp_path, monkeypatch):
        from tests.test_drawing_section_hatching_backends import (
            _section_drawing,
        )
        drawing = _section_drawing()
        drawing.views[0].hidden_line_data()
        self._assert_match(drawing, tmp_path, 'bracket', monkeypatch)
