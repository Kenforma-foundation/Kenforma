"""
tests.test_ui_numeric_entry_ruling
=================================
Lead ruling 2026-11-10 follow-up: Revolve/Wrap through
normalize_numeric_text, Modelled Thread echoes raw spec, unit-only
underscore property edit keeps the authored magnitude.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from kenforma.runner import KenformaRunner
from kenforma.ui._numeric_text import normalize_numeric_text
from kenforma.ui.picking import Refusal
from kenforma.ui.product_modelled_thread import (
    ThreadDraft,
    apply_thread,
    decimal_comma_message,
    unknown_spec_message,
    validate_thread_draft,
)
from kenforma.ui.product_properties import (
    apply_part_properties_source,
    validate_property_rows,
)
from kenforma.ui.product_revolve import (
    RevolveSpec,
    apply_revolve,
    validate_spec,
)
from kenforma.ui.product_extrude_conditions import list_sketches
from kenforma.ui.wrap_emit import apply_placement
from kenforma.ui.wrap_place import WrapPlacement, parse_wrap_depth


_SUPER = '10\u00b2'
_ARABIC_FOLD = '٢٫٥'
_MAPPED_SPEC = 'M6\uff3fx1'
_COMMA_HINT = 'Use a point for decimals: 2.5, not 2,5.'
_ANGLE_MSG = (
    'Revolve angle must be a number in degree, '
    'greater than 0 and at most 360°.'
)
_ANGLE2_MSG = 'Angle 2 must be a number in degree, greater than 0.'
_THIN_MSG = 'Thin thickness must be a positive number in mm.'
_WRAP_NEEDED_MM = 'Wrap needs a depth in mm.'
_WRAP_FINITE = 'Wrap needs a finite depth.'
_OFFSET_MSG = 'Offset must be 0 or a positive number in mm.'

_REVOLVE_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, degree

part = Part(
    name='revolve_pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
r0 = 10.0 * mm
r1 = 20.0 * mm
h = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline(
        [(r0, zero), (r1, zero), (r1, h), (r0, h)],
        name='ring',
    )
    return sk
"""

_THREAD_SRC = """\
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

_UNDERSCORE_SRC = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 1_000 * mm)
part.set_prop('Tilt', 45.0 * degree)
"""

_WIDTH_ROW = {
    'name': 'Width', 'kind': 'length', 'value': '1_000', 'unit': 'mm',
    'origin_name': 'Width',
}
_TILT_ROW = {
    'name': 'Tilt', 'kind': 'angle', 'value': '45.0', 'unit': 'degree',
    'origin_name': 'Tilt',
}


def _lineno(source: str, token: str) -> int:
    for option in list_sketches(source):
        if option.token == token:
            return option.lineno
    raise AssertionError(token)


def _boss_spec(**kwargs):
    fields = dict(
        kind='boss',
        sketch_token='profile',
        sketch_lineno=_lineno(_REVOLVE_SRC, 'profile'),
        axis='Z',
        angle=360.0,
        direction2=False,
        thin_on=False,
        length_unit='mm',
        angle_unit='degree',
        sketch_name='profile',
    )
    fields.update(kwargs)
    return RevolveSpec(**fields)


def _thread_draft(**kwargs) -> ThreadDraft:
    values = dict(
        selector='Boss.top.edge_0',
        spec='M6x1',
        length=10,
        method='cut',
        offset=0,
        name='',
        length_unit='mm',
    )
    values.update(kwargs)
    return ThreadDraft(**values)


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


def test_arabic_fold_is_rejected_by_float():
    with pytest.raises(ValueError):
        float(_ARABIC_FOLD)
    assert normalize_numeric_text(_ARABIC_FOLD) == '2.5'


