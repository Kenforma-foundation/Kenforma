"""
tests/test_ui_app_scrollbar_geometry.py
=======================================
App-wide scrollbar geometry, both orientations.

#3873 pinned rule heads and thumb/track colour. Horizontal height,
vertical width, handle min-size, add/sub-line collapse, and the
rendered bar thickness / arrow-button absence were unpinned. This
file pins those non-colour declarations and the offscreen-rendered
geometry.

Limits (not a native certification)
-----------------------------------
``QT_QPA_PLATFORM=offscreen`` is a 2-D Qt paint. QCommonStyle still
insets ``SC_ScrollBarGroove`` by ``PM_ScrollBarExtent`` at each end
even when add/sub-line rects are empty. Arrow absence is the empty
(or 0-thickness) add/sub-line rect, not a full-length groove.
"""

from __future__ import annotations

import os
import sys
from contextlib import contextmanager

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QListWidget, QStyle, QStyleOptionSlider,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.theme import PALETTE_A, PALETTE_B, current_theme, set_current_theme  # noqa: E402


# Literal non-colour declarations from application_stylesheet. Colour
# (background-color) is pinned in test_ui_app_scrollbar_contrast.py.
_EXPECTED_GEOMETRY = {
    'QScrollBar:vertical': ['width: 10px', 'border-radius: 5px'],
    'QScrollBar::handle:vertical': ['border-radius: 5px', 'min-height: 20px'],
    'QScrollBar::add-line:vertical,\nQScrollBar::sub-line:vertical': [
        'height: 0px',
    ],
    'QScrollBar:horizontal': ['height: 10px', 'border-radius: 5px'],
    'QScrollBar::handle:horizontal': ['border-radius: 5px', 'min-width: 20px'],
    'QScrollBar::add-line:horizontal,\nQScrollBar::sub-line:horizontal': [
        'width: 0px',
    ],
}


def _strip_c_comments(qss: str) -> str:
    """Drop ``/* ... */`` comments so a comment line is not part of a head."""
    pieces = []
    i = 0
    while i < len(qss):
        start = qss.find('/*', i)
        if start < 0:
            pieces.append(qss[i:])
            break
        pieces.append(qss[i:start])
        end = qss.find('*/', start + 2)
        if end < 0:
            break
        i = end + 2
    return ''.join(pieces)


def _qss_rules(qss: str) -> list[tuple[str, str]]:
    rules = []
    for chunk in _strip_c_comments(qss).split('}'):
        if '{' not in chunk:
            continue
        head, body = chunk.split('{', 1)
        head = head.strip()
        if head:
            rules.append((head, body.strip()))
    return rules


def _non_colour_decls(body: str) -> list[str]:
    decls = []
    for chunk in body.split(';'):
        item = ' '.join(chunk.split())
        if not item:
            continue
        if item.lower().startswith('background-color:'):
            continue
        decls.append(item)
    return decls


def _palette_groups():
    return (
        QPalette.ColorGroup.Active,
        QPalette.ColorGroup.Inactive,
        QPalette.ColorGroup.Disabled,
    )


def _palette_roles():
    roles = []
    seen = set()
    for role in QPalette.ColorRole:
        if role == QPalette.ColorRole.NColorRoles:
            continue
        key = int(role.value)
        if key in seen:
            continue
        seen.add(key)
        roles.append(role)
    return tuple(roles)


def _palette_snapshot(palette) -> tuple:
    rows = []
    for group in _palette_groups():
        for role in _palette_roles():
            color = palette.color(group, role)
            rows.append((
                group.name, role.name,
                int(color.red()), int(color.green()),
                int(color.blue()), int(color.alpha()),
            ))
    assert rows
    return tuple(rows)


def _assert_palette_identical(before, after, *, label: str) -> None:
    if before == after:
        return
    diffs = [
        f'{old[0]}.{old[1]} #{old[2]:02X}{old[3]:02X}{old[4]:02X}'
        f'→#{new[2]:02X}{new[3]:02X}{new[4]:02X}'
        for old, new in zip(before, after)
        if old != new
    ]
    raise AssertionError(
        f'{label}: QPalette changed ({len(diffs)} roles): '
        + '; '.join(diffs[:12])
    )


def _flush(widget) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.update()
    if app is not None:
        app.processEvents()


