"""
tests/test_ui_l39_tree_pick_selection.py
========================================
F10: a tree pick is the one selection.

A feature-tree or assembly-tree click drops the stale 3D face pick
from ``window.selection`` (and its highlight and edge handle), so every
Ctrl+K dialog that seeds from ``window.selection`` agrees with the
tree. A 3D pick mirrored onto the tree, or a tree that only lost its
row, keeps the faces. The Bolt-only recency stamps (an import-time
patch of FaceSelection and a descriptor on KenformaMainWindow) are
gone: the one selection makes them unnecessary.

Fails on a pin without the shared tree pick by assertion (the new
module import is guarded). Real KenformaMainWindow, offscreen, no
display marker, no pixel pins.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.ui.selection import FaceSelection  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from ._ui_window import closing, without_gl  # noqa: E402

try:
    from kenforma.ui.tree_pick_selection import share_tree_pick  # noqa: E402
except ImportError:
    share_tree_pick = None

try:
    from kenforma.ui.product_thread_bolt import (  # noqa: E402
        note_tree_pick,
        seed_hole_identifier,
    )
    import kenforma.ui.product_thread_bolt_dialog as _bolt_dialog  # noqa: E402,F401
    _BOLT = True
except ImportError:
    note_tree_pick = seed_hole_identifier = None
    _BOLT = False
from kenforma.ui.product_width_mate import (  # noqa: E402
    seed_width_mate_from_selection,
)

HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='Outline')
def outline(sk):
    zero = 0.0 * mm
    side = 60.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

outline()
part.extrude(outline, depth=10.0 * mm, name='Block')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=10 * mm),
    center=(15 * mm, 15 * mm), spec='M6x1', depth=10 * mm,
    through=True, name='TapA')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=10 * mm),
    center=(40 * mm, 40 * mm), spec='M10x1.5', depth=10 * mm,
    through=True, hand='left', name='TapB')
"""

_HOOKS = ('_clear_highlight', '_push_multi_tint',
          '_refresh_selection_toolbar')


def _helper():
    assert share_tree_pick is not None, (
        'kenforma.ui.tree_pick_selection.share_tree_pick is missing')
    return share_tree_pick


def _require_bolt():
    assert _BOLT, 'the #4233 Bolt modules are missing on this pin'


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _host(*faces, feature=''):
    sel = FaceSelection()
    for i, face in enumerate(faces):
        (sel.replace if i == 0 else sel.add)(None, face)
    calls = []
    host = SimpleNamespace(
        selection=sel, _selected_feature_name=feature,
        _selected_feature_names=(),
        _selected_edge_identifier='TapB.wall.edge_1',
        _selected_edge_identifiers=('TapB.wall.edge_1',),
        _multi_edge_gesture=True, calls=calls)
    for hook in _HOOKS:
        setattr(host, hook, (lambda h=hook: calls.append(h)))
    return host


def _settle(qapp, n: int = 5):
    for _ in range(n):
        qapp.processEvents()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'l39-tree-pick.ini'

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    with without_gl():
        built = KenformaMainWindow()
    built.resize(1400, 900)
    built.show()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    built._auto_run_cb.setChecked(False)
    _settle(qapp)
    yield built
    closing(built, destroy=True)
    _settle(qapp)


def _spy_cleared(window):
    seen = []
    real = window._clear_highlight

    def wrapped(*a, **k):
        seen.append('highlight')
        return real(*a, **k)

    window._clear_highlight = wrapped
    shown = []
    window._show_selection_cleared = lambda *a, **k: shown.append(1)
    return seen, shown


