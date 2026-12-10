"""
tests/test_ui_named_views.py
============================
Named-view chrome: one label source for the cube, numpad status, View
menu, and Ctrl+K. Every face snap plus Isometric is a menu and palette
row. Home stays the load-time restore; there is no user-facing Iso.

The snap is a 200 ms tween in ``KenformaViewport._snap_viewcube``.
This file pins names and routing, not the animation.

Pure tests do not need Qt. The live menu / palette rows build a
window offscreen. Palette / menu activation tests monkeypatch
``_snap_viewcube`` so no GL runs. The az/el pin uses a real
``OrbitCamera`` and does not patch the snap away.
"""

from __future__ import annotations

import pytest

pytest.importorskip("PyQt6")

from kenforma.ui.primary_chrome import PALETTE_COMMANDS, filter_commands
from kenforma.ui.safe_camera import HOME_HINT
from kenforma.ui.viewcube import (
    ISO_HINT,
    ISO_LABEL,
    ISO_SNAP,
    NAMED_VIEW_NUMPAD,
    NAMED_VIEW_SNAPS,
    VIEW_LABEL,
    _LABEL,
    named_view_action_attr,
    named_view_palette_key,
    named_view_tooltip,
)
from kenforma.ui.viewport_keys import VIEW_LABEL as KEYS_LABEL


_SNAP_LABELS = {
    'front': 'Front',
    'back': 'Back',
    'left': 'Left',
    'right': 'Right',
    'top': 'Top',
    'bottom': 'Bottom',
    'front_top_right': 'Isometric',
}

_NAMED_VIEW_KEYS = tuple(named_view_palette_key(name) for name in NAMED_VIEW_SNAPS)

_PALETTE_QUERIES = (
    ('back', 'back', 'back'),
    ('left', 'left', 'left'),
    ('bottom', 'bottom', 'bottom'),
    ('isometric', 'isometric', ISO_SNAP),
)


def _palette_by_key():
    return {cmd.key: cmd for cmd in PALETTE_COMMANDS}


class TestOneLabelSource:
    """Cube, numpad status, menu, and palette share one mapping."""

    def test_one_label_per_snap_name(self):
        assert KEYS_LABEL is VIEW_LABEL
        assert VIEW_LABEL == _SNAP_LABELS
        assert VIEW_LABEL[ISO_SNAP] == ISO_LABEL == 'Isometric'
        assert 'Iso' not in VIEW_LABEL.values()
        assert 'Home' not in VIEW_LABEL.values()
        for name, label in _LABEL.items():
            assert VIEW_LABEL[name] == label
        assert NAMED_VIEW_SNAPS == (
            'front', 'back', 'left', 'right', 'top', 'bottom', ISO_SNAP,
        )

    def test_menu_palette_numpad_and_cube_read_the_same_labels(self):
        by_key = _palette_by_key()
        for name in NAMED_VIEW_SNAPS:
            label = VIEW_LABEL[name]
            row = by_key[named_view_palette_key(name)]
            assert row.title == label
            assert row.stem == label
            assert row.group == 'View'
            assert row.action_attr == named_view_action_attr(name)
            assert row.shortcut == NAMED_VIEW_NUMPAD.get(name, '')
            assert {'view', 'snap', 'viewcube', 'orient'} <= set(row.keywords)
            if name == ISO_SNAP:
                assert row.key == 'isometric'
                assert 'front_top_right' not in row.keywords
                assert 'front_top_right' not in row.haystack
                assert row.keywords[-1] == 'iso'
                assert 'Iso' not in (row.title, row.stem)
            else:
                assert name in row.keywords
                assert 'iso' not in row.keywords

    def test_home_stays_a_separate_catalog_row(self):
        home = _palette_by_key()['home']
        assert home.title == 'Home'
        assert home.stem == 'Home'
        assert home.action_attr == '_home_action'
        assert home.handler == '_activate_home'
        assert home.key not in NAMED_VIEW_SNAPS
        assert home.key not in _NAMED_VIEW_KEYS
        assert ISO_SNAP != 'home'
        titles = [cmd.title for cmd in PALETTE_COMMANDS]
        assert titles.count('Home') == 1
        assert titles.count('Isometric') == 1
        assert 'Iso' not in titles

    def test_isometric_and_home_tooltips_tell_them_apart(self):
        iso = named_view_tooltip(ISO_SNAP)
        assert iso == f'{ISO_HINT} ({NAMED_VIEW_NUMPAD[ISO_SNAP]})'
        assert 'direction only' in iso
        assert 'load-time framing' in iso
        assert 'Home' in iso
        assert 'known-good' in HOME_HINT
        assert 'when the model loaded' in HOME_HINT
        assert 'direction only' not in HOME_HINT
        assert HOME_HINT != iso
        assert named_view_tooltip('front') == (
            'Snap the camera to the Front view. (Num 1)')
        assert named_view_tooltip('back') == 'Snap the camera to the Back view.'


