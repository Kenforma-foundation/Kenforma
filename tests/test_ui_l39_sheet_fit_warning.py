"""
Batch L39 — a sheet size or scale change that pushes views off the frame
says so (#4332 UXC FU-1).

#4332 restamps inheriting views when the sheet is replaced, so a scale
change now really moves them. UXC's probe: hole_plate 80x40x8 on Sheet
B, front at (90, 90) and top at (90, 150); at 2:1 both cross the left
border (x = 12.7) by 2.7 mm and nothing said so. DETAIL A (its own 4:1)
sits on the title block at every scale and must stay silent, because
the sheet change did not put it there.

Cloud tier: no Qt, no OpenCASCADE. The views are stubs carrying the
hidden-line bbox a rendered view has; the re-render entry point is the
controller's own ``_reuse`` seam.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.drawing.sheet import Sheet, parse_scale_ratio
from kenforma.ui.drawing_preview_controller import DrawingCache, render_drawing

SVG_BODY = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" '
            'height="100"><rect width="200" height="100"/></svg>')


class StubView:
    """A rendered view: its hidden-line bbox (model mm), pos and scale."""

    def __init__(self, bbox, pos, *, scale=None, projection='front'):
        self._hidden_line_data = (
            SimpleNamespace(bbox=bbox) if bbox is not None else None)
        self.pos = pos
        self.scale = scale
        self.projection = projection
        self._sheet_scale = None

    @property
    def effective_scale(self):
        if self.scale is not None:
            return float(self.scale)
        return self._sheet_scale or 1.0


class DetailView(StubView):
    """Named by its caption on the sheet, the way the real one is."""

    def __init__(self, bbox, pos, *, scale, letter='A'):
        super().__init__(bbox, pos, scale=scale)
        self.label = letter

    def caption(self):
        return f'DETAIL {self.label}'


class StubDrawing:
    def __init__(self, sheet, views):
        self.sheet = sheet
        self.views = views
        self.part_refs = []
        ratio = parse_scale_ratio(sheet.scale)
        for view in views:
            view._sheet_scale = ratio


def hole_plate(sheet):
    """UXC's #4332 probe: front, top, and DETAIL A on the title block."""
    return StubDrawing(sheet, [
        StubView((-40.0, -4.0, 40.0, 4.0), (90.0, 90.0)),
        StubView((-40.0, -20.0, 40.0, 20.0), (90.0, 150.0),
                 projection='top'),
        DetailView((-5.0, -5.0, 5.0, 5.0), (300.0, 60.0), scale=4.0),
    ])


@pytest.fixture
def kendraw(tmp_path):
    p = tmp_path / 'hole_plate.kendraw'
    p.write_text('# drawing\n', encoding='utf-8')
    return p


def _reuse(drawing, out, **_kwargs):
    Path(out).write_text(SVG_BODY, encoding='utf-8')
    return SimpleNamespace(success=True, output_path=out, drawing=drawing,
                           warnings=[], errors=[], exception=None)


def _render(kendraw, drawing, cache):
    result = render_drawing(kendraw, out=kendraw.with_suffix('.svg'),
                            drawing=drawing, cache=cache, _reuse=_reuse)
    assert result.ok, result.error
    return result.warnings


def _sequence(kendraw, *drawings, cache=None):
    cache = DrawingCache() if cache is None else cache
    return [_render(kendraw, d, cache) for d in drawings]


# ── The UXC case ──────────────────────────────────────────────────────────────

def test_two_to_one_names_front_and_top_and_offers_one_to_one(kendraw):
    first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='1:1')),
                              hole_plate(Sheet.B(scale='2:1')))
    assert first == ()
    assert second == (
        'At 2:1 the front and top views run past the left border by '
        '2.7 mm. Move them, or use 1:1.',)


def test_detail_on_the_title_block_stays_silent(kendraw):
    _first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='1:1')),
                               hole_plate(Sheet.B(scale='2:1')))
    assert not any('DETAIL' in w or 'title block' in w for w in second)


def test_back_to_one_to_one_is_silent(kendraw):
    *_, back = _sequence(kendraw, hole_plate(Sheet.B(scale='1:1')),
                         hole_plate(Sheet.B(scale='2:1')),
                         hole_plate(Sheet.B(scale='1:1')))
    assert back == ()


# ── Silent unless the sheet changed ───────────────────────────────────────────

