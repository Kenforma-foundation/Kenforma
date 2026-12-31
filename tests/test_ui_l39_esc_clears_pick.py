"""
tests/test_ui_l39_esc_clears_pick.py
====================================
#4262 UXC FU-1/FU-2/FU-3 (Andrew approved the small mainwindow.py change
on 2026-11-21 19:52 CST): Esc means nothing is selected.

Before this, Esc after a 3D face pick cleared the faces and printed
"Selection cleared." but kept ``_selected_face_identifier`` outside a
drawing, so Width Mate opened refusing that face. Esc after a feature
pick did nothing (``_clear_selection`` returned False) and the feature
stayed selected. A click on empty space still keeps both (only Esc
passes ``esc=True``). And the two tree callers inferred which tree a pick
came from, so a feature row named like the last instance was taken as
an instance pick. Now Esc drops the face identifier and the feature
pick, and the callers pass ``feature=`` explicitly.

Real KenformaMainWindow offscreen (the Width Mate window fixture) on a
loaded two-box assembly. Fails on main by assertion. No display marker.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtWidgets import QComboBox  # noqa: E402

from .test_ui_l39_width_mate import (  # noqa: E402,F401
    _load_assembly,
    _open_dialog,
    _settle,
    _teardown,
    _write_stack,
    qapp,
    window,
)

# Not one of box_b's six planar faces, so Width refuses it as a seed.
_STALE_FACE = 'box_b.top'


def _esc(window, qapp) -> bool:
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape,
                      Qt.KeyboardModifier.NoModifier)
    window.keyPressEvent(event)
    _settle(qapp)
    return event.isAccepted()


def _instance(window, name):
    for inst in window._mate_result.assembly.instances:
        if inst.name == name:
            return inst
    raise AssertionError(f'no instance {name!r}')


def _width(window, qapp):
    dialog = _open_dialog(window, qapp)
    try:
        return (tuple(c.currentData()
                      for c in dialog.findChildren(QComboBox)),
                dialog._note.text(), dialog._ok.isEnabled())
    finally:
        _teardown(dialog)
        _settle(qapp)


def _status(window) -> str:
    return window._statusbar._msg_label.text()


def _loaded(window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)


def test_esc_after_a_face_pick_drops_the_face_identifier(
        window, qapp, tmp_path):
    _loaded(window, qapp, tmp_path)
    window._viewport.instance_selected.emit(_instance(window, 'box_b'))
    _settle(qapp)
    seeded = _width(window, qapp)
    assert seeded[1] == '' and seeded[2], seeded
    window._select_picked_face('box_b', _STALE_FACE)
    window._selected_face_identifier = _STALE_FACE
    _settle(qapp)
    refused = _width(window, qapp)
    assert refused[1] and not refused[2], (
        f'fixture: {_STALE_FACE!r} should make Width refuse, got {refused}')
    assert _esc(window, qapp) is True
    assert _status(window).startswith('Selection cleared.')
    assert window._selected_face_identifier == ''
    assert len(window.selection) == 0
    # The tree pick of box_b survives Esc (#4241); only the face goes.
    assert _width(window, qapp) == seeded


def test_esc_after_a_feature_pick_clears_it(window, qapp, tmp_path):
    _loaded(window, qapp, tmp_path)
    window._viewport.feature_selected.emit('TapA')
    _settle(qapp)
    assert window._selected_feature_name == 'TapA'
    assert _status(window) == 'Selected: TapA'
    assert _esc(window, qapp) is True
    assert window._selected_feature_name == ''
    assert window._selected_feature() is None
    assert _status(window).startswith('Selection cleared.')
    # Nothing left: the next Esc falls through to Qt, as before.
    assert _esc(window, qapp) is False


def test_esc_with_nothing_selected_still_falls_through(
        window, qapp, tmp_path):
    _loaded(window, qapp, tmp_path)
    window._selected_face_identifier = ''
    window._selected_feature_name = ''
    assert _esc(window, qapp) is False


def test_a_missed_click_still_keeps_the_tree_seed(window, qapp, tmp_path):
    """Only Esc drops the feature and the identifier; a click on empty
    space (``_clear_selection()``) keeps them, as l39_thread_bolt pins."""
    _loaded(window, qapp, tmp_path)
    window._viewport.feature_selected.emit('TapA')
    _settle(qapp)
    window._selected_face_identifier = _STALE_FACE
    assert window._clear_selection() is False
    assert window._selected_feature_name == 'TapA'
    assert window._selected_face_identifier == _STALE_FACE


def test_a_missed_click_with_a_face_selected_keeps_the_tree_seed(
        window, qapp, tmp_path):
    """The ``if esc:`` gate in ``_clear_selection`` (#4268 UI FU-1): with
    a face in the selection a missed click does clear something, so it
    reaches the gate; only Esc may drop the identifier and the feature.
    The test above returns early (nothing to clear) and never gets there."""
    _loaded(window, qapp, tmp_path)
    window._select_picked_face('box_b', _STALE_FACE)
    _settle(qapp)
    assert len(window.selection) == 1, 'fixture: one face selected'
    window._selected_feature_name = 'TapA'
    window._selected_face_identifier = _STALE_FACE
    assert not getattr(window, '_drawing_context_on', False)
    assert window._clear_selection() is True
    assert len(window.selection) == 0
    assert _status(window).startswith('Selection cleared.')
    assert window._selected_feature_name == 'TapA'
    assert window._selected_face_identifier == _STALE_FACE


def test_same_name_feature_row_is_a_feature_pick(window, qapp, tmp_path):
    _loaded(window, qapp, tmp_path)
    window._viewport.instance_selected.emit(_instance(window, 'box_b'))
    _settle(qapp)
    assert window._selected_instance_name == 'box_b'
    window._viewport.feature_selected.emit('box_b')
    _settle(qapp)
    assert window._selected_feature_name == 'box_b'
    assert window._selected_instance_name == ''
    assert window._selected_instance() is None


def test_tree_instance_pick_is_an_instance_pick(window, qapp, tmp_path):
    _loaded(window, qapp, tmp_path)
    window.instance_selection.replace_all(('box_a', 'box_b'))
    window._viewport.instance_selected.emit(_instance(window, 'box_a'))
    _settle(qapp)
    assert window._selected_instance_name == 'box_a'
    assert window._selected_instance() is not None
    assert len(window.instance_selection) == 2


def test_esc_drops_a_face_identifier_with_no_3d_pick(
        window, qapp, tmp_path):
    """The Named faces row sets the identifier without a 3D face pick."""
    _loaded(window, qapp, tmp_path)
    window._selected_face_identifier = _STALE_FACE
    assert len(window.selection) == 0
    assert _esc(window, qapp) is True
    assert window._selected_face_identifier == ''
