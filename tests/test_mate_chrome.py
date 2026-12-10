"""
tests/test_mate_chrome.py
=========================
Seat 5 bet #2: mate-mode as kinesthetic state.

Pins the chrome contract — latch vs hold, Mate vs Sketch vs Solid,
distinct cursor/tint, and the named exits — so a quiet-tint
regression cannot land. Decision 5: only the strings that promise
a behaviour.

No Qt. The window paints what ``chrome_for`` returns; this file
does not build a display.

What is not in this slice
-------------------------
* A new mate solver — pick-two / tangent stay on MateSession.
* Bets 3–5 (icon+stem, Ctrl+K / viewport S, camera pack, named-face HUD).
* DualBrep / CADFS / chat-exec AI.
"""

from kenforma.ui.mate_chrome import (
    CHIP_BORDER_PX,
    CHIP_FONT_PX,
    CHIP_MARGIN_H,
    CHIP_MARGIN_V,
    CHIP_MIN_WIDTH_FLOOR,
    CHIP_PAD_H,
    CHIP_PAD_V,
    CHIP_RADIUS_PX,
    CURSOR_MATE,
    CURSOR_SKETCH,
    CURSOR_SOLID,
    DONE_LABEL,
    SKETCH_DONE_LABEL,
    EXIT_DONE,
    EXIT_ESC,
    EXIT_RELEASE,
    HOLD_HINT,
    HOLD_KEY,
    HOLD_STARTED,
    INDICATOR_DRAWING,
    INDICATOR_MATE,
    INDICATOR_SKETCH,
    INDICATOR_SOLID,
    LATCH_HARD,
    LATCH_HOLD,
    LATCH_HINT,
    LATCH_OFF,
    MODE_HELP,
    MODE_MATE,
    MODE_SKETCH,
    MODE_SOLID,
    CLUSTER_LEFT_PX,
    DONE_MIN_PX,
    FOCUS_HINT,
    MATE_AGAIN,
    SHEET_CORRIDORS,
    SHEET_EXITS,
    SHEET_HOLD,
    SHEET_HOLD_ACTION,
    SHEET_LATCH,
    SHEET_MODES,
    SHEET_COMMIT,
    SHEET_SNAP,
    STARTED,
    STOPPED,
    TINT_MATE,
    TINT_NONE,
    TINT_SKETCH,
    chrome_for,
    mode_chip_horizontal_box,
    mode_chip_labels,
    mode_chip_min_width,
    mode_chip_stylesheet,
)
from kenforma.ui.mate_controller import KIND_TANGENT
from kenforma.ui.mate_mode import (
    HOLD_STARTED as MODE_HOLD_STARTED,
    STARTED as MODE_STARTED,
    STOPPED as MODE_STOPPED,
    MateMode,
)
from kenforma.ui.picking import FacePick
from kenforma.ui.quick_mates import offered


class TestDecision5Strings:
    """Behaviour promises, not every caption."""

    def test_latch_names_both_exits(self):
        assert EXIT_ESC in STARTED
        assert EXIT_DONE in STARTED
        assert MODE_STARTED == STARTED

    def test_hold_names_the_release(self):
        assert EXIT_RELEASE.split()[0] in HOLD_STARTED
        assert 'Release' in HOLD_STARTED
        assert MODE_HOLD_STARTED == HOLD_STARTED

    def test_stop_is_unambiguous(self):
        assert MODE_STOPPED == STOPPED
        assert 'off' in STOPPED.lower()

    def test_the_mode_labels_are_three_and_distinct(self):
        assert {MODE_SOLID, MODE_SKETCH, MODE_MATE} == {
            'Solid', 'Sketch', 'Mate',
        }
        assert {INDICATOR_SOLID, INDICATOR_SKETCH, INDICATOR_MATE} == {
            'SOLID', 'SKETCH', 'MATE',
        }

    def test_help_names_the_exits_and_the_scrubber(self):
        assert HOLD_KEY in HOLD_HINT
        assert 'Ctrl+M' in LATCH_HINT
        assert EXIT_ESC in LATCH_HINT
        assert EXIT_DONE in LATCH_HINT
        assert INDICATOR_MATE in MODE_HELP
        assert INDICATOR_SKETCH in MODE_HELP
        assert INDICATOR_SOLID in MODE_HELP
        assert SHEET_LATCH == 'Ctrl+M'
        assert SHEET_HOLD == 'Hold M'
        assert FOCUS_HINT in SHEET_HOLD_ACTION
        assert 'has focus' in SHEET_HOLD_ACTION
        assert '3D view' in SHEET_HOLD_ACTION
        assert SHEET_EXITS == 'Esc or Done'
        assert SHEET_MODES == 'Mate vs Sketch vs Solid'
        assert SHEET_SNAP == 'Gap scrubber'
        assert SHEET_COMMIT == 'Enter or Commit'
        assert SHEET_CORRIDORS == 'axis and face corridors'
        assert 'corridor' in MODE_HELP
        assert 'gap scrubber' in MODE_HELP
        assert 'kinesthetic' not in MODE_HELP.lower()
        assert 'drag to snap' not in MODE_HELP.lower()
        assert 'DOF' not in MODE_HELP
        assert 'DOF' not in STARTED
        assert FOCUS_HINT == 'click the 3D view'
        assert 'Mate again' in MATE_AGAIN
        assert EXIT_ESC in MATE_AGAIN
        assert EXIT_DONE in MATE_AGAIN

    def test_done_is_the_chip_button(self):
        assert DONE_LABEL == 'Done'
        assert SKETCH_DONE_LABEL == 'Exit Sketch'

    def test_done_meets_the_fitts_floor(self):
        assert DONE_MIN_PX == 32
        assert CLUSTER_LEFT_PX > 0


