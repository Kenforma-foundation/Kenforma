"""
tests/test_ui_code_editor_pane.py
=================================
The code editor pane cannot be dragged to nothing, and View → Show
Code Editor brings it back.

Settings go to an ini under ``tmp_path``. Nothing here reads the
machine's QSettings.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings, Qt                         # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QShortcut         # noqa: E402
from PyQt6.QtTest import QTest                                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QSizePolicy, QWidget  # noqa: E402

from kenforma.ui.mainwindow import (                           # noqa: E402
    _CODE_EDITOR_SHOWN_KEY,
    _EDITOR_PANE_MIN_WIDTH,
    _MAIN_SPLITTER_STATE_KEY,
    _RIGHT_DOCK_DEFAULT_WIDTH,
    KenformaMainWindow,
)
from kenforma.ui.viewport import _VIEWPORT_MIN_WIDTH           # noqa: E402
from kenforma.ui.primary_chrome import (                       # noqa: E402
    CHORD_CODE_EDITOR,
    HELP_CHORDS,
)
from ._ui_window import (                                   # noqa: E402
    assert_active_for_keys, closing, present_active, without_gl,
)

pytestmark = pytest.mark.display

_MENU_LABEL = 'Show Code &Editor'
_SHEET_TEXT = 'Show or hide the code editor'

#: kf-runner-cpu-2 (job 111049201169) missed the #3059 dock pin by
#: 2 px (272 vs 274). aduggleby-cpu-2 and later main ci passed.
#: Fonts / DPI on that runner, not layout.
#: Windows native runner painted 280 vs 274.
#: ``_expected_right_dock_width`` snaps to this runner's Hour-path
#: hint when that hint is within the platform tolerance of the
#: 274 pin — one tolerance. The default-split assert then
#: compares exactly.
_OFFSCREEN_SPLIT_PX = 6 if sys.platform == 'win32' else 2


def _expected_right_dock_width(dock):
    """Default-split dock width from this runner's Hour-path hint.

    ``_RIGHT_DOCK_DEFAULT_WIDTH`` (274) is that hint on
    aduggleby-cpu-2. When this runner's ``sizeHint`` is within
    the platform tolerance (2 px on Linux, 6 px on Windows),
    return the hint so a 272 or 280 px paint is not a failure.
    The default-split assert compares to this value exactly;
    do not add slack on top.
    """
    inner = dock.widget()
    hint = int(
        inner.sizeHint().width() if inner is not None else dock.sizeHint().width())
    pin = _RIGHT_DOCK_DEFAULT_WIDTH
    if abs(hint - pin) <= _OFFSCREEN_SPLIT_PX:
        return hint
    return pin


def _chip_text_advance(chip):
    """Advance of the painted chip text on this runner's font."""
    return chip.fontMetrics().horizontalAdvance(chip.text())


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / 'settings.ini'


@pytest.fixture
def projects(tmp_path):
    d = tmp_path / 'projects'
    d.mkdir()
    (d / '.git').mkdir()
    return d


@pytest.fixture
def window(qapp, tmp_path, settings_file, projects, monkeypatch):
    """A real main window whose QSettings live under tmp_path."""
    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    store.setValue('projectsDir', str(projects))
    store.sync()

    with without_gl():
        w = KenformaMainWindow()
        try:
            yield w
        finally:
            closing(w, destroy=True)


def _mapped_in(widget, ancestor):
    """True when ``widget``'s rect lies inside ``ancestor``."""
    top_left = widget.mapTo(ancestor, widget.rect().topLeft())
    bottom_right = widget.mapTo(ancestor, widget.rect().bottomRight())
    return ancestor.rect().contains(top_left) and ancestor.rect().contains(
        bottom_right)


def _visible_right_dock(window):
    """The right-hand dock that is on screen (Hour path or Named faces)."""
    for name in (
        '_hour_path_dock', '_named_face_dock', '_feature_dag_dock',
        '_jarvis_dock', '_interference_dock', '_configuration_dock',
        '_pmi_dock',
    ):
        dock = getattr(window, name, None)
        if dock is None or dock.isHidden() or not dock.isVisible():
            continue
        if dock.x() >= 0 and dock.width() > 0:
            return dock
    raise AssertionError('no visible right dock')


