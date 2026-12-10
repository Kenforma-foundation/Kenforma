"""
tests/test_ui_l39_measure_status_plain.py
=========================================
The Measure panel's status line shows a quoted pick as typed.

A face identifier carries its feature's typed name (``Pad<b>1.top``).
The status label was AutoText, so "Pad<b>1.top is no longer on this
part." painted "Pad1.top is no longer on this part." with the rest in
bold, and a geometry refusal quoting ``'Pad<b>1.top'`` lost the tag the
same way. Offscreen, real OpenCASCADE part for the rerun path.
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

from kenforma.geometry.measure import MeasureError           # noqa: E402
from kenforma.ui.measure_tool import (                     # noqa: E402
    MeasureTool, dropped_entity,
)
from kenforma.units import UnitSystem                      # noqa: E402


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


class _Refusing:
    """Raises the sentence kenforma.geometry.measure.angle raises."""

    def __init__(self, sentence):
        self.sentence = sentence

    def measure(self, names):
        raise MeasureError('not_planar', self.sentence)


def test_a_dropped_typed_pick_reads_as_typed(qapp):
    tool = MeasureTool()
    tool.resize(420, 260)
    tool.show()
    qapp.processEvents()
    assert tool.bind_part(_part('Pad<b>1')) is True
    tool.pick('Pad<b>1.top')
    # The name is held even when OpenCASCADE cannot compute the area,
    # so the rerun-drop path still quotes it on a CPU runner.
    assert tool.picks == ('Pad<b>1.top',)
    tool.bind_part(_part('Pad2'))
    qapp.processEvents()
    want = 'Pad<b>1.top is no longer on this part.'
    assert want == dropped_entity('Pad<b>1.top')
    assert tool._status.isVisible()
    assert tool._status.text() == want
    assert tool._status.textFormat() == Qt.TextFormat.PlainText
    assert _painted(tool._status) == want
    tool.close()


@pytest.mark.parametrize('sentence', [
    "'Pad<b>1.top' is not a planar face.",
    "No minimum distance between 'R&amp;D.top' and 'Pad<A>.side'.",
])
def test_a_measure_refusal_reads_as_typed(qapp, sentence):
    tool = MeasureTool(_Refusing(sentence), units=UnitSystem('mm', 'degree'))
    tool.show()
    qapp.processEvents()
    tool.pick('a', 'b')
    qapp.processEvents()
    assert tool._status.isVisible()
    assert tool._status.text() == sentence
    assert _painted(tool._status) == sentence
    tool.close()


def test_a_plain_refusal_is_unchanged(qapp):
    """A canned refusal paints as before, and through the plain label.

    The sentence has no markup, so its painted text is the same in any
    format; the format pin is what fails if the status label goes back to
    AutoText (#4099 revert), so this control is not a free pass.
    """
    tool = MeasureTool()
    tool.show()
    qapp.processEvents()
    tool.pick('top')
    assert tool._status.text() == 'Run the part before measuring.'
    assert tool._status.textFormat() == Qt.TextFormat.PlainText
    assert _painted(tool._status) == 'Run the part before measuring.'
    tool.close()
