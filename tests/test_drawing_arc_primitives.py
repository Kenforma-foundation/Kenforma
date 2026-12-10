"""
tests/test_drawing_arc_primitives.py
=====================================
One arc, four backends, one convention.

``dxf_draw_arc`` shipped in D6 because R12 has a real ``ARC`` entity and
a sampled circle in a DXF is a hole cut in the wrong place. The other
three backends had no arc primitive at all, so the only arc in the
package was written inline in ``angular.py`` — four times, once per
backend, each with its own derivation of the sweep direction. Adding the
curved half of the weld groove family would have made that five, six,
seven and eight.

So the primitive now exists in all four (``svg_arc_path``,
``pdf_draw_arc``, ``tex_draw_arc``, ``dxf_draw_arc``) on one contract:

    angles in degrees, sweeping **counter-clockwise from start to end**,
    in sheet millimetres

This module is about that sentence. The failure it exists to prevent is
not a wrong arc — it is the *complementary* arc: the same circle, the
other way round, which is the majority of the circle rather than a
small error, and which looks entirely deliberate in whichever single
backend gets it wrong.

The one that needs saying out loud is SVG. The path lives inside the
backend's outer Y-flip, so the user space the ellipse formula runs
in is Y-up. Positive Δθ in that space is counter-clockwise in sheet
millimetres, which is sweep-flag 1. Flag 0 (the value this helper
used to hardcode) picks the other centre — the one reflected across
the chord — which is #4210.
"""

from __future__ import annotations

import math
import re

import pytest

from kenforma.drawing.annotation._dxf_helpers import dxf_draw_arc
from kenforma.drawing.annotation._latex_helpers import tex_draw_arc
from kenforma.drawing.annotation._pdf_helpers import pdf_draw_arc
from kenforma.drawing.annotation._svg_helpers import svg_arc_path

CX, CY, R = 100.0, 50.0, 8.0


def _polar(degrees, cx=CX, cy=CY, r=R):
    return (cx + r * math.cos(math.radians(degrees)),
            cy + r * math.sin(math.radians(degrees)))


class _Emitter:
    def __init__(self):
        self.lines = []

    def emit_line(self, line):
        self.lines.append(line)


class _Canvas:
    """Just enough reportlab canvas to record what an arc asked for."""

    def __init__(self):
        self.paths = []
        self.drawn = 0

    def beginPath(self):                                   # noqa: N802
        canvas = self

        class _Path:
            def arc(self, x1, y1, x2, y2, startAng, extent):   # noqa: N803
                canvas.paths.append((x1, y1, x2, y2, startAng, extent))

        return _Path()

    def drawPath(self, path, stroke=0, fill=0):            # noqa: N802
        self.drawn += 1


class _Modelspace:
    def __init__(self):
        self.arcs = []

    def add_arc(self, centre, radius, start, end, dxfattribs=None):
        self.arcs.append((centre, radius, start, end))


class _DXFBackend:
    def __init__(self):
        self.modelspace = _Modelspace()


# ── The contract ─────────────────────────────────────────────────────────────

SWEEPS = [(0.0, 90.0), (180.0, 270.0), (270.0, 360.0), (0.0, 180.0),
          (90.0, 45.0)]        # the last wraps: 315° the long way round


