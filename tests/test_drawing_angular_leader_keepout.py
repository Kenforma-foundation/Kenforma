"""
tests/test_drawing_angular_leader_keepout.py
===========================================
#4213 follow-ups (Lead 2, 2026-11-19 12:54 CT):

- FU-B: a leader-placed value parks outside the ``to_`` ray and its
  leader never crosses the ``to_`` arrowhead or extension line.
- FU-D: the leader fallback is pinned — it exists for tight sectors,
  is absent for roomy ones, sits on the ``to_`` side, and every
  backend (SVG, PDF, LaTeX, R12, R2013) draws the same stroke.
- FU-C: R2013 places its middle-centred MTEXT half a letter height
  above the shared baseline, and draws the leader too.
- UXC keep-out: a value stays clear of the other angular dims' arcs,
  arrowheads and extension lines, and nearer its own arc than theirs.
- FU-A: own tolerance beats a part-declared band; the release gate
  skips an unset angle and walks to the linear band.
- FU4: placement uses the sheet's own lettering size (Sheet A).

Geometry is checked with this file's own segment/triangle maths, not
the module's helpers.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import Drawing, DrawingMetadata, Sheet
from kenforma.drawing.annotation import AngularDimension
from kenforma.drawing.annotation.tolerance import BilateralTol, LimitTol
from kenforma.drawing.backend import get_backend
from kenforma.drawing.backend._styles import (
    DIM_ARROWHEAD_HALF_WIDTH,
    DIM_ARROWHEAD_LENGTH,
    DIM_TEXT_CLEARANCE,
    LINE_WIDTH_DIMENSION,
    dim_text_height_for,
    lettering_em_size,
)
from tests.test_drawing_angular_dxf2013_sweep import (  # noqa: F401
    VERTEX, _P, _dim, _drawing, _polar, resolved,
)


pytest.importorskip('ezdxf', reason='ezdxf required for the R2013 backend')

GAP = LINE_WIDTH_DIMENSION / 2.0 + DIM_TEXT_CLEARANCE


# ── independent geometry ─────────────────────────────────────────────────────

def _cross(o, a, b):
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def _proper_cross(p, q, r, s):
    """Segments cross at a point interior to both."""
    def sgn(v):
        return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)

    d1, d2 = sgn(_cross(r, s, p)), sgn(_cross(r, s, q))
    d3, d4 = sgn(_cross(p, q, r)), sgn(_cross(p, q, s))
    return d1 * d2 < 0 and d3 * d4 < 0


def _pt_seg(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, (
        (p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return math.hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _box_seg(box, a, b):
    x0, y0, x1, y1 = box
    cs = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    if any(x0 <= p[0] <= x1 and y0 <= p[1] <= y1 for p in (a, b)):
        return 0.0
    if any(_proper_cross(cs[i], cs[(i + 1) % 4], a, b) for i in range(4)):
        return 0.0
    out = min(_pt_seg(c, a, b) for c in cs)
    for p in (a, b):
        cx, cy = min(max(p[0], x0), x1), min(max(p[1], y0), y1)
        out = min(out, math.hypot(p[0] - cx, p[1] - cy))
    return out


def _triangle(tip, u_in, u_perp):
    bx = tip[0] + DIM_ARROWHEAD_LENGTH * u_in[0]
    by = tip[1] + DIM_ARROWHEAD_LENGTH * u_in[1]
    return (tip,
            (bx + DIM_ARROWHEAD_HALF_WIDTH * u_perp[0],
             by + DIM_ARROWHEAD_HALF_WIDTH * u_perp[1]),
            (bx - DIM_ARROWHEAD_HALF_WIDTH * u_perp[0],
             by - DIM_ARROWHEAD_HALF_WIDTH * u_perp[1]))


def _in_triangle(p, tri):
    a, b, c = tri
    d1, d2, d3 = _cross(a, b, p), _cross(b, c, p), _cross(c, a, p)
    neg = d1 < -1e-9 or d2 < -1e-9 or d3 < -1e-9
    pos = d1 > 1e-9 or d2 > 1e-9 or d3 > 1e-9
    return not (neg and pos)


def _text_box(text, text_pos, height):
    """Placement box: DejaVu advances, ascent 1 em, descent 0.25 em."""
    from kenforma.drawing.layout.title_block import (
        title_block_glyph_advance_em,
    )
    em = lettering_em_size(height)
    width = em * sum(title_block_glyph_advance_em(ord(ch), bold=False)
                     for ch in text)
    x, y = text_pos
    return (x - width / 2.0, y - 0.25 * em, x + width / 2.0, y + em)


def _furniture(geom):
    """``(a, b, kind)`` strokes: kind 'ext', 'arc' or 'arrow'."""
    segs = [(geom.ext_a_start, geom.ext_a_end, 'ext'),
            (geom.ext_b_start, geom.ext_b_end, 'ext')]
    vx, vy = geom.vertex
    n = 180
    pts = [(vx + geom.arc_radius * math.cos(geom.theta_a + geom.sweep * i / n),
            vy + geom.arc_radius * math.sin(geom.theta_a + geom.sweep * i / n))
           for i in range(n + 1)]
    segs += [(a, b, 'arc') for a, b in zip(pts[:-1], pts[1:])]
    for tri in (_triangle(geom.arc_a, geom.ta_inward, geom.ta_perp),
                _triangle(geom.arc_b, geom.tb_inward, geom.tb_perp)):
        segs += [(tri[0], tri[1], 'arrow'), (tri[1], tri[2], 'arrow'),
                 (tri[2], tri[0], 'arrow')]
    return segs


def _own_arc_dist(geom, box):
    vx, vy = geom.vertex
    x0, y0, x1, y1 = box
    cx, cy = min(max(vx, x0), x1), min(max(vy, y0), y1)
    return math.hypot(cx - vx, cy - vy) - geom.arc_radius


_NEARER_OWN_MARGIN_MM = 1.5


def _leader_crosses_arrow_or_ext(leader, foreign):
    if leader is None:
        return False
    start, end = leader
    return any(kind in ('arrow', 'ext') and _proper_cross(start, end, a, b)
               for a, b, kind in foreign)


def _orphaned_leaderless(geom, text, foreign_strokes):
    """Leaderless value nearer a foreign arc than its own (UXC H2)."""
    if geom.leader is not None:
        return False
    box = _text_box(text, geom.text_pos, 3.5)
    own = _own_arc_dist(geom, box)
    farcs = [(a, b) for a, b, kind in foreign_strokes if kind == 'arc']
    if not farcs:
        return False
    f_arc = min(_box_seg(box, a, b) for a, b in farcs)
    return f_arc - own < _NEARER_OWN_MARGIN_MM


def _outward(geom):
    """Unit normal of the to_ ray pointing away from the sector."""
    tb = geom.theta_a + geom.sweep
    s = 1.0 if geom.sweep > 0 else -1.0
    return (-math.sin(tb) * s, math.cos(tb) * s)


# ── FU-B / FU-D: leader fallback ─────────────────────────────────────────────

_LONG = LimitTol(plus=0.25, minus=0.1)

# from_deg, to_deg, radius, precision, tolerance
_LEADER_CASES = {
    'r16_15_pm05': (0.0, 15.0, 16.0, 1, BilateralTol(0.5)),
    'r28_15_long': (30.0, 45.0, 28.0, 3, _LONG),
    'r28_30_pm05_cw': (100.0, 70.0, 28.0, 1, BilateralTol(0.5)),
    'r28_60_long': (200.0, 260.0, 28.0, 3, _LONG),
    'r28_90_long_cw': (300.0, 210.0, 28.0, 3, _LONG),
    'r16_15_unset_cw': (135.0, 120.0, 16.0, 1, None),
}


def _leader_dim(case):
    f, t, r, p, tol = _LEADER_CASES[case]
    return _dim(f, t, r, precision=p, tolerance=tol)


class TestLeaderFallback:

    @pytest.mark.parametrize('case', list(_LEADER_CASES))
    def test_leader_sits_on_the_to_side_and_crosses_nothing(
            self, case, resolved):
        dim = _leader_dim(case)
        drawing = _drawing(dim)
        geom, text = dim._compute(None, drawing)
        assert geom.leader is not None, case
        start, end = geom.leader
        ox, oy = _outward(geom)
        vx, vy = geom.vertex

        def side(p):
            return (p[0] - vx) * ox + (p[1] - vy) * oy

        # Text box wholly outside the to_ ray line.
        box = _text_box(text, geom.text_pos, 3.5)
        corners = ((box[0], box[1]), (box[2], box[1]),
                   (box[2], box[3]), (box[0], box[3]))
        assert min(side(c) for c in corners) >= GAP - 0.01, case
        # Leader: never through the to_ arrowhead or extension line.
        tri = _triangle(geom.arc_b, geom.tb_inward, geom.tb_perp)
        for i in range(1, 41):
            t = i / 40.0
            p = (start[0] + t * (end[0] - start[0]),
                 start[1] + t * (end[1] - start[1]))
            assert not _in_triangle(p, tri), (case, t, p)
            assert side(p) > 0.0, (case, t, p)
        assert not _proper_cross(start, end, geom.ext_b_start,
                                 geom.ext_b_end), case
        assert not _proper_cross(start, end, tri[1], tri[2]), case
        # Leader touches the box.
        assert _box_seg(box, start, end) < 1e-6, case

    @pytest.mark.parametrize('spec', [
        (0.0, 90.0, 28.0, 1, None),
        (90.0, 0.0, 28.0, 1, None),
        (300.0, 165.0, 28.0, 1, BilateralTol(0.5)),
    ], ids=['ccw90', 'cw90', 'cw135_pm05'])
    def test_roomy_sector_has_no_leader(self, spec, resolved):
        f, t, r, p, tol = spec
        dim = _dim(f, t, r, precision=p, tolerance=tol)
        geom, _ = dim._compute(None, _drawing(dim))
        assert geom.leader is None

    def test_every_backend_draws_the_same_leader(
            self, resolved, monkeypatch, tmp_path):
        import kenforma.drawing.annotation._dxf_helpers as dxf_h
        import kenforma.drawing.annotation._pdf_helpers as pdf_h
        import kenforma.drawing.annotation.dimension as dim_mod
        import kenforma.drawing.annotation._latex_helpers as tex_h

        drawn = {'svg': [], 'pdf': [], 'latex': [], 'dxf': []}

        def spy(key, fn, a_idx):
            def _w(*args, **kw):
                drawn[key].append((tuple(args[a_idx]), tuple(args[a_idx + 1])))
                return fn(*args, **kw)
            return _w

        monkeypatch.setattr(dim_mod, '_line_svg',
                            spy('svg', dim_mod._line_svg, 0))
        monkeypatch.setattr(pdf_h, 'pdf_draw_line',
                            spy('pdf', pdf_h.pdf_draw_line, 1))
        monkeypatch.setattr(tex_h, 'tex_draw_line',
                            spy('latex', tex_h.tex_draw_line, 1))
        monkeypatch.setattr(dxf_h, 'dxf_draw_line',
                            spy('dxf', dxf_h.dxf_draw_line, 1))

        dim = _leader_dim('r16_15_pm05')
        drawing = _drawing(dim)
        geom, _ = dim._compute(None, drawing)
        assert geom.leader is not None
        for name, ext in (('svg', 'svg'), ('pdf', 'pdf'),
                          ('latex', 'tex'), ('dxf', 'dxf')):
            get_backend(name).render(drawing, tmp_path / f'l.{ext}',
                                     strict=True)

        def has(segs):
            return any(
                math.dist(a, geom.leader[0]) < 0.01
                and math.dist(b, geom.leader[1]) < 0.01 for a, b in segs)

        for key, segs in drawn.items():
            assert has(segs), (key, geom.leader, segs[-4:])

        import ezdxf
        doc = ezdxf.readfile(str(get_backend('dxf2013').render(
            drawing, tmp_path / 'l2013.dxf', strict=True)))
        lines = [((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
                 for e in doc.modelspace() if e.dxftype() == 'LINE']
        assert has(lines), ('r2013', geom.leader, lines)


# ── FU-C: R2013 text anchor ──────────────────────────────────────────────────

class TestR2013TextAnchor:

    @pytest.mark.parametrize('spec', [
        (0.0, 30.0, 40.0, 0, None),
        (0.0, 15.0, 16.0, 1, BilateralTol(0.5)),
    ], ids=['bisector', 'leader'])
    def test_mtext_middle_is_baseline_plus_half_height(
            self, spec, resolved, tmp_path):
        f, t, r, p, tol = spec
        dim = _dim(f, t, r, precision=p, tolerance=tol)
        drawing = _drawing(dim)
        geom, _ = dim._compute(None, drawing)
        import ezdxf
        doc = ezdxf.readfile(str(get_backend('dxf2013').render(
            drawing, tmp_path / 'a.dxf', strict=True)))
        ent = [e for e in doc.modelspace() if e.dxftype() == 'DIMENSION'][0]
        h = dim_text_height_for(Sheet.B())
        mid = ent.dxf.text_midpoint
        assert (float(mid.x), float(mid.y)) == pytest.approx(
            (geom.text_pos[0], geom.text_pos[1] + 0.5 * h), abs=0.02)


# ── UXC keep-out from neighbouring angular dims ─────────────────────────────

_STACKS = {
    # Concentric stack on one pair of rays.
    'concentric_90': [(0.0, 90.0, 20.0, 1, None),
                      (0.0, 90.0, 26.0, 1, BilateralTol(0.5))],
    # Three concentric 45s.
    'concentric_45x3': [(10.0, 55.0, 18.0, 0, None),
                        (10.0, 55.0, 24.0, 0, None),
                        (10.0, 55.0, 30.0, 1, BilateralTol(0.5))],
    # A 15 nested in a 90 (UXC r601 clock shape). No spot outside the
    # 15's to_ ray avoids the 90's arc, so its leader may cross that
    # arc — never an arrowhead or extension line.
    'clock_15_in_90': [(270.0, 360.0, 34.0, 1, None),
                       (300.0, 315.0, 28.0, 0, None)],
}


class TestNeighbourKeepOut:

    @pytest.mark.parametrize('case', list(_STACKS))
    def test_each_value_clears_foreign_strokes_and_is_nearer_its_own(
            self, case, resolved):
        dims = [_dim(f, t, r, precision=p, tolerance=tol)
                for f, t, r, p, tol in _STACKS[case]]
        drawing = _drawing(*dims)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            box = _text_box(text, geom.text_pos, 3.5)
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            f = min(_box_seg(box, a, b) for a, b, _ in foreign)
            assert f >= 2.0 * GAP - 0.01, (case, i, text, f)
            if geom.leader is None:
                assert f > _own_arc_dist(geom, box), (case, i, text, f)
                continue
            may_cross = {'arc'} if case == 'clock_15_in_90' else set()
            crossed = [kind for a, b, kind in foreign
                       if _proper_cross(geom.leader[0], geom.leader[1], a, b)
                       and kind not in may_cross]
            assert not crossed, (case, i, text, crossed)

    def test_a_lone_dim_is_unmoved_by_the_keep_out(self, resolved):
        lone = _dim(0.0, 90.0, 20.0, precision=1)
        geom_lone, _ = lone._compute(None, _drawing(lone))
        far = _dim(0.0, 90.0, 20.0, precision=1, origin=(60.0, 60.0))
        twin = _dim(0.0, 90.0, 20.0, precision=1)
        geom_twin, _ = twin._compute(None, _drawing(twin, far))
        assert geom_twin.text_pos == pytest.approx(geom_lone.text_pos)

    @pytest.mark.parametrize('case, n_far', [
        ('concentric_45x3', 6),
        ('concentric_90', 7),
    ])
    def test_distant_unrelated_dims_do_not_disable_keepout(
            self, case, n_far, resolved):
        # #4227 B1: 6–7 unrelated 90° dims ≥ 30 mm away used to trip
        # the 8-arc crowd cut-off (it counted every AngularDimension
        # on the sheet). Keep-out on the stack must still hold 2·gap.
        dims = [_dim(f, t, r, precision=p, tolerance=tol)
                for f, t, r, p, tol in _STACKS[case]]
        far = [
            _dim(0.0, 90.0, 20.0, precision=1,
                 origin=(VERTEX[0] + 40.0 + 8.0 * i, VERTEX[1] + 40.0))
            for i in range(n_far)
        ]
        for i, d in enumerate(far):
            ox, oy = d.vertex.xy
            assert math.hypot(ox - VERTEX[0], oy - VERTEX[1]) >= 30.0, i
        drawing = _drawing(*dims, *far)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            box = _text_box(text, geom.text_pos, 3.5)
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            f = min(_box_seg(box, a, b) for a, b, _ in foreign)
            assert f >= 2.0 * GAP - 0.01, (case, n_far, i, text, f)

    @pytest.mark.parametrize('n', [9, 10])
    def test_crowded_vertex_leader_misses_foreign_arrows_and_exts(
            self, n, resolved):
        # #4227 B2 round 1: 30° sweep at 15° pitch. A clean 4×4 cell
        # exists here; the 15° layout below is the one that missed.
        dims = [_dim(10.0 + 15.0 * k, 10.0 + 15.0 * k + 30.0,
                     14.0 + 5.0 * k, precision=1)
                for k in range(n)]
        drawing = _drawing(*dims)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            if geom.leader is None:
                continue
            start, end = geom.leader
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            crossed = [kind for a, b, kind in foreign
                       if kind in ('arrow', 'ext')
                       and _proper_cross(start, end, a, b)]
            assert not crossed, (n, i, text, crossed)

    @pytest.mark.parametrize('n', [9, 12, 16])
    def test_fifteen_deg_crowd_leader_misses_foreign_arrows_and_exts(
            self, n, resolved):
        # #4227 B2 round 2: dim k spans 10k°..10k+15° at r=14+5k.
        # The 4×4 cheap grid finds no clean cell; must not fall back
        # to the unchecked default leader.
        dims = [_dim(10.0 * k, 10.0 * k + 15.0, 14.0 + 5.0 * k,
                     precision=1)
                for k in range(n)]
        drawing = _drawing(*dims)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            assert not _leader_crosses_arrow_or_ext(geom.leader, foreign), (
                n, i, text)
            assert not _orphaned_leaderless(geom, text, foreign), (n, i, text)

    def test_crowd_26_values_nearer_own_or_have_checked_leader(
            self, resolved):
        # #4227 B3 / UXC H2: n=26, 30° at 15° pitch, r=14+5k. Round 2
        # dropped leaders and left ~21 values nearer a foreign arc.
        n = 26
        dims = [_dim(15.0 * k, 15.0 * k + 30.0, 14.0 + 5.0 * k,
                     precision=1)
                for k in range(n)]
        drawing = _drawing(*dims)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            assert not _leader_crosses_arrow_or_ext(geom.leader, foreign), (
                n, i, text)
            assert not _orphaned_leaderless(geom, text, foreign), (n, i, text)

    def test_randomized_crowd_leaders_miss_arrows_and_exts(self, resolved):
        # #4227 B2 round 2: n=7..20, random spans and radii, seed 4227.
        import random
        rng = random.Random(4227)
        for n in range(7, 21):
            start = rng.uniform(0.0, 40.0)
            dims = []
            for _k in range(n):
                span = rng.uniform(8.0, 40.0)
                radius = rng.uniform(12.0, 60.0)
                dims.append(_dim(start, start + span, radius, precision=1))
                start += rng.uniform(8.0, 25.0)
            drawing = _drawing(*dims)
            computed = [d._compute(None, drawing) for d in dims]
            for i, (geom, text) in enumerate(computed):
                foreign = [s for j, (g, _) in enumerate(computed)
                           if j != i for s in _furniture(g)]
                assert not _leader_crosses_arrow_or_ext(
                    geom.leader, foreign), (n, i, text)
                assert not _orphaned_leaderless(geom, text, foreign), (
                    n, i, text)

    def test_long_extension_line_stays_in_foreign_reach(self, resolved):
        # #4227 LOW: a dim whose vertex is far still contributes its
        # extension line when from_ sits next to this value. A
        # radius-only reach filter drops it.
        subject = _dim(0.0, 90.0, 20.0, precision=1)
        # Horizontal extension through the lone 90° value box
        # (around y = VERTEX_y + 19 mm, x ≈ VERTEX_x + 19 mm).
        far = (VERTEX[0] + 250.0, VERTEX[1] + 19.0)
        other = AngularDimension(
            vertex=_P(far),
            from_=_P((VERTEX[0] - 40.0, far[1])),
            to_=_P((far[0], far[1] + 40.0)),
            pos=(far[0] - 15.0, far[1] + 5.0),
            precision=1,
        )
        drawing = _drawing(subject, other)
        geom, text = subject._compute(None, drawing)
        g_other, _ = other._compute(None, drawing)
        box = _text_box(text, geom.text_pos, 3.5)
        foreign = _furniture(g_other)
        f = min(_box_seg(box, a, b) for a, b, _ in foreign)
        assert f >= 2.0 * GAP - 0.01, (f, geom.text_pos)

    def test_seven_at_one_vertex_picks_max_clearance_not_zero(
            self, resolved):
        # #4227 M2: when no candidate meets 2·gap, pick the one with
        # the largest foreign clearance instead of leaving the value
        # on a stroke.
        n = 7
        dims = [_dim(10.0 + 15.0 * k, 10.0 + 15.0 * k + 30.0,
                     14.0 + 5.0 * k, precision=1)
                for k in range(n)]
        drawing = _drawing(*dims)
        computed = [d._compute(None, drawing) for d in dims]
        for i, (geom, text) in enumerate(computed):
            box = _text_box(text, geom.text_pos, 3.5)
            foreign = [s for j, (g, _) in enumerate(computed) if j != i
                       for s in _furniture(g)]
            f = min(_box_seg(box, a, b) for a, b, _ in foreign)
            # Max-clearance box, or a checked leader so the value is
            # not orphaned (#4227 M2 / B3).
            assert f > 0.01 or geom.leader is not None, (
                i, text, f, geom.text_pos, geom.leader)


# ── FU4: the sheet's own lettering size ─────────────────────────────────────

class TestSheetLetteringSize:

    def test_sheet_a_box_sits_exactly_one_gap_off_the_arc(self, resolved):
        h = dim_text_height_for(Sheet.A())
        assert h != pytest.approx(dim_text_height_for(Sheet.B()))

        class _Backend:
            name = 'svg'
            dim_text_height = h

        dim = _dim(0.0, 60.0, 30.0, precision=1, tolerance=BilateralTol(0.5))
        drawing = Drawing(sheet=Sheet.A(), metadata=DrawingMetadata(
            title='ANGULAR', drawing_number='4213'))
        drawing.annotate(dim)
        geom, text = dim._compute(_Backend(), drawing)
        assert geom.leader is None
        box = _text_box(text, geom.text_pos, h)
        assert _own_arc_dist(geom, box) == pytest.approx(GAP, abs=0.02)


# ── FU-A: own band first; the gate walk ──────────────────────────────────────

class TestOwnBandAndGateWalk:

    def test_own_band_beats_the_declared_band(self, monkeypatch):
        from tests.test_drawing_angular_dxf2013_sweep import (
            TestDeclaredAngularBandIsLettered,
        )
        helper = TestDeclaredAngularBandIsLettered()
        drawing, dim = helper._stub(monkeypatch,
                                    helper._plate(plus_minus=0.5))
        dim.tolerance = BilateralTol(0.2)
        lettered = dim.lettered_tolerance(drawing)
        assert lettered.width() / 2.0 == pytest.approx(0.2)
        _, text = dim._compute(None, drawing)
        assert '0.2' in text and '0.5' not in text
        assert drawing.tightest_tolerance_band() == pytest.approx(0.2)

    def test_gate_skips_an_unset_angle_and_takes_the_linear_band(
            self, resolved):
        from kenforma.drawing.annotation.dimension import LinearDimension

        class _Pt:
            def __init__(self, xy):
                self.xy = xy
                self.view = None
                self.geom_ref = None
                self.at = 'center'

        angle = _dim(0.0, 90.0, 28.0, precision=1)
        linear = LinearDimension(from_=_Pt((20.0, 20.0)),
                                 to_=_Pt((60.0, 20.0)),
                                 pos=(40.0, 10.0),
                                 tolerance=BilateralTol(0.1))
        drawing = _drawing(angle, linear)
        default_band = drawing.default_tolerance.width() / 2.0
        assert default_band < 0.1
        assert drawing.tightest_tolerance_band() == pytest.approx(0.1)


# Synthetic strokes around the lone r=16 15° value: vertex at the
# origin, from_ ray at 0°. Its lone leader runs straight up from the
# to_ arrow tip, about 5 mm.
_SYN = dict(vertex=(0.0, 0.0), theta_a=0.0, sweep=math.radians(15.0),
            radius=16.0, text='15.0\u00b0', backend=None)


def _syn_place(foreign):
    import inspect

    from kenforma.drawing.annotation.angular import _place_angular_value_text
    # Main places each value alone; the keep-out adds ``foreign``.
    assert 'foreign' in inspect.signature(
        _place_angular_value_text).parameters
    return _place_angular_value_text(**_SYN, foreign=tuple(foreign))


def _syn_box(pos):
    from kenforma.drawing.annotation.angular import (
        _aabb_at_baseline, _angular_text_metrics,
    )
    w, a, d = _angular_text_metrics(_SYN['text'], None)
    return _aabb_at_baseline(pos[0], pos[1], w, a, d)


def _syn_crossed(leader, foreign):
    (x0, y0), (x1, y1) = leader
    return [kind for a, b, kind in foreign
            if _proper_cross((x0, y0), (x1, y1), a, b)]


def _syn_tip():
    _, lead = _syn_place(())
    return lead[0]


class TestSyntheticStrokes:
    """Foreign strokes the stacked sheets above never produce."""

    @pytest.mark.parametrize('kind', ['arc', 'ext'])
    def test_leader_detours_a_stroke_it_would_cut(self, kind):
        tx, ty = _syn_tip()
        # A 2 mm bar across the lone leader, 0.9 mm above the tip: more
        # than 2·GAP from the lone box, so only the leader meets it.
        bar = [((tx - 1.0, ty + 0.9), (tx + 1.0, ty + 0.9), kind)]
        pos, lead = _syn_place(bar)
        assert lead is not None
        assert not _syn_crossed(lead, bar), (pos, lead)
        assert min(_box_seg(_syn_box(pos), a, b) for a, b, _ in bar) \
            >= 2.0 * GAP - 0.01

    def test_last_resort_leader_crosses_arcs_only(self):
        tx, ty = _syn_tip()
        n = 72
        pts = [(tx + 4.0 * math.cos(2 * math.pi * i / n),
                ty + 4.0 * math.sin(2 * math.pi * i / n))
               for i in range(n + 1)]
        ring = [(a, b, 'arc') for a, b in zip(pts[:-1], pts[1:])]
        _, first = _syn_place(ring)
        # An extension-line stub across the leader the ring alone gets.
        (x1, y1) = first[1]
        L = math.hypot(x1 - tx, y1 - ty)
        ux, uy = (x1 - tx) / L, (y1 - ty) / L
        cx, cy = tx + 1.5 * ux, ty + 1.5 * uy
        stub = [((cx + 0.6 * uy, cy - 0.6 * ux),
                 (cx - 0.6 * uy, cy + 0.6 * ux), 'ext')]
        pos, lead = _syn_place(ring + stub)
        assert lead is not None
        assert set(_syn_crossed(lead, ring + stub)) == {'arc'}, (pos, lead)
        assert min(_box_seg(_syn_box(pos), a, b)
                   for a, b, _ in ring + stub) >= 2.0 * GAP - 0.01

    def test_value_lifts_off_a_stroke_along_the_to_ray(self):
        s, c = math.sin(math.radians(15.0)), math.cos(math.radians(15.0))
        # A foreign arc run 2 mm outside the to_ ray, parallel to it:
        # no box slid only along the ray clears it.
        run = [((-2 * s + t * c, 2 * c + t * s),
                (-2 * s + (t + 1) * c, 2 * c + (t + 1) * s), 'arc')
               for t in range(60)]
        pos, lead = _syn_place(run)
        assert lead is not None
        assert min(_box_seg(_syn_box(pos), a, b) for a, b, _ in run) \
            >= 2.0 * GAP - 0.01


class TestBisectorStep:

    def test_inner_neighbour_steps_the_value_out(self, resolved):
        lone = _dim(0.0, 90.0, 20.0, precision=1)
        lone_pos = lone._compute(None, _drawing(lone))[0].text_pos
        inner = _dim(0.0, 90.0, 19.0, precision=1)
        outer = _dim(0.0, 90.0, 20.0, precision=1)
        drawing = _drawing(inner, outer)
        geom, text = outer._compute(None, drawing)
        assert geom.leader is None
        moved = math.hypot(geom.text_pos[0] - lone_pos[0],
                           geom.text_pos[1] - lone_pos[1])
        assert 0.0 < moved <= 2.0 * GAP, moved
        box = _text_box(text, geom.text_pos, 3.5)
        g_in, _ = inner._compute(None, drawing)
        f = min(_box_seg(box, a, b) for a, b, _ in _furniture(g_in))
        assert f >= 2.0 * GAP - 0.01


def _sampled_aabb_arc(aabb, center, radius, theta_a, sweep, n=360):
    """Sampled lower bound on AABB–arc distance (0 if a sample is inside)."""
    x0, y0, x1, y1 = aabb
    best = math.inf
    cx, cy = center
    for i in range(n + 1):
        t = theta_a + sweep * i / n
        px = cx + radius * math.cos(t)
        py = cy + radius * math.sin(t)
        if x0 <= px <= x1 and y0 <= py <= y1:
            return 0.0
        qx = min(max(px, x0), x1)
        qy = min(max(py, y0), y1)
        d = math.hypot(px - qx, py - qy)
        if d < best:
            best = d
    return best


class TestAabbArcDist:
    """#4227 M1: ``_aabb_arc_dist`` must not overestimate clearance."""

    def test_arc_approaching_edge_interior(self):
        from kenforma.drawing.annotation.angular import _aabb_arc_dist
        # Box 10×2, circle centred above it: closest approach is the
        # interior of the top edge, not a corner.
        aabb = (0.0, 0.0, 10.0, 2.0)
        center = (5.0, 10.0)
        radius = 7.5
        theta_a = math.radians(-100.0)
        sweep = math.radians(20.0)
        got = _aabb_arc_dist(aabb, center, radius, theta_a, sweep)
        assert got == pytest.approx(0.5, abs=1e-9)

    def test_randomized_never_overestimates_sampled(self):
        import random

        from kenforma.drawing.annotation.angular import _aabb_arc_dist
        rng = random.Random(4227)
        for i in range(4000):
            x0 = rng.uniform(-50.0, 50.0)
            y0 = rng.uniform(-50.0, 50.0)
            aabb = (x0, y0, x0 + rng.uniform(2.0, 20.0),
                    y0 + rng.uniform(2.0, 12.0))
            center = (rng.uniform(-80.0, 80.0), rng.uniform(-80.0, 80.0))
            radius = rng.uniform(5.0, 40.0)
            theta_a = rng.uniform(-math.pi, math.pi)
            sweep = rng.choice((-1.0, 1.0)) * rng.uniform(
                math.radians(15.0), math.radians(270.0))
            got = _aabb_arc_dist(aabb, center, radius, theta_a, sweep)
            sampled = _sampled_aabb_arc(
                aabb, center, radius, theta_a, sweep, n=360)
            assert got <= sampled + 1e-6, (
                i, got, sampled, aabb, center, radius, theta_a, sweep)
