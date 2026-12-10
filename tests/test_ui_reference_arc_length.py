"""Reference-only arc-length Smart Dimension. Isolated from #2688.

An arc pick offers Radius (default) and Reference Arc Length through
Tab / Shift+Tab. Circles stay radius-only. Commit writes the shipped
``sk.arc_length(..., reference=True)`` factory. No driving mode.
"""

from __future__ import annotations

import ast
import math
import os

import pytest

from kenforma.sketch import Sketch
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine
from kenforma.ui.sketch_dimension import (
    DIMENSIONED_KINDS, _ARC_LENGTH_FALLBACK, _ARC_LENGTH_PREFIX,
    dimension_boxes, dimension_caption,
)
from kenforma.ui.sketch_dimension_infer import (
    MSG_ARC_LENGTH, MSG_ARC_LENGTH_DRIVING, MSG_ARC_LENGTH_EDIT,
    MSG_ARC_LENGTH_MEASURED, MSG_DELIBERATE_REFERENCE, MSG_TAB_ARC_LENGTH,
    infer,
)
from kenforma.ui.sketch_dimension_resolve import (
    dimension_entries, live_dimensions, set_at_keyword,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.ui.sketch_smart_dimension import (
    IDLE, PLACING_HINT, VALUE, HoverChoice, SmartDimensionSession,
    display_prefill, value_box_tooltip,
)
from kenforma.units import UnitSystem, degree, execute_kenforma_source, mm

QUARTER = 5.0 * math.pi
THREE_QUARTER = 15.0 * math.pi
QUARTER_LABEL_MM = f'(⌒{display_prefill(QUARTER, angle=False)})'
THREE_QUARTER_LABEL_MM = f'(⌒{display_prefill(THREE_QUARTER, angle=False)})'
QUARTER_LABEL_INCH = (
    f'(⌒{display_prefill(QUARTER / 25.4, angle=False)})'
)

MM_SRC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * mm, 0.0 * mm, name='O')
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

INCH_SRC = '''\
from kenforma.units import inch, degree, mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * inch, 0.0 * inch, name='O')
    A1 = sk.arc(O, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

METER_ALIAS_SRC = '''\
from kenforma.units import meter as m, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(0.0 * m, 0.0 * m, name='O')
    A1 = sk.arc(O, 0.01 * m, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''

NEG_SRC = MM_SRC.replace('90.0 * degree', '-90.0 * degree')
MAJOR_SRC = MM_SRC.replace('90.0 * degree', '270.0 * degree')


def _xy():
    return place_on_standard('xy')


def _apply(source, edits):
    text = source
    ordered = sorted(edits, key=lambda item: item[0], reverse=True)
    for start, end, expected, replacement in ordered:
        assert text[start:end] == expected
        text = text[:start] + replacement + text[end:]
    return text


def _arc(sweep, *, name='A1', radius=0.01):
    return OverlayCircle(
        name, 'O', radius=radius, center_uv=(0.0, 0.0), kind='arc',
        start_angle=0.0, sweep_angle=sweep,
    )


def _circle():
    return OverlayCircle(
        'C1', 'O', radius=0.01, center_uv=(0.0, 0.0), kind='circle')


def _line():
    return OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))


def _session(source=MM_SRC, sketch=None):
    return SmartDimensionSession(source, _xy(), sketch)


def _mm_sketch(sweep_deg=90.0):
    sk = Sketch('plate', UnitSystem('mm', 'degree'))
    origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
    arc = sk.arc(
        origin, 10.0 * mm, 0.0 * degree, sweep_deg * degree, name='A1')
    return sk, arc


def _place_arc_length(session, arc):
    session.start([arc])
    assert session.intent.variant == 'radius'
    session.tab()
    assert session.intent.variant == 'arc_length'
    session.press(HoverChoice(), (0.01, 0.01))
    return session


def _part_sketch(source: str):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner(build_idle_sketches=True).run_source(source)
    assert result.success, result.errors
    idle = list((result.idle_sketches or {}).values())
    if idle:
        return idle[0]
    return next(
        feat.params['sketch'] for feat in result.part.features
        if feat.kind == 'sketch')


