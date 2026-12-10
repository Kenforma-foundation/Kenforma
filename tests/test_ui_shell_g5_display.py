"""G5/G10 Seat UI display tests. Listed in QUICK_XVFB_EXTRA."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.geometry._propagation import (  # noqa: E402
    format_shell_curvature_error,
)
from kenforma.ui.feature_edit import ShellEdit  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, offer_pick,
)
from kenforma.ui.context_menu import (  # noqa: E402
    FACE_IN_PART, KEY_CHAMFER, KEY_DRAFT, KEY_FILLET, KEY_PLACE_HOLE,
    KEY_SHELL, MenuGroup, MenuState, Target, entries_for,
)
from kenforma.ui.primary_chrome import (  # noqa: E402
    CHORD_SKETCH_TOOLS, primary_keys,
)
from kenforma.ui.shell_dialog import (  # noqa: E402
    CLICK_TO_OVERRIDE,
    NAMED_FACE_REQUIRED,
    OPENING_HAS_NO_THICKNESS,
    OPENINGS_ARE_COMPUTED,
    OVERRIDE_EMPTY,
    OVERRIDE_NEEDS_UNIT,
    OVERRIDE_NOT_A_NUMBER,
    OVERRIDE_NOT_POSITIVE,
    open_shell_place,
)
from kenforma.ui.shell_place import ShellPlacement  # noqa: E402
from ._ui_window import closing  # noqa: E402

pytestmark = pytest.mark.display


PART = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='box')\n"
    "part.extrude(profile, depth=10.0 * mm, name='Box')\n"
)

NAMED_SHELL = (
    PART
    + "part.shell(2.0 * mm, openings='Box.top', name='Skin')\n"
)

# Same r5 × 20 mm closed-top-open cylinder #3117 refuses at 6 mm.
CURVED = (
    "from kenforma.units import mm\n"
    "from kenforma.part import Part\n"
    "part = Part(name='r5_cyl')\n"
    "@part.sketch(part.XY_plane, name='disc')\n"
    "def disc(sk):\n"
    "    o = sk.point(0 * mm, 0 * mm, name='O')\n"
    "    sk.circle(o, radius=5 * mm, name='outer')\n"
    "    return sk\n"
    "part.extrude(disc, depth=20 * mm, name='Boss')\n"
    "part.shell(6 * mm, openings='Boss.top', name='Skin')\n"
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _isolate_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)

    def _settings(self):
        return store

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    return settings_file


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


def _panel_text(panel) -> str:
    return f'{panel._title.text()}\n{panel._body.toPlainText()}'


class TestShellReachableFromFeaturesAndRightClick:
    """Lead: Dimension stays on the bar. Shell is Features + face menu."""

    def test_dimension_stays_on_the_primary_toolbar(self, window):
        """Lead 2: Dimension stays on PRIMARY_TOOLBAR; Shell does not."""
        action = window._sketch_dimension_action
        assert action.toolTip() == 'Dimension (D)'
        assert action in window._toolbar.actions()
        assert 'sketch_dimension' in primary_keys()
        assert window._shell_action not in window._toolbar.actions()
        view = next(
            a.menu() for a in window.menuBar().actions()
            if a.menu() is not None
            and a.text().replace('&', '') == 'View')
        sketch_on_plane = next(
            a.menu() for a in view.actions()
            if a.menu() is not None
            and a.text().replace('&', '') == 'Sketch on Plane')
        assert action in sketch_on_plane.actions()
        assert action.text().replace('&', '') == 'Dimension (D)'
        assert CHORD_SKETCH_TOOLS == 'L / R / C / A / D / T / E'

    def test_features_menu_and_right_click_both_reach_place(self, window):
        assert 'shell' not in primary_keys()
        assert 'sketch_dimension' in primary_keys()
        assert window._shell_action not in window._toolbar.actions()
        assert window._shell_action.text() == 'S&hell…'
        assert window._shell_action.toolTip() == 'Shell — pick faces to open'
        features = next(
            action.menu() for action in window.menuBar().actions()
            if action.menu() is not None
            and action.text().replace('&', '') == 'Features')
        assert window._shell_action in features.actions()
        asked = []
        window._place_shell_on_face = asked.append
        window._shell_action.trigger()
        assert asked == ['']

        entries = entries_for(
            Target(FACE_IN_PART, None, 'Box.top'),
            MenuState(has_part=True))
        features = next(
            item for item in entries
            if isinstance(item, MenuGroup) and item.title == 'Features')
        assert [item.key for item in features.entries][:5] == [
            KEY_PLACE_HOLE, KEY_FILLET, KEY_CHAMFER, KEY_DRAFT, KEY_SHELL,
        ]
        shell_row = next(
            item for item in features.entries if item.key == KEY_SHELL)
        assert shell_row.label == 'Shell this face…'
        asked.clear()
        window._act_on_viewport_entry(
            type('Chosen', (), {'key': KEY_SHELL})(),
            Target(FACE_IN_PART, None, 'Box.top'))
        assert asked == ['Box.top']


class TestViewportOpeningsPick:

    def test_a_face_click_lands_in_openings(self, window):
        window._editor.setText(PART)
        window._run_now = lambda: None
        committed = []
        dialog = open_shell_place(
            window, '', unit='mm',
            on_commit=committed.append)
        dialog._thickness.setText('2')
        offer_pick('Box.top')
        assert dialog.openings() == ('Box.top',)
        offer_pick('Box.top')
        assert dialog.openings() == ()
        offer_pick('Box.bottom')
        dialog.accept()
        assert committed
        assert committed[0].openings == ('Box.bottom',)
        dialog.close()

    def test_removing_the_seed_face_stays_removed(self, window):
        window._run_now = lambda: None
        committed = []
        dialog = open_shell_place(
            window, 'Box.top', unit='mm',
            on_commit=committed.append)
        dialog._thickness.setText('2')
        assert dialog.openings() == ('Box.top',)
        offer_pick('Box.top')
        assert dialog.openings() == ()
        dialog.accept()
        assert committed
        assert committed[0].face == ''
        assert committed[0].openings == ()
        dialog.close()

    def test_add_override_picks_a_face(self, window):
        window._editor.setText(PART)
        dialog = open_shell_place(window, 'Box.top', unit='mm')
        dialog._thickness.setText('1')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        assert dialog._override_list.item(0).text() == 'Box.bottom = 3 mm'
        dialog.arm_override()
        offer_pick('Box.top')
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        assert dialog._note.text() == (
            "'Box.top' is an opening, so it has no wall thickness.")
        dialog.close()

    def test_face_selected_toggles_an_opening(self, window):
        """faceSelected → _pick_session_hit → toggle + _highlight_shell_pick."""
        window._editor.setText(PART)
        window._run_now = lambda: None
        dialog = open_shell_place(window, '', unit='mm')
        dialog._thickness.setText('2')
        payload = SimpleNamespace(identifier='Box.top')
        session = active()
        assert session is not None
        assert session.owner is dialog
        hits = []
        highlights = []
        real_hit = window._pick_session_hit
        real_hl = window._highlight_shell_pick

        def hit(payload_, session_):
            ident = real_hit(payload_, session_)
            hits.append(ident)
            return ident

        def hl(payload_, session_, hit_):
            highlights.append((payload_, session_, hit_))
            return real_hl(payload_, session_, hit_)

        window._pick_session_hit = hit
        window._highlight_shell_pick = hl
        gl = getattr(window._viewport, '_gl_widget', None)
        if gl is None or not hasattr(gl, 'faceSelected'):
            from PyQt6.QtCore import QObject, pyqtSignal

            class _FaceSignal(QObject):
                faceSelected = pyqtSignal(object)

            gl = _FaceSignal(window)
            window._viewport._gl_widget = gl
            gl.faceSelected.connect(window._on_face_selected)
        gl.faceSelected.emit(payload)
        assert hits == ['Box.top']
        assert highlights
        assert highlights[0][0] is payload
        assert highlights[0][1] is session
        assert highlights[0][2] == 'Box.top'
        assert dialog.openings() == ('Box.top',)
        gl.faceSelected.emit(payload)
        assert dialog.openings() == ()
        dialog.close()

    def test_cancel_and_esc_write_nothing(self, window):
        window._editor.setText(PART)
        dialog = open_shell_place(window, 'Box.top', unit='mm')
        dialog._thickness.setText('2')
        offer_pick('Box.bottom')
        dialog.cancel()
        assert 'part.shell(' not in window._editor.text()
        assert active() is None

    def test_run_closes_the_dialog_without_a_write(self, window):
        window._editor.setText(PART)
        dialog = open_shell_place(window, 'Box.top', unit='mm')
        dialog._thickness.setText('2')
        close_for_run()
        assert 'part.shell(' not in window._editor.text()
        assert active() is None
        assert dialog.isVisible() is False


class TestPlaceIsOneUndoStep:

    def test_one_undo_restores_the_pre_commit_source(self, window):
        window._editor.setText(PART)
        window._run_now = lambda: None
        before = window._editor.text()
        window._write_shell_placement(ShellPlacement(
            thickness=2.0, openings=()))
        assert 'part.shell(2.0 * mm)' in window._editor.text()
        assert window._statusbar._msg_label.text() == (
            'Placed shell 2.0 mm (closed)')
        assert window._apply_source_undo()
        assert window._editor.text() == before


class TestUserVisibleStrings:

    def test_literal_pins(self, window):
        assert OPENING_HAS_NO_THICKNESS.format(face='Box.top') == (
            "'Box.top' is an opening, so it has no wall thickness.")
        assert NAMED_FACE_REQUIRED == 'Shell takes a named face.'
        assert CLICK_TO_OVERRIDE == 'Click a face to add an override.'
        assert OPENINGS_ARE_COMPUTED == (
            'Openings are computed in the file — edit them there.')
        assert OVERRIDE_EMPTY == 'Override thickness is empty.'
        assert OVERRIDE_NOT_A_NUMBER == 'Override thickness is not a number.'
        assert OVERRIDE_NOT_POSITIVE == (
            'Override thickness must be positive.')
        assert OVERRIDE_NEEDS_UNIT == 'Override needs a unit (mm or inch).'
        assert window._shell_action.text() == 'S&hell…'
        assert window._shell_action.toolTip() == 'Shell — pick faces to open'
        dialog = open_shell_place(window, '', unit='mm')
        assert dialog._add_override.text() == 'Add override'
        assert dialog._remove_override.text() == 'Remove'
        assert dialog.filter_hit('xyz') == 'Shell takes a named face.'
        dialog.arm_override()
        assert dialog._note.text() == 'Click a face to add an override.'
        dialog.accept()
        assert dialog._note.text() == 'Shell needs a thickness in mm.'
        dialog.close()


class TestEditFeatureFaceThickness:

    def test_ok_rewrites_overrides_through_replace_spans(self, window):
        window._editor.setText(NAMED_SHELL)
        window._last_part = SimpleNamespace(
            features=[SimpleNamespace(
                name='Skin', kind='shell',
                params=dict(thickness_si=0.002, openings=['Box.top']))],
            active_features=[],
        )
        window._last_part.active_features = window._last_part.features
        window._selected_feature_name = 'Skin'
        window._run_now = lambda: None
        window._ask_shell_edit = lambda edit, unit='mm': ShellEdit(
            name=edit.name, thickness=1.0, openings=edit.openings,
            face_thickness=(('Box.bottom', 3.0, 'mm'),))
        window._edit_selected_feature()
        text = window._editor.text()
        assert "face_thickness={'Box.bottom': 3.0 * mm}" in text
        assert '1.0 * mm' in text
        assert window._apply_source_undo()
        assert 'face_thickness' not in window._editor.text()


class TestRunSurfacesTheCurvatureSentence:

    def test_the_sentence_reaches_the_error_panel_and_status_bar(
            self, window):
        sentence = format_shell_curvature_error(
            'Skin', 0.006, 0.005, 'Boss.lateral')
        window._editor.setText(CURVED)
        window._run_now()
        assert sentence in _panel_text(window._error_panel)
        assert sentence in window._statusbar._msg_label.text()
