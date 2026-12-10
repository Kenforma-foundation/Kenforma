"""Mate mode, the state between the menu entry and the written file.

Qt-free: everything the main window decides about a mate gesture lives
in kenforma.ui.mate_mode, so the flow is testable without a display.
"""

from pathlib import Path

from kenforma.ui.mate_controller import KIND_COINCIDENT, KIND_DISTANCE
from kenforma.ui.mate_mode import STARTED, STOPPED, MateMode, Written
from kenforma.ui.picking import FacePick, Refusal

from .test_mate_preview import BOLT_STACK, FakeResult, FakeRunner, FakeSolve

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'


def picked(mode=None):
    mode = mode or MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    mode.pick(FacePick('plate_top', 'Plate.bottom'))
    return mode


# ── The mode ──────────────────────────────────────────────────────────────────

def test_it_is_off_until_it_is_turned_on():
    """Clicking already means 'select this part'; mate mode takes that
    over, so it must be deliberate."""
    mode = MateMode()
    assert not mode.active
    assert mode.pick(FacePick('plate_bottom', 'Plate.top')) == ''
    assert mode.session.state == 'empty'


def test_turning_it_on_says_how_to_turn_it_off():
    """A mode that eats clicks must name its exit."""
    assert MateMode().toggle() == STARTED
    assert 'Esc' in STARTED
    assert 'Done' in STARTED


def test_toggling_twice_leaves_it_off_and_empty():
    mode = picked()
    assert mode.toggle() == STOPPED
    assert not mode.active and mode.session.state == 'empty'


def test_two_picks_make_it_ready():
    mode = picked()
    assert mode.ready
    assert len(mode.palette()) == 11


def test_one_pick_is_not_ready():
    mode = MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    assert not mode.ready


def test_a_refused_pick_comes_back_as_one_sentence():
    mode = MateMode()
    mode.start()
    mode.pick(FacePick('plate_bottom', 'Plate.top'))
    said = mode.pick(FacePick('plate_bottom', 'Hole1.wall'))
    assert 'Both faces are on plate_bottom' in said
    assert 'different one' in said           # the fix, not just the complaint


# ── Naming against the real file ──────────────────────────────────────────────

def test_the_default_name_avoids_one_the_file_already_uses():
    """bolt_stack already has plate_interface, x_align, y_align."""
    got = picked().build_request(KIND_COINCIDENT, BOLT_STACK)
    assert got.name == 'plate_bottom_plate_top'


def test_a_second_mate_between_the_same_pair_is_not_named_twice():
    source = BOLT_STACK.replace("name='plate_interface',",
                                "name='plate_bottom_plate_top',")
    got = picked().build_request(KIND_COINCIDENT, source)
    assert got.name == 'plate_bottom_plate_top_2'


def test_the_constant_avoids_a_name_the_file_already_binds():
    source = BOLT_STACK.replace('THICK = 0.375 * inch',
                                'GAP = 0.375 * inch')
    got = picked().build_request(KIND_DISTANCE, source, value='0.05 * inch')
    assert got.constant_name == 'GAP_2'


def test_a_lower_case_binding_also_counts_as_taken():
    """GAP must not collide with a gap the author is already using."""
    source = BOLT_STACK.replace('THICK = 0.375 * inch',
                                'THICK = 0.375 * inch\nGAP = 1')
    got = picked().build_request(KIND_DISTANCE, source, value='0.05 * inch')
    assert got.constant_name != 'GAP'


def test_a_file_that_does_not_parse_does_not_break_the_naming():
    got = picked().build_request(KIND_COINCIDENT, 'def (:\n')
    assert got.name == 'plate_bottom_plate_top'


# ── Accepting ─────────────────────────────────────────────────────────────────

def previewed(runner=None, path=None):
    mode = picked()
    request = mode.build_request(KIND_COINCIDENT, BOLT_STACK)
    mode.run_preview(request, BOLT_STACK, path or (EXAMPLES /
                     'bolt_stack.kenforma'),
                     runner or FakeRunner(FakeResult(
                         assembly_solve_result=FakeSolve())))
    return mode, request


def test_accepting_hands_back_the_file_and_the_line_to_go_to():
    mode, request = previewed()
    written = mode.accept()
    assert isinstance(written, Written)
    assert f'name={request.name!r}' in written.source
    line = written.source.split('\n')[written.line - 1]
    assert f'name={request.name!r}' in line


def test_accepting_keeps_the_latch_so_you_can_mate_again():
    """M5: Esc / Done leave; a write does not force a full re-latch."""
    from kenforma.ui.mate_chrome import LATCH_HARD, MATE_AGAIN

    mode, request = previewed()
    written = mode.accept()
    assert mode.active and mode.latch == LATCH_HARD
    assert mode.session.state == 'empty'
    assert request.name in written.message
    assert MATE_AGAIN in written.message


def test_a_regression_is_carried_into_the_written_message():
    mode = picked()
    request = mode.build_request(KIND_COINCIDENT, BOLT_STACK)
    mode.run_preview(
        request, BOLT_STACK, EXAMPLES / 'bolt_stack.kenforma',
        FakeRunner(FakeResult(assembly_solve_result=FakeSolve(
            residuals={request.name: 1e-13, 'x_align': 4e-3}))),
        before=FakeSolve(residuals={'x_align': 1e-14}))
    written = mode.accept()
    assert 'no longer holds' in written.message


def test_accepting_before_a_preview_is_refused_not_guessed():
    got = picked().accept()
    assert isinstance(got, Refusal)
    assert 'Nothing to accept' in got.message


def test_a_failed_preview_is_not_acceptable_and_says_why():
    mode = picked()
    request = mode.build_request(KIND_COINCIDENT, BOLT_STACK)
    mode.run_preview(request, BOLT_STACK, EXAMPLES / 'bolt_stack.kenforma',
                     FakeRunner(FakeResult(success=False,
                                           errors=['NameError: furlong'])))
    got = mode.accept()
    assert isinstance(got, Refusal)
    assert 'was not written' in got.message
    assert mode.active                       # still on, so the user can retry


def test_the_busy_message_names_the_mate():
    mode, request = previewed()
    assert request.name in mode.busy_message(request)
