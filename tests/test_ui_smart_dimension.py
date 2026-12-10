"""
Smart Dimension S2c: reference commit, ``at=``, over-define notice.

No Qt. The window writes through ``KenformaEditor.replace_spans``;
the buffer here is that same contract — one batch, one undo step,
never ``setText``. Over-defined is ``diagnose_sketch``. This file
fails if ``redundant_constraints`` is called on an ordinary edit.
"""

from __future__ import annotations

import ast

from kenforma.sketch import Sketch, SketchPlane
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_dimension_infer import (
    MSG_FORCE_DRIVING, MSG_MAKE_DRIVING, MSG_OVERDEFINE,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import (
    SmartDimensionSession, HoverChoice,
)
from kenforma.units import UnitSystem, execute_kenforma_source, mm

RECT = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40.0 * mm,
        sk.length(left) == 20.0 * mm,
    )
    return sk
'''

LINE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(50.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''


class Buffer:
    """``KenformaEditor.replace_spans`` contract without QScintilla."""

    def __init__(self, text: str):
        self._text = text
        self.undo: list[tuple[str, str, str]] = []
        self.set_text_calls = 0
        self.replace_calls = 0

    def text(self) -> str:
        return self._text

    def setText(self, text: str) -> None:
        self.set_text_calls += 1
        self._text = text

    def replace_spans(self, edits, *, label, source_undo=None):
        self.replace_calls += 1
        before = self._text
        changing = []
        for start, end, expected, replacement in edits:
            if before[start:end] != expected:
                return 'The code at that span changed. Nothing was written.'
            if expected != replacement:
                changing.append((start, end, expected, replacement))
        if not changing:
            return None
        text = before
        for start, end, _expected, replacement in sorted(
                changing, key=lambda item: item[0], reverse=True):
            text = text[:start] + replacement + text[end:]
        self._text = text
        self.undo.append((label, before, text))
        if source_undo is not None:
            source_undo.append((label, before, text))
        return None

    def undo_once(self) -> None:
        _label, before, after = self.undo.pop()
        assert self._text == after
        self._text = before


def _xy():
    return place_on_standard('xy')


def _line(name, start, end, start_name='A', end_name='B'):
    return OverlayLine(name, start_name, end_name, start, end)


def _rect_sketch():
    sk = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(40.0 * mm, 0.0 * mm, name='B')
    c = sk.point(40.0 * mm, 20.0 * mm, name='C')
    d = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    left = sk.line(d, a, name='left')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40.0 * mm,
        sk.length(left) == 20.0 * mm,
    )
    return sk


def _line_sketch():
    sk = Sketch(SketchPlane.XY, UnitSystem('mm', 'degree'), name='plate')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L1')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk


def _place_and_open(session, overlay, cursor=(0.02, 0.01)):
    session.start([overlay])
    session.press(HoverChoice(), cursor)
    assert session.state == 'value', session.notice


def _apply(editor: Buffer, edit, *, label: str) -> None:
    assert not isinstance(edit, Refusal)
    assert edit.edits
    assert editor.set_text_calls == 0
    assert editor.replace_spans(list(edit.edits), label=label) is None


def _sketch_from_source(source: str):
    namespace = execute_kenforma_source(source)
    fn = namespace.get('sketch')
    if callable(fn):
        built = fn()
        if built is not None:
            return built
    raise AssertionError('no sketch in executed source')


def test_an_over_defining_dimension_commits_as_reference():
    """Spec §10.7 / D3. Reference form, notice, two undos restore."""
    original = RECT
    sketch = _rect_sketch()
    session = SmartDimensionSession(original, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    editor = Buffer(original)
    edit = session.commit()
    _apply(editor, edit, label='Dimension')
    text = editor.text()
    assert 'sk.length(top, reference=True)' in text
    notice = session.overdefine_notice
    assert notice is not None
    assert notice.visible is True
    assert notice.text == MSG_OVERDEFINE
    assert notice.action == MSG_MAKE_DRIVING
    driving = session.make_driving()
    _apply(editor, driving, label='Make driving')
    assert 'reference=True' not in editor.text()
    assert 'sk.length(top)' in editor.text()
    editor.undo_once()
    assert 'reference=True' in editor.text()
    editor.undo_once()
    assert editor.text() == original
    assert editor.set_text_calls == 0
    assert editor.replace_calls == 2


def test_a_dragged_label_round_trips_as_at():
    """D1. A dragged label is stored as ``at=`` and re-read from source."""
    sketch = _line_sketch()
    session = SmartDimensionSession(LINE, _xy(), sketch)
    overlay = _line('L1', (0.0, 0.0), (0.05, 0.0))
    _place_and_open(session, overlay)
    session.move_label((4.0 * mm, 6.0 * mm))
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'at=' in edit.text
    assert '4.0 * mm' in edit.text
    assert '6.0 * mm' in edit.text
    live = _sketch_from_source(edit.text)
    stored = next(
        expr for expr in live.constraints if getattr(expr, 'kind', '') == 'length')
    assert stored.label_at is not None
    assert float(stored.label_at[0].to(mm).magnitude) == 4.0
    assert float(stored.label_at[1].to(mm).magnitude) == 6.0
    ast.parse(edit.text)


def test_an_unplaced_label_writes_no_at():
    """D1. The keyword is omitted until the author places the label."""
    sketch = _line_sketch()
    session = SmartDimensionSession(LINE, _xy(), sketch)
    overlay = _line('L1', (0.0, 0.0), (0.05, 0.0))
    _place_and_open(session, overlay)
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'at=' not in edit.text
    assert 'sk.length(L1)' in edit.text


def test_ordinary_edit_does_not_call_redundant_constraints(monkeypatch):
    """Lead 2 / Kernel: K6 is not on the per-edit or commit path."""

    def boom(*_args, **_kwargs):
        raise AssertionError('redundant_constraints called on ordinary edit')

    monkeypatch.setattr('kenforma.solver.redundant_constraints', boom)
    monkeypatch.setattr(
        'kenforma.solver.solver.redundant_constraints', boom)
    monkeypatch.setattr('kenforma.solver.entity_dof', boom)
    monkeypatch.setattr('kenforma.ui.sketch_dof._entity_dof', boom)

    sketch = _line_sketch()
    session = SmartDimensionSession(LINE, _xy(), sketch)
    overlay = _line('L1', (0.0, 0.0), (0.05, 0.0))
    _place_and_open(session, overlay)
    session.set_value('12')
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'reference=True' not in edit.text
    assert '12 * mm' in edit.text

    over = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), over)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'reference=True' in edit.text


def test_a_reference_dimension_round_trips_through_execute():
    """Kernel N4. ``reference=True`` is visible on the live constraint."""
    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    live = _sketch_from_source(edit.text)
    stored = next(
        expr for expr in live.constraints
        if getattr(expr, 'kind', '') == 'length'
        and getattr(getattr(expr, 'lhs', None), 'name', '') == 'top')
    assert stored.is_reference is True


def test_a_dragged_label_in_inches_writes_the_file_unit():
    """D1. Non-round offset in an inch file, no rounding noise."""
    source = '''\