def _forced_list(parent=None) -> QListWidget:
    widget = QListWidget(parent)
    widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    widget.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    for index in range(40):
        widget.addItem(('wide item %02d ' % index) * 8)
    widget.resize(180, 160)
    widget.show()
    _flush(widget)
    return widget


def _subcontrol(bar, part):
    opt = QStyleOptionSlider()
    opt.initFrom(bar)
    opt.orientation = bar.orientation()
    opt.minimum = bar.minimum()
    opt.maximum = bar.maximum()
    opt.sliderPosition = bar.sliderPosition()
    opt.sliderValue = bar.value()
    opt.singleStep = bar.singleStep()
    opt.pageStep = bar.pageStep()
    opt.upsideDown = bar.invertedAppearance()
    opt.rect = bar.rect()
    if bar.orientation() == Qt.Orientation.Horizontal:
        opt.state |= QStyle.StateFlag.State_Horizontal
    return bar.style().subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        opt,
        part,
        bar,
    )


def _live_top_level_count(app) -> int:
    n = 0
    for widget in app.topLevelWidgets():
        try:
            widget.objectName()
        except RuntimeError:
            continue
        n += 1
    return n


def _close_created(created) -> None:
    for widget in created:
        try:
            widget.close()
        except RuntimeError:
            pass
        try:
            widget.setParent(None)
            widget.deleteLater()
        except RuntimeError:
            pass


def _assert_no_leak_before_restore(
    app, previous_theme, previous_sheet, expected_palette_rows, top_before,
) -> None:
    if current_theme() is not previous_theme:
        raise AssertionError(
            f'test leaked theme: ended on {current_theme().name!r}, '
            f'expected {previous_theme.name!r}. Restore the theme in '
            f'the test body before the fixture check.'
        )
    expected_end = application_stylesheet(previous_theme)
    assert app.styleSheet() in (previous_sheet, expected_end), (
        'app stylesheet leaked before restore'
    )
    _assert_palette_identical(
        expected_palette_rows, _palette_snapshot(app.palette()),
        label='pre-restore app palette',
    )
    top_after = _live_top_level_count(app)
    assert top_after == top_before, (
        f'top-level widget leak: before={top_before} after={top_after}'
    )


@contextmanager
def _app_chrome_guard(app):
    """Snapshot/restore app chrome. Restore always runs, even if checks fail."""
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_palette_rows = _palette_snapshot(previous_palette)
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    expected_palette_rows = _palette_snapshot(app.palette())
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    top_before = _live_top_level_count(app)

    class _Created(list):
        restore_theme = None

    created = _Created()

    def restore_theme():
        live = app.styleSheet()
        expected = application_stylesheet(current_theme())
        leaking = live != previous_sheet and live != expected
        set_current_theme(previous_theme, settings=None)
        if leaking and sys.exc_info()[1] is None:
            raise AssertionError(
                'app stylesheet leaked before theme restore'
            )

    def restore_all():
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(QPalette(previous_palette))
        app.processEvents()

    created.restore_theme = restore_theme
    body_error = None
    try:
        yield created
    except BaseException as exc:
        body_error = exc
        raise
    finally:
        leak_error = None
        try:
            _close_created(created)
            QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
            app.processEvents()
            if body_error is None:
                _assert_no_leak_before_restore(
                    app, previous_theme, previous_sheet,
                    expected_palette_rows, top_before,
                )
        except Exception as exc:
            leak_error = exc
        restore_all()
        try:
            assert app.styleSheet() == previous_sheet
            _assert_palette_identical(
                previous_palette_rows, _palette_snapshot(app.palette()),
                label='restored app palette')
        except Exception as exc:
            if leak_error is None:
                leak_error = exc
        if leak_error is not None:
            raise leak_error


@pytest.fixture(autouse=True)
def _no_leak_app_chrome(qapp):
    """Snapshot/restore the global theme, sheet, and palette. No persist."""
    with _app_chrome_guard(qapp) as created:
        yield qapp, created


@pytest.fixture(scope='module', autouse=True)
def _zero_top_levels_after_file(qapp):
    # Process-lifetime QApplication (L31) keeps top-levels from earlier
    # files in this worker. This file's invariant is a zero delta, not
    # a clean process.
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    qapp.processEvents()
    baseline = _live_top_level_count(qapp)
    yield
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    qapp.processEvents()
    leftover = _live_top_level_count(qapp)
    assert leftover == baseline, leftover