def test_revolve_ctrl_k_refuses_underscore_and_superscript():
    part = _run(_REVOLVE_SRC)
    for raw in ('1_0', _SUPER):
        refused = apply_revolve(
            _REVOLVE_SRC, _boss_spec(angle=raw), part=part)
        assert isinstance(refused, Refusal), raw
        assert refused.message == _ANGLE_MSG
        thin = apply_revolve(
            _REVOLVE_SRC,
            _boss_spec(angle=90.0, thin_on=True, thin=raw),
            part=part,
        )
        assert isinstance(thin, Refusal), raw
        assert thin.message == _THIN_MSG
    folded = validate_spec(
        _boss_spec(angle=_ARABIC_FOLD), part=part, source=_REVOLVE_SRC)
    assert folded is None, folded
    for raw in ('1_0', '1_000', _SUPER):
        refused = apply_revolve(
            _REVOLVE_SRC,
            _boss_spec(angle=90.0, direction2=True, angle2=raw),
            part=part)
        assert isinstance(refused, Refusal), raw
        assert refused.message == _ANGLE2_MSG
    written = apply_revolve(
        _REVOLVE_SRC,
        _boss_spec(angle=90.0, direction2=True, angle2=30.0),
        part=part)
    assert not isinstance(written, Refusal), written
    assert 'angle2=30 * degree' in written.text


def test_wrap_ctrl_k_refuses_underscore_and_superscript():
    assert parse_wrap_depth('1_0') is None
    assert parse_wrap_depth(_SUPER) is None
    assert parse_wrap_depth(_ARABIC_FOLD) == 2.5
    assert parse_wrap_depth('10') == 10.0
    with pytest.raises(ValueError) as exc:
        WrapPlacement(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth='1_0')
    assert str(exc.value) == 'Wrap needs a depth.'
    with pytest.raises(ValueError) as exc:
        WrapPlacement(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth=_SUPER)
    assert str(exc.value) == 'Wrap needs a depth.'
    got = WrapPlacement(
        sketch_lineno=10, sketch_name='stamp',
        face='Boss.lateral', depth=_ARABIC_FOLD)
    assert got.depth == pytest.approx(2.5)
    refused = apply_placement(
        'part = 1',
        SimpleNamespace(
            sketch_lineno=10, sketch_name='stamp',
            face='Boss.lateral', depth='1_0'),
    )
    assert isinstance(refused, Refusal)
    assert refused.message == _WRAP_FINITE


def test_modelled_thread_spec_fold_echo_offset_and_comma():
    part = _run(_THREAD_SRC)
    folded = apply_thread(
        _THREAD_SRC, _thread_draft(spec='M６x１'), part=part)
    assert not isinstance(folded, Refusal), folded
    assert "spec='M6x1'" in folded.text

    super_spec = 'M6x1\u00b2'
    refused = validate_thread_draft(_thread_draft(spec=super_spec), part=part)
    assert refused is not None
    assert refused[0] == unknown_spec_message(super_spec)
    assert refused[0] == (
        'Unknown thread spec M6x1\u00b2. Try M6x1 or 1/4-20.')

    typed = 'M6_x1'
    echoed = validate_thread_draft(_thread_draft(spec=typed), part=part)
    assert echoed is not None
    assert echoed[0] == unknown_spec_message(typed)
    assert echoed[0] == 'Unknown thread spec M6_x1. Try M6x1 or 1/4-20.'
    assert echoed[0] != unknown_spec_message(normalize_numeric_text(typed))
    assert '\uff3f' not in echoed[0]

    mapped = validate_thread_draft(
        _thread_draft(spec=_MAPPED_SPEC), part=part)
    assert mapped is not None
    assert mapped[0] == unknown_spec_message(_MAPPED_SPEC)
    assert mapped[0] == (
        'Unknown thread spec M6\uff3fx1. Try M6x1 or 1/4-20.')

    offset = validate_thread_draft(
        _thread_draft(offset=_SUPER), part=part)
    assert offset is not None
    assert offset[0] == _OFFSET_MSG
    assert offset[1] == 'offset'

    assert decimal_comma_message('2,5') == _COMMA_HINT
    comma = validate_thread_draft(
        _thread_draft(length='2,5'), part=part)
    assert comma is not None
    assert comma[0] == _COMMA_HINT


