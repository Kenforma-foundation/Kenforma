"""
tests/test_ui_product_modelled_thread.py
=======================================
Ctrl+K Modelled Thread… — discovery, emit, validation, and dialog.

Qt-free emit and preflight pin the Decision 5 literals. Qt tests drive
the form offscreen. Screenshots are ``widget.grab()`` under
``/tmp/batch-l8-modelled-thread-*.png``. UXC reviews wording in
futuristic_blue and ubuntu_purple; this file does not author a verdict.
The cylinder face on the Ø6 circular extrude is ``Boss.lateral``
(not ``Boss.side_0``). Start/end are the cap-face circular edges
(``Boss.bottom.edge_0`` / ``Boss.top.edge_0``), not a wall ``edge_3``.
"""

from __future__ import annotations

import ast
import math
import os
import sys
from types import SimpleNamespace

import pytest

from kenforma.geometry.face_frame import named_face_frame
from kenforma.part.thread import DIAMETER_MISMATCH, iso_68_1_minor_si
from kenforma.runner import KenformaRunner
from kenforma.thread import thread_spec
from kenforma.ui.picking import Refusal
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_extrude_conditions import document_length_unit
from kenforma.ui.product_modelled_thread import (
    DEFAULT_METHOD,
    DISCLOSURE,
    KEY_MODELLED_THREAD,
    METHODS,
    SEED_SPECS,
    UNCHANGED,
    ThreadDraft,
    apply_thread,
    apply_thread_to_window,
    bad_length_message,
    bad_offset_message,
    circular_end_selectors,
    cylinder_is_internal,
    decimal_comma_message,
    default_thread_length,
    emitted_feature_name,
    format_thread_call,
    length_unit_label,
    list_cylinder_faces,
    modelled_thread_command_enabled,
    modelled_thread_disabled_reason,
    nearest_seed_spec,
    source_number,
    span_exceeded_message,
    unknown_spec_message,
)
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_modelled_thread_dialog'
SHOT_PREFIX = '/tmp/batch-l8-modelled-thread'

OD6_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='shaft',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * mm, 0 * mm)
    sk.circle(c, radius=3.0 * mm)
    return sk

part.extrude(outline, depth=20.0 * mm, name='Boss')
"""

BOX_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ])
    return sk

part.extrude(outline, depth=10 * mm, name='Boss')
"""

INCH_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

