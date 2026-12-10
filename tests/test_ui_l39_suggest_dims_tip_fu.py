"""l39_288: Suggest dimensions header tooltip FUs from #4299 (UXC/UI/QA2).

On main 9decae66 a long spaceless file name made the tip up to 1975 px
wide (off screen at every DPI), a folder-less tip could split
'1 suggestion', and a wrapped line could start with '·'. The fix:
U+200B inside any space-free line-1 run wider than the folder budget,
U+00A0 before each ' · ' dot, and the count join on the last (status)
segment only, for tips with and without a folder.

Mutants this file kills:
M1  no U+200B wrap                         spaceless tip off screen
M2  dot binds right (' ·\xa0')             a line starts with '·'
M3  folder-less tip skips the bind         '1 suggestion' splits
M4  width<=0 branch -> plain_tooltip       pre-layout markup pin
M5  count join on whole line 1             name keeps its plain space
M7  budget 0.9 -> 1.0 of available width   literal budget pin

l39_291 (#4303 UI MEDIUM + UI/UXC LOW): a folder-less (name-only or
untitled) tip is packed to the budget in a ``white-space:pre``
paragraph instead of QLabel's ~123-254 px golden-ratio width, which
split 'Suggest' / 'dimensions ·' over four lines.
W3  folder-less tip skips the wrap         name-only N*80 tip off screen
P1  folder-less ignores the budget         untitled markup literal pin
P2  pack never breaks a row                literal rows / off screen
P3  pack breaks at U+00A0 too              'Suggest dimensions' splits
P4  pack keeps an empty first row          literal rows pin
UXC 17:04 conditions: 'Suggest dimensions' bound in a packed tip (B1),
'.kendraw' kept whole by breaking before the final '.ext' first (E1,
E2), and a packed row is never soft-wrapped by Qt (rendered rows ==
packed rows).
#4304 r1: wrap the already-bound folder-less line (W4) so a name that
fits unbound cannot paint a row wider than 0.9*avail once '\\xa0·' is
attached (DejaVu Sans 26 px N*30 was 731 px on an 800 px screen).

l39_294 (#4304 FUs): the with-folder line 1 is bound, then wrapped, in
``_header_tip_markup`` too (UXC FU-1: with-folder N*30 was 731 px on a
720 budget; DejaVu Math N*80 at 26/144/533 was 511 on 479), and the
redundant pre-bind line-1 wrap in ``_display_header_tip`` is gone (W3).
F1  with-folder skips the post-bind wrap    with-folder 0.9*avail pins
F2  with-folder wraps before the bind       literal with-folder markup
F3  with-folder line 1 not packed           literal markup; DejaVu Math
                                            N*80 at 26/144/533 > 479
T1  pack measures int QFontMetrics          QFontMetricsF type pin
T2  pack measures the application font      distinct tooltip font pin
T3  QFontMetricsF(app font, header)         distinct tooltip font pin
The live width pin forces the budget to an 800 px screen so it bites at
every QT_FONT_DPI (UXC FU-3).
"""
from __future__ import annotations

import html
from pathlib import Path

import pytest

pytest.importorskip('PyQt6')

from PyQt6.QtGui import (  # noqa: E402
    QFont, QFontDatabase, QFontMetricsF, QTextDocument)
from PyQt6.QtWidgets import QToolTip  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _break_wide_token, _header_tip_budget, _header_tip_markup,
    _pack_tip_line,
    _tooltip_h_margins, _wrap_wide_tokens,
)
from kenforma.ui.tooltip_text import plain_tooltip  # noqa: E402
import kenforma.ui.suggest_dimensions_panel as sdp  # noqa: E402
from tests.test_ui_l39_suggest_dims_path_tooltip import (  # noqa: E402
    _deep_rel, _tiplabel,
)
from tests.test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _load_result, _official_chrome, _one_suggestion, _painted_tooltip,
    panel, qapp,
)

SPECS = ('13px', '14pt', '26px')
_SCREEN = 800  # hardware-class availableGeometry width (#4304 FU-3)


def _visual_lines(tip, markup):
    """Line texts of ``markup`` laid out at the tip label's text width."""
    doc = QTextDocument()
    doc.setDefaultFont(tip.font())
    doc.setDocumentMargin(0)
    doc.setHtml(markup)
    doc.setTextWidth(tip.contentsRect().width() - 2 * tip.margin())
    doc.size()
    out = []
    block = doc.begin()
    while block.isValid():
        lay, text = block.layout(), block.text()
        for i in range(lay.lineCount()):
            line = lay.lineAt(i)
            out.append(text[line.textStart():line.textStart()
                            + line.textLength()])
        block = block.next()
    return out


