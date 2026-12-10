"""
tests/test_ui_l39_dialog_row_name_tips.py
=========================================
Row tooltips in the Move/Rotate Face, Knit Surfaces and Freeze dialogs
keep a name that holds ``<``, ``>`` or ``&``.

Each row tooltip interpolates a user name (named face, surface body,
feature) into a bare string. Qt auto-detects a string such as
``Pad<A>&B is a surface body...`` as rich text, so ``<A>`` is eaten as
a tag and the user sees ``Pad&B``. Each tooltip now goes through
``kenforma.ui.drawing_context.plain_tooltip`` (escape, then ``\n`` to
``<br>``, inside ``<qt>``), with the wording unchanged. The labels that
interpolate a name (Freeze preview, every dialog note, the Face Moves
caption) are PlainText, and their tooltips go through the same helper.

The pins render each tooltip the way QToolTip does (rich if
``Qt.mightBeRichText``, else plain) and compare the shown text with the
existing wording. Offscreen, no grab, no main window.

Behaviour mutant table:

=====  =========================================  ===================================
id     mutant                                     pin
=====  =========================================  ===================================
E1     Face Moves row tooltip left raw            ``test_face_moves_row_tip_keeps_name``
E2     Knit row tooltip left raw                  ``test_knit_row_tip_keeps_name``
E3     Freeze row tooltip left raw                ``test_freeze_row_tip_keeps_name``
E4     name escaped twice (``&lt;`` shown)        all three (shown text differs)
E5     escaped without ``<qt>``                   ``test_row_tips_are_escaped_qt_literals``
E6     Freeze preview label left AutoText         ``test_freeze_preview_label_keeps_name``
E7     a note label or note tip left raw          ``test_note_label_and_tip_keep_name``
E8     caption tip raw, or ``<br>`` before escape ``test_face_moves_caption_tip_keeps_name_and_line_break``
=====  =========================================  ===================================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtGui import QTextDocument                         # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

import kenforma.ui.product_face_moves_dialog as face_moves     # noqa: E402
import kenforma.ui.product_freeze_dialog as freeze             # noqa: E402
import kenforma.ui.product_knit_dialog as knit                 # noqa: E402

NAME = 'Pad<A>&B'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _shown(tip: str) -> str:
    """The text QToolTip shows for ``tip``."""
    if Qt.mightBeRichText(tip):
        doc = QTextDocument()
        doc.setHtml(tip)
        return doc.toPlainText()
    return tip


def _close(dlg) -> None:
    dlg.close()
    dlg.deleteLater()
    QApplication.processEvents()


def test_face_moves_row_tip_keeps_name(qapp, monkeypatch):
    monkeypatch.setattr(
        face_moves, 'list_planar_named_faces', lambda _part: [NAME])
    dlg = face_moves.FaceMovesDialog(part=SimpleNamespace())
    try:
        dlg._load_faces()
        assert dlg._faces.count() == 1
        item = dlg._faces.item(0)
        assert item.text() == NAME
        assert _shown(item.toolTip()) == (
            f'{NAME} is a named planar face. Check it to move or tilt.')
    finally:
        _close(dlg)


def test_knit_row_tip_keeps_name(qapp, monkeypatch):
    monkeypatch.setattr(knit, 'list_surface_bodies', lambda _part: [NAME])
    dlg = knit.KnitSurfacesDialog(part=SimpleNamespace())
    try:
        dlg._load_surfaces()
        assert dlg._surfaces.count() == 1
        item = dlg._surfaces.item(0)
        assert item.text() == NAME
        assert _shown(item.toolTip()) == (
            f'{NAME} is a surface body. Tick it to include it in the knit.')
    finally:
        _close(dlg)


def test_freeze_row_tip_keeps_name(qapp, monkeypatch):
    row = SimpleNamespace(name=NAME, kind='Pad', frozen=False, broken=False)
    monkeypatch.setattr(freeze, 'feature_history', lambda _part: [row])
    dlg = freeze.FreezeFeaturesDialog(part=SimpleNamespace(freeze_after=None))
    try:
        dlg._load_rows()
        assert dlg._list.count() == 1
        item = dlg._list.item(0)
        assert item.text() == f'{NAME}  (Pad)'
        assert _shown(item.toolTip()) == (
            f'{NAME} (Pad). Inclusive freeze prefix ends here.')
    finally:
        _close(dlg)


# ── r1: literal raw tips, label text formats, notes and the caption ─────

AMP = 'A&B>C'      # no '<': an escaped tip without <qt> is shown as entities


def _label_shown(label) -> str:
    """The text a QLabel paints (AutoText parses rich-looking text)."""
    text = label.text()
    if (label.textFormat() == Qt.TextFormat.RichText
            or (label.textFormat() == Qt.TextFormat.AutoText
                and Qt.mightBeRichText(text))):
        doc = QTextDocument()
        doc.setHtml(text)
        return doc.toPlainText()
    return text


def test_row_tips_are_escaped_qt_literals(qapp, monkeypatch):
    monkeypatch.setattr(
        face_moves, 'list_planar_named_faces', lambda _part: [NAME, AMP])
    monkeypatch.setattr(knit, 'list_surface_bodies', lambda _part: [AMP])
    row = SimpleNamespace(name=AMP, kind='Pad', frozen=False, broken=False)
    monkeypatch.setattr(freeze, 'feature_history', lambda _part: [row])
    fm = face_moves.FaceMovesDialog(part=SimpleNamespace())
    kn = knit.KnitSurfacesDialog(part=SimpleNamespace())
    fr = freeze.FreezeFeaturesDialog(part=SimpleNamespace(freeze_after=None))
    try:
        fm._load_faces()
        kn._load_surfaces()
        fr._load_rows()
        assert fm._faces.item(0).toolTip() == (
            '<qt>Pad&lt;A&gt;&amp;B is a named planar face. '
            'Check it to move or tilt.</qt>')
        assert _shown(fm._faces.item(1).toolTip()) == (
            'A&B>C is a named planar face. Check it to move or tilt.')
        assert _shown(kn._surfaces.item(0).toolTip()) == (
            'A&B>C is a surface body. Tick it to include it in the knit.')
        assert _shown(fr._list.item(0).toolTip()) == (
            'A&B>C (Pad). Inclusive freeze prefix ends here.')
    finally:
        for dlg in (fm, kn, fr):
            _close(dlg)


def test_freeze_preview_label_keeps_name(qapp, monkeypatch):
    row = SimpleNamespace(name=NAME, kind='Pad', frozen=False, broken=False)
    monkeypatch.setattr(freeze, 'feature_history', lambda _part: [row])
    dlg = freeze.FreezeFeaturesDialog(part=SimpleNamespace(freeze_after=None))
    try:
        dlg._load_rows()
        dlg._list.setCurrentRow(0)
        dlg._refresh_preview()
        assert dlg._preview.textFormat() == Qt.TextFormat.PlainText
        assert _label_shown(dlg._preview) == (
            'Current freeze boundary: none. Proposed: freeze through '
            'Pad<A>&B (0 features, inclusive).')
    finally:
        _close(dlg)


def test_face_moves_caption_tip_keeps_name_and_line_break(qapp, monkeypatch):
    monkeypatch.setattr(
        face_moves, 'list_planar_named_faces', lambda _part: [NAME])
    dlg = face_moves.FaceMovesDialog(part=SimpleNamespace())
    try:
        dlg._load_faces()
        dlg._faces.item(0).setCheckState(Qt.CheckState.Checked)
        dlg._distance.setText('2')
        dlg._refresh_caption()
        assert dlg._schematic.textFormat() == Qt.TextFormat.PlainText
        assert dlg._schematic.toolTip() == (
            '<qt>History-based: adds a Move Face / Rotate Face feature after '
            'the current tree. Earlier features are not edited.<br>'
            'Pad&lt;A&gt;&amp;B moves +2 mm along its normal</qt>')
    finally:
        _close(dlg)


@pytest.mark.parametrize('which', ['face_moves', 'knit', 'freeze'])
def test_note_label_and_tip_keep_name(qapp, monkeypatch, which):
    if which == 'face_moves':
        monkeypatch.setattr(
            face_moves, 'list_planar_named_faces', lambda _part: [])
        dlg = face_moves.FaceMovesDialog(part=SimpleNamespace())
        show = dlg._set_error
    elif which == 'knit':
        monkeypatch.setattr(knit, 'list_surface_bodies', lambda _part: [])
        dlg = knit.KnitSurfacesDialog(part=SimpleNamespace())
        show = dlg.set_status
    else:
        monkeypatch.setattr(freeze, 'feature_history', lambda _part: [])
        dlg = freeze.FreezeFeaturesDialog(
            part=SimpleNamespace(freeze_after=None))
        show = dlg.set_status
    try:
        show('Pad<A>&B is not a named planar face on this part.\nRetry.')
        assert dlg._note.textFormat() == Qt.TextFormat.PlainText
        assert _label_shown(dlg._note) == (
            'Pad<A>&B is not a named planar face on this part.\nRetry.')
        assert dlg._note.toolTip() == (
            '<qt>Pad&lt;A&gt;&amp;B is not a named planar face on this '
            'part.<br>Retry.</qt>')
    finally:
        _close(dlg)
