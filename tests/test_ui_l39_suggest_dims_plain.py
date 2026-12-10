"""
tests/test_ui_l39_suggest_dims_plain.py
=======================================
The Suggest dimensions header and list-row tooltips show a typed
file or face name as typed.

The dock header (``SuggestDimensionsPanel._header``) interpolates
``_path.name``, and each list row's tooltip is ``block.text``. Both
were default AutoText, so a name such as ``Part<b>A1&.kendraw`` or
``DiametralDim("<b>A1&", 12.7)`` lost the ``<b>`` tag. The list rows
and the snippet pane already showed the marks literally. Offscreen.

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
T1     header left AutoText (= main)                   header as typed
T2     header RichText                                 header as typed
T3     list tooltip is raw block.text (= main)         tooltip as typed
E1     header setText(full) only, no elide             long name elides at 320
E2     elide without a tooltip                         long name tooltip is full
E5     no deferred re-elide on font change             live 13->26 re-elides
E6     whole-string ElideRight (= r0)                  count stays at 320
F4     prefix+suffix overflow uses ElideRight          count stays at 14 pt/26 px
F5     ElideMiddle of the whole name (= r1)            .kendraw stays at 13 px/320
F6     empty name folds the suffix into name           empty name skips ' ·  · '
Fu3    empty-state rest is middle-elided as a name     empty-state is right-elided
Fu4    a ~1 px name budget leaves ' ·  · '             no empty name gap
Et     drop only QTimer.singleShot in changeEvent      13->26 advance fits, exact text
U1     last resort ElideRight(full) (= #4170)          prefix never comes back
U2     empty name keeps the leading ' · ' (= #4170)    no leading separator
N2     stem shrinks to a bare '.kendraw' (= #4170)     >= 4 stem characters
H1     header keeps a Preferred width policy (= #4174) hint ignores header text
=====  ==============================================  ======================
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt                                # noqa: E402
from PyQt6.QtGui import (  # noqa: E402
    QFont, QFontDatabase, QFontInfo, QFontMetrics, QFontMetricsF,
    QTextDocument)
from PyQt6.QtWidgets import QApplication, QToolTip         # noqa: E402

from kenforma.ui.autodim_controller import (               # noqa: E402
    AutodimResult, SuggestionBlock,
)
from kenforma.ui.suggest_dimensions_panel import (         # noqa: E402
    SuggestDimensionsPanel, _display_header_tip, _elided_header_text,
    _header_tip_budget, _header_tip_text,
    _header_tip_markup,
)
from kenforma.ui.tooltip_text import plain_tooltip         # noqa: E402

NAME = 'Part<b>A1&.kendraw'
SNIPPET = 'DiametralDim("<b>A1&", 12.7)'


@contextmanager
def _app_chrome(qapp, px: int):
    """Force application chrome to ``px`` for one test, then restore."""
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    font = QFont(before)
    font.setPixelSize(px)
    qapp.setFont(font)
    qapp.processEvents()
    try:
        yield px
    finally:
        qapp.setFont(before)
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()


@contextmanager
def _official_chrome(qapp, spec: str):
    """PALETTE_A + application QSS at ``13px`` / ``14pt`` / ``26px``."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    theme = current_theme()
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    font = QFont(before)
    if spec.endswith('px'):
        font.setPixelSize(int(spec[:-2]))
    else:
        font.setPointSize(int(spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;', f'font-size: {spec};'))
    for _ in range(5):
        qapp.processEvents()
    try:
        yield spec
    finally:
        set_current_theme(theme, settings=None)
        qapp.setFont(before)
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _relaunch_at_dpi(dpi, nodeid):
    import subprocess
    import sys
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=repo, env=env, capture_output=True, text=True, timeout=180)
    assert proc.returncode == 0, (proc.stdout + proc.stderr)[-4000:]


def _one_suggestion() -> AutodimResult:
    block = SuggestionBlock(
        kind='diametral', text=SNIPPET,
        label='diametral · wall', insertable=True)
    return AutodimResult(ok=True, blocks=(block,), text=SNIPPET)


def _painted_label(label) -> str:
    """What a QLabel paints: AutoText is rich when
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


def _painted_tooltip(text: str) -> str:
    """What Qt paints for a tooltip string (AutoText)."""
    doc = QTextDocument()
    if Qt.mightBeRichText(text):
        doc.setHtml(text)
    else:
        doc.setPlainText(text)
    return doc.toPlainText()


def _path_header_tooltip(panel, path: Path, status: str) -> str:
    """The two-line header tooltip Qt would paint for ``path`` (UXC #4271).

    Line 1 is the header tokens; line 2 is the folder, middle-elided
    with ``QToolTip.font()`` to 90% of the screen minus tooltip margins.
    """
    tip = _header_tip_text(path, status)
    assert tip is not None
    return _display_header_tip(
        tip, QFontMetrics(QToolTip.font()),
        _header_tip_budget(panel._header))


def _tip_words(text: str) -> str:
    """``text`` with U+200B, U+00A0, U+2028 and all spacing removed:
    the words a packed tip paints, whichever rows they land on."""
    return ''.join(text.replace('\u200b', '').replace('\xa0', ' ').split())


def _path_header_markup(panel, tip: str) -> str:
    """The header's markup for ``tip``: bound, then wrapped (#4304 FU-1)."""
    header = panel._header
    return _header_tip_markup(
        tip, QFontMetricsF(QToolTip.font(), header),
        _header_tip_budget(header))


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp, tmp_path):
    p = SuggestDimensionsPanel()
    p.show()
    qapp.processEvents()
    try:
        yield p
    finally:
        p.close()
        p.deleteLater()
        qapp.processEvents()


def test_the_header_reads_a_typed_file_name_as_typed(panel, tmp_path, qapp):
    path = tmp_path / NAME
    path.write_text('# empty\n', encoding='utf-8')
    panel.set_kendraw_path(path)
    header = panel._header
    full = f'Suggest dimensions · {NAME} · not run yet'
    pad = header.width() - header.contentsRect().width()
    need = (QFontMetrics(header.font()).horizontalAdvance(full) + pad + 8)
    panel.resize(max(panel.width(), need), 600)
    qapp.processEvents()
    assert NAME in header.text()
    assert _painted_label(header) == header.text()


def test_a_list_row_tooltip_reads_as_typed(panel):
    block = SuggestionBlock(
        kind='diametral', text=SNIPPET,
        label='diametral · wall', insertable=True)
    panel._populate_list(AutodimResult(ok=True, blocks=(block,), text=SNIPPET))
    item = panel._list.item(0)
    assert item is not None
    tip = item.toolTip()
    assert tip == plain_tooltip(SNIPPET)
    assert _painted_tooltip(tip) == SNIPPET


def test_a_plain_header_is_unchanged(panel):
    assert panel._header.text() == (
        'Suggest dimensions · open a .kendraw drawing')
    assert _painted_label(panel._header) == panel._header.text()


def test_a_long_header_is_elided_at_320_and_the_tooltip_is_the_full_text(
        panel, tmp_path, qapp):
    """#4164 FU: at the 320 px default width the header elides with a
    full-text tooltip, instead of hard-clipping with no ellipsis."""
    path = tmp_path / ('N' * 120 + '.kendraw')
    path.write_text('# empty\n', encoding='utf-8')
    panel.set_kendraw_path(path)
    panel.resize(320, 600)
    qapp.processEvents()
    header = panel._header
    full = f'Suggest dimensions · {path.name} · not run yet'
    shown = header.text()
    width = header.contentsRect().width()
    advance = QFontMetrics(header.font()).horizontalAdvance(shown)
    if shown == full:
        assert advance <= width, (
            'header hard-clips the full text at 320 px '
            f'(advance {advance} > contents {width})')
        raise AssertionError('header kept the full text at 320 px with no elide')
    assert shown.endswith(' · not run yet')
    assert '…' in shown
    assert advance <= width
    tip = _path_header_tooltip(panel, path, 'not run yet')
    assert header.toolTip() == _path_header_markup(panel, tip)
    # Line 1 is bound, wrapped and packed to rows now (#4304 FU-1).
    painted = _painted_tooltip(header.toolTip())
    line1, folder = painted.rsplit('\n', 1)  # rows, then the folder
    assert _tip_words(line1) == _tip_words(tip.split('\n', 1)[0])
    assert folder == tip.split('\n', 1)[1]
    assert _painted_label(header) == shown


def test_a_long_header_fits_unelided_when_the_dock_is_wide(
        panel, tmp_path, qapp):
    path = tmp_path / ('N' * 120 + '.kendraw')
    path.write_text('# empty\n', encoding='utf-8')
    panel.set_kendraw_path(path)
    header = panel._header
    full = f'Suggest dimensions · {path.name} · not run yet'
    pad = header.width() - header.contentsRect().width()
    need = (QFontMetrics(header.font()).horizontalAdvance(full) + pad + 8)
    panel.resize(max(panel.width(), need), 600)
    qapp.processEvents()
    assert header.text() == full
    assert '…' not in header.text()
    # #4271 UXC FU: the tooltip names the folder even unelided.
    assert header.toolTip() == _path_header_markup(
        panel, _path_header_tooltip(panel, path, 'not run yet'))
    assert path.name in header.text()


def test_a_plain_header_at_320_is_not_elided(panel, qapp):
    with _app_chrome(qapp, 13):
        assert panel.fontInfo().pixelSize() == 13
        panel.resize(320, 600)
        qapp.processEvents()
        header = panel._header
        assert header.text() == (
            'Suggest dimensions · open a .kendraw drawing')
        assert header.toolTip() == ''
        assert _painted_label(header) == header.text()
        assert QFontMetrics(header.font()).horizontalAdvance(
            header.text()) <= header.contentsRect().width()


@pytest.mark.parametrize('filename', [
    'bracket.kendraw',
    'N' * 120 + '.kendraw',
])
def test_the_header_keeps_the_count_at_320(panel, tmp_path, qapp, filename):
    """F1: at 13 px / 320 '1 suggestion' stays whole; the prefix shows
    only with the whole name (L39 #257, one stem-first policy)."""
    with _app_chrome(qapp, 13):
        path = tmp_path / filename
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        panel._result = _one_suggestion()
        panel._update_header()
        panel.resize(320, 600)
        qapp.processEvents()
        header = panel._header
        shown = header.text()
        width = header.contentsRect().width()
        advance = QFontMetrics(header.font()).horizontalAdvance(shown)
        assert shown.endswith('1 suggestion')
        assert advance <= width
        full = f'Suggest dimensions · {path.name} · 1 suggestion'
        assert header.toolTip() == _path_header_markup(
            panel, _path_header_tooltip(panel, path, '1 suggestion'))
        if shown != full:
            assert not shown.startswith('Suggest dimensions'), shown


def test_a_live_font_change_re_elides_the_header(panel, tmp_path, qapp):
    """UI-2 / F2 / E5: 13 px -> 26 px recomputes the elide after polish."""
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    try:
        font_13 = QFont(before)
        font_13.setPixelSize(13)
        qapp.setFont(font_13)
        path = tmp_path / ('N' * 120 + '.kendraw')
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        panel.resize(320, 600)
        qapp.processEvents()
        header = panel._header
        shown_13 = header.text()
        font_26 = QFont(before)
        font_26.setPixelSize(26)
        qapp.setFont(font_26)
        qapp.processEvents()
        shown_26 = header.text()
        width = header.contentsRect().width()
        advance = QFontMetrics(header.font()).horizontalAdvance(shown_26)
        assert panel._chrome_px() == 26
        assert shown_26 != shown_13
        assert advance <= width
    finally:
        qapp.setFont(before)
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()


def test_a_header_that_just_fits_at_13_is_not_clipped_at_14pt(
        panel, tmp_path, qapp):
    """UI-1: a standalone just-fit name must re-elide after 13 px -> 14 pt."""
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    try:
        font_13 = QFont(before)
        font_13.setPixelSize(13)
        qapp.setFont(font_13)
        panel.resize(320, 600)
        qapp.processEvents()
        header = panel._header
        metrics = QFontMetrics(header.font())
        width = header.contentsRect().width()
        prefix = 'Suggest dimensions · '
        suffix = ' · not run yet'
        stem = 'N'
        name = stem + '.kendraw'
        while True:
            nxt = stem + 'N.kendraw'
            full = f'{prefix}{nxt}{suffix}'
            if metrics.horizontalAdvance(full) > width:
                break
            stem += 'N'
            name = nxt
        path = tmp_path / name
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        qapp.processEvents()
        full = f'{prefix}{name}{suffix}'
        assert header.text() == full
        font_14pt = QFont(before)
        font_14pt.setPixelSize(19)
        qapp.setFont(font_14pt)
        qapp.processEvents()
        shown = header.text()
        width = header.contentsRect().width()
        advance = QFontMetrics(header.font()).horizontalAdvance(shown)
        assert advance <= width
        if shown == full:
            raise AssertionError(
                'header kept the 13 px full text at 14 pt with no re-elide')
        assert shown.endswith('not run yet')
    finally:
        qapp.setFont(before)
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()



_SHEET_PX = re.compile(r'font-size:\s*(\d+)px')
_SHEET_FAMILY = re.compile(r"font-family:\s*'([^']+)'")


def _painted_metrics(panel):
    """Metrics of the font the header paints with, checked against its sheet.

    The label paints with ``header.font()``. #4247 FU-1/FU-2: that font
    could stay at the previous QSS size after a chrome change (the
    product's elide measured the new size), and a pin that measured
    the product's own ``_header_font_metrics`` could not see it. Settle,
    then require the painted font to be the size and family the
    header's own sheet names, and the product's elide metrics to equal
    it, before any width is compared.
    """
    header = panel._header
    header.ensurePolished()
    QApplication.processEvents()
    sheet = header.styleSheet()
    px = int(_SHEET_PX.search(sheet).group(1))
    font = header.font()
    assert font.pixelSize() == px, (
        f'header paints at {font.pixelSize()} px; its sheet says {px} px')
    family = _SHEET_FAMILY.search(sheet).group(1)
    if family in QFontDatabase.families():
        assert QFontInfo(font).family() == family, (
            f'header paints in {QFontInfo(font).family()!r}; its sheet '
            f'says {family!r}')
    painted = QFontMetrics(font)
    probe = header.text() or 'Suggest dimensions'
    assert (panel._header_font_metrics().horizontalAdvance(probe)
            == painted.horizontalAdvance(probe)), (
        'the header elide measures a different font than it paints')
    return painted


def _painted_advance(panel, shown):
    """Advance of ``shown`` in the font the header paints with."""
    return _painted_metrics(panel).horizontalAdvance(shown)


def _load_result(panel, tmp_path, filename, qapp, width=320):
    path = tmp_path / filename
    path.write_text('# empty\n', encoding='utf-8')
    if width < 320:
        panel.setMinimumWidth(0)
    panel.set_kendraw_path(path)
    panel._result = _one_suggestion()
    panel._update_header()
    panel.resize(width, 600)
    qapp.processEvents()
    return path


@pytest.mark.parametrize('spec,width', [
    ('14pt', 320),
    ('26px', 320),
    ('14pt', 200),
    ('26px', 200),
])
def test_the_header_keeps_the_count_when_the_prefix_does_not_fit(
        panel, tmp_path, qapp, spec, width):
    """F4: drop the prefix first; '· 1 suggestion' stays whole at 14 pt and 26 px."""
    with _official_chrome(qapp, spec):
        _load_result(panel, tmp_path, 'bracket.kendraw', qapp, width)
        header = panel._header
        shown = header.text()
        width_px = header.contentsRect().width()
        advance = _painted_advance(panel, shown)
        assert shown.endswith('1 suggestion'), (
            f'at {spec} / {width} px the count was dropped: {shown!r}')
        assert advance <= width_px, (
            f'at {spec} / {width} px the header hard-clips '
            f'(advance {advance} > contents {width_px})')


@pytest.mark.parametrize('dpi', (96, 120, 144))
def test_the_header_keeps_the_count_at_14pt_320_at_dpi(
        panel, tmp_path, qapp, request, dpi):
    """F4 also at DPI 96/120/144 (14 pt scales with DPI)."""
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    with _official_chrome(qapp, '14pt'):
        _load_result(panel, tmp_path, 'bracket.kendraw', qapp, 320)
        shown = panel._header.text()
        width = panel._header.contentsRect().width()
        advance = _painted_advance(panel, shown)
        assert shown.endswith('1 suggestion'), (
            f'at 14 pt / 320 / DPI {dpi} the count was dropped: {shown!r}')
        assert advance <= width


@pytest.mark.parametrize('filename', [
    'bracket.kendraw',
    'N' * 120 + '.kendraw',
])
def test_the_header_cuts_the_stem_first_at_320(
        panel, tmp_path, qapp, filename):
    """L39 #257 (replaces F5's middle elide, #4258 UXC F1): at 13 px /
    320 the stem is cut from the right and '.kendraw' shows only with
    the whole stem, never as 'N…N.kendraw'."""
    with _official_chrome(qapp, '13px'):
        _load_result(panel, tmp_path, filename, qapp, 320)
        shown = panel._header.text()
        stem = filename[:-len('.kendraw')]
        assert shown.endswith('1 suggestion')
        if '.kendraw' in shown:
            assert stem + '.kendraw' in shown, (
                f'at 13 px / 320 .kendraw kept with a cut stem: {shown!r}')
        else:
            assert shown.startswith(stem[:6]), shown
        assert _painted_advance(panel, shown) <= (
            panel._header.contentsRect().width())


def test_an_empty_name_skips_the_empty_segment(panel, qapp):
    """F6: an empty file name does not fold the count into the name."""
    for spec in ('13px', '14pt', '26px'):
        with _official_chrome(qapp, spec):
            panel._path = Path('')
            panel._result = _one_suggestion()
            panel._update_header()
            panel.resize(320, 600)
            qapp.processEvents()
            shown = panel._header.text()
            assert ' ·  · ' not in shown, (
                f'at {spec} / 320 an empty name left a gap: {shown!r}')
            assert shown.endswith('1 suggestion'), (
                f'at {spec} / 320 the count was eaten as a name: {shown!r}')
            assert '1 …' not in shown and '…n' != shown[-2:]


@pytest.mark.parametrize('spec', ('14pt', '26px'))
def test_the_empty_state_is_not_middle_elided(panel, qapp, spec):
    """UI FU: the empty-state sentence is right-elided, not middle-elided."""
    with _official_chrome(qapp, spec):
        panel.resize(320, 600)
        qapp.processEvents()
        header = panel._header
        full = 'Suggest dimensions · open a .kendraw drawing'
        assert panel._header_full == full
        shown = header.text()
        width = header.contentsRect().width()
        metrics = panel._header_font_metrics()
        expected = metrics.elidedText(
            full, Qt.TextElideMode.ElideRight, width)
        assert shown == expected, (
            f'at {spec} / 320 empty-state was {shown!r}, '
            f'expected a right-elide {expected!r}')
        assert 'open a…' not in shown
        assert '…awing' not in shown and 'o…g' not in shown
        assert metrics.horizontalAdvance(shown) <= width


def test_a_tight_name_budget_does_not_leave_an_empty_gap(
        panel, tmp_path, qapp):
    """UI FU: a ~1 px name budget must not show ' ·  · ' with no ellipsis."""
    with _official_chrome(qapp, '13px'):
        panel.setMinimumWidth(0)
        path = tmp_path / ('N' * 120 + '.kendraw')
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        panel._header_full = (
            f'Suggest dimensions · {path.name} · 9 suggestions')
        panel.resize(240, 600)
        panel._apply_header_elide()
        qapp.processEvents()
        shown = panel._header.text()
        assert ' ·  · ' not in shown, (
            f'a tight name budget left an empty gap: {shown!r}')
        width = panel._header.contentsRect().width()
        advance = _painted_advance(panel, shown)
        assert advance <= width


def test_a_deferred_elide_after_polish_fits_the_contents_width(
        panel, tmp_path, qapp):
    """UI FU: QTimer.singleShot(0) after FontChange is required under QSS polish.

    An in-place 13 px -> 26 px change under the application sheet leaves
    a stale header.font() / contentsRect until the deferred pass. A
    singleShot-only mutant overflows the contents width (advance 312 >
    304 on box fonts).
    """
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    theme = current_theme()
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()

    def apply(spec: str) -> None:
        set_current_theme(PALETTE_A, settings=None)
        sheet = application_stylesheet(PALETTE_A)
        font = QFont(before)
        if spec.endswith('px'):
            font.setPixelSize(int(spec[:-2]))
        else:
            font.setPointSize(int(spec[:-2]))
        qapp.setFont(font)
        qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                         f'font-size: {spec};'))
        for _ in range(8):
            qapp.processEvents()

    try:
        apply('13px')
        path = tmp_path / ('N' * 120 + '.kendraw')
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        panel._result = _one_suggestion()
        panel._update_header()
        panel.resize(320, 600)
        qapp.processEvents()
        shown_13 = panel._header.text()
        apply('26px')
        shown = panel._header.text()
        width = panel._header.contentsRect().width()
        advance = QFontMetrics(panel._header.font()).horizontalAdvance(shown)
        assert shown != shown_13
        assert advance <= width, (
            'after 13 px -> 26 px the deferred elide was skipped '
            f'(advance {advance} > contents {width}, shown {shown!r})')
        # #4170 UI3: font-independent. The shown text is exactly the
        # elide for the polished font and the final contents width.
        expected = _elided_header_text(
            panel._header_full, panel._header_font_metrics(), width)
        assert shown == expected, (
            f'after 13 px -> 26 px the header is stale: {shown!r}, '
            f'expected {expected!r} for contents {width}')
    finally:
        set_current_theme(theme, settings=None)
        qapp.setFont(before)
        qapp.setStyleSheet(before_sheet)
        qapp.processEvents()


