"""Ctrl+K dialog warnings: one theme amber, one helper, kernel parity.

Covers the dialog-warning bundle: the theme ``warning`` role (>= 4.5:1
in both palettes, amber not magenta), the shared helper that paints
only the warning line, duplicate-name notes that match the kernel's
``DuplicateFeatureNameWarning`` both ways (Pipe Run helper names,
Planar Surface on an unconsumed sketch), the tree-facing kind word,
the honest no-OpenCASCADE note, and the Planar opening width.
"""

from __future__ import annotations

import copy
import sys
import warnings

import pytest

pytest.importorskip('PyQt6')

from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.part.feature_names import DuplicateFeatureNameWarning  # noqa: E402
from kenforma.pipe import pipe_size  # noqa: E402
from kenforma.ui import product_name_warning as W  # noqa: E402
from kenforma.ui import product_pipe_run as PR  # noqa: E402
from kenforma.ui import product_planar_surface as PS  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, chrome_tokens, contrast_ratio,
)
from kenforma.units import mm  # noqa: E402

from .test_ui_l39_planar_surface import (  # noqa: E402,F401
    OPEN_SOURCE, SOURCE, _assert_note_reaches_hfw, _chrome, _has_occ,
    _load, _open, _pick, _settle, _summary, _teardown, qapp, window,
)
from .test_ui_product_pipe_run import L3, _part  # noqa: E402


# -- theme role ---------------------------------------------------------------

@pytest.mark.parametrize('theme', [PALETTE_A, PALETTE_B], ids=['A', 'B'])
def test_warning_role_is_amber_and_4_5_to_1(theme):
    tokens = chrome_tokens(theme)
    for bg in (tokens['window'], tokens['surface'], theme.panels,
               theme.gradient_top, theme.gradient_bottom):
        assert contrast_ratio(theme.warning, bg) >= 4.5, (theme.warning, bg)
    r, g, b = QColor(theme.warning).getRgb()[:3]
    assert r > g > b and r - b >= 120, theme.warning  # amber, not magenta
    for other in ('construction', 'error', 'selection'):
        assert theme.warning.lower() != theme.hex(other).lower(), other


# -- ink and paint helpers ------------------------------------------------------

@pytest.fixture
def app():
    yield QApplication.instance() or QApplication([])


@pytest.mark.parametrize('bg, dark', [('#F0F0F0', True), ('#081022', False),
                                      ('#2C001E', False)])
def test_warning_ink_follows_live_window(app, bg, dark):
    host = QWidget()
    pal = host.palette()
    pal.setColor(QPalette.ColorRole.Window, QColor(bg))
    host.setPalette(pal)
    try:
        from kenforma.ui.theme import current_theme
        ink = W.warning_ink(host)
        expect = W.WARNING_DARK if dark else current_theme().warning
        assert ink == expect
        assert contrast_ratio(ink, bg) >= 4.5, (ink, bg)
    finally:
        host.deleteLater()


def test_warning_html_paints_only_the_warning():
    out = W.warning_html("Name 'a<b' & c\nline two", 'Fills A & B.', '#F2B84B')
    head, sep, rest = out.partition('</span><br>')
    assert sep
    assert head == ('<span style="color:#F2B84B; font-weight:600;">'
                    "Name 'a&lt;b' &amp; c<br>line two")
    assert rest == 'Fills A &amp; B.'
    assert W.warning_html('Only', '', '#000000').endswith('Only</span>')


def test_kind_words_use_default_name_stem():
    assert W.kind_words('polyline_path') == 'path'
    assert W.kind_words('sketch_3d') == '3D sketch'
    assert W.kind_words('cut_extrude') == 'cut extrude'


def test_shared_helper_replaces_copies():
    import kenforma.ui.product_pipe_run_dialog as PD
    import kenforma.ui.product_planar_surface_dialog as SD
    for cls in (PD.PipeRunDialog, SD.PlanarSurfaceDialog):
        assert issubclass(cls, W.WarningNoteMixin)
        assert '_warning_hex' not in vars(cls)
        assert '_paint_note' not in vars(cls)
        assert 'set_status' not in vars(cls)
    assert not hasattr(PS, 'RESERVED_FEATURE_NAME')
    assert 'RESERVED_FEATURE_NAME' not in PS.__all__
    assert not hasattr(PR, '_plain_kind') and not hasattr(PS, '_plain_kind')


# -- duplicate-name parity: Pipe Run --------------------------------------------

def _guide(part, name):
    part.polyline_path([(0.0 * mm, 0.0 * mm, 50.0 * mm),
                        (120.0 * mm, 0.0 * mm, 50.0 * mm)], name=name)