def _shown_tip(panel, qapp):
    """(frame, avail, visual lines, painted) for the header tip at (40, 80)."""
    header = panel._header
    panel.move(40, 80)
    panel.show()
    qapp.processEvents()
    QToolTip.showText(header.mapToGlobal(header.rect().center()),
                      header.toolTip(), header)
    for _ in range(12):
        qapp.processEvents()
    tip = _tiplabel()
    assert tip is not None
    screen = header.screen() or qapp.primaryScreen()
    out = (tip.frameGeometry(), screen.availableGeometry(),
           _visual_lines(tip, header.toolTip()),
           _painted_tooltip(header.toolTip()))
    QToolTip.hideText()
    qapp.processEvents()
    return out


def _load(panel, tmp_path, qapp, name, depth):
    rel = _deep_rel(depth) / name
    (tmp_path / rel).parent.mkdir(parents=True)
    return _load_result(panel, tmp_path, str(rel), qapp, 320)


def _load_untitled(panel, qapp, name='untitled.kendraw'):
    """A folder-less tip: untitled, or a name-only path (no folder)."""
    panel.set_kendraw_path(Path(name))
    panel._result = _one_suggestion()
    panel._update_header()
    panel.resize(320, 600)
    qapp.processEvents()


def _flat(painted):
    """Painted text with soft (U+200B) and l39_291 row breaks removed."""
    return painted.translate({0x200b: None, 0x2028: None, 0x0a: None})


class TestSpacelessNameStaysOnScreen:
    @pytest.mark.parametrize('where', ('folder', 'name_only'))
    @pytest.mark.parametrize('n', (60, 80))
    @pytest.mark.parametrize('spec', SPECS)
    def test_the_tip_is_inside_the_screen_and_shows_the_whole_name(
            self, panel, tmp_path, qapp, spec, n, where):
        name = 'N' * n + '.kendraw'
        with _official_chrome(qapp, spec):
            if where == 'folder':
                _load(panel, tmp_path, qapp, name, 3)
            else:
                _load_untitled(panel, qapp, name)
                assert '\n' not in panel._header_tip
            frame, avail, lines, painted = _shown_tip(panel, qapp)
        assert avail.contains(frame), (frame.getRect(), avail.getRect())
        # #4304 UXC FU-1: with-folder N*80 was 511 > 479 at 26/144/533.
        assert frame.width() <= int(0.9 * avail.width()), (
            where, frame.getRect(), avail.getRect())
        assert name in _flat(painted)
        # UXC 17:04 (3): the break before '.kendraw' comes first.
        assert any('.kendraw' in _flat(l) for l in lines), lines

    def test_only_runs_wider_than_the_budget_get_u200b(self):
        class _M:
            @staticmethod
            def horizontalAdvance(s):
                return 10 * len(s)
        assert _wrap_wide_tokens('ab cdef', _M, 30) == 'ab c\u200bd\u200be\u200bf'
        assert _wrap_wide_tokens('ab cdef', _M, 40) == 'ab cdef'
        assert _wrap_wide_tokens('ab cdef', _M, 0) == 'ab cdef'


class TestNoLineStartsWithTheSeparator:
    @pytest.mark.parametrize('case', ('deep_b', 'n60', 'untitled'))
    @pytest.mark.parametrize('spec', SPECS)
    def test_no_painted_line_starts_with_a_dot(
            self, panel, tmp_path, qapp, spec, case):
        with _official_chrome(qapp, spec):
            if case == 'untitled':
                _load_untitled(panel, qapp)
            else:
                name = 'b.kendraw' if case == 'deep_b' else 'N' * 60 + '.kendraw'
                _load(panel, tmp_path, qapp, name, 24 if case == 'deep_b' else 3)
            _, _, lines, _ = _shown_tip(panel, qapp)
        assert lines
        assert not any(l.lstrip(' \xa0\u200b').startswith('·') for l in lines), lines
        assert not any(l.rstrip().endswith('1') for l in lines), lines

    def test_the_dot_is_bound_to_its_left_neighbour(self):
        markup = _header_tip_markup(
            'Suggest dimensions · b.kendraw · 1 suggestion\n/tmp/foo')
        assert 'Suggest dimensions\xa0· b.kendraw\xa0· 1\xa0suggestion' in markup
        assert ' · ' not in markup
        assert '·\xa0' not in markup


