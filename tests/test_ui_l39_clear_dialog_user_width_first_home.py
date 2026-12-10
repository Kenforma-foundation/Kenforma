"""#4418 UI MEDIUM-1: a user width set above 13 px survives the first 13 px home.

A Clear-family dialog opened at 26 px (or 14 pt) and resized to 500 by
the user kept 500 on a 26 px screen grow, but the first live return to
13 px dropped it: ``ClearDialogBase._take_first_home`` resized to the
fresh 13 px width and cleared ``_user_width`` when it recorded the
13 px home. It now records the fresh 13 px home and keeps the user
width, the same as a user width set at 13 px.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    _LIVE_MW_CASES, CONSUMERS, _apply_app_typography, _live_chrome,
)
from tests.test_ui_l39_clear_dialog_screen_refit import (  # noqa: E402,F401
    BIG, IDS, _close, _open, _settle, avail, chrome, qapp,
)

USER = 500


def _uw(dialog) -> int:
    return int(getattr(dialog, '_user_width', 0) or 0)


def _floor(dialog) -> int:
    dialog.layout().activate()
    return int(dialog.minimumSizeHint().width())


def _open_at(builder, qapp, avail, typography):
    avail.side = BIG
    _apply_app_typography(qapp, typography)
    _settle(qapp)
    return _open(builder, qapp)


def _live(qapp, typography):
    _apply_app_typography(qapp, typography)
    _settle(qapp, 10)


@pytest.mark.parametrize('typography', ['14pt', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_user_width_set_above_13px_survives_the_first_13px_home(
        name, builder, typography, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, typography)
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp)
        want = max(USER, _floor(dialog))
        assert dialog.width() == want and _uw(dialog) == USER, name
        _live(qapp, '13px')
        assert _uw(dialog) == USER, (name, dialog.width())
        assert dialog.width() == max(USER, _floor(dialog)), (
            name, dialog.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_user_width_set_at_26px_holds_across_26_13_26_13(
        name, builder, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, '26px')
    try:
        dialog.resize(USER, dialog.height())
        _settle(qapp)
        for spec in ('13px', '26px', '13px'):
            _live(qapp, spec)
            assert _uw(dialog) == USER, (name, spec)
            if spec == '26px':
                # The 26 px grow over a user width is main's (a 13 px
                # user width grows the same: Linear 774, Inside 525).
                assert dialog.width() >= USER, (name, dialog.width())
                continue
            assert dialog.width() == max(USER, _floor(dialog)), (
                name, spec, dialog.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_no_user_width_is_not_invented_by_the_first_13px_home(
        name, builder, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, '26px')
    try:
        _live(qapp, '13px')
        assert _uw(dialog) == 0, name
        _live(qapp, '26px')
        _live(qapp, '13px')
        assert _uw(dialog) == 0, name
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize(
    'name,builder', _LIVE_MW_CASES, ids=[c[0] for c in _LIVE_MW_CASES])
def test_mainwindow_parented_user_width_survives_26_13(
        name, builder, qapp, chrome, tmp_path, monkeypatch):
    """The #4418 UI record case: MW-parented, opened at 26 px."""
    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / f'l39_407uw_{name}.ini'),
            QSettings.Format.IniFormat))
    _live_chrome(qapp, '13px')
    with without_gl():
        win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    _settle(qapp)
    dialog = None
    try:
        _live_chrome(qapp, '26px')
        dialog = builder(win)
        dialog.show()
        _settle(qapp, 10)
        dialog.resize(USER, dialog.height())
        _settle(qapp, 10)
        assert _uw(dialog) == USER, name
        _live_chrome(qapp, '13px')
        _settle(qapp, 10)
        assert _uw(dialog) == USER, name
        assert dialog.width() == max(USER, _floor(dialog)), (
            name, dialog.width())
    finally:
        if dialog is not None:
            _close(dialog, qapp)
        _live_chrome(qapp, '13px')
        dispose_window(win)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_a_kept_user_width_is_capped_by_the_screen_at_the_first_home(
        name, builder, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, '26px')
    try:
        dialog.resize(800, dialog.height())
        _settle(qapp)
        # The screen shrinks with no signal; the 13 px home still caps.
        avail.side = 533
        _live(qapp, '13px')
        assert dialog.frameGeometry().width() <= 533, (
            name, dialog.frameGeometry().width())
    finally:
        _close(dialog, qapp)