def _kernel_warns_run(host, name):
    scratch = copy.deepcopy(host)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        scratch.pipe_run([tuple(float(c) * mm for c in p) for p in L3],
                         pipe_size(2.0, 40), name=name)
    return any(issubclass(w.category, DuplicateFeatureNameWarning)
               for w in caught)


@pytest.mark.parametrize('taken', ['Run', 'Run_path', 'Run_section',
                                   'Supply', 'Run_end'])
def test_pipe_run_note_iff_kernel_warns(taken):
    host = _part()
    _guide(host, taken)
    note = PR.duplicate_name_note(host, 'Run')
    assert bool(note) == _kernel_warns_run(host, 'Run'), (taken, note)
    if note:
        assert repr(taken) in note and 'position 1, path' in note
        assert 'polyline' not in note and 'OK will still add this run' in note


def test_pipe_run_start_clash_is_the_kernels_refusal():
    # <name>_start is a datum plane: the kernel refuses, so the form does.
    host = _part()
    _guide(host, 'Run_start')
    with pytest.raises(Exception, match='Run_start'):
        _kernel_warns_run(host, 'Run')
    assert PR.duplicate_name_note(host, 'Run') == ''
    spec, error, field = PR.validate(
        tuple(tuple(f'{c:g}' for c in p) for p in L3), 2.0, 40, 'LR', '',
        'Run', 'mm', part=host)
    assert spec is None and field == 'run' and 'Run_start' in error


def test_pipe_run_note_names_every_clash():
    host = _part()
    _guide(host, 'Run')
    _guide(host, 'Run_path')
    note = PR.duplicate_name_note(host, 'Run')
    assert note.startswith(
        "This run also adds 'Run_path' and 'Run_section'; these names are "
        "already used: ")
    assert "'Run' (position 1, path)" in note
    assert "'Run_path' (position 2, path)" in note
    assert note.endswith('so two features will share each name.')


# -- duplicate-name parity: Planar Surface --------------------------------------

def _source_part(source):
    ns: dict = {}
    exec(compile(source, '<bundle>', 'exec'), ns)  # noqa: S102
    return ns


def _kernel_warns_surface(source, token, name):
    ns = _source_part(source)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        ns['part'].planar_surface(ns[token], name=name)
    return any(issubclass(w.category, DuplicateFeatureNameWarning)
               for w in caught)


@pytest.mark.parametrize('token, sketch_name, name', [
    ('lid', 'Lid', 'Lid'),
    ('outer', 'Outer', 'Outer'),
    ('lid', 'Lid', 'Outer'),
    ('lid', 'Lid', 'Cap'),
    ('outer', 'Outer', 'Lid'),
])
def test_planar_note_iff_kernel_warns(token, sketch_name, name):
    ns = _source_part(OPEN_SOURCE)
    note = PS.duplicate_name_note(ns['part'], name, sketch_name)
    assert bool(note) == _kernel_warns_surface(OPEN_SOURCE, token, name), (
        token, name, note)
    if note:
        assert 'the picked sketch' in note


# -- dialogs --------------------------------------------------------------------

def _assert_amber_line(dialog, startswith):
    text = dialog._note.text()
    line = dialog.warning_line()
    assert line.startswith(startswith), line
    head, sep, rest = text.partition('</span><br>')
    assert sep and f'color:{W.warning_ink(dialog)}; font-weight:600;' in head
    assert '<span' not in rest and rest, text
    sheet = dialog._note.styleSheet()
    assert 'font-weight: 400' in sheet, sheet
    assert dialog._ok.isEnabled()


def test_lid_on_lid_warns_in_dialog(window, qapp):
    _load(window, qapp, OPEN_SOURCE)
    dialog = _open(window, qapp)
    try:
        _pick(dialog, qapp, 'lid')
        dialog._name.setText('Lid')
        _settle(qapp, 4)
        _assert_amber_line(dialog, "Another feature is already named 'Lid'")
        assert dialog._note.toolTip().endswith(_summary('Lid'))
        dialog._name.setText('Cap')
        _settle(qapp, 4)
        if _has_occ():
            assert dialog.warning_line() == ''
            assert dialog._note.text() == 'Fills Lid with one flat surface face.'
        else:
            # Without OpenCASCADE only the unchecked warning stays.
            assert dialog.warning_line().startswith(
                "OpenCASCADE isn't installed"), dialog.warning_line()
            assert 'Another feature' not in dialog._note.toolTip()
            assert dialog._note.toolTip().endswith(_summary('Lid'))
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('token', ['rail', 'pair', 'lid'])
def test_no_occ_is_honest_and_keeps_ok(window, qapp, monkeypatch, token):
    _load(window, qapp, OPEN_SOURCE)
    monkeypatch.setitem(sys.modules, 'kenforma.export.step', None)
    dialog = _open(window, qapp)
    try:
        _pick(dialog, qapp, token)
        name = dialog._sketch.currentText()
        _assert_amber_line(dialog, "OpenCASCADE isn't installed")
        plain = dialog._note.toolTip()
        assert 'Fills ' not in plain, plain
        assert plain.endswith(f'Adds a planar surface on {name}.'), plain
    finally:
        _teardown(dialog)


