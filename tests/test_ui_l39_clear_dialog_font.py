"""
tests/test_ui_l39_clear_dialog_font.py
=====================================
Clear-dialog typography: ``dlg.setFont`` reaches the combo and siblings.

A ``ClearDialogBase`` stylesheet that never mentions font-size still
shadows ``QWidget.setFont``, so ``setFont(14 pt)`` never reached the
combo, the form labels, the line edits, the checkbox, or the buttons.
The chrome sheet now writes the dialog's requested font size, and a
``setFont`` wrap re-applies chrome so a later ``setFont`` is written
through. Official 13 px typography is unchanged. Offscreen.

=====  ==============================================  ===========================
id     mutant (product_clear_dialog_base.py)           killed by
=====  ==============================================  ===========================
F1     sheet still has no font-size (main)             ``test_set_font_reaches_*``
F2     font-size is a constant 9 pt / 13 px            ``test_set_font_reaches_*``
F3     no setFont wrap, chrome not re-applied          ``test_set_font_reaches_*``
F4     wrap re-applies but reads font() (sheet size)   ``test_set_font_reaches_*``
F5     font-size only on QDialog#, not descendants     ``test_set_font_reaches_*``
F6     pointSize only; pixelSize path ignored          ``test_set_font_pixel_size_*``
F7     shipped 13 px also rewritten to another size    ``test_shipped_13px_*``
F8     combo closed width ignores the current item     ``test_set_font_14pt_item_fits_*``
F9     wrap policy never WrapAllRows                   ``test_set_font_14pt_*280*``
F10    wrapped rows keep unwrapped height              ``test_wrapped_row_heights_*``
F11    no availableGeometry clamp / scroll             ``test_pattern_frame_on_screen_*``
F12    StyleChange freezes font-size from construct    ``test_live_app_typography_*``
F13    13 px wrap/hints stay after a 26 px pass        ``test_13_26_13_*``
M1     skip wrapped-row floors + height grow           ``test_wrapped_combo_keeps_size_hint_height_*``
M2     drop ``_keep_frame_on_screen``                  ``test_pattern_frame_inside_available_geometry``
M3     always write font-size / freeze chrome          ``test_live_app_typography_*``
M4     ``hysteresis = 0``                              ``test_form_wrap_hysteresis_at_14pt``
F5b    ``_apply_layout_height`` ignores scroll floor   ``test_mw_26px_default_fits_tallest_row_at_dpi_144``
F14    resizeEvent records the unwrapped clamp as      ``test_14pt_280_request_survives_unwrapped_floor``
       ``_user_width`` (349/508/406 at 14 pt/280 on eabbf3e9)
F14s   skip second ``_apply_wrapped_width`` after note  ``test_14pt_280_request_survives_settled_open``
F14t   scroll body uses ``body.sizeHint`` width         ``test_14pt_280_request_survives_unwrapped_floor``
F1r    default-open ``_user_width`` shrinks Linear      ``test_14pt_dpi144_mw_linear_default_open_matches_main``
       scroll-body (508×464 vs main 531×490 at 14 pt /
       DPI 144 / box)
F2n    280 wrap does not cap parked note height         ``test_280_note_stays_inside_available_geometry``
F3r    FontChange/refit stores ``_user_width``          ``test_live_13_26_13_restores_fresh_open_size``
R3h    drop tall ``heightForWidth`` (ignore extra line) ``test_13px_mw_circular_pattern_opens_at_main_size``
=====  ==============================================  ===========================
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, QRect, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QImage  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QCheckBox, QComboBox, QDialogButtonBox, QFormLayout,
    QLabel, QLineEdit, QPushButton, QWidget,
)

from kenforma.ui.product_clear_dialog_base import (  # noqa: E402
    ClearDialogBase, ComboClearDialog, ComboField,
)
from kenforma.ui.product_clear_tolerance_dialog import (  # noqa: E402
    ClearToleranceDialog,
)
from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog  # noqa: E402
from kenforma.ui.product_inside_mate_dialog import InsideMateDialog  # noqa: E402
from kenforma.ui.product_component_linear_pattern_dialog import (  # noqa: E402
    ComponentLinearPatternDialog,
)
from kenforma.ui.product_component_circular_pattern_dialog import (  # noqa: E402
    ComponentCircularPatternDialog,
)
from kenforma.ui.product_fix_component import (  # noqa: E402
    OBJECT_NAME as FC_NAME, TITLE as FC_TITLE,
)
from kenforma.ui.product_delete_feature import (  # noqa: E402
    OBJECT_NAME as DF_NAME, TITLE as DF_TITLE,
)
from kenforma.ui.product_delete_component import (  # noqa: E402
    OBJECT_NAME as DC_NAME, TITLE as DC_TITLE,
)
from kenforma.ui.product_delete_mate import (  # noqa: E402
    OBJECT_NAME as DM_NAME, TITLE as DM_TITLE,
)
from kenforma.ui.product_clear_dimension import (  # noqa: E402
    OBJECT_NAME as CD_NAME, TITLE as CD_TITLE,
)
from kenforma.ui.product_clear_mate_override import (  # noqa: E402
    OBJECT_NAME as MO_NAME, TITLE as MO_TITLE,
)
from kenforma.ui.product_set_material import (  # noqa: E402
    OBJECT_NAME as SM_NAME, TITLE as SM_TITLE,
)


class _Win:
    def __init__(self) -> None:
        self._source = (
            'from kenforma.units import mm, degree\n'
            'from kenforma.part import Part\n'
        )
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        self._last_part = None
        self._mate_result = None
        self._assembly = None
        self._file_path = None


def _combo_dialog(object_name: str, title: str, item: str = 'One', parent=None):
    return ComboClearDialog(
        parent,
        window=_Win(),
        object_name=object_name,
        title=title,
        fields=(ComboField('Item', 'Item', lambda so_far: ((item, 'one'),)),),
        note_fn=lambda selection: '',
        apply_fn=lambda window, selection: None,
        ok_tooltip='ok',
    )


CONSUMERS = (
    ('Clear Tolerance', lambda: ClearToleranceDialog(source='', part=None)),
    ('Clear Datum', lambda: ClearDatumDialog(source='', part=None)),
    ('Inside Mate', lambda: InsideMateDialog(None, window=_Win())),
    ('Component Linear Pattern',
     lambda: ComponentLinearPatternDialog(None, window=_Win())),
    ('Component Circular Pattern',
     lambda: ComponentCircularPatternDialog(None, window=_Win())),
    ('Fix Component', lambda: _combo_dialog(FC_NAME, FC_TITLE)),
    ('Delete Feature', lambda: _combo_dialog(DF_NAME, DF_TITLE)),
    ('Delete Component', lambda: _combo_dialog(DC_NAME, DC_TITLE)),
    ('Delete Mate', lambda: _combo_dialog(DM_NAME, DM_TITLE)),
    ('Clear Dimension', lambda: _combo_dialog(CD_NAME, CD_TITLE)),
    ('Clear Mate Override', lambda: _combo_dialog(MO_NAME, MO_TITLE)),
    ('Set Material', lambda: _combo_dialog(SM_NAME, SM_TITLE)),
)

_CHILD_TYPES = (QComboBox, QLineEdit, QCheckBox, QLabel, QPushButton)
LONG_ITEM = 'Box.top — Flatness 0.05'
_REPO = Path(__file__).resolve().parents[1]


def _seeded_consumers():
    from tests.test_ui_l18_clear_tolerance import BOX_SOURCE, _run

    def tolerance():
        return ClearToleranceDialog(source=BOX_SOURCE, part=_run(BOX_SOURCE))

    def datum():
        return ClearDatumDialog(source=BOX_SOURCE, part=_run(BOX_SOURCE))

    return (
        ('Clear Tolerance', tolerance),
        ('Clear Datum', datum),
        ('Inside Mate', lambda: InsideMateDialog(None, window=_Win())),
        ('Component Linear Pattern',
         lambda: ComponentLinearPatternDialog(None, window=_Win())),
        ('Component Circular Pattern',
         lambda: ComponentCircularPatternDialog(None, window=_Win())),
        ('Fix Component', lambda: _combo_dialog(FC_NAME, FC_TITLE, LONG_ITEM)),
        ('Delete Feature', lambda: _combo_dialog(DF_NAME, DF_TITLE, LONG_ITEM)),
        ('Delete Component', lambda: _combo_dialog(DC_NAME, DC_TITLE, LONG_ITEM)),
        ('Delete Mate', lambda: _combo_dialog(DM_NAME, DM_TITLE, LONG_ITEM)),
        ('Clear Dimension', lambda: _combo_dialog(CD_NAME, CD_TITLE, LONG_ITEM)),
        ('Clear Mate Override', lambda: _combo_dialog(MO_NAME, MO_TITLE, LONG_ITEM)),
        ('Set Material', lambda: _combo_dialog(SM_NAME, SM_TITLE, LONG_ITEM)),
    )


SEED_CONSUMERS = _seeded_consumers()


def _official_13px(qapp):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    qapp.setStyleSheet('')
    set_current_theme(PALETTE_A, settings=None)
    font = QFont(qapp.font())
    font.setPixelSize(13)
    qapp.setFont(font)
    qapp.setStyleSheet(application_stylesheet(PALETTE_A))
    qapp.processEvents()
    return PALETTE_A


def _apply_app_typography(qapp, spec):
    """Real application QSS at ``14pt`` / ``18px`` / ``26px`` / ``13px``."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    font = QFont(qapp.font())
    sheet = application_stylesheet(PALETTE_A)
    if spec.endswith('pt'):
        point = int(spec[:-2])
        font.setPointSize(point)
        sheet = sheet.replace('font-size: 13px;', f'font-size: {point}pt;')
    else:
        pixel = int(spec[:-2])
        font.setPixelSize(pixel)
        sheet = sheet.replace('font-size: 13px;', f'font-size: {pixel}px;')
    qapp.setFont(font)
    qapp.setStyleSheet(sheet)
    qapp.processEvents()
    return PALETTE_A


