"""
tests/test_drawing_surface_finish.py
=====================================
Surface texture symbols — ASME Y14.36M, the D5 tail the D6 outline §5
recommended moving out of D6.

What is asserted, and what is not
---------------------------------
The **symbol** is asserted: three kinds, both legs at 60° to the
surface, the long one twice the short, the removal bar closing an
equilateral triangle, the no-removal circle tangent to both legs. Those
are the shape, and the shape is what a shop reads first.

The **field positions** are not asserted as standards facts. Where the
roughness value and the lay symbol sit relative to the extension line is
a layout choice this seat has not checked against the text of Y14.36M,
and the module docstring says so — the same disclosure
``parts_list.py`` makes about its row order. What the tests below pin
about them is internal consistency: that a bare roughness goes in the
crook, that anything hung off the line brings the line out, and that the
four backends are handed one geometry rather than four.

That disclaimer is worth more here than in the parts list, because on
this symbol **position is the field name**. Nothing is labelled: a
reader knows ``0.8`` is a sampling length rather than a roughness by
where it sits. So the tests that matter most are the ones saying a new
field did not move an old one — ``TestNothingThatShippedMoves`` — since
that is the only way an existing drawing could come to mean something
different without anyone editing it.

The kind is not defaulted
-------------------------
``NO_REMOVE`` on a face somebody then machines is scrap; ``REMOVE`` on
a face meant to stay as cast is a part that costs more than it should.
Neither is a typographic error, so an author says which they mean.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.annotation import (                    # noqa: E402
    SurfaceFinish,
    SurfaceKind,
    compute_surface_finish_geometry,
)
from kenforma.drawing.annotation.surface_finish import (     # noqa: E402
    FINISH_ALL_AROUND_RADIUS_MM,
    FINISH_FIELD_COLUMN_MM,
    FINISH_LEG_ANGLE_DEG,
    FINISH_LEG_RATIO,
    LAY_ASCII,
    _circles,
    _text_width,
)

#: The fields D5 shipped, as one drawing would carry them.
D5_FIELDS = dict(kind=SurfaceKind.REMOVE, roughness='1.6',
                 process='GROUND', lay='⊥', allowance='2')


def _geom(**kwargs):
    kwargs.setdefault('kind', SurfaceKind.ANY)
    kwargs.setdefault('pos', (0.0, 0.0))
    return compute_surface_finish_geometry(SurfaceFinish(**kwargs), None)


def _angle_to_horizontal(a, b):
    """The acute angle between ``a→b`` and the surface it sits on.

    Folded to the acute side because the two legs lean opposite ways:
    the left-leaning one bears 120° and is still at 60° to the surface,
    which is what the standard specifies and what a protractor on the
    sheet would read.
    """
    bearing = abs(math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])))
    return min(bearing, 180.0 - bearing)


# ── The symbol ───────────────────────────────────────────────────────────────

class TestTheTick:

    def test_both_legs_meet_the_surface_at_sixty_degrees(self):
        g = _geom()

        for end in (g.short_end, g.long_end):
            angle = _angle_to_horizontal(g.apex, end)
            assert angle == pytest.approx(FINISH_LEG_ANGLE_DEG), (
                'the 60° legs are what make this a surface texture symbol '
                'rather than a tick')

    def test_the_legs_lean_opposite_ways(self):
        g = _geom()

        assert g.short_end[0] < g.apex[0] < g.long_end[0]
        assert g.short_end[1] > g.apex[1]
        assert g.long_end[1] > g.apex[1]

    def test_the_long_leg_is_twice_the_short_one(self):
        g = _geom()

        short = math.dist(g.apex, g.short_end)
        long_ = math.dist(g.apex, g.long_end)
        assert long_ == pytest.approx(short * FINISH_LEG_RATIO), (
            'the ratio is what tells the symbol from a stray tick at a '
            'glance')

    def test_the_apex_is_the_point_the_author_placed(self):
        g = _geom(pos=(120.0, 45.0))

        assert g.apex == (120.0, 45.0)


class TestTheThreeKinds:

    def test_any_method_is_the_bare_tick(self):
        g = _geom(kind=SurfaceKind.ANY)

        assert g.bar is None
        assert g.circle is None

    def test_removal_required_closes_an_equilateral_triangle(self):
        g = _geom(kind=SurfaceKind.REMOVE)

        assert g.bar is not None
        left, right = g.bar
        assert left == g.short_end, 'the bar starts at the short leg top'
        assert left[1] == pytest.approx(right[1]), 'and is horizontal'

        side = math.dist(left, right)
        assert math.dist(g.apex, left) == pytest.approx(side)
        assert math.dist(g.apex, right) == pytest.approx(side), (
            'two 60° legs closed by a horizontal bar is equilateral, and '
            'if it is not then one of the three numbers has drifted')

    def test_removal_prohibited_inscribes_a_circle(self):
        g = _geom(kind=SurfaceKind.NO_REMOVE)

        assert g.circle is not None
        (cx, cy), r = g.circle

        def distance_to_leg(end):
            (ax, ay), (bx, by) = g.apex, end
            dx, dy = bx - ax, by - ay
            return abs(dx * (ay - cy) - (ax - cx) * dy) / math.hypot(dx, dy)

        assert distance_to_leg(g.short_end) == pytest.approx(r)
        assert distance_to_leg(g.long_end) == pytest.approx(r), (
            'the circle is tangent to both legs, or it is a circle that '
            'happens to be near a tick')

    def test_the_circle_sits_inside_the_vee(self):
        g = _geom(kind=SurfaceKind.NO_REMOVE)
        (_cx, cy), r = g.circle

        assert cy - r > g.apex[1]
        assert cy + r == pytest.approx(g.short_end[1])

    def test_a_kind_is_required(self):
        with pytest.raises(ValueError, match='needs a kind'):
            SurfaceFinish(pos=(0.0, 0.0))

    def test_a_string_is_not_a_kind(self):
        with pytest.raises(ValueError, match='SurfaceKind'):
            SurfaceFinish(kind='REMOVE', pos=(0.0, 0.0))


# ── The fields ───────────────────────────────────────────────────────────────

class TestWhereTheFieldsGo:

    def test_a_bare_roughness_sits_in_its_own_slot_not_the_crook(self):
        """**Changed by Andrew's decision of 2026-09-09.**

        A bare Ra used to be drawn in the crook of the vee, and that is
        the one position whose x depends on nothing — which is exactly
        what makes it a collapse toward the check mark. Under the
        decision the roughness sits in its standard slot above the
        extension line whether or not anything else is on the symbol,
        so a reader finds it in the same place every time.
        """
        g = _geom(roughness='1.6')

        assert g.extension is not None, (
            'the roughness slot is on the extension line, so the line '
            'comes out for it')
        assert [t[2] for t in g.texts] == ['1.6']
        x, y, _text, anchor = g.texts[0]
        assert x > g.long_end[0] and anchor == 'start'
        assert y > g.long_end[1], 'roughness is the row above the line'

    def test_and_it_lands_where_it_would_with_every_neighbour_present(self):
        """The property the decision is for, stated once directly."""
        alone = _geom(roughness='1.6')
        crowded = _geom(roughness='1.6', process='GROUND', lay='X',
                        cutoff='0.8', other_roughness='Rz 6.3')

        assert (_text(alone, '1.6')[:2]
                == pytest.approx(_text(crowded, '1.6')[:2]))

    def test_a_process_brings_out_the_extension_line(self):
        g = _geom(roughness='0.8', process='GROUND')

        assert g.extension is not None
        left, right = g.extension
        assert left == g.long_end
        assert left[1] == pytest.approx(right[1])
        assert right[0] > left[0]
        assert [t[2] for t in g.texts] == ['0.8', 'GROUND']

    def test_a_lay_symbol_does_too_and_sits_below_the_line(self):
        g = _geom(lay='X')

        assert g.extension is not None
        (_x, y, text, _anchor), = g.texts
        assert text == 'X'
        assert y < g.long_end[1]

    def test_an_allowance_goes_left_of_the_vee(self):
        g = _geom(kind=SurfaceKind.REMOVE, allowance='2')

        (x, y, text, anchor), = g.texts
        assert text == '2' and anchor == 'end'
        assert x < g.apex[0]

    def test_a_symbol_with_nothing_on_it_still_draws(self):
        """The bare tick is a real callout: 'any method, unspecified'."""
        g = _geom()

        assert g.texts == ()
        assert g.apex and g.short_end and g.long_end


class TestTheLaySymbolDegrades:
    """⊥ has no glyph in the PDF backend's font and none in a DXF
    reader's SHX font. It came out of the first render as a notdef box,
    which is what a glyph nobody checked does."""

    def test_unicode_when_the_backend_can_draw_it(self):
        g = compute_surface_finish_geometry(
            SurfaceFinish(kind=SurfaceKind.ANY, lay='⊥', pos=(0.0, 0.0)),
            None, ascii_only=False)

        assert g.texts[0][2] == '⊥'

    def test_spelled_out_when_it_cannot(self):
        g = compute_surface_finish_geometry(
            SurfaceFinish(kind=SurfaceKind.ANY, lay='⊥', pos=(0.0, 0.0)),
            None, ascii_only=True)

        assert g.texts[0][2] == 'PERP', (
            'spelled out rather than a near-miss like T — a wrong symbol '
            'on a shop drawing is worse than a spelled-out one')

    def test_the_ascii_lay_symbols_pass_through(self):
        for glyph in ('X', 'M', 'C', 'R', 'P', '='):
            g = compute_surface_finish_geometry(
                SurfaceFinish(kind=SurfaceKind.ANY, lay=glyph,
                              pos=(0.0, 0.0)), None, ascii_only=True)
            assert g.texts[0][2] == glyph

    def test_every_mapping_is_ascii_on_the_far_side(self):
        for fallback in LAY_ASCII.values():
            assert fallback.isascii(), (
                f'{fallback!r} is the fallback for a backend that cannot '
                f'draw non-ASCII, so it had better be ASCII')

    def test_an_authors_own_string_is_not_rewritten(self):
        g = compute_surface_finish_geometry(
            SurfaceFinish(kind=SurfaceKind.ANY, lay='SPIRAL',
                          pos=(0.0, 0.0)), None, ascii_only=True)

        assert g.texts[0][2] == 'SPIRAL'


# ── Anchoring ────────────────────────────────────────────────────────────────

class TestAnchoring:

    def test_a_bare_pos_is_a_general_requirement_and_has_no_leader(self):
        """Unlike a datum symbol, which asserts that *this face* is A and
        is meaningless without one, a texture requirement is often a
        general one covering every surface not otherwise marked."""
        from kenforma.drawing.annotation.surface_finish import _has_leader

        assert not _has_leader(_geom(roughness='3.2'))

    def test_no_applies_to_and_no_pos_is_refused(self):
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        with pytest.raises(AnchorUnresolved, match='Y14.36M'):
            compute_surface_finish_geometry(
                SurfaceFinish(kind=SurfaceKind.ANY), Drawing(sheet=Sheet.B()))


# ── One geometry, four backends ──────────────────────────────────────────────

def test_every_backend_is_handed_the_same_geometry(monkeypatch):
    """Placement computed once and formatted four times, which is what
    the outline meant by 'needs no new machinery'."""
    import kenforma.drawing.annotation.surface_finish as module

    finish = SurfaceFinish(kind=SurfaceKind.REMOVE, roughness='1.6',
                           pos=(50.0, 50.0))
    seen = {}
    for name in ('svg', 'pdf', 'latex', 'dxf'):
        monkeypatch.setattr(
            module, f'_emit_surface_finish_{name}',
            lambda backend, geom, _n=name: seen.__setitem__(_n, geom))

    class _Backend:
        ascii_glyphs = False

    backend = _Backend()
    finish.render(backend, None)
    finish.render_pdf(backend, None)
    finish.render_latex(backend, None)
    finish.render_dxf(backend, None)

    assert set(seen) == {'svg', 'pdf', 'latex', 'dxf'}
    assert seen['svg'] == seen['pdf'] == seen['latex'] == seen['dxf']


# ── On a shipped sheet ───────────────────────────────────────────────────────

@pytest.mark.occ
@pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                         ('latex', 'tex'), ('dxf', 'dxf')])
def test_the_bracket_sheet_carries_one_through_every_backend(backend, ext,
                                                             tmp_path):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from pathlib import Path

    from kenforma.drawing._runner import draw_kendraw_file

    source = Path(__file__).parent.parent / 'drawings' / 'bracket.kendraw'
    result = draw_kendraw_file(source, out=tmp_path / f'b.{ext}',
                               backend=backend)

    assert result.success, result.errors
    assert result.warnings == [], result.warnings
    assert result.drawing.last_export_skips == ()
    assert any(isinstance(a, SurfaceFinish)
               for a in result.drawing.annotations)


# ── The fields Y14.36M has that D5 did not ───────────────────────────────────

def _text(geom, value):
    """The one text entry carrying ``value``, or a clear failure."""
    matches = [t for t in geom.texts if t[2] == value]
    assert len(matches) == 1, f'{value!r} appears {len(matches)} times'
    return matches[0]


class TestTheRowBelowTheLine:
    """Lay, sampling length and other-roughness share it, in that order."""

    def test_all_three_sit_below_the_extension_line(self):
        geom = _geom(**dict(D5_FIELDS, cutoff='0.8',
                            other_roughness='Rz 6.3'))
        line_y = geom.extension[0][1]

        for value in ('⊥', '0.8', 'Rz 6.3'):
            assert _text(geom, value)[1] < line_y

    def test_they_run_left_to_right_in_the_order_they_are_read(self):
        geom = _geom(**dict(D5_FIELDS, cutoff='0.8',
                            other_roughness='Rz 6.3'))
        xs = [_text(geom, v)[0] for v in ('⊥', '0.8', 'Rz 6.3')]

        assert xs == sorted(xs)
        assert len(set(xs)) == 3, 'two fields in one position is one field'

    @pytest.mark.parametrize('field,value', [('cutoff', '0.8'),
                                             ('other_roughness', 'Rz 6.3'),
                                             ('lay', '⊥')])
    def test_any_of_them_alone_brings_the_line_out(self, field, value):
        """A field positioned *under* a line has no position when the
        line is not drawn."""
        geom = _geom(kind=SurfaceKind.ANY, **{field: value})

        assert geom.extension is not None

    def test_the_line_is_long_enough_for_the_lower_row(self):
        """It used to be sized from the upper row alone, which was right
        while nothing but a one-character lay symbol sat below. An
        extension line that stops short of the text it carries is a line
        drawn under half a value."""
        geom = _geom(kind=SurfaceKind.ANY, lay='⊥', cutoff='0.8',
                     other_roughness='Rz 6.3')
        right_end = geom.extension[1][0]

        assert right_end > _text(geom, 'Rz 6.3')[0]

    def test_a_long_upper_row_still_wins_when_it_is_the_longer_one(self):
        geom = _geom(kind=SurfaceKind.ANY, roughness='1.6',
                     process='ELECTROLESS NICKEL PLATE', lay='X')
        right_end = geom.extension[1][0]

        assert right_end > _text(geom, 'ELECTROLESS NICKEL PLATE')[0]


class TestWaviness:

    def test_height_and_spacing_are_joined_by_the_standards_hyphen(self):
        geom = _geom(kind=SurfaceKind.ANY, roughness='1.6',
                     waviness_height='0.05', waviness_spacing='2.5')

        assert _text(geom, '0.05-2.5')

    def test_a_lone_height_carries_no_hyphen(self):
        """A height followed by a dash reads as a range whose other end
        went missing."""
        geom = _geom(kind=SurfaceKind.ANY, roughness='1.6',
                     waviness_height='0.05')

        assert _text(geom, '0.05')
        assert not [t for t in geom.texts if t[2].endswith('-')]

    def test_it_sits_above_the_roughness_in_the_crook(self):
        geom = _geom(kind=SurfaceKind.ANY, roughness='1.6',
                     waviness_height='0.05', waviness_spacing='2.5')

        assert _text(geom, '0.05-2.5')[1] > _text(geom, '1.6')[1]
        assert _text(geom, '0.05-2.5')[3] == _text(geom, '1.6')[3], (
            'the two are read as a stack, so they share an anchor')

    def test_and_above_it_on_the_extension_line_too(self):
        geom = _geom(**dict(D5_FIELDS, waviness_height='0.05',
                            waviness_spacing='2.5'))

        assert _text(geom, '0.05-2.5')[1] > _text(geom, '1.6')[1]
        assert _text(geom, '0.05-2.5')[0] == pytest.approx(
            _text(geom, '1.6')[0])

    def test_waviness_alone_brings_the_line_out(self):
        """**Changed 2026-09-09.** Waviness stacks above the roughness
        row, which is on the extension line, so its standard position
        needs the line whether or not a roughness is there too. It used
        to be drawn in the crook when alone — the same collapse the
        roughness had."""
        assert _geom(kind=SurfaceKind.ANY,
                     waviness_height='0.05').extension is not None


class TestAllAround:

    def test_the_circle_sits_at_the_kink(self):
        geom = _geom(**dict(D5_FIELDS, all_around=True))
        centre, radius = geom.all_around

        assert centre == geom.long_end
        assert radius == pytest.approx(FINISH_ALL_AROUND_RADIUS_MM)

    def test_it_is_not_drawn_unless_asked_for(self):
        assert _geom(**D5_FIELDS).all_around is None

    def test_the_text_clears_it(self):
        """The first render drew the circle through the roughness value,
        which reads as a struck-through number rather than as two
        symbols that happen to overlap."""
        geom = _geom(**dict(D5_FIELDS, all_around=True))
        centre, radius = geom.all_around

        assert _text(geom, '1.6')[0] > centre[0] + radius

    def test_the_line_grows_by_what_the_text_moved(self):
        """Or the value the circle pushed right would hang off the end
        of the line it is meant to sit on."""
        without = _geom(**D5_FIELDS)
        with_ = _geom(**dict(D5_FIELDS, all_around=True))

        moved = _text(with_, '1.6')[0] - _text(without, '1.6')[0]
        grew = with_.extension[1][0] - without.extension[1][0]

        assert moved == pytest.approx(grew)

    def test_a_no_removal_symbol_can_carry_both_circles(self):
        """They mean different things — one is 'do not machine this',
        the other 'this applies all the way round' — so one must not
        stand in for the other."""
        geom = _geom(kind=SurfaceKind.NO_REMOVE, roughness='3.2',
                     all_around=True)

        assert geom.circle and geom.all_around
        assert len(_circles(geom)) == 2
        assert geom.circle[0] != geom.all_around[0]

    def test_the_collector_is_what_the_backends_read(self):
        """A circle added to three emitters and not the fourth is a
        requirement that quietly disappears from one backend."""
        import kenforma.drawing.annotation.surface_finish as module
        import inspect

        for name in ('svg', 'pdf', 'latex', 'dxf'):
            source = inspect.getsource(
                getattr(module, f'_emit_surface_finish_{name}'))
            assert '_circles(geom)' in source, (
                f'the {name} emitter reads the circles some other way')

    @pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                             ('latex', 'tex'), ('dxf', 'dxf')])
    def test_a_sheet_carrying_the_whole_field_set_renders(self, backend, ext,
                                                          tmp_path):
        pytest.importorskip('reportlab')
        if backend == 'dxf':
            pytest.importorskip('ezdxf')
        from kenforma.drawing.backend import get_backend

        drawing = Drawing(sheet=Sheet.B())
        drawing.annotate(SurfaceFinish(
            pos=(120.0, 150.0), cutoff='0.8', other_roughness='Rz 6.3',
            waviness_height='0.05', waviness_spacing='2.5', all_around=True,
            **D5_FIELDS))

        renderer = get_backend(backend)
        out = renderer.render(drawing, tmp_path / f'f.{ext}', strict=True)

        assert renderer.skipped == []
        assert out.stat().st_size > 0


class TestNothingThatShippedMoves:
    """Position is the field name on this symbol, so a new field that
    nudged an old one would change what an existing drawing says
    without anyone editing it."""

    @pytest.mark.parametrize('added', [
        dict(cutoff='0.8'),
        dict(other_roughness='Rz 6.3'),
        dict(waviness_height='0.05', waviness_spacing='2.5'),
        dict(cutoff='0.8', other_roughness='Rz 6.3',
             waviness_height='0.05', waviness_spacing='2.5'),
    ])
    def test_the_d5_fields_stay_exactly_where_they_were(self, added):
        """Still true, and now true by construction rather than by
        luck: the columns are fixed, so adding a field cannot move
        one that was already there."""
        before = _geom(**D5_FIELDS)
        after = _geom(**dict(D5_FIELDS, **added))

        for value in ('1.6', 'GROUND', '⊥', '2'):
            assert _text(after, value)[:2] == pytest.approx(
                _text(before, value)[:2]), f'{value} moved'

    def test_and_so_does_the_symbol_itself(self):
        before = _geom(**D5_FIELDS)
        after = _geom(**dict(D5_FIELDS, cutoff='0.8', all_around=True))

        assert (after.apex, after.short_end, after.long_end, after.bar) == \
            (before.apex, before.short_end, before.long_end, before.bar)

    def test_all_around_is_the_one_thing_that_does_move_them(self):
        """Because the circle sits on the kink everything is measured
        from. Stated as an assertion so it is a decision rather than a
        surprise."""
        before = _geom(**D5_FIELDS)
        after = _geom(**dict(D5_FIELDS, all_around=True))

        assert _text(after, '1.6')[0] > _text(before, '1.6')[0]
        assert _text(after, '2')[:2] == pytest.approx(
            _text(before, '2')[:2]), 'the allowance is beside the vee, not '\
                                     'the kink, so it does not move'

    def test_a_bare_roughness_callout_moves_and_this_class_says_so(self):
        """**The one shipped callout Andrew's decision does move**, and
        the exception this class exists to make visible rather than
        quiet.

        ``drawings/bracket.kendraw`` carries a bare ``1.6``. It used to
        be drawn in the crook of the vee with no extension line; it now
        sits in the roughness slot with the line under it. That is the
        decision working — the crook is the collapse — and it is the
        only shipped sheet whose surface-texture symbol changes.

        Still one text and still no all-around circle: what moved is
        where the value sits, not what the symbol says.
        """
        geom = _geom(kind=SurfaceKind.REMOVE, roughness='1.6')

        assert geom.extension is not None
        assert geom.all_around is None
        assert len(geom.texts) == 1
        x, y, text, anchor = geom.texts[0]
        assert (text, anchor) == ('1.6', 'start')
        assert x > geom.long_end[0] and y > geom.long_end[1]


# ── The eight fields, and the five that are blank ────────────────────────────

class TestThreeOfEightFields:
    """Andrew's decision of 2026-09-09, pinned on the case he named: a
    symbol using **three of the eight fields**.

    The eight are ``roughness``, ``process``, ``lay``, ``cutoff``,
    ``other_roughness``, ``waviness_height``, ``waviness_spacing`` and
    ``allowance``. This class carries three of them and asserts that the
    three land exactly where they would with all eight present — which
    is the whole content of "unused fields are left blank, never
    collapsed toward the check mark".

    Why a sparse case rather than a full one: a symbol carrying every
    field cannot demonstrate a collapse, because there is nothing absent
    to collapse into. The bug the decision removes only shows when a
    field is missing.
    """

    #: Three of the eight, chosen to leave a hole in each row: the
    #: ``process`` column above is empty between ``roughness`` and the
    #: line's end, and ``cutoff`` sits below with ``lay`` absent to its
    #: left — so a cursor-based layout would slide it left into the lay
    #: position, which is where a reader looks for a lay symbol.
    THREE = dict(kind=SurfaceKind.REMOVE, roughness='1.6',
                 cutoff='0.8', other_roughness='Rz 6.3')

    #: The same symbol with every field it can carry.
    ALL_EIGHT = dict(kind=SurfaceKind.REMOVE, roughness='1.6',
                     process='GROUND', lay='X', cutoff='0.8',
                     other_roughness='Rz 6.3', waviness_height='0.05',
                     waviness_spacing='2.5', allowance='2')

    def test_the_three_are_drawn_and_the_five_are_not(self):
        geom = _geom(**self.THREE)
        drawn = {t[2] for t in geom.texts}

        assert drawn == {'1.6', '0.8', 'Rz 6.3'}

    @pytest.mark.parametrize('value', ['1.6', '0.8', 'Rz 6.3'])
    def test_each_lands_where_it_would_with_all_eight(self, value):
        """The assertion the decision reduces to."""
        sparse = _text(_geom(**self.THREE), value)
        full = _text(_geom(**self.ALL_EIGHT), value)

        assert sparse[:2] == pytest.approx(full[:2]), (
            f'{value!r} sits at {sparse[:2]} with three fields and '
            f'{full[:2]} with eight — it collapsed')

    def test_the_cutoff_does_not_slide_into_the_lay_position(self):
        """The specific misreading this prevents. Nothing on this symbol
        is labelled, so a sampling length sitting where a lay symbol
        belongs is not untidy — it is a different requirement."""
        with_lay = _geom(**dict(self.THREE, lay='X'))
        without = _geom(**self.THREE)

        lay_x = _text(with_lay, 'X')[0]
        cutoff_x = _text(without, '0.8')[0]

        assert cutoff_x > lay_x, (
            'the cutoff took the lay column when no lay was given')
        assert cutoff_x == pytest.approx(_text(with_lay, '0.8')[0])

    def test_the_columns_are_one_pitch_apart(self):
        """Where the gap a blank field leaves comes from."""
        geom = _geom(**self.ALL_EIGHT)

        assert (_text(geom, '0.8')[0] - _text(geom, 'X')[0]
                == pytest.approx(FINISH_FIELD_COLUMN_MM))
        assert (_text(geom, 'Rz 6.3')[0] - _text(geom, '0.8')[0]
                == pytest.approx(FINISH_FIELD_COLUMN_MM))

    def test_the_extension_line_covers_the_rightmost_value(self):
        """A fixed column can be overrun by a long value; the line
        grows to cover it rather than the neighbour being pushed."""
        geom = _geom(**self.THREE)
        right_edge = max(x + _text_width(t) for x, _y, t, _a in geom.texts)

        assert geom.extension[1][0] >= right_edge

    @pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                             ('latex', 'tex'), ('dxf', 'dxf')])
    def test_the_sparse_symbol_renders_in_every_backend(self, backend, ext,
                                                        tmp_path):
        if backend == 'pdf':
            pytest.importorskip('reportlab')
        if backend == 'dxf':
            pytest.importorskip('ezdxf')
        from kenforma.drawing.backend import get_backend

        drawing = Drawing(sheet=Sheet.B())
        drawing.annotate(SurfaceFinish(pos=(120.0, 150.0), **self.THREE))

        renderer = get_backend(backend)
        out = renderer.render(drawing, tmp_path / f's.{ext}', strict=True)

        assert renderer.skipped == []
        assert out.stat().st_size > 0
