"""
tests/test_ui_l39_sae_port_fresh_rows.py
========================================
#4239 follow-ups (UXC F1 MEDIUM + LOWs, UI review LOWs).

UXC F1: on a *fresh* 26 px open the wrapped SAE Port form was sized
short of its rows' heightForWidth, so the spec readout lay over Center X
(box fonts at DPI 120; a real DejaVu face at DPI 144). The official
``_chrome(..., family='dejavu')`` cells never showed it: the stylesheet
keeps JetBrains Mono, so those cells render the box face.

Every cell here runs in its own process, as a fresh open and as a live
re-zoom of one open dialog (13 px -> 14 pt -> 26 px -> 13 px):
box fonts and a FONTCONFIG_FILE DejaVu-only face, at DPI 96, 120 and
144, each at 13 px, 14 pt and 26 px. Each cell pins:
  - the dialog really renders the face it claims (DejaVu cells resolve
    to a DejaVu family; box cells do not when the sheet family is
    installed);
  - no two visible form widgets overlap (readout vs Center X included);
  - every visible form widget is at least its heightForWidth (or
    sizeHint height) tall, so no wrapped row is squeezed;
  - every form widget ends inside the root layout's right margin (kills
    the surviving spacing mutant, UXC LOW / UI M3).
Plus: the collapse floor (_row_stack_height) counts every form row read
from the form itself, not a hard-coded list (UI LOW).
Real KenformaMainWindow (fixtures from test_ui_l39_sae_port.py). No
display marker, no pixel-byte pins.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from .test_ui_l39_sae_port import (  # noqa: F401
    HOST,
    _chrome,
    _open_dialog,
    _patch_available,
    _process_dpi,
    _require_api,
    _run,
    _settle,
    _teardown,
    qapp,
    window,
)
from PyQt6.QtCore import QPoint, QRect  # noqa: E402
from PyQt6.QtGui import QFontDatabase, QFontInfo  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFormLayout, QLabel, QLineEdit  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
CHILD = 'KENFORMA_L39_228_CHILD'
CELLS = ('13px', '14pt', '26px')
_SHEET_FAMILY = re.compile(r"font-family:\s*'([^']+)'")
DEJAVU_CONF = """\
<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "urn:fontconfig:fonts.dtd">
<fontconfig>
  <dir>/usr/share/fonts/truetype/dejavu</dir>
  <cachedir>/tmp/fc-dejavu-only-l39-228</cachedir>