def test_no_occ_and_duplicate_paint_both_lines(window, qapp, monkeypatch):
    _load(window, qapp, OPEN_SOURCE)
    monkeypatch.setitem(sys.modules, 'kenforma.export.step', None)
    dialog = _open(window, qapp)
    try:
        _pick(dialog, qapp, 'lid')
        dialog._name.setText('Lid')
        _settle(qapp, 4)
        _assert_amber_line(dialog, "Another feature is already named 'Lid'")
        assert "OpenCASCADE isn't installed" in dialog.warning_line()
    finally:
        _teardown(dialog)


def test_planar_opens_300_wide_at_13px(window, qapp):
    _chrome(qapp, '13px')
    _load(window, qapp, SOURCE)
    dialog = _open(window, qapp)
    try:
        assert int(dialog.width()) >= 300, dialog.width()
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('font_spec', ['13px', '26px'])
def test_warning_survives_font_change(window, qapp, font_spec):
    _chrome(qapp, '13px')
    _load(window, qapp, OPEN_SOURCE)
    dialog = _open(window, qapp)
    try:
        _pick(dialog, qapp, 'lid')
        dialog._name.setText('Lid')
        _settle(qapp, 4)
        _chrome(qapp, font_spec)
        _settle(qapp, 6)
        _assert_amber_line(dialog, "Another feature is already named 'Lid'")
        _assert_note_reaches_hfw(dialog)
    finally:
        _teardown(dialog)


# -- r1505_ follow-ups: OK copy, helper clash, order, stacked gap ----------------

def test_copy_names_the_ok_button_not_insert():
    host = _part()
    _guide(host, 'Run')
    note = PR.duplicate_name_note(host, 'Run')
    assert note.endswith(
        'OK will still add this run, so two features will share the name.')
    assert 'Insert' not in note


def test_helper_clash_says_the_run_adds_it():
    host = _part()
    _guide(host, 'Supply')
    _guide(host, 'Run_path')
    assert PR.duplicate_name_note(host, 'Run') == (
        "This run also adds 'Run_path' and 'Run_section'; 'Run_path' is "
        "already used (position 2, path). OK will still add this run, so "
        "two features will share the name.")


def test_bare_name_clash_keeps_the_plain_sentence():
    host = _part()
    _guide(host, 'Run')
    note = PR.duplicate_name_note(host, 'Run')
    assert note.startswith("Another feature is already named 'Run' "
                           "(position 1, path).")
    assert 'also adds' not in note


def test_several_clashes_list_by_position():
    host = _part()
    _guide(host, 'Run_section')
    _guide(host, 'Run')
    assert PR.duplicate_name_note(host, 'Run') == (
        "This run also adds 'Run_path' and 'Run_section'; these names are "
        "already used: 'Run_section' (position 1, path); 'Run' "
        "(position 2, path). OK will still add this run, so two features "
        "will share each name.")


def test_shared_note_orders_by_position_then_picked():
    host = _part()
    _guide(host, 'B')
    _guide(host, 'A')
    note = W.duplicate_name_note(
        host, ['A', 'C', 'B'], noun='thing', pending=[('C', 'sketch')])
    assert note == (
        "Other features already use these names: 'B' (position 1, path); "
        "'A' (position 2, path); 'C' (the picked sketch). OK will still "
        "add this thing, so two features will share each name.")


def test_stacked_no_occ_warnings_get_a_blank_line(window, qapp, monkeypatch):
    import kenforma.ui.product_planar_surface_dialog as SD
    _load(window, qapp, OPEN_SOURCE)
    # The unchecked state, the same on every box (with or without OCC).
    monkeypatch.setattr(SD, 'preflight_planar_surface_checked',
                        lambda *_a, **_k: ('', False))
    dialog = _open(window, qapp)
    try:
        _pick(dialog, qapp, 'lid')
        dialog._name.setText('Lid')
        _settle(qapp, 4)
        line = dialog.warning_line()
        first, gap, second = line.partition('\n\n')
        assert gap, line
        assert first.startswith("Another feature is already named 'Lid'")
        assert second.startswith("OpenCASCADE isn't installed"), line
        assert '<br><br>OpenCASCADE' in dialog._note.text()
        assert dialog._note.toolTip().endswith(
            SD.UNCHECKED_NOTE.format(sketch='Lid'))
        assert dialog._ok.isEnabled()
    finally:
        _teardown(dialog)