def _wrapped_min_width(dialog):
    from PyQt6.QtGui import QFontMetrics
    pad = 20
    layout = dialog.layout()
    layout_min = 0
    if layout is not None:
        margins = layout.contentsMargins()
        pad = int(margins.left()) + int(margins.right())
        layout_min = int(layout.totalMinimumSize().width())
    home = getattr(dialog, '_home_geom', None)
    home_w = int(home[0]) if home is not None else 0
    req = int(getattr(dialog, '_user_width', 0) or dialog.width() or 0)
    limit = max(req, 1) + 96
    inner = 0
    for combo in dialog.findChildren(QComboBox):
        closed = getattr(combo, '_closed_width_for_current_text', None)
        if callable(closed):
            item_w = int(closed())
            if (item_w + pad > limit) or (home_w and item_w + pad > home_w):
                continue
            inner = max(inner, item_w)
    for box in dialog.findChildren(QCheckBox):
        full = (box.accessibleName() or box.text() or '').replace('\n', ' ')
        if full:
            box_w = int(QFontMetrics(box.font()).horizontalAdvance(full)) + 28
            if (box_w + pad > limit) or (home_w and box_w + pad > home_w):
                continue
            inner = max(inner, box_w)
    need = inner + pad if inner else 0
    return max(layout_min, need)


def _assert_width_is_max_requested_or_wrapped(dialog, requested=280, slop=2):
    width = int(dialog.width())
    expected = max(requested, _wrapped_min_width(dialog))
    screen = dialog.screen()
    if screen is not None:
        available = int(screen.availableGeometry().width())
        expected = min(expected, available)
    assert width >= requested or width >= expected - slop, (width, requested, expected)
    assert abs(width - expected) <= slop, (width, expected, requested)


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()


def _grab_sha(dialog):
    image = dialog.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    bits = image.bits()
    bits.setsize(image.sizeInBytes())
    return (int(dialog.width()), int(dialog.height()),
            hashlib.sha256(bytes(bits)).hexdigest())


def _row_height_problems(dialog):
    bad = []
    wrapped = False
    for form in dialog.findChildren(QFormLayout):
        if form.rowWrapPolicy() != QFormLayout.RowWrapPolicy.WrapAllRows:
            continue
        wrapped = True
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            label = item.widget() if item is not None else None
            if isinstance(label, QLabel):
                span = max(1, int(label.width()) or int(form.contentsRect().width()))
                hfw = int(label.heightForWidth(span) or 0)
                if hfw > 0 and int(label.height()) != hfw:
                    bad.append(
                        f'label#{label.objectName() or "-"} h={label.height()} hfw={hfw}')
    for widget in dialog.findChildren(QWidget):
        if isinstance(widget, (QComboBox, QLineEdit, QCheckBox)):
            hint = int(widget.sizeHint().height())
            if int(widget.height()) < hint:
                bad.append(
                    f'{widget.__class__.__name__}#{widget.objectName() or "-"} '
                    f'h={widget.height()} hint={hint}')
    return wrapped, bad


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(qapp):
    """Restore app font, sheet, and theme even if a test fails mid-body."""
    from kenforma.ui.theme import current_theme, set_current_theme
    before = (QFont(qapp.font()), qapp.styleSheet(), current_theme())
    yield qapp
    set_current_theme(before[2], settings=None)
    qapp.setFont(before[0])
    qapp.setStyleSheet(before[1])
    qapp.processEvents()


