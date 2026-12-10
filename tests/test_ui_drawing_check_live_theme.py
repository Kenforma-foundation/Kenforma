"""
tests/test_ui_drawing_check_live_theme.py
========================================
An already-open Drawing Check panel follows a live palette switch.

``set_current_theme`` restyles QApplication; the panel's StyleChange
handler refreshes local QSS and palettes in place. One panel instance
walks A→B→A and B→A→B. Theme change must not rebuild, recheck, or
stack document-change connections.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.drawing_check_panel import (
    EMPTY_STATE,
    RECHECK_LABEL,
    UNAVAILABLE_STATE,
    BASIS_ATTR,
    CheckRow,
    _BASIS_TOKEN_ATTR,
    _BG,
    _SEEN_TOKEN_ATTR,
    check_generation,
    update_check_drawing_enabled,
)
from kenforma.ui.theme import (
    PALETTE_A,
    PALETTE_B,
    chrome_tokens,
    contrast_ratio,
    current_theme,
    set_current_theme,
)
from tests.test_ui_drawing_check_panel import (
    _drawing_with_unshown_dim_and_placeholder_revision,
    _named_findings,
    _qapp,
    check_rows,
)


SHOT_PREFIX = '/tmp/batch-h-drawing-check'
CONTRAST_LOG = '/tmp/batch-h-drawing-check-contrast.md'
NO_SPAN_TIP = 'No source location on the sheet'
DISABLED_TIP = 'Open a .kendraw drawing to check it'
ENABLED_TIP = (
    'List coverage, balloon, title-block, and placeholder findings'
)
SOURCE = 'from kenforma.drawing import Drawing, Sheet\n'


def _hex(color) -> str:
    if isinstance(color, str):
        return '#' + color.lstrip('#').lower()
    name = color.name()
    return '#' + name.lstrip('#').lower()


def _switch(app, theme) -> None:
    set_current_theme(theme, settings=None)
    app.processEvents()
    app.sendPostedEvents()
    app.processEvents()


def _shot(widget, name: str) -> str:
    from PyQt6.QtWidgets import QApplication

    widget.show()
    widget.raise_()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    path = f'{SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), name
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _css(widget) -> str:
    return widget.styleSheet().lower()


def _role(widget, role, group=None):
    from PyQt6.QtGui import QPalette

    pal = widget.palette()
    if group is None:
        return _hex(pal.color(role))
    return _hex(pal.color(group, role))


def _assert_contrast(label, fg, bg, rows) -> None:
    ratio = contrast_ratio(fg, bg)
    rows.append((label, fg, bg, ratio))
    assert ratio >= 4.5, f'{label}: {fg} on {bg} is {ratio:.3f}:1'


def _assert_live_paint(panel, theme, rows, *, disabled=False) -> None:
    from PyQt6.QtGui import QPalette

    tokens = chrome_tokens(theme)
    css = _css(panel)
    assert tokens['window'].lower() in css
    assert tokens['text'].lower() in css
    assert tokens['surface'].lower() in css
    assert tokens['button_bg'].lower() in css
    assert _BG.lower() not in css
    window = _role(panel, QPalette.ColorRole.Window)
    text = _role(panel, QPalette.ColorRole.WindowText)
    assert window == _hex(tokens['window'])
    if disabled:
        empty_fg = _role(
            panel._empty, QPalette.ColorRole.WindowText,
            QPalette.ColorGroup.Disabled)
        button_fg = _role(
            panel._recheck, QPalette.ColorRole.ButtonText,
            QPalette.ColorGroup.Disabled)
        button_bg = _role(
            panel._recheck, QPalette.ColorRole.Button,
            QPalette.ColorGroup.Disabled)
        _assert_contrast(f'{theme.name} disabled empty', empty_fg, window, rows)
        _assert_contrast(
            f'{theme.name} disabled recheck', button_fg, button_bg, rows)
        return
    empty_fg = _role(panel._empty, panel._empty.foregroundRole())
    empty_bg = _role(panel._empty, QPalette.ColorRole.Window)
    button_fg = _role(panel._recheck, QPalette.ColorRole.ButtonText)
    button_bg = _role(panel._recheck, QPalette.ColorRole.Button)
    list_fg = _role(panel._list, QPalette.ColorRole.Text)
    list_bg = _role(panel._list, QPalette.ColorRole.Base)
    selected_bg = _hex(tokens['checked_bg'])
    selected_fg = _hex(tokens['checked_fg'])
    selected_rule = (
        f'::item:selected {{ background-color: {tokens["checked_bg"]}; '
        f'color: {tokens["checked_fg"]}; }}'
    )
    assert selected_rule.lower() in css
    assert text == _hex(tokens['text'])
    assert empty_fg == _hex(tokens['text'])
    assert button_fg == _hex(tokens['button_fg'])
    assert button_bg == _hex(tokens['button_bg'])
    assert list_fg == _hex(tokens['text'])
    assert list_bg == _hex(tokens['surface'])
    pal_sel = _role(panel._list, QPalette.ColorRole.Highlight)
    if pal_sel == selected_bg:
        selected_bg = pal_sel
        selected_fg = _role(panel._list, QPalette.ColorRole.HighlightedText)
    _assert_contrast(f'{theme.name} panel text', text, window, rows)
    _assert_contrast(f'{theme.name} empty', empty_fg, empty_bg, rows)
    _assert_contrast(f'{theme.name} recheck', button_fg, button_bg, rows)
    _assert_contrast(f'{theme.name} findings', list_fg, list_bg, rows)
    _assert_contrast(
        f'{theme.name} selected row', selected_fg, selected_bg, rows)


def _signal_host(drawing=None, path=None, token='token-a1'):
    from PyQt6.QtCore import QObject, pyqtSignal
    from PyQt6.QtGui import QAction

    class _Host(QObject):
        document_changed = pyqtSignal(object)

    host = _Host()
    host._file_path = path or Path('sheet.kendraw')
    host._warm_document_id = token
    host._drawing = drawing
    host._drawing_check_basis = None
    host._source_undo = ['open']
    host._chrome_undo = ['open']
    host._editor = SimpleNamespace(
        text=lambda: SOURCE, go_to_line=lambda n: None)
    host._mate_result = SimpleNamespace(success=True, drawing=drawing)
    host._check_drawing_action = QAction('Check Drawing')
    return host


def _snapshot(host, panel) -> dict:
    return {
        'token': getattr(host, '_warm_document_id', None),
        'generation': check_generation(host),
        'basis': getattr(host, BASIS_ATTR, None),
        'basis_token': getattr(host, _BASIS_TOKEN_ATTR, None),
        'seen': getattr(host, _SEEN_TOKEN_ATTR, None),
        'source': host._editor.text(),
        'undo': list(host._source_undo),
        'chrome_undo': list(host._chrome_undo),
        'drawing': host._drawing,
        'rows': panel.rows(),
        'checked': panel._checked,
        'empty': panel._empty.text(),
        'empty_vis': panel._empty.isVisible(),
        'list_vis': panel._list.isVisible(),
        'findings': list(panel._findings),
        'current_row': panel._list.currentRow(),
        'scroll': panel._list.verticalScrollBar().value(),
        'enabled': panel.isEnabled(),
        'recheck_enabled': panel._recheck.isEnabled(),
        'observing': panel._observing_document,
        'action_enabled': host._check_drawing_action.isEnabled(),
        'action_tip': host._check_drawing_action.toolTip(),
    }


def _watch(panel):
    rec = {'recheck': 0, 'observe': 0, 'stylesheet': 0}
    real_recheck = panel.recheck
    real_observe = panel._observe_document_changes
    real_sheet = panel.setStyleSheet

    def recheck():
        rec['recheck'] += 1
        return real_recheck()

    def observe():
        rec['observe'] += 1
        return real_observe()

    def stylesheet(css):
        rec['stylesheet'] += 1
        return real_sheet(css)

    panel.recheck = recheck
    panel._observe_document_changes = observe
    panel.setStyleSheet = stylesheet
    return rec


def _findings_rows():
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    findings = _named_findings(
        drawing, 'unshown_dimensions', 'placeholder_revision')
    return check_rows(findings)


def _write_contrast(rows) -> None:
    lines = [
        '| pair | foreground | background | contrast |',
        '| --- | --- | --- | ---: |',
    ]
    for label, fg, bg, ratio in rows:
        lines.append(f'| {label} | `{fg}` | `{bg}` | {ratio:.2f}:1 |')
    Path(CONTRAST_LOG).write_text('\n'.join(lines) + '\n', encoding='utf-8')


@pytest.fixture
def live_app(qtbot):
    app = _qapp()
    previous = current_theme()
    set_current_theme(PALETTE_A, settings=None)
    app.processEvents()
    yield app
    set_current_theme(previous, settings=None)
    app.processEvents()


def _panel(qtbot, host=None):
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel

    panel = DrawingCheckPanel(host)
    qtbot.addWidget(panel)
    panel.resize(360, 280)
    panel.show()
    if host is not None:
        host._drawing_check_panel = panel
    return panel


def test_one_panel_light_dark_light_updates_rendered_colors(qtbot, live_app):
    panel = _panel(qtbot)
    rows = []
    _assert_live_paint(panel, PALETTE_A, rows)
    paint_a = dict(panel._live_paint)
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    assert panel._live_paint != paint_a
    _switch(live_app, PALETTE_A)
    _assert_live_paint(panel, PALETTE_A, rows)
    assert panel._live_paint == paint_a
    assert panel is panel


def test_one_panel_dark_light_dark_updates_rendered_colors(qtbot, live_app):
    _switch(live_app, PALETTE_B)
    panel = _panel(qtbot)
    rows = []
    _assert_live_paint(panel, PALETTE_B, rows)
    paint_b = dict(panel._live_paint)
    _switch(live_app, PALETTE_A)
    _assert_live_paint(panel, PALETTE_A, rows)
    assert panel._live_paint != paint_b
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    assert panel._live_paint == paint_b


@pytest.mark.parametrize('order', (
    (PALETTE_A, PALETTE_B, PALETTE_A),
    (PALETTE_B, PALETTE_A, PALETTE_B),
))
def test_unavailable_clean_and_findings_follow_one_panel(
        qtbot, live_app, order):
    start, mid, end = order
    _switch(live_app, start)
    panel = _panel(qtbot)
    rows = []
    panel.set_unavailable()
    assert panel._empty.text() == UNAVAILABLE_STATE
    _assert_live_paint(panel, start, rows)
    _switch(live_app, mid)
    assert panel._empty.text() == UNAVAILABLE_STATE
    assert panel._empty.isVisible()
    assert panel._list.isHidden()
    _assert_live_paint(panel, mid, rows)
    panel.set_rows([])
    assert panel._empty.text() == EMPTY_STATE
    _switch(live_app, end)
    assert panel._empty.text() == EMPTY_STATE
    assert panel._checked is True
    _assert_live_paint(panel, end, rows)
    panel.set_rows(_findings_rows())
    assert panel._list.count() == 2
    _switch(live_app, mid)
    assert panel._list.count() == 2
    assert panel._empty.isHidden()
    assert not panel._list.isHidden()
    _assert_live_paint(panel, mid, rows)
    _switch(live_app, end)
    assert [row.kind_label for row in panel.rows()] == [
        row.kind_label for row in _findings_rows()
    ]
    _assert_live_paint(panel, end, rows)


def test_disabled_action_stays_disabled_and_readable(qtbot, live_app):
    host = _signal_host(path=Path('part.kenforma'))
    panel = _panel(qtbot, host)
    update_check_drawing_enabled(host)
    assert not host._check_drawing_action.isEnabled()
    assert not panel.isEnabled()
    assert host._check_drawing_action.toolTip() == DISABLED_TIP
    rec = _watch(panel)
    rows = []
    _assert_live_paint(panel, PALETTE_A, rows, disabled=True)
    _switch(live_app, PALETTE_B)
    assert rec['recheck'] == 0
    assert rec['observe'] == 0
    assert not host._check_drawing_action.isEnabled()
    assert not panel.isEnabled()
    assert not panel._recheck.isEnabled()
    assert host._check_drawing_action.toolTip() == DISABLED_TIP
    _assert_live_paint(panel, PALETTE_B, rows, disabled=True)
    _switch(live_app, PALETTE_A)
    assert rec['recheck'] == 0
    assert not panel.isEnabled()
    assert host._check_drawing_action.toolTip() == DISABLED_TIP
    _assert_live_paint(panel, PALETTE_A, rows, disabled=True)


def test_selected_row_and_keyboard_focus_follow_theme(qtbot, live_app):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    panel = _panel(qtbot)
    panel.set_rows(_findings_rows() + [
        CheckRow(f'Finding {i}', f'item {i}') for i in range(8)
    ])
    panel._list.setCurrentRow(1)
    panel._recheck.setFocus(Qt.FocusReason.TabFocusReason)
    live_app.processEvents()
    rows = []
    _assert_live_paint(panel, PALETTE_A, rows)
    assert panel._list.currentRow() == 1
    focused = QApplication.focusWidget()
    assert focused is panel._recheck or panel._recheck.hasFocus()
    css_a = panel.styleSheet()
    assert chrome_tokens(PALETTE_A)['accent'].lower() in css_a.lower()
    _shot(panel, 'focus-a')
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    assert panel._list.currentRow() == 1
    css_b = panel.styleSheet()
    assert chrome_tokens(PALETTE_B)['accent'].lower() in css_b.lower()
    assert css_a != css_b
    focused = QApplication.focusWidget()
    assert focused is panel._recheck or panel._recheck.hasFocus()
    _shot(panel, 'focus-b')


def test_selection_scroll_focus_epoch_and_hooks_hold(qtbot, live_app, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    import kenforma.drawing.commands as commands

    checks = []
    real_check = commands.check

    def spy_check(drawing):
        checks.append(drawing)
        return real_check(drawing)

    monkeypatch.setattr(commands, 'check', spy_check)
    drawing = _drawing_with_unshown_dim_and_placeholder_revision()
    host = _signal_host(drawing=drawing)
    panel = _panel(qtbot, host)
    update_check_drawing_enabled(host)
    assert host._check_drawing_action.isEnabled()
    assert host._check_drawing_action.toolTip() == ENABLED_TIP
    panel.set_rows(
        [CheckRow(f'Finding {i}', f'item {i}') for i in range(40)]
    )
    panel._list.setCurrentRow(11)
    bar = panel._list.verticalScrollBar()
    target = max(1, bar.maximum() // 2)
    bar.setValue(target)
    live_app.processEvents()
    panel._list.setFocus(Qt.FocusReason.TabFocusReason)
    live_app.processEvents()
    receivers_before = host.receivers(host.document_changed)
    rec = _watch(panel)
    before = _snapshot(host, panel)
    assert before['current_row'] == 11
    assert before['scroll'] == bar.value()
    checks.clear()
    QTest.keyClick(panel, Qt.Key.Key_Escape)
    live_app.processEvents()
    _switch(live_app, PALETTE_B)
    _switch(live_app, PALETTE_A)
    after = _snapshot(host, panel)
    assert after == before
    assert rec['recheck'] == 0
    assert rec['observe'] == 0
    assert checks == []
    assert host.receivers(host.document_changed) == receivers_before
    assert panel._list.item(0).toolTip() == NO_SPAN_TIP
    assert panel._recheck.text() == RECHECK_LABEL
    assert panel._recheck.isEnabled()


def test_repeated_switches_do_not_storm_or_recheck(qtbot, live_app):
    panel = _panel(qtbot)
    rec = _watch(panel)
    for _ in range(8):
        _switch(live_app, PALETTE_B)
        _switch(live_app, PALETTE_A)
    assert rec['recheck'] == 0
    assert rec['observe'] == 0
    assert rec['stylesheet'] <= 20
    assert rec['stylesheet'] >= 2
    rows = []
    _assert_live_paint(panel, PALETTE_A, rows)


def test_safe_destruction_during_and_after_theme_change(qtbot, live_app):
    from PyQt6 import sip
    from kenforma.ui.drawing_check_panel import DrawingCheckPanel
    from kenforma.ui.qt_alive import qt_alive

    dying = DrawingCheckPanel()
    dying.resize(360, 280)
    dying.show()
    live_app.processEvents()
    sip.delete(dying)
    assert sip.isdeleted(dying)
    assert not qt_alive(dying)
    _switch(live_app, PALETTE_B)
    _switch(live_app, PALETTE_A)
    panel = _panel(qtbot)
    panel.deleteLater()
    _switch(live_app, PALETTE_B)
    live_app.processEvents()


def test_same_panel_screenshots_and_contrast_table(qtbot, live_app):
    from PyQt6.QtCore import Qt

    panel = _panel(qtbot)
    rows = []
    panel.set_unavailable()
    _assert_live_paint(panel, PALETTE_A, rows)
    _shot(panel, 'unavailable-a')
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    _shot(panel, 'unavailable-b')
    _switch(live_app, PALETTE_A)
    panel.set_rows([])
    _assert_live_paint(panel, PALETTE_A, rows)
    _shot(panel, 'clean-a')
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    _shot(panel, 'clean-b')
    _switch(live_app, PALETTE_A)
    panel.set_rows(_findings_rows())
    panel._list.setCurrentRow(0)
    _assert_live_paint(panel, PALETTE_A, rows)
    _shot(panel, 'findings-a')
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    _shot(panel, 'findings-b')
    _switch(live_app, PALETTE_A)
    panel._recheck.setFocus(Qt.FocusReason.TabFocusReason)
    live_app.processEvents()
    _assert_live_paint(panel, PALETTE_A, rows)
    _shot(panel, 'focus-a-return')
    _switch(live_app, PALETTE_B)
    _assert_live_paint(panel, PALETTE_B, rows)
    _shot(panel, 'focus-b-return')
    _write_contrast(rows)
    assert os.path.isfile(CONTRAST_LOG)