class TestChromeForEachMode:
    """The user can tell mate vs sketch vs solid without guessing."""

    def test_solid_is_quiet(self):
        got = chrome_for()
        assert got.mode == MODE_SOLID
        assert got.indicator == INDICATOR_SOLID
        assert got.cursor == CURSOR_SOLID
        assert got.tint == TINT_NONE
        assert not got.done_visible
        assert not got.mate_active
        assert got.latch == LATCH_OFF

    def test_sketch_is_blue_crosshair(self):
        got = chrome_for(sketch=True)
        assert got.mode == MODE_SKETCH
        assert got.indicator == INDICATOR_SKETCH
        assert got.cursor == CURSOR_SKETCH
        assert got.tint == TINT_SKETCH
        assert got.done_visible

    def test_latch_is_mauve_pointing_and_names_exits(self):
        got = chrome_for(mate_latch=LATCH_HARD)
        assert got.mode == MODE_MATE
        assert got.indicator == INDICATOR_MATE
        assert got.cursor == CURSOR_MATE
        assert got.tint == TINT_MATE
        assert got.done_visible
        assert got.banner == STARTED
        assert not got.hold
        assert got.done_min_px == DONE_MIN_PX
        assert got.cluster_left
        assert not got.commit_visible

    def test_hold_is_the_same_loud_chrome_with_a_release_banner(self):
        got = chrome_for(mate_latch=LATCH_HOLD)
        assert got.mode == MODE_MATE
        assert got.cursor == CURSOR_MATE
        assert got.tint == TINT_MATE
        assert got.hold
        assert got.banner == HOLD_STARTED

    def test_mate_wins_over_a_sitting_sketch(self):
        """Mate owns the click; the chip must not still say SKETCH."""
        got = chrome_for(mate_latch=LATCH_HARD, sketch=True)
        assert got.mode == MODE_MATE
        assert got.indicator == INDICATOR_MATE

    def test_the_three_cursors_are_not_the_same(self):
        assert len({CURSOR_SOLID, CURSOR_SKETCH, CURSOR_MATE}) == 3

    def test_mate_tint_is_not_the_sketch_tint(self):
        """A quiet wash that matches sketch is the Buxton failure mode."""
        assert TINT_MATE != TINT_SKETCH
        assert TINT_MATE != TINT_NONE