def _typed_children(dialog):
    rows = []
    for widget in dialog.findChildren(QWidget):
        if isinstance(widget, _CHILD_TYPES):
            rows.append(widget)
    return rows


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=[c[0] for c in CONSUMERS])
def test_set_font_reaches_clear_dialog_children(chrome, qapp, name, builder):
    qapp.setStyleSheet('')
    app_font = QFont(qapp.font())
    app_font.setPointSize(9)
    qapp.setFont(app_font)
    qapp.processEvents()
    dialog = builder()
    dialog.show()
    qapp.processEvents()
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    qapp.processEvents()
    children = _typed_children(dialog)
    assert children, f'{name}: no typed children'
    assert any(isinstance(w, QComboBox) for w in children), f'{name}: no combo'
    bad = [w for w in children if w.font().pointSize() != 14]
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not bad, (
        f'{name}: setFont(14 pt) missed '
        + ', '.join(f'{w.__class__.__name__}#{w.objectName() or "-"}='
                    f'{w.font().pointSize()}pt' for w in bad)
    )


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=[c[0] for c in CONSUMERS])
def test_set_font_pixel_size_reaches_clear_dialog_children(chrome, qapp, name, builder):
    qapp.setStyleSheet('')
    app_font = QFont(qapp.font())
    app_font.setPixelSize(13)
    qapp.setFont(app_font)
    qapp.processEvents()
    dialog = builder()
    dialog.show()
    qapp.processEvents()
    font = QFont()
    font.setPixelSize(18)
    dialog.setFont(font)
    qapp.processEvents()
    children = _typed_children(dialog)
    assert children, f'{name}: no typed children'
    bad = [w for w in children if w.font().pixelSize() != 18]
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not bad, (
        f'{name}: setFont(18 px) missed '
        + ', '.join(f'{w.__class__.__name__}#{w.objectName() or "-"}='
                    f'{w.font().pixelSize()}px' for w in bad)
    )


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=[c[0] for c in CONSUMERS])
def test_shipped_13px_clear_dialog_text_is_13(chrome, qapp, name, builder):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme

    qapp.setStyleSheet('')
    set_current_theme(PALETTE_A, settings=None)
    font = QFont(qapp.font())
    font.setPixelSize(13)
    qapp.setFont(font)
    qapp.setStyleSheet(application_stylesheet(PALETTE_A))
    qapp.processEvents()
    dialog = builder()
    dialog.show()
    qapp.processEvents()
    children = _typed_children(dialog)
    assert children, f'{name}: no typed children'
    bad = [w for w in children if w.fontInfo().pixelSize() != 13]
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    assert not bad, (
        f'{name}: shipped 13 px typography drifted '
        + ', '.join(f'{w.__class__.__name__}#{w.objectName() or "-"}='
                    f'{w.fontInfo().pixelSize()}px' for w in bad)
    )


def test_set_font_14pt_clear_tolerance_item_fits_at_280(chrome, qapp):
    """A 14 pt combo keeps the current Clear Tolerance item visible at 280 px.

    Width is max(280, wrapped minimum) under real application QSS — never
    elide the combo item or the Every-on-this-face checkbox.
    """
    from kenforma.ui.product_clear_tolerance import EVERY_ON_FACE_LABEL
    from tests.test_ui_l18_clear_tolerance import BOX_SOURCE, _run
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    _apply_app_typography(qapp, '14pt')
    dialog = ClearToleranceDialog(source=BOX_SOURCE, part=_run(BOX_SOURCE))
    dialog.show()
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    combo = dialog._combo
    text = combo.currentText()
    shown = combo.displayed_text()
    point = combo.font().pointSize()
    hint_h = int(combo.sizeHint().height())
    combo_h = int(combo.height())
    wrap = [form.rowWrapPolicy() for form in dialog.findChildren(QFormLayout)]
    _wrapped, height_bad = _row_height_problems(dialog)
    every = dialog._every
    every_text = every.text()
    _assert_width_is_max_requested_or_wrapped(dialog, 280)
    _close(dialog, qapp)
    assert point == 14, point
    assert text, 'expected a seeded tolerance row'
    assert shown == text, (shown, text)
    assert combo_h >= hint_h, (combo_h, hint_h)
    assert QFormLayout.RowWrapPolicy.WrapAllRows in wrap, wrap
    assert not height_bad, height_bad
    assert every_text.replace('\n', ' ') == EVERY_ON_FACE_LABEL, every_text
    assert '…' not in every_text and '...' not in every_text


def _plain_combo_hint(combo):
    plain = QComboBox()
    plain.setFont(combo.font())
    plain.setMinimumContentsLength(8)
    plain.setSizeAdjustPolicy(combo.sizeAdjustPolicy())
    if combo.currentText():
        plain.addItem(combo.currentText())
    return int(plain.sizeHint().width()), int(plain.minimumSizeHint().width())


@pytest.mark.parametrize('name,builder', SEED_CONSUMERS, ids=[c[0] for c in SEED_CONSUMERS])
def test_shipped_13px_seeded_layout_matches_main(chrome, qapp, name, builder):
    _official_13px(qapp)
    dialog = builder()
    dialog.show()
    dialog.adjustSize()
    qapp.processEvents()
    wraps = []
    inflated = []
    for form in dialog.findChildren(QFormLayout):
        wraps.append(form.rowWrapPolicy())
    for combo in dialog.findChildren(QComboBox):
        hint_w = int(combo.sizeHint().width())
        min_w = int(combo.minimumSizeHint().width())
        plain_hint, plain_min = _plain_combo_hint(combo)
        if hint_w > plain_hint + 2 or min_w > plain_min + 2:
            inflated.append((combo.currentText(), hint_w, plain_hint, min_w, plain_min))
    _close(dialog, qapp)
    if name == 'Clear Datum':
        assert wraps, name
        assert all(w == QFormLayout.RowWrapPolicy.WrapLongRows for w in wraps), wraps
    else:
        assert wraps, name
        assert all(w == QFormLayout.RowWrapPolicy.DontWrapRows for w in wraps), wraps
    assert not inflated, (name, inflated)


@pytest.mark.parametrize('name,builder', SEED_CONSUMERS, ids=[c[0] for c in SEED_CONSUMERS])
def test_13_26_13_equals_fresh_open(chrome, qapp, name, builder):
    _official_13px(qapp)
    fresh = builder()
    fresh.show()
    fresh.adjustSize()
    qapp.processEvents()
    fresh_key = _grab_sha(fresh)
    _close(fresh, qapp)
    dialog = builder()
    dialog.show()
    dialog.adjustSize()
    qapp.processEvents()
    big = QFont()
    big.setPixelSize(26)
    dialog.setFont(big)
    dialog.adjustSize()
    qapp.processEvents()
    small = QFont()
    small.setPixelSize(13)
    dialog.setFont(small)
    _official_13px(qapp)
    dialog.adjustSize()
    qapp.processEvents()
    back_key = _grab_sha(dialog)
    _close(dialog, qapp)
    assert back_key == fresh_key, (name, fresh_key, back_key)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=[c[0] for c in CONSUMERS])
