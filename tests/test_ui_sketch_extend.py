"""Extend refusals are whole sentences. Geometry stays in the trim tests."""

import math

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, overlay_entities
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_trim import apply_extend, resolve_extend


INCH = 0.0254

PARALLEL = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(0.0 * inch, 0.5 * inch, name='C')
    D = sk.point(1.0 * inch, 0.5 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

SHORT = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''

MEETING = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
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

TO_CIRCLE = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    O = sk.point(3.0 * inch, 0.0 * inch, name='O')
    L1 = sk.line(A, B)
    C1 = sk.circle(O, 1.0 * inch)
    return sk
'''


def _xy():
    return place_on_standard('xy')


def _uv(x_in, y_in):
    return (x_in * INCH, y_in * INCH)


def _line(source, name):
    entities = overlay_entities(source, _xy())
    for item in entities:
        if getattr(item, 'name', '') == name:
            return item
    raise AssertionError(name)


def test_parallel_lines_use_the_parallel_sentence():
    l1 = _line(PARALLEL, 'L1')
    others = [item for item in overlay_entities(PARALLEL, _xy()) if item is not l1]
    got = resolve_extend(l1, others, _uv(0.8, 0.0))
    assert isinstance(got, Refusal)
    assert got.error_code == 'parallel'
    assert got.message == (
        "Those lines are parallel, so this one can't extend to the other.")


def test_no_hit_uses_the_line_sentence():
    l1 = _line(SHORT, 'L1')
    others = [item for item in overlay_entities(SHORT, _xy()) if item is not l1]
    got = resolve_extend(l1, others, _uv(0.1, 0.0))
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_intersection'
    assert got.message == "That line doesn't reach anything to extend to."


OVERLAP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(5.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 0.0 * mm, name='D')
    E = sk.point(30.0 * mm, -10.0 * mm, name='E')
    F = sk.point(30.0 * mm, 10.0 * mm, name='F')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    L3 = sk.line(E, F)
    return sk
'''


def test_an_end_inside_a_collinear_overlap_writes_nothing(tmp_path):
    """Lead S2: the sentence is pinned and the source file is unchanged."""
    source_path = tmp_path / 'overlap.kenforma'
    source_path.write_bytes(OVERLAP.encode())
    before = source_path.read_bytes()
    line = _line(OVERLAP, 'L1')
    got = apply_extend(OVERLAP, _xy(), (0.009, 0.0), line)
    assert isinstance(got, Refusal)
    assert got.message == "That end already meets the other curve."
    assert got.error_code == 'already_meeting'

    class _Buf:
        def __init__(self, text):
            self._text = text
            self.calls = []

        def text(self):
            return self._text

        def replace_spans(self, edits, *, label, source_undo=None):
            self.calls.append((label, edits))
            return None

    class _Status:
        def show_error(self, message):
            self.message = message

    buf = _Buf(OVERLAP)
    host = type('Host', (), {})()
    host._editor = buf
    host._statusbar = _Status()
    host._source_undo = None
    host._dirty = False
    from kenforma.ui.mainwindow import KenformaMainWindow
    wrote = KenformaMainWindow._after_sketch_write(
        host, OVERLAP, got, 'extend')
    assert wrote is False
    assert buf.text() == OVERLAP
    assert buf.calls == []
    assert host._dirty is False
    assert source_path.read_bytes() == before


def test_an_end_that_meets_does_not_take_the_next_hit():
    l1 = _line(MEETING, 'L1')
    others = [item for item in overlay_entities(MEETING, _xy()) if item is not l1]
    got = resolve_extend(l1, others, _uv(0.8, 0.0))
    assert isinstance(got, Refusal)
    assert got.error_code == 'already_meeting'
    assert got.message == "That end already meets the other curve."
    written = apply_extend(MEETING, _xy(), _uv(0.8, 0.0), l1)
    assert isinstance(written, Refusal)
    assert written.message == got.message


def test_a_circle_has_no_end():
    circle = next(
        item for item in overlay_entities(CIRCLE, _xy())
        if isinstance(item, OverlayCircle) and item.kind == 'circle')
    got = apply_extend(CIRCLE, _xy(), _uv(1.0, 0.0), circle)
    assert isinstance(got, Refusal)
    assert got.error_code == 'no_end'
    assert got.message == "A circle has no end to extend."


def test_an_arc_that_reaches_nothing_uses_the_arc_sentence():
    source = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point(5.0 * inch, 5.0 * inch, name='C')
    D = sk.point(6.0 * inch, 5.0 * inch, name='D')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, 45.0 * degree)
    L2 = sk.line(C, D)
    return sk
