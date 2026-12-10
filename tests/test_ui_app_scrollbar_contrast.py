"""
tests/test_ui_app_scrollbar_contrast.py
======================================
App-wide scrollbar thumb/track contrast, both orientations.

Application QSS previously styled ``QScrollBar:vertical`` only.
Horizontal bars inherited ``QWidget { background-color: panels }``, so
thumb and track were the same colour (1:1). The vertical thumb was
``grid_minor`` on ``gradient_bottom`` (1.36:1 A / 1.29:1 B). Both
orientations now use the Measure-proven tokens: ``grid_major`` on
``gradient_bottom`` (≥3:1).

Limits (not a native certification)
-----------------------------------
``QT_QPA_PLATFORM=offscreen`` is a 2-D Qt paint. It is not a GPU
compositor and not the host OS scrollbar. UXC disposition: pending
independent inspection of the PNGs under
``/tmp/batch-l2-app-scrollbars-*.png``. This file does not claim UXC
acceptance.
"""

from __future__ import annotations

import os
import statistics
import sys
from contextlib import contextmanager

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QListWidget, QStyle, QStyleOptionSlider, QTextEdit,
    QWidget,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, contrast_ratio, current_theme, mix_hex,
    set_current_theme,
)


_SHOT_PREFIX = '/tmp/batch-l2-app-scrollbars'
_CONTRAST_MIN = 3.0

# Literal rule heads from application_stylesheet. Not derived from
# kenforma.ui.app._QSS_TEMPLATE.
_EXPECTED_SCROLL_HEADS = [
    'QScrollBar:vertical',
    'QScrollBar::handle:vertical',
    'QScrollBar::handle:vertical:hover',
    'QScrollBar::handle:vertical:pressed',
    'QScrollBar::handle:vertical:disabled',
    'QScrollBar::add-line:vertical,\nQScrollBar::sub-line:vertical',
    'QScrollBar:horizontal',
    'QScrollBar::handle:horizontal',
    'QScrollBar::handle:horizontal:hover',
    'QScrollBar::handle:horizontal:pressed',
    'QScrollBar::handle:horizontal:disabled',
    'QScrollBar::add-line:horizontal,\nQScrollBar::sub-line:horizontal',
]

# Decision 5 colour literals. Independent of Theme.grid_major / mix_hex
# at assertion time, except the disabled oracle below which is computed
# once then hard-coded here.
_PINNED = {
    'futuristic_blue': {
        'track': '#081022',
        'thumb': '#52719C',
        'hover': '#8EA4C2',
        'pressed': '#738DB1',
        'disabled': '#293C59',
        'ratio': 3.79,
    },
    'ubuntu_purple': {
        'track': '#2C001E',
        'thumb': '#8C5C82',
        'hover': '#BA9DB4',
        'pressed': '#A5809E',
        'disabled': '#57294B',
        'ratio': 3.52,
    },
}

# Local mix_hex oracle for the disabled thumb. The hex in _PINNED is the
# hard-coded pin; the oracle confirms it. t=0 is front (thumb).
_DISABLED_ORACLE_T = 0.55

# Non-scrollbar slice of _QSS_TEMPLATE on pinned main (everything
# before '/* Scroll bars */' plus everything from '/* Toolbar */').
# Format keys match application_stylesheet's existing press/hover/line
# keys; scrollbar keys are not in this slice.
_UNCHANGED_REST_TEMPLATE = """
/* Kenforma dark theme */
QWidget {{
    background-color: {panels};
    color: {text};
    font-family: 'JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace;
    font-size: 13px;
}}

QMainWindow {{
    background-color: {panels};
}}

/* Disabled push buttons: muted ink on a flat surface with the hairline
   border colour, so a disabled OK no longer reads like a live one
   (UXC #4108 M1, UXC #4112 H1). Existing tokens only: the
   disabled-menu-item ink (chrome_tokens 'muted'), the panel surface
   ('button_bg') and the hairline line ('button_border'). Set only
   color, background-color and border-color — no border shorthand —
   so the box model and size stay with Fusion. */
QPushButton:disabled {{
    color: {disabled};
    background-color: {panels};
    border-color: {line};
}}

/* Menu bar */
QMenuBar {{
    background-color: {deep};
    color: {text};
    border-bottom: 1px solid {line};
}}
QMenuBar::item:selected {{
    background-color: {hover};
}}
QMenu {{
    background-color: {deep};
    border: 1px solid {press};
}}
QMenu::item:selected {{
    background-color: {hover};
}}
QMenu::item:disabled {{
    color: {disabled};
}}
QMenu::separator {{
    height: 1px;
    background: {line};
    margin: 3px 8px;
}}

/* Status bar */
QStatusBar {{
    background-color: {deep};
    color: {secondary};
    border-top: 1px solid {line};
}}

/* Dock widgets */
QDockWidget {{
    color: {text};
    titlebar-close-icon: url(none);
}}
QDockWidget::title {{
    background-color: {deep};
    padding: 4px 8px;
    border-bottom: 1px solid {line};
}}

/* Splitter */
QSplitter::handle {{
    background-color: {line};
    width: 2px;
    height: 2px;
}}

/* Toolbar */
QToolBar {{
    background-color: {deep};
    border-bottom: 1px solid {line};
    spacing: 4px;
    padding: 2px;
}}
QToolButton {{
    background-color: transparent;
    border: none;
    border-radius: 4px;
    padding: 4px 6px;
    color: {text};
    font-size: 11px;
}}
QToolButton:hover {{
    background-color: {hover};
}}
QToolButton:pressed {{
    background-color: {press};
}}
QToolButton:focus {{
    border: 1px solid {accent};
}}

/* Classification badge colors (set via object names) */
QLabel#badge_uncontrolled {{ color: #a6e3a1; }}   /* green */
QLabel#badge_itar         {{ color: #fab387; }}   /* orange */
QLabel#badge_classified   {{ color: #f38ba8; }}   /* red */
"""