def test_live_app_typography_reaches_open_clear_dialog_children(chrome, qapp, name, builder):
    from kenforma.ui.app import application_stylesheet

    palette = _official_13px(qapp)
    dialog = builder()
    dialog.show()
    qapp.processEvents()
    font = QFont(qapp.font())
    font.setPointSize(14)
    qapp.setFont(font)
    qapp.setStyleSheet(application_stylesheet(palette).replace(
        'font-size: 13px;', 'font-size: 14pt;'))
    qapp.processEvents()
    children = _typed_children(dialog)
    bad = [w for w in children if w.font().pointSize() != 14]
    _close(dialog, qapp)
    assert children, f'{name}: no typed children'
    assert not bad, (
        f'{name}: live 13 px -> 14 pt missed '
        + ', '.join(f'{w.__class__.__name__}#{w.objectName() or "-"}='
                    f'{w.font().pointSize()}pt' for w in bad)
    )


def _seeded_tolerance(qapp):
    from tests.test_ui_l18_clear_tolerance import BOX_SOURCE, _run
    dialog = ClearToleranceDialog(source=BOX_SOURCE, part=_run(BOX_SOURCE))
    dialog.show()
    qapp.processEvents()
    return dialog


def test_wrapped_row_heights_at_14pt_280(chrome, qapp):
    _apply_app_typography(qapp, '14pt')
    dialog = _seeded_tolerance(qapp)
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    combo = dialog._combo
    hint_h = int(combo.sizeHint().height())
    combo_h = int(combo.height())
    wrapped, bad = _row_height_problems(dialog)
    height = int(dialog.height())
    _assert_width_is_max_requested_or_wrapped(dialog, 280)
    _close(dialog, qapp)
    assert combo_h >= hint_h, (combo_h, hint_h)
    assert height > 80, height
    assert wrapped, 'expected WrapAllRows at 14 pt / 280'
    assert not bad, bad


def test_wrapped_row_heights_at_18px_narrow(chrome, qapp):
    _apply_app_typography(qapp, '18px')
    dialog = _seeded_tolerance(qapp)
    font = QFont()
    font.setPixelSize(18)
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    combo = dialog._combo
    hint_h = int(combo.sizeHint().height())
    combo_h = int(combo.height())
    combo_min = int(combo.minimumHeight())
    wrapped, bad = _row_height_problems(dialog)
    height = int(dialog.height())
    _assert_width_is_max_requested_or_wrapped(dialog, 280)
    _close(dialog, qapp)
    assert combo_h >= hint_h, (combo_h, hint_h)
    assert combo_min >= hint_h, (combo_min, hint_h)
    assert height > 80, height
    assert wrapped, 'expected WrapAllRows at 18 px / 280'
    assert not bad, bad


def test_wrapped_row_heights_at_26px_default(chrome, qapp):
    _apply_app_typography(qapp, '26px')
    dialog = _seeded_tolerance(qapp)
    font = QFont()
    font.setPixelSize(26)
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    combo = dialog._combo
    hint_h = int(combo.sizeHint().height())
    combo_h = int(combo.height())
    combo_min = int(combo.minimumHeight())
    wrapped, bad = _row_height_problems(dialog)
    height = int(dialog.height())
    _close(dialog, qapp)
    assert combo_h >= hint_h, (combo_h, hint_h)
    assert combo_min >= hint_h, (combo_min, hint_h)
    assert height > 80, height
    assert wrapped, 'expected WrapAllRows at 26 px / 280'
    assert not bad, bad


@pytest.mark.parametrize('spec,width', (('14pt', 280), ('26px', 280)))
@pytest.mark.parametrize('name,builder', (
    ('Component Linear Pattern',
     lambda: ComponentLinearPatternDialog(None, window=_Win())),
    ('Component Circular Pattern',
     lambda: ComponentCircularPatternDialog(None, window=_Win())),
), ids=['linear', 'circular'])
def test_pattern_frame_inside_available_geometry(chrome, qapp, name, builder, spec, width):
    qapp.setStyleSheet('')
    dialog = builder()
    dialog.show()
    font = QFont()
    if spec.endswith('pt'):
        font.setPointSize(int(spec[:-2]))
    else:
        font.setPixelSize(int(spec[:-2]))
    dialog.setFont(font)
    dialog.resize(width, max(dialog.height(), 220))
    qapp.processEvents()
    screen = dialog.screen()
    assert screen is not None
    available = screen.availableGeometry()
    frame = dialog.frameGeometry()
    buttons = dialog.findChildren(QDialogButtonBox)
    assert buttons, name
    br = buttons[0].rect()
    top_left = buttons[0].mapTo(dialog, br.topLeft())
    button_rect = br.translated(dialog.geometry().topLeft() - dialog.rect().topLeft())
    button_rect.moveTopLeft(dialog.mapToGlobal(top_left))
    _close(dialog, qapp)
    slop = 2
    assert frame.x() + slop >= available.x(), (name, spec, frame, available)
    assert frame.y() + slop >= available.y(), (name, spec, frame, available)
    assert frame.x() + frame.width() <= available.x() + available.width() + slop, (
        name, spec, frame, available)
    assert frame.y() + frame.height() <= available.y() + available.height() + slop, (
        name, spec, frame, available)
    assert button_rect.y() + button_rect.height() <= available.y() + available.height() + slop, (
        name, spec, button_rect, available)


@pytest.mark.parametrize('spec', ('18px', '26px'))
def test_wrapped_combo_keeps_size_hint_height(chrome, qapp, spec):
    """M1: wrapped combo height and min-height stay at sizeHint."""
    _apply_app_typography(qapp, spec)
    dialog = _seeded_tolerance(qapp)
    font = QFont()
    if spec.endswith('pt'):
        font.setPointSize(int(spec[:-2]))
    else:
        font.setPixelSize(int(spec[:-2]))
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    combo = dialog._combo
    hint = int(combo.sizeHint().height())
    height = int(combo.height())
    floor = int(combo.minimumHeight())
    _close(dialog, qapp)
    assert height >= hint, (spec, height, hint)
    assert floor >= hint, (spec, floor, hint)


