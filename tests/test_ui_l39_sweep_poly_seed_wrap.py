"""l39_443: Place Sweep polyline seeds scale with the part; no sideways scroll.

The #4455 follow-ups (Lead 2, 2026-11-26 18:29 CT):

* A new 3D polyline seeds (0, 0, 0) -> (L, 0, 0.375 L), where L is the
  largest bounding-box side, 2 significant figures, in the file unit (the
  old 40 / 15 shape at part scale). An empty part seeds 40 mm / 15 mm
  physical. The table seed (main: 0 -> 1 file unit) and the
  ``_create_block`` fallback (main: 40 / 15 file units) share one helper.
  An existing polyline is not re-seeded.
* #4455 UXC MED: at 14 pt / 26 px on a 533 screen the body was wider than
  the viewport, so Scale sat under a horizontal bar. When side-by-side rows
  are wider than the screen allows, each caption goes above its field and
  the path choices stack; back at 13 px the rows go side by side again.

Mutants (each fails at least one pin here):

=====  ==============================================  ======================
id     mutation                                        killed by
=====  ==============================================  ======================
mX     run share 1.0 -> 0.5                            ``test_poly_seed*``
mY     rise share 0.375 -> 0.5                         ``test_poly_seed*``
mZ     _create_block keeps 40.0 / 15.0                 ``test_create_block*``
mT     table seed back to (1, 0, 0)                    ``test_form_poly*``
mN     existing polyline re-seeded                     ``test_existing_poly*``
mW     no caption wrap                                 ``test_no_sideways*``
mU     wrap never undone                               ``test_side_by_side*``
mV     path choices not stacked                        ``test_no_sideways*``
mS     body layouts not settled after a wrap change    ``test_side_by_side_a*``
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
    QApplication, QBoxLayout, QDialog, QFormLayout, QScrollArea, QWidget,
)

from kenforma.ui import sweep_dialog  # noqa: E402
from kenforma.ui.feature_edit import SweepEdit  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sweep_dialog import (  # noqa: E402
    SweepPlaceDialog,
    _create_block,
    polyline_seed,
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


EMPTY = _Box((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _far(seed):
    assert seed[0] == (0.0, 0.0, 0.0)
    return seed[1]


# --- pure -----------------------------------------------------------------

@pytest.mark.parametrize('largest, unit, want', [
    (0.2, 'mm', (200.0, 0.0, 75.0)),
    (0.2, 'meter', (0.2, 0.0, 0.075)),
    (0.2, 'cm', (20.0, 0.0, 7.5)),
    (0.2, 'inch', (7.9, 0.0, 3.0)),       # 7.87 -> 7.9, 2.95 -> 3.0
    (0.123, 'mm', (120.0, 0.0, 46.0)),    # 123 -> 120, 46.1 -> 46
    (0.12, 'mm', (120.0, 0.0, 45.0)),
])
def test_poly_seed_values(largest, unit, want):
    seed = polyline_seed(_Box((0.0, 0.0, 0.0), (largest, 0.0, 0.0)), unit)
    assert _far(seed) == pytest.approx(want, rel=1e-12)


@pytest.mark.parametrize('part', [None, EMPTY])
@pytest.mark.parametrize('unit, want', [
    ('mm', (40.0, 0.0, 15.0)), ('meter', (0.04, 0.0, 0.015)),
    ('um', (40000.0, 0.0, 15000.0)), ('inch', (1.6, 0.0, 0.59)),
])
def test_poly_seed_empty_is_physical(part, unit, want):
    assert _far(polyline_seed(part, unit)) == pytest.approx(want, rel=1e-12)


@pytest.mark.parametrize('unit, far', [
    ('mm', '(40 * mm, 0 * mm, 15 * mm)'),
    ('meter', '(0.04 * meter, 0 * meter, 0.015 * meter)'),
    ('inch', '(1.6 * inch, 0 * inch, 0.59 * inch)'),
])
def test_create_block_fallback_is_physical(unit, far):
    edit = SweepEdit(name='Sweep', creating=True, path_kind='polyline',
                     sketch_start='a')
    text = _create_block(edit, unit=unit)
    line = next(ln for ln in text.splitlines() if 'polyline_path(' in ln)
    assert far in line, line


# --- the form --------------------------------------------------------------

def _rows(table):
    return [tuple(table.item(r, c).text() if table.item(r, c) else ''
                  for c in range(3)) for r in range(table.rowCount())]


@pytest.mark.parametrize('unit, want', [
    ('mm', ('120', '0', '45')), ('meter', ('0.12', '0', '0.045')),
    ('inch', ('4.7', '0', '1.8')),
])
def test_form_poly_seeds_from_parent_part(qapp, unit, want):
    parent = QWidget()
    parent._last_part = _Box((0.0, 0.0, 0.0), (0.12, 0.04, 0.03))
    form = SweepPlaceDialog(parent, unit=unit, sketches=('a',))
    dialog = form._build()
    try:
        assert _rows(form._widgets['table']) == [('0', '0', '0'), want]
        form._widgets['path_poly'].setChecked(True)
        edit = form.collect()
        assert edit.polyline_points[1] == pytest.approx(
            tuple(float(v) for v in want))
    finally:
        dialog.deleteLater()
        parent.deleteLater()


def test_form_poly_empty_part_is_physical(qapp):
    form = SweepPlaceDialog(None, unit='inch', sketches=('a',), part=EMPTY)
    dialog = form._build()
    try:
        assert _rows(form._widgets['table'])[1] == ('1.6', '0', '0.59')
    finally:
        dialog.deleteLater()


def test_existing_poly_points_kept(qapp):
    part = _Box((0.0, 0.0, 0.0), (0.5, 0.0, 0.0))
    edit = SweepEdit(name='S', path_kind='polyline', sketch_start='a',
                     polyline_points=((0.0, 0.0, 0.0), (30.0, 0.0, 5.0)))
    form = SweepPlaceDialog(None, unit='mm', edit=edit, sketches=('a',),
                            part=part)
    dialog = form._build()
    try:
        assert _rows(form._widgets['table'])[1] == ('30', '0', '5')
    finally:
        dialog.deleteLater()
    # An existing polyline whose points did not read keeps main's rows.
    edit = SweepEdit(name='S', path_kind='polyline', sketch_start='a')
    form = SweepPlaceDialog(None, unit='mm', edit=edit, sketches=('a',),
                            part=part)
    dialog = form._build()
    try:
        assert _rows(form._widgets['table'])[1] == ('1', '0', '0')
    finally:
        dialog.deleteLater()


# --- 533 screen: no sideways scroll ----------------------------------------

@pytest.fixture
def screen_side(qapp, monkeypatch):
    side = {'v': 533}
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self: QRect(0, 0, side['v'], side['v']))
    font = qapp.font()
    # A prior test on this xdist worker may have left the app QSS
    # (QWidget { font-size: 13px }), which would keep Place Sweep at
    # 13 px after setPixelSize(19/26) and skip the wrap.
    sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    yield side
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.processEvents()


def _set_px(qapp, px):
    font = QApplication.font()
    font.setPixelSize(px)
    qapp.setFont(font)
    # The refit runs on a zero timer; the scroll bars settle one pass later.
    for _ in range(4):
        qapp.processEvents()


def _open(qapp, kind):
    form = SweepPlaceDialog(None, unit='meter', sketches=('a', 'p'))
    dialog = form._build()
    form._widgets['path_' + kind].setChecked(True)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    return form, dialog


def _wrapped(dialog):
    scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
    body = scroll.widget()
    forms = body.findChildren(QFormLayout)
    assert forms
    policies = {f.rowWrapPolicy() for f in forms}
    assert len(policies) == 1, policies
    row = body.findChild(QBoxLayout, 'sweepPathRow')
    wrap = policies.pop() == QFormLayout.RowWrapPolicy.WrapAllRows
    stacked = row.direction() == QBoxLayout.Direction.TopToBottom
    assert wrap == stacked
    return wrap


@pytest.mark.parametrize('kind', ['helix', 'poly', 'sketch'])
@pytest.mark.parametrize('px', [19, 26])
def test_no_sideways_scroll_on_533(screen_side, qapp, kind, px):
    _set_px(qapp, px)
    form, dialog = _open(qapp, kind)
    try:
        frame = dialog.frameGeometry()
        assert frame.right() < 533 and frame.bottom() < 533, frame
        scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
        viewport = scroll.viewport()
        assert _wrapped(dialog)
        assert scroll.widget().minimumSizeHint().width() <= viewport.width()
        assert not scroll.horizontalScrollBar().isVisible()
        for key in ('scale', 'orientation', 'path_poly', 'profile'):
            widget = form._widgets[key]
            scroll.ensureWidgetVisible(widget)
            qapp.processEvents()
            right = widget.mapTo(viewport, widget.rect().topRight()).x()
            left = widget.mapTo(viewport, widget.rect().topLeft()).x()
            assert left >= 0 and right < viewport.width(), (key, left, right)
    finally:
        dialog.close()
        dialog.deleteLater()


@pytest.mark.parametrize('side, px', [(533, 13), (1200, 26)])
def test_side_by_side_when_it_fits(screen_side, qapp, side, px):
    screen_side['v'] = side
    _set_px(qapp, px)
    form, dialog = _open(qapp, 'helix')
    try:
        assert not _wrapped(dialog)
        scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
        assert not scroll.horizontalScrollBar().isVisible()
    finally:
        dialog.close()
        dialog.deleteLater()


def test_side_by_side_after_live_rezoom(screen_side, qapp):
    _set_px(qapp, 13)
    form, fresh = _open(qapp, 'helix')
    want = fresh.size()
    fresh.close()
    fresh.deleteLater()
    form, live = _open(qapp, 'helix')
    try:
        _set_px(qapp, 26)
        assert _wrapped(live)
        scroll = live.findChild(QScrollArea, 'sweepPlaceScroll')
        assert not scroll.horizontalScrollBar().isVisible()
        _set_px(qapp, 13)
        assert not _wrapped(live)
        assert live.size() == want, (live.size(), want)
    finally:
        live.close()
        live.deleteLater()


# --- real window ----------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-sweep-poly-seed.ini'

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


@pytest.mark.parametrize('key, far', [
    ('mm', '(120 * mm, 0 * mm, 45 * mm)'),
    ('meter as m', '(0.12 * m, 0 * m, 0.045 * m)'),
])
def test_window_place_poly_seeds_and_writes(window, qapp, monkeypatch,
                                            key, far):
    _run(window, BLOCK.format(**BLOCKS[key]))
    seen = {}
    real = sweep_dialog.SweepPlaceDialog

    class Spy(real):
        def _build(self):
            dialog = super()._build()
            seen['form'] = self
            self._widgets['path_poly'].setChecked(True)
            return dialog

    monkeypatch.setattr(sweep_dialog, 'SweepPlaceDialog', Spy)
    monkeypatch.setattr(
        QDialog, 'exec',
        lambda self: (self.show(), int(QDialog.DialogCode.Accepted))[1])
    window._place_sweep_from_menu()
    qapp.processEvents()
    line = next(ln for ln in window._editor.text().splitlines()
                if 'polyline_path(' in ln)
    assert far in line, line
    seen['form']._dialog.close()


# --- #4455 QA2 LOWs: the polyline-to-helix edit arm, large-screen size ----

@pytest.mark.parametrize('kind', ['polyline', 'sketch'])
def test_edit_other_path_to_helix_takes_seed(qapp, kind):
    # An existing polyline (or sketch-path) sweep switched to Helix is a
    # new helix: it shows and writes the part-scaled seed, not blanks.
    part = _Box((0.0, 0.0, 0.0), (0.12, 0.04, 0.03))
    points = (((0.0, 0.0, 0.0), (30.0, 0.0, 5.0))
              if kind == 'polyline' else ())
    edit = SweepEdit(name='S', path_kind=kind, sketch_start='a',
                     spine='p' if kind == 'sketch' else '',
                     polyline_points=points)
    form = SweepPlaceDialog(None, unit='mm', edit=edit, sketches=('a', 'p'),
                            part=part)
    dialog = form._build()
    try:
        assert form._widgets['radius'].text() == '12'
        assert form._widgets['pitch'].text() == '9'
        form._widgets['path_helix'].setChecked(True)
        form._widgets['radius'].clear()
        got = form.collect()
        assert got.path_kind == 'helix'
        assert (got.helix_radius, got.helix_pitch) == (12.0, 9.0)
    finally:
        dialog.deleteLater()


@pytest.mark.parametrize('px', [13, 19, 26])
def test_large_screen_shows_the_full_form_once(screen_side, qapp, px):
    # 1200 screen: no bars, the frame is the form's full hint plus the
    # frame's own margins once (the scroll body adds none, so 13 px is
    # main's size), and no row is squeezed below its hint.
    screen_side['v'] = 1200
    _set_px(qapp, px)
    form, dialog = _open(qapp, 'helix')
    try:
        assert not _wrapped(dialog)
        scroll = dialog.findChild(QScrollArea, 'sweepPlaceScroll')
        body_form = scroll.widget().layout()
        m = body_form.contentsMargins()
        assert (m.left(), m.top(), m.right(), m.bottom()) == (0, 0, 0, 0)
        outer = dialog.layout().contentsMargins()
        want_w = (body_form.sizeHint().width()
                  + outer.left() + outer.right())
        assert dialog.width() == want_w, (dialog.width(), want_w)
        assert not scroll.horizontalScrollBar().isVisible()
        assert not scroll.verticalScrollBar().isVisible()
        assert scroll.viewport().height() >= body_form.sizeHint().height()
    finally:
        dialog.close()
        dialog.deleteLater()
