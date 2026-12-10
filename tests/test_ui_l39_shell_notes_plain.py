"""
tests/test_ui_l39_shell_notes_plain.py
======================================
The Shell dialog shows face names as typed.

Openings and per-face overrides name faces by identifier, which
carries the feature's typed name (``Pad<b>1.top``). The openings
note, the override note and the refusal note were AutoText, so
``Pad<b>1.top, R&amp;D.side`` painted "Pad1.top, R&D.side" with the
rest in bold. Offscreen, no OpenCASCADE.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import QTextDocument                      # noqa: E402
from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.shell_dialog import (                     # noqa: E402
    OPENING_HAS_NO_THICKNESS, ShellDialog,
)


def _painted(label) -> str:
    """What the label paints: Qt reads AutoText as rich when
    ``Qt.mightBeRichText`` says so, RichText always, PlainText never."""
    text = label.text()
    fmt = label.textFormat()
    rich = fmt == Qt.TextFormat.RichText or (
        fmt == Qt.TextFormat.AutoText and Qt.mightBeRichText(text))
    doc = QTextDocument()
    if rich:
        doc.setHtml(text)
    else:
        doc.setPlainText(text)
    return doc.toPlainText()


@pytest.fixture(scope="module")
def qapp():
    return QApplication.instance() or QApplication([])


def _part(feature_name):
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(name="l39_probe", units=UnitSystem("mm", "degree"),
                material=Material.aluminum())

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                     (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(profile, depth=5 * mm, name=feature_name)
    return part


def _read_only(qapp):
    dialog = ShellDialog(
        openings=('Pad<b>1.top', 'R&amp;D.side'), openings_writable=False,
        face_thickness=(('Pad<A>.side', 2.0, 'mm'),),
        face_thickness_writable=False, thickness=1.0)
    dialog.show()
    qapp.processEvents()
    return dialog


def test_the_openings_note_reads_as_typed(qapp):
    dialog = _read_only(qapp)
    note = dialog._openings_note
    assert note.isVisible()
    assert note.text() == 'Pad<b>1.top, R&amp;D.side'
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert _painted(note) == 'Pad<b>1.top, R&amp;D.side'
    dialog.close()


def test_the_override_note_reads_as_typed(qapp):
    dialog = _read_only(qapp)
    note = dialog._override_note
    assert note.text().startswith('Pad<A>.side = ')
    assert note.textFormat() == Qt.TextFormat.PlainText
    assert _painted(note) == note.text()
    dialog.close()


def test_the_opening_refusal_reads_as_typed(qapp):
    dialog = ShellDialog(
        openings=('Pad<b>1.top',),
        face_thickness=(('Pad<b>1.top', 2.0, 'mm'),), thickness=1.0)
    dialog.show()
    qapp.processEvents()
    dialog._override_list.setCurrentRow(0)
    dialog._override_thickness.setText('3 mm')
    dialog.accept()
    qapp.processEvents()
    want = OPENING_HAS_NO_THICKNESS.format(face='Pad<b>1.top')
    assert dialog._note.text() == want
    assert dialog._note.textFormat() == Qt.TextFormat.PlainText
    assert _painted(dialog._note) == want
    dialog.close()


def test_plain_names_are_unchanged(qapp):
    dialog = ShellDialog(openings=('Box.top',), openings_writable=False,
                         thickness=1.0)
    dialog.show()
    qapp.processEvents()
    assert _painted(dialog._openings_note) == 'Box.top'
    dialog.close()