class TestEveryBackendDrawsTheSameArc:

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_svg_starts_and_ends_where_the_angles_say(self, start, end):
        d = svg_arc_path(CX, CY, R, start, end)
        numbers = [float(n) for n in re.findall(r'-?\d+\.?\d*', d)]
        x0, y0 = numbers[0], numbers[1]
        x1, y1 = numbers[-2], numbers[-1]

        # ``fmt`` writes the sheet at 0.001 mm, so the tolerance here
        # is the file's own precision rather than a fudge factor.
        assert (x0, y0) == pytest.approx(_polar(start), abs=1e-3)
        assert (x1, y1) == pytest.approx(_polar(end), abs=1e-3)

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_svg_sweeps_counter_clockwise_in_sheet_space(self, start, end):
        """Flag 1 under the default Y-flip; the docstring of this
        module says why."""
        d = svg_arc_path(CX, CY, R, start, end)
        _rx, _ry, _rot, _large, sweep = re.search(
            r'A (\S+) (\S+) (\S+) (\S+) (\S+)', d).groups()

        assert sweep == '1'

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_unflipped_svg_keeps_flag_zero(self, start, end):
        """The non-flipped encoding, pinned so existing unflipped
        callers stay on flag 0."""
        d = svg_arc_path(CX, CY, R, start, end, orientation=1.0)
        _rx, _ry, _rot, _large, sweep = re.search(
            r'A (\S+) (\S+) (\S+) (\S+) (\S+)', d).groups()

        assert sweep == '0'

    @pytest.mark.parametrize('start,end,large', [
        (0.0, 90.0, '0'), (0.0, 180.0, '0'), (0.0, 181.0, '1'),
        (90.0, 45.0, '1'),
    ])
    def test_svg_flags_the_long_way_round(self, start, end, large):
        d = svg_arc_path(CX, CY, R, start, end)

        assert re.search(r'A \S+ \S+ \S+ (\S+) \S+', d).group(1) == large

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_tikz_starts_where_the_angles_say(self, start, end):
        backend = _Emitter()
        tex_draw_arc(backend, CX, CY, R, start, end)
        line, = backend.lines
        x0, y0 = (float(n) for n in
                  re.search(r'\((-?[\d.]+),(-?[\d.]+)\)', line).groups())

        assert (x0, y0) == pytest.approx(_polar(start), abs=1e-3)

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_tikz_end_angle_is_the_start_plus_the_ccw_span(self, start, end):
        """TikZ takes two angles and sweeps from the first to the second
        the short way *as written*, so an end angle numerically below
        the start draws the complement. Unwrapping is the whole job."""
        backend = _Emitter()
        tex_draw_arc(backend, CX, CY, R, start, end)
        line, = backend.lines
        s = float(re.search(r'start angle=(-?[\d.]+)', line).group(1))
        e = float(re.search(r'end angle=(-?[\d.]+)', line).group(1))

        assert s == pytest.approx(start)
        assert e - s == pytest.approx((end - start) % 360.0)
        assert e >= s, 'a TikZ end angle below its start draws backwards'

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_reportlab_gets_a_positive_extent_and_the_circles_bbox(
            self, start, end):
        canvas = _Canvas()
        pdf_draw_arc(canvas, CX, CY, R, start, end)
        (x1, y1, x2, y2, start_ang, extent), = canvas.paths

        assert (x1, y1, x2, y2) == pytest.approx(
            (CX - R, CY - R, CX + R, CY + R))
        assert start_ang == pytest.approx(start)
        assert extent == pytest.approx((end - start) % 360.0)
        assert extent > 0, 'reportlab sweeps CCW for a positive extent'
        assert canvas.drawn == 1

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_r12_gets_the_angles_unchanged(self, start, end):
        """R12's own ``ARC`` is already CCW start-to-end, which is where
        this contract came from."""
        backend = _DXFBackend()
        dxf_draw_arc(backend, CX, CY, R, start, end)
        (centre, radius, s, e), = backend.modelspace.arcs

        assert centre == pytest.approx((CX, CY))
        assert radius == pytest.approx(R)
        assert (s, e) == pytest.approx((start, end))

    @pytest.mark.parametrize('start,end', SWEEPS)
    def test_all_four_agree_on_where_the_arc_ends(self, start, end):
        """The point of the module, stated once. Each backend is asked
        the same question in its own vocabulary, and the answers are
        compared as sheet points rather than as strings."""
        emitter, canvas, dxf = _Emitter(), _Canvas(), _DXFBackend()
        tex_draw_arc(emitter, CX, CY, R, start, end)
        pdf_draw_arc(canvas, CX, CY, R, start, end)
        dxf_draw_arc(dxf, CX, CY, R, start, end)

        svg = [float(n) for n in re.findall(
            r'-?\d+\.?\d*', svg_arc_path(CX, CY, R, start, end))]
        tikz = float(re.search(r'end angle=(-?[\d.]+)',
                               emitter.lines[0]).group(1))
        (_x1, _y1, _x2, _y2, pdf_start, pdf_extent), = canvas.paths
        (_c, _r, _s, dxf_end), = dxf.modelspace.arcs

        assert (svg[-2], svg[-1]) == pytest.approx(_polar(end), abs=1e-3)
        assert _polar(tikz) == pytest.approx(_polar(end), abs=1e-3)
        assert _polar(pdf_start + pdf_extent) == pytest.approx(_polar(end))
        assert _polar(dxf_end) == pytest.approx(_polar(end))


# ── Degenerate ───────────────────────────────────────────────────────────────

class TestNothingIsDrawnForNoArc:
    """A zero sweep is not a full circle, and a full circle is not one
    elliptical-arc command. Drawing 0° of it is wrong quietly; drawing
    360° of it is wrong loudly and on the sheet."""

    @pytest.mark.parametrize('radius,start,end', [
        (0.0, 0.0, 90.0), (-1.0, 0.0, 90.0),
        (R, 30.0, 30.0), (R, 0.0, 360.0),
    ])
    def test_every_backend_draws_nothing(self, radius, start, end):
        emitter, canvas, dxf = _Emitter(), _Canvas(), _DXFBackend()
        tex_draw_arc(emitter, CX, CY, radius, start, end)
        pdf_draw_arc(canvas, CX, CY, radius, start, end)

        assert svg_arc_path(CX, CY, radius, start, end) == ''
        assert emitter.lines == []
        assert canvas.paths == [] and canvas.drawn == 0
        if radius <= 0:
            dxf_draw_arc(dxf, CX, CY, radius, start, end)
            assert dxf.modelspace.arcs == []