def _walk_widths(panel, qapp):
    """Standalone widths from the 320 product floor down to 60 px."""
    panel.setMinimumWidth(0)
    for width in range(320, 59, -10):
        panel.resize(width, 600)
        qapp.processEvents()
        yield width


@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_a_dropped_prefix_never_comes_back(panel, tmp_path, qapp, spec):
    """#4170 UI1: the last resort right-elides name + summary, not the
    full string, so 'Suggest dimensions' does not reappear once dropped."""
    with _official_chrome(qapp, spec):
        _load_result(panel, tmp_path, 'N' * 120 + '.kendraw', qapp, 320)
        dropped = False
        for width in _walk_widths(panel, qapp):
            shown = panel._header.text()
            if not shown.startswith('Suggest dimensions'):
                dropped = True
            elif dropped:
                pytest.fail(f'at {spec} / {width} px the prefix came back: '
                            f'{shown!r}')
            assert not shown.startswith('Sugg') or not dropped, shown
        assert dropped, f'at {spec} the walk never dropped the prefix'


@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_an_empty_name_never_leads_with_a_separator(panel, qapp, spec):
    """#4170 UI2 / UXC N1: with the prefix dropped and an empty name the
    header is '1 suggestion', not ' · 1 suggestion'."""
    with _official_chrome(qapp, spec):
        panel._path = Path('')
        panel._result = _one_suggestion()
        panel._update_header()
        seen = []
        for width in _walk_widths(panel, qapp):
            shown = panel._header.text()
            seen.append(shown)
            assert not shown.startswith(' ') and not shown.startswith('·'), (
                f'at {spec} / {width} px the header leads with a '
                f'separator: {shown!r}')
        assert any(s == '1 suggestion' for s in seen), seen


