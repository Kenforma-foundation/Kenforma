"""l39_440: Place Sweep helix seeds scale with the part; the form fits 533.

Andrew (2026-11-26 13:16 CT): "default it to a percentage of the size of
the largest dimension of part". Radius is 10 % and Pitch 7.5 % of the
largest bounding-box side, 2 significant figures, in the file unit. An
empty part seeds 20 mm / 15 mm physical (never 20 / 15 file units). A
cleared field takes the seed it showed. The form body scrolls so OK /
Cancel stay on a 533 x 533 screen at 26 px; inch's empty-length note reads
"in inches", not "in in".

Mutants (each fails at least one pin here):

=====  ==============================================  ======================
id     mutation                                        killed by
=====  ==============================================  ======================
mR     radius share 0.1 -> 0.2                         ``test_seed_values``
mP     pitch share 0.075 -> 0.1                        ``test_seed_values``
mS     drop the 2-figure rounding                      ``test_seed_values``
mE     empty part seeds 20 / 15 file units             ``test_empty_seed*``
mF     _create_block keeps 20.0 / 15.0                 ``test_create_block*``
mC     collect() leaves a cleared field None           ``test_cleared*``
mW     scroll area removed (form in the layout)        ``test_place_fits_533``
mA     _PlaceFrame fit via adjustSize (2/3 cap)        ``test_fresh_13px*``
mI     inch note back to "in in."                      ``test_inch_note``
=====  ==============================================  ======================
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QCoreApplication, QEvent, QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QAbstractButton, QApplication, QDialog, QDialogButtonBox, QLabel,
    QScrollArea, QWidget,
)

from kenforma.ui import sweep_dialog  # noqa: E402
from kenforma.ui.feature_edit import SweepEdit  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sweep_dialog import (  # noqa: E402
    SweepDialog,
    SweepPlaceDialog,
    _create_block,
    helix_seed,
    length_note,
)

from ._ui_window import closing, without_gl  # noqa: E402

BLOCK = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, {imp}

part = Part(name='block', units=UnitSystem('{kind}', 'degree'))

@part.sketch(part.XY_plane)
def base(sk):
    sk.polyline([(0 * {sp}, 0 * {sp}), ({w} * {sp}, 0 * {sp}),
                 ({w} * {sp}, {h} * {sp}), (0 * {sp}, {h} * {sp})])
    return sk

part.extrude(base, depth={d} * {sp}, name='Block')
'''
# 120 x 40 x 30 mm in every file: largest side 0.12 m.
BLOCKS = {
    'mm': dict(imp='mm', kind='mm', sp='mm', w=120, h=40, d=30),
    'meter as m': dict(imp='meter as m', kind='meter', sp='m',
                       w=0.12, h=0.04, d=0.03),
}


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() widgets before the next test.

    Without it each test's dialogs pile up as zombies for the whole
    xdist worker (the #4469 crash class). Teardown only; no timing.
    """
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


class _Box:
    def __init__(self, lo, hi):
        self._box = (lo, hi)

    def bbox_si(self):
        return self._box


class _Raises:
    def bbox_si(self):
        raise RuntimeError('no geometry')