def _disabled_oracle(thumb: str, track: str) -> str:
    return mix_hex(thumb, track, _DISABLED_ORACLE_T)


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


def _qss_rule_heads(qss: str) -> list[str]:
    """Selector text of each rule: split before '{', then strip."""
    heads = []
    for chunk in _strip_c_comments(qss).split('}'):
        if '{' not in chunk:
            continue
        head = chunk.split('{', 1)[0].strip()
        if head:
            heads.append(head)
    return heads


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


def _scroll_block(qss: str) -> str:
    start = qss.index('/* Scroll bars */')
    end = qss.index('/* Toolbar */')
    return qss[start:end]


def _rest_of(qss: str) -> str:
    start = qss.index('/* Scroll bars */')
    end = qss.index('/* Toolbar */')
    return qss[:start] + qss[end:]


def _rest_expected(theme) -> str:
    t = theme
    return _UNCHANGED_REST_TEMPLATE.format(
        panels=t.panels, text=t.panel_text, secondary=t.panel_text_secondary,
        deep=t.gradient_bottom, line=t.grid_minor, press=t.grid_minor,
        hover=mix_hex(t.panels, t.grid_major, 0.40),
        disabled=mix_hex(t.panel_text_secondary, t.panels, 0.45),
        accent=t.accent,
    )


def _hex(color) -> str:
    return f'#{color.red():02X}{color.green():02X}{color.blue():02X}'


def _median_hex(image, rect) -> str:
    if hasattr(image, 'toImage'):
        image = image.toImage()
    dpr = float(image.devicePixelRatio() or 1.0)
    x0 = max(0, int(round(rect.x() * dpr)))
    y0 = max(0, int(round(rect.y() * dpr)))
    x1 = min(image.width(), int(round((rect.x() + rect.width()) * dpr)))
    y1 = min(image.height(), int(round((rect.y() + rect.height()) * dpr)))
    if x1 <= x0 or y1 <= y0:
        cx = min(max(int(round(rect.center().x() * dpr)), 0), image.width() - 1)
        cy = min(max(int(round(rect.center().y() * dpr)), 0), image.height() - 1)
        return _hex(image.pixelColor(cx, cy))
    reds, greens, blues = [], [], []
    for y in range(y0, y1):
        for x in range(x0, x1):
            pixel = image.pixelColor(x, y)
            reds.append(pixel.red())
            greens.append(pixel.green())
            blues.append(pixel.blue())
    return '#%02X%02X%02X' % (
        int(statistics.median(reds)),
        int(statistics.median(greens)),
        int(statistics.median(blues)),
    )


def _interior(rect, inset: int):
    from PyQt6.QtCore import QRect
    inner = rect.adjusted(inset, inset, -inset, -inset)
    if inner.width() >= 1 and inner.height() >= 1:
        return inner
    return QRect(rect.center().x(), rect.center().y(), 1, 1)


def _bar_subcontrols(bar):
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
    style = bar.style()
    groove = style.subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        opt,
        QStyle.SubControl.SC_ScrollBarGroove,
        bar,
    )
    slider = style.subControlRect(
        QStyle.ComplexControl.CC_ScrollBar,
        opt,
        QStyle.SubControl.SC_ScrollBarSlider,
        bar,
    )
    return groove, slider