from kenforma.units import inch, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''
    from kenforma.units import inch

    sketch = Sketch('plate', UnitSystem('inch', 'degree'))
    a = sketch.point(0.0 * inch, 0.0 * inch, name='A')
    b = sketch.point(2.0 * inch, 0.0 * inch, name='B')
    line = sketch.line(a, b, name='L1')
    sketch.constrain(sketch.fixed_point(a), sketch.horizontal(line))
    session = SmartDimensionSession(source, _xy(), sketch)
    _place_and_open(session, _line('L1', (0.0, 0.0), (0.0508, 0.0)))
    session.move_label((0.125 * inch, 0.375 * inch))
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'at=(0.125 * inch, 0.375 * inch)' in edit.text
    live = _sketch_from_source(edit.text)
    stored = next(
        expr for expr in live.constraints if getattr(expr, 'kind', '') == 'length')
    assert float(stored.label_at[0].to(inch).magnitude) == 0.125
    assert float(stored.label_at[1].to(inch).magnitude) == 0.375


TWO_SKETCHES = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
    )
    sk.constrain(sk.length(bottom) == 40.0 * mm)
    sk.constrain(sk.length(left) == 20.0 * mm)
    sk.constrain(
        sk.length(_keep(sk.length(bottom)), reference=True) == 40.0 * mm)
    return sk