class TestFolderlessTipIsBoundToo:
    def test_untitled_markup_is_literal(self, panel, qapp):
        with _official_chrome(qapp, '13px'):
            _load_untitled(panel, qapp)
            assert panel._header.toolTip() == (
                '<qt><p style="margin-top:0px;margin-bottom:0px;'
                'white-space:pre">Suggest\xa0dimensions\xa0· '
                'untitled.kendraw\xa0· 1\xa0suggestion</p></qt>')

    def test_count_join_only_touches_the_status_segment(self):
        markup = _header_tip_markup(
            'Suggest dimensions · 3 suggestions.kendraw · 1 suggestion\n/tmp/x')
        assert '3 suggestions.kendraw' in markup
        assert '1\xa0suggestion' in markup
        plain = _header_tip_markup(
            'Suggest dimensions · 3 suggestions.kendraw · 2 suggestions')
        assert '3 suggestions.kendraw\xa0· 2\xa0suggestions' in plain


class TestBudgetAndPreLayoutPins:
    def test_the_budget_is_nine_tenths_of_the_available_width(
            self, panel, qapp):
        header = panel._header
        screen = header.screen() or qapp.primaryScreen()
        avail = screen.availableGeometry().width()
        assert avail > 0
        assert _header_tip_budget(header) == (
            int(0.9 * avail) - _tooltip_h_margins(header))
        assert _header_tip_budget(header) < avail - _tooltip_h_margins(header)

    def test_a_zero_width_header_still_gets_the_markup_tip(
            self, panel, tmp_path, qapp):
        with _official_chrome(qapp, '13px'):
            _load(panel, tmp_path, qapp, 'b.kendraw', 24)
            header = panel._header
            header.setFixedWidth(0)
            qapp.processEvents()
            panel._apply_header_elide()
            assert header.contentsRect().width() <= 0
            tip = header.toolTip()
        assert 'white-space:pre' in tip
        assert '1\xa0suggestion' in tip
        assert tip.startswith('<qt><p style=')
        assert 'Suggest\xa0dimensions\xa0· b.kendraw\xa0· ' in tip


class _M10:
    """10 px per character; U+200B has no width."""
    @staticmethod
    def horizontalAdvance(s):
        return 10 * len(s.replace('\u200b', ''))