@pytest.mark.parametrize('spec', ('14pt', '26px'))
def test_the_stem_is_not_shrunk_to_a_bare_extension(
        panel, tmp_path, qapp, spec):
    """#4170 UXC N2: with the prefix dropped and the count kept, a name
    budget below the ~6-character floor keeps the stem (``brac…``),
    not a 1-2 character stem plus ``.kendraw`` (box 26 px / 320 showed
    ``….kendraw · 1 suggestion``). The width is computed from the
    header's own metrics, so the pin bites on any font."""
    with _official_chrome(qapp, spec):
        _load_result(panel, tmp_path, 'bracket.kendraw', qapp, 320)
        header = panel._header
        offset = panel.width() - header.contentsRect().width()
        metrics = panel._header_font_metrics()
        suffix = ' · 1 suggestion'
        # Below the floor ('M' * 6 + '.kendraw') on any font, and only
        # one or two stem characters wide once '.kendraw' is reserved.
        budget = metrics.horizontalAdvance('bracket.')
        target = budget + metrics.horizontalAdvance(suffix)
        panel.setMinimumWidth(0)
        panel.resize(target + offset, 600)
        qapp.processEvents()
        assert header.contentsRect().width() == target
        shown = header.text()
        assert shown.endswith(suffix), shown
        assert not shown.startswith('Suggest dimensions'), shown
        stem = shown[:-len(suffix)].split('.kendraw')[0]
        stem_chars = sum(1 for c in stem if c in 'bracket')
        assert stem_chars >= 4, (
            f'at {spec} below the floor the stem was dropped: {shown!r}')
        assert metrics.horizontalAdvance(shown) <= target