@part.sketch(part.offset_plane(part.XY_plane, 10.0 * mm))
def other(sk):
    P = sk.point(0.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(10.0 * mm, 0.0 * mm, name='Q')
    L1 = sk.line(P, Q, name='L1')
    sk.constrain(sk.length(L1) == 10.0 * mm)
    return sk
'''


def _line_with(source: str, marker: str) -> int:
    for index, line in enumerate(source.splitlines(), start=1):
        if marker in line:
            return index
    raise AssertionError(f'{marker!r} not in source')


def test_two_sketches_do_not_steal_the_committed_factory():
    """Lead / QA B2. Sitting sketch + call_line, not file-wide walk."""
    from kenforma.ui.sketch_dimension_resolve import (
        dimension_factory, drop_reference_keyword,
    )
    import kenforma.ui.sketch_dimension_resolve as resolve

    assert not hasattr(resolve, '_last_dimension_factory')
    source = B2_OTHER_DRIVING
    call_line = _line_with(source, 'sk.length(top, reference=True)')
    factory = dimension_factory(source, placed=_xy(), call_line=call_line)
    assert factory is not None
    assert factory.args[0].id == 'top'
    assert dimension_factory(source) is None
    driving = drop_reference_keyword(
        source, placed=_xy(), call_line=call_line)
    assert not isinstance(driving, Refusal)
    assert 'sk.length(top)' in driving.text
    assert 'sk.length(M)' in driving.text
    assert 'reference=True' not in driving.text


def test_a_nested_length_call_is_not_the_factory():
    """Lead / QA B2. Compare.left is the outer length, not a nested one."""
    from kenforma.ui.sketch_dimension_resolve import (
        dimension_factory, drop_reference_keyword, set_at_keyword,
    )

    source = TWO_SKETCHES
    call_line = _line_with(source, 'reference=True')
    factory = dimension_factory(source, placed=_xy(), call_line=call_line)
    assert factory is not None
    assert factory.func.attr == 'length'
    inner = factory.args[0]
    assert isinstance(inner, ast.Call)
    assert inner.func.id == '_keep'
    driving = drop_reference_keyword(
        source, placed=_xy(), call_line=call_line)
    assert not isinstance(driving, Refusal)
    assert 'reference=True' not in driving.text
    assert 'sk.length(L1)' in driving.text
    assert 'sk.length(bottom) == 40.0 * mm' in driving.text
    placed = set_at_keyword(
        driving.text, (4.0 * mm, 6.0 * mm), 'mm',
        placed=_xy(), call_line=call_line)
    assert not isinstance(placed, Refusal)
    assert 'at=(4.0 * mm, 6.0 * mm)' in placed.text
    assert 'sk.length(L1, at=' not in placed.text
    assert 'sk.length(bottom, at=' not in placed.text


B2_OTHER_DRIVING = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40.0 * mm,
        sk.length(left) == 20.0 * mm,
    )
    sk.constrain(sk.length(top, reference=True) == 40.0 * mm)
    return sk

@part.sketch(part.offset_plane(part.XY_plane, 10.0 * mm))
def other(sk):
    P = sk.point(0.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(10.0 * mm, 0.0 * mm, name='Q')
    M = sk.line(P, Q, name='M')
    sk.constrain(sk.length(M) == 10.0 * mm)
    return sk
'''

B2_OTHER_REFERENCE = B2_OTHER_DRIVING.replace(
    'sk.constrain(sk.length(M) == 10.0 * mm)',
    'sk.constrain(sk.length(M, reference=True) == 10.0 * mm)',
)

B2_NESTED_IF = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    bottom = sk.line(A, B, name='bottom')
    right = sk.line(B, C, name='right')
    top = sk.line(C, D, name='top')
    left = sk.line(D, A, name='left')
    sk.constrain(
        sk.coincident(A, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(left) == 20.0 * mm,
    )
    if True:
        sk.constrain(sk.length(bottom, reference=True) == 40.0 * mm)
    sk.constrain(sk.length(top, reference=True) == 40.0 * mm)
    return sk
'''


def _session_on_source(source: str, marker: str):
    session = SmartDimensionSession(source, _xy(), _rect_sketch())
    session.active = True
    session.state = 'idle'
    session._committed_call_line = None
    for index, line in enumerate(source.splitlines(), start=1):
        if marker in line:
            session._committed_call_line = index
            break
    assert session._committed_call_line is not None
    return session


def test_make_driving_does_not_refuse_when_the_other_sketch_is_driving():
    """QA B2 (a). The other sketch's sk.length(M) is already driving."""
    session = _session_on_source(B2_OTHER_DRIVING, 'sk.length(top, reference=True)')
    edit = session.make_driving()
    assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
    assert 'sk.length(top)' in edit.text
    assert 'reference=True' not in edit.text
    assert 'sk.length(M)' in edit.text


def test_make_driving_does_not_drop_the_other_sketch_reference():
    """QA B2 (b). The other sketch's reference=True stays."""
    session = _session_on_source(
        B2_OTHER_REFERENCE, 'sk.length(top, reference=True)')
    edit = session.make_driving()
    assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
    assert 'sk.length(top)' in edit.text
    assert 'sk.length(M, reference=True)' in edit.text
    assert edit.text.count('reference=True') == 1


def test_move_label_does_not_write_at_on_the_other_sketch():
    """QA B2 (c). at= lands on the sitting L1, not sk.length(M)."""
    source = LINE.replace(
        '    return sk\n',
        '    sk.constrain(sk.length(L1) == 50.0 * mm)\n    return sk\n',
    ) + '''
@part.sketch(part.offset_plane(part.XY_plane, 10.0 * mm))
def other(sk):
    P = sk.point(0.0 * mm, 0.0 * mm, name='P')
    Q = sk.point(10.0 * mm, 0.0 * mm, name='Q')
    M = sk.line(P, Q, name='M')
    sk.constrain(sk.length(M) == 10.0 * mm)
    return sk
'''
    session = _session_on_source(source, 'sk.length(L1)')
    edit = session.move_label((4.0 * mm, 6.0 * mm))
    assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
    assert 'sk.length(L1, at=(4.0 * mm, 6.0 * mm))' in edit.text
    assert 'sk.length(M, at=' not in edit.text


def test_a_nested_earlier_call_is_not_picked_over_a_later_one():
    """QA B2 (d). An if-nested earlier reference is not the target."""
    session = _session_on_source(B2_NESTED_IF, 'sk.length(top, reference=True)')
    edit = session.make_driving()
    assert not isinstance(edit, Refusal), getattr(edit, 'message', edit)
    assert 'sk.length(bottom, reference=True)' in edit.text
    assert 'sk.length(top, reference=True)' not in edit.text
    assert 'sk.length(top)' in edit.text


def test_over_cap_skips_the_rank_check(monkeypatch):
    """Kernel B1. Above 24 drawn entities, write driving and do not diagnose."""
    from kenforma.ui.sketch_dof import DOF_AUTO_DIAGNOSIS_MAX_ENTITIES

    calls = []

    def boom(*_args, **_kwargs):
        calls.append(1)
        raise RuntimeError('diagnose_sketch must not run over the cap')

    monkeypatch.setattr('kenforma.solver.diagnose_sketch', boom)

    lines = []
    body = []
    for i in range(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1):
        body.append(
            f'    P{i}a = sk.point({float(i)} * mm, 0.0 * mm, name="P{i}a")\n'
            f'    P{i}b = sk.point({float(i)} * mm, 10.0 * mm, name="P{i}b")\n'
            f'    L{i} = sk.line(P{i}a, P{i}b, name="L{i}")'
        )
        lines.append(f'L{i}')
    source = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        "part = Part(name='plate')\n"
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        + '\n'.join(body)
        + '\n    return sk\n'
    )
    sketch = Sketch('plate', UnitSystem('mm', 'degree'))
    overlays = []
    for i in range(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES + 1):
        a = sketch.point(float(i) * mm, 0.0 * mm, name=f'P{i}a')
        b = sketch.point(float(i) * mm, 10.0 * mm, name=f'P{i}b')
        line = sketch.line(a, b, name=f'L{i}')
        overlays.append(line)
    session = SmartDimensionSession(source, _xy(), sketch)
    overlay = _line('L0', (0.0, 0.0), (0.0, 0.01), 'P0a', 'P0b')
    _place_and_open(session, overlay)
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'reference=True' not in edit.text
    assert session.overdefine_notice is None
    assert calls == []


def test_none_or_false_does_not_override_a_true_overdefine(monkeypatch):
    """Kernel B1. A later None or False must not drop a computed True."""
    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    assert session._predicted_overdefine is True
    monkeypatch.setattr(
        'kenforma.ui.sketch_smart_dimension.would_overdefine',
        lambda *_a, **_k: None)
    assert session.predict_overdefine() is True
    monkeypatch.setattr(
        'kenforma.ui.sketch_smart_dimension.would_overdefine',
        lambda *_a, **_k: False)
    assert session.predict_overdefine() is True
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'reference=True' in edit.text


def test_over_defining_commit_diagnoses_once(monkeypatch):
    """Kernel B1. Open-time rank is reused at commit."""
    from kenforma.solver import diagnose_sketch as real

    calls = []

    def counted(sketch):
        calls.append(1)
        return real(sketch)

    monkeypatch.setattr('kenforma.solver.diagnose_sketch', counted)
    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    edit = session.commit()
    assert not isinstance(edit, Refusal)
    assert 'reference=True' in edit.text
    assert len(calls) == 1


def test_would_overdefine_does_not_mutate_the_live_list():
    sketch = _rect_sketch()
    before = list(sketch._constraints)
    from kenforma.ui.sketch_dimension_resolve import would_overdefine
    from kenforma.units import mm as mm_u

    candidate = sketch.length(sketch._lines['top']) == 40.0 * mm_u
    assert would_overdefine(sketch, candidate) is True
    assert sketch._constraints == before


def test_alt_r_on_an_over_defining_candidate_names_the_force_path():
    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    assert session._as_reference is True
    assert session.alt_r() is False
    assert session.hint == MSG_FORCE_DRIVING
    assert session.notice == MSG_FORCE_DRIVING


def test_after_make_driving_the_chip_reads_over_defined():
    from kenforma.solver import entity_dof
    from kenforma.ui.sketch_status import (
        chip_paint_from_report, chip_paint_text, report_chip_secondary,
        report_chip_text,
    )

    sketch = _rect_sketch()
    session = SmartDimensionSession(RECT, _xy(), sketch)
    top = _line('top', (0.04, 0.02), (0.0, 0.02), 'C', 'D')
    _place_and_open(session, top)
    session.commit()
    driving = session.make_driving()
    assert not isinstance(driving, Refusal)
    live = _sketch_from_source(driving.text)
    report = entity_dof(live)
    assert report_chip_text(report) == 'Over-defined'
    assert chip_paint_text(report_chip_text(report)) == 'Over-defined ⚠'
    assert report_chip_secondary(report) == '1 redundant'
    assert chip_paint_from_report(report) == (
        'Over-defined ⚠ · 1 redundant')
    assert getattr(report, 'highlight_id', None) in (None, '')