def test_form_wrap_hysteresis_at_14pt(chrome, qapp):
    """M4: wrap and unwrap are separated by more than 1 px."""
    _apply_app_typography(qapp, '14pt')
    dialog = _seeded_tolerance(qapp)
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    qapp.processEvents()
    wrap = QFormLayout.RowWrapPolicy.WrapAllRows
    keep = QFormLayout.RowWrapPolicy.DontWrapRows

    def policy():
        forms = dialog.findChildren(QFormLayout)
        return forms[0].rowWrapPolicy() if forms else None

    wrap_at = unwrap_at = None
    start, stop = 520, 240
    for width in range(start, stop - 1, -1):
        dialog.resize(width, max(dialog.height(), 80))
        qapp.processEvents()
        if policy() == wrap:
            wrap_at = width
            break
    assert wrap_at is not None, 'never wrapped on the way down'
    for width in range(wrap_at, start + 1):
        dialog.resize(width, max(dialog.height(), 80))
        qapp.processEvents()
        if policy() == keep:
            unwrap_at = width
            break
    _close(dialog, qapp)
    assert unwrap_at is not None, 'never unwrapped on the way up'
    assert unwrap_at - wrap_at >= 8, (wrap_at, unwrap_at)


@pytest.mark.parametrize('name,builder', (
    ('Component Linear Pattern',
     lambda: ComponentLinearPatternDialog(None, window=_Win())),
    ('Component Circular Pattern',
     lambda: ComponentCircularPatternDialog(None, window=_Win())),
), ids=['linear', 'circular'])
def test_pattern_scrolled_viewport_shows_tallest_row(chrome, qapp, name, builder):
    """F5: after _scroll_body the viewport is at least the tallest row."""
    _apply_app_typography(qapp, '26px')
    dialog = builder()
    dialog.show()
    font = QFont()
    font.setPixelSize(26)
    dialog.setFont(font)
    dialog.resize(280, 80)
    qapp.processEvents()
    available = dialog.screen().availableGeometry()
    scroll = getattr(dialog, '_body_scroll', None)
    tallest = 1
    for widget in dialog.findChildren(QWidget):
        if isinstance(widget, (QComboBox, QLineEdit, QCheckBox, QLabel)):
            if widget is getattr(dialog, '_note', None):
                continue
            tallest = max(tallest, int(widget.sizeHint().height()),
                          int(widget.height()))
    if scroll is None:
        _close(dialog, qapp)
        if int(available.height()) > 600:
            return
        raise AssertionError(f'{name}: expected a body scroller at 26 px / 280')
    viewport = scroll.viewport()
    body = scroll.widget()
    vp_h = int(viewport.height())
    fields = []
    for cls in (QComboBox, QLineEdit):
        fields.extend(
            w for w in dialog.findChildren(cls)
            if w.isVisible() and w.isEnabled())
    if fields:
        fields[0].setFocus()
        qapp.processEvents()
        for _ in range(min(6, len(fields))):
            QTest.keyClick(qapp.focusWidget() or dialog, Qt.Key.Key_Tab)
            qapp.processEvents()
            focused = dialog.focusWidget()
            if focused is None or body is None or not body.isAncestorOf(focused):
                continue
            top_left = focused.mapTo(viewport, focused.rect().topLeft())
            mapped = focused.rect().translated(top_left)
            assert viewport.rect().intersects(mapped), (
                name, focused.objectName() or focused.__class__.__name__,
                mapped, viewport.rect())
    _close(dialog, qapp)
    assert vp_h >= tallest, (name, vp_h, tallest, available)


def _button_global_rect(dialog):
    buttons = dialog.findChildren(QDialogButtonBox)
    assert buttons, dialog.objectName()
    box = buttons[0]
    br = box.rect()
    top_left = box.mapTo(dialog, br.topLeft())
    button_rect = br.translated(
        dialog.geometry().topLeft() - dialog.rect().topLeft())
    button_rect.moveTopLeft(dialog.mapToGlobal(top_left))
    return box, button_rect


