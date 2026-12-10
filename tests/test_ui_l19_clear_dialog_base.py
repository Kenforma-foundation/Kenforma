"""
tests/test_ui_l19_clear_dialog_base.py
=====================================
Shared ClearDialogBase: single-copy chrome, combo edit-field elide,
USED_BY note never under OK, keyword pins, ComboClearDialog.
"""

from __future__ import annotations

import ast
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_clear_datum import KEY_CLEAR_DATUM, TITLE as DATUM_TITLE
from kenforma.ui.product_clear_tolerance import (
    KEY_CLEAR_TOLERANCE,
    TITLE_CLEAR_TOLERANCE,
)


UI = Path('kenforma/ui')
BOX_TOP_FLATNESS = 'Box.top — Flatness 0.05'
USED_ONE = (
    'Datum A is used by the Perpendicularity tolerance on Box.side_1. '
    'Clear that tolerance first, then clear the datum.'
)
USED_TWO = (
    'Datum A is used by the Perpendicularity tolerance on Box.side_1 and '
    'the Position tolerance on Box.top. '
    'Clear those tolerances first, then clear the datum.'
)

TOL_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=side, name='Box')
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
part.named_face('Box.side_0').tolerance(
    Characteristic.PERPENDICULARITY,
    ToleranceZone(0.1),
)
"""

DATUM_SOURCE = TOL_SOURCE.split("part.named_face('Box.top').tolerance(")[0] + (
    "part.named_face('Box.top').as_datum('A')\n"
    "part.named_face('Box.side_0').as_datum('B')\n"
)


def _defs(path: Path, name: str) -> list:
    tree = ast.parse(path.read_text(encoding='utf-8'))
    return [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)
            and node.name == name]


def _bound_specs():
    _clear_product_command_cache()
    found = discover_product_commands(force=True)
    return [row.spec for row in found] + list(COMMAND_REGISTRY)


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _edit_field_rect(combo):
    from PyQt6.QtWidgets import QStyle, QStyleOptionComboBox
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    return combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo)


def _edit_field_width(combo) -> int:
    return _edit_field_rect(combo).width()


def _field_image(combo):
    from PyQt6.QtCore import QRect
    combo.repaint()
    pix = combo.grab()
    rect = _edit_field_rect(combo)
    dpr = float(pix.devicePixelRatio() or 1.0)
    crop = QRect(
        int(rect.x() * dpr), int(rect.y() * dpr),
        max(1, int(rect.width() * dpr)), max(1, int(rect.height() * dpr)))
    return pix.copy(crop).toImage()


def _mean_abs_diff(a, b) -> float:
    from PyQt6.QtGui import QImage
    a = a.convertToFormat(QImage.Format.Format_RGB32)
    b = b.convertToFormat(QImage.Format.Format_RGB32)
    if a.size() != b.size():
        return 255.0
    total, n = 0, max(1, a.width() * a.height())
    for y in range(a.height()):
        for x in range(a.width()):
            ca, cb = a.pixel(x, y), b.pixel(x, y)
            total += abs((ca & 0xFF) - (cb & 0xFF))
            total += abs(((ca >> 8) & 0xFF) - ((cb >> 8) & 0xFF))
            total += abs(((ca >> 16) & 0xFF) - ((cb >> 16) & 0xFF))
    return total / (n * 3.0)


class _HardClipCombo:
    """ElidedComboBox whose paintEvent draws currentText (mutant E1)."""

    @staticmethod
    def cls():
        from PyQt6.QtWidgets import QStyle, QStyleOptionComboBox, QStylePainter
        from kenforma.ui.product_clear_dialog_base import ElidedComboBox

        class HardClipCombo(ElidedComboBox):
            def paintEvent(self, event):  # noqa: N802
                painter, opt = QStylePainter(self), QStyleOptionComboBox()
                self.initStyleOption(opt)
                opt.currentText = self.currentText()
                painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, opt)
                painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, opt)

        return HardClipCombo


def _clone_combo(cls, source, text):
    box = cls()
    box.setFont(source.font())
    box.setPalette(source.palette())
    box.setFixedSize(max(source.width(), 1), max(source.height(), 1))
    box.addItem(text)
    box.show()
    return box


def _ensure_row_wider_than_field(combo, qapp) -> str:
    """Widen the current row until it cannot fit the edit field."""
    text = combo.currentText()
    for _ in range(80):
        field = _edit_field_width(combo)
        if combo.fontMetrics().horizontalAdvance(text) > field > 0:
            break
        text += 'W'
        combo.setItemText(combo.currentIndex(), text)
        qapp.processEvents()
    else:
        raise AssertionError('could not construct a row wider than the edit field')
    sync = getattr(combo, '_sync_tooltip', None)
    if callable(sync):
        sync()
    qapp.processEvents()
    field = _edit_field_width(combo)
    assert combo.fontMetrics().horizontalAdvance(combo.currentText()) > field
    return combo.currentText()


def _assert_painted_elide(combo, qapp):
    from kenforma.ui.product_clear_dialog_base import ElidedComboBox
    full, elided = combo.currentText(), combo.displayed_text()
    field = _edit_field_width(combo)
    assert combo.fontMetrics().horizontalAdvance(full) > field
    assert '…' in elided
    assert elided != full
    combo.repaint()
    qapp.processEvents()
    live = _field_image(combo)
    elided_ref = _clone_combo(ElidedComboBox, combo, elided)
    hard_ref = _clone_combo(_HardClipCombo.cls(), combo, full)
    try:
        qapp.processEvents()
        elided_ref.repaint()
        hard_ref.repaint()
        qapp.processEvents()
        vs_elided = _mean_abs_diff(live, _field_image(elided_ref))
        vs_hard = _mean_abs_diff(live, _field_image(hard_ref))
        assert vs_elided < vs_hard, (vs_elided, vs_hard)
        assert vs_hard > 0.0, vs_hard
    finally:
        _teardown(elided_ref)
        _teardown(hard_ref)


def _empty_datum_part():
    return SimpleNamespace(
        datums={'A': SimpleNamespace(letter='A', face_id='Box.top'),
                'B': SimpleNamespace(letter='B', face_id='Box.side_0')},
        datum_targets=(),
        tolerances=(),
    )


def _note_ok_geometry(dialog):
    note, ok = dialog._note, dialog._ok
    note_bottom = note.mapTo(dialog, note.rect().bottomLeft()).y()
    ok_top = ok.mapTo(dialog, ok.rect().topLeft()).y()
    return note_bottom, ok_top


def _require_family(family: str) -> None:
    """Skip when the face is not installed (hardware CI has DejaVu, not Noto)."""
    from PyQt6.QtGui import QFontDatabase

    if family not in set(QFontDatabase.families()):
        pytest.skip(f'{family} is not installed')


def _size_dialog(dialog, qapp, *, size, width):
    from PyQt6.QtGui import QFont
    font = QFont(dialog.font())
    font.setPointSize(size)
    dialog.setFont(font)
    dialog.resize(width, max(dialog.height(), 1))
    qapp.processEvents()


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _used_part():
    from kenforma.drawing.annotation import Characteristic
    fake = SimpleNamespace(
        face_id='Box.side_1',
        datums=(SimpleNamespace(letter='A'),),
        composite_datums=(),
        characteristic=Characteristic.PERPENDICULARITY,
    )
    pos = SimpleNamespace(
        face_id='Box.top',
        datums=(SimpleNamespace(letter='B'),),
        composite_datums=(SimpleNamespace(letter='A'),),
        characteristic=Characteristic.POSITION,
    )
    return SimpleNamespace(
        datums={'A': SimpleNamespace(letter='A', face_id='Box.top'),
                'B': SimpleNamespace(letter='B', face_id='Box.side_0')},
        datum_targets=(),
        tolerances=(fake, pos),
    )


@pytest.fixture
def qapp():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(tmp_path / 'l19.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def test_single_copy_ast_pins():
    clears = sorted(UI.glob('product_clear_*.py'))
    names = [path.name for path in clears]
    assert 'product_clear_dialog_base.py' in names
    inks = []
    for path in clears:
        inks.extend((path.name, node.name) for node in _defs(path, 'refusal_ink'))
    assert inks == [('product_clear_dialog_base.py', 'refusal_ink')]
    for path in (UI / 'product_clear_tolerance_dialog.py',
                 UI / 'product_clear_datum_dialog.py'):
        assert _defs(path, '_refusal_ink') == []
        assert _defs(path, '_theme_colors') == []


def test_keyword_pins():
    specs = _bound_specs()
    assert filter_commands('remove datum', specs)[0].key == KEY_CLEAR_DATUM
    assert filter_commands('delete datum', specs)[0].key == KEY_CLEAR_DATUM
    assert filter_commands('remove tolerance', specs)[0].key == KEY_CLEAR_TOLERANCE
    assert filter_commands('delete tolerance', specs)[0].key == KEY_CLEAR_TOLERANCE


_BASE_MODULE = 'kenforma.ui.product_clear_dialog_base'

# Every product module on this pin that defines a ClearDialogBase
# subclass. Import the full list explicitly so the pin does not
# depend on which modules a prior xdist worker test already imported.
_CLEAR_DIALOG_MODULES = (
    ('kenforma.ui.product_clear_dialog_base', 'ComboClearDialog'),
    ('kenforma.ui.product_clear_datum_dialog', 'ClearDatumDialog'),
    ('kenforma.ui.product_clear_tolerance_dialog', 'ClearToleranceDialog'),
    ('kenforma.ui.product_helix_dialog', 'HelixDialog'),
    ('kenforma.ui.product_inside_mate_dialog', 'InsideMateDialog'),
    ('kenforma.ui.product_width_mate_dialog', 'WidthMateDialog'),
    ('kenforma.ui.product_component_linear_pattern_dialog',
     'ComponentLinearPatternDialog'),
    ('kenforma.ui.product_component_circular_pattern_dialog',
     'ComponentCircularPatternDialog'),
)


def _live_clear_dialog_base():
    import importlib
    import sys
    importlib.import_module(_BASE_MODULE)
    return sys.modules[_BASE_MODULE].ClearDialogBase


def _import_clear_dialog_classes():
    """Bind every ClearDialogBase subclass to the live base module.

    A bare sys.modules.pop of the base (test_ui_l19_clear_dimension
    and test_ui_l22_delete_component) leaves already-imported dialog
    classes bound to the old class object. A later
    ``from ... import ClearDialogBase`` is a new object with the same
    qualified name, so issubclass is False. Reload any stale dialog
    module so this pin always checks the classes in sys.modules.

    The reload runs in place, so each reloaded module's namespace is
    put back right after the class is read: later tests in the same
    process (e.g. the helix palette test, which patches
    HelixDialog.exec on the class it imported) keep their class objects.
    """
    import importlib
    import sys
    base = _live_clear_dialog_base()
    classes = []
    for fqmn, cls_name in _CLEAR_DIALOG_MODULES:
        if fqmn not in sys.modules or fqmn == _BASE_MODULE:
            mod = importlib.import_module(fqmn)
        else:
            mod = sys.modules[fqmn]
        cls = getattr(mod, cls_name)
        stale = any(
            getattr(ancestor, '__module__', '') == _BASE_MODULE
            and ancestor is not base
            for ancestor in cls.__mro__[1:]
        )
        if stale and fqmn != _BASE_MODULE:
            saved = dict(mod.__dict__)
            try:
                cls = getattr(importlib.reload(mod), cls_name)
            finally:
                mod.__dict__.clear()
                mod.__dict__.update(saved)
            base = _live_clear_dialog_base()
        classes.append(cls)
    return base, classes


def test_dialog_classes_subclass_base(qapp):
    base, classes = _import_clear_dialog_classes()
    for cls in classes:
        assert issubclass(cls, base) is True, (
            cls, base, id(cls), id(base), cls.__mro__)


def test_dialog_classes_subclass_base_after_stale_base_swap(
        qapp, monkeypatch):
    """Reproduce the hardware class-identity flake, then assert the pin.

    After a bare pop of the base module, a fresh import of
    ClearDialogBase is a new object. The helper reloads stale dialog
    modules so issubclass against the live base holds. The original
    base module goes back into sys.modules at teardown.
    """
    import importlib
    import sys
    # Import every dialog module against the original base first: one
    # first imported during the swap would stay bound to the throwaway
    # base after teardown (l24 circular e2e isinstance fails).
    for fqmn, _cls_name in _CLEAR_DIALOG_MODULES:
        importlib.import_module(fqmn)
    base_mod = importlib.import_module(_BASE_MODULE)
    import kenforma.ui as ui_pkg
    # Teardown puts back both the sys.modules entry and the package
    # attribute (``import kenforma.ui.product_clear_dialog_base as m``
    # reads the attribute).
    monkeypatch.setattr(ui_pkg, 'product_clear_dialog_base', base_mod)
    monkeypatch.delitem(sys.modules, _BASE_MODULE)
    importlib.import_module(_BASE_MODULE)
    base, classes = _import_clear_dialog_classes()
    for cls in classes:
        assert issubclass(cls, base) is True, (cls, base, cls.__mro__)


@pytest.mark.parametrize('width', [220, 280, 400])
def test_combo_elide_to_edit_field_and_full_tooltip(qapp, width):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont
    from kenforma.runner import KenformaRunner
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    part = KenformaRunner().run_source(TOL_SOURCE).part
    dialog = ClearToleranceDialog(source=TOL_SOURCE, part=part)
    try:
        font = QFont(dialog.font())
        font.setPointSize(14)
        dialog.setFont(font)
        dialog.show()
        dialog.resize(width, max(dialog.height(), 220))
        qapp.processEvents()
        combo = dialog._combo
        full = combo.currentText()
        assert full == BOX_TOP_FLATNESS
        field = _edit_field_width(combo)
        expected = combo.fontMetrics().elidedText(
            full, Qt.TextElideMode.ElideRight, field)
        assert combo.displayed_text() == expected
        if combo.fontMetrics().horizontalAdvance(full) > field:
            assert '…' in combo.displayed_text()
            assert expected != full
        else:
            assert combo.displayed_text() == full
        assert combo.toolTip() == BOX_TOP_FLATNESS
        combo.setCurrentIndex(1)
        qapp.processEvents()
        assert combo.toolTip() == combo.currentText()
        assert combo.toolTip() != BOX_TOP_FLATNESS
        combo.setCurrentIndex(0)
        qapp.processEvents()
        assert combo.toolTip() == BOX_TOP_FLATNESS
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme_name', ['dark', 'light'])
def test_refusal_ink_matches_helper(qapp, theme_name):
    from PyQt6.QtGui import QPalette
    from kenforma.runner import KenformaRunner
    from kenforma.ui.product_clear_dialog_base import refusal_ink
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog
    from kenforma.ui.theme import PALETTE_A, PALETTE_B, current_theme, set_current_theme

    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialogs = []
    try:
        set_current_theme(PALETTE_A if theme_name == 'dark' else PALETTE_B, settings=None)
        if theme_name == 'light':
            app.setPalette(app.style().standardPalette())
        part = KenformaRunner().run_source(TOL_SOURCE).part
        tol = ClearToleranceDialog(source=TOL_SOURCE, part=part)
        datum = ClearDatumDialog(source=DATUM_SOURCE, part=_used_part())
        dialogs.extend((tol, datum))
        for dialog in dialogs:
            dialog.show()
            qapp.processEvents()
            dialog._apply_chrome()
            qapp.processEvents()
            assert dialog._refusal_hex == refusal_ink(dialog).name()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        for dialog in dialogs:
            _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.parametrize('kind', ['tolerance', 'datum'])
def test_combo_paints_ellipsis_in_edit_field_at_14pt_220(qapp, kind):
    from kenforma.runner import KenformaRunner
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    previous_sheet = qapp.styleSheet()
    if kind == 'tolerance':
        part = KenformaRunner().run_source(TOL_SOURCE).part
        dialog = ClearToleranceDialog(source=TOL_SOURCE, part=part)
        combo_attr, seeded = '_combo', BOX_TOP_FLATNESS
    else:
        dialog = ClearDatumDialog(part=_empty_datum_part())
        combo_attr, seeded = '_letter', 'A — Box.top'
    try:
        qapp.setStyleSheet('QWidget { font-size: 14pt; }')
        dialog.show()
        qapp.processEvents()
        _size_dialog(dialog, qapp, size=14, width=220)
        combo = getattr(dialog, combo_attr)
        assert combo.currentText() == seeded
        full = _ensure_row_wider_than_field(combo, qapp)
        assert combo.toolTip() == full
        assert '…' in combo.displayed_text()
        _assert_painted_elide(combo, qapp)
    finally:
        qapp.setStyleSheet(previous_sheet)
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_used_by_note_never_under_ok(qapp, tmp_path):
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QLayout
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    from ._qt import shots_dir

    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        app.setStyleSheet('QWidget { font-size: 14pt; }')
        dialog = ClearDatumDialog(part=_used_part())
        dialog.show()
        qapp.processEvents()
        dialog.setMinimumWidth(0)
        for size in (12, 14):
            for width in (220, 280, 400):
                for text in (USED_ONE, USED_TWO):
                    _size_dialog(dialog, qapp, size=size, width=width)
                    dialog.set_status(text)
                    qapp.processEvents()
                    dialog._fit_note()
                    qapp.processEvents()
                    note_bottom, ok_top = _note_ok_geometry(dialog)
                    assert note_bottom <= ok_top, (
                        size, width, text, note_bottom, ok_top)
        _size_dialog(dialog, qapp, size=14, width=220)
        dialog.set_status(USED_TWO)
        qapp.processEvents()
        dialog._fit_note()
        qapp.processEvents()
        assert dialog.layout().sizeConstraint() == QLayout.SizeConstraint.SetMinimumSize
        shot = Path(shots_dir(tmp_path)) / 'clear-datum-note-220-14pt.png'
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
def test_used_by_height_returns_to_fresh_empty(qapp):
    from PyQt6.QtGui import QPalette
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    empty = dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        empty = ClearDatumDialog(part=_empty_datum_part())
        dialog = ClearDatumDialog(part=_used_part())
        empty.show()
        dialog.show()
        qapp.processEvents()
        for size in (12, 14):
            _size_dialog(empty, qapp, size=size, width=220)
            _size_dialog(dialog, qapp, size=size, width=220)
            empty_h = empty.height()
            dialog.set_status(USED_TWO)
            qapp.processEvents()
            dialog._fit_note()
            qapp.processEvents()
            assert dialog.height() > empty_h
            dialog.set_status('')
            qapp.processEvents()
            assert abs(dialog.height() - empty_h) <= 2, (
                size, dialog.height(), empty_h)
            assert dialog._note.minimumHeight() == 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
    finally:
        _teardown(dialog)
        _teardown(empty)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


def test_combo_clear_dialog_refills_and_open_reason(qapp):
    from kenforma.ui.product_clear_dialog_base import (
        ComboClearDialog, ComboField, open_clear_dialog,
    )
    from kenforma.ui.sketch_emit import SourceEdit

    errors = []
    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=errors.append))
    def rows_a(so_far):
        return (('Alpha', 'a'), ('Beta', 'b'))

    def rows_b(so_far):
        return (('A1', 'a1'), ('A2', 'a2')) if so_far == ('a',) else (('B1', 'b1'),)
    applied = []

    def apply_fn(window, selection):
        applied.append(selection)
        return SourceEdit(text='x', call_line=1, summary='cleared')

    dialog = ComboClearDialog(
        window=host, object_name='comboClearProbe', title='Clear Probe…',
        fields=(
            ComboField('Letter', 'Letter', rows_a),
            ComboField('Item', 'Item', rows_b),
        ),
        note_fn=lambda sel: '' if sel == ('a', 'a1') else 'pick A1',
        apply_fn=apply_fn,
        ok_tooltip='Apply',
    )
    try:
        dialog.show()
        qapp.processEvents()
        assert [c.currentData() for c in dialog._combos] == ['a', 'a1']
        dialog._combos[0].setCurrentIndex(1)
        qapp.processEvents()
        assert [c.currentData() for c in dialog._combos] == ['b', 'b1']
        dialog._combos[0].setCurrentIndex(0)
        qapp.processEvents()
        assert [c.currentData() for c in dialog._combos] == ['a', 'a1']
        assert dialog.commit() is True
        assert applied == [('a', 'a1')]
        assert dialog.committed is True
        refused = open_clear_dialog(host, dialog, disabled_reason='Need a part.')
        assert refused is None
        assert errors == ['Need a part.']
        execs = []
        dialog.exec = lambda: execs.append(1) or 0
        assert open_clear_dialog(host, dialog, disabled_reason='') is dialog
        assert execs == [1]
        execs.clear()
        assert open_clear_dialog(
            host, dialog, disabled_reason='', exec_dialog=False) is dialog
        assert execs == []
    finally:
        dialog.reject()
        _teardown(dialog)


def _combo_clear(host, *, note_fn, apply_fn, valid_fn=None, extra_widgets=(),
                 extra_fn=None, scroll_note=False, fields=None, info_fn=None):
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField
    if fields is None:
        def rows(_so_far):
            return (('Alpha', 'a'),)
        fields = (ComboField('Letter', 'Letter', rows),)
    return ComboClearDialog(
        window=host, object_name='comboClearProbe', title='Clear Probe…',
        fields=fields, note_fn=note_fn, apply_fn=apply_fn, ok_tooltip='Apply',
        valid_fn=valid_fn, extra_widgets=extra_widgets, extra_fn=extra_fn,
        scroll_note=scroll_note, info_fn=info_fn,
    )


def test_combo_clear_ok_disabled_on_refusal_click(qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.sketch_emit import SourceEdit

    applied = []

    def apply_fn(window, selection):
        applied.append(selection)
        return SourceEdit(text='x', call_line=1, summary='cleared')

    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    note_dlg = valid_dlg = None
    try:
        note_dlg = _combo_clear(
            host, note_fn=lambda sel: 'used by', apply_fn=apply_fn)
        note_dlg.show()
        qapp.processEvents()
        assert note_dlg._ok.isEnabled() is False
        QTest.mouseClick(note_dlg._ok, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert applied == []
        assert note_dlg.committed is False

        def valid_fn(sel):
            return 'blocked'

        valid_dlg = _combo_clear(
            host, note_fn=lambda sel: '', apply_fn=apply_fn, valid_fn=valid_fn)
        valid_dlg.show()
        qapp.processEvents()
        assert valid_dlg._ok.isEnabled() is False
        QTest.mouseClick(valid_dlg._ok, Qt.MouseButton.LeftButton)
        qapp.processEvents()
        assert applied == []
        assert valid_dlg.committed is False
    finally:
        _teardown(note_dlg)
        _teardown(valid_dlg)


def test_combo_clear_extra_widget_slot(qapp):
    from PyQt6.QtWidgets import QLabel
    from kenforma.ui.sketch_emit import SourceEdit

    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    extra = QLabel('also')
    extra.setObjectName('comboClearExtra')
    dialog = None
    try:
        dialog = _combo_clear(
            host, note_fn=lambda sel: '', extra_widgets=(extra,),
            apply_fn=lambda window, selection: SourceEdit(
                text='x', call_line=1, summary='cleared'))
        dialog.show()
        qapp.processEvents()
        assert dialog.findChild(QLabel, 'comboClearExtra') is extra
    finally:
        _teardown(dialog)


def test_combo_clear_scroll_note_flag(qapp):
    from kenforma.ui.sketch_emit import SourceEdit

    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    off = on = None
    try:
        off = _combo_clear(
            host, note_fn=lambda sel: '',
            apply_fn=lambda window, selection: SourceEdit(
                text='x', call_line=1, summary='cleared'))
        on = _combo_clear(
            host, note_fn=lambda sel: '', scroll_note=True,
            apply_fn=lambda window, selection: SourceEdit(
                text='x', call_line=1, summary='cleared'))
        assert off._note_scroll is None
        assert on._note_scroll is not None
    finally:
        _teardown(off)
        _teardown(on)


@pytest.mark.xdist_group('app_chrome')
def test_remove_tolerance_e2e(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from ._qt import shots_dir
    from ._ui_auto_off_no_save import count_saves

    dest = tmp_path / 'box.kenforma'
    dest.write_text(TOL_SOURCE, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(window, '_last_part', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1])
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    saves = count_saves(window, monkeypatch)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'remove tolerance')
    _pump(qapp)
    assert pal.visible_titles()[0] == TITLE_CLEAR_TOLERANCE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                seen['failsafe'] = type(widget).__name__
                widget.reject()

    def drive():
        dlg = getattr(window, '_clear_tolerance_dialog', None)
        seen['dlg'] = type(dlg).__name__ if dlg else None
        if dlg is None:
            return
        seen['label'] = dlg.selected_label()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
        shot = Path(shots_dir(tmp_path)) / 'clear-tolerance-elide-220.png'
        dlg.grab().save(str(shot))
        seen['shot'] = shot.is_file()
    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    assert seen.get('dlg') == 'ClearToleranceDialog' and 'failsafe' not in seen
    assert seen['label'] == BOX_TOP_FLATNESS and seen['committed'] is True
    assert len(writes) == 1 and len(runs) == 1 and saves == []
    assert [t.face_id for t in window._last_part.tolerances] == ['Box.side_0']


@pytest.mark.xdist_group('app_chrome')
def test_delete_datum_e2e(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from ._ui_auto_off_no_save import count_saves

    dest = tmp_path / 'datum.kenforma'
    dest.write_text(DATUM_SOURCE, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(window, '_last_part', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    writes = []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(kur, 'run_editor_buffer', real_run)
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1])
    saves = count_saves(window, monkeypatch)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'delete datum')
    _pump(qapp)
    assert pal.visible_titles()[0] == DATUM_TITLE
    seen = {}

    def failsafe():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                widget.reject()
                seen['failsafe'] = True

    def drive():
        dlg = getattr(window, '_clear_datum_dialog', None)
        seen['dlg'] = type(dlg).__name__ if dlg else None
        if dlg is None:
            return
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    assert seen.get('dlg') == 'ClearDatumDialog' and 'failsafe' not in seen
    assert seen.get('committed') is True
    assert len(writes) == 1 and saves == []
    assert sorted(window._last_part.datums) == ['B']


LONG_TWO_FACE = (
    'Baseline — Box.side_0 (with Box.bottom) 20 WWWWWWWWWWWWWWWWWW')
INFO_WRAP = (
    'Also clears: Baseline — Box.left, Box.top, Baseline — Box.right, '
    'Box.top, Baseline — Box.front, Box.top, Baseline — Box.back, Box.top.'
)


def test_elided_combo_min_contents_policy(qapp):
    from PyQt6.QtWidgets import QComboBox
    from kenforma.ui.product_clear_dialog_base import ElidedComboBox

    box = ElidedComboBox()
    try:
        assert box.minimumContentsLength() == 8
        assert box.sizeAdjustPolicy() == (
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    finally:
        _teardown(box)


def test_combo_clear_info_note_does_not_disable_ok(qapp):
    from kenforma.ui.product_clear_dialog_base import (
        ClearNote, refusal_ink, theme_colors,
    )
    from kenforma.ui.sketch_emit import SourceEdit

    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    tagged = info = None
    try:
        tagged = _combo_clear(
            host,
            note_fn=lambda sel: ClearNote(
                'Also clears: Baseline — Box.left, Box.top.',
                informational=True),
            apply_fn=lambda window, selection: SourceEdit(
                text='x', call_line=1, summary='cleared'))
        tagged.show()
        qapp.processEvents()
        assert tagged._ok.isEnabled() is True
        assert tagged._note_informational is True
        assert tagged._note.text().startswith('Also clears:')
        sheet = tagged._note.styleSheet().lower()
        assert refusal_ink(tagged).name().lower() not in sheet
        assert 'font-weight: 400' in sheet
        assert 'font-weight: 600' not in sheet
        assert theme_colors()['subtext'].lower() in sheet

        info = _combo_clear(
            host, note_fn=lambda sel: '',
            info_fn=lambda sel: 'Also clears: Baseline — Box.left, Box.top.',
            apply_fn=lambda window, selection: SourceEdit(
                text='x', call_line=1, summary='cleared'))
        info.show()
        qapp.processEvents()
        assert info._ok.isEnabled() is True
        assert info._note_informational is True
        assert info._note.text().startswith('Also clears:')
        sheet = info._note.styleSheet().lower()
        assert refusal_ink(info).name().lower() not in sheet
        assert 'font-weight: 400' in sheet
    finally:
        _teardown(tagged)
        _teardown(info)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('family', ['DejaVu Sans', 'Noto Sans'])
def test_combo_clear_shrinks_and_elides_at_14pt_280(qapp, family):
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QComboBox
    from kenforma.ui.product_clear_dialog_base import ComboClearDialog, ComboField
    from kenforma.ui.sketch_emit import SourceEdit

    _require_family(family)
    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))

    def rows(_so_far):
        return ((LONG_TWO_FACE, 'row'),)

    dialog = ComboClearDialog(
        window=host, object_name='comboClearShrink', title='Clear Probe…',
        fields=(ComboField('Dimension', 'Dimension', rows),),
        note_fn=lambda sel: '',
        apply_fn=lambda window, selection: SourceEdit(
            text='x', call_line=1, summary='cleared'),
        ok_tooltip='Apply',
    )
    try:
        font = QFont(family, 14)
        dialog.setFont(font)
        dialog.show()
        qapp.processEvents()
        combo = dialog._combos[0]
        combo.setFont(font)
        qapp.processEvents()
        assert combo.minimumContentsLength() == 8
        assert combo.sizeAdjustPolicy() == (
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        dialog.setMinimumWidth(0)
        dialog.resize(280, max(dialog.height(), 1))
        qapp.processEvents()
        dialog._fit_note()
        qapp.processEvents()
        assert dialog.width() <= 290, dialog.width()
        full = combo.currentText()
        field = _edit_field_width(combo)
        assert combo.fontMetrics().horizontalAdvance(full) > field > 0
        assert '…' in combo.displayed_text()
        note_bottom, ok_top = _note_ok_geometry(dialog)
        assert note_bottom <= ok_top
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('family', ['DejaVu Sans', 'Noto Sans'])
@pytest.mark.parametrize('size', [12, 14])
@pytest.mark.parametrize('width', [220, 280, 400])
def test_combo_clear_info_note_never_under_ok(qapp, family, size, width):
    from PyQt6.QtGui import QFont
    from kenforma.ui.product_clear_dialog_base import ClearNote
    from kenforma.ui.sketch_emit import SourceEdit

    _require_family(family)
    host = SimpleNamespace(_statusbar=SimpleNamespace(show_error=lambda *_a: None))
    dialog = _combo_clear(
        host,
        note_fn=lambda sel: ClearNote(INFO_WRAP, informational=True),
        apply_fn=lambda window, selection: SourceEdit(
            text='x', call_line=1, summary='cleared'))
    try:
        font = QFont(family, size)
        dialog.setFont(font)
        dialog.show()
        qapp.processEvents()
        dialog.setMinimumWidth(0)
        dialog.resize(width, max(dialog.height(), 1))
        qapp.processEvents()
        dialog._fit_note()
        qapp.processEvents()
        note_bottom, ok_top = _note_ok_geometry(dialog)
        assert note_bottom <= ok_top, (family, size, width, note_bottom, ok_top)
        assert dialog._ok.isEnabled() is True
        assert dialog._note_informational is True
    finally:
        _teardown(dialog)


_HELIX_SEED = ('tests/test_ui_l39_helix.py::TestSeedSelection::'
               'test_combo_seeds_a_non_first_selected_circle')
_CIRCULAR_E2E = ('tests/test_ui_l24_pattern_unit_suffix.py::'
                 'test_circular_e2e_180deg_then_ok')


def test_reload_leaves_dialog_modules_as_found(qapp):
    """The helper may rebind classes, but never the modules' own names."""
    import importlib
    import sys
    importlib.import_module(_BASE_MODULE)
    before = {}
    for fqmn, cls_name in _CLEAR_DIALOG_MODULES:
        before[fqmn] = getattr(importlib.import_module(fqmn), cls_name)
    import kenforma.ui as ui_pkg
    old_base = sys.modules.pop(_BASE_MODULE)
    try:
        importlib.import_module(_BASE_MODULE)
        _import_clear_dialog_classes()
        for fqmn, cls_name in _CLEAR_DIALOG_MODULES:
            if fqmn == _BASE_MODULE:
                continue
            assert getattr(sys.modules[fqmn], cls_name) is before[fqmn], fqmn
    finally:
        sys.modules[_BASE_MODULE] = old_base
        ui_pkg.product_clear_dialog_base = old_base


def test_l19_then_helix_palette_in_one_process():
    """l19 first, then the helix palette seed test, one process, fixed
    order: the helix test's exec patch must still hold (it hung forever
    on 3c72bc77 because the reload made a new HelixDialog class)."""
    import os
    import subprocess
    import sys
    from pathlib import Path
    repo = Path(__file__).resolve().parents[1]
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen')
    env.pop('PYTEST_XDIST_WORKER', None)
    args = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:randomly',
            '-p', 'no:cacheprovider', '-p', 'no:xdist', '--tb=short',
            'tests/test_ui_l19_clear_dialog_base.py::'
            'test_dialog_classes_subclass_base_after_stale_base_swap',
            'tests/test_ui_l19_clear_dialog_base.py::'
            'test_dialog_classes_subclass_base',
            _HELIX_SEED, _CIRCULAR_E2E]
    try:
        done = subprocess.run(args, cwd=repo, env=env, capture_output=True,
                              text=True, timeout=120)
    except subprocess.TimeoutExpired:
        pytest.fail('l19 then helix hung (modal exec on a reloaded class)')
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert '4 passed' in done.stdout, done.stdout[-2000:]
