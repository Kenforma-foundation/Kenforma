"""L34 #2: the 14 pt wrap pin also runs in the shipped QSS fonts.

The 220 px wrap pins for the Delete Mate… overridden note
(tests/test_ui_l20_delete_mate.py::test_overridden_note_fits_at_220,
tests/test_ui_l29_clear_note_copyable.py::test_overridden_note_wraps_at_220)
apply ``_apply_dejavu_qss``, which appends a ``font-family: "DejaVu Sans"``
rule. The shipped application_stylesheet() asks for the monospace chain
('JetBrains Mono', 'Fira Code', 'Cascadia Code', monospace), so those pins
never measure the family users actually see. This file keeps the shipped
family chain and only raises the size, then pins the same wrap contract.

No font name is asserted: the expected family is whatever a probe QLabel
resolves under the same shipped QSS, so the pin is DejaVu-safe and works on
hosts without JetBrains Mono.
"""
from __future__ import annotations

import os

import pytest

from kenforma.ui.product_delete_mate import MATE_OVERRIDDEN

from .test_ui_l20_delete_mate import (
    DeleteHost,
    _combo_dialog,
    _pump,
    _run,
    _teardown,
    _wrapped_note_lines,
    _write_stack,
)

TOKEN = 'set_mate_suppressed'


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _snapshot(app):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme
    return app.styleSheet(), QPalette(app.palette()), QFont(app.font()), current_theme()


def _restore(app, snap):
    from kenforma.ui.theme import set_current_theme
    sheet, palette, font, theme = snap
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)
    app.setFont(font)
    app.processEvents()


def _apply_shipped_qss(app, palette_name, *, kind, size):
    """Shipped stylesheet + size override; no font-family override."""
    from PyQt6.QtGui import QFont
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, PALETTE_B, set_current_theme

    theme = PALETTE_A if palette_name == 'futuristic_blue' else PALETTE_B
    set_current_theme(theme, settings=None)
    app.setPalette(app.style().standardPalette())
    # Resolve the family under the pure shipped sheet first, so a family
    # override slipped into the size rule below is caught.
    app.setStyleSheet(application_stylesheet(theme))
    app.processEvents()
    shipped_family = _shipped_family_probe(app)
    css = f'font-size: {size}{kind};'
    sheet = application_stylesheet(theme) + f'\nQWidget {{ {css} }}'
    app.setStyleSheet(sheet)
    app.processEvents()
    return sheet, shipped_family


def _shipped_family_probe(app):
    """Family a plain QLabel resolves under the current (shipped) QSS."""
    from PyQt6.QtGui import QFontInfo
    from PyQt6.QtWidgets import QLabel

    probe = QLabel('probe')
    try:
        probe.ensurePolished()
        return QFontInfo(probe.font()).family()
    finally:
        probe.deleteLater()


def _wrapped_block_height(metrics, line_count: int) -> int:
    """Height Qt gives ``line_count`` wrapped lines in ``metrics``' font."""
    if line_count <= 0:
        return 0
    return (line_count - 1) * metrics.lineSpacing() + metrics.height()


_DEJAVU_DIRS = (
    '/usr/share/fonts/truetype/dejavu',
    '/usr/share/fonts/dejavu',
    '/usr/share/fonts/TTF',
    '/usr/share/fonts/dejavu-sans-fonts',
)
_WRAP_PIN = 'test_overridden_note_wraps_at_220_in_shipped_fonts'


def test_wrap_pin_passes_on_a_dejavu_only_font_host(tmp_path):
    """The 220 px wrap pin passes when fontconfig only has DejaVu.

    Runs the pin in a child pytest with a fonts.conf that lists only the
    DejaVu directory (the shape of a bare CI / hardware image), so the
    expectations must come from the resolved font's metrics.
    """
    import glob
    import subprocess
    import sys

    if not sys.platform.startswith('linux'):
        pytest.skip('fontconfig-only check (Linux)')
    font_dir = next((d for d in _DEJAVU_DIRS
                     if glob.glob(os.path.join(d, 'DejaVuSans*.ttf'))), None)
    if font_dir is None:
        pytest.skip('no DejaVu font directory on this host')
    conf = tmp_path / 'fonts.conf'
    conf.write_text(
        '<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd">'
        f'<fontconfig><dir>{font_dir}</dir>'
        f'<cachedir>{tmp_path / "fc-cache"}</cachedir></fontconfig>',
        encoding='utf-8')
    env = dict(os.environ, FONTCONFIG_FILE=str(conf),
               QT_QPA_PLATFORM='offscreen')
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '-p', 'no:randomly',
         '-p', 'no:cacheprovider', '-p', 'no:xdist',
         f'{os.path.abspath(__file__)}::{_WRAP_PIN}'],
        cwd=root, env=env, capture_output=True, text=True, timeout=240)
    tail = (proc.stdout or '')[-3000:] + (proc.stderr or '')[-1000:]
    assert proc.returncode == 0, tail
    assert ' passed' in proc.stdout, tail