@pytest.mark.parametrize('name,builder', SEED_CONSUMERS, ids=[c[0] for c in SEED_CONSUMERS])
def test_default_width_26px_window_fits_tallest_row(chrome, qapp, name, builder):
    """F5 residual: 26 px default width must not collapse the window."""
    _apply_app_typography(qapp, '26px')
    dialog = builder()
    dialog.show()
    font = QFont()
    font.setPixelSize(26)
    dialog.setFont(font)
    qapp.processEvents()
    available = dialog.screen().availableGeometry()
    tallest = 1
    for widget in dialog.findChildren(QWidget):
        if isinstance(widget, (QComboBox, QLineEdit, QCheckBox)):
            tallest = max(tallest, int(widget.sizeHint().height()),
                          int(widget.height()))
    box, button_rect = _button_global_rect(dialog)
    window_h = int(dialog.height())
    btn_h = int(box.sizeHint().height())
    frame = dialog.frameGeometry()
    _close(dialog, qapp)
    slop = 2
    assert window_h >= tallest + btn_h, (
        name, window_h, tallest, btn_h, available)
    assert button_rect.y() + slop >= available.y(), (
        name, button_rect, available)
    assert button_rect.y() + button_rect.height() <= (
        available.y() + available.height() + slop), (name, button_rect, available)
    assert frame.y() + frame.height() <= available.y() + available.height() + slop, (
        name, frame, available)
    assert frame.x() + frame.width() <= available.x() + available.width() + slop, (
        name, frame, available)


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>{cache}</cachedir>
</fontconfig>
"""


def _write_dejavu_conf(tmp_path):
    cache = tmp_path / 'fc-dejavu-only-l39-190'
    cache.mkdir(parents=True, exist_ok=True)
    conf = tmp_path / 'dejavu-only.conf'
    conf.write_text(DEJAVU_CONF.format(cache=cache), encoding='utf-8')
    return conf


def _relaunch_at_dpi(dpi, nodeid, *, fontconfig=None):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if fontconfig is not None:
        env['FONTCONFIG_FILE'] = str(fontconfig)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(_REPO), env=env, capture_output=True, text=True, timeout=240)
    out = (proc.stdout or '') + (proc.stderr or '')
    assert proc.returncode == 0, out[-4000:]


_F5B_MW_BUILDERS = (
    ('Component Linear Pattern',
     lambda win: ComponentLinearPatternDialog(win, window=_Win())),
    ('Component Circular Pattern',
     lambda win: ComponentCircularPatternDialog(win, window=_Win())),
)


def test_mw_26px_default_fits_tallest_row_at_dpi_144(
        chrome, qapp, tmp_path, monkeypatch):
    """F5b: MW-parented 26 px default at DPI 144 / 533×533 stays tall.

    Reverting ``max(height, floor)`` in ``_apply_layout_height`` collapses
    Linear/Circular to 531×54 on a real KenformaMainWindow. Stub-parent
    ``test_default_width_26px_window_fits_tallest_row`` does not catch it.
    """
    if _process_dpi() != 144:
        _relaunch_at_dpi(
            144,
            'tests/test_ui_l39_clear_dialog_font.py::'
            'test_mw_26px_default_fits_tallest_row_at_dpi_144')
        return
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    _apply_app_typography(qapp, '26px')
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l39_f5b.ini'), QSettings.Format.IniFormat))
    with without_gl():
        win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        for name, builder in _F5B_MW_BUILDERS:
            dialog = builder(win)
            dialog.show()
            font = QFont()
            font.setPixelSize(26)
            dialog.setFont(font)
            qapp.processEvents()
            available = dialog.screen().availableGeometry()
            assert available.height() <= 600, (
                name, available, 'expected 533-class available at DPI 144')
            tallest = 1
            for widget in dialog.findChildren(QWidget):
                if isinstance(widget, (QComboBox, QLineEdit, QCheckBox)):
                    tallest = max(tallest, int(widget.sizeHint().height()),
                                  int(widget.height()))
            box, _button_rect = _button_global_rect(dialog)
            window_h = int(dialog.height())
            window_w = int(dialog.width())
            btn_h = int(box.sizeHint().height())
            _close(dialog, qapp)
            assert window_h >= tallest + btn_h, (
                name, window_w, window_h, tallest, btn_h, available)
            assert window_h > 80, (
                name, window_w, window_h,
                'collapsed to the 54 px strip under the F5b revert')
    finally:
        dispose_window(win)


_LIVE_MW_CASES = (
    ('Component Linear Pattern',
     lambda win: ComponentLinearPatternDialog(win, window=_Win())),
    ('Inside Mate',
     lambda win: InsideMateDialog(win, window=_Win())),
    ('Fix Component',
     lambda win: _combo_dialog(FC_NAME, FC_TITLE, parent=win)),
)


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _live_chrome(qapp, spec):
    """Application QSS at ``13px`` / ``26px``, matching l39 font-change shrink."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    font = QFont(qapp.font().family())
    if spec.endswith('px'):
        font.setPixelSize(int(spec[:-2]))
    else:
        font.setPointSize(int(spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;', f'font-size: {spec};'))
    _settle(qapp)


@pytest.mark.parametrize('family', ('box', 'dejavu'))
@pytest.mark.parametrize('name,builder', _LIVE_MW_CASES, ids=[c[0] for c in _LIVE_MW_CASES])
def test_live_13_26_13_restores_fresh_open_size(
        chrome, qapp, tmp_path, monkeypatch, request, name, builder, family):
    """F3r: MW-parented live 13→26→13 restores a fresh 13 px open.

    F1/F2 treated a FontChange grow as a user resize, so a 1400×900
    QSS MainWindow restore stuck at the 26 px width (Linear 440×368
    vs fresh 376×386 on e3de0bc8). Box: size identity. DejaVu:
    pixel-SHA identity. ``_user_width`` stays unset through the trip.
    """
    from kenforma.ui.mainwindow import KenformaMainWindow
    from PyQt6.QtCore import QSettings
    from ._ui_window import dispose_window, without_gl

    dejavu = bool(os.environ.get('FONTCONFIG_FILE'))
    if family == 'dejavu' and not dejavu:
        _relaunch_at_dpi(
            _process_dpi(), request.node.nodeid,
            fontconfig=_write_dejavu_conf(tmp_path))
        return
    if family == 'box' and dejavu:
        pytest.skip('DejaVu cell')

    _live_chrome(qapp, '13px')
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / f'l39_f3r_{name}_{family}.ini'),
            QSettings.Format.IniFormat))
    with without_gl():
        win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    _settle(qapp)
    try:
        fresh = builder(win)
        fresh.show()
        _settle(qapp)
        fresh_size = (int(fresh.width()), int(fresh.height()))
        fresh_sha = _grab_sha(fresh)
        _close(fresh, qapp)

        dialog = builder(win)
        dialog.show()
        _settle(qapp)
        open_size = (int(dialog.width()), int(dialog.height()))
        _live_chrome(qapp, '26px')
        mid_user = getattr(dialog, '_user_width', None)
        _live_chrome(qapp, '13px')
        back_size = (int(dialog.width()), int(dialog.height()))
        back_sha = _grab_sha(dialog)
        back_user = getattr(dialog, '_user_width', None)
        _close(dialog, qapp)
    finally:
        dispose_window(win)

    assert open_size == fresh_size, (name, family, open_size, fresh_size)
    assert not mid_user, (name, family, mid_user, back_size, fresh_size)
    assert not back_user, (name, family, back_user, back_size, fresh_size)
    if family == 'dejavu':
        assert back_sha == fresh_sha, (
            name, family, back_size, fresh_size, back_sha[2][:16],
            fresh_sha[2][:16])
    else:
        assert back_size == fresh_size, (name, family, back_size, fresh_size)


def _drop_tall_height_for_width(self, widget, width: int) -> int:
    """R3 HIGH residual: ignore heightForWidth when it is a line taller."""
    from PyQt6.QtGui import QFontMetrics

    span = max(int(width), 1)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    metrics = QFontMetrics(widget.font())
    bounds = metrics.boundingRect(0, 0, span, 10000, flags, widget.text())
    hfw = int(widget.heightForWidth(span) or 0)
    bounds_h = int(bounds.height())
    line = max(1, int(metrics.lineSpacing()))
    if hfw > bounds_h + line // 2:
        return max(bounds_h, 0)
    return max(hfw, bounds_h, 0)


def _main_rule_note_height(note, width=None):
    """Main's ``note_needed_height``: max(heightForWidth, boundingRect).

    Measure the live label the way main does — do not zero
    ``minimumHeight`` or wrap-toggle. After ``_fit_note``,
    ``heightForWidth`` reports at least the fitted min, which is
    how 13 px Circular Pattern opens at main's extra-line height
    (314×72 on box fonts, 262×45 on DejaVu).
    """
    from PyQt6.QtGui import QFontMetrics

    span = max(int(width if width is not None else note.width()), 1)
    flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                | Qt.AlignmentFlag.AlignTop)
    metrics = QFontMetrics(note.font())
    bounds = metrics.boundingRect(0, 0, span, 10000, flags, note.text())
    hfw = int(note.heightForWidth(span) or 0)
    bounds_h = int(bounds.height())
    return max(hfw, bounds_h, 0), hfw, bounds_h, span


def _expected_main_open_size(dialog):
    """Dialog size if the note used main's live ``note_needed_height``."""
    note = dialog._note
    expected_note_h, hfw, bounds_h, span = _main_rule_note_height(
        note, note.width())
    chrome = int(dialog.height()) - int(note.height())
    expected_size = (int(dialog.width()), chrome + expected_note_h)
    expected_note = (int(note.width()), expected_note_h)
    return expected_size, expected_note, hfw, bounds_h, span


