"""
tests/test_ui_l39_feature_tree_name_html.py
===========================================
L39 #76 (UXC code-read, verified by rendering): a feature tree row is a
rich-text QLabel built by ``FeatureTreePanel._feature_label_html``, and
the feature name went into that HTML unescaped. A feature named
``<b>x`` showed a bold "x", ``Pad<A>`` showed "Pad", and ``R&amp;D``
showed "R&D". The name is now escaped, so every typed name shows as
typed; the kind badge and its colour stay rich text.

Offscreen: a small inch part with real extrudes, ``load_part``, and the
row label's text rendered with ``QTextDocument`` (what an AutoText
QLabel does with rich text). No grab, no display marker.

=====  ======================================  ==========================================
id     mutant                                  pin
=====  ======================================  ==========================================
H1     name not escaped (main)                 ``test_a_typed_name_shows_as_typed``
H2     the whole label escaped                 ``test_the_badge_stays_rich_text``,
                                               ``test_a_typed_name_shows_as_typed``
H3     escaped with quote=True                 equivalent: ``&quot;`` renders as ``"``
                                               (``test_a_quote_shows_as_typed`` passes)
=====  ======================================  ==========================================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                   # noqa: E402
from PyQt6.QtGui import QTextDocument                         # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel              # noqa: E402

from kenforma.part import Material, Part                      # noqa: E402
from kenforma.ui.feature_tree import FeatureTreePanel         # noqa: E402
from kenforma.units import UnitSystem, degree, inch           # noqa: E402

TYPED = ['<b>x', 'Pad<A>', 'R&amp;D']
PLAIN = ['Boss1', 'A&B', 'Cut 2']
QUOTED = 'Hole "A"'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _part(names):
    part = Part(units=UnitSystem(length=inch, angle=degree), name='P',
                material=Material.aluminum())
    for index, name in enumerate(names):
        @part.sketch(part.XY_plane, name=f'sk{index}')
        def profile(sk):
            sk.polyline([
                (0 * inch, 0 * inch), (2 * inch, 0 * inch),
                (2 * inch, 1 * inch), (0 * inch, 1 * inch),
            ])
            return sk
        part.extrude(profile, depth=0.5 * inch, name=name)
    return part


@pytest.fixture
def labels(qapp):
    panels = []

    def load(names):
        panel = FeatureTreePanel()
        panels.append(panel)
        panel.load_part(_part(names))
        tree = panel._tree
        found = {}
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if not data or data[0] != 'feature':
                continue
            label = tree.itemWidget(item, 1)
            if isinstance(label, QLabel) and data[1].name in names:
                found[data[1].name] = label
        return found

    yield load
    for panel in panels:
        panel.deleteLater()
    QApplication.processEvents()


def _shown(label):
    text = label.text()
    if label.textFormat() == Qt.TextFormat.PlainText or not Qt.mightBeRichText(text):
        return text
    doc = QTextDocument()
    doc.setHtml(text)
    return doc.toPlainText()


@pytest.mark.parametrize('name', TYPED)
def test_a_typed_name_shows_as_typed(labels, name):
    label = labels([name])[name]
    assert _shown(label) == f'[EX] {name}'


@pytest.mark.parametrize('name', PLAIN)
def test_a_plain_name_is_unchanged(labels, name):
    label = labels([name])[name]
    assert _shown(label) == f'[EX] {name}'


def test_a_quote_shows_as_typed(labels):
    label = labels([QUOTED])[QUOTED]
    assert _shown(label) == f'[EX] {QUOTED}'


def test_the_badge_stays_rich_text(labels):
    rows = labels(['<b>x', 'Boss1'])
    for label in rows.values():
        assert Qt.mightBeRichText(label.text())
        assert label.text().startswith('<span style="color:')
        assert '[EX]</span>' in label.text()
    assert '&lt;b&gt;x' in rows['<b>x'].text()


def test_every_row_in_one_tree(labels):
    rows = labels(TYPED + PLAIN)
    assert {name: _shown(label) for name, label in rows.items()} == {
        name: f'[EX] {name}' for name in TYPED + PLAIN}