def test_scrollbar_geometry_declarations_both_palettes():
    for theme in (PALETTE_A, PALETTE_B):
        qss = application_stylesheet(theme)
        by_head = dict(_qss_rules(qss))
        for head, expected in _EXPECTED_GEOMETRY.items():
            assert head in by_head, head
            assert _non_colour_decls(by_head[head]) == expected, head


@pytest.mark.xdist_group('app_chrome')
def test_rendered_scrollbar_thickness_both_palettes(
    qapp, _no_leak_app_chrome,
):
    app, created = _no_leak_app_chrome
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        widget = _forced_list()
        created.append(widget)
        vbar = widget.verticalScrollBar()
        hbar = widget.horizontalScrollBar()
        assert vbar.maximum() > 0
        assert hbar.maximum() > 0
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            app.setPalette(app.style().standardPalette())
            app.setStyleSheet(application_stylesheet(theme))
            _flush(widget)
            assert hbar.height() == 10, (theme.name, hbar.height())
            assert vbar.width() == 10, (theme.name, vbar.width())
    finally:
        created.restore_theme()


@pytest.mark.xdist_group('app_chrome')
def test_rendered_scrollbar_arrows_absent_both_palettes(
    qapp, _no_leak_app_chrome,
):
    app, created = _no_leak_app_chrome
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        widget = _forced_list()
        created.append(widget)
        vbar = widget.verticalScrollBar()
        hbar = widget.horizontalScrollBar()
        assert vbar.maximum() > 0
        assert hbar.maximum() > 0
        for theme in (PALETTE_A, PALETTE_B):
            set_current_theme(theme, settings=None)
            app.setPalette(app.style().standardPalette())
            app.setStyleSheet(application_stylesheet(theme))
            _flush(widget)
            for bar, vertical in ((vbar, True), (hbar, False)):
                add = _subcontrol(bar, QStyle.SubControl.SC_ScrollBarAddLine)
                sub = _subcontrol(bar, QStyle.SubControl.SC_ScrollBarSubLine)
                groove = _subcontrol(bar, QStyle.SubControl.SC_ScrollBarGroove)
                if vertical:
                    assert add.height() == 0 or add.isEmpty(), add
                    assert sub.height() == 0 or sub.isEmpty(), sub
                    assert groove.width() == bar.width(), (groove, bar.rect())
                    # QCommonStyle insets the groove by the bar thickness
                    # at each end even when the arrow rects are empty.
                    # Groove plus those two reservations is the bar
                    # (± 0). A style that collapsed the arrows fully
                    # would have groove.height() == bar.height().
                    spanned = groove.height() + 2 * bar.width()
                    assert spanned == bar.height() or groove.height() == bar.height(), (
                        theme.name, 'vertical', groove, bar.rect()
                    )
                else:
                    assert add.width() == 0 or add.isEmpty(), add
                    assert sub.width() == 0 or sub.isEmpty(), sub
                    assert groove.height() == bar.height(), (groove, bar.rect())
                    spanned = groove.width() + 2 * bar.height()
                    assert spanned == bar.width() or groove.width() == bar.width(), (
                        theme.name, 'horizontal', groove, bar.rect()
                    )
    finally:
        created.restore_theme()


def test_chrome_guard_restores_after_body_failure(qapp):
    start_theme = current_theme()
    start_sheet = qapp.styleSheet()
    start_rows = _palette_snapshot(qapp.palette())
    with pytest.raises(RuntimeError, match='deliberate body failure'):
        with _app_chrome_guard(qapp):
            set_current_theme(PALETTE_B, settings=None)
            qapp.setStyleSheet(application_stylesheet(PALETTE_B))
            leaked = QPalette(qapp.palette())
            leaked.setColor(
                QPalette.ColorGroup.Active,
                QPalette.ColorRole.Base,
                QColor(0x12, 0x34, 0x56),
            )
            qapp.setPalette(leaked)
            raise RuntimeError('deliberate body failure')
    assert current_theme() is start_theme
    assert qapp.styleSheet() == start_sheet
    _assert_palette_identical(
        start_rows, _palette_snapshot(qapp.palette()),
        label='after failed body',
    )