def test_an_unchanged_sheet_is_silent_even_off_the_frame(kendraw):
    first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='2:1')),
                              hole_plate(Sheet.B(scale='2:1')))
    assert first == () and second == ()


def test_a_view_moved_off_on_an_unchanged_sheet_is_silent(kendraw):
    # Moving a view or growing the part is not this check's business:
    # only a sheet size or scale change is.
    moved = hole_plate(Sheet.B(scale='1:1'))
    moved.views[0].pos = (20.0, 90.0)
    first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='1:1')),
                              moved)
    assert first == () and second == ()


def test_the_first_render_of_a_path_is_silent(kendraw):
    (only,) = _sequence(kendraw, hole_plate(Sheet.B(scale='2:1')))
    assert only == ()


def test_no_cache_is_silent(kendraw):
    assert _render(kendraw, hole_plate(Sheet.B(scale='1:1')), None) == ()
    assert _render(kendraw, hole_plate(Sheet.B(scale='2:1')), None) == ()


def test_another_path_in_between_is_silent(kendraw, tmp_path):
    other = tmp_path / 'other.kendraw'
    other.write_text('# other\n', encoding='utf-8')
    cache = DrawingCache()
    _render(kendraw, hole_plate(Sheet.B(scale='1:1')), cache)
    _render(other, hole_plate(Sheet.B(scale='1:1')), cache)
    assert _render(kendraw, hole_plate(Sheet.B(scale='2:1')), cache) == ()


# ── Only what the change introduced ───────────────────────────────────────────

def test_only_new_crossings_are_named(kendraw):
    # At 2:1 both already cross the left border; 5:1 adds the title
    # block. The left border is not news, and 2:1 would not clear it.
    _first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='2:1')),
                               hole_plate(Sheet.B(scale='5:1')))
    assert second == (
        'At 5:1 the front and top views run into the title block. '
        'Move them, or use 1:1.',)


def test_a_smaller_sheet_names_each_view_with_what_it_crossed(kendraw):
    # B to A at 1:1: the front view lands on A's title block, and DETAIL
    # A (its own 4:1) runs off the right border. No scale moves the
    # detail, so no scale is offered. B is not offered either: DETAIL A
    # sits on B's title block, so C is the smallest sheet that clears.
    _first, second = _sequence(kendraw, hole_plate(Sheet.B(scale='1:1')),
                               hole_plate(Sheet.A(scale='1:1')))
    assert second == (
        'At 1:1 the front view runs into the title block, and DETAIL A '
        'runs past the right border by 116.8 mm. Move them, or use '
        'sheet C or larger.',)


def test_a_view_without_a_projection_is_not_the_view_n_view(kendraw):
    # view_boxes labels such a view 'view 1'; "the view 1 view" is the
    # doubled noun #4102 removes from the view-drag refusals.
    def plain(sheet):
        drawing = hole_plate(sheet)
        drawing.views[0].projection = ''
        drawing.views[1].projection = ''
        return drawing
    _first, second = _sequence(kendraw, plain(Sheet.B(scale='1:1')),
                               plain(Sheet.B(scale='2:1')))
    assert second == (
        'At 2:1 view 1 and view 2 run past the left border by '
        '2.7 mm. Move them, or use 1:1.',)


# ── Never from an estimate, never at the sheet's expense ──────────────────────

def test_views_without_a_hidden_line_bbox_are_not_checked(kendraw):
    # The analytic part bbox view_drag falls back to over-estimates; a
    # warning from it would cry wolf.
    part = SimpleNamespace(
        bbox_si=lambda: ((-0.04, -0.02, -0.004), (0.04, 0.02, 0.004)))

    def plate(sheet):
        drawing = hole_plate(sheet)
        for view in drawing.views:
            view._hidden_line_data = None
            view.part = part
        return drawing
    _first, second = _sequence(kendraw, plate(Sheet.B(scale='1:1')),
                               plate(Sheet.B(scale='2:1')))
    assert second == ()


def test_a_check_that_cannot_run_keeps_the_sheet(kendraw):
    def broken(sheet):
        drawing = hole_plate(sheet)
        drawing.views[0]._hidden_line_data = SimpleNamespace(bbox='nonsense')
        return drawing
    cache = DrawingCache()
    _render(kendraw, broken(Sheet.B(scale='1:1')), cache)
    assert _render(kendraw, broken(Sheet.B(scale='2:1')), cache) == ()


