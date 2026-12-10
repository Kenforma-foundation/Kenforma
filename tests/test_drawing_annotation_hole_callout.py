"""
tests/test_drawing_annotation_hole_callout.py
=============================================
``HoleCallout`` — drawing text from ``Part.hole`` wizard metadata.

Two layers, same split as the radial tests:

1. **Pure-Python** (this file) — format every kind from stamped
   params, refuse a feature that has no ``hole_kind``, bind
   ``HoleCallout.of`` to a real ``Part.hole`` wall, SVG render via
   a stub ``ViewCircle``.

2. **OCC-gated** — the shipped sheet
   ``drawings/hole_plate.kendraw``. Lives in
   ``test_drawing_hole_callout_sheet.py``. The drawings sweep
   already renders every ``.kendraw`` through all four backends;
   that file asserts the *words* this annotation is for.

The thing that must not be wrong
--------------------------------
A tapped hole's callout is the **thread spec**, not the tap-drill
diameter HLR measures. A clearance hole's callout is the **drilled
size**, not the fastener name. Both facts are on ``feature.params``
because #645 put them there. A formatter that printed ⌀6.8 for an
M8 tap (the tap drill) would be a correct cylinder and a wrong
instruction.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.annotation import (
    HoleCallout,
    format_hole_callout,
    hole_bore_face,
    hole_feature,
    thread_is_left_hand,
)
from kenforma.drawing.annotation._symbols import (
    CONICAL_TAPER_SYMBOL,
    COUNTERBORE_SYMBOL,
    COUNTERSINK_SYMBOL,
    DEPTH_SYMBOL,
    DIAMETER_SYMBOL,
    LH_TEXT,
    SPOTFACE_SYMBOL,
    THRU_TEXT,
    glyph_for,
)
from kenforma.drawing.view import HiddenLineData, OrthographicView, ViewCircle
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


# ── Helpers ───────────────────────────────────────────────────────────────────

DIA = DIAMETER_SYMBOL['svg']
THRU = THRU_TEXT['svg']
DEPTH = DEPTH_SYMBOL['svg']
CBORE = COUNTERBORE_SYMBOL['svg']
CSINK = COUNTERSINK_SYMBOL['svg']
SPOT = SPOTFACE_SYMBOL['svg']
TAPER = CONICAL_TAPER_SYMBOL['svg']
LH = LH_TEXT['svg']


def _plate(thickness_mm: float = 8.0) -> Part:
    part = Part(
        name='plate', units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(), registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = 8.0):
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


class _FakePart:
    def __init__(self, name='fake'):
        self.name = name
        self._features = {}

    def named_faces(self):
        return []

    def get_feature(self, name):
        return self._features.get(name)


class _StubViewCircle:
    def __init__(self, view, centre=(0.0, 0.0), radius=4.5):
        self.view = view
        self.geom_ref = object()
        self._centre = centre
        self._radius = radius

    def resolve(self):
        return (self._centre, self._radius)


class _StubView(OrthographicView):
    def __post_init__(self):
        super().__post_init__()
        data = HiddenLineData()
        data.bbox = (-10.0, -10.0, 10.0, 10.0)
        self._hidden_line_data = data


class _StubDrawing:
    default_tolerance = None


def _make_circle(part=None):
    view = _StubView(part=part or _FakePart(), projection='top',
                     pos=(160, 160), scale=1.0)
    return _StubViewCircle(view=view)


# ── Symbol registry ───────────────────────────────────────────────────────────

class TestHoleWizardSymbols:

    def test_counterbore_is_unicode_2334(self):
        assert COUNTERBORE_SYMBOL['svg'] == '\u2334'

    def test_countersink_is_unicode_2335(self):
        assert COUNTERSINK_SYMBOL['svg'] == '\u2335'

    def test_depth_is_downwards_arrow_from_bar(self):
        assert DEPTH_SYMBOL['svg'] == '\u21A7'

    def test_spotface_is_the_sf_spelling(self):
        # No dedicated Unicode glyph — Y14.5 hole-callout
        # letters SF, same as THRU / CR. Every backend that
        # already carries ⌴ / ⌵ / ↧ carries SF the same way.
        assert SPOTFACE_SYMBOL['svg'] == 'SF'
        assert SPOTFACE_SYMBOL['latex'] == 'SF'
        assert glyph_for(SPOTFACE_SYMBOL, 'svg') == 'SF'
        assert glyph_for(SPOTFACE_SYMBOL, 'latex') == 'SF'
        assert glyph_for(SPOTFACE_SYMBOL, 'dxf') == 'SF'
        assert glyph_for(SPOTFACE_SYMBOL, 'pdf') == 'SF'

    def test_conical_taper_is_unicode_2332(self):
        assert CONICAL_TAPER_SYMBOL['svg'] == '\u2332'
        assert CONICAL_TAPER_SYMBOL['latex'] == '\u2332'
        assert glyph_for(CONICAL_TAPER_SYMBOL, 'svg') == '\u2332'
        assert glyph_for(CONICAL_TAPER_SYMBOL, 'latex') == '\u2332'
        assert glyph_for(CONICAL_TAPER_SYMBOL, 'dxf') == '\u2332'
        assert glyph_for(CONICAL_TAPER_SYMBOL, 'pdf') == '\u2332'

    def test_thru_is_the_word(self):
        assert glyph_for(THRU_TEXT, 'svg') == 'THRU'
        assert glyph_for(THRU_TEXT, 'latex') == 'THRU'

    def test_lh_is_the_y14_6_spelling(self):
        # No dedicated Unicode glyph — Y14.6 screw-thread
        # letters LH, same as THRU / SF / CR. Right-hand
        # is the default and is omitted. Every backend
        # that already carries those hole-callout letters
        # carries LH the same way.
        assert LH_TEXT['svg'] == 'LH'
        assert LH_TEXT['latex'] == 'LH'
        assert glyph_for(LH_TEXT, 'svg') == 'LH'
        assert glyph_for(LH_TEXT, 'latex') == 'LH'
        assert glyph_for(LH_TEXT, 'dxf') == 'LH'
        assert glyph_for(LH_TEXT, 'pdf') == 'LH'


# ── Formatter: the instruction, not the cylinder ──────────────────────────────

class TestFormatFromWizardParams:

    def test_simple_through_is_drilled_size_not_fastener_name(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_size': 'M8',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        })
        assert text == f'{DIA}9 {THRU}'
        assert 'M8' not in text

    def test_simple_blind_uses_the_depth_symbol(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0066,
            'hole_through': False,
            'hole_depth_si': 0.006,
        })
        assert text == f'{DIA}6.6 {DEPTH} 6'

    def test_tapped_through_is_the_thread_spec_not_the_tap_drill(self):
        # M8 tap drill is ~6.8 mm. Printing that would be the wrong
        # instruction: the shop taps M8, it does not drill ⌀6.8 and stop.
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'hole_size': 'M8',
            'thread_spec': 'M8',
            'hole_diameter_si': 0.0068,
            'hole_through': True,
        })
        assert text == f'M8 {THRU}'
        assert '6.8' not in text
        assert DIA not in text

    def test_tapped_blind_carries_thread_and_depth(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8x1',
            'hole_through': False,
            'hole_depth_si': 0.012,
        })
        assert text == f'M8x1 {DEPTH} 12'

    def test_tapped_left_hand_letters_lh_after_the_spec(self):
        # Y14.6: LH follows the thread designation. The
        # shop still taps M8; the instruction is the
        # hand, not the tap-drill cylinder.
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'hole_diameter_si': 0.0068,
            'hole_through': True,
            'thread_hand': 'left',
        })
        assert text == f'M8 {LH} {THRU}'
        assert '6.8' not in text
        assert DIA not in text

    def test_hand_left_is_the_feature_param_alias(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'hole_through': True,
            'hand': 'left',
        })
        assert text == f'M8 {LH} {THRU}'

    def test_left_handed_bool_is_the_kernel_alias(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'hole_through': True,
            'left_handed': True,
        })
        assert text == f'M8 {LH} {THRU}'

    def test_lh_token_on_the_stamp_is_left(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8x1',
            'hole_through': False,
            'hole_depth_si': 0.012,
            'thread_hand': 'LH',
        })
        assert text == f'M8x1 {LH} {DEPTH} 12'

    def test_right_hand_omits_the_letters(self):
        # Right-hand is the Y14.6 default. The shipped
        # hole_plate tap is this form — no LH letters.
        for stamp in (
            {},
            {'thread_hand': 'right'},
            {'hand': 'right'},
            {'thread_hand': 'RH'},
            {'left_handed': False},
        ):
            params = {
                'hole_kind': 'tapped',
                'thread_spec': 'M8',
                'hole_through': True,
                **stamp,
            }
            text = format_hole_callout(params)
            assert text == f'M8 {THRU}', stamp
            assert LH not in text

    def test_simple_hole_does_not_pick_up_thread_hand(self):
        # Y14.6 LH is a thread designation. A clearance
        # drill is not a thread, even if a stamp leaked.
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'thread_hand': 'left',
        })
        assert text == f'{DIA}9 {THRU}'
        assert LH not in text

    def test_spec_that_already_letters_lh_is_not_doubled(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8 LH',
            'hole_through': True,
            'thread_hand': 'left',
        })
        assert text == f'M8 {LH} {THRU}'
        assert text.count(LH) == 1

    def test_count_prefix_stays_in_front_of_lh(self):
        text = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'hole_through': True,
            'thread_hand': 'left',
        }, count=4)
        assert text == f'4\u00d7 M8 {LH} {THRU}'

    def test_lh_backends_keep_the_spelling(self):
        params = {
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'hole_through': True,
            'thread_hand': 'left',
        }
        for backend in ('svg', 'latex', 'dxf', 'pdf'):
            text = format_hole_callout(params, backend=backend)
            assert glyph_for(LH_TEXT, backend) in text
            assert glyph_for(THRU_TEXT, backend) in text
            assert text.startswith(f'M8 {glyph_for(LH_TEXT, backend)} ')

    def test_counterbore_stacks_pocket_on_the_through_bore(self):
        text = format_hole_callout({
            'hole_kind': 'counterbore',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'hole_counterbore_dia_si': 0.014,
            'hole_counterbore_depth_si': 0.0086,
        })
        assert text == f'{DIA}9 {THRU} {CBORE} {DIA}14 {DEPTH} 8.6'

    def test_countersink_stacks_diameter_and_angle(self):
        text = format_hole_callout({
            'hole_kind': 'countersink',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'hole_countersink_dia_si': 0.016,
            'hole_countersink_angle_deg': 90.0,
        })
        assert text == f'{DIA}9 {THRU} {CSINK} {DIA}16 \u00d7 90\u00b0'

    def test_un_countersink_is_82_degrees(self):
        text = format_hole_callout({
            'hole_kind': 'countersink',
            'hole_diameter_si': 0.005,
            'hole_through': True,
            'hole_countersink_dia_si': 0.010,
            'hole_countersink_angle_deg': 82.0,
        })
        assert '82\u00b0' in text

    def test_spotface_stacks_sf_on_the_through_bore(self):
        text = format_hole_callout({
            'hole_kind': 'spotface',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'hole_spotface_dia_si': 0.014,
            'hole_spotface_depth_si': 0.0032,
        })
        assert text == f'{DIA}9 {THRU} {CBORE} {SPOT} {DIA}14 {DEPTH} 3.2'
        assert SPOT == 'SF'
        assert CBORE in text
        assert 'SF' in text

    def test_spotface_reuses_counterbore_stamps(self):
        text = format_hole_callout({
            'hole_kind': 'spotface',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'hole_counterbore_dia_si': 0.014,
            'hole_counterbore_depth_si': 0.0032,
        })
        assert text == f'{DIA}9 {THRU} {CBORE} {SPOT} {DIA}14 {DEPTH} 3.2'

    def test_spotface_backends_keep_the_sf_spelling(self):
        params = {
            'hole_kind': 'spotface',
            'hole_diameter_si': 0.009,
            'hole_through': True,
            'hole_spotface_dia_si': 0.014,
            'hole_spotface_depth_si': 0.0032,
        }
        for backend in ('svg', 'latex', 'dxf', 'pdf'):
            text = format_hole_callout(params, backend=backend)
            assert 'SF' in text
            assert glyph_for(COUNTERBORE_SYMBOL, backend) in text
            assert glyph_for(DEPTH_SYMBOL, backend) in text

    def test_taper_prefixes_the_diameter(self):
        text = format_hole_callout({
            'hole_kind': 'taper',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        })
        assert text == f'{TAPER}{DIA}9 {THRU}'
        assert TAPER == '\u2332'
        assert text.startswith(TAPER)

    def test_taper_blind_keeps_the_depth_mark(self):
        text = format_hole_callout({
            'hole_kind': 'taper',
            'hole_diameter_si': 0.0066,
            'hole_through': False,
            'hole_depth_si': 0.006,
        })
        assert text == f'{TAPER}{DIA}6.6 {DEPTH} 6'

    def test_taper_backends_keep_the_conical_mark(self):
        params = {
            'hole_kind': 'taper',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        }
        for backend in ('svg', 'latex', 'dxf', 'pdf'):
            text = format_hole_callout(params, backend=backend)
            assert glyph_for(CONICAL_TAPER_SYMBOL, backend) in text
            assert glyph_for(DIAMETER_SYMBOL, backend) in text

    def test_inch_units_convert_si(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0254 * 0.281,
            'hole_through': True,
        }, units='inch')
        assert text == f'{DIA}.281 {THRU}'

    def test_mm_six_point_six_ends_on_the_last_significant_digit(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0066,
            'hole_through': True,
        })
        assert text == f'{DIA}6.6 {THRU}'

    def test_mm_ten_point_five_keeps_the_significant_digit(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0105,
            'hole_through': True,
        })
        assert text == f'{DIA}10.5 {THRU}'

    def test_mm_depth_ends_on_the_last_significant_digit(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.009,
            'hole_through': False,
            'hole_depth_si': 0.0086,
        })
        assert text == f'{DIA}9 {DEPTH} 8.6'

    def test_mm_under_one_keeps_the_leading_zero(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0005,
            'hole_through': True,
        })
        assert text == f'{DIA}0.5 {THRU}'

    def test_mm_precision_rounds_then_strips_trailing_zeros(self):
        # 6.6 mm at precision 2 rounds to 6.60, then the trailing
        # zero comes off. The callout is 6.6, not 6.60.
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0066,
            'hole_through': True,
        }, precision=2)
        assert text == f'{DIA}6.6 {THRU}'

    def test_inch_under_one_drops_the_leading_zero(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0254 * 0.562,
            'hole_through': True,
        }, units='inch')
        assert text == f'{DIA}.562 {THRU}'

    def test_inch_number_10_normal_drops_the_leading_zero(self):
        # #10 normal clearance is .221 in. Default inch precision
        # is 3, so the callout keeps three places and drops the 0.
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0254 * 0.221,
            'hole_through': True,
        }, units='inch')
        assert text == f'{DIA}.221 {THRU}'

    def test_inch_whole_keeps_the_default_decimal_places(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.0254 * 1.0,
            'hole_through': True,
        }, units='inch')
        assert text == f'{DIA}1.000 {THRU}'

    def test_zero_diameter_and_depth_raise_in_mm_and_inch(self):
        # A hole diameter or depth is never zero. The message
        # names the field and the value, in both unit systems.
        for units in ('mm', 'inch'):
            for field, params in (
                ('hole_diameter_si', {
                    'hole_kind': 'simple',
                    'hole_diameter_si': 0,
                    'hole_through': True,
                }),
                ('hole_depth_si', {
                    'hole_kind': 'simple',
                    'hole_diameter_si': 0.009,
                    'hole_through': False,
                    'hole_depth_si': 0,
                }),
            ):
                with pytest.raises(ValueError) as exc:
                    format_hole_callout(params, units=units)
                message = str(exc.value)
                assert field in message
                assert 'got 0' in message
                assert 'greater than zero' in message

    def test_negative_diameter_and_depth_raise_in_mm_and_inch(self):
        for units in ('mm', 'inch'):
            for field, value, params in (
                ('hole_diameter_si', -0.009, {
                    'hole_kind': 'simple',
                    'hole_diameter_si': -0.009,
                    'hole_through': True,
                }),
                ('hole_depth_si', -0.004, {
                    'hole_kind': 'simple',
                    'hole_diameter_si': 0.009,
                    'hole_through': False,
                    'hole_depth_si': -0.004,
                }),
            ):
                with pytest.raises(ValueError) as exc:
                    format_hole_callout(params, units=units)
                message = str(exc.value)
                assert field in message
                assert repr(value) in message
                assert 'greater than zero' in message

    def test_inch_counterbore_is_the_full_stack(self):
        text = format_hole_callout({
            'hole_kind': 'counterbore',
            'hole_diameter_si': 0.0254 * 0.281,
            'hole_through': True,
            'hole_counterbore_dia_si': 0.0254 * 0.438,
            'hole_counterbore_depth_si': 0.0254 * 0.281,
        }, units='inch')
        assert text == (
            f'{DIA}.281 {THRU} {CBORE} {DIA}.438 {DEPTH} .281'
        )

    def test_inch_countersink_is_the_full_stack(self):
        text = format_hole_callout({
            'hole_kind': 'countersink',
            'hole_diameter_si': 0.0254 * 0.281,
            'hole_through': True,
            'hole_countersink_dia_si': 0.0254 * 0.500,
            'hole_countersink_angle_deg': 82.0,
        }, units='inch')
        assert text == f'{DIA}.281 {THRU} {CSINK} {DIA}.500 \u00d7 82\u00b0'

    def test_count_prefix_when_greater_than_one(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        }, count=4)
        assert text.startswith('4\u00d7 ')
        assert text.endswith(f'{DIA}9 {THRU}')
        assert text == f'4\u00d7 {DIA}9 {THRU}'

    def test_latex_diameter_uses_the_macro(self):
        text = format_hole_callout({
            'hole_kind': 'simple',
            'hole_diameter_si': 0.009,
            'hole_through': True,
        }, backend='latex')
        assert text.startswith(r'\diameter')


class TestFormatRefusals:

    def test_missing_hole_kind_is_a_diametral_dimension(self):
        with pytest.raises(ValueError, match='hole_kind'):
            format_hole_callout({'thread_spec': 'M8'})

    def test_unknown_kind(self):
        with pytest.raises(ValueError, match='Unknown hole_kind'):
            format_hole_callout({
                'hole_kind': 'slot',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            })

    def test_bad_units(self):
        with pytest.raises(ValueError, match="must be 'mm' or 'inch'"):
            format_hole_callout({
                'hole_kind': 'simple',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            }, units='cm')

    def test_zero_count(self):
        with pytest.raises(ValueError, match='count must be >= 1'):
            format_hole_callout({
                'hole_kind': 'simple',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            }, count=0)


# ── Construction / of() ───────────────────────────────────────────────────────

class TestConstruction:

    def test_requires_a_circle(self):
        with pytest.raises(ValueError, match='requires a circle'):
            HoleCallout(feature={'hole_kind': 'simple'}, pos=(0, 0))

    def test_requires_a_feature(self):
        with pytest.raises(ValueError, match='requires a hole feature'):
            HoleCallout(circle=_make_circle(), pos=(0, 0))

    def test_does_not_use_default_tolerance(self):
        callout = HoleCallout(
            circle=_make_circle(),
            feature={'hole_kind': 'simple', 'hole_diameter_si': 0.009,
                     'hole_through': True},
        )
        assert callout.uses_default_tolerance() is False


class TestOfBindsTheWizardFeature:

    def test_of_reads_stamped_params_and_the_wall(self):
        part = _plate()
        node = part.hole(
            plane=_top(part), center=(0 * mm, 0 * mm),
            kind='simple', size='M8', through=True, name='Clearance',
        )
        assert node.params['hole_kind'] == 'simple'
        assert part.has_named_face('Clearance.wall')

        view = OrthographicView(part=part, projection='top', pos=(160, 160))
        callout = HoleCallout.of(view, 'Clearance', pos=(120, 200))
        assert callout.feature is node
        assert callout.circle.geom_ref is part.named_face('Clearance.wall')
        assert callout.callout_text() == f'{DIA}9 {THRU}'

    def test_tapped_of_prints_the_thread_spec(self):
        part = _plate(20.0)
        part.hole(
            plane=_top(part, 20.0), center=(0 * mm, 0 * mm),
            kind='tapped', size='M8', through=True, name='Tap',
        )
        view = OrthographicView(part=part, projection='top')
        callout = HoleCallout.of(view, 'Tap', pos=(0, 0))
        assert callout.callout_text() == f'M8 {THRU}'
        assert LH not in callout.callout_text()

    def test_tapped_of_letters_lh_from_the_kernel_stamp(self):
        part = _plate(20.0)
        node = part.hole(
            plane=_top(part, 20.0), center=(0 * mm, 0 * mm),
            kind='tapped', size='M8', through=True, name='Tap',
        )
        # Pairing: Kernel's first slice stamps thread_hand
        # alongside thread_spec. Drawings read that stamp.
        node.params['thread_hand'] = 'left'
        view = OrthographicView(part=part, projection='top')
        callout = HoleCallout.of(view, 'Tap', pos=(0, 0))
        assert callout.callout_text() == f'M8 {LH} {THRU}'

    def test_of_refuses_a_plain_cut(self):
        part = _plate()
        view = OrthographicView(part=part, projection='top')
        with pytest.raises(ValueError, match='hole_kind'):
            HoleCallout.of(view, 'Slab', pos=(0, 0))

    def test_of_refuses_a_missing_feature(self):
        part = _plate()
        view = OrthographicView(part=part, projection='top')
        with pytest.raises(ValueError, match='no feature named'):
            HoleCallout.of(view, 'NotThere', pos=(0, 0))

    def test_hole_feature_and_bore_face_are_the_lookups_of_uses(self):
        part = _plate()
        part.hole(
            plane=_top(part), kind='simple', size='M8',
            through=True, name='Clearance',
        )
        node = hole_feature(part, 'Clearance')
        face = hole_bore_face(part, 'Clearance')
        assert node.name == 'Clearance'
        assert face.identifier == 'Clearance.wall'

    def test_the_role_name_sorts_before_the_wall(self):
        # active_faces() sorts by identifier. '.bore' < '.wall', so the
        # HLR invert used to keep the role and drop the geometric name
        # ViewCircle asks for. The callout still binds .wall; the index
        # has to keep both.
        part = _plate()
        part.hole(
            plane=_top(part), kind='simple', size='M8',
            through=True, name='Clearance',
        )
        ids = [nf.identifier for nf in part._face_registry.active_faces()
               if nf.identifier.startswith('Clearance.')]
        assert 'Clearance.bore' in ids
        assert 'Clearance.wall' in ids
        assert ids.index('Clearance.bore') < ids.index('Clearance.wall')


# ── SVG render (stub circle, no OCC) ──────────────────────────────────────────

class TestSVGRender:

    def _render(self, callout):
        from kenforma.drawing.backend.svg import SVGBackend
        backend = SVGBackend()
        backend._sheet_height_mm = 297.0
        callout.render(backend, _StubDrawing())
        return '\n'.join(backend._lines)

    def test_emits_the_circular_leader_and_the_thru_text(self):
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(160, 160), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(20.0, 20.0), radius=4.5)
        callout = HoleCallout(
            circle=circle,
            feature={
                'hole_kind': 'simple',
                'hole_diameter_si': 0.009,
                'hole_through': True,
            },
            pos=(120, 200),
        )
        out = self._render(callout)
        # Wave 232 leftover: HoleCallout marks class="hole"
        # so a sheet that drops the token is not a view of
        # DimensionKind.HOLE. Overlay hole-callout stays #808.
        assert 'class="circular-dimension hole"' in out
        assert '<line ' in out
        assert '<polygon ' in out
        assert f'{DIA}9 {THRU}' in out or f'&#8960;9 {THRU}' in out

    def test_tapped_text_is_the_spec(self):
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(160, 160), scale=1.0)
        circle = _StubViewCircle(view=view)
        callout = HoleCallout(
            circle=circle,
            feature={'hole_kind': 'tapped', 'thread_spec': 'M8',
                     'hole_through': True},
            pos=(260, 200),
        )
        out = self._render(callout)
        assert f'M8 {THRU}' in out
        assert f'M8 {LH} {THRU}' not in out

    def test_tapped_left_hand_text_is_the_spec_plus_lh(self):
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(160, 160), scale=1.0)
        circle = _StubViewCircle(view=view)
        callout = HoleCallout(
            circle=circle,
            feature={'hole_kind': 'tapped', 'thread_spec': 'M8',
                     'hole_through': True, 'thread_hand': 'left'},
            pos=(260, 200),
        )
        out = self._render(callout)
        assert f'M8 {LH} {THRU}' in out

    def test_pos_on_centre_skips(self):
        view = _StubView(part=_FakePart(), projection='top',
                         pos=(160, 160), scale=1.0)
        circle = _StubViewCircle(view=view, centre=(0.0, 0.0), radius=4.5)
        callout = HoleCallout(
            circle=circle,
            feature={'hole_kind': 'simple', 'hole_diameter_si': 0.009,
                     'hole_through': True},
            pos=(160, 160),
        )
        out = self._render(callout)
        assert 'class="circular-dimension"' not in out


class TestShippedPlateWallsArePredictedCylinders:

    def test_both_wizard_walls_have_cylinder_attrs(self):
        # The top-view skip was not "cylinders are invisible in HLR".
        # expected_attrs already knows both walls. The miss was the
        # invert dropping .wall once .bore bound the same face.
        from pathlib import Path

        from kenforma.drawing.binding.expected import expected_attrs
        from kenforma.runner import KenformaRunner

        path = Path(__file__).parent.parent / 'examples' / 'hole_plate.kenforma'
        part = KenformaRunner().run(str(path)).part
        for ident, radius_mm in (('Clearance.wall', 4.5), ('Tap.wall', 3.4)):
            attrs = expected_attrs(part.named_face(ident), part)
            assert attrs['kind'] == 'cylinder', (ident, attrs)
            assert attrs['radius'] == pytest.approx(radius_mm, abs=0.15)
            assert part.has_named_face(ident.replace('.wall', '.bore'))


class TestTapDrillLeakLooksAtTextNodes:

    def test_path_coordinates_are_not_a_callout(self):
        # Laptop OCC of hole_plate.svg contains path data like
        # ``-16.818``. A raw ``'6.8' in svg`` is a false positive;
        # only a diameter / THRU spelling is the tap-drill leak.
        import re
        svg = (
            '<svg><path d="M-16.818,10.2 L20,20"/>'
            f'<text>M8 {THRU}</text></svg>'
        )
        texts = re.findall(r'<text[^>]*>([^<]*)</text>', svg)
        assert '6.8' in svg
        joined = ''.join(texts)
        assert f'{DIA}6.8' not in joined
        assert f'6.8 {THRU}' not in joined
        assert any(f'M8 {THRU}' in t for t in texts)


class TestExports:

    def test_in_annotation_package(self):
        from kenforma.drawing.annotation import HoleCallout as HC
        assert HC is HoleCallout

    def test_format_is_exported(self):
        from kenforma.drawing.annotation import format_hole_callout as fmt
        assert fmt is format_hole_callout

    def test_thread_is_left_hand_is_exported(self):
        from kenforma.drawing.annotation import thread_is_left_hand as fn
        assert fn is thread_is_left_hand


class TestThreadIsLeftHand:

    def test_thread_hand_left(self):
        assert thread_is_left_hand({'thread_hand': 'left'}) is True

    def test_hand_left(self):
        assert thread_is_left_hand({'hand': 'left'}) is True

    def test_left_handed_true(self):
        assert thread_is_left_hand({'left_handed': True}) is True

    def test_right_and_missing_are_false(self):
        assert thread_is_left_hand({}) is False
        assert thread_is_left_hand({'thread_hand': 'right'}) is False
        assert thread_is_left_hand({'hand': 'right'}) is False
        assert thread_is_left_hand({'left_handed': False}) is False
        assert thread_is_left_hand({'thread_hand': 'banana'}) is False

    def test_thread_hand_wins_over_the_bool_alias(self):
        # Kernel's stamp is thread_hand. A leaked bool
        # must not flip a right-hand stamp to LH.
        assert thread_is_left_hand({
            'thread_hand': 'right',
            'left_handed': True,
        }) is False
        assert thread_is_left_hand({
            'thread_hand': 'left',
            'left_handed': False,
        }) is True


class TestWizardFitAndHand:

    def test_a_coarse_simple_hole_and_a_left_hand_tap(self):
        from kenforma.hole import hole_spec

        coarse_row = hole_spec('M8', fit='coarse')
        coarse = format_hole_callout({
            'hole_kind': 'simple',
            'hole_size': coarse_row.size,
            'hole_fit': coarse_row.fit,
            'hole_diameter_si': coarse_row.bore_dia * 0.0254,
            'hole_through': True,
        })
        assert coarse == f'{DIA}10 {THRU}'
        half = hole_spec('1/2-13')
        inch = format_hole_callout({
            'hole_kind': 'simple',
            'hole_size': half.size,
            'hole_fit': half.fit,
            'hole_diameter_si': half.bore_dia * 0.0254,
            'hole_through': True,
        }, units='inch')
        assert inch == f'{DIA}.562 {THRU}'
        left = format_hole_callout({
            'hole_kind': 'tapped',
            'thread_spec': 'M8',
            'thread_hand': 'left',
            'hole_through': True,
        })
        assert 'M8 LH' in left