def _present(window):
    """Give the splitter a real width. Offscreen still lays this out."""
    window.resize(1400, 900)
    present_active(window)
    QApplication.processEvents()
    assert_active_for_keys(window)


def _action_shortcut_strings(window):
    """Every QAction shortcut string reachable from the window."""
    seen = set()
    found = []

    def consider(action):
        if action is None or action.isSeparator() or id(action) in seen:
            return
        seen.add(id(action))
        for sequence in action.shortcuts():
            text = sequence.toString()
            if text:
                found.append(text)
        menu = action.menu()
        if menu is not None:
            for child in menu.actions():
                consider(child)

    for action in window.actions():
        consider(action)
    bar = window.menuBar()
    if bar is not None:
        for action in bar.actions():
            consider(action)
    toolbar = getattr(window, '_toolbar', None)
    if toolbar is not None:
        for action in toolbar.actions():
            consider(action)
    return found


def _view_actions(window):
    bar = window.menuBar()
    for action in bar.actions():
        menu = action.menu()
        if menu is not None and action.text().replace('&', '') == 'View':
            return menu.actions()
    raise AssertionError('no View menu')


def _zero_width_state(qapp):
    """A real splitter blob whose left pane was stored at 0."""
    from PyQt6.QtWidgets import QSplitter

    left, right = QWidget(), QWidget()
    splitter = QSplitter(Qt.Orientation.Horizontal)
    splitter.addWidget(left)
    splitter.addWidget(right)
    splitter.resize(1400, 800)
    splitter.show()
    qapp.processEvents()
    splitter.setSizes([0, 1400])
    qapp.processEvents()
    assert splitter.sizes()[0] == 0
    return splitter.saveState()