class TestPinnedStrings:
    def test_user_facing_copy_is_exact(self):
        assert MSG_ARC_LENGTH == 'Reference arc length.'
        assert MSG_ARC_LENGTH_DRIVING == (
            'Reference arc length cannot become driving.')
        assert MSG_ARC_LENGTH_EDIT == (
            'Reference dimension: edit the arc to change it.')
        assert MSG_ARC_LENGTH_MEASURED == (
            'Reference arc length is a measurement that updates when the '
            'geometry changes.')
        assert MSG_TAB_ARC_LENGTH == 'Tab: Reference arc length'
        assert PLACING_HINT == (
            'Tab / Shift+Tab: next / previous variant. Esc: cancel.')
        assert f'{MSG_TAB_ARC_LENGTH}. {PLACING_HINT}' == (
            'Tab: Reference arc length. '
            'Tab / Shift+Tab: next / previous variant. Esc: cancel.')
        assert QUARTER_LABEL_MM == '(⌒15.71)'
        assert THREE_QUARTER_LABEL_MM == '(⌒47.12)'
        assert QUARTER_LABEL_INCH == '(⌒0.62)'
        assert DIMENSIONED_KINDS == (
            'length', 'distance', 'angle', 'radius')
        assert _ARC_LENGTH_PREFIX == '⌒'
        assert _ARC_LENGTH_FALLBACK == 'that arc length'


class TestMeasuredLength:
    def test_quarter_turn_is_five_pi_mm(self):
        intent = infer([_arc(math.pi / 2)])
        assert intent.factory == 'radius'
        length = infer([_arc(math.pi / 2)], variant='arc_length')
        assert length.factory == 'arc_length'
        assert length.measured_si == pytest.approx(QUARTER / 1000.0)

    def test_negative_quarter_turn_uses_abs_sweep(self):
        length = infer([_arc(-math.pi / 2)], variant='arc_length')
        assert length.measured_si == pytest.approx(QUARTER / 1000.0)

    def test_three_quarter_turn_is_not_the_minor_arc(self):
        length = infer([_arc(3.0 * math.pi / 2)], variant='arc_length')
        assert length.measured_si == pytest.approx(THREE_QUARTER / 1000.0)
        assert length.measured_si != pytest.approx(QUARTER / 1000.0)

    def test_commit_emits_the_shipped_factory_as_reference(self):
        session = _place_arc_length(_session(), _arc(math.pi / 2))
        assert session.state == VALUE
        assert session.source == MM_SRC
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        line = (
            'sk.constrain(sk.arc_length(A1, reference=True) == 15.71 * mm)'
        )
        assert line in edit.text
        assert 'sk.arc_length(A1)' not in edit.text.replace(
            'sk.arc_length(A1, reference=True)', '')


