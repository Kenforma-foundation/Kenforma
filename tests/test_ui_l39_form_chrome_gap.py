"""Feature dialogs: form label gaps grow with the chrome font (#4128 M1).

QFormLayout's label-to-field gap is the style's fixed pixel count, so at
26 px Edit Sweep's ``Length (mm)`` sat 6 px from its field while Reference
Geometry (#4128) used 12. kenforma.ui.form_gap.follow_chrome_gap applies
the chrome rule max(gap, round(px * gap / 13)) to every form in these
dialogs; at 13 px the forms are not touched (pixel-identical to main).

Real KenformaMainWindow at 1400x900 under application_stylesheet() with
its ``font-size: 13px;`` token replaced, as official typography sets it.
"""

from __future__ import annotations

import importlib
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt                                   # noqa: E402

require_qt('PyQt6.QtWidgets')

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtGui import QFont, QPalette                       # noqa: E402
from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication, QFormLayout, QLabel, QWidget,
)

SIZES = ('13px', '14pt', '26px')
# 11 px: the gap never drops below the form's own.
SWEEP_SIZES = ('11px',) + SIZES


def chrome_form_gap(gap, px):
    """The chrome rule (as #4128): unchanged at 13 px, never below ``gap``."""
    return max(gap, round(px * gap / 13))


def _loft_options(parent):
    from kenforma.ui.product_loft_options import LoftAdvancedSnapshot
    from kenforma.ui.product_loft_options_dialog import LoftOptionsDialog
    snap = LoftAdvancedSnapshot(
        name='Duct', call_kind='loft', sketches=('s0', 's1'))
    return LoftOptionsDialog(parent, snapshot=snap,
                             live_sketches=('s0', 's1'))


def _plain(module, cls, **kw):
    def make(parent):
        return getattr(importlib.import_module(module), cls)(parent, **kw)
    return make


def _sweep_place(parent):
    from kenforma.ui.sweep_dialog import SweepPlaceDialog
    place = SweepPlaceDialog(parent)
    place._build()
    return place._dialog


U = 'kenforma.ui.'
DIALOGS = {
    'boundary': _plain(U + 'boundary_dialog', 'BoundaryDialog'),
    'chamfer': _plain(U + 'chamfer_dialog', 'ChamferDialog'),
    'delete_face': _plain(U + 'delete_face_dialog', 'DeleteFaceDialog'),
    'draft': _plain(U + 'draft_dialog', 'DraftDialog'),
    'extrude': _plain(U + 'extrude_dialog', 'ExtrudeDialog'),
    'fillet': _plain(U + 'fillet_dialog', 'FilletDialog'),
    'hole': _plain(U + 'hole_dialog', 'HoleDialog'),
    'loft': _plain(U + 'loft_dialog', 'LoftDialog'),
    'mirror': _plain(U + 'mirror_dialog', 'MirrorDialog'),
    'offset_face': _plain(U + 'offset_face_dialog', 'OffsetFaceDialog'),
    'pattern_linear': _plain(U + 'pattern_dialog', 'PatternLinearDialog'),
    'pattern_circular': _plain(U + 'pattern_dialog',
                               'PatternCircularDialog'),
    'pattern_curve': _plain(U + 'pattern_dialog', 'PatternCurveDialog'),
    'pattern_sketch': _plain(U + 'pattern_dialog', 'PatternSketchDialog'),
    'pattern_fill': _plain(U + 'pattern_dialog', 'PatternFillDialog'),
    'clear_datum': _plain(U + 'product_clear_datum_dialog',
                          'ClearDatumDialog'),
    'clear_tolerance': _plain(U + 'product_clear_tolerance_dialog',
                              'ClearToleranceDialog'),
    'face_moves': _plain(U + 'product_face_moves_dialog', 'FaceMovesDialog'),
    'library': _plain(U + 'product_library_dialog', 'ProductLibraryDialog'),
    'loft_options': _loft_options,
    'revolve_create': _plain(U + 'product_revolve_dialog',
                             'RevolveCreateDialog'),
    'revolve': _plain(U + 'revolve_dialog', 'RevolveDialog'),
    'sketch_corner': _plain(U + 'sketch_corner_dialog', 'SketchCornerDialog',
                            kind='fillet', distance_m=0.002),
    'sketch_offset': _plain(U + 'sketch_offset_dialog',
                            'OffsetEntitiesDialog', distance_m=0.002,
                            side='inward'),
    'sketch_text': _plain(U + 'sketch_text_dialog', 'SketchTextDialog'),
    'sweep': _plain(U + 'sweep_dialog', 'SweepDialog'),
    'sweep_place': _sweep_place,
    'thicken': _plain(U + 'thicken_dialog', 'ThickenDialog'),
    'wrap': _plain(U + 'wrap_dialog', 'WrapDialog'),
}
# Modules whose follow_chrome_gap the 13 px identity check switches off.
MODULES = sorted({
    'boundary_dialog', 'chamfer_dialog', 'delete_face_dialog',
    'draft_dialog', 'extrude_dialog', 'fillet_dialog', 'hole_dialog',
    'loft_dialog', 'mirror_dialog', 'offset_face_dialog', 'pattern_dialog',
    'product_clear_datum_dialog', 'product_clear_tolerance_dialog',
    'product_face_moves_dialog', 'product_library_dialog',
    'product_loft_options_dialog', 'product_revolve_dialog',
    'revolve_dialog', 'sketch_corner_dialog', 'sketch_offset_dialog',
    'sketch_text_dialog', 'sweep_dialog', 'thicken_dialog', 'wrap_dialog',
})


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def window(qapp, tmp_path_factory):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window, without_gl

    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    ini = str(tmp_path_factory.mktemp('l39_form_gap') / 'settings.ini')
    original = KenformaMainWindow._settings
    KenformaMainWindow._settings = lambda self: QSettings(
        ini, QSettings.Format.IniFormat)
    try:
        with without_gl():
            built = KenformaMainWindow()
        built._auto_run_cb.setChecked(False)
        built.resize(1400, 900)
        built.show()
        qapp.processEvents()
        yield built
    finally:
        KenformaMainWindow._settings = original
        if 'built' in locals():
            dispose_window(built)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _settle(qapp):
    """A spacing change relays the form on the next pass of the loop."""
    qapp.processEvents()
    qapp.processEvents()


