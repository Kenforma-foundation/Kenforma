"""tests/conftest.py puts back the app style sheet after every test.

QA2 #4629 FU2: eight UI test files left a theme's QSS on the
QApplication for every later test on the worker (the #4619 / #4629
hardware segfault class). Andrew granted the conftest exception on
2026-11-30 for a one-place reset. These pins hold the helper and that
the autouse fixture is live for every test.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from . import conftest  # noqa: E402

_SHEET = 'QWidget { color: #123456; }'


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def test_the_reset_fixture_is_autouse_for_every_test(request):
    assert '_restore_app_style_sheet_after_test' in request.fixturenames


def test_block_puts_back_the_empty_sheet(app):
    app.setStyleSheet('')
    with conftest.app_style_sheet_restored():
        app.setStyleSheet(_SHEET)
    assert app.styleSheet() == ''


def test_block_puts_back_a_sheet_it_found(app):
    app.setStyleSheet('QLabel { color: #654321; }')
    try:
        with conftest.app_style_sheet_restored():
            app.setStyleSheet(_SHEET)
        assert app.styleSheet() == 'QLabel { color: #654321; }'
    finally:
        app.setStyleSheet('')


def test_block_restores_when_the_test_raises(app):
    app.setStyleSheet('')
    with pytest.raises(RuntimeError):
        with conftest.app_style_sheet_restored():
            app.setStyleSheet(_SHEET)
            raise RuntimeError('boom')
    assert app.styleSheet() == ''


def test_set_current_theme_sheet_is_undone(app):
    from kenforma.ui.theme import (
        PALETTE_A_NAME, PALETTE_B, set_current_theme)
    app.setStyleSheet('')
    try:
        with conftest.app_style_sheet_restored():
            set_current_theme(PALETTE_B.name, settings=None)
            assert app.styleSheet() != ''
        assert app.styleSheet() == ''
    finally:
        set_current_theme(PALETTE_A_NAME, settings=None)
        app.setStyleSheet('')


def test_block_before_any_app_is_a_no_op(monkeypatch):
    monkeypatch.setattr(conftest, '_app_style_sheet', lambda: (None, None))
    with conftest.app_style_sheet_restored():
        pass