def _mw_circular_pattern_open_metrics(qapp, win):
    dialog = ComponentCircularPatternDialog(win, window=_Win())
    dialog.show()
    qapp.processEvents()
    size = (int(dialog.width()), int(dialog.height()))
    note = dialog._note
    note_size = (int(note.width()), int(note.height()))
    was_fitting = getattr(dialog, '_fitting', False)
    dialog._fitting = True
    try:
        expected_size, expected_note, hfw, bounds_h, span = (
            _expected_main_open_size(dialog))
        needed = int(dialog.note_needed_height(span))
        dropped = int(_drop_tall_height_for_width(dialog, note, span))
    finally:
        dialog._fitting = was_fitting
    _close(dialog, qapp)
    return (size, note_size, expected_size, expected_note,
            hfw, bounds_h, needed, dropped)


class _TallHfwLabel(QLabel):
    """QLabel whose heightForWidth is a whole extra line above bounds."""

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        from PyQt6.QtGui import QFontMetrics

        span = max(int(width), 1)
        flags = int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft
                    | Qt.AlignmentFlag.AlignTop)
        metrics = QFontMetrics(self.font())
        bounds = metrics.boundingRect(0, 0, span, 10000, flags, self.text())
        return int(bounds.height()) + max(1, int(metrics.lineSpacing()))


def _drop_helper_on_tall_hfw(font):
    """Product vs drop on a label whose hfw is a whole line taller."""
    probe = _TallHfwLabel(
        '1 is the first copy, not the seed. Leave empty to keep every '
        'copy. Total sweep. Empty or 360 = a full circle.')
    probe.setWordWrap(True)
    probe.setFont(font)
    span = 314
    honor = int(ClearDialogBase._wrapped_text_height(None, probe, span))
    dropped = int(_drop_tall_height_for_width(None, probe, span))
    probe.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    return honor, dropped


def test_13px_mw_circular_pattern_opens_at_main_size(
        chrome, qapp, tmp_path, monkeypatch):
    """13 px MW-parented Circular Pattern matches main's live size.

    Expected size is computed from main's ``note_needed_height`` for the
    live font: max(QLabel.heightForWidth(w), boundingRect height). No
    pixel literals. A mutant that drops hfw fails wherever hfw > bounds;
    where hfw == bounds the live mutant is a no-op and the synthetic
    extra-line probe still fails the helper.
    """
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    _official_13px(qapp)
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l39_circular.ini'), QSettings.Format.IniFormat))
    with without_gl():
        win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        (size, note_size, expected_size, expected_note, hfw, bounds_h,
         needed, dropped) = _mw_circular_pattern_open_metrics(qapp, win)
        honor = max(hfw, bounds_h)
        assert needed == honor, (
            size, note_size, expected_size, needed, honor, hfw, bounds_h)
        assert abs(note_size[1] - expected_note[1]) <= 1, (
            size, note_size, expected_note, hfw, bounds_h)
        assert abs(size[1] - expected_size[1]) <= 1, (
            size, expected_size, note_size, expected_note, hfw, bounds_h)
        assert size[0] == expected_size[0], (size, expected_size)
        assert abs(note_size[0] - expected_note[0]) <= 1, (
            note_size, expected_note)
        (size2, note_size2, expected_size2, expected_note2,
         *_) = _mw_circular_pattern_open_metrics(qapp, win)
        assert (size, note_size) == (size2, note_size2), (
            size, note_size, size2, note_size2)
        assert expected_size2 == expected_size, (expected_size, expected_size2)
        probe_honor, probe_drop = _drop_helper_on_tall_hfw(qapp.font())
        with pytest.raises(AssertionError):
            assert probe_drop == probe_honor, (
                'drop-hfw helper must differ from max(hfw, bounds) on a '
                f'label whose hfw is a whole extra line; {probe_drop} vs '
                f'{probe_honor}')
        if hfw > bounds_h:
            monkeypatch.setattr(
                ClearDialogBase, '_wrapped_text_height',
                _drop_tall_height_for_width)
            (m_size, m_note, m_expected, m_expected_note, m_hfw, m_bounds,
             m_needed, m_dropped) = _mw_circular_pattern_open_metrics(
                 qapp, win)
            with pytest.raises(AssertionError):
                assert abs(m_note[1] - expected_note[1]) <= 1, (
                    m_size, m_note, expected_note, m_hfw, m_bounds,
                    m_needed, m_dropped)
                assert abs(m_size[1] - expected_size[1]) <= 1, (
                    m_size, expected_size, m_note, expected_note)
                assert m_needed == honor, (m_needed, honor, m_dropped)
        else:
            assert hfw == bounds_h, (
                f'live note hfw == bounds ({hfw}); drop-hfw mutant is a '
                f'no-op on this font (dialog {size}, note {note_size})')
    finally:
        dispose_window(win)


_FLOOR_CASES = tuple(
    c for c in SEED_CONSUMERS
    if c[0] in ('Inside Mate', 'Component Linear Pattern',
                'Component Circular Pattern'))


@pytest.mark.parametrize('name,builder', _FLOOR_CASES, ids=[c[0] for c in _FLOOR_CASES])
def test_14pt_280_request_survives_unwrapped_floor(chrome, qapp, name, builder):
    """F14: resize(280) under the unwrapped floor keeps 280 as the request.

    Qt clamps the resize to the unwrapped SetMinimumSize floor before the
    resizeEvent, so the clamp (Inside Mate 349, Linear 508, Circular 406
    on eabbf3e9 at 14 pt) was stored as ``_user_width`` and the wrapped
    dialog stayed that wide.
    """
    _apply_app_typography(qapp, '14pt')
    dialog = builder()
    dialog.show()
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    qapp.processEvents()
    dialog.resize(280, 80)
    qapp.processEvents()
    width = int(dialog.width())
    user = int(getattr(dialog, '_user_width', 0) or 0)
    need = int(dialog._wrapped_item_need())
    _close(dialog, qapp)
    slop = 2
    assert user == 280, (name, user, width)
    assert abs(width - max(280, need)) <= slop, (name, width, need)
    assert width <= 280 + 96, (name, width, need)