EMPTY = _Box((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


# --- pure -----------------------------------------------------------------

@pytest.mark.parametrize('largest, unit, want', [
    (0.2, 'mm', (20.0, 15.0)),
    (0.2, 'meter', (0.02, 0.015)),
    (0.2, 'um', (20000.0, 15000.0)),
    (0.2, 'cm', (2.0, 1.5)),
    (0.2, 'inch', (0.79, 0.59)),
    (0.123, 'mm', (12.0, 9.2)),        # 12.3 -> 12, 9.225 -> 9.2
    (0.0456, 'mm', (4.6, 3.4)),        # 4.56 -> 4.6, 3.42 -> 3.4
    (3.0, 'meter', (0.3, 0.22)),       # 0.225 -> 0.22 (half-even in repr)
    (0.12, 'mm', (12.0, 9.0)),
])
def test_seed_values(largest, unit, want):
    part = _Box((-1.0, 0.0, 0.0), (-1.0 + largest, 0.01, 0.005))
    got = helix_seed(part, unit)
    assert got == pytest.approx(want, rel=1e-12, abs=0.0)


@pytest.mark.parametrize('part', [None, EMPTY, _Raises()],
                         ids=['none', 'empty', 'raises'])
@pytest.mark.parametrize('unit, want', [
    ('mm', (20.0, 15.0)), ('meter', (0.02, 0.015)), ('m', (0.02, 0.015)),
    ('um', (20000.0, 15000.0)), ('cm', (2.0, 1.5)),
    ('inch', (0.79, 0.59)), ('in', (0.79, 0.59)),
])
def test_empty_seed_is_physical(part, unit, want):
    assert helix_seed(part, unit) == pytest.approx(want, rel=1e-12)


@pytest.mark.parametrize('unit, radius, pitch', [
    ('mm', '20 * mm', '15 * mm'),
    ('meter', '0.02 * meter', '0.015 * meter'),
    ('um', '20000 * um', '15000 * um'),
    ('inch', '0.79 * inch', '0.59 * inch'),
])
def test_create_block_fallback_is_physical(unit, radius, pitch):
    edit = SweepEdit(name='Sweep', creating=True, path_kind='helix',
                     sketch_start='a')
    text = _create_block(edit, unit=unit)
    line = next(ln for ln in text.splitlines() if 'part.helix(' in ln)
    assert f'radius={radius},' in line
    assert f'pitch={pitch},' in line


@pytest.mark.parametrize('unit, want', [
    ('inch', 'Sweep needs a length in inches.'),
    ('in', 'Sweep needs a length in inches.'),
    ('mm', 'Sweep needs a length in mm.'),
    ('meter', 'Sweep needs a length in m.'),
    ('um', 'Sweep needs a length in \u00b5m.'),
])
def test_inch_note(qapp, unit, want):
    assert length_note(unit) == want
    dialog = SweepDialog(None, unit=unit, sketch_start='a', spine='p')
    try:
        dialog.accept()
        assert dialog._note.text() == want
        assert dialog.result() != QDialog.DialogCode.Accepted
    finally:
        dialog.deleteLater()


# --- the form --------------------------------------------------------------

def _parent_with(part):
    parent = QWidget()
    parent._last_part = part
    return parent


@pytest.mark.parametrize('unit, want', [
    ('mm', ('12', '9')), ('meter', ('0.012', '0.009')),
    ('inch', ('0.47', '0.35')),
])
def test_form_seeds_from_parent_part(qapp, unit, want):
    parent = _parent_with(_Box((0.0, 0.0, 0.0), (0.12, 0.04, 0.03)))
    form = SweepPlaceDialog(parent, unit=unit, sketches=('a',))
    dialog = form._build()
    try:
        w = form._widgets
        assert (w['radius'].text(), w['pitch'].text()) == want
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_explicit_part_wins_and_edit_values_kept(qapp):
    parent = _parent_with(EMPTY)
    form = SweepPlaceDialog(
        parent, unit='mm', sketches=('a',),
        part=_Box((0.0, 0.0, 0.0), (0.5, 0.0, 0.0)))
    dialog = form._build()
    assert (form._widgets['radius'].text(),
            form._widgets['pitch'].text()) == ('50', '38')
    dialog.deleteLater()
    edit = SweepEdit(name='S', path_kind='helix', helix_radius=3.0,
                     helix_pitch=1.25, sketch_start='a')
    form = SweepPlaceDialog(parent, unit='mm', edit=edit, sketches=('a',),
                            part=_Box((0.0, 0.0, 0.0), (0.5, 0.0, 0.0)))
    dialog = form._build()
    try:
        assert (form._widgets['radius'].text(),
                form._widgets['pitch'].text()) == ('3', '1.25')
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_cleared_fields_take_the_seed(qapp):
    parent = _parent_with(_Box((0.0, 0.0, 0.0), (0.12, 0.0, 0.0)))
    form = SweepPlaceDialog(parent, unit='meter', sketches=('a',))
    dialog = form._build()
    try:
        w = form._widgets
        w['path_helix'].setChecked(True)
        w['radius'].clear()
        w['pitch'].clear()
        edit = form.collect()
        assert (edit.helix_radius, edit.helix_pitch) == (0.012, 0.009)
        w['path_sketch'].setChecked(True)
        assert form.collect().helix_radius is None
    finally:
        dialog.deleteLater()
        parent.deleteLater()


# --- 533 screen -----------------------------------------------------------

def _rect_in(widget, dialog):
    top_left = widget.mapTo(dialog, widget.rect().topLeft())
    return QRect(top_left, widget.size())


@pytest.fixture
def small_screen(qapp, monkeypatch):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    font = qapp.font()
    yield font
    qapp.setFont(font)


def _set_px(qapp, base, px):
    font = type(base)(base)
    font.setPixelSize(px)
    qapp.setFont(font)
    qapp.processEvents()
    qapp.processEvents()


def _open(qapp, kind='helix'):
    form = SweepPlaceDialog(None, unit='meter', sketches=('a', 'p'))
    dialog = form._build()
    form._widgets['path_' + kind].setChecked(True)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    return form, dialog


@pytest.mark.parametrize('kind', ['helix', 'poly', 'sketch'])
@pytest.mark.parametrize('park', ['origin', 'bottom-right'])
def test_place_fits_533(small_screen, qapp, kind, park):
    _set_px(qapp, small_screen, 26)
    form, dialog = _open(qapp, kind)
    try:
        if park == 'bottom-right':
            dialog.move(533 - 40, 533 - 40)
            dialog._fit_to_font()
            qapp.processEvents()
        frame = dialog.frameGeometry()
        assert frame.left() >= 0 and frame.top() >= 0, frame
        assert frame.right() < 533 and frame.bottom() < 533, frame
        scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
        buttons = dialog.findChild(QDialogButtonBox)
        body = _rect_in(scroll.viewport(), dialog)
        box = _rect_in(buttons, dialog)
        assert not body.intersects(box), (body, box)
        assert dialog.rect().contains(box), (dialog.rect(), box)
        assert scroll.widget().isAncestorOf(form._widgets['radius'])
        # Every wrapped note reaches its heightForWidth (or can scroll there).
        inner = scroll.widget()
        for label in inner.findChildren(QLabel):
            if not label.wordWrap() or not label.isVisibleTo(dialog):
                continue
            hfw = label.heightForWidth(max(label.width(), 1))
            assert label.height() >= hfw, (label.text(), label.height(), hfw)
            end = label.mapTo(inner, label.rect().bottomLeft()).y()
            assert end < inner.height(), (label.text(), end, inner.height())
    finally:
        dialog.close()
        dialog.deleteLater()


def test_live_rezoom_matches_fresh(small_screen, qapp):
    _set_px(qapp, small_screen, 13)
    form, fresh = _open(qapp)
    want = fresh.size()
    fresh.close()
    fresh.deleteLater()
    form, live = _open(qapp)
    try:
        _set_px(qapp, small_screen, 26)
        assert live.frameGeometry().bottom() < 533
        _set_px(qapp, small_screen, 13)
        assert live.size() == want, (live.size(), want)
    finally:
        live.close()
        live.deleteLater()


@pytest.mark.parametrize('side', [533, 1200])
def test_fresh_13px_open_does_not_scroll(qapp, monkeypatch, side):
    # The helix form (about 460 x 515 at 13 px) fits both screens, so a
    # fresh open never scrolls: no 2/3-of-screen cap from adjustSize.
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, side, side))
    base = qapp.font()
    _set_px(qapp, base, 13)
    form, dialog = _open(qapp)
    try:
        scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
        assert not scroll.verticalScrollBar().isVisible()
        assert not scroll.horizontalScrollBar().isVisible()
    finally:
        dialog.close()
        dialog.deleteLater()
        qapp.setFont(base)


