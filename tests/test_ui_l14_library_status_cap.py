"""
Batch L14 #4: Library status-bar cap release, widen-restore, and
no-squeeze pins.

Helpers and the Auto-off no-save window fixture come from
``tests/test_ui_l13_revolve_library_copy.py``. Auto off. Grabs are
``widget.grab()`` under tmp_path — not a GPU viewport.
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtGui import QPalette                                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QWIDGETSIZE_MAX        # noqa: E402

from kenforma.ui.theme import current_theme                      # noqa: E402
from tests.test_ui_l13_revolve_library_copy import (             # noqa: E402
    FULL_STATUS,
    LIBRARY_PLAIN,
    RUNNER_SEAM_ERROR,
    _library_insert,
    _ok_result,
    _pump,
    _status_metrics,
    qapp,
    window,
)

assert QWIDGETSIZE_MAX == 16777215
qapp, window  # pytest discovers the imported fixtures

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

DOF_FILL = 'DOF: 123456 · 7890 unknown · constraints pending review'
TIME_FILL = 'Run: 123456.7ms (cached rebuild)'
BADGE_FILL = '▪ Uncontrolled · Over-constrained'
DOF_FILL_COMPACT = 'DOF: 12 · 3 unknown'
TIME_FILL_COMPACT = 'Run: 1234.5ms'
BADGE_FILL_COMPACT = '▪ Uncontrolled'
LATER_STATUS = 'A later status that is longer than before'
LONG_LATER_STATUS = (
    'A later status that is longer than before and still fits once wide '
    'once this window is wide enough to show every word'
)
SHOT_NARROW = '/tmp/l14_library_status_cap_narrow.png'
SHOT_WIDE = '/tmp/l14_library_status_cap_wide.png'


def _fill_permanent(window) -> None:
    bar = window._statusbar
    bar._dof_label.setText(DOF_FILL)
    bar._time_label.setText(TIME_FILL)
    bar._badge_label.setText(BADGE_FILL)


def _permanent_labels(window):
    bar = window._statusbar
    return (bar._dof_label, bar._time_label, bar._badge_label)


def _fill_permanent_within_frac(window, *, frac=0.60) -> None:
    """Size DOF/time/badge so summed sizeHint is at most *frac* of the window.

    Measure with the labels' own ``sizeHint().width()`` after ``setText``,
    not raw ``QFontMetrics.horizontalAdvance`` — the status labels add
    stylesheet padding, and the fit precondition uses the same hint.
    """
    labels = _permanent_labels(window)
    texts = [DOF_FILL_COMPACT, TIME_FILL_COMPACT, BADGE_FILL_COMPACT]
    win_w = int(window.contentsRect().width()) or int(window.width())
    budget = max(1, int(win_w * frac))
    pad = ' · 0'

    def apply_and_sum() -> int:
        for lab, txt in zip(labels, texts):
            lab.setText(txt)
        return sum(int(lab.sizeHint().width()) for lab in labels)

    total = apply_and_sum()
    while total < int(budget * 0.85):
        candidate = texts[0] + pad
        if len(candidate) > 80:
            break
        texts[0] = candidate
        trial = apply_and_sum()
        if trial > budget:
            texts[0] = texts[0][:-len(pad)]
            total = apply_and_sum()
            break
        total = trial
    while total > budget and texts[0].endswith(pad):
        texts[0] = texts[0][:-len(pad)]
        total = apply_and_sum()


def _library_failure_at_900(window, monkeypatch, qapp, *, fill_permanent=False):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    outcome, _after = _library_insert(
        window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
    if fill_permanent:
        _fill_permanent(window)
    _pump(qapp)
    _pump(qapp)
    return outcome, window._statusbar._msg_label


def _shot(widget, path: str) -> str:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.show()
    widget.raise_()
    if app is not None:
        app.processEvents()
    grabbed = widget.grab()
    assert not grabbed.isNull(), path
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme() is theme


def _restore_app(app, sheet, palette, theme) -> None:
    from kenforma.ui.theme import set_current_theme

    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.processEvents()


@pytest.mark.xdist_group('app_chrome')
def test_narrow_failure_caps_status_label(
        window, monkeypatch, qapp, tmp_path):
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    sheet, palette, theme = _snapshot_app(app)
    try:
        outcome, label = _library_failure_at_900(
            window, monkeypatch, qapp, fill_permanent=True)
        assert outcome.error == LIBRARY_PLAIN
        assert label.maximumWidth() < QWIDGETSIZE_MAX
        assert label.toolTip() == LIBRARY_PLAIN
        assert label.toolTip() == (
            'Part did not rebuild. Undo (Ctrl+Z) restores the file, '
            'not library side effects.')
        _shot(label, SHOT_NARROW)
        _shot(label, str(tmp_path / 'l14_library_status_cap_narrow.png'))
        _assert_app_unchanged(app, sheet, palette, theme)
    finally:
        _assert_app_unchanged(app, sheet, palette, theme)
        _restore_app(app, sheet, palette, theme)


def test_release_on_later_show_message(window, monkeypatch, qapp):
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    window._statusbar.show_message(LATER_STATUS)
    assert label.maximumWidth() == QWIDGETSIZE_MAX
    window.resize(1400, 600)
    _pump(qapp)
    assert label.text() == LATER_STATUS


def test_release_on_qt_show_message_and_clear(window, monkeypatch, qapp):
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    window.statusBar().showMessage('Q')
    assert label.maximumWidth() == QWIDGETSIZE_MAX
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    assert label.maximumWidth() < 16777215
    window.statusBar().clearMessage()
    assert label.maximumWidth() == QWIDGETSIZE_MAX
    assert label.maximumWidth() == 16777215


def test_release_on_ok_run(window, monkeypatch, qapp):
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    bar = window._statusbar
    bar.update_from_result(_ok_result())
    bar.update_from_result(_ok_result())
    _pump(qapp)
    assert label.text() == 'OK'
    assert label.maximumWidth() == QWIDGETSIZE_MAX


@pytest.mark.xdist_group('app_chrome')
def test_widen_restores_without_manual_reset(window, monkeypatch, qapp, tmp_path):
    app = qapp
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    sheet, palette, theme = _snapshot_app(app)
    try:
        _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
        _fill_permanent_within_frac(window, frac=0.60)
        _pump(qapp)
        _pump(qapp)
        capped = int(label.maximumWidth())
        assert capped < QWIDGETSIZE_MAX
        assert label.text() != FULL_STATUS
        assert label.text().endswith('…')
        window.resize(1800, 600)
        _pump(qapp)
        assert label.text() == FULL_STATUS
        assert label.text() == (
            '✗ Part did not rebuild. Undo (Ctrl+Z) restores the file, '
            'not library side effects.')
        assert int(label.maximumWidth()) > capped
        _shot(label, SHOT_WIDE)
        _shot(label, str(tmp_path / 'l14_library_status_cap_wide.png'))
        _assert_app_unchanged(app, sheet, palette, theme)
    finally:
        _assert_app_unchanged(app, sheet, palette, theme)
        _restore_app(app, sheet, palette, theme)


def test_long_later_message_fits_after_widen(window, monkeypatch, qapp):
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    _fill_permanent_within_frac(window, frac=0.60)
    _pump(qapp)
    _pump(qapp)
    window._statusbar.show_message(
        'A later status that is longer than before and still fits once wide '
        'once this window is wide enough to show every word')
    _pump(qapp)
    window.resize(1800, 600)
    _pump(qapp)
    shown = str(label.text() or '')
    assert shown == LONG_LATER_STATUS
    assert shown == (
        'A later status that is longer than before and still fits once wide '
        'once this window is wide enough to show every word')
    metrics, available = _status_metrics(label)
    assert metrics.horizontalAdvance(shown) <= available


def test_caller_fixed_label_is_left_alone(window, monkeypatch, qapp):
    window.show()
    window.resize(900, 600)
    _pump(qapp)
    label = window._statusbar._msg_label
    label.setFixedWidth(80)
    try:
        _library_insert(
            window, monkeypatch, errors=[RUNNER_SEAM_ERROR])
        _pump(qapp)
        _pump(qapp)
        assert int(label.minimumWidth()) == 80
        assert int(label.maximumWidth()) == 80
        window._statusbar.show_message('X')
        _pump(qapp)
        assert int(label.minimumWidth()) == 80
        assert int(label.maximumWidth()) == 80
    finally:
        label.setMinimumWidth(0)
        label.setMaximumWidth(QWIDGETSIZE_MAX)


def test_permanent_widgets_are_not_squeezed(window, monkeypatch, qapp):
    _outcome, label = _library_failure_at_900(window, monkeypatch, qapp)
    window.resize(900, 600)
    _pump(qapp)
    _fill_permanent_within_frac(window, frac=0.60)
    _pump(qapp)
    _pump(qapp)
    assert label.maximumWidth() < QWIDGETSIZE_MAX
    bar = window._statusbar
    perm = _permanent_labels(window)
    for width in (900, 1100, 1440, 900, 1800):
        window.resize(width, 600)
        _pump(qapp)
        win_w = int(window.contentsRect().width()) or int(window.width())
        bar_w = int(bar.width()) or win_w
        if width == 900:
            perm_sum = sum(int(w.sizeHint().width()) for w in perm)
            assert perm_sum <= int(win_w * 0.60), (
                f'permanent sizeHints sum {perm_sum} exceeds 60% of window '
                f'{win_w}; this is a fixture problem, not a squeeze'
            )
            assert perm_sum <= bar_w, (
                f'permanent sizeHints sum {perm_sum} cannot fit in status bar '
                f'{bar_w}; this is a fixture problem, not a squeeze'
            )
            shown = str(label.text() or '')
            assert shown != FULL_STATUS
            assert (
                shown.endswith('…')
                or shown.endswith('...')
                or len(shown) < len(FULL_STATUS)
            )
            assert label.toolTip() == LIBRARY_PLAIN
        bar_rect = bar.rect()
        for widget in perm:
            if not str(widget.text() or ''):
                continue
            assert widget.isVisible()
            assert widget.geometry().width() >= widget.sizeHint().width()
            assert widget.geometry().right() <= bar_rect.right()
            assert widget.geometry().right() <= bar_w
            assert label.geometry().right() < widget.geometry().x()