class TestFolderlessTipIsPackedToTheBudget:
    """l39_291: name-only / untitled tips use the budget, not 123-254 px."""

    def test_pack_rows_are_literal(self):
        line = 'Suggest dimensions\xa0· ab\xa0· 1\xa0suggestion'
        assert _pack_tip_line(line, _M10, 1000) == [line]
        assert _pack_tip_line(line, _M10, 250) == [
            'Suggest dimensions\xa0· ab\xa0·', '1\xa0suggestion']
        assert _pack_tip_line(line, _M10, 240) == [
            'Suggest dimensions\xa0·', 'ab\xa0· 1\xa0suggestion']
        assert _pack_tip_line(line, _M10, 50) == [
            'Suggest', 'dimensions\xa0·', 'ab\xa0·', '1\xa0suggestion']
        assert _pack_tip_line('a\u200bb\u200bc d', _M10, 20) == [
            'ab', 'c', 'd']
        assert _pack_tip_line('', _M10, 20) == ['']

    def test_no_budget_keeps_the_plain_tooltip(self):
        tip = 'Suggest dimensions · untitled.kendraw · 1 suggestion'
        bound = ('Suggest dimensions\xa0· untitled.kendraw'
                 '\xa0· 1\xa0suggestion')
        assert _header_tip_markup(tip) == plain_tooltip(bound)
        assert _header_tip_markup(tip, _M10, 0) == plain_tooltip(bound)
        assert _header_tip_markup(tip, None, 400) == plain_tooltip(bound)
        assert _header_tip_markup(tip, _M10, 400) == (
            '<qt><p style="margin-top:0px;margin-bottom:0px;'
            'white-space:pre">Suggest\xa0dimensions\xa0· untitled.kendraw'
            '\xa0·<br>1\xa0suggestion</p></qt>')

    @pytest.mark.parametrize(
        'name', ('untitled.kendraw', 'N' * 30 + '.kendraw'))
    @pytest.mark.parametrize('spec', SPECS)
    def test_suggest_dimensions_stays_on_one_row_on_screen(
            self, panel, qapp, spec, name):
        with _official_chrome(qapp, spec):
            _load_untitled(panel, qapp, name)
            frame, avail, lines, painted = _shown_tip(panel, qapp)
        assert avail.contains(frame), (frame.getRect(), avail.getRect())
        assert frame.width() <= int(0.9 * avail.width()), frame.getRect()
        assert lines[0].startswith('Suggest\xa0dimensions\xa0·'), lines
        assert name in _flat(painted)

    def test_untitled_is_one_row_at_13px(self, panel, qapp):
        with _official_chrome(qapp, '13px'):
            _load_untitled(panel, qapp)
            _, _, lines, _ = _shown_tip(panel, qapp)
        assert len(lines) == 1, lines

    def test_the_break_before_the_extension_comes_first(self):
        assert _break_wide_token('abc.kendraw', _M10, 50) == (
            'abc\u200b.kendraw')
        assert _break_wide_token('abc.kendraw', _M10, 20) == (
            'a\u200bb\u200bc\u200b.kendraw')
        assert _break_wide_token('a.b.kendraw', _M10, 50) == (
            'a.b\u200b.kendraw')
        assert _break_wide_token('abcdef', _M10, 20) == (
            'a\u200bb\u200bc\u200bd\u200be\u200bf')
        assert _break_wide_token('.kendraw', _M10, 20) == (
            '\u200b'.join('.kendraw'))
        assert _wrap_wide_tokens('x abc.kendraw', _M10, 50) == (
            'x abc\u200b.kendraw')
        # Bound separator is attached before wrap (#4304 r1).
        assert _break_wide_token('abc.kendraw\xa0·', _M10, 50) == (
            'abc\u200b.kendraw\xa0·')
        name_tok = 'N' * 20 + '.kendraw\xa0·'
        line = 'Suggest\xa0dimensions\xa0· ' + name_tok
        assert _M10.horizontalAdvance(
            'Suggest\xa0dimensions\xa0·') == 200
        assert _M10.horizontalAdvance(name_tok) == 300
        assert _wrap_wide_tokens(line, _M10, 250) == (
            'Suggest\xa0dimensions\xa0· '
            + 'N' * 20 + '\u200b.kendraw\xa0·')
        tip = ('Suggest dimensions · '
               + 'N' * 20 + '.kendraw · 1 suggestion')
        assert _header_tip_markup(tip, _M10, 250) == (
            '<qt><p style="margin-top:0px;margin-bottom:0px;'
            'white-space:pre">Suggest\xa0dimensions\xa0·<br>'
            + 'N' * 20 + '<br>.kendraw\xa0· 1\xa0suggestion</p></qt>')

    @pytest.mark.parametrize('where', ('name_only', 'folder'))
    @pytest.mark.parametrize(
        'family', ('DejaVu Sans', 'Liberation Sans', 'Noto Sans'))
    def test_a_wide_sans_name_stays_in_the_budget(
            self, panel, tmp_path, qapp, monkeypatch, family, where):
        """Hardware r1: DejaVu Sans 26 px N*30 overflowed 0.9*avail.

        The budget is forced to an 800 px screen (hardware-class) so the
        pin bites at every QT_FONT_DPI (#4304 UXC FU-3), and the
        with-folder tip is held to it too (#4304 UXC FU-1).
        """
        if family not in QFontDatabase.families():
            pytest.skip(f'{family} is not installed')
        monkeypatch.setattr(
            sdp, '_header_tip_budget',
            lambda header: int(0.9 * _SCREEN) - _tooltip_h_margins(header))
        name = 'N' * 30 + '.kendraw'
        with _official_chrome(qapp, '26px'):
            font = QFont(family)
            font.setPixelSize(26)
            qapp.setFont(font)
            qapp.processEvents()
            if where == 'folder':
                _load(panel, tmp_path, qapp, name, 3)
            else:
                _load_untitled(panel, qapp, name)
            frame, avail, lines, painted = _shown_tip(panel, qapp)
        if avail.width() >= _SCREEN:
            assert avail.contains(frame), (frame.getRect(), avail.getRect())
        assert frame.width() <= int(0.9 * _SCREEN), (
            family, where, frame.getRect(), avail.getRect())
        assert lines[0].startswith('Suggest\xa0dimensions\xa0·'), lines
        assert name in _flat(painted)

    @pytest.mark.parametrize(
        'name', ('untitled.kendraw', 'N' * 30 + '.kendraw',
                 'N' * 80 + '.kendraw'))
    @pytest.mark.parametrize('spec', SPECS)
    def test_a_packed_row_is_never_soft_wrapped(
            self, panel, qapp, spec, name):
        """UXC 17:04 (2): rendered rows == packed rows, at the live DPI."""
        with _official_chrome(qapp, spec):
            _load_untitled(panel, qapp, name)
            markup = panel._header.toolTip()
            _, _, lines, _ = _shown_tip(panel, qapp)
        assert 'white-space:pre' in markup
        body = markup.split('white-space:pre">', 1)[1].rsplit('</p>', 1)[0]
        rows = [html.unescape(r) for r in body.split('<br>')]
        assert [l.rstrip('\u2028') for l in lines] == rows
        assert not any(r.startswith('·') for r in rows), rows