def _parts_present(shown: str, stem: str) -> dict:
    return {
        'prefix': shown.startswith('Suggest dimensions'),
        'kendraw': '.kendraw' in shown,
        'name': stem[:1] in shown,
        'count': shown.endswith('1 suggestion'),
    }


@pytest.mark.parametrize('filename', ['N' * 120 + '.kendraw', 'bracket.kendraw'])
@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_the_drop_order_is_monotone_on_a_narrowing_sweep(
        panel, tmp_path, qapp, spec, filename):
    """#4172 UI FU-1: walking 320 -> 40 px in 2 px steps, a part that is
    gone (prefix, .kendraw, the whole name, count) never comes back
    narrower; e.g. 'N…N.kendraw' must not reappear after '1 suggestion'.
    (An elided name may grow back when the prefix drops: it is not gone.)"""
    with _official_chrome(qapp, spec):
        _load_result(panel, tmp_path, filename, qapp, 320)
        panel.setMinimumWidth(0)
        stem = filename[:-len('.kendraw')]
        gone = set()
        trail = []
        for width in range(320, 39, -2):
            panel.resize(width, 600)
            qapp.processEvents()
            shown = panel._header.text()
            trail.append((panel._header.contentsRect().width(), shown))
            present = _parts_present(shown, stem)
            back = sorted(k for k in gone if present[k])
            assert not back, (
                f'at {spec} / {width} px {back} came back after being '
                f'dropped: {shown!r}; walk {trail[-6:]!r}')
            gone |= {k for k, v in present.items() if not v}