def test_held_reads_the_last_drawing_for_the_path_even_when_stale(
        kendraw, tmp_path):
    cache = DrawingCache()
    drawing = hole_plate(Sheet.B(scale='1:1'))
    cache.store(kendraw, drawing)
    kendraw.write_text('# edited\n', encoding='utf-8')
    assert cache.get(kendraw) is None
    assert cache._held(kendraw) is drawing
    assert cache._held(tmp_path / 'other.kendraw') is None


# ── #4338 follow-up: only remedies that clear what is named ───────────────────
#
# A larger listed sheet keeps the 12.7 mm format margin on every edge,
# so it never clears a left or bottom overflow; it moves only the right
# and top edges and the title block. Mutants this block kills: size
# clause always on, no family filter, the first larger size named
# without checking it, "up to" from the count of overshoots, the scale spelled
# with str(), the fit lines prepended, the 0.05 mm tolerance dropped to
# 0, the own-scale exclusion removed, and the title-block y origin at 0.

def _one(sheet, bbox, pos, **kwargs):
    return StubDrawing(sheet, [StubView(bbox, pos, **kwargs)])


@pytest.mark.parametrize('size', ['A0', 'E'])
def test_the_largest_sheet_offers_no_larger_sheet(kendraw, size):
    make = getattr(Sheet, size)
    _first, second = _sequence(kendraw, hole_plate(make(scale='1:1')),
                               hole_plate(make(scale='2:1')))
    assert second == (
        'At 2:1 the front and top views run past the left border by '
        '2.7 mm. Move them, or use 1:1.',)