def _track_sample_rect(groove, slider, *, vertical: bool):
    from PyQt6.QtCore import QRect
    if vertical:
        above = QRect(
            groove.x(), groove.y(),
            groove.width(), max(0, slider.y() - groove.y()),
        )
        below = QRect(
            groove.x(), slider.bottom() + 1,
            groove.width(), max(0, groove.bottom() - slider.bottom()),
        )
        region = above if above.height() >= below.height() else below
    else:
        left = QRect(
            groove.x(), groove.y(),
            max(0, slider.x() - groove.x()), groove.height(),
        )
        right = QRect(
            slider.right() + 1, groove.y(),
            max(0, groove.right() - slider.right()), groove.height(),
        )
        region = left if left.width() >= right.width() else right
    assert region.width() >= 2 and region.height() >= 2, (
        f'track sample too small: groove={groove} slider={slider} '
        f'region={region} vertical={vertical}'
    )
    return region


def _flush(widget) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    widget.update()
    if app is not None:
        app.processEvents()


def _sample_bar(bar, *, vertical: bool) -> tuple[str, str]:
    _flush(bar)
    image = bar.grab()
    assert not image.isNull()
    groove, slider = _bar_subcontrols(bar)
    assert slider.width() > 0 and slider.height() > 0, slider
    assert groove.width() > 0 and groove.height() > 0, groove
    thumb = _median_hex(image, _interior(slider, 2))
    track = _median_hex(image, _interior(_track_sample_rect(
        groove, slider, vertical=vertical,
    ), 1))
    return thumb, track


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


def _shot(widget, name: str) -> str:
    _flush(widget)
    path = f'{_SHOT_PREFIX}-{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull()
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 0
    return path


def _make_editor():
    try:
        from kenforma.ui.editor import KenformaEditor
    except ImportError:
        editor = QTextEdit()
        editor.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        editor.setPlainText(
            '\n'.join(('long editor line %02d ' % i) * 16 for i in range(40)))
        return editor
    editor = KenformaEditor()
    editor.setText(
        '\n'.join(('long editor line %02d ' % i) * 16 for i in range(40)))
    return editor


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


def test_disabled_literals_match_local_mix_hex_oracle():
    for pins in _PINNED.values():
        assert pins['disabled'] == _disabled_oracle(pins['thumb'], pins['track'])


def test_scrollbar_rule_heads_are_the_literal_list():
    qss = application_stylesheet(PALETTE_A)
    heads = [h for h in _qss_rule_heads(qss) if h.startswith('QScrollBar')]
    assert heads == _EXPECTED_SCROLL_HEADS


def test_scrollbar_colour_literals_on_each_head():
    for theme in (PALETTE_A, PALETTE_B):
        pins = _PINNED[theme.name]
        qss = application_stylesheet(theme)
        block = _scroll_block(qss)
        by_head = dict(_qss_rules(block))
        for head in _EXPECTED_SCROLL_HEADS:
            assert head in by_head, head
        for orientation in ('vertical', 'horizontal'):
            track_head = f'QScrollBar:{orientation}'
            handle_head = f'QScrollBar::handle:{orientation}'
            hover_head = f'QScrollBar::handle:{orientation}:hover'
            pressed_head = f'QScrollBar::handle:{orientation}:pressed'
            disabled_head = f'QScrollBar::handle:{orientation}:disabled'
            assert f'background-color: {pins["track"]}' in by_head[track_head]
            assert f'background-color: {pins["thumb"]}' in by_head[handle_head]
            assert f'background-color: {pins["hover"]}' in by_head[hover_head]
            assert f'background-color: {pins["pressed"]}' in by_head[pressed_head]
            assert f'background-color: {pins["disabled"]}' in by_head[disabled_head]


def test_non_scrollbar_stylesheet_rest_matches_pinned_main():
    for theme in (PALETTE_A, PALETTE_B):
        qss = application_stylesheet(theme)
        assert _rest_of(qss) == _rest_expected(theme)