@pytest.mark.parametrize('filename', ['N' * 120 + '.kendraw', 'bracket.kendraw'])
@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_a_regrow_to_320_matches_a_fresh_open(
        panel, tmp_path, qapp, spec, filename):
    """Lead 00:12: shrink to 60 px, re-grow to 320: text, tooltip and
    advance equal a fresh open at 320 (no latch keeps the prefix off)."""
    with _official_chrome(qapp, spec):
        _load_result(panel, tmp_path, filename, qapp, 320)
        header = panel._header
        metrics = QFontMetrics(header.font())
        fresh = (header.text(), header.toolTip(),
                 header.contentsRect().width(),
                 metrics.horizontalAdvance(header.text()))
        panel.setMinimumWidth(0)
        for width in list(range(318, 59, -6)) + list(range(66, 321, 6)) + [320]:
            panel.resize(width, 600)
            qapp.processEvents()
        again = (header.text(), header.toolTip(),
                 header.contentsRect().width(),
                 QFontMetrics(header.font()).horizontalAdvance(header.text()))
        assert again == fresh, (
            f'at {spec} a shrink + re-grow to 320 differs from a fresh '
            f'open: {again!r} vs {fresh!r}')


def test_the_header_is_a_function_of_the_width_alone(panel, tmp_path, qapp):
    """#4172 UXC N3, stateless: a 1 px contents sweep down and back up
    across the prefix threshold shows exactly the fresh text for each
    width, so the prefix toggles once each way and only at the
    threshold (the flicker the review saw follows the dock's own
    contents-width wobble, not header state)."""
    with _official_chrome(qapp, '13px'):
        _load_result(panel, tmp_path, 'N' * 40 + '.kendraw', qapp, 320)
        panel.setMinimumWidth(0)
        header = panel._header
        offset = panel.width() - header.contentsRect().width()
        metrics = panel._header_font_metrics()
        # L39 #257: the prefix shows only with the whole name.
        threshold = metrics.horizontalAdvance(
            'Suggest dimensions · ' + 'N' * 40 + '.kendraw · 1 suggestion')
        sweep = list(range(threshold + 8, threshold - 9, -1))
        sweep += sweep[::-1]
        prefixed = []
        for contents in sweep:
            panel.resize(contents + offset, 600)
            qapp.processEvents()
            assert header.contentsRect().width() == contents
            expected = _elided_header_text(
                panel._header_full, metrics, contents)
            assert header.text() == expected, (contents, header.text())
            prefixed.append(header.text().startswith('Suggest dimensions'))
        assert prefixed == [c >= threshold for c in sweep]