class TestTabCycle:
    def test_arc_tab_cycles_radius_then_reference_arc_length(self):
        session = _session()
        session.start([_arc(math.pi / 2)])
        assert session.intent.variants == ('radius', 'arc_length')
        assert session.intent.variant == 'radius'
        assert session.intent.factory == 'radius'
        assert session.hint == f'{MSG_TAB_ARC_LENGTH}. {PLACING_HINT}'
        assert session.intent.hint == MSG_TAB_ARC_LENGTH
        session.tab()
        assert session.intent.variant == 'arc_length'
        assert session.intent.factory == 'arc_length'
        assert session.notice == MSG_ARC_LENGTH
        assert session.preview_state().label == QUARTER_LABEL_MM
        assert session.preview_state().reference is True
        assert session.source == MM_SRC
        session.tab()
        assert session.intent.variant == 'radius'
        assert session.intent.factory == 'radius'
        assert session.hint == f'{MSG_TAB_ARC_LENGTH}. {PLACING_HINT}'

    def test_shift_tab_reverses_and_wraps(self):
        session = _session()
        session.start([_arc(math.pi / 2)])
        assert session.intent.variant == 'radius'
        session.tab(forward=False)
        assert session.intent.variant == 'arc_length'
        session.tab(forward=False)
        assert session.intent.variant == 'radius'

    def test_circle_radius_is_unchanged(self):
        session = _session()
        session.start([_circle()])
        assert infer([_circle()]).variants == ('radius',)
        assert session.intent.variants == ('radius',)
        session.tab()
        session.tab(forward=False)
        assert session.intent.variant == 'radius'
        assert session.intent.factory == 'radius'
        assert session.notice == ''
        assert session.hint == PLACING_HINT
        assert session.intent.hint == ''

    def test_reference_mode_cannot_become_driving_and_writes_nothing(self):
        session = _place_arc_length(_session(), _arc(math.pi / 2))
        assert session.notice == MSG_ARC_LENGTH_MEASURED
        assert session.hint == MSG_ARC_LENGTH_MEASURED
        assert session.source == MM_SRC
        refused = session.alt_r()
        assert isinstance(refused, Refusal)
        assert refused.message == MSG_ARC_LENGTH_DRIVING
        assert session.notice == MSG_ARC_LENGTH_DRIVING
        assert session._as_reference is True
        assert session.source == MM_SRC
        driving = session.make_driving()
        assert isinstance(driving, Refusal)
        assert driving.message == MSG_ARC_LENGTH_DRIVING
        assert session.source == MM_SRC

    def test_typed_line_value_survives_tab(self):
        session = _session()
        diagonal = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.03))
        session.start([diagonal])
        session.press(HoverChoice(), (0.02, 0.015))
        assert session.state == VALUE
        assert session.intent.variants == ('aligned', 'horizontal', 'vertical')
        session.set_value('25')
        assert session.value_text == '25'
        session.tab()
        assert session.value_text == '25'
        session.tab()
        assert session.value_text == '25'
        session.tab()
        assert session.intent.variant == 'aligned'
        assert session.value_text == '25'
        assert session.source == MM_SRC

    def test_value_box_refills_when_tabbing_radius_and_arc_length(self):
        session = _session()
        session.start([_arc(math.pi / 2)])
        session.press(HoverChoice(), (0.01, 0.01))
        assert session.state == VALUE
        assert session.value_text == display_prefill(10.0, angle=False)
        session.tab()
        assert session.intent.variant == 'arc_length'
        assert session.value_text == display_prefill(QUARTER, angle=False)
        session.tab()
        assert session.intent.variant == 'radius'
        assert session.value_text == display_prefill(10.0, angle=False)

    def test_radius_alt_r_survives_tab_to_arc_length_and_back(self):
        session = _session()
        session.start([_arc(math.pi / 2)])
        session.press(HoverChoice(), (0.01, 0.01))
        assert session.state == VALUE
        assert session.intent.variant == 'radius'
        assert session.alt_r() is True
        assert session._as_reference is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        session.tab()
        assert session.intent.variant == 'arc_length'
        assert session._as_reference is True
        session.tab()
        assert session.intent.variant == 'radius'
        assert session._as_reference is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        assert session.hint == MSG_DELIBERATE_REFERENCE
        assert session.source == MM_SRC

    def test_typed_value_cannot_drive_reference_arc_length(self):
        sk, _arc_ent = _mm_sketch()
        session = _place_arc_length(_session(sketch=sk), _arc(math.pi / 2))
        measured = display_prefill(QUARTER, angle=False)
        assert session.state == VALUE
        assert session.value_readonly is True
        assert session.value_text == measured
        assert value_box_tooltip(session) == MSG_ARC_LENGTH_MEASURED
        assert session.notice == MSG_ARC_LENGTH_MEASURED
        geometry_before = {
            'points': dict((session.geometry or {}).get('points') or {}),
            'radii': dict((session.geometry or {}).get('radii') or {}),
        }
        source_before = session.source
        session.set_value('99')
        assert session.value_text == measured
        assert session.geometry.get('points') == geometry_before['points']
        assert session.geometry.get('radii') == geometry_before['radii']
        assert session.source == source_before
        assert session._as_reference is True
        session.wheel(1)
        assert session.value_text == measured
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert '99' not in edit.text
        assert 'reference=True' in edit.text
        assert '15.71 * mm' in edit.text
        rebuilt = _part_sketch(edit.text)
        live = [
            expr for expr in rebuilt.constraints if expr.kind == 'arc_length']
        assert len(live) == 1
        assert live[0].is_reference is True

    def test_value_readonly_calls_setReadOnly_and_keeps_the_notice(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        class _Box:
            def __init__(self):
                self.readonly = None
                self.tip = None

            def setStyleSheet(self, _text):
                return None

            def setReadOnly(self, flag):
                self.readonly = bool(flag)

            def setToolTip(self, text):
                self.tip = text

        class _Host:
            def __init__(self, box):
                self._dimension_value = box
                self._dimension_lock = None

        session = _place_arc_length(_session(), _arc(math.pi / 2))
        assert session.value_readonly is True
        assert session.notice == MSG_ARC_LENGTH_MEASURED
        assert value_box_tooltip(session) == MSG_ARC_LENGTH_MEASURED
        box = _Box()
        KenformaMainWindow._show_dimension_field(_Host(box), session)
        assert box.readonly is True
        assert box.tip == MSG_ARC_LENGTH_MEASURED

        radius = _session()
        radius.start([_arc(math.pi / 2)])
        radius.press(HoverChoice(), (0.01, 0.01))
        assert radius.intent.variant == 'radius'
        assert radius.value_readonly is False
        KenformaMainWindow._show_dimension_field(_Host(box), radius)
        assert box.readonly is False

    def test_readonly_widget_routes_tab_backtab_and_escape(self):
        """Live focused QLineEdit: Tab/Backtab/Esc through production routing."""
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_editor_qt
        require_editor_qt(allow_module_level=False)
        from PyQt6.QtCore import Qt
        from PyQt6.QtTest import QTest
        from PyQt6.QtWidgets import QApplication, QLineEdit

        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from tests._ui_window import closing, without_gl

        app = QApplication.instance() or QApplication([])
        assert app is not None
        with without_gl():
            window = KenformaMainWindow()
        window._run_now = lambda: None
        try:
            window._editor.setText(MM_SRC)
            window.resize(1100, 720)
            window.show()
            QApplication.processEvents()
            window._viewport.set_sketch_plane(place_on_standard('xy'))
            assert window._start_smart_dimension() is True
            session = _place_arc_length(
                window._smart_session, _arc(math.pi / 2))
            window._smart_session = session
            window._viewport._smart_session = session
            window._dimension_anchor = (220, 160)
            window._sync_dimension_box()
            QApplication.processEvents()

            box = window._dimension_value
            assert isinstance(box, QLineEdit)
            assert box.objectName() == 'smart-dimension-value'
            assert box.isVisible()
            box.setFocus()
            QApplication.processEvents()
            assert QApplication.focusWidget() is box
            assert box.isReadOnly() is True
            assert session.state == VALUE
            assert session.intent.variant == 'arc_length'
            measured = display_prefill(QUARTER, angle=False)
            radius_text = display_prefill(10.0, angle=False)
            assert box.text() == measured
            assert box.toolTip() == MSG_ARC_LENGTH_MEASURED
            assert session.notice == MSG_ARC_LENGTH_MEASURED

            applied = []
            real_apply = window._apply_dimension_source

            def _spy_apply(edit):
                applied.append(edit)
                return real_apply(edit)

            window._apply_dimension_source = _spy_apply
            tabs = []
            real_tab = window._smart_dimension_tab

            def _spy_tab(forward=True):
                tabs.append(bool(forward))
                return real_tab(forward=forward)

            window._smart_dimension_tab = _spy_tab

            def _fingerprint():
                editor = window._editor
                return (
                    editor.text(),
                    editor.isUndoAvailable(),
                    editor.isRedoAvailable(),
                    editor.isModified(),
                    session.source,
                )

            # Focused read-only box: Tab stays with the field (Lead T3 /
            # test_tab_stays_with_the_dimension_value_box). Variant cycling
            # is the viewport-owned Tab path; keep the same QLineEdit.
            QTest.keyClick(box, Qt.Key.Key_Tab)
            QApplication.processEvents()
            assert window._dimension_value is box
            assert QApplication.focusWidget() is box
            assert session.intent.variant == 'arc_length'
            assert box.isReadOnly() is True
            assert box.toolTip() == MSG_ARC_LENGTH_MEASURED
            assert box.text() == measured
            assert tabs == []

            viewport = window._viewport
            gl = getattr(viewport, '_gl_widget', None)
            target = viewport if gl is None else gl
            target.setFocus()
            QApplication.processEvents()
            held = QApplication.focusWidget()
            assert held is target
            assert box.isReadOnly() is True
            QTest.keyClick(target, Qt.Key.Key_Tab)
            QApplication.processEvents()
            assert tabs == [True]
            assert window._dimension_value is box
            assert session.intent.variant == 'radius'
            assert box.isReadOnly() is False
            assert box.text() == radius_text
            assert box.toolTip() == ''
            assert session.value_readonly is False

            QTest.keyClick(target, Qt.Key.Key_Backtab)
            QApplication.processEvents()
            assert tabs == [True, False]
            assert window._dimension_value is box
            assert session.intent.variant == 'arc_length'
            assert box.isReadOnly() is True
            assert box.text() == measured
            assert box.toolTip() == MSG_ARC_LENGTH_MEASURED
            assert session.notice == MSG_ARC_LENGTH_MEASURED

            box.setFocus()
            QApplication.processEvents()
            assert QApplication.focusWidget() is box
            assert box.isReadOnly() is True
            before = _fingerprint()
            QTest.keyClick(box, Qt.Key.Key_Escape)
            QApplication.processEvents()
            assert session.state == IDLE
            assert applied == []
            assert _fingerprint() == before
            assert window._editor.text() == MM_SRC
            assert session.source == MM_SRC
            assert window._statusbar._msg_label.text() == (
                'Cancelled the dimension. Nothing was written.')
            assert window._dimension_value is box
        finally:
            closing(window, destroy=True)


class TestCommitUndoRebuild:
    def test_one_commit_is_one_undo_and_esc_is_byte_identical(self):
        original = MM_SRC
        session = _place_arc_length(_session(original), _arc(math.pi / 2))
        assert session.escape() == 'idle'
        assert session.source == original
        session = _place_arc_length(_session(original), _arc(math.pi / 2))
        edit = session.commit()
        assert not isinstance(edit, Refusal)
        assert edit.base == original
        assert edit.edits
        assert edit.text == _apply(original, edit.edits)
        assert ast.parse(edit.text)

    def test_rebuild_keeps_dof_and_updates_the_measured_annotation(self):
        sk, _arc_ent = _mm_sketch()
        dof_before = sk.degrees_of_freedom()
        session = _place_arc_length(_session(sketch=sk), _arc(math.pi / 2))
        edit = session.commit()
        rebuilt = _part_sketch(edit.text)
        assert rebuilt.degrees_of_freedom() == dof_before
        boxes = dimension_boxes(rebuilt)
        assert len(boxes) == 1
        assert boxes[0].kind == 'arc_length'
        assert boxes[0].reference is True
        assert boxes[0].length_mm == pytest.approx(QUARTER)
        assert dimension_caption(boxes[0]) == QUARTER_LABEL_MM
        live = [expr for expr in rebuilt.constraints if expr.kind == 'arc_length']
        assert len(live) == 1
        assert live[0].is_reference is True
        rebuilt._arcs['A1']._radius_si = 0.02
        rebuilt._arcs['A1']._sweep_rad = math.pi / 2
        updated = dimension_boxes(rebuilt)
        assert updated[0].length_mm == pytest.approx(10.0 * math.pi)
        rebuilt._arcs['A1']._radius_si = 0.01
        rebuilt._arcs['A1']._sweep_rad = 3.0 * math.pi / 2
        major = dimension_boxes(rebuilt)
        assert major[0].length_mm == pytest.approx(THREE_QUARTER)
        assert dimension_caption(major[0]) == THREE_QUARTER_LABEL_MM

    def test_negative_and_major_sweeps_commit_the_abs_length(self):
        neg = _place_arc_length(_session(NEG_SRC), _arc(-math.pi / 2))
        neg_edit = neg.commit()
        assert '15.71 * mm' in neg_edit.text
        assert 'reference=True' in neg_edit.text
        major = _place_arc_length(
            _session(MAJOR_SRC), _arc(3.0 * math.pi / 2))
        major_edit = major.commit()
        assert '47.12 * mm' in major_edit.text
        rebuilt = _part_sketch(major_edit.text)
        box = dimension_boxes(rebuilt)[0]
        assert box.length_mm == pytest.approx(THREE_QUARTER)

    def test_inch_and_meter_alias_units(self):
        inch_session = _place_arc_length(
            _session(INCH_SRC), _arc(math.pi / 2))
        assert inch_session.preview_state().label == QUARTER_LABEL_INCH
        inch_edit = inch_session.commit()
        assert '0.62 * inch' in inch_edit.text
        assert 'reference=True' in inch_edit.text
        alias = _place_arc_length(
            _session(METER_ALIAS_SRC), _arc(math.pi / 2))
        alias_edit = alias.commit()
        assert 'reference=True' in alias_edit.text
        assert ' * m)' in alias_edit.text or ' * m\n' in alias_edit.text
        assert 'sk.arc_length(A1, reference=True)' in alias_edit.text


class TestReentryMoveDeleteSerialization:
    def test_reenter_move_delete_and_kernel_params(self):
        session = _place_arc_length(_session(), _arc(math.pi / 2))
        edit = session.commit()
        placed = _session(edit.text)
        assert placed.begin_edit(0) is None
        assert placed.notice == MSG_ARC_LENGTH_EDIT
        assert placed.source == edit.text
        from kenforma.units import mm as mm_unit
        moved = placed.move_label((4.0 * mm_unit, 6.0 * mm_unit))
        assert not isinstance(moved, Refusal)
        assert 'at=(4.0 * mm, 6.0 * mm)' in moved.text
        assert 'reference=True' in moved.text
        deleted = _session(moved.text).delete_dimension(0)
        assert not isinstance(deleted, Refusal)
        assert 'sk.arc_length' not in deleted.text
        assert deleted.base == moved.text
        assert deleted.text == _apply(moved.text, deleted.edits)

        rebuilt = _part_sketch(moved.text)
        ui_expr = next(
            expr for expr in rebuilt.constraints if expr.kind == 'arc_length')
        hand = '''\
from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, mm

sk = Sketch(
    plane=SketchPlane.XY,
    units=UnitSystem('mm', 'degree'),
    registry=ColorRegistry(),
)
o = sk.point(0.0 * mm, 0.0 * mm, name='O')
arc = sk.arc(o, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
sk.constrain(sk.arc_length(arc, reference=True, at=(4.0 * mm, 6.0 * mm)) == 15.71 * mm)
'''
        kernel_sk = execute_kenforma_source(hand)['sk']
        kernel_expr = kernel_sk.constraints[0]
        assert ui_expr.kind == kernel_expr.kind == 'arc_length'
        assert ui_expr.is_reference is kernel_expr.is_reference is True
        assert sorted(ui_expr.params) == sorted(kernel_expr.params)
        assert ui_expr.params.get('reference') is True
        assert kernel_expr.params.get('reference') is True
        assert rebuilt.to_dict()['n_constraints'] == kernel_sk.to_dict()[
            'n_constraints']
        from kenforma.part import PART_READER_VERSION
        assert isinstance(PART_READER_VERSION, int)

    def test_live_dimensions_see_the_existing_kind(self):
        sk, arc = _mm_sketch()
        sk.constrain(sk.arc_length(arc, reference=True) == QUARTER * mm)
        found = live_dimensions(sk)
        assert [expr.kind for expr in found] == ['arc_length']
        boxes = dimension_boxes(sk)
        assert boxes[0].kind == 'arc_length'
        assert boxes[0].reference is True
        source = MM_SRC.replace(
            '    return sk',
            '    sk.constrain(sk.arc_length(A1, reference=True) == 15.71 * mm)\n'
            '    return sk',
        )
        entries = dimension_entries(source, _xy())
        assert [entry.kind for entry in entries] == ['arc_length']
        at_edit = set_at_keyword(
            source, (1.0 * mm, 2.0 * mm), 'mm', placed=_xy())
        assert not isinstance(at_edit, Refusal)
        assert 'at=(1.0 * mm, 2.0 * mm)' in at_edit.text


class TestOldKindsStayGreen:
    def test_radius_distance_angle_and_deliberate_reference(self):
        from kenforma.ui.sketch_constraint import OverlayPoint
        from kenforma.ui.sketch_dimension_infer import MSG_DELIBERATE_REFERENCE
        from kenforma.ui.sketch_smart_dimension import OverlayAxis

        radius = infer([_circle()])
        assert radius.factory == 'radius'
        assert radius.prefix == 'R'
        line = _line()
        assert infer([line]).factory == 'length'
        a = OverlayPoint('A', (0.0, 0.0))
        b = OverlayPoint('B', (0.05, 0.0))
        assert infer([a, b]).factory == 'distance'
        vertical = OverlayLine('V', 'A', 'C', (0.0, 0.0), (0.0, 0.05))
        angle = infer([line, vertical])
        assert angle.factory == 'angle'
        assert infer([vertical, OverlayAxis('X')]).factory == 'angle'
        session = _session()
        session.start([line])
        session.press(HoverChoice())
        assert session.alt_r() is True
        assert session.notice == MSG_DELIBERATE_REFERENCE
        assert session.source == MM_SRC


def _front_project(u, v):
    """Qt Y-down sketch view: screen y is reversed from sketch y."""
    return (u * 1000.0, -v * 1000.0)


def _mirrored_project(u, v):
    """Sketch plane seen from behind: screen y sign reversed vs front."""
    return (u * 1000.0, v * 1000.0)


def _screen_arc(sweep_deg, radius_mm=10.0, *, flip_y=False):
    """Front (Qt Y-down) or mirrored screen points for a sweep from +X."""
    from kenforma.ui.dimension_drag import DimensionBox

    rad = math.radians(sweep_deg)
    y_sign = 1.0 if flip_y else -1.0
    origin = (0.0, 0.0)
    start = (radius_mm, 0.0)
    end = (
        radius_mm * math.cos(rad),
        y_sign * radius_mm * math.sin(rad),
    )
    mid = (
        radius_mm * math.cos(rad / 2.0),
        y_sign * radius_mm * math.sin(rad / 2.0),
    )
    box = DimensionBox(
        index=0,
        label='A1',
        a=start,
        b=end,
        text_pos=start,
        length_mm=abs(radius_mm * rad),
        drawn_mm=math.hypot(end[0] - start[0], end[1] - start[1]),
        kind='arc_length',
        arc_centre=origin,
        reference=True,
        sweep_deg=sweep_deg,
    )
    return box, origin, start, end, mid


def _half_turn_box(sweep_deg):
    sk, arc = _mm_sketch(sweep_deg)
    sk.constrain(
        sk.arc_length(arc, reference=True) == abs(sweep_deg) * math.pi
        / 180.0 * 10.0 * mm)
    box = dimension_boxes(sk)[0]
    assert box.kind == 'arc_length'
    assert box.sweep_deg == pytest.approx(sweep_deg)
    return box


def _record_arc_sweeps(monkeypatch, box, project):
    import kenforma.ui.sketch_dimension_paint as paint_mod
    from kenforma.ui.sketch_dimension_paint import paint_committed_dimension

    recorded = []
    real_stroke = paint_mod._stroke_arc_path

    def _capture(painter, rect, start_deg, sweep):
        recorded.append(sweep)
        return real_stroke(painter, rect, start_deg, sweep)

    monkeypatch.setattr(paint_mod, '_stroke_arc_path', _capture)
    paint_committed_dimension(_Paint(), box, project)
    return recorded


def _pin_half_turn(monkeypatch, box, project, expected):
    from kenforma.ui.sketch_dimension_paint import (
        _authored_arc_mid_mm, _measured_arc_sweep_deg, _mm_screen,
        project_committed_dimension,
    )

    origin = _mm_screen(project, box.arc_centre)
    start = _mm_screen(project, box.a)
    end = _mm_screen(project, box.b)
    mid = _mm_screen(project, _authored_arc_mid_mm(box))
    _a0, painted = _measured_arc_sweep_deg(box, origin, start, end, mid)
    assert painted == pytest.approx(expected)
    projected = project_committed_dimension(box, project)
    assert projected is not None
    assert projected.arc is not None
    assert projected.arc[3] == pytest.approx(expected)
    recorded = _record_arc_sweeps(monkeypatch, box, project)
    furniture = [sweep for sweep in recorded if abs(sweep) > 130.0]
    assert furniture
    assert furniture == pytest.approx([expected] * len(furniture))


class TestMeasuredSweep:
    def test_painted_sweep_matches_geometry_sweep(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.sketch_dimension_paint import _measured_arc_sweep_deg

        for sweep_deg in (0.5, 179.9, 180.0, -180.0, 270.0, -90.0):
            box, origin, start, end, mid = _screen_arc(sweep_deg)
            _a0, painted = _measured_arc_sweep_deg(
                box, origin, start, end, mid)
            assert painted == pytest.approx(sweep_deg)

    def test_half_turn_paint_and_projection_keep_drawn_sign(
            self, monkeypatch):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)

        for sweep_deg in (180.0, -180.0):
            _pin_half_turn(
                monkeypatch, _half_turn_box(sweep_deg), _front_project,
                sweep_deg)

    def test_mirrored_half_turn_paint_and_projection_flip_sign(
            self, monkeypatch):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.sketch_dimension_paint import _measured_arc_sweep_deg

        for sweep_deg in (180.0, -180.0):
            box, origin, start, end, mid = _screen_arc(
                sweep_deg, flip_y=True)
            _a0, painted = _measured_arc_sweep_deg(
                box, origin, start, end, mid)
            assert painted == pytest.approx(-sweep_deg)
            _pin_half_turn(
                monkeypatch, _half_turn_box(sweep_deg), _mirrored_project,
                -sweep_deg)

    def test_no_centre_zero_sweep_is_not_painted(self, monkeypatch):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.dimension_drag import DimensionBox
        from kenforma.ui.sketch_dimension_paint import (
            _measured_arc_sweep_deg, project_committed_dimension,
        )

        origin = (0.0, 0.0)
        start = (10.0, 0.0)
        missing = DimensionBox(
            index=0,
            label='A1',
            a=start,
            b=start,
            text_pos=start,
            length_mm=10.0,
            drawn_mm=0.0,
            kind='arc_length',
            arc_centre=None,
            reference=True,
        )
        _a0, painted = _measured_arc_sweep_deg(
            missing, origin, start, start)
        assert painted == 0.0

        collapsed = DimensionBox(
            index=0,
            label='A1',
            a=origin,
            b=origin,
            text_pos=origin,
            length_mm=10.0,
            drawn_mm=0.0,
            kind='arc_length',
            arc_centre=origin,
            reference=True,
        )
        def _project(u, v):
            return (u * 1000.0, v * 1000.0)

        projected = project_committed_dimension(collapsed, _project)
        assert projected is not None
        assert projected.arc is None
        recorded = _record_arc_sweeps(monkeypatch, collapsed, _project)
        assert recorded, 'caption arc mark must stroke'
        assert all(abs(sweep - 120.0) <= 1e-9 for sweep in recorded)


class TestOffscreenPaint:
    def test_preview_and_committed_furniture_name_reference_arc_length(self):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from tests._qt import require_qt
        require_qt(allow_module_level=False)
        from kenforma.ui.sketch_dimension import (
            REFERENCE_RGBA, committed_ink_rgba, preview_ink_rgba,
        )
        from kenforma.ui.sketch_dimension_paint import (
            paint_committed_dimension, paint_dimension_preview,
            project_committed_dimension,
        )

        session = _place_arc_length(_session(), _arc(math.pi / 2))
        preview = session.preview_state()
        assert preview.label == QUARTER_LABEL_MM
        assert preview.reference is True
        assert preview.intent.badge == '⌒'
        rec = _Paint()
        paint_dimension_preview(
            rec, preview, lambda u, v: (u * 4000.0, v * 4000.0),
            pointer_px=(40, 40))
        assert any('15.71' in text for text in rec.texts)
        assert any(text == '(' for text in rec.texts)
        assert not any('(' in text and '15.71' in text for text in rec.texts)
        paren_x = [x for x, _y, text in rec.text_xy if text == '('][-1]
        value_x = [x for x, _y, text in rec.text_xy if '15.71' in text][-1]
        assert paren_x < value_x
        assert rec.lines >= 1
        assert rec.arcs >= 1
        assert preview_ink_rgba(preview) in rec.colors

        sk, arc = _mm_sketch()
        sk.constrain(sk.arc_length(arc, reference=True) == QUARTER * mm)
        box = dimension_boxes(sk)[0]
        assert dimension_caption(box) == QUARTER_LABEL_MM
        assert committed_ink_rgba(box) == REFERENCE_RGBA
        projected = project_committed_dimension(
            box, lambda u, v: (u * 1000.0, v * 1000.0))
        assert projected is not None
        assert projected.caption == QUARTER_LABEL_MM
        assert projected.kind == 'arc_length'
        assert projected.arc is not None
        rec = _Paint()
        paint_committed_dimension(
            rec, box, lambda u, v: (u * 1000.0, v * 1000.0))
        assert any('15.71' in text for text in rec.texts)
        assert any(text == '(' for text in rec.texts)
        assert not any('(' in text and '15.71' in text for text in rec.texts)
        paren_x = [x for x, _y, text in rec.text_xy if text == '('][-1]
        value_x = [x for x, _y, text in rec.text_xy if '15.71' in text][-1]
        assert paren_x < value_x
        assert rec.arcs >= 1
        assert REFERENCE_RGBA in rec.colors

        from tests.test_ui_sketch_dimension_contrast import (
            PALETTE_A, _paint_dim_image,
        )
        warm, _ = _paint_dim_image(PALETTE_A, halo=True)
        assert warm.width() > 0
        image, _plate = _paint_dim_image(PALETTE_A, halo=True, box=box)
        ink = 0
        for y in range(0, image.height(), 2):
            for x in range(0, image.width(), 2):
                color = image.pixelColor(x, y)
                if color.red() + color.green() + color.blue() > 80:
                    if color.red() != 0x13 or color.green() != 0x23:
                        ink += 1
        assert ink > 10


class _Paint:
    def __init__(self):
        self.texts = []
        self.text_xy = []
        self.colors = []
        self.lines = 0
        self.arcs = 0
        self._color = None

    def save(self):
        return None

    def restore(self):
        return None

    def setPen(self, pen):
        color = getattr(pen, 'color', lambda: None)()
        if color is None:
            return
        self._color = (
            color.red(), color.green(), color.blue(), color.alpha())
        self.colors.append(self._color)

    def setBrush(self, *args):
        return None

    def setFont(self, *args):
        return None

    def font(self):
        from PyQt6.QtGui import QFont
        return QFont()

    def fontMetrics(self):
        class _Metrics:
            def horizontalAdvance(self, text):
                return max(len(str(text)), 0) * 6
        return _Metrics()

    def setRenderHint(self, *args):
        return None

    def drawLine(self, *args):
        self.lines += 1

    def drawLines(self, *args):
        self.lines += 1

    def drawPolygon(self, *args):
        return None

    def drawArc(self, *args):
        self.arcs += 1

    def drawEllipse(self, *args):
        return None

    def drawRect(self, *args):
        return None

    def drawRoundedRect(self, *args):
        return None

    def drawText(self, *args):
        self.texts.append(str(args[-1]))
        if len(args) >= 3:
            self.text_xy.append((int(args[0]), int(args[1]), str(args[-1])))

    def drawStaticText(self, x, y, text):
        raw = text.text() if hasattr(text, 'text') else text
        self.texts.append(str(raw))

    def drawPath(self, *args):
        self.arcs += 1

    def fillPath(self, *args):
        return None

    def strokePath(self, *args):
        return None
