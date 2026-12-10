"""
tests/test_ui_l39_bolt_driven_style.py
======================================
Ctrl+K Bolt…: fields that Match hole drives look driven (#4242 UXC F1/F2,
QA2 FU-3/4/5).

While a tapped hole is matched, Spec and Hand are painted in the
driven-dimension ink, their labels read "Spec (Match hole)" and
"Hand (Match hole)" with no mnemonic, a carried inch depth shows at most
4 decimals, and a cosmetic retype of the carried length ('20.0') still
counts as untouched. Offscreen, no display marker, no pixel pins.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QPoint, QRect  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import QLabel  # noqa: E402

from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_B,
    contrast_ratio,
    resolve_theme,
    set_current_theme,
)

from .test_ui_l39_bolt_match_hole_drives import (  # noqa: E402,F401
    _close,
    _open,
    part,
    qapp,
)
from .test_ui_l39_thread_bolt import _chrome  # noqa: E402

try:
    from kenforma.ui.product_thread_bolt_dialog import (  # noqa: E402
        HAND_DRIVEN,
        SPEC_DRIVEN,
        carried_length_text,
    )
    _NEW = True
except ImportError:
    HAND_DRIVEN = SPEC_DRIVEN = ''
    carried_length_text = None
    _NEW = False


def _require():
    assert _NEW, 'driven label constants / carried_length_text are missing'


def _seeded(qapp, part, hole='TapB'):
    host = SimpleNamespace(_selected_feature_name=hole,
                           _selected_feature_names=(hole,))
    return _open(qapp, part, host)


def _ink(widget):
    pal = widget.palette()
    return pal.color(QPalette.ColorGroup.Disabled,
                     QPalette.ColorRole.Text).name().upper()


def test_locked_labels_name_the_driver_and_drop_the_mnemonic(qapp, part):
    _require()
    dialog = _seeded(qapp, part)
    try:
        assert dialog._spec_label.text() == SPEC_DRIVEN == 'Spec (Match hole)'
        assert dialog._hand_label.text() == HAND_DRIVEN == 'Hand (Match hole)'
        dialog.set_hole('')
        qapp.processEvents()
        assert dialog._spec_label.text() == '&Spec'
        assert dialog._hand_label.text() == 'Han&d'
        dialog.set_hole('TapA')
        qapp.processEvents()
        assert '&' not in dialog._spec_label.text() + dialog._hand_label.text()
    finally:
        _close(dialog)


def test_live_mnemonics_stay_unique(qapp, part):
    dialog = _seeded(qapp, part)
    try:
        keys = []
        for label in dialog.findChildren(QLabel):
            text = label.text().replace('&&', '')
            if '&' in text:
                keys.append(text[text.index('&') + 1].lower())
        assert len(keys) == len(set(keys)), keys
    finally:
        _close(dialog)


@pytest.mark.parametrize('palette', (PALETTE_A, PALETTE_B))
def test_locked_fields_use_the_driven_ink_above_4_5(qapp, part, palette):
    _require()
    set_current_theme(palette, settings=None)
    try:
        theme = resolve_theme(palette)
        dialog = _seeded(qapp, part)
        try:
            driven = theme.dimension_driven.upper()
            assert _ink(dialog._spec.lineEdit()) == driven
            assert _ink(dialog._hand) == driven
            assert contrast_ratio(theme.dimension_driven, theme.panels) >= 4.5
            dialog.set_hole('')
            qapp.processEvents()
            assert dialog._spec.styleSheet() == ''
            assert dialog._hand.styleSheet() == ''
        finally:
            _close(dialog)
    finally:
        set_current_theme(PALETTE_A, settings=None)


def test_carried_inch_depth_has_at_most_four_decimals():
    _require()
    assert carried_length_text(12.0 / 25.4) == '0.4724'
    assert carried_length_text(12.0) == '12'
    assert carried_length_text(12.5) == '12.5'
    assert carried_length_text(0.75) == '0.75'


def test_a_cosmetic_retype_of_the_carried_length_is_untouched(qapp, part):
    dialog = _open(qapp, part)
    try:
        dialog.set_hole('TapA')
        qapp.processEvents()
        dialog.set_length('20.0')
        qapp.processEvents()
        dialog.set_hole('TapB')
        qapp.processEvents()
        assert dialog.length_text() == '12'
        dialog.set_length('21')
        qapp.processEvents()
        dialog.set_hole('TapA')
        qapp.processEvents()
        assert dialog.length_text() == '21'
    finally:
        _close(dialog)


def test_driven_labels_fit_at_26px(qapp, part):
    _require()
    _chrome(qapp, '26px')
    try:
        dialog = _seeded(qapp, part)
        try:
            for label in (dialog._spec_label, dialog._hand_label):
                assert label.width() >= label.sizeHint().width(), label.text()
            ok = QRect(dialog._ok.mapTo(dialog, QPoint(0, 0)),
                       dialog._ok.size())
            assert dialog.rect().contains(ok), (ok, dialog.rect())
        finally:
            _close(dialog)
    finally:
        _chrome(qapp, '13px')


def test_the_dialog_carries_the_rounded_depth(qapp, part, monkeypatch):
    _require()
    import kenforma.ui.product_thread_bolt_dialog as mod
    monkeypatch.setattr(mod, 'hole_thread_depth',
                        lambda *_a, **_k: 12.0 / 25.4)
    dialog = _open(qapp, part)
    try:
        dialog.set_hole('TapB')
        qapp.processEvents()
        assert dialog.length_text() == '0.4724'
    finally:
        _close(dialog)