def test_a_font_down_after_a_drop_restores_the_fresh_header(
        panel, tmp_path, qapp):
    """#4172 UXC: 13 px -> 26 px (prefix dropped) -> 13 px gives exactly
    the fresh 13 px header and tooltip back."""
    with _official_chrome(qapp, '13px'):
        # A name short enough for the prefix at 13 px (L39 #257: the
        # prefix shows only with the whole name).
        _load_result(panel, tmp_path, 'b.kendraw', qapp, 320)
        assert panel._header.text().startswith('Suggest dimensions')
        first = (panel._header.text(), panel._header.toolTip())
    with _official_chrome(qapp, '26px'):
        qapp.processEvents()
        assert not panel._header.text().startswith('Suggest dimensions')
    with _official_chrome(qapp, '13px'):
        for _ in range(3):
            qapp.processEvents()
        assert (panel._header.text(), panel._header.toolTip()) == first


def test_an_empty_name_full_text_has_no_double_separator(panel, qapp):
    """#4172 UI FU-2: the empty-name full text (and so the tooltip) is
    'Suggest dimensions · 1 suggestion', not '…dimensions ·  · 1 …'."""
    with _official_chrome(qapp, '26px'):
        panel._path = Path('')
        panel._result = _one_suggestion()
        panel._update_header()
        panel.resize(320, 600)
        qapp.processEvents()
        assert panel._header_full == 'Suggest dimensions · 1 suggestion'
        tip = _painted_tooltip(panel._header.toolTip())
        assert '·  ·' not in tip and '· ·' not in tip, tip
    with _official_chrome(qapp, '13px'):
        panel._apply_header_elide()
        qapp.processEvents()
        assert panel._header.text() == 'Suggest dimensions · 1 suggestion'
        assert panel._header.toolTip() == ''


