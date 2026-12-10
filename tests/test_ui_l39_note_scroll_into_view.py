"""A new note in a scrolled Clear-dialog body is scrolled into view.

When the screen is too short, ClearDialogBase moves the body into
``_body_scroll`` (#4181). The focus hook only follows focus, so a refusal
set by live validation could sit below the viewport. ``set_status`` now
shows the focused field first and then the changed note, so both are in
view when they fit and the note wins when they do not.

Offscreen Qt scales its 800x800 screen to 533x533 at QT_FONT_DPI=144,
which is what makes Component Linear Pattern scroll at 26 px. A run at
any other DPI relaunches the test at 144 in a subprocess.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from .test_ui_l23_component_linear_grid import (
    GRID_TOO_MANY,
    PatternHost,
    _open_dialog,
    _pump,
    _run,
    _set_combo,
    _teardown,
    _write_stack,
)

LONG = ('Second direction needs a spacing and a count before the grid can '
        'be previewed. ') * 4


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _at_144(request) -> bool:
    """True when this process runs at 144 dpi; else relaunch there."""
    if _process_dpi() == 144:
        return True
    env = os.environ.copy()
    env['QT_FONT_DPI'] = '144'
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         request.node.nodeid.split('@', 1)[0]],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]
    tally = proc.stdout.strip().splitlines()[-1]
    assert ' passed' in tally and 'skipped' not in tally, proc.stdout[-2000:]
    return False


def _in_viewport(widget, scroll):
    view = scroll.viewport()
    top = widget.mapTo(view, widget.rect().topLeft()).y()
    return int(top), int(top + widget.height()), int(view.height())


def _scrolled_dialog(qapp, tmp_path):
    from PyQt6.QtGui import QFont

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    font = QFont(dialog.font())
    font.setPixelSize(26)
    dialog.setFont(font)
    dialog.show()
    _pump(qapp)
    _set_combo(dialog._direction_2, '+Y')
    dialog.set_status(LONG)
    _pump(qapp)
    scroll = getattr(dialog, '_body_scroll', None)
    assert scroll is not None, 'Component Linear Pattern did not scroll at 26 px / 144 dpi'
    return dialog, scroll


@pytest.mark.xdist_group('app_chrome')
def test_a_new_note_scrolls_into_view(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _scrolled_dialog(qapp, tmp_path)
    try:
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        _pump(qapp)
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert top >= height, ('note already in view at the top', top, height)
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        top, bottom, height = _in_viewport(dialog._note, scroll)
        assert 0 <= top < height, (top, bottom, height, bar.value())
        assert bottom <= height or bar.value() == bar.maximum(), (
            top, bottom, height, bar.value(), bar.maximum())
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_the_same_note_does_not_scroll_again(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _scrolled_dialog(qapp, tmp_path)
    try:
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        _pump(qapp)
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        assert bar.value() == 0
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_the_note_scroll_keeps_focus(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _scrolled_dialog(qapp, tmp_path)
    try:
        field = dialog._spacing
        field.setFocus()
        _pump(qapp)
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        assert field.hasFocus()
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert 0 <= top < height
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_an_empty_note_does_not_scroll(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _scrolled_dialog(qapp, tmp_path)
    try:
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        _pump(qapp)
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert top >= height, ('note already in view at the top', top, height)
        dialog.set_status('')
        _pump(qapp)
        assert bar.value() == 0
        assert getattr(dialog, '_note_shown_text', None) == ''
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_the_focused_field_is_made_visible_before_the_note(
        qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _scrolled_dialog(qapp, tmp_path)
    try:
        field = dialog._spacing
        field.setFocus()
        _pump(qapp)
        order = []
        real_focus = dialog._ensure_focused_visible
        real_show = dialog._show_note_in_scroll
        real_vis = scroll.ensureWidgetVisible

        def _focus(widget=None):
            order.append('focus')
            return real_focus(widget)

        def _show(display):
            order.append('show')
            return real_show(display)

        def _vis(widget, xMargin=50, yMargin=50):
            if widget is dialog._note:
                order.append('note')
            return real_vis(widget, xMargin, yMargin)

        dialog._ensure_focused_visible = _focus
        dialog._show_note_in_scroll = _show
        scroll.ensureWidgetVisible = _vis
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        assert 'show' in order, order
        after = order[order.index('show') + 1:]
        assert after and after[0] == 'focus', order
        if 'note' in after:
            assert after.index('focus') < after.index('note'), order
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert 0 <= top < height
        assert field.hasFocus()
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_an_unscrolled_dialog_does_not_move(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        if getattr(dialog, '_body_scroll', None) is not None:
            pytest.skip('13 px body scrolls on this screen')
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        assert getattr(dialog, '_body_scroll', None) is None
        assert getattr(dialog, '_note_shown_text', None) == GRID_TOO_MANY
    finally:
        _teardown(dialog)