def test_a_right_overflow_names_the_next_sheet_that_clears(kendraw):
    # B at 2:1: x 340..420 against a right border at 419.1.
    bbox, pos = (-20.0, -5.0, 20.0, 5.0), (380.0, 230.0)
    _first, second = _sequence(kendraw, _one(Sheet.B(scale='1:1'), bbox, pos),
                               _one(Sheet.B(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs past the right border by 0.9 mm. '
        'Move it, or use 1:1, or sheet C or larger.',)


def test_a_metric_sheet_offers_a_metric_sheet(kendraw):
    # A3 at 2:1: x 340..420 against a right border at 407.3.
    bbox, pos = (-20.0, -5.0, 20.0, 5.0), (380.0, 230.0)
    _first, second = _sequence(kendraw, _one(Sheet.A3(scale='1:1'), bbox, pos),
                               _one(Sheet.A3(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs past the right border by 12.7 mm. '
        'Move it, or use 1:1, or sheet A2 or larger.',)


def test_a_left_overflow_offers_no_larger_sheet(kendraw):
    # x 5..45 and y 9..41 at 2:1: 7.7 mm past the left border, 3.7 mm
    # past the bottom one. Neither moves on a larger sheet.
    bbox, pos = (-10.0, -8.0, 10.0, 8.0), (25.0, 25.0)
    _first, second = _sequence(kendraw, _one(Sheet.B(scale='1:1'), bbox, pos),
                               _one(Sheet.B(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs past the left and bottom borders by '
        'up to 7.7 mm. Move it, or use 1:1.',)


def test_the_title_block_is_cleared_by_a_larger_sheet(kendraw):
    # y 100..120 at 2:1 lands on B's title block (y 12.7..104.7); at 1:1
    # it sits at 105..115, just above it.
    bbox, pos = (-10.0, -5.0, 10.0, 5.0), (320.0, 110.0)
    _first, second = _sequence(kendraw, _one(Sheet.B(scale='1:1'), bbox, pos),
                               _one(Sheet.B(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs into the title block. Move it, or '
        'use 1:1, or sheet C or larger.',)


def test_a_crossing_inside_the_tolerance_is_silent(kendraw):
    # x_max 419.13 at 2:1: 0.03 mm past the 419.1 border.
    bbox, pos = (-20.0, -5.0, 20.0, 5.0), (379.13, 230.0)
    _first, second = _sequence(kendraw, _one(Sheet.B(scale='1:1'), bbox, pos),
                               _one(Sheet.B(scale='2:1'), bbox, pos))
    assert second == ()


def test_an_own_scale_view_is_offered_a_sheet_not_a_scale(kendraw):
    # B to A at 1:1: DETAIL A (4:1) at x 170..210 runs past A's right
    # border at 203.2. A smaller sheet scale would not move it.
    def detail(sheet):
        return StubDrawing(sheet, [
            DetailView((-5.0, -5.0, 5.0, 5.0), (190.0, 200.0), scale=4.0)])
    _first, second = _sequence(kendraw, detail(Sheet.B(scale='1:1')),
                               detail(Sheet.A(scale='1:1')))
    assert second == (
        'At 1:1 DETAIL A runs past the right border by 6.8 mm. Move it, '
        'or use sheet B or larger.',)


@pytest.mark.parametrize('before, after, words, half', [
    (1.0, 2.5, '2.5:1', 40.0),
    (0.2, 0.4, '1:2.5', 250.0),
    # Not 1:3.33333 or 1:1.33333 (#4342 Drawings r780_ LOW-2).
    (0.1, 0.3, '3:10', 300.0),
    (0.5, 0.75, '3:4', 120.0),
])
def test_a_numeric_scale_is_spelled_as_a_ratio(kendraw, before, after, words,
                                                half):
    bbox, pos = (-half, -4.0, half, 4.0), (90.0, 150.0)
    _first, second = _sequence(kendraw, _one(Sheet.B(scale=before), bbox, pos),
                               _one(Sheet.B(scale=after), bbox, pos))
    assert len(second) == 1
    assert second[0].startswith(f'At {words} the front view runs past ')


def test_the_fit_line_comes_after_the_run_warnings(kendraw):
    def noisy(drawing, out, **_kwargs):
        result = _reuse(drawing, out)
        result.warnings = ['the parts list has no rows']
        return result
    cache = DrawingCache()
    seen = []
    for sheet in (Sheet.B(scale='1:1'), Sheet.B(scale='2:1')):
        result = render_drawing(kendraw, out=kendraw.with_suffix('.svg'),
                                drawing=hole_plate(sheet), cache=cache,
                                _reuse=noisy)
        assert result.ok, result.error
        seen.append(result.warnings)
    assert seen[0] == ('the parts list has no rows',)
    assert seen[1] == (
        'the parts list has no rows',
        'At 2:1 the front and top views run past the left border by '
        '2.7 mm. Move them, or use 1:1.')


# ── #4342 follow-ups (UXC r779_ MEDIUM and LOW, Drawings r780_ LOW-1) ──

def test_a_view_centred_on_the_title_block_is_offered_no_scale(kendraw):
    # A4 at 2:1: x 210..290 runs 5.7 mm past the right border at 284.3;
    # the centre (250, 100) is on the title block (x 94.3..284.3, y
    # 12.7..104.7), so no scale takes it off. On main this offered 1:500.
    bbox, pos = (-20.0, -5.0, 20.0, 5.0), (250.0, 100.0)
    _first, second = _sequence(kendraw, _one(Sheet.A4(scale='1:1'), bbox, pos),
                               _one(Sheet.A4(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs past the right border by 5.7 mm. '
        'Move it, or use sheet A2 or larger.',)


def test_a_view_centred_off_the_title_block_keeps_its_scale(kendraw):
    # The same view with its centre at y 110, 5.3 mm above the title
    # block's top (104.7): at 2:1 (y 100..120) it runs into the block
    # and past the right border, and 1:1 (y 105..115) clears both.
    bbox, pos = (-20.0, -5.0, 20.0, 5.0), (250.0, 110.0)
    _first, second = _sequence(kendraw, _one(Sheet.A4(scale='1:1'), bbox, pos),
                               _one(Sheet.A4(scale='2:1'), bbox, pos))
    assert second == (
        'At 2:1 the front view runs past the right border by 5.7 mm and '
        'into the title block. Move it, or use 1:1, or sheet A2 or '
        'larger.',)


def test_a_crossing_another_view_keeps_on_a_larger_sheet_does_not_hide_it(
        kendraw):
    # The top view already sat 7.7 mm past B's left border at 1:1 and
    # still does on C; only the front view's right crossing is new, and
    # C clears that one, so C is still offered (Drawings r780_ LOW-1).
    def two(sheet):
        return StubDrawing(sheet, [
            StubView((-20.0, -5.0, 20.0, 5.0), (380.0, 230.0)),
            StubView((-10.0, -5.0, 10.0, 5.0), (15.0, 200.0),
                     projection='top', scale=1.0),
        ])
    _first, second = _sequence(kendraw, two(Sheet.B(scale='1:1')),
                               two(Sheet.B(scale='2:1')))
    assert second == (
        'At 2:1 the front view runs past the right border by 0.9 mm. '
        'Move it, or use 1:1, or sheet C or larger.',)