def _hint_widths(panel):
    return (panel.sizeHint().width(), panel.minimumSizeHint().width())


@pytest.mark.parametrize('spec', ('13px', '14pt', '26px'))
def test_the_size_hint_does_not_follow_the_header_text(
        panel, tmp_path, qapp, spec):
    """#4174 UXC NIT: the header elides to the width it is given, so its
    text must not drive the panel's sizeHint / minimumSizeHint (an
    unheld dock would resize as the header changes). Across header
    states and widths 320 -> 700 the hint equals the hint with an empty
    header and is the same for every header state at a width. (Across
    widths it may still step where the button rows reflow; that is not
    the header.)"""
    names = ['bracket.kendraw', 'N' * 40 + '.kendraw', 'N' * 120 + '.kendraw']
    with _official_chrome(qapp, spec):
        for width in range(320, 701, 20):
            seen = set()
            for name in [None] + names:
                for result in (None, _one_suggestion()):
                    if name is None:
                        panel.set_kendraw_path(None)
                    else:
                        path = tmp_path / name
                        path.write_text('# empty\n', encoding='utf-8')
                        panel.set_kendraw_path(path)
                        panel._result = result
                        panel._update_header()
                    panel.resize(width, 600)
                    qapp.processEvents()
                    shown = panel._header.text()
                    hint = _hint_widths(panel)
                    panel._header.setText('')
                    bare = _hint_widths(panel)
                    panel._header.setText(shown)
                    assert hint == bare, (
                        f'at {spec} / {width} px the hint follows the '
                        f'header text {shown!r}: {hint} vs {bare} bare')
                    seen.add(hint)
            assert len(seen) == 1, (spec, width, sorted(seen))