class TestLatchAndHold:
    """Kinesthetic state on the Qt-free machine."""

    def test_start_defaults_to_a_hard_latch(self):
        mode = MateMode()
        assert mode.start() == STARTED
        assert mode.latch == LATCH_HARD
        assert mode.active
        assert mode.chrome().indicator == INDICATOR_MATE

    def test_hold_starts_and_release_stops(self):
        mode = MateMode()
        assert mode.start_hold() == HOLD_STARTED
        assert mode.latch == LATCH_HOLD
        assert mode.release_hold() == STOPPED
        assert not mode.active
        assert mode.chrome().indicator == INDICATOR_SOLID

    def test_releasing_a_latch_does_not_stop_it(self):
        """A key-up after Ctrl+M must not silently drop the mode."""
        mode = MateMode()
        mode.start()
        assert mode.release_hold() == ''
        assert mode.active and mode.latch == LATCH_HARD

    def test_ctrl_m_while_holding_promotes_to_latch(self):
        mode = MateMode()
        mode.start_hold()
        assert mode.promote_to_latch() == STARTED
        assert mode.latch == LATCH_HARD
        assert mode.release_hold() == ''
        assert mode.active

    def test_esc_stop_returns_solid_chrome(self):
        mode = MateMode()
        mode.start()
        mode.pick(FacePick('plate_bottom', 'Plate.top'))
        assert mode.stop() == STOPPED
        assert mode.session.state == 'empty'
        assert not mode.chrome(sketch=False).mate_active
        assert mode.chrome(sketch=True).indicator == INDICATOR_SKETCH

    def test_accept_keeps_a_hard_latch(self):
        """M5: mate again without a full re-latch. Esc / Done still leave."""
        mode = MateMode()
        mode.start()
        assert mode.chrome().mode == MODE_MATE
        mode.stop()
        assert mode.chrome().mode == MODE_SOLID

    def test_scrubbing_shows_commit_on_the_chrome(self):
        mode = MateMode()
        mode.start()
        mode.pick(FacePick('plate_bottom', 'Plate.top'))
        mode.pick(FacePick('plate_top', 'Plate.bottom'))
        mode.begin_snap(anchors=(
            ((0.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
            ((0.0, 0.0, 0.00635), (0.0, 0.0, 1.0)),
        ))
        got = mode.chrome()
        assert got.commit_visible
        assert got.commit_min_px == DONE_MIN_PX
        assert got.done_min_px == DONE_MIN_PX

    def test_hold_m_off_the_view_does_not_latch(self):
        mode = MateMode()
        assert mode.hold_unaimed() == FOCUS_HINT
        assert not mode.active


class TestPickTwoLoopStillOwnsTheGesture:
    """Bet #2 finishes U1/U2 feel. It does not invent a solver."""

    def test_two_picks_still_make_it_ready(self):
        mode = MateMode()
        mode.start()
        mode.pick(FacePick('plate_bottom', 'Plate.top'))
        mode.pick(FacePick('plate_top', 'Plate.bottom'))
        assert mode.ready
        keys = [e.key for e in mode.palette()]
        assert KIND_TANGENT in keys

    def test_tangent_is_the_mixed_pair_offer(self):
        """Complete the U2 plane+cylinder row; do not add a solver."""
        from kenforma.ui.named_face_model import FaceRow

        def lookup(instance, identifier):
            if identifier == 'Plate.top':
                return FaceRow('Plate.top', kind='planar')
            if identifier == 'Shank.wall':
                return FaceRow('Shank.wall', kind='cylindrical',
                               radius_mm=6.35)
            return None

        mode = MateMode(face_lookup=lookup)
        mode.start()
        mode.pick(FacePick('plate', 'Plate.top'))
        mode.pick(FacePick('shaft', 'Shank.wall'))
        keys = [e.key for e in offered(mode.palette())]
        assert keys == [KIND_TANGENT]


class TestModeChipBox:
    """#3092: stylesheet box and min-width share one set of constants."""

    def test_labels_are_every_viewport_indicator_word(self):
        assert mode_chip_labels() == (
            INDICATOR_SOLID, INDICATOR_DRAWING, INDICATOR_SKETCH,
            INDICATOR_MATE,
        )
        assert mode_chip_labels() == ('SOLID', 'DRAWING', 'SKETCH', 'MATE')

    def test_label_paint_width_prefers_the_wider_glyph_box(self):
        """#3206 UI F1 / A3: DRAWING's box can be 1 px past advance."""
        from kenforma.ui.mode_chip import _label_paint_width

        class _Rect:
            def __init__(self, width):
                self._width = width

            def width(self):
                return self._width

        class _Metrics:
            def horizontalAdvance(self, label):
                return {'SOLID': 40, 'DRAWING': 50, 'SKETCH': 45, 'MATE': 38}[label]

            def boundingRect(self, label):
                return _Rect(
                    {'SOLID': 40, 'DRAWING': 51, 'SKETCH': 45, 'MATE': 38}[label])

        metrics = _Metrics()
        assert _label_paint_width(metrics, 'SOLID') == 40
        assert _label_paint_width(metrics, 'DRAWING') == 51
        assert _label_paint_width(metrics, 'SKETCH') == 45
        assert _label_paint_width(metrics, 'MATE') == 38

    def test_horizontal_box_is_padding_margin_border(self):
        assert mode_chip_horizontal_box() == 2 * (
            CHIP_PAD_H + CHIP_MARGIN_H + CHIP_BORDER_PX)
        assert mode_chip_horizontal_box() == 30

    def test_min_width_uses_the_floor_then_advance_plus_box(self):
        assert mode_chip_min_width(0) == CHIP_MIN_WIDTH_FLOOR
        assert mode_chip_min_width(CHIP_MIN_WIDTH_FLOOR) == (
            CHIP_MIN_WIDTH_FLOOR + mode_chip_horizontal_box())
        assert mode_chip_min_width(40) == 70

    def test_stylesheet_uses_the_same_box_constants(self):
        css = mode_chip_stylesheet('#6c7086', '#181825', '#313244')
        assert f'font-size: {CHIP_FONT_PX}px' in css
        assert f'padding: {CHIP_PAD_V}px {CHIP_PAD_H}px' in css
        assert f'margin: {CHIP_MARGIN_V}px {CHIP_MARGIN_H}px' in css
        assert f'border: {CHIP_BORDER_PX}px solid #313244' in css
        assert f'border-radius: {CHIP_RADIUS_PX}px' in css
        assert "font-family: 'JetBrains Mono', monospace" in css