class TestPaletteCatalog:
    def test_ctrl_k_queries_each_have_one_named_view_row(self):
        for query, key, _snap in _PALETTE_QUERIES:
            hits = filter_commands(query)
            named = [cmd for cmd in hits if cmd.key in _NAMED_VIEW_KEYS]
            assert [cmd.key for cmd in named] == [key]
            exact = [cmd for cmd in hits if cmd.title.casefold() == query]
            assert [cmd.key for cmd in exact] == [key]

    def test_front_top_right_queries_each_give_one_view_row(self):
        for query in ('front', 'top', 'right'):
            hits = filter_commands(query)
            named = [cmd for cmd in hits if cmd.key in _NAMED_VIEW_KEYS]
            assert [cmd.key for cmd in named] == [query], query
            assert all(cmd.key != 'isometric' for cmd in named)


def _view_menu(window):
    bar = window.menuBar()
    for action in bar.actions():
        menu = action.menu()
        if menu is not None and action.text().replace('&', '') == 'View':
            return menu
    raise AssertionError('no View menu')


def _standard_views_menu(window):
    for action in _view_menu(window).actions():
        menu = action.menu()
        if menu is not None and action.text().replace('&', '') == 'Standard Views':
            return menu
    raise AssertionError('no Standard Views submenu')


def _view_titles(window):
    return [a.text().replace('&', '') for a in _view_menu(window).actions()
            if not a.isSeparator()]


@pytest.fixture(scope='module')
def qapp():
    from ._qt import require_editor_qt

    require_editor_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication

    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import closing, without_gl

    with without_gl():
        built = KenformaMainWindow()
    yield built
    closing(built, destroy=True)