part = Part(
    name='shaft',
    units=UnitSystem(length=inch, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * inch, 0 * inch)
    sk.circle(c, radius=0.11811 * inch)
    return sk

part.extrude(outline, depth=0.787401 * inch, name='Boss')
"""

METER_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter

part = Part(
    name='shaft',
    units=UnitSystem(length=meter, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * meter, 0 * meter)
    sk.circle(c, radius=0.003 * meter)
    return sk

part.extrude(outline, depth=0.02 * meter, name='Boss')
"""

CM_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, cm

part = Part(
    name='shaft',
    units=UnitSystem(length=cm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * cm, 0 * cm)
    sk.circle(c, radius=0.3 * cm)
    return sk

part.extrude(outline, depth=2.0 * cm, name='Boss')
"""

HOLE_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='plate',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='plate')
def plate(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (40 * mm, 0 * mm),
        (40 * mm, 40 * mm), (0 * mm, 40 * mm),
    ])
    return sk

part.extrude(plate, depth=10.0 * mm, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'), name='hole')
def hole(sk):
    c = sk.point(20 * mm, 20 * mm)
    sk.circle(c, radius=2.5 * mm)  # re-pinned for ISO tap drill D-P
    return sk

part.cut_extrude(hole, depth=10.0 * mm, name='Cut')
"""

METER_AS_M_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter as m

part = Part(
    name='shaft',
    units=UnitSystem(length=m, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * m, 0 * m)
    sk.circle(c, radius=0.003 * m)
    return sk

part.extrude(outline, depth=0.02 * m, name='Boss')
"""

MM_AS_L_SOURCE = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm as L

part = Part(
    name='shaft',
    units=UnitSystem(length=L, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    c = sk.point(0 * L, 0 * L)
    sk.circle(c, radius=3.0 * L)
    return sk

part.extrude(outline, depth=20.0 * L, name='Boss')
"""

EXTRUDE_CALL = (
    "part.thread('Boss.top.edge_0', spec='M6x1', length=10 * mm, "
    "method='extrude')"
)
CUT_NAMED_CALL = (
    "part.thread('Boss.top.edge_0', spec='M6x1', length=10 * mm, "
    "method='cut', offset=2 * mm, name='T1')"
)
FULLWIDTH_TEN_FIVE = '\uff11\uff10.\uff15'
FULLWIDTH_TEN_ASCII_FIVE = '\uff11\uff10.5'
ARABIC_TEN_FIVE = '\u0661\u0660.\u0665'
COMPAT_LENGTH_REFUSALS = (
    '\u00b2',
    '\u2082',
    '\u2461',
    '\u2488',
    '3.14\u00b2',
    '\u207a5',
    '10\u00b2',
)


def _iso_minor_radius_mm(major_mm=6.0, pitch_mm=1.0):
    return iso_68_1_minor_si(major_mm * 1e-3, pitch_mm * 1e-3) * 500.0


def _minor_source() -> str:
    radius = _iso_minor_radius_mm()
    return OD6_SOURCE.replace('radius=3.0 * mm', f'radius={radius} * mm')


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _close(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        pass
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _snapshot_app(app):
    from PyQt6.QtGui import QPalette
    from kenforma.ui.theme import current_theme
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _restore_app(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import current_theme
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme().name == theme.name


def _focus_name(widget) -> str:
    if widget is None:
        return ''
    name = widget.objectName()
    if name:
        return name
    parent = widget.parentWidget()
    if parent is not None and parent.objectName():
        return parent.objectName()
    return ''


def _draft(**kwargs) -> ThreadDraft:
    values = dict(
        selector='Boss.top.edge_0',
        spec='M6x1',
        length=10,
        method='extrude',
        offset=0,
        name='',
        length_unit='mm',
    )
    values.update(kwargs)
    return ThreadDraft(**values)


class ThreadHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = OD6_SOURCE):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._last_source_replace_error = None
        self.lookups: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            go_to_line=lambda _line: None,
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = None
        self._dirty = False
        self._title_hits = 0

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        self._part = _run(self._source)
        self._last_part = self._part
        original = self._last_part.get_feature
        lookups = self.lookups

        def spy(name):
            lookups.append(name)
            return original(name)

        self._last_part.get_feature = spy

    def _feature_source_undo(self):
        return self.stack

    def _update_title(self):
        self._title_hits += 1

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


class TestDiscovery:
    def test_provider_is_discovered_once_and_bind_is_lazy(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        first = discover_product_commands(force=True)
        rows = [cmd for cmd in first if cmd.spec.key == KEY_MODELLED_THREAD]
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == 'Modelled Thread…'
        assert cmd.origin.endswith('.cmd_10_modelled_thread')
        assert cmd.spec.contexts == frozenset(('part',))
        trigger = cmd.bind(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules
        keys = [row.spec.key for row in discover_product_commands(force=True)]
        assert keys.count(KEY_MODELLED_THREAD) == 1


class TestPins:
    def test_seed_specs_methods_and_user_facing_literals(self):
        assert SEED_SPECS == (
            'M3x0.5', 'M4x0.7', 'M5x0.8', 'M6x1', 'M8x1.25', 'M10x1.5',
            '1/4-20', '5/16-18', '3/8-16',
        )
        assert METHODS == ('cut', 'extrude')
        assert unknown_spec_message('M99x9') == (
            'Unknown thread spec M99x9. Try M6x1 or 1/4-20.')
        assert bad_length_message('mm') == (
            'Length must be a positive number in mm.')
        assert bad_length_message('in') == (
            'Length must be a positive number in inch.')
        assert bad_offset_message('m') == (
            'Offset must be 0 or a positive number in meter.')
        assert decimal_comma_message('2,5') == (
            'Use a point for decimals: 2.5, not 2,5.')
        assert span_exceeded_message(30, 20, 'mm') == (
            'Length plus offset must fit the cylinder (30 mm > 20 mm).')
        assert span_exceeded_message(1.2, 0.787, 'in') == (
            'Length plus offset must fit the cylinder (1.2 inch > 0.787 inch).')
        assert length_unit_label('in') == 'inch'
        assert length_unit_label('m') == 'meter'
        assert default_thread_length('mm') == 10.0
        assert default_thread_length('in') == 0.4
        assert default_thread_length('cm') == 1.0
        assert DEFAULT_METHOD == 'cut'
        assert UNCHANGED == 'The modelled thread was not written.'
        assert DISCLOSURE == (
            'Modelled: cuts or adds a real helical V-thread. Right-hand only, '
            'no runout. The viewport shows the body after the run; no helix preview.'
        )


class TestEmit:
    def test_extrude_omits_zero_offset(self):
        assert format_thread_call(
            'part', 'Boss.top.edge_0', 'M6x1', 10, 'extrude',
        ) == EXTRUDE_CALL
        host = ThreadHost(_minor_source())
        edit = apply_thread(host._source, _draft(), part=host._last_part)
        assert not isinstance(edit, Refusal), edit
        assert EXTRUDE_CALL in edit.text
        lines = [line.strip() for line in edit.text.splitlines() if line.strip()]
        assert lines[-1] == EXTRUDE_CALL

    def test_cut_offset_named(self):
        assert format_thread_call(
            'part', 'Boss.top.edge_0', 'M6x1', 10, 'cut',
            offset=2, name='T1',
        ) == CUT_NAMED_CALL
        host = ThreadHost()
        edit = apply_thread(
            host._source,
            _draft(method='cut', offset=2, name='T1'),
            part=host._last_part,
        )
        assert not isinstance(edit, Refusal), edit
        assert CUT_NAMED_CALL in edit.text
        assert 'offset=0 * mm' not in edit.text

    def test_format_emits_inch_not_in(self):
        call = format_thread_call(
            'part', 'Boss.top.edge_0', 'M6x1', 0.4, 'cut', unit='inch')
        assert call == (
            "part.thread('Boss.top.edge_0', spec='M6x1', length=0.4 * inch, "
            "method='cut')"
        )
        aliased = format_thread_call(
            'part', 'Boss.top.edge_0', 'M6x1', 0.01, 'cut', unit='m')
        assert aliased == (
            "part.thread('Boss.top.edge_0', spec='M6x1', length=0.01 * m, "
            "method='cut')"
        )


class TestCircularEnds:
    def test_resolved_from_geometry_not_fixed_seam(self):
        part = _run(OD6_SOURCE)
        ends = circular_end_selectors(part, 'Boss.lateral')
        assert ends == ('Boss.bottom.edge_0', 'Boss.top.edge_0')
        assert ends[0] != ends[1]
        assert not any(ident.endswith('.edge_1') for ident in ends)
        assert not any('lateral.edge_3' in ident for ident in ends)

    def test_method_and_start_end_data_pinned(self):
        part = _run(OD6_SOURCE)
        ends = circular_end_selectors(part, 'Boss.lateral')
        host = ThreadHost()
        for selector in ends:
            for method in METHODS:
                if method == 'extrude':
                    continue
                edit = apply_thread(
                    host._source,
                    _draft(selector=selector, method=method),
                    part=host._last_part,
                )
                assert not isinstance(edit, Refusal), (selector, method, edit)
                assert f"method='{method}'" in edit.text
                assert f"{selector!r}" in edit.text


class TestValidation:
    def test_unknown_spec_and_length_and_offset_literals(self):
        host = ThreadHost()
        before = host._source
        cases = [
            (_draft(spec='M99x9', method='cut'),
             'Unknown thread spec M99x9. Try M6x1 or 1/4-20.'),
            (_draft(length='0', method='cut'),
             'Length must be a positive number in mm.'),
            (_draft(length='-1', method='cut'),
             'Length must be a positive number in mm.'),
            (_draft(length='nan', method='cut'),
             'Length must be a positive number in mm.'),
            (_draft(length='abc', method='cut'),
             'Length must be a positive number in mm.'),
            (_draft(offset='-1', method='cut'),
             'Offset must be 0 or a positive number in mm.'),
            (_draft(offset='nan', method='cut'),
             'Offset must be 0 or a positive number in mm.'),
            (_draft(length='2,5', method='cut'),
             'Use a point for decimals: 2.5, not 2,5.'),
        ]
        for draft, message in cases:
            edit = apply_thread(before, draft, part=host._last_part)
            assert isinstance(edit, Refusal), draft
            assert edit.message == message
            assert edit.fix == 'The modelled thread was not written.'
            result = apply_thread_to_window(host, draft)
            assert isinstance(result, Refusal)
            assert result.message == message
            assert host._source == before
            assert host.writes == []
            assert host.rebuilds == 0
            assert host.stack.peek_undo() is None

    def test_duplicate_name_refuses_before_write(self):
        host = ThreadHost()
        before = host._source
        draft = _draft(method='cut', name='Boss')
        message = "A feature named 'Boss' already exists in this part."
        edit = apply_thread(before, draft, part=host._last_part)
        assert isinstance(edit, Refusal)
        assert edit.message == message
        result = apply_thread_to_window(host, draft)
        assert isinstance(result, Refusal)
        assert result.message == message
        assert host._source == before
        assert host.writes == []
        assert host.rebuilds == 0

    def test_span_exceeded_is_user_facing_document_units(self):
        host = ThreadHost()
        before = host._source
        message = 'Length plus offset must fit the cylinder (30 mm > 20 mm).'
        assert span_exceeded_message(30, 20, 'mm') == message
        edit = apply_thread(
            before, _draft(method='cut', length=30), part=host._last_part)
        assert isinstance(edit, Refusal)
        assert edit.message == message
        assert host._source == before


class TestUnicodeDigits:
    def test_fullwidth_and_arabic_indic_emit_formatted_float(self):
        host = ThreadHost()
        assert source_number(FULLWIDTH_TEN_FIVE) == '10.5'
        assert source_number(FULLWIDTH_TEN_ASCII_FIVE) == '10.5'
        assert source_number(ARABIC_TEN_FIVE) == '10.5'
        assert source_number(FULLWIDTH_TEN_FIVE) != FULLWIDTH_TEN_FIVE
        for raw in (FULLWIDTH_TEN_FIVE, FULLWIDTH_TEN_ASCII_FIVE, ARABIC_TEN_FIVE):
            edit = apply_thread(
                host._source,
                _draft(method='cut', length=raw),
                part=host._last_part,
            )
            assert not isinstance(edit, Refusal), edit
            assert 'length=10.5 * mm' in edit.text
            assert raw not in edit.text
            ast.parse(edit.text)
            compile(edit.text, '<thread-unicode>', 'exec')

    def test_compatibility_numerics_refuse_in_plain_copy(self):
        host = ThreadHost()
        before = host._source
        message = 'Length must be a positive number in mm.'
        for raw in COMPAT_LENGTH_REFUSALS:
            edit = apply_thread(
                before,
                _draft(method='cut', length=raw),
                part=host._last_part,
            )
            assert isinstance(edit, Refusal), raw
            assert edit.message == message
            assert '102' not in edit.message
            assert '102 mm' not in edit.message
            assert host._source == before
            assert host.writes == []

    def test_superscript_length_refuses_and_fullwidth_folds(self):
        host = ThreadHost()
        before = host._source
        refused = apply_thread(
            before,
            _draft(method='cut', length='10\u00b2'),
            part=host._last_part,
        )
        assert isinstance(refused, Refusal)
        assert refused.message == 'Length must be a positive number in mm.'
        assert '102' not in refused.message
        assert '102 mm' not in refused.message
        assert host._source == before

        folded = '12\uff0e5'
        with pytest.raises(ValueError):
            float(folded)
        assert source_number(folded) == '12.5'
        edit = apply_thread(
            before,
            _draft(method='cut', length=folded),
            part=host._last_part,
        )
        assert not isinstance(edit, Refusal), edit
        assert 'length=12.5 * mm' in edit.text


class TestNearestSpec:
    def test_bosses_by_major_holes_by_tap_drill(self):
        assert nearest_seed_spec(6.0, internal=False) == 'M6x1'
        assert nearest_seed_spec(8.0, internal=False) == 'M8x1.25'
        assert nearest_seed_spec(5.0, internal=True) == 'M6x1'
        assert nearest_seed_spec(6.8, internal=True) == 'M8x1.25'
        assert nearest_seed_spec(8.5, internal=True) == 'M10x1.5'
        hole = _run(HOLE_SOURCE)
        walls = [ident for ident in list_cylinder_faces(hole)
                 if cylinder_is_internal(hole, ident)]
        assert walls == ['Cut.wall'], list_cylinder_faces(hole)
        from kenforma.ui.product_modelled_thread import cylinder_diameter_mm
        assert cylinder_diameter_mm(hole, 'Cut.wall') == pytest.approx(5.0, abs=1e-6)  # re-pinned for ISO tap drill D-P
        assert nearest_seed_spec(5.0, internal=True) == 'M6x1'
        assert nearest_seed_spec(5.25, internal=True) == 'M6x1'
        ends = circular_end_selectors(hole, 'Cut.wall')
        assert len(ends) >= 1
        edit = apply_thread(
            HOLE_SOURCE,
            _draft(selector=ends[0], spec='M6x1', method='cut', length=10),
            part=hole,
        )
        assert not isinstance(edit, Refusal), (ends, edit)
        rebuilt = KenformaRunner().run_source(edit.text)
        assert rebuilt.success, list(rebuilt.errors or [])


class TestPreflight:
    def test_m10_on_od6_boss_is_diameter_mismatch(self):
        host = ThreadHost()
        before = host._source
        part = host._last_part
        cylinders = list_cylinder_faces(part)
        assert cylinders == ('Boss.lateral',)
        frame = named_face_frame(part, 'Boss.lateral')
        edge_mm = 2.0 * float(frame.radius) * 1000.0
        spec = thread_spec('M10x1.5')
        expected = DIAMETER_MISMATCH.format(
            name='Thread1',
            spec=spec.name,
            spec_mm=float(spec.major_mm),
            edge='Boss.top.edge_0',
            edge_mm=edge_mm,
        )
        draft = _draft(spec='M10x1.5', method='cut')
        edit = apply_thread(before, draft, part=part)
        assert isinstance(edit, Refusal)
        assert edit.message == expected
        result = apply_thread_to_window(host, draft)
        assert isinstance(result, Refusal)
        assert result.message == expected
        assert host._source == before
        assert host.writes == []


class TestDisabled:
    def test_assembly_and_missing_cylinder_literals(self):
        assembly = SimpleNamespace(
            _last_part=object(),
            _mate_result=SimpleNamespace(assembly=object()),
        )
        assert modelled_thread_disabled_reason(assembly) == (
            'Modelled Thread works on a part. Open a part document first.')
        assert modelled_thread_command_enabled(assembly) is False
        box = ThreadHost(BOX_SOURCE)
        assert list_cylinder_faces(box._last_part) == ()
        assert modelled_thread_disabled_reason(box) == (
            'Modelled Thread needs a cylindrical face. '
            'Run the part with a hole or boss first.')
        assert modelled_thread_command_enabled(box) is False
        host = ThreadHost()
        assert modelled_thread_disabled_reason(host) == ''
        assert modelled_thread_command_enabled(host) is True


class TestRollbackName:
    def test_auto_name_lookup_is_thread1_not_thread(self):
        host = ThreadHost()
        assert emitted_feature_name(host._last_part, _draft(name='')) == 'Thread1'
        assert emitted_feature_name(
            host._last_part, _draft(name='T1')) == 'T1'
        result = apply_thread_to_window(host, _draft(method='cut', name=''))
        assert not isinstance(result, Refusal), result
        assert "name='Thread'" not in host._source
        assert 'part.thread(' in host._source


class TestUnitDocuments:
    def test_inch_meter_cm_emitted_source_executes(self):
        cases = (
            (INCH_SOURCE, 'in', 0.4, 'inch'),
            (METER_SOURCE, 'm', 0.01, 'meter'),
            (CM_SOURCE, 'cm', 1.0, 'cm'),
        )
        for source, unit, length, token in cases:
            part = _run(source)
            assert document_length_unit(source, part) == unit
            assert length_unit_label(unit) == (
                'inch' if unit == 'in' else 'meter' if unit == 'm' else 'cm')
            edit = apply_thread(
                source,
                _draft(method='cut', length=length, length_unit=unit),
                part=part,
            )
            assert not isinstance(edit, Refusal), (unit, edit)
            assert f' * {token}' in edit.text
            if unit == 'in':
                assert ' * in' not in edit.text.replace('inch', '')
            ast.parse(edit.text)
            compile(edit.text, f'<thread-{unit}>', 'exec')
            rebuilt = KenformaRunner().run_source(edit.text)
            assert rebuilt.success, list(rebuilt.errors or [])

    def test_meter_as_m_and_mm_as_l_emit_bound_spelling(self):
        cases = (
            (METER_AS_M_SOURCE, 'm', 0.01,
             "part.thread('Boss.top.edge_0', spec='M6x1', "
             "length=0.01 * m, method='cut')"),
            (MM_AS_L_SOURCE, 'mm', 10,
             "part.thread('Boss.top.edge_0', spec='M6x1', "
             "length=10 * L, method='cut')"),
        )
        for source, unit, length, expected in cases:
            part = _run(source)
            edit = apply_thread(
                source,
                _draft(method='cut', length=length, length_unit=unit),
                part=part,
            )
            assert not isinstance(edit, Refusal), (unit, edit)
            lines = [
                line.strip() for line in edit.text.splitlines()
                if 'thread(' in line
            ]
            assert lines[-1] == expected
            compiled = compile(edit.text, f'<thread-alias-{unit}>', 'exec')
            namespace = {}
            exec(compiled, namespace)
            assert 'part' in namespace


@pytest.mark.occ
def test_emitted_extrude_builds_and_undo_restores_source():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator

    host = ThreadHost(_minor_source())
    before = host._source
    shape_before, _solids = FeatureEvaluator(host._last_part).evaluate()
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    def volume(shape) -> float:
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    vol_before = volume(shape_before)
    edit = apply_thread_to_window(host, _draft(method='extrude'))
    assert not isinstance(edit, Refusal), edit
    assert EXTRUDE_CALL in host._source
    assert host.rebuilds == 1
    shape_after, _ = FeatureEvaluator(host._last_part).evaluate()
    assert volume(shape_after) > vol_before
    taken = host.undo()
    assert taken is not None
    assert host._source == before


def _occ_volume_centroid(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    point = props.CentreOfMass()
    return props.Mass(), (point.X(), point.Y(), point.Z())


def _occ_bbox_z(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    _xmin, _ymin, zmin, _xmax, _ymax, zmax = box.Get()
    return zmin, zmax


def _removed_volume_z(before, after) -> float:
    vol_before, centre_before = _occ_volume_centroid(before)
    vol_after, centre_after = _occ_volume_centroid(after)
    removed = vol_before - vol_after
    assert removed > 0.0
    return (
        vol_before * centre_before[2] - vol_after * centre_after[2]
    ) / removed


@pytest.mark.occ
def test_both_circular_ends_cut_and_build():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator

    part = _run(OD6_SOURCE)
    ends = circular_end_selectors(part, 'Boss.lateral')
    assert ends == ('Boss.bottom.edge_0', 'Boss.top.edge_0')
    for selector in ends:
        host = ThreadHost()
        shape_before, _ = FeatureEvaluator(host._last_part).evaluate()
        zmin, zmax = _occ_bbox_z(shape_before)
        edit = apply_thread_to_window(
            host, _draft(selector=selector, method='cut'))
        assert not isinstance(edit, Refusal), (selector, edit)
        assert f"{selector!r}" in host._source
        shape_after, _ = FeatureEvaluator(host._last_part).evaluate()
        z_mid = _removed_volume_z(shape_before, shape_after)
        if selector == 'Boss.bottom.edge_0':
            assert abs(z_mid - zmin) < abs(z_mid - zmax), (selector, z_mid, zmin, zmax)
        else:
            assert selector == 'Boss.top.edge_0'
            assert abs(z_mid - zmax) < abs(z_mid - zmin), (selector, z_mid, zmin, zmax)
        host.undo()
        assert host._source == OD6_SOURCE


def test_dialog_ok_refuses_and_esc_writes_nothing(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    before = host._source
    dlg = ModelledThreadDialog(window=host)
    dlg._spec.setCurrentText('M99x9')
    dlg._method.setCurrentIndex(0)
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert dlg.last_error == 'Unknown thread spec M99x9. Try M6x1 or 1/4-20.'
    assert host._source == before
    dlg._spec.setCurrentText('M6x1')
    dlg._length.setText('0')
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert dlg.last_error == 'Length must be a positive number in mm.'
    assert dlg.focusWidget() is dlg._length or _focus_name(dlg.focusWidget()) == 'threadLength'
    dlg._length.setText('10')
    dlg._offset.setText('-1')
    assert dlg.commit() is False
    assert dlg.last_error == 'Offset must be 0 or a positive number in mm.'
    dlg._offset.setText('0')
    dlg._spec.setCurrentText('M10x1.5')
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert 'does not match the cylinder edge' in dlg.last_error
    assert host._source == before
    dlg._spec.setCurrentText('M6x1')
    dlg._length.setText('2,5')
    assert dlg.last_error == 'Use a point for decimals: 2.5, not 2,5.'
    assert dlg._ok.isEnabled() is False
    dlg._length.setText('10')
    dlg._name.setText('Boss')
    assert dlg.last_error == "A feature named 'Boss' already exists in this part."
    assert dlg._ok.isEnabled() is False
    assert dlg.commit() is False
    assert host._source == before
    dlg._name.setText('')
    dlg.show()
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source == before
    _close(dlg)


def test_dialog_rebuild_failure_is_not_success(qapp):
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    before = host._source
    host._dirty = False

    def boom():
        host.rebuilds += 1
        raise RuntimeError('kernel boom')

    host._run_now_after_edit = boom
    dlg = ModelledThreadDialog(window=host)
    dlg._method.setCurrentIndex(0)
    dlg._spec.setCurrentText('M6x1')
    dlg._length.setText('10')
    dlg._offset.setText('0')
    assert dlg.commit() is False
    assert dlg.committed is False
    assert dlg.last_error == f'{UNCHANGED} kernel boom'
    assert dlg.last_error == (
        'The modelled thread was not written. kernel boom')
    assert dlg._note.text() == dlg.last_error
    assert host._source == before
    assert host._dirty is False
    assert host.stack.can_redo is False
    _close(dlg)


def test_esc_with_valid_form_writes_nothing(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    before = host._source.encode()
    dlg = ModelledThreadDialog(window=host)
    dlg._method.setCurrentIndex(0)
    dlg._spec.setCurrentText('M6x1')
    dlg._length.setText('10')
    dlg._offset.setText('0')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.show()
    qapp.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert dlg.committed is False
    assert host._source.encode() == before
    assert host.writes == []
    _close(dlg)


def test_inch_labels_say_inch_not_in(qapp):
    from PyQt6.QtWidgets import QLabel

    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost(INCH_SOURCE)
    dlg = ModelledThreadDialog(window=host)
    assert dlg._unit_label == 'inch'
    texts = [lab.text() for lab in dlg.findChildren(QLabel)]
    assert any('Length (inch)' in text for text in texts)
    assert any('Offset (inch)' in text for text in texts)
    assert not any(text in ('Length (in)', '&Length (in)') for text in texts)
    _close(dlg)


def test_preview_caption_clears_tooth_at_12_and_14pt(qapp):
    from PyQt6.QtGui import QFont

    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    dlg = ModelledThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    preview = dlg._preview
    for pt in (12, 14):
        font = QFont(preview.font())
        font.setPointSize(pt)
        preview.setFont(font)
        preview._caption.setFont(font)
        preview._sync_min_height()
        dlg.adjustSize()
        qapp.processEvents()
        tooth = preview.tooth_rect()
        cap = preview._caption.geometry()
        assert not tooth.intersects(cap), (pt, tooth, cap)
        assert cap.top() >= tooth.bottom()
    _close(dlg)


def test_dialog_start_end_uses_resolved_circular_edges(qapp):
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    dlg = ModelledThreadDialog(window=host)
    ends = [
        dlg._end.itemData(i) for i in range(dlg._end.count())
    ]
    assert tuple(ends) == ('Boss.bottom.edge_0', 'Boss.top.edge_0')
    assert tuple(ends) == circular_end_selectors(host._last_part, 'Boss.lateral')
    assert 'edge_1' not in ''.join(str(item) for item in ends)
    assert 'lateral.edge_3' not in ''.join(str(item) for item in ends)
    assert [dlg._method.itemText(i) for i in range(dlg._method.count())] == [
        'Cut', 'Extrude',
    ]
    assert dlg._method.itemData(0) == 'cut'
    assert dlg._method.currentData() == 'cut'
    assert dlg._disclosure.text() == (
        'Modelled: cuts or adds a real helical V-thread. Right-hand only, '
        'no runout. The viewport shows the body after the run; no helix preview.'
    )
    _close(dlg)


def test_dialog_nearest_spec_on_od6_is_m6x1(qapp):
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    dlg = ModelledThreadDialog(window=host)
    assert dlg._spec.currentText() == 'M6x1'
    _close(dlg)


def test_hole_dialog_ok_enabled_and_writes(qapp):
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost(HOLE_SOURCE)
    before = host._source
    dlg = ModelledThreadDialog(window=host)
    qapp.processEvents()
    assert dlg._cylinder.currentData() == 'Cut.wall'
    assert dlg._spec.currentText() == 'M6x1'
    ends = [dlg._end.itemData(i) for i in range(dlg._end.count())]
    assert ends == list(circular_end_selectors(host._last_part, 'Cut.wall'))
    assert dlg._ok.isEnabled() is True, dlg.last_error
    assert dlg.commit() is True
    assert host._source != before
    assert 'part.thread(' in host._source
    rebuilt = KenformaRunner().run_source(host._source)
    assert rebuilt.success, list(rebuilt.errors or [])
    _close(dlg)


def test_refusal_ink_weight_600_and_ok_disabled(qapp):
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    dlg = ModelledThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._length.setText('abc')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is False
    assert 'font-weight: 600' in dlg._note.styleSheet()
    _close(dlg)


@pytest.mark.xdist_group('real_display_focus')
def test_tab_and_shift_tab_order(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog

    host = ThreadHost()
    dlg = ModelledThreadDialog(window=host)
    dlg.show()
    qapp.processEvents()
    dlg._cylinder.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    order = []
    seen = set()
    for _ in range(12):
        name = _focus_name(qapp.focusWidget())
        if name and name not in seen:
            order.append(name)
            seen.add(name)
        QTest.keyClick(dlg, Qt.Key.Key_Tab)
        qapp.processEvents()
    expected = [
        'threadCylinder', 'threadStartEnd', 'threadMethod', 'threadSpec',
        'threadLength', 'threadOffset', 'threadName', 'threadOk', 'threadCancel',
    ]
    for name in expected:
        assert name in order, (name, order)
    positions = [order.index(name) for name in expected if name in order]
    assert positions == sorted(positions), order
    dlg._length.setFocus(Qt.FocusReason.OtherFocusReason)
    qapp.processEvents()
    start = _focus_name(qapp.focusWidget())
    QTest.keyClick(dlg, Qt.Key.Key_Tab)
    qapp.processEvents()
    mid = _focus_name(qapp.focusWidget())
    assert mid != start
    QTest.keyClick(dlg, Qt.Key.Key_Backtab)
    qapp.processEvents()
    back = _focus_name(qapp.focusWidget())
    if back != start:
        QTest.keyClick(
            dlg, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        qapp.processEvents()
        back = _focus_name(qapp.focusWidget())
    assert back == start
    _close(dlg)


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


@pytest.mark.xdist_group('app_chrome')
def test_screenshots_normal_mismatch_refusal_both_palettes(qapp):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_modelled_thread_dialog import ModelledThreadDialog
    from kenforma.ui.theme import PALETTE_A, PALETTE_B, set_current_theme

    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    host = ThreadHost()
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for pal in (PALETTE_A, PALETTE_B):
            set_current_theme(pal, settings=None)
            qapp.setStyleSheet(application_stylesheet(pal))
            dlg = ModelledThreadDialog(window=host)
            dialogs.append(dlg)
            dlg.show()
            qapp.processEvents()
            dlg._method.setCurrentIndex(0)
            dlg._spec.setCurrentText('M6x1')
            dlg._length.setText('10')
            dlg._offset.setText('0')
            qapp.processEvents()
            _shot(dlg, f'normal-{pal.name}')
            dlg._spec.setCurrentText('M10x1.5')
            assert dlg.commit() is False
            qapp.processEvents()
            _shot(dlg, f'mismatch-{pal.name}')
            dlg._spec.setCurrentText('M6x1')
            dlg._length.setText('abc')
            assert dlg.commit() is False
            qapp.processEvents()
            _shot(dlg, f'refusal-{pal.name}')
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _assert_app_unchanged(qapp, sheet, palette, theme)
        _restore_app(qapp, sheet, palette, theme)


def test_cylinder_face_identifier_is_lateral_not_side_0():
    part = _run(OD6_SOURCE)
    assert list_cylinder_faces(part) == ('Boss.lateral',)
    frame = named_face_frame(part, 'Boss.lateral')
    assert frame is not None and frame.is_cylinder
    assert math.isclose(2.0 * frame.radius * 1000.0, 6.0, abs_tol=1e-6)
