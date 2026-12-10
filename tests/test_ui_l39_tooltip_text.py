"""
tests/test_ui_l39_tooltip_text.py
=================================
One shared helper, :func:`kenforma.ui.tooltip_text.plain_tooltip`, for
tooltips that carry user names; View > PMI uses it and the Assembly
tree now does too.

A string such as ``Interferes with Pad<A>&B`` looks like rich text to
Qt, so ``<A>`` is eaten as a tag and the user sees ``Pad&B``. The
helper escapes the text into a ``<qt>`` string. ``pmi_panel.
tooltip_html`` (from #4031) is now that helper, not a copy. The
Assembly tree's instance tooltip goes through it, and its header and
mate rows (QLabel, AutoText by default) are set to plain text so an
assembly or mate name with ``<`` is shown as typed.

Copies left for later because open PRs own their files at write time:
``drawing_context.plain_tooltip``, ``named_face_panel.plain_tooltip``
(#4035) and the inline escapes in the Face Moves / Knit / Freeze
dialogs (#4043).

Offscreen, no grab, no main window (SimpleNamespace assembly, as in
test_ui_interference_wiring.py).

Behaviour mutant table:

=====  ==============================================  =================================================
id     mutant                                          pin
=====  ==============================================  =================================================
T1     helper does not escape                          ``test_helper_shows_the_text_as_typed``
T2     helper keeps ``\\n`` (no ``<br>``)               ``test_helper_shows_the_text_as_typed``
T3     helper returns ``<qt></qt>`` for empty text     ``test_helper_empty_is_empty``
T4     pmi keeps its own copy                          ``test_pmi_uses_the_shared_helper``
T5     instance tooltip left raw                       ``test_instance_tooltip_keeps_partner_name``
T6     header left AutoText                            ``test_header_and_mate_rows_are_plain_text``
T7     mate rows left AutoText                         ``test_header_and_mate_rows_are_plain_text``
=====  ==============================================  =================================================
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtGui import QTextDocument                         # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

import kenforma.ui.pmi_panel as pmi_panel                     # noqa: E402
from kenforma.assembly.clash import Clash                     # noqa: E402
from kenforma.ui.assembly_view import AssemblyView            # noqa: E402
from kenforma.ui.interference import ClashReport              # noqa: E402
from kenforma.ui.tooltip_text import plain_tooltip            # noqa: E402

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


def _inst(name):
    return SimpleNamespace(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=SimpleNamespace(n_features=0, features=[]),
        transform=np.eye(4),
        transparency=1.0,
    )


def _mate(name):
    return SimpleNamespace(
        name=name,
        kind=SimpleNamespace(name='COINCIDENT'),
        residual=lambda: 0.0,
    )


def _assembly(mates=()):
    return SimpleNamespace(
        name=NAME, n_instances=2, n_mates=len(mates),
        classification='UNCONTROLLED',
        instances=[_inst('left'), _inst(NAME)], mates=list(mates),
    )


@pytest.mark.parametrize('text', [
    NAME, 'a < b & c > d', 'Pad<A>\nsecond <line>', "quote ' and \"",
])
def test_helper_shows_the_text_as_typed(qapp, text):
    tip = plain_tooltip(text)
    assert tip.startswith('<qt>') and tip.endswith('</qt>')
    assert Qt.mightBeRichText(tip)
    assert _shown(tip) == text


def test_helper_empty_is_empty():
    assert plain_tooltip('') == ''


def test_pmi_uses_the_shared_helper():
    assert pmi_panel.tooltip_html is plain_tooltip
    assert not hasattr(pmi_panel, 'html')


def test_instance_tooltip_keeps_partner_name(qapp):
    view = AssemblyView()
    try:
        report = ClashReport(clashes=(Clash('left', NAME, 0.0),),
                             unavailable=None)
        view.load_assembly(_assembly(), clash_report=report)
        left = view._tree.topLevelItem(0)
        assert left.text(0).startswith('left')
        assert _shown(left.toolTip(0)) == f'Interferes with {NAME}'
    finally:
        view.deleteLater()
        QApplication.processEvents()


def test_header_and_mate_rows_are_plain_text(qapp):
    view = AssemblyView()
    try:
        view.load_assembly(_assembly(mates=[_mate(NAME)]))
        assert view._header.textFormat() == Qt.TextFormat.PlainText
        assert f"Assembly: '{NAME}'" in view._header.text()
        assert len(view._mate_rows) == 1
        row = view._mate_rows[0]
        assert row.textFormat() == Qt.TextFormat.PlainText
        assert NAME in row.text()
    finally:
        view.deleteLater()
        QApplication.processEvents()


def test_helper_source_is_literal():
    assert plain_tooltip(NAME) == '<qt>Pad&lt;A&gt;&amp;B</qt>'
    assert plain_tooltip("it's\n<x>") == "<qt>it's<br>&lt;x&gt;</qt>"


def test_header_and_mate_row_text_is_literal(qapp):
    view = AssemblyView()
    try:
        view.load_assembly(_assembly(mates=[_mate(NAME)]))
        assert view._header.text() == (
            "Assembly: 'Pad<A>&B'  ·  2 parts  ·  1 mate  ·  UNCONTROLLED")
        assert view._mate_rows[0].text() == (
            '✓  Pad<A>&B                COINCIDENT    residual=0.00e+00')
        report = ClashReport(clashes=(Clash('left', NAME, 0.0),),
                             unavailable=None)
        view.apply_clash_report(report)
        assert view._header.textFormat() == Qt.TextFormat.PlainText
        assert view._header.text() == (
            "Assembly: 'Pad<A>&B'  ·  2 parts  ·  1 mate  ·  UNCONTROLLED"
            '  ·  1 clash')
        assert view._tree.topLevelItem(0).toolTip(0) == (
            '<qt>Interferes with Pad&lt;A&gt;&amp;B</qt>')
    finally:
        view.deleteLater()
        QApplication.processEvents()