class TestSharedTreePickPure:
    def test_tree_pick_drops_faces_edge_handle_and_highlight(self):
        share = _helper()
        host = _host('TapB.wall', 'Block.top')
        assert share(host, 'TapA') is True
        assert len(host.selection) == 0
        assert host.selection.latest is None
        assert host._selected_edge_identifier == ''
        assert host._selected_edge_identifiers == ()
        assert host._multi_edge_gesture is False
        assert host.calls == list(_HOOKS)

    def test_lost_row_and_empty_selection_change_nothing(self):
        share = _helper()
        host = _host('TapB.wall')
        for name in ('', '   ', None):
            assert share(host, name) is False
            assert list(host.selection) == [(None, 'TapB.wall')]
        empty = _host()
        assert share(empty, 'TapA') is False
        assert empty._selected_edge_identifier == 'TapB.wall.edge_1'
        assert empty.calls == []
        assert share(None, 'TapA') is False

    def test_note_tree_pick_is_the_shared_rule(self):
        _require_bolt()
        part = _run(HOST)
        host = _host('TapB.wall', feature='TapA')
        # Live faces are the later gesture: the tree pick before them
        # was already cleared out of the way by share_tree_pick.
        assert seed_hole_identifier(part, host) == 'TapB'
        note_tree_pick(host, 'TapA')
        assert len(host.selection) == 0
        assert host._selected_feature_name == 'TapA'
        assert seed_hole_identifier(part, host) == 'TapA'

    def test_bolt_recency_stamps_are_gone(self):
        _require_bolt()
        assert not getattr(FaceSelection, '_bolt_pick_stamped', False)
        for name in ('replace', 'add', 'clear', 'replace_all', 'add_all'):
            fn = getattr(FaceSelection, name)
            assert fn.__module__ == 'kenforma.ui.selection', name
            assert fn.__qualname__ == f'FaceSelection.{name}', name
        assert '_selected_feature_name' not in vars(KenformaMainWindow)
        assert not getattr(KenformaMainWindow, '_bolt_tree_name_watched',
                           False)
        host = _host('TapB.wall')
        assert not hasattr(host.selection, '_bolt_face_seq')


class TestSharedTreePickWindow:
    def test_feature_tree_click_replaces_the_3d_pick(self, window, qapp):
        _helper()
        window._select_picked_face(None, 'TapB.wall')
        window._selected_edge_identifier = 'TapB.wall.edge_1'
        assert len(window.selection) == 1
        seen, shown = _spy_cleared(window)
        window._viewport.feature_selected.emit('TapA')
        _settle(qapp)
        assert window._selected_feature_name == 'TapA'
        assert len(window.selection) == 0
        assert window.selection.latest is None
        assert window._selected_edge_identifier == ''
        assert seen, 'the stale face highlight was left lit'
        assert shown == [], 'a tree pick is not "Selection cleared."'

    def test_dag_click_replaces_the_3d_pick(self, window, qapp):
        _helper()
        window._select_picked_face(None, 'TapB.wall')
        window._on_dag_feature_selected('TapA')
        _settle(qapp)
        assert len(window.selection) == 0

    def test_assembly_tree_click_replaces_the_3d_pick(self, window, qapp):
        _helper()
        window.selection.replace('A', 'A.left')
        window.selection.add('A', 'A.right')
        assert seed_width_mate_from_selection(window.selection) is not None
        seen, shown = _spy_cleared(window)
        window._viewport.instance_selected.emit(SimpleNamespace(name='B'))
        _settle(qapp)
        assert window._selected_instance_name == 'B'
        assert len(window.selection) == 0
        assert seed_width_mate_from_selection(window.selection) is None
        assert seen and shown == []

    def test_3d_part_pick_and_lost_row_keep_the_faces(self, window, qapp):
        window._select_picked_face(None, 'TapB.wall')
        window._on_part_selected('plate')
        window._viewport.feature_selected.emit('')
        window._viewport.instance_selected.emit(SimpleNamespace(name=''))
        _settle(qapp)
        assert list(window.selection) == [(None, 'TapB.wall')]

    def test_bolt_seeds_the_later_tree_pick_through_the_signal(
            self, window, qapp):
        _helper()
        _require_bolt()
        part = _run(HOST)
        window._last_part = part
        window._select_picked_face(None, 'TapB.wall')
        assert seed_hole_identifier(part, window) == 'TapB'
        window._viewport.feature_selected.emit('TapA')
        _settle(qapp)
        assert seed_hole_identifier(part, window) == 'TapA'
        window._select_picked_face(None, 'TapB.bore')
        assert seed_hole_identifier(part, window) == 'TapB'