</fontconfig>
"""


def _dejavu() -> bool:
    return bool(os.environ.get('FONTCONFIG_FILE'))


def _relaunch(nodeid: str, dpi: int, dejavu: bool) -> None:
    env = os.environ.copy()
    env[CHILD] = '1'
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    if dejavu:
        if not Path('/usr/share/fonts/truetype/dejavu').is_dir():
            pytest.skip('DejaVu fonts are not installed')
        conf = Path('/tmp/l39-228-dejavu.conf')
        conf.write_text(DEJAVU_CONF, encoding='utf-8')
        Path('/tmp/fc-dejavu-only-l39-228').mkdir(parents=True, exist_ok=True)
        env['FONTCONFIG_FILE'] = str(conf)
    else:
        env.pop('FONTCONFIG_FILE', None)
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=short',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=str(REPO), env=env, capture_output=True, text=True, timeout=240)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


def _rect_in_dialog(widget, dialog) -> QRect:
    return QRect(widget.mapTo(dialog, QPoint(0, 0)), widget.size())


def _visible_form_widgets(dialog):
    form = dialog._form
    out = []
    for row in range(form.rowCount()):
        for role in (QFormLayout.ItemRole.LabelRole,
                     QFormLayout.ItemRole.FieldRole,
                     QFormLayout.ItemRole.SpanningRole):
            item = form.itemAt(row, role)
            widget = None if item is None else item.widget()
            if (widget is not None and widget.isVisible()
                    and widget not in out):
                out.append(widget)
    return out


def _name(widget) -> str:
    text = widget.text() if hasattr(widget, 'text') else ''
    return f'{type(widget).__name__} {widget.objectName()!r} {text[:24]!r}'


def _check_cell(dialog, tag, dejavu):
    family = QFontInfo(dialog._readout.font()).family()
    if dejavu:
        assert family.startswith('DejaVu'), (
            f'{tag}: DejaVu cell renders {family!r}')
    else:
        # #4257 _painted_metrics: check family only when the sheet
        # family is installed. cloud-gpu is DejaVu-only, so a box cell
        # falls back to DejaVu Sans.
        app = QApplication.instance()
        # The dialog sheet carries no font-family; the family comes
        # from the app sheet, so search both (dialog first).
        sheet = dialog.styleSheet() + '\n' + (
            '' if app is None else app.styleSheet())
        match = _SHEET_FAMILY.search(sheet or '')
        if (match is not None
                and match.group(1) in QFontDatabase.families()):
            assert not family.startswith('DejaVu'), (
                f'{tag}: box cell renders {family!r}')
    widgets = _visible_form_widgets(dialog)
    assert dialog._readout in widgets, f'{tag}: readout not visible'
    right_margin = dialog.layout().getContentsMargins()[2]
    for widget in widgets:
        if widget.hasHeightForWidth():
            need = widget.heightForWidth(max(widget.width(), 1))
        else:
            need = widget.sizeHint().height()
        assert widget.height() >= need, (
            f'{tag}: {_name(widget)} is {widget.height()} px tall, '
            f'needs {need} at width {widget.width()}')
        rect = _rect_in_dialog(widget, dialog)
        assert rect.x() + rect.width() <= dialog.width() - right_margin, (
            f'{tag}: {_name(widget)} ends at x {rect.x() + rect.width()}, '
            f'inside the {right_margin} px right margin of the '
            f'{dialog.width()} px dialog')
    for i, first in enumerate(widgets):
        one = _rect_in_dialog(first, dialog)
        for second in widgets[i + 1:]:
            two = _rect_in_dialog(second, dialog)
            assert not one.intersects(two), (
                f'{tag}: {_name(first)} {one.getRect()} overlaps '
                f'{_name(second)} {two.getRect()}')


@pytest.mark.parametrize('dpi', (96, 120, 144))
@pytest.mark.parametrize('font', ('box', 'dejavu'))
def test_fresh_open_rows_fit_and_never_overlap(
        font, dpi, window, qapp, monkeypatch, request):
    dejavu = font == 'dejavu'
    if not os.environ.get(CHILD):
        _relaunch(request.node.nodeid, dpi, dejavu)
        return
    assert _process_dpi() == dpi
    assert _dejavu() == dejavu
    _require_api()
    _patch_available(monkeypatch)
    part = _run(HOST)
    for cell in CELLS:
        _chrome(qapp, cell)
        dialog = _open_dialog(window, qapp, part=part)
        try:
            _settle(qapp, 8)
            _check_cell(dialog, f'fresh {cell} / {font} / DPI {dpi}', dejavu)
        finally:
            _teardown(dialog)


@pytest.mark.parametrize('dpi', (96, 120, 144))
@pytest.mark.parametrize('font', ('box', 'dejavu'))
def test_live_regrow_rows_fit_and_never_overlap(
        font, dpi, window, qapp, monkeypatch, request):
    """The same pins after a live 13 px -> 14 pt -> 26 px -> 13 px walk."""
    dejavu = font == 'dejavu'
    if not os.environ.get(CHILD):
        _relaunch(request.node.nodeid, dpi, dejavu)
        return
    assert _process_dpi() == dpi
    assert _dejavu() == dejavu
    _require_api()
    _patch_available(monkeypatch)
    _chrome(qapp, '13px')
    dialog = _open_dialog(window, qapp, part=_run(HOST))
    try:
        _settle(qapp, 8)
        for cell in ('14pt', '26px', '13px'):
            _chrome(qapp, cell)
            _settle(qapp, 8)
            _check_cell(dialog, f'live -> {cell} / {font} / DPI {dpi}',
                        dejavu)
    finally:
        _teardown(dialog)


def test_row_stack_floor_reads_every_form_row(window, qapp, monkeypatch):
    _require_api()
    _patch_available(monkeypatch)
    _chrome(qapp, '13px')
    dialog = _open_dialog(window, qapp, part=_run(HOST))
    try:
        _settle(qapp)
        base = dialog._row_stack_height()
        extra = QLineEdit(dialog)
        extra.setFixedHeight(57)
        dialog._form.addRow(QLabel('Extra', dialog), extra)
        _settle(qapp)
        grown = dialog._row_stack_height()
        assert grown - base >= 57, (
            f'collapse floor ignores a new form row: {base} -> {grown}')
    finally:
        _teardown(dialog)


def test_row_stack_floor_matches_the_shipped_rows(window, qapp, monkeypatch):
    """The form-read list is the old hard-coded list, in order."""
    _require_api()
    _patch_available(monkeypatch)
    for cell in CELLS:
        _chrome(qapp, cell)
        dialog = _open_dialog(window, qapp, part=_run(HOST))
        try:
            _settle(qapp, 8)
            want = [getattr(dialog, name) for name in (
                '_plane', '_spec', '_readout', '_center_x', '_center_y',
                '_direction', '_name', '_note')]
            stack = getattr(dialog, '_stack_widgets', None)
            assert stack is not None, 'no form-read collapse-floor list'
            assert stack() == want, cell
        finally:
            _teardown(dialog)


@pytest.mark.parametrize('cell', CELLS)
def test_row_stack_floor_adds_one_spacing_per_row(window, qapp, monkeypatch,
                                                  cell):
    """A new row adds its own height plus exactly one root spacing.

    #4249 UI FU-3: with the eight shipped rows, ``spacing * len(widgets)``
    and ``spacing * 8`` agree, so the grow pin above could not tell them
    apart. A ninth row must add one more spacing term.
    """
    _require_api()
    _patch_available(monkeypatch)
    _chrome(qapp, cell)
    dialog = _open_dialog(window, qapp, part=_run(HOST))
    try:
        _settle(qapp, 8)
        spacing = int(dialog.layout().spacing())
        assert spacing > 0, f'{cell}: root spacing {spacing} hides the term'
        base = dialog._row_stack_height()
        extra = QLineEdit(dialog)
        extra.setFixedHeight(57)
        dialog._form.addRow(QLabel('Extra', dialog), extra)
        _settle(qapp)
        row = max(57, int(extra.fontMetrics().height()) + 6)
        assert dialog._row_stack_height() - base == row + spacing, cell
    finally:
        _teardown(dialog)
