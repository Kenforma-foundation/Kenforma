"""ClearDialogBase live font: 26->13 re-fits like a fresh open, 13->26->13
keeps the focused field and its selection, and an unset pick-list prompt
paints in subtext without widening the combo (#4321 review follow-ups)."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QPoint  # noqa: E402
from PyQt6.QtGui import QColor, QFont, QImage, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QStyle, QStyleOptionComboBox,
)

from . import test_ui_l39_helix as H  # noqa: E402
from . import test_ui_l39_mounting_boss as MB  # noqa: E402
from . import test_ui_l39_replace_face_standing_pins as RF  # noqa: E402
from .test_ui_l39_replace_face_standing_pins import (  # noqa: E402,F401
    no_occ_walk, qapp, window,
)

_chrome = RF._chrome


def _chrome_spec(qapp, font_spec, theme=None):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    theme = PALETTE_A if theme is None else theme
    set_current_theme(theme, settings=None)
    sheet = application_stylesheet(theme)
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    _settle(qapp)


def _settle(qapp, n: int = 5):
    from PyQt6.QtTest import QTest
    for _ in range(max(n, 5)):
        QTest.qWait(30)


_teardown = RF._teardown


def _helix(window, qapp):
    return H._open_dialog(window, qapp)


def _boss(window, qapp):
    return MB._open_dialog(window, qapp)


def _replace(window, qapp):
    return RF._open(window, qapp, picks=('Box.top',))


BUILDERS = [('helix', _helix), ('boss', _boss), ('replace', _replace)]


def _size(d):
    return (int(d.width()), int(d.height()))


def _relaunch_at_144(request, tmp_path):
    if RF._process_dpi() == 144:
        return False
    RF._relaunch(request.node.nodeid, tmp_path, dpi=144)
    return True


@pytest.mark.parametrize('name,build', BUILDERS, ids=[b[0] for b in BUILDERS])
def test_open_26_live_13_matches_fresh_13(window, qapp, no_occ_walk, name, build):
    _chrome(qapp, '13px')
    fresh = build(window, qapp)
    want = _size(fresh)
    _teardown(fresh)
    _chrome(qapp, '26px')
    d = build(window, qapp)
    try:
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert _size(d) == want, (name, _size(d), want)
    finally:
        _teardown(d)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('name,build', BUILDERS, ids=[b[0] for b in BUILDERS])
def test_live_13_26_matches_fresh_26(window, qapp, no_occ_walk, name, build):
    # #4321 UI FU-3: width AND height, not width only.
    _chrome(qapp, '26px')
    fresh = build(window, qapp)
    want = _size(fresh)
    _teardown(fresh)
    _chrome(qapp, '13px')
    d = build(window, qapp)
    try:
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        assert _size(d) == want, (name, _size(d), want)
    finally:
        _teardown(d)
        _chrome(qapp, '13px')


def _name_focus_cycle(window, qapp, name, build):
    _chrome(qapp, '13px')
    d = build(window, qapp)
    try:
        d.activateWindow()
        d._name.setFocus()
        d._name.setText('Boss9')
        d._name.setSelection(1, 3)
        _settle(qapp)
        assert d.focusWidget() is d._name
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 8)
            assert d.focusWidget() is d._name, (name, spec, d.focusWidget())
            assert d._name.selectedText() == 'oss', (name, spec)
    finally:
        _teardown(d)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('name,build', BUILDERS, ids=[b[0] for b in BUILDERS])
def test_live_13_26_13_keeps_name_focus(
        window, qapp, no_occ_walk, name, build, request, tmp_path):
    _name_focus_cycle(window, qapp, name, build)
    _relaunch_at_144(request, tmp_path)


def _field_focus_cycle(window, qapp, build, field_name, text, selected, cursor):
    _chrome(qapp, '13px')
    d = build(window, qapp)
    try:
        field = getattr(d, field_name)
        d.activateWindow()
        field.setFocus()
        field.setText(text)
        field.setSelection(0, len(selected))
        _settle(qapp)
        assert d.focusWidget() is field
        assert field.selectedText() == selected
        assert field.cursorPosition() == cursor
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 8)
            assert d.focusWidget() is field, (field_name, spec, d.focusWidget())
            assert field.selectedText() == selected, (field_name, spec)
            assert field.cursorPosition() == cursor, (field_name, spec)
    finally:
        _teardown(d)
        _chrome(qapp, '13px')


def test_live_13_26_13_keeps_helix_radius_focus(
        window, qapp, no_occ_walk, request, tmp_path):
    if _relaunch_at_144(request, tmp_path):
        return
    _field_focus_cycle(window, qapp, _helix, '_radius', '12.5', '12', 2)


def test_live_13_26_13_keeps_boss_at_u_focus(
        window, qapp, no_occ_walk, request, tmp_path):
    if _relaunch_at_144(request, tmp_path):
        return
    _field_focus_cycle(window, qapp, _boss, '_at_u', '0.25', '0.', 2)


def _replace2(window, qapp):
    return RF._open(window, qapp, source=RF.TWO_SURFACES, picks=('Box.top',))


def test_prompt_is_subtext_until_choices_set(window, qapp, no_occ_walk):
    from kenforma.ui.product_clear_dialog_base import theme_colors
    _chrome(qapp, '13px')
    d = _replace2(window, qapp)
    try:
        assert d._surface.count() > 1 and d._surface.currentIndex() < 0
        assert d._note_prompt, d._note.text()
        assert d._error, 'OK gating keeps the error text'
        assert not d._ok.isEnabled()
        sub = theme_colors()['subtext']
        assert f'color: {sub}' in d._note.styleSheet()
        assert 'font-weight: 400' in d._note.styleSheet()
        d._surface.setCurrentIndex(0)
        d._name.setText('part')
        _settle(qapp)
        assert not d._ok.isEnabled()
        assert not d._note_prompt, d._note.text()
        assert f'color: {sub}' not in d._note.styleSheet()
    finally:
        _teardown(d)


def _combo_img(c):
    img = QImage(c.size(), QImage.Format.Format_ARGB32)
    img.fill(0)
    c.render(img, QPoint(0, 0))
    return img


def _rgb(color):
    if isinstance(color, QColor):
        return (color.red(), color.green(), color.blue())
    return tuple(color)


def _within(got, want, tol: int = 3) -> bool:
    return all(abs(a - b) <= tol for a, b in zip(_rgb(got), _rgb(want)))


def _edit_rect(combo):
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    return combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo)


def _near_count(image, rect, color, tol: int = 3) -> int:
    """Opaque pixels inside ``rect`` within ``tol`` of ``color``."""
    want = _rgb(color)
    x0, y0 = max(int(rect.x()), 0), max(int(rect.y()), 0)
    x1 = min(int(rect.x() + rect.width()), image.width())
    y1 = min(int(rect.y() + rect.height()), image.height())
    n = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            pixel = image.pixelColor(x, y)
            if pixel.alpha() >= 128 and _within(pixel, want, tol):
                n += 1
    return n


def test_unset_choice_paints_placeholder(window, qapp, no_occ_walk):
    from kenforma.ui.product_clear_dialog_base import (
        choice_placeholder, choice_prompt_ink, theme_colors,
    )
    from kenforma.ui.theme import contrast_ratio, mix_hex

    _chrome(qapp, '13px')
    d = _replace2(window, qapp)
    try:
        c = d._surface
        assert c.currentIndex() < 0
        assert c._choice_prompt == 'Pick one\u2026'
        assert d._face._choice_prompt == 'Pick one\u2026'
        assert choice_placeholder(c) == 'Pick one\u2026'
        # Paint-only: never QComboBox.placeholderText, which Qt 6 adds to
        # sizeHint (the 13 px seeded-layout pins).
        assert c.placeholderText() == ''
        assert c.currentText() == ''
        assert c.accessibleName() == 'Replacement surface'
        assert d._face.accessibleName() == 'Face to replace'
        colors = theme_colors()
        ink = choice_prompt_ink()
        text = QColor(colors['text'])
        assert ink.name() != text.name()
        optional = QColor(mix_hex(
            d._name.palette().color(QPalette.ColorRole.Text).name(),
            d._name.palette().color(QPalette.ColorRole.Base).name(),
            0.5))
        assert ink.name() == optional.name()
        assert contrast_ratio(ink.name(), colors['surface']) >= 4.5
        assert contrast_ratio(ink.name(), colors['bg']) >= 4.5
        hints = (c.sizeHint(), c.minimumSizeHint())
        with_ph = _combo_img(c)
        c._choice_prompt = ''
        bare = _combo_img(c)
        assert with_ph != bare, 'placeholder did not paint'
        assert (c.sizeHint(), c.minimumSizeHint()) == hints
    finally:
        _teardown(d)


def _edit_field_width(combo) -> int:
    opt = QStyleOptionComboBox()
    combo.initStyleOption(opt)
    return int(combo.style().subControlRect(
        QStyle.ComplexControl.CC_ComboBox, opt,
        QStyle.SubControl.SC_ComboBoxEditField, combo).width())


@pytest.mark.parametrize('dpi,spec', ((144, '26px'), (120, '14pt')))
def test_pick_one_fits_narrowest_combo(
        window, qapp, no_occ_walk, request, tmp_path, dpi, spec):
    # Item 4 addendum: 'Pick one…' must fit the edit field (arrow
    # excluded) at both typography cells, so a later width change
    # cannot elide it to 'Pick o…' unnoticed.
    if RF._process_dpi() != dpi:
        RF._relaunch(request.node.nodeid, tmp_path, dpi=dpi)
        return
    _chrome_spec(qapp, spec)
    d = _replace2(window, qapp)
    try:
        c = d._surface
        prompt = 'Pick one\u2026'
        assert c.currentIndex() < 0
        assert c._choice_prompt == prompt
        advance = c.fontMetrics().horizontalAdvance(prompt)
        field = _edit_field_width(c)
        assert advance <= field, (spec, dpi, advance, field, int(c.width()))
    finally:
        _teardown(d)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('palette', ('a', 'b'))
def test_unset_choice_glyph_is_optional_ink(
        window, qapp, no_occ_walk, request, tmp_path, palette):
    from kenforma.ui.product_clear_dialog_base import (
        choice_prompt_ink, theme_colors,
    )
    from kenforma.ui.theme import PALETTE_A, PALETTE_B

    if RF._process_dpi() != 144:
        RF._relaunch(request.node.nodeid, tmp_path, dpi=144)
        return
    theme = PALETTE_A if palette == 'a' else PALETTE_B
    _chrome_spec(qapp, '26px', theme=theme)
    d = _replace2(window, qapp)
    try:
        c = d._surface
        assert c.currentIndex() < 0
        img = _combo_img(c)
        rect = _edit_rect(c)
        ink = choice_prompt_ink()
        text = QColor(theme_colors()['text'])
        # Count literal ink pixels. The fill is a gradient, so a "modal
        # non-fill colour" picks a fill row whenever the glyph is the mode
        # (DejaVu-only at 144). QWidget.render, not grab (brief L28-L31).
        ink_n = _near_count(img, rect, ink)
        text_n = _near_count(img, rect, text)
        assert ink_n >= 40, (palette, ink_n, text_n, _rgb(ink))
        assert text_n == 0, (palette, ink_n, text_n, _rgb(text))
    finally:
        _teardown(d)
        _chrome_spec(qapp, '13px', theme=PALETTE_A)