@pytest.mark.xdist_group('real_display_focus')
class TestShowCodeEditor:

    def test_a_fresh_window_keeps_the_editor_wider_than_the_floor(self, window):
        """A fresh 1400 px window must not pin the editor at 240.

        The drag floor is 240, the collapse threshold. The 560 px
        default is the opening width. The viewport's chrome must not
        eat that default down to the floor.
        """
        _present(window)
        assert window._left_pane.minimumWidth() == 240
        assert window._editor.width() == 480
        assert window._main_splitter.sizes()[0] == 480
        assert window._code_editor_action.isChecked()

    def test_dragging_the_editor_to_200_stops_at_the_collapse_floor(
            self, window):
        """The handle clamps at 240. Hiding is View → Show Code Editor.

        Show and resize only. This does not take keyboard focus, so
        it is not one of the 59 ``real_display_focus`` tests.
        """
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        splitter = window._main_splitter
        splitter.moveSplitter(200, 1)
        QApplication.processEvents()
        assert not window._left_pane.isHidden()
        assert splitter.sizes()[0] == 240
        assert window._left_pane.width() == 240

    def test_the_editor_pane_can_narrow_to_320(self, window):
        """#3039: a 320 px editor is a resize, not a hide.

        320 sits above ``_EDITOR_PANE_MIN_WIDTH`` (240, the #2553
        collapse floor) and below the 480 px drag floor #2715 added
        when the AI panel left. It is about 40 columns of 12pt mono
        — a usable glance width while the 3D view is wide.

        Effective minimum is ``max(minimumWidth, minimumSizeHint)``
        of the left pane (the splitter widget that holds the
        editor). On main that is 480 from
        ``_EDITOR_PANE_DRAG_FLOOR``, so ``moveSplitter(320)`` stays
        at 480. The pane's own hint is only ~70 (KenformaEditor);
        the viewport's ~1031 hint (BoxSelectFilterBar +
        FeatureTreePanel) is why that floor was added.

        Show and resize only — not ``present_active``. This is not
        a keyboard-focus test and must not grow the
        ``real_display_focus`` count.
        """
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        pane = window._left_pane
        splitter = window._main_splitter
        effective = max(pane.minimumWidth(), pane.minimumSizeHint().width())
        assert effective <= 320
        splitter.moveSplitter(320, 1)
        QApplication.processEvents()
        assert splitter.sizes()[0] == 320
        assert pane.width() == 320

    def test_a_fresh_1400_window_keeps_the_default_split(self, window):
        """QA1 A1: dock ~Hour-path hint, editor 480, filter unclipped.

        Show and resize only — not ``present_active``. Expected dock
        width is this runner's Hour-path ``sizeHint`` when it is
        within the platform tolerance of the 274 pin (#3077:
        kf-runner-cpu-2 painted 272; Windows native painted 280).
        That snap is the only tolerance; the assert is exact.
        That is still the default split, not the ~483 leftover.
        """
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert window.width() == 1400
        dock = _visible_right_dock(window)
        expected = _expected_right_dock_width(dock)
        assert dock.width() == expected, (
            dock.width(), expected, dock.sizeHint().width())
        assert dock.width() < 400, dock.width()
        assert window._editor.width() == 480
        assert window._main_splitter.sizes()[0] == 480
        viewport = window._viewport
        header = viewport._header_row
        bar = viewport._box_filter_bar
        for btn in (
            *bar._buttons.values(), bar._through, bar._lasso,
        ):
            assert _mapped_in(btn, header), (btn.text(), btn.geometry(), header.rect())
            advance = btn.fontMetrics().horizontalAdvance(btn.text())
            assert btn.width() >= advance, (btn.text(), btn.width(), advance)
        empty = viewport._empty_label
        assert empty.isVisible()
        assert 'Run a .kenforma file' in empty.text()
        assert _mapped_in(empty, viewport)

    def test_box_filter_and_viewport_size_policies(self, window):
        """QA1 A3: N6 / N7 / N7b / N8. Show and resize only."""
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        bar = window._viewport._box_filter_bar
        assert bar.minimumSizeHint().width() == 0
        assert bar.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Preferred
        assert bar.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Fixed
        vp = window._viewport
        assert vp.sizePolicy().horizontalPolicy() == QSizePolicy.Policy.Expanding
        assert vp.sizePolicy().verticalPolicy() == QSizePolicy.Policy.Expanding
        assert (
            window._hour_path_dock.sizePolicy().horizontalPolicy()
            == QSizePolicy.Policy.Maximum)
        assert vp._mode_chip.sizePolicy().horizontalPolicy() == (
            QSizePolicy.Policy.Minimum)
        assert vp._home_btn.sizePolicy().horizontalPolicy() == (
            QSizePolicy.Policy.Minimum)
        assert vp._fit_btn.sizePolicy().horizontalPolicy() == (
            QSizePolicy.Policy.Minimum)

    def test_dragging_the_editor_wide_keeps_the_3d_header_usable(self, window):
        """A drag just past the 3D floor stops at 480 with Home / Fit in view.

        ``moveSplitter(10000)`` collapses a collapsible viewport, so
        that drag never reaches the floor asserts. This one asks for
        470 px on the 3D side — just under 480 — and checks the
        clamp. Collapse is a second assert. Show and resize only.
        """
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        splitter = window._main_splitter
        viewport = window._viewport
        splitter.moveSplitter(
            splitter.width() - splitter.handleWidth() - 470, 1)
        QApplication.processEvents()
        assert splitter.sizes()[1] == 480
        assert _VIEWPORT_MIN_WIDTH == 480
        header = viewport._header_row
        chip = viewport._mode_chip
        assert chip.text() == 'SOLID'
        advance = _chip_text_advance(chip)
        # Readable: the widget and its contentsRect (text box after
        # padding/margin/border) hold the live advance. #3092 sizes
        # the chip from fontMetrics after the stylesheet.
        assert chip.width() >= advance, (chip.width(), advance)
        assert chip.contentsRect().width() >= advance, (
            chip.contentsRect().width(), advance, chip.devicePixelRatioF())
        assert _mapped_in(chip, header)
        home = viewport._home_btn
        fit = viewport._fit_btn
        chip_right = chip.mapTo(header, chip.rect().topRight()).x()
        home_left = home.mapTo(header, home.rect().topLeft()).x()
        home_right = home.mapTo(header, home.rect().topRight()).x()
        fit_left = fit.mapTo(header, fit.rect().topLeft()).x()
        assert chip_right < home_left
        assert home_right < fit_left
        for btn in (home, fit):
            assert _mapped_in(btn, header), (
                btn.objectName(), btn.geometry(), header.rect())
            assert btn.width() >= btn.fontMetrics().horizontalAdvance(btn.text()), (
                btn.objectName(), btn.text(), btn.width())
        splitter.moveSplitter(10_000, 1)
        QApplication.processEvents()
        assert splitter.sizes()[1] == 0

    def test_a_second_show_keeps_the_user_split(self, window):
        """A hide/show must not reset a 320 px editor to 480.

        Show and resize only — not ``present_active``.
        """
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        splitter = window._main_splitter
        splitter.moveSplitter(320, 1)
        QApplication.processEvents()
        assert splitter.sizes()[0] == 320
        window.hide()
        QApplication.processEvents()
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert splitter.sizes()[0] == 320

    def test_lead_acceptance_brings_a_zero_split_back(self, window):
        """The demo failure: the left pane is forced to 0, then the
        View action puts the editor back at a real width."""
        _present(window)
        splitter = window._main_splitter
        total = max(sum(splitter.sizes()), splitter.width(), 1400)
        splitter.setSizes([0, total])
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert window._editor.width() > 200
        assert splitter.sizes()[0] > 200
        assert window._code_editor_action.isChecked()

    def test_set_sizes_cannot_collapse_the_editor(self, window):
        _present(window)
        splitter = window._main_splitter
        total = max(sum(splitter.sizes()), splitter.width(), 1400)
        splitter.setSizes([0, total])
        QApplication.processEvents()
        assert not window._left_pane.isHidden()
        assert splitter.sizes()[0] >= _EDITOR_PANE_MIN_WIDTH
        assert window._left_pane.width() >= _EDITOR_PANE_MIN_WIDTH

    def test_move_splitter_cannot_collapse_the_editor(self, window):
        _present(window)
        splitter = window._main_splitter
        splitter.moveSplitter(0, 1)
        QApplication.processEvents()
        assert not window._left_pane.isHidden()
        assert splitter.sizes()[0] >= _EDITOR_PANE_MIN_WIDTH

    def test_unchecking_hides_and_rechecking_restores(self, window):
        _present(window)
        splitter = window._main_splitter
        viewport_before = window._viewport.width()
        assert window._code_editor_action.isChecked()
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert window._left_pane.isHidden()
        assert not window._code_editor_action.isChecked()
        assert not window._viewport.isHidden()
        assert splitter.sizes()[1] > 200
        assert window._viewport.width() >= viewport_before
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert not window._left_pane.isHidden()
        assert window._code_editor_action.isChecked()
        assert window._editor.width() > 200
        assert splitter.sizes()[0] > 200

    def test_hiding_the_editor_shows_a_hidden_viewport(self, window):
        _present(window)
        window._toggle_viewport()
        QApplication.processEvents()
        assert window._viewport.isHidden()
        assert not window._left_pane.isHidden()
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert window._left_pane.isHidden()
        assert not window._viewport.isHidden()
        assert window._viewport.width() > 200

    def test_viewport_toggle_still_hides_only_the_view(self, window):
        _present(window)
        window._toggle_viewport()
        assert window._viewport.isHidden()
        assert not window._left_pane.isHidden()
        window._toggle_viewport()
        assert not window._viewport.isHidden()

    def test_focus_moves_with_the_pane(self, window):
        _present(window)
        window._editor.setFocus()
        QApplication.processEvents()
        assert QApplication.focusWidget() is window._editor
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert window._left_pane.isHidden()
        assert QApplication.focusWidget() is window._viewport
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert QApplication.focusWidget() is window._editor

    def test_ctrl_e_fires_while_the_editor_has_focus(self, window):
        _present(window)
        window._editor.setFocus()
        QApplication.processEvents()
        assert_active_for_keys(window)
        QTest.keyClick(
            window._editor, Qt.Key.Key_E, Qt.KeyboardModifier.ControlModifier)
        QApplication.processEvents()
        assert window._left_pane.isHidden()
        assert not window._code_editor_action.isChecked()
        # The chord hides the editor while Ctrl is down, so the
        # matching key release never lands. A later Alt+left orbit
        # test ORs the event with the keys Qt still thinks are held,
        # and Ctrl+Alt is selection, not orbit. Release Ctrl here.
        focus = QApplication.focusWidget() or window
        QTest.keyRelease(focus, Qt.Key.Key_Control)
        QApplication.processEvents()
        assert not (
            QApplication.keyboardModifiers()
            & Qt.KeyboardModifier.ControlModifier)


