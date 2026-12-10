"""Real configurations beside a missing drawing pin (#4534 FU).

When load_part refuses the pin, the combo lists the part's exact
configuration names from PartLoadError.available, then the disabled
missing row. Picking a real name rewrites the pin in one undo step
without calling MainWindow._apply_drawing_configuration.

Offscreen; no display marker; tmp_path only.

=====  ============================================  ==========================
id     mutant                                        killed by
=====  ============================================  ==========================
M1     recovered names not passed to populate        ``test_gone_pin_combo_*``
M2     pin not dropped from the list                 ``test_available_*``
M3     names split on ', ' from error text           ``test_available_never_split_*``
M4     recovered not cleared on part-present         ``test_loaded_part_*``
M5     pick routed to mainwindow for a real name     ``test_pick_thin_*``
M6     undo step skipped (replace bypassed)          ``test_pick_thin_*``
M7     comma name offered as a phantom row           ``test_comma_name_*``
M8     missing available still lists split names     ``test_missing_available_*``
=====  ============================================  ==========================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import (                                 # noqa: E402
    QApplication,
    QVBoxLayout,
    QWidget,
)

import kenforma.ui.drawing_context as dc                      # noqa: E402
from kenforma.ui.drawing_configuration import (               # noqa: E402
    MISSING_TIP,
    MISSING_TIP_WITH_NAMES,
    apply_recovered_configuration,
    available_configuration_names,
)
from kenforma.ui.drawing_preview_controller import (          # noqa: E402
    ACTIVE_CONFIGURATION,
    DrawingCache,
    render_drawing,
)

from .test_drawing_configuration import _BLOCK_SOURCE         # noqa: E402
from .test_ui_drawing_configuration_missing import (          # noqa: E402
    KENDRAW,
    _rows,
)

NAMES = ('Default', 'Thin', 'Wide')
COMMA_NAME = 'Thin, long'
COMMA_SOURCE = _BLOCK_SOURCE + f"part.add_configuration({COMMA_NAME!r})\n"
SPLIT_ERROR = (
    "Drawing.load_part: No configuration is named 'Gone'. "
    f"Available: Default, {COMMA_NAME}, Wide."
)


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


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
    return result, window


def _record_window(window):
    replaced = []
    titles = []
    runs = []
    applied = []

    def replace(text, *, label=None):
        replaced.append((text, label))
        return True

    window._replace_feature_source = replace
    window._update_title = lambda: titles.append(True)
    window._run_now_after_edit = lambda: runs.append(True)
    window._apply_drawing_configuration = applied.append
    window._statusbar = SimpleNamespace(show_error=lambda _m: None)
    return replaced, titles, runs, applied


def test_available_configuration_names_from_render_result(qapp, tmp_path):
    result, _window = _refresh(tmp_path, _BLOCK_SOURCE,
                               ", configuration='Gone'")
    assert "No configuration is named 'Gone'." in result.error
    assert result.available == NAMES
    assert available_configuration_names(result, 'Gone') == NAMES
    assert 'Gone' not in available_configuration_names(result, 'Gone')
    assert available_configuration_names(None, 'Gone') == ()
    assert available_configuration_names(SimpleNamespace(), 'Gone') == ()
    assert available_configuration_names(
        SimpleNamespace(available=()), 'Gone') == ()
    assert available_configuration_names(
        SimpleNamespace(available=NAMES), 'Thin') == ('Default', 'Wide')


def test_available_never_splits_error_text():
    payload = SimpleNamespace(
        error=SPLIT_ERROR,
        available=('Default', COMMA_NAME, 'Wide'),
    )
    names = available_configuration_names(payload, 'Gone')
    assert names == ('Default', COMMA_NAME, 'Wide')
    assert 'long' not in names
    assert available_configuration_names(
        SimpleNamespace(error=SPLIT_ERROR), 'Gone') == ()
    assert available_configuration_names(SPLIT_ERROR, 'Gone') == ()


def test_gone_pin_combo_lists_real_names(qapp, tmp_path):
    result, window = _refresh(tmp_path, _BLOCK_SOURCE,
                              ", configuration='Gone'")
    combo = window._drawing_configuration_combo
    assert result.ok is False
    assert _rows(combo) == [
        (ACTIVE_CONFIGURATION, True),
        ('Default', True), ('Thin', True), ('Wide', True),
        ('Gone (missing)', False),
    ]
    assert combo.currentText() == 'Gone (missing)'
    assert combo.model().item(combo.currentIndex()).isEnabled() is False
    assert combo.toolTip() == MISSING_TIP_WITH_NAMES.format(name='Gone')
    assert window._drawing_configuration_recovered == NAMES


def test_pick_thin_rewrites_pin_without_mainwindow(qapp, tmp_path):
    _result, window = _refresh(tmp_path, _BLOCK_SOURCE,
                               ", configuration='Gone'")
    combo = window._drawing_configuration_combo
    replaced, titles, runs, applied = _record_window(window)
    index = combo.findText('Thin')
    assert index >= 0
    combo.setCurrentIndex(index)
    dc._choose_drawing_configuration(window)
    assert applied == []
    assert len(replaced) == 1
    text, _label = replaced[0]
    assert "configuration='Thin'" in text
    assert 'Gone' not in text
    assert window._dirty is True
    assert titles == [True]
    assert runs == [True]


def test_pick_active_still_calls_mainwindow(qapp, tmp_path):
    _result, window = _refresh(tmp_path, _BLOCK_SOURCE,
                               ", configuration='Gone'")
    combo = window._drawing_configuration_combo
    replaced, _titles, _runs, applied = _record_window(window)
    combo.setCurrentIndex(combo.findText(ACTIVE_CONFIGURATION))
    dc._choose_drawing_configuration(window)
    assert applied == [None]
    assert replaced == []


def test_other_failure_recovers_nothing(qapp, tmp_path):
    result, window = _refresh(tmp_path, 'def (:\n',
                              ", configuration='Thin'")
    combo = window._drawing_configuration_combo
    assert result.ok is False
    assert result.available == ()
    assert window._drawing_configuration_recovered == ()
    assert _rows(combo) == [(ACTIVE_CONFIGURATION, True)]
    assert combo.isEnabled() is False


def test_loaded_part_clears_recovered(qapp, tmp_path):
    result, window = _refresh(tmp_path, _BLOCK_SOURCE,
                              ", configuration='Thin'")
    combo = window._drawing_configuration_combo
    assert result.ok is True
    assert window._drawing_configuration_recovered == ()
    assert _rows(combo) == [
        (ACTIVE_CONFIGURATION, True),
        ('Default', True), ('Thin', True), ('Wide', True),
    ]
    assert combo.currentText() == 'Thin'
    assert 'missing' not in combo.currentText()


def test_apply_recovered_unknown_name_shows_error(qapp):
    errors = []
    replaced = []
    source = KENDRAW.format(part='b.kenforma', cfg=", configuration='Gone'")
    window = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: source),
        _statusbar=SimpleNamespace(show_error=errors.append),
        _replace_feature_source=lambda _text, *, label=None: (
            replaced.append(_text) or True),
        _update_title=lambda: None,
    )
    ok = apply_recovered_configuration(window, 'Nope', NAMES)
    assert ok is False
    assert errors
    assert replaced == []


def test_apply_recovered_rewrites_only_matching_path(qapp):
    source = (
        "from kenforma.drawing import Drawing, Sheet, DrawingMetadata\n"
        "\n"
        "d = Drawing(sheet=Sheet.A(scale='1:1'), "
        "metadata=DrawingMetadata(title='B'))\n"
        "a = d.load_part(__file__, 'a.kenforma', configuration='Gone')\n"
        "b = d.load_part(__file__, 'b.kenforma', configuration='Stay')\n"
    )
    replaced = []
    drawing = SimpleNamespace(
        part_refs=[SimpleNamespace(path='a.kenforma')],
    )
    window = SimpleNamespace(
        _editor=SimpleNamespace(text=lambda: source),
        _viewport=SimpleNamespace(
            drawing_preview=SimpleNamespace(
                result=SimpleNamespace(drawing=drawing),
            ),
        ),
        _replace_feature_source=lambda text, *, label=None: (
            replaced.append(text) or True),
        _update_title=lambda: None,
        _run_now_after_edit=lambda: None,
    )
    ok = apply_recovered_configuration(window, 'Thin', NAMES)
    assert ok is True
    assert len(replaced) == 1
    text = replaced[0]
    assert "a.kenforma', configuration='Thin'" in text
    assert "b.kenforma', configuration='Stay'" in text
    assert "b.kenforma', configuration='Thin'" not in text
    assert "configuration='Gone'" not in text


def test_comma_name_is_one_row_and_picking_it_renders(qapp, tmp_path):
    result, window = _refresh(tmp_path, COMMA_SOURCE,
                              ", configuration='Gone'")
    combo = window._drawing_configuration_combo
    labels = [text for text, _enabled in _rows(combo)]
    assert COMMA_NAME in labels
    assert 'long' not in labels
    assert result.available == (*NAMES, COMMA_NAME)
    assert window._drawing_configuration_recovered == (*NAMES, COMMA_NAME)
    replaced, _titles, _runs, applied = _record_window(window)
    index = combo.findText(COMMA_NAME)
    assert index >= 0
    combo.setCurrentIndex(index)
    dc._choose_drawing_configuration(window)
    assert applied == []
    assert len(replaced) == 1
    text, _label = replaced[0]
    assert f"configuration={COMMA_NAME!r}" in text
    assert "configuration='Gone'" not in text
    (tmp_path / 'b.kendraw').write_text(text, encoding='utf-8')
    again = render_drawing(
        tmp_path / 'b.kendraw', out=tmp_path / 'ok.svg',
        cache=DrawingCache())
    assert again.ok is True


def test_missing_available_falls_back_to_missing_row_only(qapp, tmp_path):
    result, window = _refresh(tmp_path, _BLOCK_SOURCE,
                              ", configuration='Gone'")
    preview = window._viewport.drawing_preview
    preview.result = SimpleNamespace(
        ok=False,
        error=result.error,
        drawing=result.drawing,
    )
    dc.refresh_drawing_configuration_combo(window)
    combo = window._drawing_configuration_combo
    assert window._drawing_configuration_recovered == ()
    assert _rows(combo) == [
        (ACTIVE_CONFIGURATION, True),
        ('Gone (missing)', False),
    ]
    assert combo.currentText() == 'Gone (missing)'
    assert combo.toolTip() == MISSING_TIP.format(name='Gone')