'''
    arc = _line(source, 'A1')
    before = source
    got = apply_extend(before, _xy(), (0.9 * INCH, 0.1 * INCH), arc)
    assert isinstance(got, Refusal)
    assert got.message == "That arc doesn't reach anything to extend to."
    assert got.error_code == 'no_intersection'
    assert before == source


def test_closing_the_arc_uses_the_full_circle_sentence():
    sweep = math.degrees(2.0 * math.pi - 0.02)
    x_cut = math.cos(2.0 * math.pi - 0.0005)
    source = f'''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    C = sk.point({x_cut} * inch, -2.0 * inch, name='C')
    D = sk.point({x_cut} * inch, 2.0 * inch, name='D')
    A1 = sk.arc(O, 1.0 * inch, 0.0 * degree, {sweep} * degree)
    L2 = sk.line(C, D)
    return sk
'''
    arc = _line(source, 'A1')
    angle = 0.9 * (2.0 * math.pi - 0.02)
    before = source
    got = apply_extend(
        before, _xy(), (INCH * math.cos(angle), INCH * math.sin(angle)), arc)
    assert isinstance(got, Refusal)
    assert got.message == "That extend would close the arc into a circle."
    assert got.error_code == 'full_circle'
    assert before == source


def test_an_ellipse_cannot_be_extended():
    ellipse = OverlayCircle(
        name='E1', center_name='O', radius=INCH,
        center_uv=(0.0, 0.0), kind='ellipse')
    before = PARALLEL
    got = apply_extend(before, _xy(), _uv(0.5, 0.0), ellipse)
    assert isinstance(got, Refusal)
    assert got.message == "That curve can't be extended."
    assert got.error_code == 'unsupported_kind'
    assert before == PARALLEL


def test_a_name_keyword_boundary_is_bound_before_on_curve():
    source = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(0.5 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    sk.line(C, D, name='W')
    return sk
'''
    from kenforma.ui.sketch_emit import SourceEdit
    line = _line(source, 'L1')
    got = apply_extend(source, _xy(), _uv(0.4, 0.0), line)
    assert isinstance(got, SourceEdit), got
    assert "name='W'" in got.text
    assert 'sk.on_curve' in got.text
    assert 'on_curve' in got.text
    assert 'sk.on_curve(' in got.text
    # The wall's name= string is not the variable the tie uses.
    assert 'sk.on_curve(' in got.text and ', W)' not in got.text
    namespace = {}
    exec(compile(got.text, '<sketch>', 'exec'), namespace)
    namespace['sketch']()


def test_a_line_extends_to_the_near_side_of_a_circle():
    l1 = _line(TO_CIRCLE, 'L1')
    got = apply_extend(TO_CIRCLE, _xy(), _uv(0.4, 0.0), l1)
    from kenforma.ui.sketch_emit import SourceEdit
    assert isinstance(got, SourceEdit), got
    kept = _line(got.text, 'L1')
    assert abs(kept.end_uv[0] - 2.0 * INCH) < 1e-6
    assert abs(kept.end_uv[1]) < 1e-6


def test_extend_calls_plan_extend(monkeypatch):
    from kenforma.sketch._extend import plan_extend as real_plan
    from kenforma.ui.sketch_emit import SourceEdit

    seen = []

    def wrapped(*args, **kwargs):
        seen.append(True)
        return real_plan(*args, **kwargs)

    monkeypatch.setattr('kenforma.sketch._extend.plan_extend', wrapped)
    l1 = _line(SHORT, 'L1')
    got = apply_extend(SHORT, _xy(), _uv(0.4, 0.0), l1)
    assert seen, 'plan_extend was not called'
    assert isinstance(got, SourceEdit), got