@pytest.mark.display
class TestNamedViewChrome:
    def test_standard_views_submenu_lists_seven_in_order(self, window):
        menu = _standard_views_menu(window)
        titles = [a.text().replace('&', '') for a in menu.actions()
                  if not a.isSeparator()]
        assert titles == [VIEW_LABEL[name] for name in NAMED_VIEW_SNAPS]
        assert titles == [
            'Front', 'Back', 'Left', 'Right', 'Top', 'Bottom', 'Isometric',
        ]
        assert 'Iso' not in titles
        assert 'Home' not in titles

    def test_home_stays_on_the_view_menu(self, window):
        titles = _view_titles(window)
        assert 'Home' in titles
        assert 'Standard Views' in titles
        assert titles.index('Home') < titles.index('Standard Views')
        assert 'Front' not in titles
        assert 'Back' not in titles
        assert 'Isometric' not in titles
        home = window._home_action
        assert home in _view_menu(window).actions()
        assert home.text().replace('&', '') == 'Home'
        assert home not in _standard_views_menu(window).actions()

    def test_numpad_display_text_is_not_a_window_binding(self, window):
        from kenforma.ui.viewcube import named_view_action_attr as attr_for

        for name in NAMED_VIEW_SNAPS:
            action = getattr(window, attr_for(name))
            assert action.shortcut().isEmpty()
            assert action.shortcuts() == []
            assert action.toolTip() == named_view_tooltip(name)
            chord = NAMED_VIEW_NUMPAD.get(name)
            if chord:
                assert chord in action.toolTip()
        home = window._home_action
        assert home.toolTip() == HOME_HINT
        iso = getattr(window, attr_for(ISO_SNAP))
        assert 'direction only' in iso.toolTip()
        assert 'load-time framing' in iso.toolTip()
        assert home.toolTip() != iso.toolTip()

    def test_triggering_back_shows_back_view(self, window, monkeypatch):
        seen = []

        def _snap(name):
            seen.append(name)
            return True

        monkeypatch.setattr(window._viewport, '_snap_viewcube', _snap)
        back = next(
            a for a in _standard_views_menu(window).actions()
            if a.text().replace('&', '') == 'Back')
        back.trigger()
        assert seen == ['back']
        assert window._statusbar._msg_label.text() == 'Back view'

    def test_palette_rows_snap_through_numpad_slot(self, window, monkeypatch):
        from kenforma.ui.viewcube import named_view_action_attr as attr_for

        seen = []

        def _snap(name):
            seen.append(name)
            return True

        monkeypatch.setattr(window._viewport, '_snap_viewcube', _snap)
        for query, key, snap in _PALETTE_QUERIES:
            seen.clear()
            window._open_command_palette()
            pal = window._command_palette
            pal._query.setText(query)
            titles = pal.visible_titles()
            assert titles.count(VIEW_LABEL[snap]) == 1
            named = [
                row.spec.key for row in pal._visible
                if row.spec.key in _NAMED_VIEW_KEYS
            ]
            assert named == [key]
            painted = [
                pal._list.item(i).text()
                for i in range(pal._list.count())
            ]
            chord = NAMED_VIEW_NUMPAD.get(snap, '')
            if chord:
                assert any(
                    VIEW_LABEL[snap] in text and chord in text
                    for text in painted)
            action = getattr(window, attr_for(snap))
            assert action is not None
            pal._list.setCurrentRow(titles.index(VIEW_LABEL[snap]))
            pal._activate_current()
            assert seen == [snap]
            assert window._statusbar._msg_label.text() == (
                f'{VIEW_LABEL[snap]} view')
            if pal.isVisible():
                pal.hide()

    def test_standard_views_disabled_on_drawing_tab(self, window, monkeypatch):
        from kenforma.ui.viewcube import named_view_action_attr as attr_for

        seen = []

        def _snap(name):
            seen.append(name)
            return True

        monkeypatch.setattr(window._viewport, '_snap_viewcube', _snap)
        monkeypatch.setattr(window._viewport, 'drawing_tab_active', lambda: True)
        window._sync_named_view_actions()
        assert window._named_views_allowed() is False
        for name in NAMED_VIEW_SNAPS:
            action = getattr(window, attr_for(name))
            assert action.isEnabled() is False
            action.trigger()
        assert seen == []
        assert window._snap_numpad_view('front') is False
        assert window._snap_numpad_view(ISO_SNAP) is False

        monkeypatch.setattr(window._viewport, 'drawing_tab_active', lambda: False)
        window._sync_named_view_actions()
        assert window._named_views_allowed() is True
        for name in NAMED_VIEW_SNAPS:
            assert getattr(window, attr_for(name)).isEnabled() is True
        getattr(window, attr_for('front')).trigger()
        assert seen == ['front']

    def test_menu_row_and_viewcube_face_write_the_same_az_el(
            self, window, monkeypatch):
        """Front menu and the Front cube face share apply_named_view.

        Real OrbitCamera. ``_snap_viewcube`` is not patched. No fit.
        Duration 0 so the pin reads the end pose immediately.
        """
        from kenforma.ui.gl.camera import OrbitCamera
        from kenforma.ui.viewcube import NAMED_VIEWS, apply_named_view
        from .test_ui_named_view_animation import finish_named_view_animation

        monkeypatch.setattr(window._viewport, 'NAMED_VIEW_ANIMATION_MS', 0)

        class _GL:
            def __init__(self, camera):
                self._camera = camera

            def update(self):
                return None

        menu_cam = OrbitCamera()
        menu_cam.azimuth = 17.0
        menu_cam.elevation = 11.0
        menu_cam.distance = 0.42
        cube_cam = OrbitCamera()
        cube_cam.azimuth = 17.0
        cube_cam.elevation = 11.0
        cube_cam.distance = 0.42
        window._viewport._gl_widget = _GL(menu_cam)
        front = next(
            a for a in _standard_views_menu(window).actions()
            if a.text().replace('&', '') == 'Front')
        front.trigger()
        finish_named_view_animation(window)
        assert apply_named_view(cube_cam, 'front') is True
        assert menu_cam.azimuth == cube_cam.azimuth
        assert menu_cam.elevation == cube_cam.elevation
        assert (menu_cam.azimuth, menu_cam.elevation) == NAMED_VIEWS['front']
        assert menu_cam.distance == pytest.approx(0.42)
        assert cube_cam.distance == pytest.approx(0.42)