def test_shipped_qss_has_no_dejavu_family_override():
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, PALETTE_B

    for theme in (PALETTE_A, PALETTE_B):
        sheet = application_stylesheet(theme)
        assert 'DejaVu' not in sheet
        assert "font-family: 'JetBrains Mono'" in sheet


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('palette_name', ['futuristic_blue', 'ubuntu_purple'])
@pytest.mark.parametrize('kind,size', [('pt', 14), ('px', 13), ('pt', 12)])
def test_overridden_note_wraps_at_220_in_shipped_fonts(
        qapp, tmp_path, palette_name, kind, size):
    from PyQt6.QtGui import QFontInfo, QFontMetrics
    from kenforma.ui.theme import current_theme

    dest, source = _write_stack(tmp_path, override=True)
    assembly = _run(source, str(dest))
    host = DeleteHost(source, assembly, file_path=dest)
    snap = _snapshot(qapp)
    dialog = None
    try:
        sheet, shipped_family = _apply_shipped_qss(
            qapp, palette_name, kind=kind, size=size)
        dialog = _combo_dialog(host, assembly)
        dialog.show()
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        combo = dialog._combos[0]
        for index in range(combo.count()):
            if combo.itemData(index) == 'gap':
                combo.setCurrentIndex(index)
                break
        dialog.resize(220, max(dialog.height(), 1))
        _pump(qapp)
        dialog._fit_note()
        _pump(qapp)
        note = dialog._note
        # The note renders in the shipped family chain, not a forced family.
        assert qapp.styleSheet() == sheet
        assert QFontInfo(note.font()).family() == shipped_family
        if kind == 'pt':
            assert note.font().pointSize() == size
        else:
            assert note.font().pixelSize() == size
        shown = note.text()
        want = MATE_OVERRIDDEN.format(config='Light', name='gap')
        assert shown == want
        assert 'set_mate_\u200bsuppressed' in shown
        width = max(1, int(note.contentsRect().width()))
        metrics = QFontMetrics(note.font())
        if kind == 'pt' and size == 14:
            # Non-vacuous: the unbroken token alone is wider than the note.
            # Skip when the host face is narrower than that premise
            # (e.g. DejaVu Math TeX Gyre with no standard fontconfig).
            token_advance = metrics.horizontalAdvance(TOKEN)
            if token_advance <= width:
                pytest.skip(
                    f'14 pt token {TOKEN!r} fits in the note under '
                    f'{shipped_family!r} ({token_advance} <= {width}); '
                    f'wrap precondition cannot hold on this font host')
        lines = _wrapped_note_lines(shown, note.font(), width)
        assert len(lines) >= 2
        for line in lines:
            visible = line.replace('\n', '').replace('\u200b', '')
            if not visible.strip():
                continue
            advance = metrics.horizontalAdvance(visible.rstrip())
            assert advance <= width, (
                palette_name, kind, size, shipped_family,
                visible.rstrip(), advance, width)
        assert note.wordWrap() is True
        # Qt stacks wrapped lines one lineSpacing apart and the last line
        # carries no leading, so the block is (n - 1) * lineSpacing +
        # height(). Derived from the resolved font: on a face with leading
        # (DejaVu-only hosts resolve DejaVu Math TeX Gyre, leading 3) a
        # bare n * lineSpacing overshoots by one leading.
        block = _wrapped_block_height(metrics, len(lines))
        assert note.heightForWidth(note.width()) >= block
        assert note.height() >= block
        assert note.minimumHeight() >= note.heightForWidth(note.width())
        note_bottom = note.mapTo(dialog, note.rect().bottomLeft()).y()
        ok_top = dialog._ok.mapTo(dialog, dialog._ok.rect().topLeft()).y()
        assert note_bottom <= ok_top
        assert dialog._ok.isEnabled() is False
        assert current_theme().name == palette_name
    finally:
        _teardown(dialog)
        _restore(qapp, snap)
    sheet0, palette0, font0, theme0 = snap
    assert qapp.styleSheet() == sheet0
    assert qapp.palette() == palette0
    assert qapp.font() == font0
    assert current_theme() is theme0