class TestWithFolderLineIsBoundThenWrapped:
    """#4304 UXC FU-1: bind '\\xa0·' first, then break the bound run."""

    def test_with_folder_markup_is_literal(self):
        # 'N'*12 + '.kendraw' (20 chars = 200) fits 200 unbound; bound to
        # '\\xa0·' it is 220, so it breaks before '.kendraw' (F1, F2), and
        # line 1 is packed to rows like a folder-less tip (F3).
        tip = ('Suggest dimensions · ' + 'N' * 12
               + '.kendraw · 1 suggestion\nf')
        markup = _header_tip_markup(tip, _M10, 200)
        assert markup == (
            '<qt><p style="margin-top:0px;margin-bottom:0px;'
            'white-space:pre">Suggest\xa0dimensions\xa0·<br>'
            + 'N' * 12 + '<br>.kendraw\xa0·<br>1\xa0suggestion</p>'
            '<p style="margin-top:0px;margin-bottom:0px;'
            'white-space:pre">f</p></qt>'), markup
        assert _header_tip_markup(tip, _M10, 0) == _header_tip_markup(tip)
        assert _header_tip_markup(tip, None, 100) == _header_tip_markup(tip)


class TestPackingUsesTheTooltipFont:
    """#4304 UI FU-1: packing measures QToolTip.font(), fractional, at
    the header's DPI; a tooltip font unlike the app font proves it."""

    def test_pack_metrics_are_the_fractional_tooltip_font(
            self, panel, qapp, monkeypatch):
        seen = []
        real = sdp._header_tip_markup

        def spy(tip, metrics=None, width=0):
            seen.append(metrics)
            return real(tip, metrics, width)
        monkeypatch.setattr(sdp, '_header_tip_markup', spy)
        with _official_chrome(qapp, '26px'):
            _load_untitled(panel, qapp, 'N' * 30 + '.kendraw')
            header = panel._header
            want = QFontMetricsF(QToolTip.font(), header)
            assert seen, 'the header tip was never marked up'
            got = seen[-1]
        assert isinstance(got, QFontMetricsF), type(got)
        probe = 'Suggest\xa0dimensions\xa0· NNNNNNNNN'
        assert got.horizontalAdvance(probe) == want.horizontalAdvance(probe)

    @pytest.mark.parametrize('where', ('name_only', 'folder'))
    @pytest.mark.parametrize('name', ('N' * 30 + '.kendraw',
                                      'bracket_assembly_rev_C_final_v12'
                                      '_approved.kendraw'))
    def test_a_distinct_tooltip_font_packs_to_its_own_rows(
            self, panel, tmp_path, qapp, name, where):
        family = 'DejaVu Sans Mono'
        if family not in QFontDatabase.families():
            pytest.skip(f'{family} is not installed')
        before = QFont(QToolTip.font())
        tip_font = QFont(family)
        tip_font.setPixelSize(30)
        try:
            with _official_chrome(qapp, '13px'):
                QToolTip.setFont(tip_font)
                qapp.processEvents()
                if where == 'folder':
                    _load(panel, tmp_path, qapp, name, 3)
                else:
                    _load_untitled(panel, qapp, name)
                markup = panel._header.toolTip()
                frame, avail, lines, painted = _shown_tip(panel, qapp)
                budget = _header_tip_budget(panel._header)
        finally:
            QToolTip.setFont(before)
            qapp.processEvents()
        assert QFontMetricsF(tip_font).height() > QFontMetricsF(
            qapp.font()).height()
        assert avail.contains(frame), (frame.getRect(), avail.getRect())
        assert frame.width() <= int(0.9 * avail.width()), frame.getRect()
        assert name in _flat(painted)
        if where == 'name_only':
            body = markup.split('white-space:pre">', 1)[1].rsplit(
                '</p>', 1)[0]
            rows = [html.unescape(r) for r in body.split('<br>')]
            assert [l.rstrip('\u2028') for l in lines] == rows
            assert budget > 0