def _spy_editor_set_focus(window, monkeypatch):
    """Count Python ``setFocus`` on the editor. C++ focus is not seen."""
    calls = []
    real = window._editor.setFocus

    def spy(*args, **kwargs):
        calls.append(True)
        return real(*args, **kwargs)

    monkeypatch.setattr(window._editor, 'setFocus', spy)
    return calls


class TestLaunchEditorFocus:
    """#3089: first-show caret. Not a keyboard-focus test."""

    def test_first_show_puts_the_caret_back_once(self, window, monkeypatch):
        """The first-show singleShot must call setFocus exactly once.

        A hide/show must not queue another. Deleting the singleShot
        in ``showEvent`` leaves this at 0.
        """
        calls = _spy_editor_set_focus(window, monkeypatch)
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert len(calls) == 1
        window.hide()
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        assert len(calls) == 1

    def test_a_hidden_pane_is_left_hidden(self, window, monkeypatch):
        calls = _spy_editor_set_focus(window, monkeypatch)
        window._left_pane.setVisible(False)
        window._apply_launch_editor_focus()
        assert window._left_pane.isHidden()
        assert calls == []


# The wide chip font goes in the chip's own QSS, not setFont(): an
# application stylesheet (QWidget { font-size: 13px }, installed by
# set_current_theme via _repaint_application) beats setFont() and the
# label reports pointSize() == -1. A px size in the chip's ID rule
# wins over the app rule, as the product's own 11px chip rule does.
WIDE_CHIP_PX = 29