@pytest.mark.xdist_group('app_chrome')
def test_rendered_thumb_track_both_orientations_both_palettes(
    qapp, _no_leak_app_chrome,
):
    app, created = _no_leak_app_chrome
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    widget = _forced_list()
    created.append(widget)
    vbar = widget.verticalScrollBar()
    hbar = widget.horizontalScrollBar()
    assert vbar.maximum() > 0
    assert hbar.maximum() > 0

    sampled = {}
    for theme in (PALETTE_A, PALETTE_B):
        set_current_theme(theme, settings=None)
        app.setStyleSheet(application_stylesheet(theme))
        _flush(widget)
        pins = _PINNED[theme.name]
        _shot(widget, f'{theme.name}-list')
        for axis, bar, vertical in (
            ('v', vbar, True),
            ('h', hbar, False),
        ):
            thumb, track = _sample_bar(bar, vertical=vertical)
            assert thumb.upper() == pins['thumb'].upper(), (
                f'{theme.name} {axis} thumb {thumb} != {pins["thumb"]}'
            )
            assert track.upper() == pins['track'].upper(), (
                f'{theme.name} {axis} track {track} != {pins["track"]}'
            )
            if axis == 'h':
                assert thumb.upper() != track.upper()
            ratio = contrast_ratio(thumb, track)
            assert ratio >= _CONTRAST_MIN, (
                f'{theme.name} {axis}: {thumb} on {track} is {ratio:.2f}:1'
            )
            assert round(ratio, 2) == pins['ratio'], (
                f'{theme.name} {axis} ratio {ratio:.4f} != {pins["ratio"]}'
            )
            sampled[(theme.name, axis)] = (thumb, track, ratio)
            _shot(bar, f'{theme.name}-{axis}')

    assert sampled[(PALETTE_A.name, 'h')][0] != sampled[(PALETTE_A.name, 'h')][1]
    assert sampled[(PALETTE_B.name, 'h')][0] != sampled[(PALETTE_B.name, 'h')][1]
    created.restore_theme()


@pytest.mark.xdist_group('app_chrome')
def test_theme_switch_a_b_a_restyles_bars(qapp, _no_leak_app_chrome):
    app, created = _no_leak_app_chrome
    app.setPalette(app.style().standardPalette())
    app.processEvents()
    widget = _forced_list()
    created.append(widget)
    vbar = widget.verticalScrollBar()
    hbar = widget.horizontalScrollBar()

    # Hop off A if needed so the first A goes through _repaint_application.
    if current_theme() is PALETTE_A:
        set_current_theme(PALETTE_B, settings=None)

    samples = []
    for theme in (PALETTE_A, PALETTE_B, PALETTE_A):
        set_current_theme(theme, settings=None)
        assert app.styleSheet() == application_stylesheet(theme)
        _flush(widget)
        pins = _PINNED[theme.name]
        pair = {}
        for axis, bar, vertical in (
            ('v', vbar, True),
            ('h', hbar, False),
        ):
            thumb, track = _sample_bar(bar, vertical=vertical)
            assert thumb.upper() == pins['thumb'].upper()
            assert track.upper() == pins['track'].upper()
            pair[axis] = (thumb, track)
        samples.append((theme.name, pair))

    assert samples[0][0] == PALETTE_A.name
    assert samples[1][0] == PALETTE_B.name
    assert samples[2][0] == PALETTE_A.name
    assert samples[0][1] == samples[2][1]
    assert samples[0][1] != samples[1][1]
    created.restore_theme()


@pytest.mark.xdist_group('app_chrome')
def test_screenshots_list_editor_and_measure_beside_list(
    qapp, _no_leak_app_chrome, qtbot,
):
    app, created = _no_leak_app_chrome
    app.setPalette(app.style().standardPalette())
    app.processEvents()

    from kenforma.ui.measure_tool import MeasureTool
    from tests.test_ui_product_bounds import _box, _flush as _mflush

    for theme in (PALETTE_A, PALETTE_B):
        set_current_theme(theme, settings=None)
        app.setStyleSheet(application_stylesheet(theme))

        listing = _forced_list()
        created.append(listing)
        _shot(listing, f'{theme.name}-list')

        editor = _make_editor()
        editor.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        editor.resize(220, 140)
        editor.show()
        created.append(editor)
        _flush(editor)
        _shot(editor, f'{theme.name}-editor')

        host = QWidget()
        host.resize(420, 180)
        listing_in_host = _forced_list(host)
        listing_in_host.setGeometry(248, 8, 164, 164)
        part = _box(20.0, 30.0, 40.0, ox=-12345.0, oy=-6789.0)
        tool = MeasureTool(units=part.units, parent=host)
        tool.setGeometry(8, 8, 232, 164)
        tool.show()
        assert tool.bind_part(part) is True
        qtbot.mouseClick(tool.part_button, Qt.MouseButton.LeftButton)
        host.show()
        created.extend([host, tool])
        _mflush(host)
        _shot(host, f'{theme.name}-measure-beside-list')
    created.restore_theme()