@pytest.mark.parametrize('name,builder', _FLOOR_CASES, ids=[c[0] for c in _FLOOR_CASES])
def test_14pt_280_request_survives_settled_open(chrome, qapp, name, builder):
    """F14s: a settled 14 pt open then resize(280) keeps max(280, need).

    The short-event F14 pin misses Linear: after ~10 events the wrapped
    layout minimum sticks at 362 (need 189 on box / DPI 96) until a
    second ``_apply_wrapped_width``.
    """
    _apply_app_typography(qapp, '14pt')
    dialog = builder()
    dialog.show()
    font = QFont()
    font.setPointSize(14)
    dialog.setFont(font)
    for _ in range(10):
        qapp.processEvents()
    dialog.resize(280, 80)
    qapp.processEvents()
    width = int(dialog.width())
    user = int(getattr(dialog, '_user_width', 0) or 0)
    need = int(dialog._wrapped_item_need())
    _close(dialog, qapp)
    slop = 2
    assert user == 280, (name, user, width)
    assert abs(width - max(280, need)) <= slop, (name, width, need)
    assert width <= 280 + 96, (name, width, need)


def _mapped_rect(widget, dialog):
    rect = widget.rect()
    return QRect(widget.mapTo(dialog, rect.topLeft()), rect.size())


def _button_body_overlap_area(dialog):
    """Button box ∩ scrolled viewport. The body widget is taller than
    the viewport (that is the point of scrolling); mapping it into
    dialog coords is not a visible overlap.
    """
    buttons = dialog._button_box()
    if buttons is None:
        return 0
    btn = _mapped_rect(buttons, dialog)
    scroll = getattr(dialog, '_body_scroll', None)
    if scroll is None:
        return 0
    view = scroll.viewport() if scroll.viewport() is not None else scroll
    inter = btn.intersected(_mapped_rect(view, dialog))
    return int(inter.width()) * int(inter.height())


def _form_label_xs(dialog):
    xs = []
    for form in dialog.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            label = item.widget() if item is not None else None
            if isinstance(label, QLabel) and label.isVisible():
                xs.append(int(label.mapTo(dialog, label.rect().topLeft()).x()))
    return xs


def test_14pt_dpi144_mw_linear_default_open_matches_main(
        chrome, qapp, tmp_path, monkeypatch):
    """F1r: MW Linear 14 pt / DPI 144 default open matches main.

    r1's scroll-body hook treated the default-open ``_user_width`` (508)
    as a shrink request, so the real window opened at 508×464 with the
    button box over the body and clipped form labels. Main is 531×490,
    no overlap. Fail-on-86aa73e9: overlap area 16252 and width 508.
    """
    if _process_dpi() != 144:
        _relaunch_at_dpi(
            144,
            'tests/test_ui_l39_clear_dialog_font.py::'
            'test_14pt_dpi144_mw_linear_default_open_matches_main')
        return
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    _apply_app_typography(qapp, '14pt')
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l39_f1r.ini'), QSettings.Format.IniFormat))
    with without_gl():
        win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        dialog = ComponentLinearPatternDialog(win, window=_Win())
        dialog.show()
        font = QFont()
        font.setPointSize(14)
        dialog.setFont(font)
        qapp.processEvents()
        available = dialog.screen().availableGeometry()
        assert available.height() <= 600, (
            available, 'expected 533-class available at DPI 144')
        max_w, max_h = dialog._available_client_size()
        size = (int(dialog.width()), int(dialog.height()))
        user = getattr(dialog, '_user_width', None)
        overlap = _button_body_overlap_area(dialog)
        labels = _form_label_xs(dialog)
        root = dialog.layout()
        margin = int(root.contentsMargins().left()) if root is not None else 10
        _close(dialog, qapp)
        # Default open is not a user resize; r1 stored 508 here.
        assert not user, (user, size, max_w, max_h)
        assert overlap == 0, (overlap, size, user)
        assert labels, size
        slop = 2
        assert min(labels) + slop >= margin, (labels, margin, size)
        if size[0] < int(max_w) - slop:
            # Unscrolled DejaVu cells stay below available; the r1
            # box regression is the scrolled 508-vs-531 shrink.
            return
        assert abs(size[0] - int(max_w)) <= slop, (size, max_w, max_h)
        assert size[1] <= int(max_h) + slop, (size, max_w, max_h)
    finally:
        dispose_window(win)


def test_280_note_stays_inside_available_geometry(chrome, qapp):
    """F2n: a 280-wide parked note stays inside availableGeometry.

    Inside Mate at 26 px / 280 is short enough not to pre-scroll
    (541 on this box). NEED_TWO_PARTS then wraps to 961 on r1, past
    800×800, because ``_fit_note`` never capped. Linear 14 pt 280
    already body-scrolls here, so it would not kill r1. Cap only when
    ``_user_width`` is a real request; a default-open cap stretched
    Linear to 531×531. Width stays max(280, need).
    """
    from kenforma.ui.product_inside_mate import NEED_TWO_PARTS

    _apply_app_typography(qapp, '26px')
    dialog = InsideMateDialog(None, window=_Win())
    dialog.show()
    font = QFont()
    font.setPixelSize(26)
    dialog.setFont(font)
    qapp.processEvents()
    dialog.resize(280, 80)
    qapp.processEvents()
    dialog.set_status(NEED_TWO_PARTS)
    qapp.processEvents()
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    dialog.move(
        available.x() + available.width() - frame.width(),
        available.y() + available.height() - frame.height())
    qapp.processEvents()
    frame = dialog.frameGeometry()
    width = int(dialog.width())
    user = int(getattr(dialog, '_user_width', 0) or 0)
    need = int(dialog._wrapped_item_need())
    note = getattr(dialog, '_note', None)
    needed = int(dialog.note_needed_height()) if note is not None else 0
    note_h = int(note.height()) if note is not None else 0
    note_min = int(note.minimumHeight()) if note is not None else 0
    scroll = getattr(dialog, '_body_scroll', None) or getattr(
        dialog, '_note_scroll', None)
    bar = scroll.verticalScrollBar() if scroll is not None else None
    slop = 2
    _close(dialog, qapp)
    assert user == 280, (user, width)
    assert abs(width - max(280, need)) <= slop, (width, need)
    assert frame.x() + slop >= available.x(), (frame, available)
    assert frame.y() + slop >= available.y(), (frame, available)
    assert frame.x() + frame.width() <= available.x() + available.width() + slop, (
        frame, available)
    assert frame.y() + frame.height() <= available.y() + available.height() + slop, (
        frame, available)
    assert note is not None and needed > 0, (note_h, needed)
    if note_h + slop < needed:
        assert scroll is not None, (note_h, note_min, needed)
        assert max(note_h, note_min) + slop >= needed, (note_h, note_min, needed)
        content_h = int(scroll.widget().height()) if scroll.widget() is not None else 0
        vp_h = int(scroll.viewport().height()) if scroll.viewport() is not None else 0
        assert (bar is not None and int(bar.maximum()) > 0) or content_h > vp_h, (
            note_h, needed, content_h, vp_h,
            None if bar is None else int(bar.maximum()))
    else:
        assert note_h + slop >= needed, (note_h, needed)