def _chrome(qapp, font_spec):
    """The application QSS at ``font_spec``, as official typography sets it."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme

    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    probe = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        probe.setPixelSize(int(font_spec[:-2]))
    else:
        probe.setPointSize(int(font_spec[:-2]))
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    qapp.setFont(probe)
    _settle(qapp)


def _style_gap(qapp):
    """The style's own label gap (what main uses at every size)."""
    host = QWidget()
    form = QFormLayout(host)
    form.addRow('Kind', QLabel('x'))
    gap = form.horizontalSpacing()
    host.deleteLater()
    qapp.processEvents()
    return gap


def _open(qapp, window, key):
    dialog = DIALOGS[key](window)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(qapp, dialog):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _forms(dialog):
    forms = dialog.findChildren(QFormLayout)
    assert forms
    return forms


def _frame(dialog):
    """Dialog size plus every form row's label and field rects."""
    rows = [dialog.size()]
    for form in _forms(dialog):
        for row in range(form.rowCount()):
            for role in (QFormLayout.ItemRole.LabelRole,
                         QFormLayout.ItemRole.FieldRole):
                item = form.itemAt(row, role)
                if item is not None:
                    rows.append(item.geometry())
    return rows


def _without_helper(monkeypatch):
    """Main's behaviour: every form keeps the gap Qt gives it."""
    for name in MODULES:
        module = importlib.import_module('kenforma.ui.' + name)
        monkeypatch.setattr(module, 'follow_chrome_gap',
                            lambda form, host: None, raising=False)


@pytest.mark.parametrize('font_spec', SIZES)
@pytest.mark.parametrize('key', sorted(DIALOGS))
def test_every_form_gap_follows_the_chrome_font(qapp, window, key,
                                                font_spec, monkeypatch):
    _chrome(qapp, font_spec)
    dialog = _open(qapp, window, key)
    try:
        px = dialog.fontInfo().pixelSize()
        gaps = [form.horizontalSpacing() for form in _forms(dialog)]
        frame = _frame(dialog)
    finally:
        _close(qapp, dialog)
    with monkeypatch.context() as patch:
        _without_helper(patch)
        dialog = _open(qapp, window, key)
        try:
            main_gaps = [form.horizontalSpacing()
                         for form in _forms(dialog)]
            main_frame = _frame(dialog)
        finally:
            _close(qapp, dialog)
    assert min(main_gaps) > 0
    assert gaps == [chrome_form_gap(g, px) for g in main_gaps], (
        key, gaps, main_gaps, px)
    if font_spec == '13px':
        # Pixel-identical to main: same dialog size and row rects.
        assert gaps == main_gaps
        assert frame == main_frame
    else:
        assert all(g > m for g, m in zip(gaps, main_gaps)), (gaps, main_gaps)


def _length_gap(dialog):
    form = dialog.findChildren(QFormLayout)[0]
    label = form.labelForField(dialog._length)
    assert label.text().startswith('Length (')
    return dialog._length.x() - (label.x() + label.width())


@pytest.mark.parametrize('font_spec', SWEEP_SIZES)
def test_edit_sweep_length_label_keeps_the_scaled_gap(qapp, window,
                                                      font_spec):
    _chrome(qapp, font_spec)
    base = _style_gap(qapp)
    dialog = _open(qapp, window, 'sweep')
    try:
        want = chrome_form_gap(base, dialog.fontInfo().pixelSize())
        assert _length_gap(dialog) == want
    finally:
        _close(qapp, dialog)


def test_edit_sweep_gap_follows_a_live_font_change(qapp, window):
    _chrome(qapp, '13px')
    base = _style_gap(qapp)
    dialog = _open(qapp, window, 'sweep')
    try:
        assert _length_gap(dialog) == base
        _chrome(qapp, '26px')
        want = chrome_form_gap(base, dialog.fontInfo().pixelSize())
        assert want > base
        assert _length_gap(dialog) == want
        _chrome(qapp, '13px')
        assert _length_gap(dialog) == base
    finally:
        _close(qapp, dialog)


def test_a_plain_app_font_without_the_sheet_scales_the_gap(qapp, window):
    base = _style_gap(qapp)
    qapp.setStyleSheet('')
    big = QFont(qapp.font())
    big.setPixelSize(26)
    qapp.setFont(big)
    _settle(qapp)
    dialog = _open(qapp, window, 'sweep')
    try:
        assert dialog.fontInfo().pixelSize() == 26
        assert _length_gap(dialog) == chrome_form_gap(base, 26) > base
    finally:
        _close(qapp, dialog)
