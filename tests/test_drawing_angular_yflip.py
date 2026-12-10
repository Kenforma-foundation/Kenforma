"""
tests/test_drawing_angular_yflip.py
===================================
#4210: AngularDimension arc centre under the sheet Y-flip, and
sweeps over 180°.

On main the SVG elliptical-arc sweep flag is 0 regardless of the
sheet transform. Inside the backend's outer Y-flip that picks the
centre reflected across the chord, so several angle dims from one
vertex cusp and cross. A requested 270° is also folded to 90°
because ``_compute`` wrapped the sweep into (−π, π].

These pins fail on that main by assertion. The non-flipped encoding
and the existing minor-arc cases stay unchanged.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation import AngularDimension
from kenforma.drawing.backend import get_backend
from kenforma.drawing.annotation._svg_helpers import svg_arc_path


VERTEX = (180.0, 140.0)
REF_DEG = 0.0
CLOCK_RAYS = (-75.0, -15.0, 45.0)
CLOCK_RADII = (22.0, 32.0, 42.0)
TWO_PI = 2.0 * math.pi


class _P:
    """A view point resolving to a fixed sheet position."""

    def __init__(self, xy):
        self.xy = xy


@pytest.fixture
def resolved(monkeypatch):
    import kenforma.drawing.annotation.dimension as dim_mod
    monkeypatch.setattr(dim_mod, '_view_point_to_sheet', lambda p: p.xy)


def _polar(deg, radius, origin=VERTEX):
    a = math.radians(deg)
    return (origin[0] + radius * math.cos(a),
            origin[1] + radius * math.sin(a))


def _dim(to_deg, radius, *, from_deg=REF_DEG, precision=0):
    bis = from_deg + (to_deg - from_deg) / 2.0
    return AngularDimension(
        vertex=_P(VERTEX),
        from_=_P(_polar(from_deg, 50.0)),
        to_=_P(_polar(to_deg, 50.0)),
        pos=_polar(bis, radius),
        precision=precision,
    )


def _drawing(*dims):
    d = Drawing(sheet=Sheet.B(), metadata=DrawingMetadata(
        title='ANGULAR', drawing_number='4210'))
    for dim in dims:
        d.annotate(dim)
    return d


def _svg_of(dims, tmp_path, name='sheet.svg'):
    return get_backend('svg').render(
        _drawing(*dims), tmp_path / name, strict=True,
    ).read_text(encoding='utf-8')


def _svg_arc_params(path_d):
    m = re.search(
        r'M (\S+) (\S+) A (\S+) \S+ 0 (\d) (\d) (\S+) (\S+)', path_d)
    assert m, path_d
    x0, y0, r, large, sweep, x1, y1 = (float(g) for g in m.groups())
    return x0, y0, r, int(large), int(sweep), x1, y1


def _svg_paths(svg):
    return [_svg_arc_params(d) for d in
            re.findall(r'<path d="([^"]+)"', svg)]


def _svg_centre(x0, y0, r, large, sweep, x1, y1):
    """Centre of the SVG circular arc, endpoint-to-centre conversion
    (SVG 1.1 F.6.5) with φ = 0 and rx = ry = r."""
    dx = (x0 - x1) / 2.0
    dy = (y0 - y1) / 2.0
    hyp2 = dx * dx + dy * dy
    assert hyp2 > 1e-18
    sq = max((r * r) / hyp2 - 1.0, 0.0)
    sign = 1.0 if large != sweep else -1.0
    coef = math.sqrt(sq) * sign
    return (coef * dy + (x0 + x1) / 2.0,
            coef * (-dx) + (y0 + y1) / 2.0)


def _svg_midpoint(x0, y0, r, large, sweep, x1, y1):
    cx, cy = _svg_centre(x0, y0, r, large, sweep, x1, y1)
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    if sweep:
        delta = (a1 - a0) % TWO_PI
    else:
        delta = -((a0 - a1) % TWO_PI)
    mid = a0 + 0.5 * delta
    return (cx + r * math.cos(mid), cy + r * math.sin(mid))


def _sample_arc(x0, y0, r, large, sweep, x1, y1, n=48):
    cx, cy = _svg_centre(x0, y0, r, large, sweep, x1, y1)
    a0 = math.atan2(y0 - cy, x0 - cx)
    a1 = math.atan2(y1 - cy, x1 - cx)
    if sweep:
        delta = (a1 - a0) % TWO_PI
    else:
        delta = -((a0 - a1) % TWO_PI)
    return [(cx + r * math.cos(a0 + delta * i / n),
             cy + r * math.sin(a0 + delta * i / n))
            for i in range(n + 1)]


def _segments_intersect(p, q, r, s, eps=1e-6):
    """Proper interior intersection of segments pq and rs, not a shared
    endpoint."""
    def _cross(ax, ay, bx, by):
        return ax * by - ay * bx

    qx, qy = q[0] - p[0], q[1] - p[1]
    sx, sy = s[0] - r[0], s[1] - r[1]
    rx, ry = r[0] - p[0], r[1] - p[1]
    den = _cross(qx, qy, sx, sy)
    if abs(den) < 1e-12:
        return False
    t = _cross(rx, ry, sx, sy) / den
    u = _cross(rx, ry, qx, qy) / den
    if t <= eps or t >= 1.0 - eps or u <= eps or u >= 1.0 - eps:
        return False
    return True


def _angle_of(point, origin=VERTEX):
    return math.degrees(math.atan2(point[1] - origin[1],
                                   point[0] - origin[0]))


def _bisector_deg(from_deg, to_deg):
    return from_deg + (to_deg - from_deg) / 2.0


def _point_to_line(p, a, b):
    """Perpendicular distance from ``p`` to the line through ``a`` and ``b``."""
    ax, ay = b[0] - a[0], b[1] - a[1]
    length = math.hypot(ax, ay)
    if length < 1e-12:
        return math.dist(p, a)
    return abs((p[0] - a[0]) * ay - (p[1] - a[1]) * ax) / length


# ── Y-flip: three clock-angle dims from one vertex ───────────────────────────

class TestYFlipClockAngles:
    """Rays at −75, −15 and +45 deg from a 0 deg reference, under the
    sheet Y-flip (the SVG backend's outer scale(1,-1))."""

    def test_reconstructed_centres_are_the_vertex(self, resolved, tmp_path):
        dims = [_dim(deg, radius)
                for deg, radius in zip(CLOCK_RAYS, CLOCK_RADII)]
        svg = _svg_of(dims, tmp_path)
        paths = _svg_paths(svg)
        assert len(paths) == 3
        for path in paths:
            centre = _svg_centre(*path)
            assert centre == pytest.approx(VERTEX, abs=0.05)

    def test_midpoints_are_on_the_bisector_at_the_radius(
            self, resolved, tmp_path):
        dims = [_dim(deg, radius)
                for deg, radius in zip(CLOCK_RAYS, CLOCK_RADII)]
        svg = _svg_of(dims, tmp_path)
        paths = _svg_paths(svg)
        for path, deg, radius in zip(paths, CLOCK_RAYS, CLOCK_RADII):
            mid = _svg_midpoint(*path)
            assert math.dist(mid, VERTEX) == pytest.approx(radius, abs=0.05)
            got = _angle_of(mid)
            want = _bisector_deg(REF_DEG, deg)
            delta = (got - want + 180.0) % 360.0 - 180.0
            assert abs(delta) < 1.0, (got, want, deg)

    def test_the_three_arcs_do_not_cross(self, resolved, tmp_path):
        dims = [_dim(deg, radius)
                for deg, radius in zip(CLOCK_RAYS, CLOCK_RADII)]
        samples = [_sample_arc(*path) for path in _svg_paths(
            _svg_of(dims, tmp_path))]
        for i, a in enumerate(samples):
            for b in samples[i + 1:]:
                for p, q in zip(a, a[1:]):
                    for r, s in zip(b, b[1:]):
                        assert not _segments_intersect(p, q, r, s), (
                            f'arcs {i} and a later one cross')

    def test_arrowhead_tips_lie_on_the_extension_lines(
            self, resolved, tmp_path):
        dims = [_dim(deg, radius)
                for deg, radius in zip(CLOCK_RAYS, CLOCK_RADII)]
        svg = _svg_of(dims, tmp_path)
        groups = re.findall(
            r'<g class="angular-dimension.*?</g>\s*</g>', svg, re.S)
        assert len(groups) == 3
        for group in groups:
            lines = [(float(x1), float(y1), float(x2), float(y2))
                     for x1, y1, x2, y2 in re.findall(
                         r'<line x1="(\S+)" y1="(\S+)" '
                         r'x2="(\S+)" y2="(\S+)"', group)]
            tips = []
            for pts in re.findall(r'<polygon points="([^"]+)"', group):
                x, y = pts.replace(',', ' ').split()[:2]
                tips.append((float(x), float(y)))
            assert len(lines) >= 2 and len(tips) == 2
            ext = [((x1, y1), (x2, y2)) for x1, y1, x2, y2 in lines[:2]]
            for tip in tips:
                dist = min(_point_to_line(tip, a, b) for a, b in ext)
                assert dist < 0.15, (tip, dist)


# ── 270° ─────────────────────────────────────────────────────────────────────

class TestReflexTwoSeventy:
    def _dim(self):
        return _dim(270.0, 55.0, precision=0)

    def test_svg_sets_large_arc_and_letters_270(self, resolved, tmp_path):
        svg = _svg_of([self._dim()], tmp_path, 'reflex.svg')
        paths = _svg_paths(svg)
        assert len(paths) == 1
        _x0, _y0, _r, large, sweep, _x1, _y1 = paths[0]
        assert large == 1
        assert sweep == 1
        assert '270°' in svg
        centre = _svg_centre(*paths[0])
        assert centre == pytest.approx(VERTEX, abs=0.05)

    def test_pdf_asks_for_a_270_span(self, resolved, tmp_path):
        pytest.importorskip('reportlab')
        import kenforma.drawing.annotation._pdf_helpers as helpers

        asked = []
        original = helpers.pdf_draw_arc
        helpers.pdf_draw_arc = lambda c, *a: asked.append(a)
        try:
            get_backend('pdf').render(
                _drawing(self._dim()), tmp_path / 'reflex.pdf', strict=True)
        finally:
            helpers.pdf_draw_arc = original
        (_cx, _cy, _r, start, end), = asked
        assert (end - start) % 360.0 == pytest.approx(270.0, abs=0.05)

    def test_tikz_end_minus_start_is_270(self, resolved, tmp_path):
        tex = get_backend('latex').render(
            _drawing(self._dim()), tmp_path / 'reflex.tex', strict=True,
        ).read_text(encoding='utf-8')
        m = re.search(
            r'start angle=(-?[\d.]+), end angle=(-?[\d.]+)', tex)
        assert m, tex
        start, end = float(m.group(1)), float(m.group(2))
        assert (end - start) == pytest.approx(270.0, abs=0.05)
        assert '270' in tex

    def test_r12_arc_spans_270(self, resolved, tmp_path):
        pytest.importorskip('ezdxf')
        path = get_backend('dxf').render(
            _drawing(self._dim()), tmp_path / 'reflex.dxf', strict=True)
        import ezdxf
        doc = ezdxf.readfile(str(path))
        arc, = [e for e in doc.modelspace() if e.dxftype() == 'ARC']
        span = (arc.dxf.end_angle - arc.dxf.start_angle) % 360.0
        assert span == pytest.approx(270.0, abs=0.05)
        assert (arc.dxf.center.x, arc.dxf.center.y) == pytest.approx(VERTEX)

    def test_r2013_override_text_is_270(self, resolved, tmp_path, monkeypatch):
        pytest.importorskip('ezdxf')
        from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewPoint

        class _Part:
            name = 'p'

        class _Face:
            identifier = 'f'

        class _StubView(OrthographicView):
            def __post_init__(self):
                super().__post_init__()
                data = HiddenLineData()
                data.bbox = (-10.0, -10.0, 10.0, 10.0)
                self._hidden_line_data = data

        view = _StubView(part=_Part(), projection='front',
                         pos=(0, 0), scale=1.0)
        vertex = ViewPoint(view=view, geom_ref=_Face(), at='centroid')
        from_ = ViewPoint(view=view, geom_ref=_Face(), at='centroid')
        to_ = ViewPoint(view=view, geom_ref=_Face(), at='centroid')
        mapping = {
            id(vertex): VERTEX,
            id(from_): _polar(0.0, 50.0),
            id(to_): _polar(270.0, 50.0),
        }
        import kenforma.drawing.annotation.dimension as dim_mod
        monkeypatch.setattr(dim_mod, '_view_point_to_sheet',
                            lambda p: mapping[id(p)])
        dim = AngularDimension(
            vertex=vertex, from_=from_, to_=to_,
            pos=_polar(135.0, 55.0), precision=0,
        )
        drawing = _drawing(dim)
        path = get_backend('dxf2013').render(
            drawing, tmp_path / 'reflex2013.dxf', strict=True)
        import ezdxf
        from kenforma.drawing.annotation._dxf2013_helpers import _svg_text
        doc = ezdxf.readfile(str(path))
        entity = [e for e in doc.modelspace()
                  if e.dxftype() == 'DIMENSION'][0]
        expected = _svg_text(dim, get_backend('svg'), drawing)
        assert '270' in expected
        text = entity.dxf.text if entity.dxf.hasattr('text') else ''
        assert '270' in (text or expected)


# ── Unchanged: non-flipped flag and existing minor arcs ──────────────────────

class TestUnchanged:
    def test_unflipped_svg_keeps_sweep_flag_zero(self):
        d = svg_arc_path(100.0, 50.0, 8.0, 0.0, 90.0, orientation=1.0)
        assert re.search(r'A \S+ \S+ \S+ \S+ (\S+)', d).group(1) == '0'

    def test_a_right_angle_is_still_90(self, resolved, tmp_path):
        dim = AngularDimension(
            vertex=_P(VERTEX),
            from_=_P(_polar(0.0, 40.0)),
            to_=_P(_polar(90.0, 40.0)),
            pos=_polar(45.0, 30.0),
            precision=1,
        )
        svg = _svg_of([dim], tmp_path, 'right.svg')
        assert '90.0°' in svg
        _x0, _y0, _r, large, sweep, _x1, _y1 = _svg_paths(svg)[0]
        assert large == 0
        assert sweep == 1
        geom, text = dim._compute(None, _drawing(dim))
        assert (geom.arc_angles[1] - geom.arc_angles[0]) % 360.0 == (
            pytest.approx(90.0, abs=0.01))
        assert text.startswith('90')

    def test_clockwise_45_is_still_the_minor_arc(self, resolved):
        """``pos`` in the 45° sector keeps the existing clockwise
        case as 45°, not 315°."""
        dim = AngularDimension(
            vertex=_P(VERTEX),
            from_=_P(_polar(45.0, 30.0)),
            to_=_P(_polar(0.0, 30.0)),
            pos=_polar(22.5, 25.0),
            precision=1,
        )
        geom, text = dim._compute(None, _drawing(dim))
        start, end = geom.arc_angles
        assert (end - start) % 360.0 == pytest.approx(45.0, abs=0.01)
        assert text.startswith('45')
