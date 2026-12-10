"""
tests/test_ui_l39_error_panel_reason_in_view.py
===============================================
A Script Run error opens the panel with the exception sentence in view
(#4386 UXC LOW). The sentence is the last line of a traceback, and the
148 px body left it below the fold at 13 px (scroll max 40) and at
26 px (max 310). The panel now scrolls so the sentence starts in view;
the 'line N' frame stays selected. When the selected frame line and the
sentence do not both fit (26 px in the 148 px strip), the frame line
wins and starts the view (Andrew, 2026-11-25, #4395 FU). Offscreen.

=====  ==============================================  ==========================
id     mutant                                          killed by
=====  ==============================================  ==========================
R1     no reveal after an error                        ``test_the_reason_*``
R2     scroll to the bottom, not the sentence start    ``test_a_long_reason_*``
R3     no reveal on show                               ``test_an_error_set_while_*``
R4     no reveal after a live chrome change            ``test_a_live_chrome_*``
R5     first exception line, not the last              equivalent while a frame
                                                       above it is selected
=====  ==============================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.error_panel import ErrorPanel  # noqa: E402
from tests.test_ui_l39_error_panel_header_font import _set_qss_chrome  # noqa: E402

# The cleaned Script Run traceback UXC r898_ measured on #4386 (linear).
TB = '\n'.join([
    'Traceback (most recent call last):',
    '        source       = source,',
    '        extra_globals= extra_globals,',
    '        filename     = file_path,',
    '    )',
    '    ~~~~^^^^^^^^^^^^^^^^^',
    '  File "/tmp/r898_probe/docs/linear.kenforma", line 14, in <module>',
    "    part.surface_extend(wall, ['Wall.side_0.edge_0'], 5 * mm, mode='linear', name='Ext')",
    '    ~~~~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^',
    '  File "/tmp/r898_wt/kenforma/part/surfaces.py", line 502, in surface_extend',
    '    raise ValueError(EXTEND_MODE_NOT_V1.format(mode=mode))',
    "ValueError: Part.surface_extend(mode='linear') is not in v1. Use mode='same', which continues the face's own plane.",
])
REASON = "ValueError: Part.surface_extend(mode='linear') is not in v1."
PANEL_W = 1114


@pytest.fixture
def qapp():
    app = QApplication.instance() or QApplication([])
    before = app.styleSheet()
    yield app
    app.setStyleSheet(before)
    app.processEvents()


def _settle(app):
    for _ in range(3):
        app.processEvents()


def _panel(app):
    panel = ErrorPanel()
    panel.resize(PANEL_W, 400)
    panel.show()
    _settle(app)
    return panel


def _reason_top(panel, needle='\nValueError:'):
    doc = panel._body.document()
    block = doc.findBlock(doc.toPlainText().rindex(needle) + 1)
    return int(doc.documentLayout().blockBoundingRect(block).top())


def _frame_top(panel):
    doc = panel._body.document()
    cursor = panel._body.textCursor()
    block = doc.findBlock(cursor.selectionStart())
    line = block.layout().lineForTextPosition(
        cursor.selectionStart() - block.position())
    return int(doc.documentLayout().blockBoundingRect(block).top() + line.y())


def _frame_starts_the_view(panel):
    bar = panel._body.verticalScrollBar()
    return bar.value() == min(bar.maximum(), _frame_top(panel))


def _in_view(panel, top):
    bar = panel._body.verticalScrollBar()
    return bar.value() <= top < bar.value() + panel._body.viewport().height()


@pytest.mark.parametrize('spec', ['13px', '26px'])
def test_the_reason_starts_in_view(qapp, spec):
    _set_qss_chrome(qapp, spec)
    panel = _panel(qapp)
    try:
        panel.show_error('x', TB)
        _settle(qapp)
        bar = panel._body.verticalScrollBar()
        assert bar.maximum() > 0  # the sentence was below the fold on main
        assert panel._body.textCursor().selectedText() == 'line 14'
        assert _in_view(panel, _frame_top(panel))
        if spec == '13px':  # both fit
            assert _in_view(panel, _reason_top(panel))
        else:  # they cannot both fit: the frame line wins
            assert _frame_starts_the_view(panel)
            assert not _in_view(panel, _reason_top(panel))
    finally:
        panel.close()


def test_a_long_reason_shows_its_start(qapp):
    _set_qss_chrome(qapp, '13px')
    panel = _panel(qapp)
    try:
        panel.show_error('x', TB + ' and more words' * 60)
        _settle(qapp)
        bar = panel._body.verticalScrollBar()
        top = _reason_top(panel)
        assert bar.maximum() > 0
        assert _frame_starts_the_view(panel)
        assert _in_view(panel, top)
    finally:
        panel.close()


def test_a_long_reason_at_26px_starts_at_the_frame(qapp):
    _set_qss_chrome(qapp, '26px')
    panel = _panel(qapp)
    try:
        panel.show_error('x', TB + ' and more words' * 60)
        _settle(qapp)
        bar = panel._body.verticalScrollBar()
        assert _frame_top(panel) < bar.maximum()
        assert bar.value() == _frame_top(panel)
    finally:
        panel.close()


def test_an_error_set_while_hidden_is_in_view_on_show(qapp):
    _set_qss_chrome(qapp, '26px')
    panel = ErrorPanel()
    panel.resize(PANEL_W, 400)
    try:
        panel.show_error('x', TB)
        panel.show()
        _settle(qapp)
        assert panel._body.verticalScrollBar().value() > 0
        assert _frame_starts_the_view(panel)
    finally:
        panel.close()


def test_a_live_chrome_change_keeps_the_reason_in_view(qapp):
    _set_qss_chrome(qapp, '26px')
    fresh = _panel(qapp)
    try:
        fresh.show_error('x', TB)
        _settle(qapp)
        fresh_value = fresh._body.verticalScrollBar().value()
    finally:
        fresh.close()
    _set_qss_chrome(qapp, '13px')
    live = _panel(qapp)
    try:
        live.show_error('x', TB)
        _settle(qapp)
        _set_qss_chrome(qapp, '26px')
        _settle(qapp)
        assert _frame_starts_the_view(live)
        assert live._body.verticalScrollBar().value() == fresh_value
    finally:
        live.close()


def test_a_chained_traceback_shows_the_last_exception(qapp):
    _set_qss_chrome(qapp, '26px')
    chained = TB.replace('ValueError:', 'ValueError: first.\n\n'
                         'During handling of the above exception, another '
                         'exception occurred:\n\n' + TB.split('\nValueError:')[0]
                         + '\nValueError:', 1)
    panel = _panel(qapp)
    try:
        panel.show_error('x', chained)
        _settle(qapp)
        # The first 'line 14' frame stays selected; it starts the view.
        assert panel._body.textCursor().selectedText() == 'line 14'
        assert _frame_top(panel) < _reason_top(panel, '\nValueError: first.')
        assert _frame_starts_the_view(panel)
        assert panel._body.verticalScrollBar().value() > 0
    finally:
        panel.close()


def test_a_message_without_a_traceback_does_not_scroll(qapp):
    _set_qss_chrome(qapp, '26px')
    panel = _panel(qapp)
    try:
        panel.show_error("'Ext': surface_extend needs a surface body.")
        _settle(qapp)
        assert panel._body.verticalScrollBar().value() == 0
    finally:
        panel.close()


def test_a_frame_just_above_the_sentence_starts_the_view(qapp):
    # The fit edge: the frame line sits one line above the sentence, so
    # any margin on the 'frame above the sentence' test would scroll
    # past it (#4401 L4 fit-margin mutant, now on the frame-wins rule).
    _set_qss_chrome(qapp, '13px')
    panel = _panel(qapp)
    try:
        panel.show_error('x', '\n'.join([
            'Traceback (most recent call last):',
            '  File "/tmp/l39_391/doc.kenforma", line 3, in <module>',
            'ValueError: the part is refused' + ' and more words' * 200,
        ]))
        _settle(qapp)
        bar = panel._body.verticalScrollBar()
        frame_top = _frame_top(panel)
        assert panel._body.textCursor().selectedText() == 'line 3'
        assert 0 < _reason_top(panel) - frame_top < 40
        assert frame_top < bar.maximum()
        assert bar.value() == frame_top
    finally:
        panel.close()
