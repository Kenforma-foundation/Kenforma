"""
tests/test_ui_l39_clear_wrapped_rows.py
=======================================
l39_219 — #4225 UXC F3 + F1 on ClearDialogBase at 26 px / DPI 144 / 533.

F3: ``_fit_wrapped_rows`` locked each wrapped label to
min = max = heightForWidth(form span). QFormLayout lays a WrapAllRows
label out at its own width (312 px for 'Position U (mm, face
centre)'), where hfw is two lines (70), so the label was clipped to
35 px. Box fonts: Mounting Boss U/V, Component Linear Pattern second
direction / second count, Component Circular Pattern skip.

F1: a fresh 26 px Mounting Boss open left the body scroller at 35
(box) / 26 (DejaVu), so the Face label sat at y = -25 / -16. The focus
hook scrolled the Face combo into view and dropped its row label.

Fix: floor only (no max lock), and the focus hook also keeps the
focused field's row label in view.

Sweep: every ClearDialogBase / ComboClearDialog consumer, fresh and
live 13 -> 26 px, box fonts and DejaVu-only, in a real
KenformaMainWindow (feature dialogs) or as built by
test_ui_l39_clear_dialog_font (Clear/Combo dialogs). No display
marker. No pixel-byte pins.

Mutants (brief l39_219):
  M1 restore label.setMaximumHeight(hfw) in _fit_wrapped_rows  KILLED
  M2 drop the row-label ensureWidgetVisible in the focus hook   KILLED
  M3 ensure the label only when it does not word-wrap           KILLED
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtWidgets import QFormLayout, QLabel, QScrollArea  # noqa: E402

from tests import test_ui_l39_clear_dialog_font as F  # noqa: E402
from tests import test_ui_l39_helix as H  # noqa: E402
from tests import test_ui_l39_mounting_boss as MB  # noqa: E402
from tests import test_ui_l39_vent as V  # noqa: E402
from tests.test_ui_l39_mounting_boss import qapp, window  # noqa: E402,F401
from tests.test_ui_l39_width_mate import WidthMateDialog  # noqa: E402

FONTS = ('box', 'dejavu')
THIS = 'tests/test_ui_l39_clear_wrapped_rows.py'


def _in_cell(font):
    if MB._process_dpi() != 144:
        return False
    has_dejavu = bool(os.environ.get('FONTCONFIG_FILE'))
    return has_dejavu == (font == 'dejavu')


def _run_in_cell(font, nodeid, tmp_path):
    MB._relaunch_at_dpi(144, nodeid, dejavu=(font == 'dejavu'),
                        tmp_path=tmp_path)


def _builders(window):
    def mounting_boss():
        part = MB._run(MB.HOST)
        MB._load_source(window, MB.HOST, part)
        return MB.MountingBossDialog(
            parent=window, window=window, source=MB.HOST, part=part)

    def vent():
        part = V._run(V.HOST)
        V._load_source(window, V.HOST, part)
        return V.VentDialog(parent=window, window=window, source=V.HOST, part=part)

    def helix():
        part = H._run(H.HOST)
        H._load_source(window, H.HOST, part)
        return H.HelixDialog(parent=window, window=window, source=H.HOST, part=part)

    rows = [('Mounting Boss', mounting_boss), ('Vent', vent), ('Helix', helix),
            ('Width Mate', lambda: WidthMateDialog(parent=window, window=window))]
    rows += list(F.SEED_CONSUMERS)
    return rows


def _open(qapp, build, mode):
    MB._chrome(qapp, '26px' if mode == 'fresh' else '13px')
    dialog = build()
    dialog.show()
    MB._settle(qapp, 8)
    if mode == 'live':
        MB._chrome(qapp, '26px')
        MB._settle(qapp, 8)
    return dialog


def _clipped_wrapped_labels(dialog):
    bad = []
    for form in dialog.findChildren(QFormLayout):
        for row in range(form.rowCount()):
            item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            label = item.widget() if item is not None else None
            if not isinstance(label, QLabel) or not label.isVisible():
                continue
            if not label.wordWrap() or not label.text():
                continue
            need = int(label.heightForWidth(max(1, int(label.width()))))
            if int(label.height()) < need:
                bad.append((label.text(), int(label.width()),
                            int(label.height()), need))
    return bad


def _body_scroll(dialog):
    scroll = getattr(dialog, '_body_scroll', None)
    return scroll if isinstance(scroll, QScrollArea) else None


def _first_label_y(dialog):
    for form in dialog.findChildren(QFormLayout):
        item = form.itemAt(0, QFormLayout.ItemRole.LabelRole)
        if item is not None and item.widget() is not None:
            return int(item.widget().mapTo(dialog, QPoint(0, 0)).y())
    return None


@pytest.mark.parametrize('mode', ('fresh', 'live'))
@pytest.mark.parametrize('font', FONTS)
def test_wrapped_labels_fully_visible_at_26px_dpi_144(
        qapp, window, font, mode, tmp_path):
    """F3: every wrapped form label is at least hfw(its own width) tall."""
    if not _in_cell(font):
        _run_in_cell(
            font, f'{THIS}::test_wrapped_labels_fully_visible_at_26px_dpi_144'
                  f'[{font}-{mode}]', tmp_path)
        return
    problems = {}
    try:
        for name, build in _builders(window):
            dialog = _open(qapp, build, mode)
            try:
                assert dialog.screen().availableGeometry().height() <= 600
                bad = _clipped_wrapped_labels(dialog)
                if bad:
                    problems[name] = bad
            finally:
                MB._teardown(dialog)
    finally:
        MB._chrome(qapp, '13px')
    assert problems == {}, problems


@pytest.mark.parametrize('font', FONTS)
def test_fresh_26px_open_shows_first_row_label(qapp, window, font, tmp_path):
    """F1: a fresh 26 px open starts the body scroller at the top."""
    if not _in_cell(font):
        _run_in_cell(
            font, f'{THIS}::test_fresh_26px_open_shows_first_row_label[{font}]',
            tmp_path)
        return
    problems = {}
    try:
        for name, build in _builders(window):
            dialog = _open(qapp, build, 'fresh')
            try:
                scroll = _body_scroll(dialog)
                value = (int(scroll.verticalScrollBar().value())
                         if scroll is not None else 0)
                first = _first_label_y(dialog)
                if value != 0 or (first is not None and first < 0):
                    problems[name] = (value, first)
            finally:
                MB._teardown(dialog)
    finally:
        MB._chrome(qapp, '13px')
    assert problems == {}, problems


def _scrolled_boss(qapp, window):
    dialog = _open(qapp, _builders(window)[0][1], 'fresh')
    scroll = _body_scroll(dialog)
    assert scroll is not None
    bar = scroll.verticalScrollBar()
    assert int(bar.maximum()) > 60, int(bar.maximum())
    return dialog, scroll, bar


@pytest.mark.parametrize('font', FONTS)
def test_focus_back_to_first_field_shows_its_label(qapp, window, font, tmp_path):
    """F1: focusing Face from the scrolled bottom brings its label back."""
    if not _in_cell(font):
        _run_in_cell(
            font, f'{THIS}::test_focus_back_to_first_field_shows_its_label'
                  f'[{font}]', tmp_path)
        return
    try:
        dialog, scroll, bar = _scrolled_boss(qapp, window)
        try:
            dialog._name.setFocus()
            MB._settle(qapp, 4)
            bar.setValue(int(bar.maximum()))
            MB._settle(qapp, 4)
            dialog._face.setFocus()
            MB._settle(qapp, 4)
            label = None
            for form in dialog.findChildren(QFormLayout):
                label = form.labelForField(dialog._face) or label
            assert isinstance(label, QLabel)
            top = int(label.mapTo(scroll.viewport(), QPoint(0, 0)).y())
            assert top >= 0, (top, int(bar.value()))
            assert int(bar.value()) == 0, int(bar.value())
        finally:
            MB._teardown(dialog)
    finally:
        MB._chrome(qapp, '13px')


@pytest.mark.parametrize('font', FONTS)
def test_focus_on_visible_row_does_not_jump(qapp, window, font, tmp_path):
    """F1 guard: a fully visible focused row keeps the scroll value."""
    if not _in_cell(font):
        _run_in_cell(
            font, f'{THIS}::test_focus_on_visible_row_does_not_jump[{font}]',
            tmp_path)
        return
    try:
        dialog, scroll, bar = _scrolled_boss(qapp, window)
        try:
            dialog._name.setFocus()
            MB._settle(qapp, 4)
            bar.setValue(int(bar.maximum()))
            MB._settle(qapp, 4)
            before = int(bar.value())
            dialog._fins.setFocus()
            MB._settle(qapp, 4)
            view = scroll.viewport()
            top = int(dialog._fins.mapTo(view, QPoint(0, 0)).y())
            assert 0 <= top and top + int(dialog._fins.height()) <= int(view.height())
            assert int(bar.value()) == before, (int(bar.value()), before)
        finally:
            MB._teardown(dialog)
    finally:
        MB._chrome(qapp, '13px')


@pytest.mark.parametrize('font', FONTS)
def test_live_13_26_13_restores_wrapped_label_heights(
        qapp, window, font, tmp_path):
    """13 px is untouched: 13 -> 26 -> 13 restores size and label bounds."""
    if not _in_cell(font):
        _run_in_cell(
            font, f'{THIS}::test_live_13_26_13_restores_wrapped_label_heights'
                  f'[{font}]', tmp_path)
        return
    problems = {}
    try:
        for name, build in _builders(window):
            MB._chrome(qapp, '13px')
            dialog = build()
            dialog.show()
            MB._settle(qapp, 8)
            try:
                fresh = (int(dialog.width()), int(dialog.height()))
                bounds = [(int(w.minimumHeight()), int(w.maximumHeight()))
                          for w in dialog.findChildren(QLabel)]
                MB._chrome(qapp, '26px')
                MB._settle(qapp, 8)
                MB._chrome(qapp, '13px')
                MB._settle(qapp, 8)
                back = (int(dialog.width()), int(dialog.height()))
                after = [(int(w.minimumHeight()), int(w.maximumHeight()))
                         for w in dialog.findChildren(QLabel)]
                if back != fresh or after != bounds:
                    problems[name] = (fresh, back)
            finally:
                MB._teardown(dialog)
    finally:
        MB._chrome(qapp, '13px')
    assert problems == {}, problems
