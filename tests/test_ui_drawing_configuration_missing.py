"""A .kendraw pinned to a configuration its part lacks (#3736, #3718 MED).

On main the drawing fails to load with "No configuration is named
'Gone'." and the combo shows a disabled "(active)", which is false: the
file pins 'Gone'. The combo now shows a selected, disabled
"Gone (missing)" row with a tooltip, and stays enabled so "(active)"
unpins it. A drawing that failed for another reason is never told its
pin is missing. The combo label is raised to #a6adc8 (#3718 NIT).

Offscreen; no display marker.

=====  ============================================  ==========================
id     mutant                                        killed by
=====  ============================================  ==========================
M1     refresh never passes missing=                 ``test_real_render_*gone*``
M2     missing row left enabled                      ``test_missing_row_*``
M3     combo disabled with a missing row             ``test_missing_row_*``
M4     error sentence not checked (any failure)      ``test_real_render_other*``
M5     tooltip not cleared on refill                 ``test_refill_clears_*``
M6     label colour left at #6c7086                  ``test_label_colour_*``
=====  ============================================  ==========================
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication,
    QComboBox,
    QVBoxLayout,
    QWidget,
)

import kenforma.ui.drawing_context as dc                      # noqa: E402
from kenforma.ui.drawing_configuration import (               # noqa: E402
    MISSING_TIP,
    missing_configuration_pin,
    source_configuration_pin,
)
from kenforma.ui.drawing_preview_controller import (          # noqa: E402
    ACTIVE_CONFIGURATION,
    DrawingCache,
    render_drawing,
)

from .test_drawing_configuration import _BLOCK_SOURCE         # noqa: E402

NAMES = ('Default', 'Thin')

KENDRAW = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(sheet=Sheet.A(scale='1:1'), metadata=DrawingMetadata(title='B'))
part = d.load_part(__file__, '{part}'{cfg})
"""


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


def _rows(combo):
    model = combo.model()
    return [(combo.itemText(i), model.item(i).isEnabled())
            for i in range(combo.count())]


def test_missing_row_is_selected_disabled_and_combo_enabled(qapp):
    combo = QComboBox()
    dc.populate_configuration_combo(combo, (), current=None, missing='Gone')
    assert _rows(combo) == [(ACTIVE_CONFIGURATION, True),
                            ('Gone (missing)', False)]
    assert combo.currentText() == 'Gone (missing)'
    assert combo.isEnabled() is True
    assert combo.toolTip() == MISSING_TIP.format(name='Gone')
    assert "'Gone'" in combo.toolTip()


def test_refill_clears_the_missing_row_and_tooltip(qapp):
    combo = QComboBox()
    dc.populate_configuration_combo(combo, (), missing='Gone')
    dc.populate_configuration_combo(combo, NAMES, current='Thin')
    assert [t for t, _ in _rows(combo)] == [ACTIVE_CONFIGURATION, *NAMES]
    assert combo.currentText() == 'Thin'
    assert combo.toolTip() == ''


def test_a_missing_name_the_part_has_is_ignored(qapp):
    combo = QComboBox()
    dc.populate_configuration_combo(combo, NAMES, current='Thin',
                                    missing='Thin')
    assert [t for t, _ in _rows(combo)] == [ACTIVE_CONFIGURATION, *NAMES]
    assert combo.currentText() == 'Thin'


def test_picking_active_from_a_missing_row_unpins(qapp):
    window = SimpleNamespace()
    combo = QComboBox()
    dc.populate_configuration_combo(combo, (), missing='Gone')
    window._drawing_configuration_combo = combo
    picked = []
    window._apply_drawing_configuration = picked.append
    combo.setCurrentIndex(0)
    dc._choose_drawing_configuration(window)
    assert picked == [None]


@pytest.mark.parametrize('source, pin', [
    (KENDRAW.format(part='b.kenforma', cfg=", configuration='Gone'"), 'Gone'),
    (KENDRAW.format(part='b.kenforma', cfg=''), None),
    (KENDRAW.format(part='b.kenforma', cfg=", configuration=NAME"), None),
    (KENDRAW.format(part='b.kenforma', cfg=", configuration='  '"), None),
    (KENDRAW.format(part='b.kenforma', cfg=", configuration='Gone'")
     + "q = d.load_part(__file__, 'c.kenforma')\n", None),
    ('def (:\n', None),
    (None, None),
])
def test_source_configuration_pin(source, pin):
    assert source_configuration_pin(source) == pin


def test_missing_needs_the_exact_unknown_sentence():
    src = KENDRAW.format(part='b.kenforma', cfg=", configuration='Gone'")
    assert missing_configuration_pin(
        src, "Drawing.load_part: No configuration is named 'Gone'. "
             "Available: Default.") == 'Gone'
    assert missing_configuration_pin(
        src, "Drawing.load_part: No configuration is named 'Other'.") is None
    assert missing_configuration_pin(src, 'SyntaxError: boom') is None
    assert missing_configuration_pin(src, None) is None


def _refresh(tmp_path, part_source, cfg):
    (tmp_path / 'b.kenforma').write_text(part_source, encoding='utf-8')
    src = KENDRAW.format(part='b.kenforma', cfg=cfg)
    path = tmp_path / 'b.kendraw'
    path.write_text(src, encoding='utf-8')
    result = render_drawing(path, out=tmp_path / 'o.svg',
                            cache=DrawingCache())
    preview = QWidget()
    preview.setLayout(QVBoxLayout())
    preview.result = result
    window = SimpleNamespace(
        _drawing_context_on=True,
        _viewport=SimpleNamespace(drawing_preview=preview),
        _editor=SimpleNamespace(text=lambda: src),
    )
    dc.refresh_drawing_configuration_combo(window)
    return result, window._drawing_configuration_combo, preview


def test_real_render_of_a_gone_pin_shows_the_missing_row(qapp, tmp_path):
    result, combo, _p = _refresh(tmp_path, _BLOCK_SOURCE,
                                 ", configuration='Gone'")
    assert result.ok is False
    assert "No configuration is named 'Gone'." in result.error
    assert _rows(combo) == [(ACTIVE_CONFIGURATION, True),
                            ('Default', True), ('Thin', True), ('Wide', True),
                            ('Gone (missing)', False)]
    assert combo.currentText() == 'Gone (missing)'
    assert combo.isEnabled() is True


def test_real_render_other_failure_keeps_today_combo(qapp, tmp_path):
    result, combo, _p = _refresh(tmp_path, 'def (:\n',
                                 ", configuration='Thin'")
    assert result.ok is False
    assert _rows(combo) == [(ACTIVE_CONFIGURATION, True)]
    assert combo.isEnabled() is False
    assert combo.toolTip() == ''


def test_label_colour_is_raised(qapp):
    sheet = dc._combo_stylesheet()
    block = sheet.split('QLabel#drawingConfigurationLabel', 1)[1]
    assert '#a6adc8' in block.split('}', 1)[0]
    assert '#6c7086' not in block.split('}', 1)[0]
