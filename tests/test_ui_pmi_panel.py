"""
tests/test_ui_pmi_panel.py
==========================
Offscreen widget tests for the PMI dock.

The rows and coverage join are claimed in ``tests/test_pmi_model.py``
(no Qt). This file is the shell: a declaration appears as a row, a
double-click copies the snippet, and a clear empties the list.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.pmi import (                                # noqa: E402
    COVERAGE_BOTH, COVERAGE_PART, PmiRow,
)
from kenforma.ui.pmi_panel import PmiPanel                   # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = PmiPanel()
    yield p
    p.deleteLater()


def _row(face='Boss1.top', characteristic='FLATNESS', zone='0.050',
         datums='', coverage=COVERAGE_PART, snippet=''):
    return PmiRow(
        face_id=face, characteristic=characteristic, zone=zone,
        datums=datums, coverage=coverage,
        snippet=snippet or f'FeatureControlFrame.of(part.named_face({face!r}))',
    )


class TestTheList:

    def test_empty_load_has_no_rows(self, panel):
        panel.load(part=None, drawing=None)
        assert panel._tree.topLevelItemCount() == 0
        assert 'no PMI' in panel._header.text()

    def test_a_row_lists_the_face_and_the_characteristic(self, panel):
        panel.model.set_rows([_row()])
        panel._repopulate()
        assert panel._tree.topLevelItemCount() == 1
        item = panel._tree.topLevelItem(0)
        assert item.text(0) == 'Boss1.top'
        assert item.text(1) == 'FLATNESS'
        assert 'callout' in panel._header.text()

    def test_two_rows_are_two_rows(self, panel):
        panel.model.set_rows([
            _row('Boss1.top'),
            _row('Cut1.wall', 'POSITION', 'D0.100(M)', 'A', COVERAGE_BOTH),
        ])
        panel._repopulate()
        assert panel._tree.topLevelItemCount() == 2
        assert '2 callouts' in panel._header.text()

    def test_a_dimension_row_lists_the_kind_and_the_nominal(self, panel):
        panel.model.set_rows([
            PmiRow('Boss1.top–Boss1.bottom', 'LINEAR', '5.000', '',
                   COVERAGE_PART, row_kind='dimension'),
        ])
        panel._repopulate()
        assert panel._tree.topLevelItemCount() == 1
        item = panel._tree.topLevelItem(0)
        assert 'LINEAR' in item.text(1)
        assert '5.000' in item.text(2)

    def test_clear_empties_it(self, panel):
        panel.model.set_rows([_row()])
        panel._repopulate()
        panel.clear()
        assert panel._tree.topLevelItemCount() == 0
        assert 'no PMI' in panel._header.text()


class TestCopyAndInsert:

    def test_copy_snippet_announces_the_text(self, panel, qapp):
        heard = []
        panel.snippet_copied.connect(heard.append)
        panel.status_message.connect(heard.append)
        snippet = "FeatureControlFrame.of(part.named_face('Boss1.top'))"
        panel.copy_snippet(snippet)
        assert snippet in heard
        assert any('Copied PMI snippet' in str(m) for m in heard)
        clipboard = qapp.clipboard()
        if clipboard is not None:
            assert clipboard.text() == snippet

    def test_insert_snippet_asks_the_window(self, panel):
        heard = []
        panel.insert_requested.connect(heard.append)
        panel.insert_snippet('FeatureControlFrame.of(part.named_face("x"))')
        assert heard == ['FeatureControlFrame.of(part.named_face("x"))']

    def test_empty_snippet_is_a_no_op(self, panel):
        heard = []
        panel.snippet_copied.connect(heard.append)
        panel.insert_requested.connect(heard.append)
        panel.copy_snippet('')
        panel.insert_snippet(None)
        assert heard == []