def test_unique_mnemonics(qapp):
    form = SweepPlaceDialog(None, unit='mm', sketches=('a',))
    dialog = form._build()
    try:
        keys = []
        for widget in dialog.findChildren((QAbstractButton, QLabel)):
            text = widget.text()
            if '&' in text.replace('&&', ''):
                keys.append(text.replace('&&', '').split('&', 1)[1][:1].lower())
        assert len(keys) == len(set(keys)), keys
    finally:
        dialog.deleteLater()


# --- real window ----------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sweep-autoscale.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._auto_run_cb.setChecked(False)
    qapp.processEvents()
    yield built
    closing(built, destroy=True)
    qapp.processEvents()


def _run(window, source):
    window._editor.setText(source)
    window._file_path = None
    window._dirty = False
    window._run_timer.stop()
    window._run()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    window._last_part = result.part


@pytest.mark.parametrize('key, want, spelling', [
    ('mm', ('12', '9'), 'mm'),
    ('meter as m', ('0.012', '0.009'), 'm'),
])
def test_window_place_seeds_and_writes(window, qapp, monkeypatch,
                                       key, want, spelling):
    _run(window, BLOCK.format(**BLOCKS[key]))
    seen = {}
    real = sweep_dialog.SweepPlaceDialog

    class Spy(real):
        def _build(self):
            dialog = super()._build()
            seen['form'] = self
            self._widgets['path_helix'].setChecked(True)
            self._widgets['turns'].setText('2')
            return dialog

    monkeypatch.setattr(sweep_dialog, 'SweepPlaceDialog', Spy)
    monkeypatch.setattr(
        QDialog, 'exec',
        lambda self: (self.show(), int(QDialog.DialogCode.Accepted))[1])
    window._place_sweep_from_menu()
    qapp.processEvents()
    w = seen['form']._widgets
    assert (w['radius'].text(), w['pitch'].text()) == want
    line = next(ln for ln in window._editor.text().splitlines()
                if 'part.helix(' in ln)
    assert f'radius={want[0]} * {spelling},' in line
    assert f'pitch={want[1]} * {spelling},' in line
    seen['form']._dialog.close()


def test_window_cancel_writes_nothing(window, qapp, monkeypatch):
    _run(window, BLOCK.format(**BLOCKS['mm']))
    before = window._editor.text()
    monkeypatch.setattr(
        QDialog, 'exec',
        lambda self: (self.show(), int(QDialog.DialogCode.Rejected))[1])
    window._place_sweep_from_menu()
    qapp.processEvents()
    assert window._editor.text() == before
    for top in QApplication.topLevelWidgets():
        if isinstance(top, QDialog) and top.isVisible():
            top.close()
