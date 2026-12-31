"""
tests/test_ui_l39_feature_pick_clears.py
========================================
#4256 UXC F1 / F2 and UI FU-3: a feature-tree pick is the one selection.

Before this, a feature-tree pick dropped the instance tint and named the
feature on the status line, but ``_selected_instance_name`` kept the
last instance and ``_selected_face_identifier`` the last face. Width /
Path / Symmetric Mate, Ctrl+K (``selected_menu_pick``) and Move still
seeded or targeted that hidden part. Now a feature pick drops the
instance name, the face identifier and the 3D instance picks, so the
mate dialogs open on their defaults; a tree pick that drops a 3D face
pick drops the face's identifier with it. ``share_tree_pick`` takes an
explicit ``feature=`` so a caller that knows the tree (the Bolt hook)
does not rely on name inference.

Real KenformaMainWindow offscreen (the Width Mate window fixture); the
three mate dialogs open against a loaded two-box assembly. Fails on main
by assertion (and by TypeError for ``feature=``). No display marker.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtWidgets import QComboBox  # noqa: E402

from kenforma.ui.keyboard_menu import selected_menu_pick  # noqa: E402
from kenforma.ui.tree_pick_selection import share_tree_pick  # noqa: E402

from . import test_ui_l39_path_mate as path_mate  # noqa: E402
from . import test_ui_l39_symmetric_mate as symmetric_mate  # noqa: E402
from .test_ui_l39_width_mate import (  # noqa: E402,F401
    _load_assembly,
    _open_dialog,
    _settle,
    _teardown,
    _write_stack,
    qapp,
    window,
)

_OPENERS = {
    'width': (_write_stack, _load_assembly, _open_dialog),
    'path': (path_mate._write_stack, path_mate._load_assembly,
             path_mate._open_dialog),
    'symmetric': (symmetric_mate._write_stack, symmetric_mate._load_assembly,
                  symmetric_mate._open_dialog),
}


def _combos(dialog) -> tuple:
    return tuple(c.currentData() for c in dialog.findChildren(QComboBox))


def _instance(window, name):
    for inst in window._mate_result.assembly.instances:
        if inst.name == name:
            return inst
    raise AssertionError(f'no instance {name!r}')


def _pick_b_then_feature(window, qapp):
    window._viewport.instance_selected.emit(_instance(window, 'box_b'))
    _settle(qapp)
    assert window._selected_instance_name == 'box_b'
    # What the Named faces row (or a 3D face report) leaves behind.
    window._selected_face_identifier = '+Y'
    window._viewport.feature_selected.emit('TapA')
    _settle(qapp)


@pytest.mark.parametrize('kind', sorted(_OPENERS))
def test_feature_pick_seeds_the_mate_dialog_defaults(
        kind, window, qapp, tmp_path):
    write, load, open_ = _OPENERS[kind]
    dest, _source = write(tmp_path)
    load(window, qapp, dest)
    fresh = open_(window, qapp)
    try:
        defaults = _combos(fresh)
    finally:
        _teardown(fresh)
    _settle(qapp)
    _pick_b_then_feature(window, qapp)
    dialog = open_(window, qapp)
    try:
        seeded = _combos(dialog)
    finally:
        _teardown(dialog)
    assert seeded == defaults, (
        f'{kind} mate seeded {seeded} after a feature pick; the defaults '
        f'are {defaults} (the hidden instance box_b leaked in)')


def test_feature_pick_leaves_no_ctrl_k_or_move_target(window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _pick_b_then_feature(window, qapp)
    assert window._selected_feature_name == 'TapA'
    assert window._selected_instance_name == ''
    assert window._selected_face_identifier == ''
    assert selected_menu_pick(window) is None
    assert window._selected_instance() is None


def test_feature_pick_drops_3d_instance_picks(window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    window.instance_selection.replace_all(('box_a', 'box_b'))
    assert len(window.instance_selection) == 2
    window._viewport.feature_selected.emit('TapA')
    _settle(qapp)
    assert len(window.instance_selection) == 0


def test_tree_pick_that_drops_a_face_drops_its_identifier(
        window, qapp, tmp_path):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    window._select_picked_face('box_b', '+Y')
    window._selected_face_identifier = '+Y'
    _settle(qapp)
    window._viewport.instance_selected.emit(_instance(window, 'box_a'))
    _settle(qapp)
    assert window._selected_instance_name == 'box_a'
    assert window._selected_face_identifier == ''


def test_bolt_pick_keeps_the_feature_and_drops_the_instance(
        window, qapp, tmp_path):
    from kenforma.ui.product_thread_bolt import note_tree_pick
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    window._selected_instance_name = 'box_b'
    window._selected_face_identifier = '+Y'
    note_tree_pick(window, 'TapA')
    assert window._selected_feature_name == 'TapA'
    assert window._selected_instance_name == ''
    assert window._selected_face_identifier == ''
    # The Bolt hook says it is a feature pick, so a feature named like
    # the last instance still drops that instance (#4256 UI FU-3).
    window._selected_instance_name = 'TapB'
    note_tree_pick(window, 'TapB')
    assert window._selected_instance_name == ''


def test_explicit_feature_pick_named_like_the_instance():
    said = []
    host = SimpleNamespace(
        selection=None, _selected_instance_name='B',
        _selected_face_identifier='B.top', _gl=lambda: None,
        _statusbar=SimpleNamespace(show_message=said.append))
    assert share_tree_pick(host, 'B', feature=True) is False
    assert said == ['Selected: B']
    assert host._selected_instance_name == ''
    assert host._selected_face_identifier == ''


def test_explicit_instance_pick_keeps_its_name():
    said = []
    host = SimpleNamespace(
        selection=None, _selected_instance_name='B',
        _selected_face_identifier='', _gl=lambda: None,
        _statusbar=SimpleNamespace(show_message=said.append))
    assert share_tree_pick(host, 'B', feature=False) is False
    assert said == []
    assert host._selected_instance_name == 'B'