def test_properties_unit_only_keeps_authored_underscore():
    rows = [
        {**_WIDTH_ROW, 'unit': 'inch'},
        dict(_TILT_ROW),
    ]
    cleaned = validate_property_rows(
        rows, original_names=('Width', 'Tilt'), source=_UNDERSCORE_SRC)
    assert not isinstance(cleaned, Refusal), cleaned
    assert cleaned[0]['unchanged'] is False
    assert cleaned[0]['value_text'] == '1_000'
    assert cleaned[0]['unit'] == 'inch'
    assert cleaned[0]['magnitude'] == 1000
    edit = apply_part_properties_source(
        _UNDERSCORE_SRC, rows, original_names=('Width', 'Tilt'),
        base=_UNDERSCORE_SRC)
    assert not isinstance(edit, Refusal), edit
    assert "set_prop('Width', 1_000 * inch)" in edit.text
    assert "set_prop('Tilt', 45.0 * degree)" in edit.text
    assert 'from kenforma.units import' in edit.text
    assert 'inch' in [
        line for line in edit.text.splitlines()
        if line.startswith('from kenforma.units import')
    ][0]


@pytest.mark.display
def test_revolve_dialog_refuses_underscore_and_superscript(qapp):
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog

    part = _run(_REVOLVE_SRC)
    dlg = RevolveCreateDialog(
        None, kind='boss', source=_REVOLVE_SRC, part=part,
        source_get=lambda: _REVOLVE_SRC)
    try:
        dlg._angle.setText('1_0')
        assert dlg.commit() is False
        assert dlg.last_error == _ANGLE_MSG
        dlg._angle.setText(_SUPER)
        assert dlg.commit() is False
        assert dlg.last_error == _ANGLE_MSG
        dlg._angle.setText('90')
        dlg._thin_box.setChecked(True)
        dlg._thickness.setText('1_0')
        assert dlg.commit() is False
        assert dlg.last_error == _THIN_MSG
        dlg._thickness.setText(_SUPER)
        assert dlg.commit() is False
        assert dlg.last_error == _THIN_MSG
        dlg._thin_box.setChecked(False)
        dlg._dir2.setChecked(True)
        dlg._angle2.setText('1_0')
        assert dlg.commit() is False
        assert dlg.last_error == _ANGLE2_MSG
        dlg._angle2.setText(_SUPER)
        assert dlg.commit() is False
        assert dlg.last_error == _ANGLE2_MSG
        dlg._angle2.setText(_ARABIC_FOLD)
        assert dlg.collect().angle2 == 2.5
        with pytest.raises(ValueError):
            float(_ARABIC_FOLD)
        dlg._dir2.setChecked(False)
        dlg._angle.setText(_ARABIC_FOLD)
        assert dlg._optional_number(dlg._angle.text(), positive=False) == 2.5
    finally:
        dlg.close()
        dlg.deleteLater()


@pytest.mark.display
def test_wrap_dialog_refuses_underscore_and_superscript(qapp):
    from kenforma.ui.wrap_dialog import WrapDialog

    dlg = WrapDialog(
        None, unit='mm', depth=1.0,
        sketch_name='stamp', face='Boss.lateral')
    try:
        dlg._depth.setText('1_0')
        assert dlg.depth_magnitude() is None
        assert dlg._depth_refusal() == _WRAP_NEEDED_MM
        dlg._depth.setText(_SUPER)
        assert dlg.depth_magnitude() is None
        assert dlg._depth_refusal() == _WRAP_NEEDED_MM
        dlg._depth.setText(_ARABIC_FOLD)
        assert dlg.depth_magnitude() == pytest.approx(2.5)
        assert dlg._depth_refusal() is None
    finally:
        dlg.close()
        dlg.deleteLater()


def _old_wrap_form_note(*, width: int):
    from PyQt6.QtWidgets import (
        QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
        QLineEdit, QVBoxLayout,
    )

    dlg = QDialog()
    form = QFormLayout()
    form.addRow('Sketch', QLabel('stamp'))
    form.addRow('Face', QLabel('Boss.lateral'))
    form.addRow('Mode', QComboBox())
    form.addRow('Depth (mm)', QLineEdit('1'))
    note = QLabel('')
    note.setWordWrap(True)
    form.addRow('', note)
    form.addRow('Name', QLineEdit())
    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel)
    layout = QVBoxLayout(dlg)
    layout.addWidget(QLabel(
        'Emboss and deboss support cylindrical faces only.'))
    layout.addLayout(form)
    layout.addWidget(buttons)
    dlg.setFixedWidth(width)
    return dlg, note


