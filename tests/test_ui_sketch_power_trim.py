"""Power trim, the 7 px click, and a circle's two split clicks."""

import ast
from pathlib import Path

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, overlay_entities
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_power_trim import (
    STROKE_MISS, WAITING_CIRCLE, apply_power_trim, commit_sketch_edit,
    commit_source, gesture_edit, note_circle_split, release_is_click,
)
from kenforma.ui.sketch_split import apply_split
from kenforma.ui.sketch_trim import apply_trim
from tests.test_ui_sketch_trim import (
    CIRCLE_ONLY, CIRCLE_ONLY_DELETED, LONE_ARC, LONE_ARC_DELETED,
)


INCH = 0.0254

TWO_CUTS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(2.0 * inch, -1.0 * inch, name='E')
    F = sk.point(2.0 * inch, 1.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

CORNER = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 0.5 * inch, name='C')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
'''

CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    return sk
'''

CROSS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

CROSS_PLUS_LONE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(4.0 * inch, -1.0 * inch, name='E')
    F = sk.point(4.0 * inch, 1.0 * inch, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''

ELLIPSE_ONLY = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    E1 = sk.ellipse(O, 1.0 * inch, 0.5 * inch, 0.0 * degree)
    return sk
'''

CROSS_PLUS_LONE_AFTER = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(4.0 * inch, -1.0 * inch, name='E')
    F = sk.point(4.0 * inch, 1.0 * inch, name='F')
    G = sk.point(1.0 * inch, 0.0 * inch, name='G')
    L1 = sk.line(G, B)
    L2 = sk.line(C, G)
    return sk
'''

LINE_ACROSS_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C1 = sk.circle(O, 1.0 * inch)
    A = sk.point(-2.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _uv(x_in, y_in):
    return (x_in * INCH, y_in * INCH)


def _line(source, name):
    for item in overlay_entities(source, _xy()):
        if getattr(item, 'name', '') == name:
            return item
    raise AssertionError(name)


class _Editor:
    def __init__(self, text):
        self._text = text
        self.calls = 0

    def text(self):
        return self._text

    def replace_spans(self, edits, *, label, source_undo=None):
        self.calls += 1
        self.label = label
        self.source_undo = source_undo
        assert len(edits) == 1
        start, end, expected, replacement = edits[0]
        assert self._text[start:end] == expected
        self._text = self._text[:start] + replacement + self._text[end:]
        return None

    def setText(self, text):
        raise AssertionError('setText')


def test_two_pixels_is_a_click():
    assert release_is_click(2, 0)
    assert release_is_click(0, 2)
    assert release_is_click(7, 0)
    assert not release_is_click(8, 0)


def test_a_two_pixel_release_trims_like_the_click():
    l1 = _line(CROSS, 'L1')
    press = _uv(1.5, 0.0)
    click = gesture_edit(CROSS, _xy(), press, [press, _uv(1.6, 0.0)], 2, 0, l1)
    direct = apply_trim(CROSS, _xy(), press, l1)
    assert isinstance(click, SourceEdit)
    assert click.text == direct.text


def test_a_stroke_across_both_dangling_ends_leaves_the_middle():
    samples = [
        _uv(0.5, -0.2),
        _uv(0.5, 1.2),
        _uv(2.5, 1.2),
        _uv(2.5, -0.2),
    ]
    got = apply_power_trim(TWO_CUTS, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    horizontal = []
    for item in overlay_entities(got.text, _xy()):
        if not hasattr(item, 'start_uv') or item.start_uv is None:
            continue
        if abs(item.start_uv[1]) < 1e-6 and abs(item.end_uv[1]) < 1e-6:
            horizontal.append(item)
    assert len(horizontal) == 1
    span = tuple(sorted((
        round(horizontal[0].start_uv[0] / INCH, 4),
        round(horizontal[0].end_uv[0] / INCH, 4),
    )))
    assert span == (1.0, 2.0)
    assert 'sk.line(C, D)' in got.text
    assert 'sk.line(E, F)' in got.text


def test_a_shared_corner_graze_does_not_trim():
    samples = [
        _uv(1.0, -0.2),
        _uv(1.0, 0.2),
    ]
    got = apply_power_trim(CORNER, _xy(), samples)
    assert isinstance(got, Refusal)
    assert got.message == STROKE_MISS
    assert got.message == "That stroke doesn't cross anything to trim."
    assert got.error_code == 'no_intersection'
    assert CORNER  # the caller writes nothing when this is a refusal


def test_a_stroke_a_tenth_of_a_millimetre_off_the_corner_is_still_a_graze():
    x = 1.0 * INCH - 0.0001
    samples = [(x, -0.2 * INCH), (x, 0.2 * INCH)]
    got = apply_power_trim(CORNER, _xy(), samples)
    assert isinstance(got, Refusal)
    assert got.message == "That stroke doesn't cross anything to trim."
    assert got.error_code == 'no_intersection'


def test_commit_source_calls_replace_spans_once():
    editor = _Editor('abcdef')
    commit_source(editor, 'abcdef', 'abXYef', label='Trim L1')
    assert editor.text() == 'abXYef'
    assert editor.calls == 1
    assert editor.label == 'Trim L1'


def test_the_trim_writer_does_not_call_settext():
    text = Path('kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    start = text.index('    def _write_sketch_trim')
    end = text.index('    def _write_power_trim')
    body = text[start:end]
    assert '_after_sketch_write' in body
    assert 'setText' not in body
    after_at = text.index('    def _after_sketch_write')
    power = text[end:after_at]
    assert '_after_sketch_write' in power
    assert 'setText' not in power
    after = text[after_at:text.index('    def _setup_box_filter', after_at)]
    assert 'commit_sketch_edit' in after
    assert 'setText' not in after
    assert after.index('if result is None:') < after.index('self._dirty = True')


def test_an_unchanged_buffer_is_not_written():
    editor = _Editor('abcdef')
    assert commit_sketch_edit(editor, 'abcdef', 'abcdef', label='Trim') is None
    assert editor.calls == 0
    assert editor.text() == 'abcdef'


def test_the_first_circle_click_waits_and_writes_nothing():
    circle = next(
        item for item in overlay_entities(CIRCLE, _xy())
        if isinstance(item, OverlayCircle))
    before = CIRCLE
    session, message, pair = note_circle_split(None, circle, _uv(1.0, 0.0))
    assert pair is None
    assert message == WAITING_CIRCLE
    assert message == "Click a second point on the circle to split it."
    assert before == CIRCLE
    cleared, _, cleared_pair = note_circle_split(None, circle, _uv(0.0, 1.0))
    assert cleared_pair is None
    assert cleared is not None


def test_two_circle_clicks_are_one_edit():
    circle = next(
        item for item in overlay_entities(CIRCLE, _xy())
        if isinstance(item, OverlayCircle))
    session, _, pair = note_circle_split(None, circle, _uv(1.0, 0.0))
    assert pair is None
    _, _, pair = note_circle_split(session, circle, _uv(0.0, 1.0))
    from kenforma.runner import KenformaRunner
    run = KenformaRunner(
        solve_sketches=False, solve_assembly=False).run_source(CIRCLE)
    for value in list(run.namespace.values()):
        if (callable(value) and getattr(value, '_is_kenforma_sketch', False)
                and getattr(value, '_last_sketch', None) is None):
            value()
    got = apply_split(CIRCLE, _xy(), pair, circle, run=run)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert 'sk.circle(' not in got.text
    arcs = [
        item for item in overlay_entities(got.text, _xy())
        if isinstance(item, OverlayCircle) and item.kind == 'arc'
    ]
    assert len(arcs) == 2
    editor = _Editor(CIRCLE)
    commit_source(editor, CIRCLE, got.text, label='Split C1')
    assert editor.calls == 1
    assert 'sk.circle(' not in editor.text()


_OFF_CIRCLE = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    Z = sk.point(0.0 * inch, 0.0 * inch, name='Z')
    W = sk.point(0.5 * inch, 0.0 * inch, name='W')
    L0 = sk.line(Z, W)
    O = sk.point(3.0 * inch, 1.0 * inch, name='O')
    C = sk.point(2.0 * inch, -1.0 * inch, name='C')
    D = sk.point(2.0 * inch, 3.0 * inch, name='D')
    E = sk.point(4.0 * inch, -1.0 * inch, name='E')
    F = sk.point(4.0 * inch, 3.0 * inch, name='F')
    sk.circle(O, 1.0 * inch)
    sk.line(C, D)
    sk.line(E, F)
    return sk
'''

_OFF_ARC = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    Z = sk.point(0.0 * inch, 0.0 * inch, name='Z')
    W = sk.point(0.4 * inch, 0.0 * inch, name='W')
    L0 = sk.line(Z, W)
    O = sk.point(2.0 * inch, 2.0 * inch, name='O')
    C = sk.point(2.5 * inch, 0.0 * inch, name='C')
    D = sk.point(2.5 * inch, 4.0 * inch, name='D')
    sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)
    sk.line(C, D)
    return sk
'''

_EXTRA_CUT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(3.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    E = sk.point(2.0 * inch, -1.0 * inch, name='E')
    F = sk.point(2.0 * inch, 1.0 * inch, name='F')
    G = sk.point(2.5 * inch, -1.0 * inch, name='G')
    H = sk.point(2.5 * inch, 1.0 * inch, name='H')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    L5 = sk.line(G, H)
    return sk
'''


def test_an_unnamed_circle_off_the_origin_is_the_curve_that_is_trimmed():
    samples = [(3.0 * INCH, 2.5 * INCH), (3.0 * INCH, 0.5 * INCH)]
    got = apply_power_trim(_OFF_CIRCLE, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    assert got.summary == 'Trimmed that circle on XY.'
    assert 'L0 = sk.line(Z, W)' in got.text
    assert 'sk.circle(' not in got.text
    assert 'sk.arc(O, 1.0 * inch, 180.0 * degree, 180.0 * degree)' in got.text
    assert 'sk.line(C, D)' in got.text
    assert 'sk.line(E, F)' in got.text


def test_an_unnamed_arc_off_the_origin_is_the_curve_that_is_trimmed():
    samples = [(2.9 * INCH, 2.0 * INCH), (2.9 * INCH, 2.8 * INCH)]
    got = apply_power_trim(_OFF_ARC, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    assert got.summary == 'Trimmed that arc on XY.'
    assert 'L0 = sk.line(Z, W)' in got.text
    assert 'sk.line(C, D)' in got.text
    assert 'sk.arc(O, 1.0 * inch, 0.0 * degree, 90.0 * degree)' not in got.text
    assert (
        'sk.arc(O, 1.0 * inch, 59.99999999999999 * degree, '
        '30.000000000000004 * degree)' in got.text
    )


def test_the_second_piece_after_a_gap_is_the_curve_the_stroke_hits_next():
    samples = [
        _uv(1.5, -0.2),
        _uv(1.5, 1.2),
        _uv(2.8, 1.2),
        _uv(2.8, -0.2),
    ]
    got = apply_power_trim(_EXTRA_CUT, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    assert got.summary == 'Trimmed L1 and L4 on XY.'
    assert 'L1 = sk.line(A, I)' in got.text
    assert 'L4 = sk.line(J, K)' in got.text
    assert 'sk.line(A, B)' not in got.text


def test_a_later_piece_with_nothing_to_trim_is_deleted():
    samples = [
        _uv(1.5, -0.2),
        _uv(1.5, 1.2),
        _uv(2.5, 1.2),
        _uv(2.5, -0.2),
    ]
    got = apply_power_trim(TWO_CUTS, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    horizontal = [
        item for item in overlay_entities(got.text, _xy())
        if getattr(item, 'start_uv', None) is not None
        and abs(item.start_uv[1]) < 1e-6 and abs(item.end_uv[1]) < 1e-6
    ]
    assert len(horizontal) == 1
    span = tuple(sorted((
        round(horizontal[0].start_uv[0] / INCH, 4),
        round(horizontal[0].end_uv[0] / INCH, 4),
    )))
    assert span == (0.0, 1.0)
    assert 'sk.line(C, D)' in got.text
    assert 'sk.line(E, F)' in got.text


def test_power_trim_drag_deletes_an_isolated_arc():
    samples = [_uv(2.7, 2.4), _uv(2.7, 3.0)]
    got = apply_power_trim(LONE_ARC, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    assert got.text == LONE_ARC_DELETED
    ast.parse(got.text)
    from tests.test_ui_sketch_trim import _runs
    _runs(got.text)


def test_power_trim_drag_deletes_an_isolated_circle():
    samples = [_uv(1.0, 0.2), _uv(1.0, -0.2)]
    got = apply_power_trim(CIRCLE_ONLY, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    assert got.text == CIRCLE_ONLY_DELETED
    ast.parse(got.text)
    from tests.test_ui_sketch_trim import _runs
    _runs(got.text)


def test_a_stroke_trims_two_crossed_lines_and_deletes_an_isolated_line():
    samples = [
        _uv(0.5, -0.2),
        _uv(0.5, 0.5),
        _uv(4.0, 0.5),
        _uv(4.0, -0.2),
    ]
    got = apply_power_trim(CROSS_PLUS_LONE, _xy(), samples)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert got.text == CROSS_PLUS_LONE_AFTER
    editor = _Editor(CROSS_PLUS_LONE)
    commit_source(editor, CROSS_PLUS_LONE, got.text, label=got.summary)
    assert editor.calls == 1
    assert editor.text() == CROSS_PLUS_LONE_AFTER


def test_power_trim_stroke_over_a_line_crossing_only_a_circle_does_not_delete_it():
    samples = [_uv(1.5, -0.2), _uv(1.5, 0.2)]
    before = LINE_ACROSS_CIRCLE
    got = apply_power_trim(before, _xy(), samples)
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_intersection'
    assert got.message == (
        "L1: That line crosses nothing, but Trim can't safely delete it "
        "in this sketch. Use Delete.")
    assert before == LINE_ACROSS_CIRCLE


def test_power_trim_stroke_over_a_line_crossing_a_loop_drawn_line_does_not_delete_it():
    from tests.test_ui_sketch_trim import LINE_ACROSS_LOOP

    samples = [_uv(0.5, -0.2), _uv(0.5, 0.2)]
    before = LINE_ACROSS_LOOP
    got = apply_power_trim(before, _xy(), samples)
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_intersection'
    assert got.message == (
        "L1: That line crosses nothing, but Trim can't safely delete it "
        "in this sketch. Use Delete.")
    assert before == LINE_ACROSS_LOOP


def test_a_stroke_across_an_ellipse_is_refused():
    samples = [_uv(-1.0, 0.0), _uv(1.0, 0.0)]
    before = ELLIPSE_ONLY
    got = apply_power_trim(before, _xy(), samples)
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_intersection'
    assert before == ELLIPSE_ONLY


def test_a_stroke_that_crosses_nothing_names_the_stroke():
    got = apply_power_trim(CROSS, _xy(), [_uv(5.0, 5.0), _uv(5.2, 5.0)])
    assert isinstance(got, Refusal)
    assert got.message == "That stroke doesn't cross anything to trim."
    assert got.error_code == 'no_intersection'


def _mouse(kind, x, y):
    from PyQt6.QtCore import QEvent, QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    pos = QPointF(float(x), float(y))
    button = Qt.MouseButton.LeftButton
    buttons = button if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


@pytest.fixture
def qapp():
    from ._qt import require_qt
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _view(qapp, source, kind):
    from kenforma.ui.viewport import KenformaViewport
    view = KenformaViewport()
    view.set_overlay_lines(overlay_entities(source, _xy()))
    view.set_trim_kind(kind)
    view._uv_at_event = lambda event: (1.5 * INCH, 0.0)
    return view


@pytest.mark.display
def test_a_two_pixel_release_emits_one_trim(qapp):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.sketch_trim import KIND_TRIM
    view = _view(qapp, CROSS, KIND_TRIM)
    emitted = []
    view.sketchTrimmed.connect(emitted.append)
    press_uv = (1.5 * INCH, 0.0)
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonPress, 100, 10))
    view._sketch_trim_event(_mouse(QEvent.Type.MouseMove, 102, 10))
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonRelease, 102, 10))
    assert len(emitted) == 1
    kind, target, uv = emitted[0]
    assert kind == KIND_TRIM
    assert target.name == 'L1'
    assert uv == press_uv
    view.close()


@pytest.mark.display
def test_a_forty_pixel_drag_with_trim_emits_one_stroke(qapp):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.sketch_trim import KIND_TRIM
    view = _view(qapp, CROSS, KIND_TRIM)
    emitted = []
    view.sketchTrimmed.connect(emitted.append)
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonPress, 100, 10))
    view._sketch_trim_event(_mouse(QEvent.Type.MouseMove, 140, 10))
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonRelease, 140, 10))
    assert len(emitted) == 1
    kind, target, samples = emitted[0]
    assert kind == 'trim-stroke'
    assert target is None
    assert len(samples) >= 2
    view.close()


@pytest.mark.display
def test_a_long_drag_with_extend_or_split_writes_nothing(qapp):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.sketch_trim import KIND_EXTEND, KIND_SPLIT
    for kind in (KIND_EXTEND, KIND_SPLIT):
        view = _view(qapp, CROSS, kind)
        emitted = []
        view.sketchTrimmed.connect(emitted.append)
        view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonPress, 100, 10))
        view._sketch_trim_event(_mouse(QEvent.Type.MouseMove, 140, 10))
        assert view._sketch_trim_event(
            _mouse(QEvent.Type.MouseButtonRelease, 140, 10)) is True
        assert emitted == []
        view.close()


@pytest.mark.display
def test_the_first_circle_click_waits_until_a_second(qapp):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.sketch_trim import KIND_SPLIT
    view = _view(qapp, CIRCLE, KIND_SPLIT)
    view._uv_at_event = lambda event: (INCH, 0.0)
    emitted = []
    status = []
    view.sketchTrimmed.connect(emitted.append)
    view.status_message.connect(status.append)
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonPress, 100, 10))
    view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonRelease, 102, 10))
    assert emitted == []
    assert status == ["Click a second point on the circle to split it."]
    assert view._circle_split is not None
    view.close()


@pytest.mark.display
def test_cancel_and_a_tool_change_clear_the_pending_circle_click(qapp):
    from PyQt6.QtCore import QEvent

    from kenforma.ui.sketch_trim import KIND_SPLIT, KIND_TRIM
    view = _view(qapp, CIRCLE, KIND_SPLIT)
    view._uv_at_event = lambda event: (INCH, 0.0)
    status = []
    emitted = []
    view.status_message.connect(status.append)
    view.sketchTrimmed.connect(emitted.append)

    def click():
        view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonPress, 100, 10))
        view._sketch_trim_event(_mouse(QEvent.Type.MouseButtonRelease, 102, 10))

    click()
    assert view._circle_split is not None
    assert view.cancel_constraint_mode() is True
    assert view._circle_split is None
    view.set_trim_kind(KIND_SPLIT)
    click()
    assert status[-1] == "Click a second point on the circle to split it."
    assert emitted == []

    view.set_trim_kind(KIND_TRIM)
    assert view._circle_split is None
    view.set_trim_kind(KIND_SPLIT)
    click()
    assert status[-1] == "Click a second point on the circle to split it."
    assert emitted == []
    view.close()


@pytest.mark.display
def test_one_undo_restores_the_exact_prior_text(qapp):
    from ._qt import require_editor_qt
    require_editor_qt(allow_module_level=False)
    from kenforma.ui.editor import KenformaEditor
    editor = KenformaEditor()
    editor.setText(CROSS)
    line = _line(CROSS, 'L1')
    edit = apply_trim(CROSS, _xy(), _uv(1.5, 0.0), line)
    assert isinstance(edit, SourceEdit), edit
    assert commit_source(editor, CROSS, edit.text, label='Trim L1') is None
    assert editor.text() == edit.text
    editor.undo()
    assert editor.text() == CROSS
    editor.close()