def _size_wide_chip(window):
    from kenforma.ui.mate_chrome import (
        CHIP_PAD_H, CHIP_PAD_V, CHIP_MARGIN_H, CHIP_MARGIN_V,
        CHIP_BORDER_PX, CHIP_FONT_PX, mode_chip_labels,
    )
    from kenforma.ui.mode_chip import size_mode_chip

    window.resize(1400, 900)
    window.show()
    QApplication.processEvents()
    chip = window._viewport._mode_chip
    chip.setStyleSheet(
        'QLabel#authoringModeChip {'
        f' padding: {CHIP_PAD_V}px {CHIP_PAD_H}px;'
        f' margin: {CHIP_MARGIN_V}px {CHIP_MARGIN_H}px;'
        f' border: {CHIP_BORDER_PX}px solid #313244;'
        f' font-size: {WIDE_CHIP_PX}px; font-weight: bold;'
        " font-family: monospace; }"
    )
    size_mode_chip(chip)
    chip.updateGeometry()
    QApplication.processEvents()
    longest = max(
        chip.fontMetrics().horizontalAdvance(label)
        for label in mode_chip_labels()
    )
    small = QFont(chip.font())
    small.setPixelSize(CHIP_FONT_PX)
    small_advance = max(
        QFontMetrics(small).horizontalAdvance(label)
        for label in mode_chip_labels()
    )
    return chip, longest, small_advance


def _assert_chip_holds(chip, longest, small_advance):
    assert chip.font().pixelSize() == WIDE_CHIP_PX
    assert chip.font().bold() is True
    assert longest > small_advance
    assert chip.contentsRect().width() >= longest, (
        chip.contentsRect().width(), longest)
    assert chip.width() >= longest, (chip.width(), longest)