def _assert_note_fully_visible(note, reason: str) -> None:
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFontMetrics

    assert note.isVisible() is True
    assert note.text() == reason
    assert note.wordWrap() is True
    width = max(note.width(), 1)
    needed = note.heightForWidth(width)
    assert note.height() >= needed
    flags = int(
        Qt.TextFlag.TextWordWrap
        | Qt.AlignmentFlag.AlignLeft
        | Qt.AlignmentFlag.AlignTop)
    bounds = QFontMetrics(note.font()).boundingRect(
        0, 0, width, 10000, flags, reason)
    assert note.height() >= bounds.height()
    visible = note.visibleRegion().boundingRect()
    assert visible.height() >= bounds.height()
    assert visible.height() >= needed
    assert reason.endswith('mm.')
    assert 'mm.' in note.text()


def test_wrap_refusal_note_layout_at_12pt_and_14pt_narrow_360_no_fit_guard(
        qapp):
    """Wrap's refusal note shows in full at 12 pt and 14 pt, 360 px wide.

    This does NOT guard WrapDialog's note-fitting code on Qt 6.11+: there
    the form layout alone already gives the note its wrapped height, so the
    dialog passes with ``_ensure_note_height`` disabled. It pins the
    shipped layout only.

    The control (a plain form with the same rows) shows the clipping the
    fit was written for. It is checked only where the reason actually
    wraps at the control's width with the running fonts (at 12 pt it often
    fits on one line, so there is nothing to clip), and it must clip at
    least once, so the control cannot pass vacuously.
    """
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    from kenforma.ui.wrap_dialog import WrapDialog

    reason = _WRAP_NEEDED_MM
    snap = (
        qapp.styleSheet(),
        QPalette(qapp.palette()),
        QFont(qapp.font()),
        current_theme(),
    )
    dialogs = []
    clipped = []
    try:
        for pt in (12, 14):
            font = QFont(snap[2])
            font.setPointSize(pt)
            set_current_theme(PALETTE_A, settings=None)
            sheet = application_stylesheet(PALETTE_A).replace(
                'font-size: 13px;', f'font-size: {pt}pt;')
            qapp.setStyleSheet(sheet)
            qapp.setFont(font)
            qapp.processEvents()
            old, old_note = _old_wrap_form_note(width=360)
            dialogs.append(old)
            old.setFont(font)
            old.show()
            qapp.processEvents()
            old.resize(360, max(old.height(), old.sizeHint().height()))
            qapp.processEvents()
            old_note.setText(reason)
            old_note.setStyleSheet('font-weight: 600;')
            qapp.processEvents()
            old_needed = old_note.heightForWidth(max(old_note.width(), 1))
            wraps = (old_note.fontMetrics().horizontalAdvance(reason)
                     > old_note.width())
            if wraps:
                assert old_note.height() < old_needed, (
                    pt, old_note.height(), old_needed, old_note.width())
                clipped.append(pt)

            dlg = WrapDialog(
                None, unit='mm', depth=1.0,
                sketch_name='stamp', face='Boss.lateral')
            dialogs.append(dlg)
            dlg.setFont(font)
            dlg.show()
            qapp.processEvents()
            dlg.resize(360, max(dlg.height(), dlg.sizeHint().height()))
            qapp.processEvents()
            dlg._depth.clear()
            dlg.accept()
            qapp.processEvents()
            dlg.resize(360, dlg.height())
            qapp.processEvents()
            assert dlg.width() == 360
            _assert_note_fully_visible(dlg._note, reason)
        assert clipped, 'the control never wraps the reason: it proves nothing'
    finally:
        for dlg in dialogs:
            dlg.close()
            dlg.deleteLater()
        set_current_theme(snap[3], settings=None)
        qapp.setFont(snap[2])
        qapp.setStyleSheet(snap[0])
        qapp.setPalette(snap[1])
        qapp.processEvents()
