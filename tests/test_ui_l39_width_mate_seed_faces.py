"""
tests/test_ui_l39_width_mate_seed_faces.py
==========================================
Width Mate seeding safety (#4228 UXC F2 + F1, same pattern on main).

F2: a preselected identifier that is not one of the six canonical faces
(an edge such as ``+X.e0``, a sketch ``outline``) used to be dropped by
``findData`` and the slot silently kept its default, with an empty note
and OK on. Now that slot is refused in plain words and OK stays off
until the user picks that face from the list.

F1: faces seed only onto the component they were picked on. A stale
last-pick stub (or a pick) whose component is not listed no longer
pushes its face onto the default component.

Real KenformaMainWindow and ``window.selection``; the Ctrl+K path goes
through ``bind_width_mate``. No display marker. No pixel-byte pins.

Mutants (each must fail at least one test here):
  M1 drop the ``_unknown_faces`` record in ``_apply_face``
  M2 ``_unknown_face_note`` returns ''                       (F2 note)
  M3 apply faces even when the component did not land       (F1)
  M4 do not clear the record on ``activated``                (re-pick)
  M5 do not clear the record on ``currentIndexChanged``      (change)
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from .test_ui_l39_width_mate import (  # noqa: E402,F401
    DEFAULT_ROLES,
    _assert_note_button_gap,
    _assert_note_readable,
    _assert_on_screen,
    _assert_plain_copy,
    _chrome,
    _count_writes,
    _dialog_roles,
    _load_assembly,
    _open_dialog,
    _open_via_ctrl_k,
    _park_at_bottom,
    _preselect,
    _process_dpi,
    _relaunch_at_dpi,
    _settle,
    _teardown,
    _write_stack,
    qapp,
    window,
)

UNKNOWN_PICK = (('box_a', '-Y'), ('box_a', '+Y'), ('box_b', 'outline'))
EDGE_PICK = (('box_a', '+X.e0'), ('box_b', '+Z'))


def _ready(window, qapp, tmp_path, faces):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _preselect(window, faces)


def _note(dialog) -> str:
    return str(getattr(dialog, '_error', '') or dialog._note.text())


class TestUnknownFace:
    def test_unknown_tab_face_refuses_with_ok_off(self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, UNKNOWN_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            note = _note(dialog)
            assert "'outline'" in note, note
            assert 'Tab face 1' in note, note
            _assert_plain_copy(note)
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)

    def test_edge_pick_on_slot_refuses_via_ctrl_k(
            self, window, qapp, tmp_path, monkeypatch):
        _ready(window, qapp, tmp_path, EDGE_PICK)
        dialog = _open_via_ctrl_k(window, qapp, monkeypatch)
        try:
            assert dialog is not None
            note = _note(dialog)
            assert "'+X.e0'" in note, note
            assert 'Slot face 1' in note, note
            assert dialog._ok.isEnabled() is False
            assert dialog._slot.currentData() == 'box_a'
            assert dialog._tab.currentData() == 'box_b'
            assert dialog._tab_face_1.currentData() == '+Z'
        finally:
            _teardown(dialog)

    def test_ok_click_writes_nothing_while_refused(self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, UNKNOWN_PICK)
        before = window._editor.text()
        writes = _count_writes(window)
        dialog = _open_dialog(window, qapp)
        try:
            dialog._ok.click()
            _settle(qapp)
            assert writes == []
            assert window._editor.text() == before
        finally:
            _teardown(dialog)

    def test_repicking_the_shown_face_clears_the_refusal(
            self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, UNKNOWN_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            combo = dialog._tab_face_1
            combo.activated.emit(combo.currentIndex())
            _settle(qapp)
            assert "'outline'" not in _note(dialog)
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)

    def test_changing_the_face_clears_the_refusal(self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, UNKNOWN_PICK)
        dialog = _open_dialog(window, qapp)
        try:
            combo = dialog._tab_face_1
            combo.setCurrentIndex(combo.findData('-X'))
            combo.setCurrentIndex(combo.findData('-Z'))
            combo.setCurrentIndex(combo.findData('-X'))
            _settle(qapp)
            assert "'outline'" not in _note(dialog)
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)


class TestFaceFollowsComponent:
    def test_stale_stub_face_does_not_land_on_default_component(
            self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, ())
        window._selected_instance_name = 'no_such_component'
        window._selected_face_identifier = '-Z'
        dialog = _open_dialog(window, qapp)
        try:
            assert _dialog_roles(dialog) == DEFAULT_ROLES
            assert dialog._ok.isEnabled() is True
        finally:
            _teardown(dialog)

    def test_valid_stub_still_seeds(self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, ())
        window._selected_instance_name = 'box_b'
        window._selected_face_identifier = '+Y'
        dialog = _open_dialog(window, qapp)
        try:
            assert dialog._slot.currentData() == 'box_b'
            assert dialog._slot_face_1.currentData() == '+Y'
        finally:
            _teardown(dialog)


class TestUnknownFaceNoteAt26px:
    """The new refusal is readable with OK / Cancel on screen at 26 px,
    DPI 144, 533 x 533 available, frame parked at the bottom edge."""

    def _check(self, window, qapp, tmp_path):
        _ready(window, qapp, tmp_path, UNKNOWN_PICK)
        _chrome(qapp, '26px')
        dialog = _open_dialog(window, qapp)
        try:
            _settle(qapp, 8)
            available = dialog.screen().availableGeometry()
            assert (available.width(), available.height()) == (533, 533)
            _park_at_bottom(dialog)
            _settle(qapp, 8)
            note = _note(dialog)
            assert "'outline'" in note, note
            _assert_on_screen(dialog)
            _assert_note_readable(dialog)
            _assert_note_button_gap(dialog)
            assert dialog._ok.isVisible() and dialog._cancel.isVisible()
            assert dialog._ok.isEnabled() is False
        finally:
            _teardown(dialog)

    def test_box_fonts(self, window, qapp, tmp_path, request):
        if _process_dpi() != 144 or os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, dejavu=False)
            return
        self._check(window, qapp, tmp_path)

    def test_dejavu(self, window, qapp, tmp_path, request):
        if _process_dpi() != 144 or not os.environ.get('FONTCONFIG_FILE'):
            _relaunch_at_dpi(144, request.node.nodeid, dejavu=True)
            return
        self._check(window, qapp, tmp_path)