class TestModeChipFontWidth:
    """#3092: chip min-width follows live fontMetrics, not runner fonts."""

    def test_mode_chip_holds_longest_label_on_a_wide_fallback_font(self, window):
        app = QApplication.instance()
        previous = app.styleSheet()
        try:
            app.setStyleSheet('')
            _assert_chip_holds(*_size_wide_chip(window))
        finally:
            app.setStyleSheet(previous)

    def test_mode_chip_holds_longest_label_under_the_app_stylesheet(self, window):
        """Display-tier order ran set_current_theme first: app QSS live."""
        from kenforma.ui.app import application_stylesheet
        from kenforma.ui.theme import current_theme

        app = QApplication.instance()
        previous = app.styleSheet()
        try:
            app.setStyleSheet(application_stylesheet(current_theme()))
            assert 'font-size: 13px' in app.styleSheet()
            _assert_chip_holds(*_size_wide_chip(window))
        finally:
            app.setStyleSheet(previous)
        assert app.styleSheet() == previous

    def test_drawing_chip_width_does_not_jump_across_modes(self, window):
        """#3206 UI F1: DRAWING's glyph box can be 1 px wider than advance.

        Stubbed metrics, not the runner font: DRAWING advance 50, box 51.
        """
        from kenforma.ui.mate_chrome import (
            LATCH_HARD, chrome_for, mode_chip_labels,
        )
        from kenforma.ui.mode_chip import _label_paint_width

        class _Rect:
            def __init__(self, width):
                self._width = width

            def width(self):
                return self._width

        class _StubMetrics:
            _advance = {'SOLID': 40, 'DRAWING': 50, 'SKETCH': 45, 'MATE': 38}
            _box = {'SOLID': 40, 'DRAWING': 51, 'SKETCH': 45, 'MATE': 38}

            def horizontalAdvance(self, label):
                return self._advance[label]

            def boundingRect(self, label):
                return _Rect(self._box[label])

        metrics = _StubMetrics()
        assert mode_chip_labels() == ('SOLID', 'DRAWING', 'SKETCH', 'MATE')
        assert _label_paint_width(metrics, 'DRAWING') == 51
        assert _label_paint_width(metrics, 'SOLID') == 40
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        viewport = window._viewport
        chip = viewport._mode_chip
        chip.fontMetrics = lambda: metrics
        widths = []
        for chrome, drawing in (
            (chrome_for(), False),
            (chrome_for(), True),
            (chrome_for(sketch=True), False),
            (chrome_for(mate_latch=LATCH_HARD), False),
        ):
            viewport.drawing_tab_active = lambda drawing=drawing: drawing
            viewport._paint_authoring_chrome(chrome)
            widths.append(chip.minimumWidth())
        assert widths == [81, 81, 81, 81]
        viewport.drawing_tab_active = lambda: True
        viewport._paint_authoring_chrome(chrome_for())
        assert chip.text() == 'DRAWING'
        assert chip.minimumWidth() == 81


class TestTheChordAndTheMenu:

    def test_the_shortcut_is_the_registry_chord(self, window):
        assert (
            window._code_editor_action.shortcut().toString()
            == CHORD_CODE_EDITOR
        )
        assert CHORD_CODE_EDITOR == 'Ctrl+E'

    def test_the_menu_label_and_sheet_row_are_pinned(self, window):
        assert window._code_editor_action.text() == _MENU_LABEL
        titles = [action.text() for action in _view_actions(window)]
        assert titles[0] == 'Toggle &Viewport'
        assert titles[1] == _MENU_LABEL
        rows = [row for row in HELP_CHORDS if row.chord == CHORD_CODE_EDITOR]
        assert len(rows) == 1
        assert rows[0].action == _SHEET_TEXT
        assert rows[0].group == 'View / Navigate'

    def test_the_chord_is_not_used_twice(self, window):
        assert [row.chord for row in HELP_CHORDS].count(CHORD_CODE_EDITOR) == 1
        assert _action_shortcut_strings(window).count(CHORD_CODE_EDITOR) == 1
        shortcut_chords = []
        for shortcut in window.findChildren(QShortcut):
            text = shortcut.key().toString()
            if text:
                shortcut_chords.append(text)
        assert CHORD_CODE_EDITOR not in shortcut_chords

    def test_install_lists_the_chord(self):
        install = (
            Path(__file__).resolve().parents[1] / 'INSTALL.md'
        ).read_text(encoding='utf-8')
        assert f'| `{CHORD_CODE_EDITOR}` | {_SHEET_TEXT} |' in install


