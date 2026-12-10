"""
tests/test_ui_l39_face_curves_pending.py
========================================
Ctrl+K Face Curves… — a count change that is still waiting on its 0 ms
resolve (l39_315, test-only; #4320 UI review MEDIUM FU, mutants A / F).

Pins: Esc or Cancel while a resolve is pending stops it, so no resolve
lands after the dialog closed and the ghost stays clear; OK is off from
the count change until the resolve lands, then on again with exactly
one resolve for the new counts (U and V). Offscreen, preview stubbed,
no display marker.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402

from .test_ui_l39_face_curves import (  # noqa: E402,F401
    _ghost,
    _install_overlay,
    _open_face,
    _settle,
    _sit_used,
    _stub_face,
    _teardown,
    qapp,
    window,
)


def _ready(window, qapp, monkeypatch):
    calls = _stub_face(monkeypatch)
    _sit_used(window, qapp)
    _install_overlay(window, monkeypatch)
    dialog = _open_face(window, qapp)
    assert dialog._ok.isEnabled()
    assert not dialog._resolve_timer.isActive()
    return calls, dialog


def _spin(dialog, direction):
    return dialog._u if direction == 'u' else dialog._v


def _assert_closed_clean(window, qapp, dialog, calls, n):
    assert not dialog._resolve_timer.isActive()
    _settle(qapp, 8)
    assert calls[n:] == [], calls[n:]
    ghost = _ghost(window)
    assert ghost.linked_preview == ()
    assert ghost.linked_preview_dim == ()


class TestPendingResolveOnClose:
    """Mutant A: done() must stop a pending resolve."""

    def test_esc_with_a_pending_resolve_never_resolves_late(
            self, window, qapp, monkeypatch):
        calls, dialog = _ready(window, qapp, monkeypatch)
        try:
            n = len(calls)
            dialog._u.setValue(3)
            assert dialog._resolve_timer.isActive()
            QTest.keyClick(dialog, Qt.Key.Key_Escape)
            assert not dialog.isVisible()
            _assert_closed_clean(window, qapp, dialog, calls, n)
        finally:
            _teardown(dialog)

    def test_cancel_with_a_pending_resolve_never_resolves_late(
            self, window, qapp, monkeypatch):
        calls, dialog = _ready(window, qapp, monkeypatch)
        try:
            n = len(calls)
            dialog._v.setValue(4)
            assert dialog._resolve_timer.isActive()
            QTest.mouseClick(dialog._cancel, Qt.MouseButton.LeftButton)
            assert not dialog.isVisible()
            _assert_closed_clean(window, qapp, dialog, calls, n)
        finally:
            _teardown(dialog)


class TestOkWhilePending:
    """Mutant F: OK is off from a count change until its resolve lands."""

    @pytest.mark.parametrize('direction', ['u', 'v'])
    def test_ok_is_off_until_the_resolve_lands(
            self, window, qapp, monkeypatch, direction):
        calls, dialog = _ready(window, qapp, monkeypatch)
        try:
            n = len(calls)
            _spin(dialog, direction).setValue(3)
            assert dialog._resolve_timer.isActive()
            assert not dialog._ok.isEnabled()
            _settle(qapp, 6)
            assert not dialog._resolve_timer.isActive()
            assert dialog._ok.isEnabled()
            want = (3, 1) if direction == 'u' else (1, 3)
            assert [c[1:] for c in calls[n:]] == [want], calls[n:]
        finally:
            _teardown(dialog)
