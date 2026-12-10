"""
tests/test_ui_interference_panel.py
===================================
Offscreen widget tests for the Interference dock.

The sentences and rows are claimed in ``tests/test_ui_interference.py``
(no Qt). This file is the shell: a report's pairs appear as rows, a
click announces the pair, and an unavailable kernel is a caption
rather than an empty "clear".
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly.clash import Clash                    # noqa: E402
from kenforma.ui.interference import (                 # noqa: E402
    ClashReport, UncheckedPair,
)
from kenforma.ui.interference_panel import InterferencePanel  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = InterferencePanel()
    yield p
    p.deleteLater()


def _report(*pairs, unavailable=None):
    clashes = tuple(Clash(a, b, dist) for a, b, dist in pairs)
    return ClashReport(clashes=clashes, unavailable=unavailable)


class TestTheList:

    def test_a_clear_assembly_has_no_rows(self, panel):
        panel.load_report(_report(), has_assembly=True)
        assert panel._tree.topLevelItemCount() == 0
        assert 'no volume overlap' in panel._header.text()

    def test_a_part_run_clears_it(self, panel):
        panel.load_report(_report(('a', 'b', 0.0)), has_assembly=True)
        panel.clear()
        assert panel._tree.topLevelItemCount() == 0
        assert panel._header.text() == 'Interference'
        assert panel.report is None

    def test_a_pair_is_listed_by_both_names(self, panel):
        panel.load_report(_report(('bracket_1', 'plate_1', 0.0)),
                          has_assembly=True)
        assert panel._tree.topLevelItemCount() == 1
        text = panel._tree.topLevelItem(0).text(0)
        assert 'bracket_1' in text and 'plate_1' in text
        assert '∩' in text
        assert panel._tree.topLevelItem(0).text(1) == 'volume overlap'

    def test_a_nested_pair_keeps_the_note(self, panel):
        panel.load_report(_report(('housing', 'shaft', 0.012)),
                          has_assembly=True)
        note = panel._tree.topLevelItem(0).text(1)
        assert 'nested' in note

    def test_two_pairs_are_two_rows(self, panel):
        panel.load_report(
            _report(('a', 'b', 0.0), ('c', 'd', 0.0)),
            has_assembly=True)
        assert panel._tree.topLevelItemCount() == 2
        assert '2 pairs' in panel._header.text()

    def test_unavailable_is_a_caption_not_a_clear_list(self, panel):
        """Silent-empty would read as "no clashes" when the kernel
        never ran."""
        panel.load_report(
            _report(unavailable='pythonocc-core is required for assembly clash.'),
            has_assembly=True)
        assert panel._tree.topLevelItemCount() == 0
        assert 'unavailable' in panel._header.text()
        assert 'pythonocc' in panel._caption.text().lower()
        assert not panel._caption.isHidden()


class TestAClick:

    def test_a_click_announces_the_pair(self, panel):
        panel.load_report(_report(('left', 'right', 0.0)), has_assembly=True)
        seen = []
        panel.pair_selected.connect(lambda a, b: seen.append((a, b)))
        item = panel._tree.topLevelItem(0)
        panel._tree.setCurrentItem(item)
        panel._on_item_clicked(item, 0)
        assert seen == [('left', 'right')]
        assert panel.selected_pair() == ('left', 'right')

    def test_selected_pair_is_none_when_empty(self, panel):
        assert panel.selected_pair() is None


class TestStaleAndPartial:

    def test_verifying_keeps_the_rows_and_says_so(self, panel):
        panel.load_report(_report(('a', 'b', 0.0)), has_assembly=True)
        panel.show_verifying(3)
        assert panel.is_checking
        assert panel.is_stale
        assert not panel.is_partial
        assert panel.revision == 3
        assert panel._tree.topLevelItemCount() == 1
        assert panel._header.text() == 'Interference'
        assert panel._caption.text() == 'Checking interference\u2026'

    def test_an_edit_marks_the_list_stale(self, panel):
        panel.load_report(_report(('a', 'b', 0.0)), has_assembly=True)
        panel.mark_stale(4)
        assert panel.is_stale
        assert not panel.is_checking
        assert panel.revision == 4
        assert panel._header.text() == 'Interference  ·  1 pair  ·  stale'
        assert panel._header.text().endswith('  ·  stale')
        assert panel._caption.text() == 'stale'
        assert panel._tree.topLevelItemCount() == 1

    def test_an_edit_during_a_check_marks_the_header_stale(self, panel):
        panel.show_verifying(3)
        panel.mark_stale(4)
        assert panel.is_stale
        assert not panel.is_checking
        assert panel.revision == 4
        assert panel._header.text() == 'Interference  ·  stale'
        assert panel._caption.text() == 'stale'

    def test_a_partial_report_is_labelled_partial(self, panel):
        report = ClashReport(
            clashes=(Clash('a', 'b', 0.0),), revision=5, partial=True)
        panel.show_partial(report, 5)
        assert panel.is_partial
        assert panel.is_checking
        assert panel.is_stale
        assert panel._header.text() == 'Interference  ·  1 pair so far'
        assert panel._caption.text() == 'Checking interference\u2026'
        assert panel._tree.topLevelItemCount() == 1
        two = ClashReport(
            clashes=(Clash('a', 'b', 0.0), Clash('c', 'd', 0.0)),
            revision=6, partial=True,
        )
        panel.show_partial(two, 6)
        assert panel._header.text() == 'Interference  ·  2 pairs so far'
        assert panel._caption.text() == 'Checking interference\u2026'

    def test_a_finished_report_is_fresh(self, panel):
        panel.show_verifying(1)
        panel.load_report(
            ClashReport(clashes=(), revision=2), has_assembly=True)
        assert not panel.is_stale
        assert not panel.is_checking
        assert not panel.is_partial
        assert panel.revision == 2
        assert panel._header.text() == 'Interference  ·  no volume overlap'

    def test_revision_zero_is_kept(self, panel):
        panel.load_report(ClashReport(revision=0), has_assembly=True)
        assert panel.revision == 0

    def test_pair_progress_names_how_many(self, panel):
        panel.show_verifying(1)
        panel.show_pair_progress(40, 190)
        assert panel._header.text() == 'Interference'
        assert panel._caption.text() == (
            'Checking interference\u2026 40 of 190 pairs'
        )
        assert panel._tree.topLevelItemCount() == 0
        panel.show_partial(
            ClashReport(clashes=(Clash('left', 'right', 0.0),), revision=1),
            1, done=1, total=190,
        )
        header = panel._header.text()
        panel.show_pair_progress(40, 190)
        assert panel._header.text() == header
        assert panel._caption.text() == (
            'Checking interference\u2026 40 of 190 pairs'
        )
        assert panel._tree.topLevelItemCount() == 1

    def test_an_unchecked_pair_is_a_line_and_the_rest_stay(self, panel):
        report = ClashReport(
            clashes=(Clash('left', 'right', 0.0),),
            unchecked=(UncheckedPair('left', 'cap', 'BRep failed'),),
            revision=7,
        )
        panel.load_report(report, has_assembly=True)
        assert panel._caption.text() == '1 pair could not be checked'
        assert panel._tree.topLevelItemCount() == 2
        assert panel._tree.topLevelItem(1).text(0) == 'left ∩ cap'
        assert panel._tree.topLevelItem(1).text(1) == 'could not be checked'