@pytest.mark.xdist_group('real_display_focus')
class TestSplitterPersistence:

    def _reopen(self, qapp, settings_file, projects, monkeypatch, tmp_path):
        def _settings(self):
            return QSettings(str(settings_file), QSettings.Format.IniFormat)

        monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
        home = tmp_path / 'home-reopen'
        home.mkdir(exist_ok=True)
        monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
        monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
        monkeypatch.delenv('LOCALAPPDATA', raising=False)
        store = QSettings(str(settings_file), QSettings.Format.IniFormat)
        if store.value('projectsDir', '') in ('', None):
            store.setValue('projectsDir', str(projects))
            store.sync()
        with without_gl():
            return KenformaMainWindow()

    def test_a_hidden_editor_comes_back_hidden(
            self, qapp, window, settings_file, projects, monkeypatch,
            tmp_path):
        _present(window)
        window._code_editor_action.trigger()
        QApplication.processEvents()
        assert window._left_pane.isHidden()
        window._dirty = False
        window.close()
        store = QSettings(str(settings_file), QSettings.Format.IniFormat)
        shown = store.value(_CODE_EDITOR_SHOWN_KEY)
        assert shown in (False, 'false')
        again = self._reopen(
            qapp, settings_file, projects, monkeypatch, tmp_path)
        try:
            _present(again)
            assert again._left_pane.isHidden()
            assert not again._code_editor_action.isChecked()
            assert not again._viewport.isHidden()
        finally:
            closing(again, destroy=True)

    def test_a_saved_320_editor_survives_the_first_show(
            self, qapp, window, settings_file, projects, monkeypatch,
            tmp_path):
        """A returning 320 px editor must not be forced to 480 on show."""
        window.resize(1400, 900)
        window.show()
        QApplication.processEvents()
        QApplication.processEvents()
        splitter = window._main_splitter
        splitter.moveSplitter(320, 1)
        QApplication.processEvents()
        assert splitter.sizes()[0] == 320
        window._dirty = False
        window.close()
        QApplication.processEvents()
        again = self._reopen(
            qapp, settings_file, projects, monkeypatch, tmp_path)
        try:
            again.resize(1400, 900)
            again.show()
            QApplication.processEvents()
            QApplication.processEvents()
            assert again._main_splitter.sizes()[0] == 320
        finally:
            closing(again, destroy=True)

    def test_a_corrupt_state_uses_the_default_layout(
            self, qapp, settings_file, projects, monkeypatch, tmp_path):
        store = QSettings(str(settings_file), QSettings.Format.IniFormat)
        store.setValue('projectsDir', str(projects))
        store.setValue(_MAIN_SPLITTER_STATE_KEY, 'not-a-splitter')
        store.setValue(_CODE_EDITOR_SHOWN_KEY, True)
        store.sync()
        again = self._reopen(
            qapp, settings_file, projects, monkeypatch, tmp_path)
        try:
            _present(again)
            assert not again._left_pane.isHidden()
            assert again._code_editor_action.isChecked()
            assert again._editor.width() > 200
            assert again._main_splitter.sizes()[0] > 200
        finally:
            closing(again, destroy=True)

    def test_a_zero_width_state_uses_the_default_layout(
            self, qapp, settings_file, projects, monkeypatch, tmp_path):
        store = QSettings(str(settings_file), QSettings.Format.IniFormat)
        store.setValue('projectsDir', str(projects))
        store.setValue(_MAIN_SPLITTER_STATE_KEY, _zero_width_state(qapp))
        store.setValue(_CODE_EDITOR_SHOWN_KEY, True)
        store.sync()
        again = self._reopen(
            qapp, settings_file, projects, monkeypatch, tmp_path)
        try:
            _present(again)
            assert not again._left_pane.isHidden()
            assert again._code_editor_action.isChecked()
            assert again._editor.width() > 200
            assert again._main_splitter.sizes()[0] > 200
        finally:
            closing(again, destroy=True)
