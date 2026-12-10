"""#4271 UXC FU: the Suggest dimensions header tooltip names the whole
path of the drawing, elided or not, so two drawings that share a file
name can be told apart. Line 1 is the header tokens; line 2 is the
folder (home collapsed to '~', middle-elided to the screen). With no
drawing it stays as before: no tooltip while the sentence fits.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFontMetrics  # noqa: E402
from PyQt6.QtWidgets import QApplication, QToolTip  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import (  # noqa: E402
    _display_header_tip, _fit_folder_to_width, _header_tip_budget,
    _home_collapsed_folder,
    _header_tip_markup,
)
from kenforma.ui.tooltip_text import plain_tooltip  # noqa: E402

from .test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _load_result, _official_chrome, _painted_tooltip, _path_header_markup,
    _path_header_tooltip, _tip_words,
    _process_dpi, _relaunch_at_dpi, panel, qapp,
)

SUFFIX = ' · 1 suggestion'


def _two_drawings(tmp_path, name):
    paths = []
    for folder in ('rev_a', 'rev_b'):
        (tmp_path / folder).mkdir()
        paths.append(Path(folder) / name)
    return paths


def _deep_rel(segments=24):
    return Path(*[f's{i:02d}_' + ('N' * 20) for i in range(segments)])


def _tiplabel():
    for widget in QApplication.allWidgets():
        if widget.metaObject().className() == 'QTipLabel' and widget.isVisible():
            return widget
    return None


def _assert_folder_line(folder: str, parent: Path) -> None:
    """Line 2 is 1–2 lines; full parent, or middle-elide with root+tail."""
    assert len(folder.split('\n')) <= 2
    joined = folder.replace('\n', '')
    expected = str(parent)
    if joined == expected:
        return
    assert '…' in joined
    assert joined[0] == expected[0]
    assert joined[-1] == expected[-1]
    if parent.name in joined:
        return
    # Tight budget (26 px / DPI 144): ElideMiddle keeps a tail of the
    # string, not always the whole last component.
    assert expected[-6:] in joined or joined[-6:] in expected


@pytest.mark.parametrize('name', ['b.kendraw', 'N' * 60 + '.kendraw'])
@pytest.mark.parametrize('spec', ('13px', '26px'))
def test_two_drawings_with_one_name_have_different_tooltips(
        panel, tmp_path, qapp, spec, name):
    shown = []
    with _official_chrome(qapp, spec):
        for rel in _two_drawings(tmp_path, name):
            path = _load_result(panel, tmp_path, str(rel), qapp, 320)
            header = panel._header
            tip = _painted_tooltip(header.toolTip())
            line1 = f'Suggest dimensions · {path.name}' + SUFFIX
            # l39_288: U+00A0 binds each ' · ' and the count; U+200B
            # lets an over-wide name wrap. Neither changes the words.
            # #4304 FU-1: with a folder, line 1 is packed to rows too.
            assert _tip_words(tip.rsplit('\n', 1)[0]) == _tip_words(line1)
            assert path.parent.name in tip.replace('\n', '') or '…' in tip
            assert 'None' not in tip
            shown.append((header.text(), tip))
    assert shown[0][0] == shown[1][0]
    assert shown[0][1] != shown[1][1]


def test_the_tooltip_follows_the_status(panel, tmp_path, qapp):
    with _official_chrome(qapp, '13px'):
        path = tmp_path / 'b.kendraw'
        path.write_text('# empty\n', encoding='utf-8')
        panel.set_kendraw_path(path)
        panel.resize(320, 600)
        qapp.processEvents()
        expected = _path_header_tooltip(panel, path, 'not run yet')
        assert panel._header.toolTip() == _path_header_markup(
            panel, expected)
        assert _tip_words(_painted_tooltip(
            panel._header.toolTip()).rsplit('\n', 1)[0]) == _tip_words(
            f'Suggest dimensions · {path.name} · not run yet')
        _load_result(panel, tmp_path, 'b.kendraw', qapp, 320)
        expected = _path_header_tooltip(panel, path, '1 suggestion')
        assert panel._header.toolTip() == _path_header_markup(
            panel, expected)
        assert _tip_words(_painted_tooltip(
            panel._header.toolTip()).rsplit('\n', 1)[0]) == _tip_words(
            f'Suggest dimensions · {path.name}' + SUFFIX)


def test_closing_the_drawing_drops_the_path_tooltip(panel, tmp_path, qapp):
    with _official_chrome(qapp, '13px'):
        _load_result(panel, tmp_path, 'b.kendraw', qapp, 320)
        assert panel._header.toolTip()
        panel.set_kendraw_path(None)
        qapp.processEvents()
        assert panel._header.text() == (
            'Suggest dimensions · open a .kendraw drawing')
        assert panel._header.toolTip() == ''


def test_a_nested_path_is_the_exact_two_line_tooltip(
        panel, tmp_path, qapp):
    with _official_chrome(qapp, '13px'):
        nested = tmp_path / 'proj' / 'rev_a'
        nested.mkdir(parents=True)
        path = _load_result(
            panel, tmp_path,
            str(Path('proj') / 'rev_a' / 'bracket.kendraw'),
            qapp, 320)
        line1 = 'Suggest dimensions · bracket.kendraw · 1 suggestion'
        painted = _painted_tooltip(panel._header.toolTip())
        head, folder = painted.split('\n', 1)
        assert head == line1
        # Folder may middle-elide (or wrap once) to fit the screen;
        # joined, it is the parent directory, or root+leaf with '…'.
        _assert_folder_line(folder, path.parent)


def test_a_home_path_collapses_to_tilde(panel, tmp_path, qapp, monkeypatch):
    home = tmp_path / 'home'
    designs = home / 'kenforma-designs'
    designs.mkdir(parents=True)
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    with _official_chrome(qapp, '13px'):
        path = _load_result(panel, designs, 'bracket.kendraw', qapp, 320)
        folder = '~' + os.sep + 'kenforma-designs'
        expected = (
            'Suggest dimensions · bracket.kendraw · 1 suggestion\n'
            + folder)
        assert path.parent == designs
        assert panel._header.toolTip() == _path_header_markup(
            panel, expected)
        painted = _painted_tooltip(panel._header.toolTip())
        assert painted.replace('\xa0', ' ') == expected


def test_home_collapse_is_case_insensitive_when_os_name_is_nt(monkeypatch):
    # Path() after os.name = 'nt' becomes WindowsPath; pin the helper
    # with paths that already exist as PosixPath.
    parent = Path('/tmp/HomeDir/kenforma-designs')
    home = Path('/tmp/homedir')
    monkeypatch.setattr(os, 'name', 'nt')
    monkeypatch.setattr(
        os.path, 'normcase',
        lambda p: str(p).replace('/', '\\').lower())
    assert _home_collapsed_folder(parent, home) == (
        '~' + os.sep + 'kenforma-designs')


def test_an_untitled_drawing_is_line_1_only(panel, qapp):
    with _official_chrome(qapp, '13px'):
        panel.set_kendraw_path(Path('untitled.kendraw'))
        panel.resize(320, 600)
        qapp.processEvents()
        expected = ('Suggest dimensions\xa0· untitled.kendraw'
                    '\xa0· not run yet')
        painted = _painted_tooltip(panel._header.toolTip())
        # l39_291: folder-less tips are packed to the budget (pre rows).
        assert panel._header.toolTip() == (
            '<qt><p style="margin-top:0px;margin-bottom:0px;'
            'white-space:pre">'
            + expected.replace('Suggest dimensions', 'Suggest\xa0dimensions')
            + '</p></qt>')
        assert painted == expected.replace('\xa0', ' ')
        assert 'None' not in painted
        assert '\n' not in painted


def test_a_zero_budget_keeps_the_unelided_folder(qapp):
    """UI FU-1: width<=0 / no-screen leaves the folder unelided."""
    folder = os.sep.join(['N' * 24] * 16)
    line1 = 'Suggest dimensions · b.kendraw · 1 suggestion'
    tip = f'{line1}\n{folder}'
    metrics = QFontMetrics(QToolTip.font())
    assert _header_tip_budget(None) == 0
    assert _fit_folder_to_width(folder, metrics, 0) == folder
    assert _fit_folder_to_width(folder, metrics, -1) == folder
    assert _display_header_tip(tip, metrics, 0) == tip
    assert _display_header_tip(tip, metrics, -5) == tip
    assert metrics.horizontalAdvance(folder) > 0


def test_a_long_folder_is_middle_elided_to_budget(qapp):
    """UXC F1: 26 px metrics, 533 px budget, one middle-elided line."""
    from PyQt6.QtGui import QFont
    font = QFont(QToolTip.font())
    font.setPixelSize(26)
    metrics = QFontMetrics(font)
    folder = os.sep.join(['N' * 24] * 24)
    assert len(folder) >= 400
    assert metrics.horizontalAdvance(folder) > 533
    fitted = _fit_folder_to_width(folder, metrics, 533)
    assert '\n' not in fitted
    assert metrics.horizontalAdvance(fitted) <= 533
    assert '…' in fitted
    assert fitted.startswith('N')
    assert fitted.endswith('N')


@pytest.mark.parametrize('spec,dpi', [('26px', 144), ('13px', 96)])
def test_the_qiplabel_stays_inside_available_geometry(
        panel, tmp_path, qapp, request, spec, dpi):
    """Real QTipLabel geometry stays on-screen; line 1 is fully visible."""
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    with _official_chrome(qapp, spec):
        rel = _deep_rel(24) / 'b.kendraw'
        (tmp_path / rel).parent.mkdir(parents=True)
        path = _load_result(panel, tmp_path, str(rel), qapp, 320)
        header = panel._header
        panel.move(40, 80)
        panel.show()
        qapp.processEvents()
        painted = _painted_tooltip(header.toolTip())
        line1, folder = painted.rsplit('\n', 1)  # #4304 FU-1: rows
        assert _tip_words(line1) == _tip_words(
            'Suggest dimensions · b.kendraw · 1 suggestion')
        _assert_folder_line(folder, path.parent)
        pos = header.mapToGlobal(header.rect().center())
        QToolTip.showText(pos, header.toolTip(), header)
        for _ in range(12):
            qapp.processEvents()
        tip = _tiplabel()
        assert tip is not None and tip.isVisible()
        screen = header.screen() or qapp.primaryScreen()
        avail = screen.availableGeometry()
        geo = tip.frameGeometry()
        assert geo.left() >= avail.left(), geo
        assert geo.right() <= avail.right(), geo
        assert geo.top() >= avail.top(), geo
        assert geo.bottom() <= avail.bottom(), geo
        line1_bottom = geo.top() + QFontMetrics(QToolTip.font()).height()
        assert line1_bottom <= avail.bottom()
        assert geo.top() >= avail.top()
        QToolTip.hideText()
        qapp.processEvents()
