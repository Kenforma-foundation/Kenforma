"""Tests for Issue #219: grouped, expandable, and dismissible undrawn-feature notice."""

from __future__ import annotations

import os
import pytest

from kenforma.ui.gl._undrawn_notice import (
    UNDRAWN_NOTICE_MAX_LINES,
    dismiss_undrawn_notice,
    format_undrawn_summary,
    render_undrawn_notice,
    toggle_undrawn_notice_expanded,
    undrawn_notice_is_expandable,
)


def _angled_cut_rows(count: int) -> list[tuple[str, str, str]]:
    return [
        (f'Slot_{i:02d}', 'cut_extrude', 'angled datum plane')
        for i in range(1, count + 1)
    ]


def test_format_undrawn_summary_groups_24_same_reason_rows() -> None:
    rows = _angled_cut_rows(24)
    collapsed = format_undrawn_summary(rows, expanded=False)
    assert collapsed == 'Not drawn: 24\u00d7 cut_extrude: angled datum plane'
    assert undrawn_notice_is_expandable(rows) is True

    expanded = format_undrawn_summary(rows, expanded=True)
    expanded_lines = expanded.split('\n')
    assert len(expanded_lines) == 24
    assert expanded_lines[0] == 'Not drawn: Slot_01 (cut_extrude): angled datum plane'
    assert expanded_lines[-1] == 'Not drawn: Slot_24 (cut_extrude): angled datum plane'


def test_format_undrawn_summary_preserves_exact_names_for_one_or_two_items() -> None:
    one = [('Block', 'extrude', 'angled datum plane')]
    assert format_undrawn_summary(one) == 'Not drawn: Block (extrude): angled datum plane'
    assert undrawn_notice_is_expandable(one) is False

    two = [
        ('CutA', 'cut_extrude', 'angled datum plane'),
        ('CutB', 'cut_extrude', 'angled datum plane'),
    ]
    text = format_undrawn_summary(two)
    assert text.split('\n') == [
        'Not drawn: CutA (cut_extrude): angled datum plane',
        'Not drawn: CutB (cut_extrude): angled datum plane',
    ]
    assert undrawn_notice_is_expandable(two) is False


def test_format_undrawn_summary_mixed_reasons_and_line_cap() -> None:
    rows = _angled_cut_rows(24) + [
        ('Blend1', 'fillet', 'variable radius'),
        ('Blend2', 'fillet', 'edge chain missing'),
        ('Blend3', 'fillet', 'tangent discontinuity'),
    ]
    collapsed_lines = format_undrawn_summary(rows, expanded=False).split('\n')
    assert len(collapsed_lines) == UNDRAWN_NOTICE_MAX_LINES
    assert collapsed_lines[0] == 'Not drawn: 24\u00d7 cut_extrude: angled datum plane'
    assert collapsed_lines[1] == 'Not drawn: Blend1 (fillet): variable radius'
    assert collapsed_lines[2] == '\u2026 and 2 more'

    expanded_lines = format_undrawn_summary(rows, expanded=True).split('\n')
    assert len(expanded_lines) == 27


def test_qt_banner_expand_collapse_and_dismiss_reshow_on_fresh_load() -> None:
    pytest.importorskip('PyQt6.QtWidgets')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication, QLabel, QPushButton, QWidget

    app = QApplication.instance() or QApplication([])
    assert app is not None
    host = QWidget()
    host.resize(640, 480)

    try:
        rows = _angled_cut_rows(24)
        render_undrawn_notice(host, rows, reset_state=True)

        label = host.findChild(QLabel, 'undrawnNotice')
        toggle_btn = host.findChild(QPushButton, 'undrawnNoticeToggle')
        dismiss_btn = host.findChild(QPushButton, 'undrawnNoticeDismiss')
        controls = host.findChild(QWidget, 'undrawnNoticeControls')
        assert label is not None and not label.isHidden()
        assert controls is not None and not controls.isHidden()
        assert toggle_btn is not None and not toggle_btn.isHidden()
        assert dismiss_btn is not None
        assert label.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert label.text() == 'Not drawn: 24\u00d7 cut_extrude: angled datum plane'
        assert toggle_btn.text() == 'Show all'

        # Expand to show all 24 feature lines
        assert toggle_undrawn_notice_expanded(host) is True
        assert len(label.text().split('\n')) == 24
        assert toggle_btn.text() == 'Hide details'

        # Collapse back to grouped summary
        assert toggle_undrawn_notice_expanded(host) is False
        assert label.text() == 'Not drawn: 24\u00d7 cut_extrude: angled datum plane'
        assert toggle_btn.text() == 'Show all'

        # Dismiss hides both label and controls
        dismiss_undrawn_notice(host)
        assert label.isHidden()
        assert controls.isHidden()

        # Re-render without reset keeps dismissed; fresh load re-shows banner
        render_undrawn_notice(host, rows, reset_state=False)
        assert label.isHidden()
        render_undrawn_notice(host, [('FreshCut', 'cut_extrude', 'angled datum plane')], reset_state=True)
        assert not label.isHidden()
        assert not controls.isHidden()
        assert toggle_btn.isHidden()
        assert label.text() == 'Not drawn: FreshCut (cut_extrude): angled datum plane'

        # Empty load hides everything cleanly
        render_undrawn_notice(host, (), reset_state=True)
        assert label.isHidden()
        assert controls.isHidden()
    finally:
        host.deleteLater()
