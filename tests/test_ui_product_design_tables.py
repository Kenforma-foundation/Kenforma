"""
tests/test_ui_product_design_tables.py
=====================================
Design Table… on the Configuration dock. Display tier.

The kernel table is ``tests/test_part_design_table.py``. Source
writes are ``apply_design_table_source`` here, rerun through
``KenformaRunner.run_source``, then checked as table / active /
params / bbox_si — not string fragments of the buffer.

Display limits
--------------
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()`` of
the dialog backing store (``/tmp/ui_22_*.png``), not a GPU viewport
and not OCC HLR. Keyboard Tab / Shift+Tab / Esc use
``xdist_group real_display_focus``. Teardown is ``deleteLater`` on
the panel and any child dialog, same as
``tests/test_ui_configuration_panel.py``.
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QPushButton  # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_EXISTS,
    DEFAULT_CONFIGURATION_NAME,
    OVERRIDE_LENGTH_QUANTITY,
)
from kenforma.part.design_table import (                     # noqa: E402
    DESIGN_TABLE_NONFINITE,
    DESIGN_TABLE_UNIT_ONLY,
    parse_design_table,
)
from kenforma.runner import KenformaRunner                   # noqa: E402
from kenforma.ui.configuration_emit import (                 # noqa: E402
    STALE_SOURCE,
    TABLE_UNSUPPORTED,
    UNKNOWN_TABLE_TARGET,
    display_from_origin,
    extract_design_table_cell_sources,
    format_design_table_call,
    format_source_cell,
    header_tooltip,
    host_supports_design_table,
    serialized_design_table,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    ACTIVATE_LABEL,
    ADD_LABEL,
    DESIGN_TABLE_ASSEMBLY_TIP,
    DESIGN_TABLE_LABEL,
    LAST_GOOD_NOTE,
    PANEL_TITLE,
    ConfigurationPanel,
)
from kenforma.ui.design_table_dialog import (                 # noqa: E402
    STALE_DOCK,
    WRITE_REFUSED,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_B,
    chrome_tokens,
    contrast_ratio,
    current_theme,
    set_current_theme,
)
from kenforma.units import UnitSystem, degree, inch, meter, mm  # noqa: E402

pytestmark = pytest.mark.display


_CUBE_HOLE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(5.0 * mm, 5.0 * mm, name='O')
    sk.circle(o, radius=2.0 * mm, name='C')
    return sk

part.cut_extrude(hole_profile, depth=10.0 * mm, name='Hole')
"""

_NAMED_RELATIVE_SOURCE = """\
from pathlib import Path
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

_here = Path(__file__).resolve().parent
depth = float((_here / 'depth.txt').read_text()) * mm
side = 10.0 * mm
zero = 0.0 * mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=depth, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(5.0 * mm, 5.0 * mm, name='O')
    sk.circle(o, radius=2.0 * mm, name='C')
    return sk

part.cut_extrude(hole_profile, depth=depth, name='Hole')
"""

_CUBE_INCH_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=1.0 * inch, name='Pad')
"""

_PRECISE_MM_SOURCE = _CUBE_HOLE_SOURCE + """
part.design_table([
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', '1.23456789 mm', 'U'],
    ['Thin', 4.00001234 * mm, 'U'],
], active='Default')
"""

_PRECISE_INCH_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 1.0 * inch
zero = 0.0 * inch

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=1.0 * inch, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(0.5 * inch, 0.5 * inch, name='O')
    sk.circle(o, radius=0.2 * inch, name='C')
    return sk

part.cut_extrude(hole_profile, depth=1.0 * inch, name='Hole')

part.design_table([
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', '1.23456789 inch', 'U'],
    ['Thin', '0.123456789 inch', 'U'],
], active='Default')
"""

_PRECISE_M_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, meter

part = Part(
    name='block',
    units=UnitSystem('m', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 0.01 * meter
zero = 0.0 * meter

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=0.01 * meter, name='Pad')

@part.sketch(part.XY_plane, name='hole_profile')
def hole_profile(sk):
    o = sk.point(0.005 * meter, 0.005 * meter, name='O')
    sk.circle(o, radius=0.002 * meter, name='C')
    return sk

part.cut_extrude(hole_profile, depth=0.01 * meter, name='Hole')

part.design_table([
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', '0.00001234 m', 'U'],
    ['Thin', '0.0040001234 m', 'U'],
], active='Default')
"""

_SPARSE_STATE_SOURCE = _CUBE_HOLE_SOURCE + """
part.design_table([
    ['$CONFIGURATION', 'Pad.depth', '$STATE@Hole'],
    ['Default', '10.0 mm', ''],
    ['Thin', '4.0 mm', 'S'],
    ['Wide', '6.0 mm', None],
], active='Default')
"""

OLD_DEPTH_SI = 0.010
NEW_DEPTH_SI = 0.004


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    for child in p.findChildren(QDialog):
        child._ask_discard = lambda: True
        child.close()
        child.deleteLater()
    p.close()
    p.deleteLater()
    QApplication.processEvents()


def _cube(*, hole=True, thin=False):
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    if hole:
        @part.sketch(part.XY_plane, name='hole_profile')
        def hole_profile(sk):
            o = sk.point(5.0 * mm, 5.0 * mm, name='O')
            sk.circle(o, radius=2.0 * mm, name='C')
            return sk

        part.cut_extrude(hole_profile, depth=10.0 * mm, name='Hole')
    if thin:
        part.add_configuration('Thin')
        part.configure(
            'Thin',
            overrides={'Pad': {'depth': 4.0 * mm}},
            suppress=['Hole'] if hole else None,
        )
    return part


def _cube_inch():
    part = Part(
        units=UnitSystem(length=inch, angle=degree),
        name='config_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * inch
    side = 1.0 * inch

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=1.0 * inch, name='Pad')
    return part


def _bind_source_run(panel, held):
    """Bind the production Apply callback, not a preflight write shim."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.runner import run_editor_buffer

    held.setdefault('undo', [])
    held.setdefault('apply_calls', [])
    held.setdefault('writes', 0)

    class _Editor:
        def text(self):
            return held['text']

    class _Host:
        def __init__(self):
            self._editor = _Editor()
            self._configuration_panel = panel
            self._last_source_replace_error = None
            self._statusbar = type('_Status', (), {
                'show_error': staticmethod(lambda *_a, **_k: None),
            })()
            self._dirty = False
            self._file_path = held.get('file_path')
            self._warm_document_id = held.get('warm_document_id')
            self._mate_result = None

        def _make_cancel_callback(self):
            return None

        def _replace_feature_source(self, after, *, label):
            held['undo'].append(held['text'])
            held['text'] = after
            held['writes'] = held.get('writes', 0) + 1
            return True

        def _update_title(self):
            return None

        def _run_now_after_edit(self):
            path = getattr(self, '_file_path', None)
            result = run_editor_buffer(
                held['text'],
                file_path=None if path is None else str(path),
            )
            self._mate_result = result
            if not result.success or result.part is None:
                held['run_errors'] = list(result.errors or [])
                return
            held['part'] = result.part
            panel.load(result.part)

    host = _Host()
    held['host'] = host

    def apply_edit(edit):
        held['apply_calls'].append(edit)
        return KenformaMainWindow._apply_configuration_source(host, edit)

    panel.bind_source(lambda: held['text'])
    panel.bind_apply(apply_edit)
    return apply_edit


def _undo_source(panel, held) -> bool:
    stack = held.get('undo') or []
    if not stack:
        return False
    prev = stack.pop()
    result = KenformaRunner().run_source(prev)
    if not result.success or result.part is None:
        return False
    held['text'] = prev
    held['part'] = result.part
    panel.load(result.part)
    return True


def _shot(widget, name: str) -> str:
    widget.show()
    widget.raise_()
    QApplication.processEvents()
    path = f'/tmp/ui_22_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


def _assert_thin_geometry(part):
    assert part.active_configuration == 'Thin'
    emitted = part.design_table()
    assert emitted['active'] == 'Thin'
    assert 'Pad.depth' in emitted['headers']
    assert '$STATE@Hole' in emitted['headers']
    names = [row[0] for row in emitted['rows']]
    assert 'Thin' in names
    assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
        NEW_DEPTH_SI)
    assert part.get_feature('Hole').suppressed is True
    _lo, hi = part.bbox_si()
    assert hi[2] == pytest.approx(NEW_DEPTH_SI)


def _assert_default_geometry(part):
    assert part.active_configuration == DEFAULT_CONFIGURATION_NAME
    assert part.get_feature('Pad').params['depth_si'] == pytest.approx(
        OLD_DEPTH_SI)
    assert part.get_feature('Hole').suppressed is False
    _lo, hi = part.bbox_si()
    assert hi[2] == pytest.approx(OLD_DEPTH_SI)


def _run_bound(panel, source):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    held = {'text': source, 'part': result.part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(result.part)
    return held


def _override_fragments(source: str) -> dict:
    extracted = extract_design_table_cell_sources(source)
    assert extracted is not None
    headers, rows, _active = extracted
    out = {}
    for row in rows:
        if not row:
            continue
        name = (display_from_origin(row[0]) or '').strip()
        for index, header in enumerate(headers):
            if index == 0 or not header or index >= len(row):
                continue
            out[(name, header)] = row[index]
    return out


def _fill_thin_table(dlg, *, active='Thin'):
    assert dlg.add_column('Pad.depth') is True
    assert dlg.add_column('$STATE@Hole') is True
    assert dlg.add_variant('Thin') is True
    assert dlg.set_cell_by_header(0, 'Pad.depth', '10.0 mm')
    assert dlg.set_cell_by_header(0, '$STATE@Hole', 'U')
    assert dlg.set_cell_by_header(1, 'Pad.depth', '4.0 mm')
    assert dlg.set_cell_by_header(1, '$STATE@Hole', 'S')
    assert dlg.set_active(active) is True


@pytest.mark.xdist_group('real_display_focus')
def test_live_dock_opens_table(panel):
    """Design Table… is on the dock controls and opens a typed grid."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part}
    _bind_source_run(panel, held)
    panel.load(part)
    assert host_supports_design_table(part) is True
    assert panel._table_btn.isEnabled() is True
    assert panel._table_btn.text() == DESIGN_TABLE_LABEL
    assert panel.context_menu_labels() == (ACTIVATE_LABEL, ADD_LABEL)
    live = [act.text() for act in panel.live_context_menu().actions()]
    assert live[:2] == [ACTIVATE_LABEL, ADD_LABEL]
    assert DESIGN_TABLE_LABEL in live
    dlg = panel.open_design_table()
    assert dlg is not None
    assert dlg.is_unsupported is False
    assert dlg.headers()[0] == '$CONFIGURATION'
    assert DEFAULT_CONFIGURATION_NAME in dlg.variant_names()
    tip = dlg._grid.horizontalHeaderItem(0).toolTip()
    assert tip == header_tooltip('$CONFIGURATION')
    _fill_thin_table(dlg)
    depth_col = list(dlg.headers()).index('Pad.depth')
    state_col = list(dlg.headers()).index('$STATE@Hole')
    assert dlg._grid.horizontalHeaderItem(depth_col).toolTip() == header_tooltip(
        'Pad.depth')
    assert dlg._grid.horizontalHeaderItem(state_col).toolTip() == header_tooltip(
        '$STATE@Hole')
    dlg.show()
    QApplication.processEvents()
    dlg.focus_cell(0, 0)
    QApplication.processEvents()
    assert dlg._grid.currentRow() == 0
    assert dlg._grid.currentColumn() == 0
    QTest.keyClick(dlg._grid, Qt.Key.Key_Tab)
    QApplication.processEvents()
    if dlg._grid.currentColumn() != 1:
        QTest.keyClick(dlg._grid.viewport(), Qt.Key.Key_Tab)
        QApplication.processEvents()
    assert dlg._grid.currentColumn() == 1
    QTest.keyClick(dlg._grid, Qt.Key.Key_Backtab)
    QApplication.processEvents()
    if dlg._grid.currentColumn() != 0:
        QTest.keyClick(
            dlg._grid, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        QApplication.processEvents()
    assert dlg._grid.currentColumn() == 0
    _shot(dlg, 'normal')
    dlg._ask_discard = lambda: True
    dlg.close()


def test_two_variants_and_supported_cells_rebuild(panel):
    """Default + Thin, Pad.depth and $STATE@Hole, rerun matches geometry."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    before = held['text']
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    preview = dlg.preview_text()
    assert 'Thin' in preview
    assert 'Affected' in preview
    _shot(dlg, 'diff_preview')
    assert dlg.commit() is True
    assert held['text'] != before
    assert 'part.design_table(' in held['text']
    _assert_thin_geometry(held['part'])
    table = held['part'].design_table()
    assert table['active'] == 'Thin'
    assert held['part'].configurations[0] == DEFAULT_CONFIGURATION_NAME
    assert 'Thin' in held['part'].configurations


def test_active_variant(panel):
    """The dialog's Active combo is the live row after rerun."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    dlg = panel.open_design_table()
    _fill_thin_table(dlg, active=DEFAULT_CONFIGURATION_NAME)
    assert dlg.active_name() == DEFAULT_CONFIGURATION_NAME
    assert dlg.commit() is True
    result_part = held['part']
    _assert_default_geometry(result_part)
    assert result_part.design_table()['active'] == DEFAULT_CONFIGURATION_NAME
    assert 'Thin' in result_part.configurations
    assert result_part.resolved_param(
        'Pad', 'depth', config='Thin') == pytest.approx(NEW_DEPTH_SI)

    dlg2 = panel.open_design_table()
    assert 'Thin' in dlg2.variant_names()
    assert 'Pad.depth' in dlg2.headers()
    assert dlg2.set_active('Thin') is True
    assert dlg2.commit() is True
    _assert_thin_geometry(held['part'])


def test_invalid_cell_and_failed_activation_atomic(panel):
    """Bad cells, stale source, and a failed apply leave source + target."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    before = held['text']
    _assert_default_geometry(part)

    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    # Duplicate variant name.
    dlg.set_cell(1, 0, DEFAULT_CONFIGURATION_NAME)
    assert dlg.commit() is False
    assert dlg.last_error == CONFIGURATION_EXISTS.format(
        name=DEFAULT_CONFIGURATION_NAME)
    assert held['text'] == before
    _assert_default_geometry(part)
    _shot(dlg, 'error')

    dlg.set_cell(1, 0, 'Thin')
    assert dlg.add_column('Missing.depth') is True
    assert dlg.set_cell_by_header(1, 'Missing.depth', '1.0 mm')
    assert dlg.commit() is False
    assert dlg.last_error == UNKNOWN_TABLE_TARGET.format(target='Missing')
    assert held['text'] == before
    _assert_default_geometry(part)

    dlg.set_cell_by_header(1, 'Missing.depth', '')
    assert dlg.set_cell_by_header(1, 'Pad.depth', 'nan mm')
    assert dlg.commit() is False
    assert dlg.last_error == DESIGN_TABLE_NONFINITE.format(value='nan mm')
    assert held['text'] == before
    _assert_default_geometry(part)

    dlg.set_cell_by_header(1, 'Pad.depth', 'mm 3')
    assert dlg.commit() is False
    assert dlg.last_error == DESIGN_TABLE_UNIT_ONLY.format(value='mm 3')
    assert held['text'] == before
    _assert_default_geometry(part)

    dlg.set_cell_by_header(1, 'Pad.depth', '4.0 mm')
    held['text'] = held['text'] + '\n# edited while open\n'
    stale_text = held['text']
    assert dlg.commit() is False
    assert dlg.last_error == STALE_SOURCE
    assert held['text'] == stale_text
    _assert_default_geometry(part)
    dlg._ask_discard = lambda: True
    dlg.close()

    # Restore the bound source and refuse a failed apply_edit.
    held['text'] = before
    panel.load(part)
    refused = panel.open_design_table()
    _fill_thin_table(refused)

    def boom(_edit):
        return False

    refused._apply_edit = boom
    assert refused.commit() is False
    assert refused.last_error == WRITE_REFUSED
    assert held['text'] == before
    _assert_default_geometry(part)
    refused._ask_discard = lambda: True
    refused.close()

    # In-memory apply: kernel activation rollback stays authoritative.
    live = _cube()
    panel.bind_source(None)
    panel.bind_apply(None)
    panel.load(live)
    memory = panel.open_design_table()
    _fill_thin_table(memory)
    original = live._rebuild_face_registry
    fired = {'n': 0}
    history_before = tuple(getattr(live, 'undo_history', ()) or ())

    def once(*args, **kwargs):
        if fired['n'] == 0:
            fired['n'] += 1
            live._rebuild_face_registry = original
            raise RuntimeError('activation failed')
        return original(*args, **kwargs)

    live._rebuild_face_registry = once
    try:
        assert memory.commit() is False
        assert memory.last_error == 'activation failed'
        assert fired['n'] == 1
        _assert_default_geometry(live)
        assert live.active_configuration == DEFAULT_CONFIGURATION_NAME
        assert 'Thin' not in live.configurations
        assert tuple(getattr(live, 'undo_history', ()) or ()) == history_before
        assert 'apply design table' not in (
            getattr(live, 'undo_history', ()) or ())
    finally:
        live._rebuild_face_registry = original
        memory._ask_discard = lambda: True
        memory.close()

    # Last-good (stale dock) does not open a table.
    panel.load(part)
    panel.mark_last_good()
    assert panel._header.text() == f'{PANEL_TITLE}  ·  {LAST_GOOD_NOTE}'
    assert panel.open_design_table() is None
    assert panel._caption.text() == STALE_DOCK
    assert held['text'] == before


def _reject_length_cell(panel, source, part, cell):
    """Apply a bad Pad.depth cell through the production callback."""
    held = {'text': source, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    before = held['text']
    history_before = tuple(held['undo'])
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    assert dlg.set_cell_by_header(1, 'Pad.depth', cell)
    held['apply_calls'].clear()
    held['writes'] = 0
    ok = dlg.commit()
    return held, before, history_before, dlg, ok


@pytest.mark.xdist_group('real_display_focus')
def test_unitless_public_length_rejected_before_write(panel):
    """A1: bare '4' is not a length Quantity; Apply does not write."""
    part = _cube()
    held, before, history_before, dlg, ok = _reject_length_cell(
        panel, _CUBE_HOLE_SOURCE, part, '4')
    assert ok is False
    assert dlg.committed is False
    assert dlg.last_error == OVERRIDE_LENGTH_QUANTITY.format(
        param='depth', got='int')
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    assert held['text'] == before
    assert tuple(held['undo']) == history_before
    _assert_default_geometry(part)
    dlg._ask_discard = lambda: True
    dlg.close()


@pytest.mark.xdist_group('real_display_focus')
def test_incompatible_unit_public_length_rejected_before_write(panel):
    """A1: '4 kg' is a Quantity, but not a length; Apply does not write."""
    part = _cube()
    held, before, history_before, dlg, ok = _reject_length_cell(
        panel, _CUBE_HOLE_SOURCE, part, '4 kg')
    assert ok is False
    assert dlg.committed is False
    assert dlg.last_error == OVERRIDE_LENGTH_QUANTITY.format(
        param='depth', got='kg')
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    assert held['text'] == before
    assert tuple(held['undo']) == history_before
    _assert_default_geometry(part)
    dlg._ask_discard = lambda: True
    dlg.close()


@pytest.mark.xdist_group('real_display_focus')
def test_rejected_length_leaves_source_and_undo_unchanged(panel):
    """A1: a rejected length leaves buffer, target, and undo untouched."""
    part = _cube()
    held, before, history_before, dlg, ok = _reject_length_cell(
        panel, _CUBE_HOLE_SOURCE, part, '4 kg')
    assert ok is False
    assert dlg.committed is False
    assert held['text'] == before
    assert '4 kg' not in held['text']
    assert 'design_table' not in held['text']
    assert tuple(held['undo']) == history_before == ()
    assert held['writes'] == 0
    assert held['apply_calls'] == []
    assert held['part'] is part
    _assert_default_geometry(held['part'])
    _assert_default_geometry(part)
    dlg._ask_discard = lambda: True
    dlg.close()


def test_named_document_relative_dependency_apply(panel, tmp_path):
    """Saved-document Apply resolves relative deps against the file path."""
    project = tmp_path / 'project'
    project.mkdir()
    doc = project / 'doc.kenforma'
    (project / 'depth.txt').write_text('10.0\n', encoding='utf-8')
    doc.write_text(_NAMED_RELATIVE_SOURCE, encoding='utf-8')
    result = KenformaRunner().run(str(doc))
    assert result.success and result.part is not None, list(result.errors or [])
    held = {
        'text': _NAMED_RELATIVE_SOURCE,
        'part': result.part,
        'undo': [],
        'file_path': doc,
    }
    _bind_source_run(panel, held)
    panel.load(result.part)
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    assert dlg.commit() is True, dlg.last_error
    _assert_thin_geometry(held['part'])
    dlg._ask_discard = lambda: True
    dlg.close()


def test_rebuild_failure_is_apply_failure(panel):
    """A rebuild that fails after a successful preflight is Apply failure."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    host = held['host']

    def boom():
        host._mate_result = type('_Run', (), {
            'success': False,
            'errors': ['rebuild failed'],
            'part': None,
        })()
        held['run_errors'] = ['rebuild failed']

    host._run_now_after_edit = boom
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is False
    assert dlg.committed is False
    assert held['apply_calls'] != []
    assert held['writes'] == 1
    assert dlg.last_error == WRITE_REFUSED
    assert panel._caption.text() == 'rebuild failed'
    dlg._ask_discard = lambda: True
    dlg.close()


@pytest.mark.xdist_group('real_display_focus')
def test_cancel_single_undo(panel):
    """Esc / Cancel leave the file; Apply is one document undo."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    before = held['text']
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    dlg._ask_discard = lambda: True
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert dlg.committed is False
    assert held['text'] == before
    _assert_default_geometry(part)
    dlg.close()

    cancelled = panel.open_design_table()
    _fill_thin_table(cancelled)
    cancelled._ask_discard = lambda: True
    cancelled.reject()
    assert cancelled.committed is False
    assert held['text'] == before
    cancelled.close()

    applied = panel.open_design_table()
    _fill_thin_table(applied)
    assert applied.commit() is True
    assert len(held['undo']) == 1
    _assert_thin_geometry(held['part'])
    assert _undo_source(panel, held) is True
    assert held['text'] == before
    _assert_default_geometry(held['part'])
    assert held.get('undo') == []


def test_existing_assembly_activation(panel):
    """Assembly Add… / Activate stay; Design Table… explains the gap."""
    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    asm.add_configuration('Collapsed')
    assert host_supports_design_table(asm) is False
    panel.load(asm)
    assert panel.row_names() == (DEFAULT_CONFIGURATION_NAME, 'Collapsed')
    assert panel._table_btn.isEnabled() is True
    assert panel._table_btn.toolTip() == DESIGN_TABLE_ASSEMBLY_TIP
    dlg = panel.open_design_table()
    assert dlg is not None
    assert dlg.is_unsupported is True
    assert dlg.unsupported_message == TABLE_UNSUPPORTED
    assert dlg.commit() is False
    dlg.close()

    row = panel.row_item('Collapsed')
    assert row is not None
    panel._on_item_double_clicked(row, 0)
    assert asm.active_configuration == 'Collapsed'
    assert panel.is_row_bold('Collapsed')

    panel.begin_add()
    panel._name_edit.setText('Wide')
    assert panel.commit_add() is True
    assert 'Wide' in asm.configurations
    assert panel.row_names()[-1] == 'Wide'


def test_name_columns_stay_string_literals(panel):
    """HIGH-1: '01' / 's' / 'true' stay those names after Apply."""
    headers = ['$CONFIGURATION', 'Pad.depth']
    rows = [
        ['Default', '10 mm'],
        ['01', '4 mm'],
        ['s', '5 mm'],
        ['true', '6 mm'],
    ]
    assert format_source_cell('01', kind='name') == "'01'"
    assert format_source_cell('s', kind='name') == "'s'"
    assert format_source_cell('true', kind='name') == "'true'"
    assert format_source_cell('s', kind='state') == "'S'"
    assert format_source_cell('true', kind='state') == "'S'"
    call = format_design_table_call(
        'part', headers, rows, active='01')
    assert '4 * mm' not in call
    assert "'01'" in call
    assert "'s'" in call
    assert "'true'" in call
    assert "active='01'" in call
    preview = parse_design_table([headers, *rows], active='01')
    generated = parse_design_table(
        serialized_design_table(headers, rows), active='01')
    names = ['Default', '01', 's', 'true']
    assert [row['name'] for row in preview['rows']] == names
    assert [row['name'] for row in generated['rows']] == names
    assert preview['active'] == generated['active'] == '01'

    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    dlg = panel.open_design_table()
    assert dlg.add_column('Pad.depth') is True
    assert dlg.set_cell_by_header(0, 'Pad.depth', '10 mm')
    for name, depth in (('01', '4 mm'), ('s', '5 mm'), ('true', '6 mm')):
        assert dlg.add_variant(name) is True
        row = list(dlg.variant_names()).index(name)
        assert dlg.set_cell_by_header(row, 'Pad.depth', depth)
    assert dlg.set_active('01') is True
    assert dlg.commit() is True, dlg.last_error
    result = held['part']
    assert result.active_configuration == '01'
    assert result.configurations == (
        DEFAULT_CONFIGURATION_NAME, '01', 's', 'true')
    table = result.design_table()
    assert [row[0] for row in table['rows']] == [
        DEFAULT_CONFIGURATION_NAME, '01', 's', 'true']
    assert table['active'] == '01'
    source = held['text']
    assert "'01'" in source
    assert "'s'" in source
    assert "'true'" in source
    assert 'True' not in source.split('design_table', 1)[-1].split(
        'active=', 1)[0]


def test_quantity_strings_on_inch_only_document(panel):
    """HIGH-2: '4 mm' is a string; an inch-only file does not NameError."""
    assert format_source_cell('4 mm', kind='param') == "'4 mm'"
    call = format_design_table_call(
        'part',
        ['$CONFIGURATION', 'Pad.depth'],
        [['Default', '1 inch'], ['Thin', '4 mm']],
        active='Thin',
    )
    assert "'4 mm'" in call
    assert '4 * mm' not in call
    assert 'import' not in call

    part = _cube_inch()
    held = {'text': _CUBE_INCH_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    assert ' mm' not in held['text']
    dlg = panel.open_design_table()
    assert dlg.add_column('Pad.depth') is True
    assert dlg.add_variant('Thin') is True
    assert dlg.set_cell_by_header(0, 'Pad.depth', '1.0 inch')
    assert dlg.set_cell_by_header(1, 'Pad.depth', '4 mm')
    assert dlg.set_active('Thin') is True
    assert dlg.commit() is True, dlg.last_error
    source = held['text']
    assert '4 * mm' not in source
    assert "'4 mm'" in source
    units_line = [
        line for line in source.splitlines()
        if 'from kenforma.units import' in line]
    assert units_line
    assert 'mm' not in units_line[0].split('import', 1)[1]
    result = held['part']
    assert result.active_configuration == 'Thin'
    assert result.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)


@pytest.mark.xdist_group('real_display_focus')
def test_dirty_close_asks_before_discard(panel):
    """Esc / close on a dirty table consults the discard prompt."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(part)
    before = held['text']
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    assert dlg.is_dirty() is True
    asked = []
    dlg._ask_discard = lambda: asked.append('stay') or 'stay'
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert asked == ['stay']
    assert dlg.isVisible() is True
    assert dlg.committed is False
    assert held['text'] == before

    asked.clear()
    dlg._ask_discard = lambda: asked.append('discard') or 'discard'
    dlg.close()
    QApplication.processEvents()
    assert asked == ['discard']
    assert dlg.committed is False
    assert held['text'] == before
    assert dlg.isVisible() is False


@pytest.mark.xdist_group('real_display_focus')
def test_tab_leaves_grid_at_edges(panel):
    """Tab / Shift+Tab leave the grid instead of wrapping."""
    part = _cube()
    held = {'text': _CUBE_HOLE_SOURCE, 'part': part}
    _bind_source_run(panel, held)
    panel.load(part)
    dlg = panel.open_design_table()
    _fill_thin_table(dlg)
    dlg.show()
    QApplication.processEvents()
    last_row = dlg._grid.rowCount() - 1
    last_col = dlg._grid.columnCount() - 1
    dlg.focus_cell(last_row, last_col)
    QApplication.processEvents()
    assert dlg._move_cell(1) is False
    assert dlg._grid.currentRow() == last_row
    assert dlg._grid.currentColumn() == last_col
    dlg.focus_cell(0, 0)
    QApplication.processEvents()
    assert dlg._move_cell(-1) is False
    assert dlg._grid.currentRow() == 0
    assert dlg._grid.currentColumn() == 0
    dlg.focus_cell(last_row, last_col)
    QApplication.processEvents()
    QTest.keyClick(dlg._grid, Qt.Key.Key_Tab)
    QApplication.processEvents()
    if dlg._grid.hasFocus() and dlg._grid.currentColumn() == 0:
        QTest.keyClick(dlg._grid.viewport(), Qt.Key.Key_Tab)
        QApplication.processEvents()
    assert dlg._grid.currentRow() == last_row
    assert dlg._grid.currentColumn() == last_col
    assert dlg._active.hasFocus() or not dlg._grid.hasFocus()

    dlg.focus_cell(0, 0)
    QApplication.processEvents()
    QTest.keyClick(dlg._grid, Qt.Key.Key_Backtab)
    QApplication.processEvents()
    if dlg._grid.currentRow() == last_row and dlg._grid.currentColumn() == last_col:
        QTest.keyClick(
            dlg._grid, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        QApplication.processEvents()
    assert dlg._grid.currentRow() == 0
    assert dlg._grid.currentColumn() == 0
    dlg._ask_discard = lambda: True
    dlg.close()


def test_palette_b_button_hover_contrast(panel):
    """Palette B hover text on dock / table buttons is at least 4.5:1."""
    tokens = chrome_tokens(PALETTE_B)
    assert contrast_ratio(
        tokens['button_hover_fg'], tokens['button_hover_bg']) >= 4.5
    previous = current_theme()
    extra = None
    dlg = None
    try:
        set_current_theme(PALETTE_B, settings=None)
        extra = ConfigurationPanel()
        extra.load(_cube())
        qss = extra._table_btn.styleSheet()
        assert tokens['button_hover_fg'] in qss
        assert tokens['button_hover_bg'] in qss
        dlg = extra.open_design_table()
        add = dlg.findChild(QPushButton, 'designTableAddVariant')
        assert add is not None
        assert tokens['button_hover_fg'] in add.styleSheet()
        assert tokens['button_hover_bg'] in add.styleSheet()
    finally:
        if dlg is not None:
            dlg._ask_discard = lambda: True
            dlg.close()
            dlg.deleteLater()
        if extra is not None:
            extra.close()
            extra.deleteLater()
        set_current_theme(previous, settings=None)
        QApplication.processEvents()


@pytest.mark.parametrize('source,rounded', [
    (_PRECISE_MM_SOURCE, '1.2346 mm'),
    (_PRECISE_INCH_SOURCE, '1.2346 inch'),
    (_PRECISE_M_SOURCE, '0.0 m'),
])
def test_unedited_overrides_keep_source_precision(panel, source, rounded):
    """Open/Apply does not round overrides; an unrelated edit leaves them."""
    from kenforma.ui.configuration_emit import format_display_cell

    assert format_display_cell(1.23456789 * mm) == '1.23456789 mm'
    assert format_display_cell(0.00001234 * meter) != '0.0 m'

    held = _run_bound(panel, source)
    before = _override_fragments(held['text'])
    dlg = panel.open_design_table()
    default_row = list(dlg.variant_names()).index(DEFAULT_CONFIGURATION_NAME)
    depth_col = list(dlg.headers()).index('Pad.depth')
    shown = dlg.cell_text(default_row, depth_col)
    assert shown == display_from_origin(before[(
        DEFAULT_CONFIGURATION_NAME, 'Pad.depth')])
    assert shown != rounded
    assert dlg.commit() is True, dlg.last_error
    assert _override_fragments(held['text']) == before

    dlg2 = panel.open_design_table()
    thin_row = list(dlg2.variant_names()).index('Thin')
    assert dlg2.set_cell_by_header(thin_row, '$STATE@Hole', 'S')
    assert dlg2.commit() is True, dlg2.last_error
    edited = _override_fragments(held['text'])
    for key, fragment in before.items():
        if key == ('Thin', '$STATE@Hole'):
            continue
        assert edited[key] == fragment, key
    assert edited[('Thin', '$STATE@Hole')] != before[('Thin', '$STATE@Hole')]


def test_sparse_state_reopen_apply_no_edits(panel):
    """Blank '' / None $STATE cells Apply with no edits."""
    from kenforma.ui.configuration_emit import format_display_cell

    assert format_display_cell(None) == ''
    assert display_from_origin('None') == ''
    assert display_from_origin("''") == ''

    held = _run_bound(panel, _SPARSE_STATE_SOURCE)
    dlg = panel.open_design_table()
    state_col = list(dlg.headers()).index('$STATE@Hole')
    default_row = list(dlg.variant_names()).index(DEFAULT_CONFIGURATION_NAME)
    wide_row = list(dlg.variant_names()).index('Wide')
    assert dlg.cell_text(default_row, state_col) == ''
    assert dlg.cell_text(wide_row, state_col) == ''
    before = _override_fragments(held['text'])
    assert dlg.commit() is True, dlg.last_error
    after = _override_fragments(held['text'])
    assert after[('Default', '$STATE@Hole')] == before[('Default', '$STATE@Hole')]
    assert after[('Wide', '$STATE@Hole')] == before[('Wide', '$STATE@Hole')]
    assert after[('Thin', '$STATE@Hole')] == before[('Thin', '$STATE@Hole')]
    assert after[('Default', '$STATE@Hole')] == "''"
    assert after[('Wide', '$STATE@Hole')] == 'None'


def test_sparse_state_mixed_edits_keep_blank_cells(panel):
    """Editing a param leaves unedited '' and None $STATE cells exact."""
    held = _run_bound(panel, _SPARSE_STATE_SOURCE)
    before = _override_fragments(held['text'])
    dlg = panel.open_design_table()
    thin_row = list(dlg.variant_names()).index('Thin')
    assert dlg.set_cell_by_header(thin_row, 'Pad.depth', '5.0 mm')
    assert dlg.commit() is True, dlg.last_error
    edited = _override_fragments(held['text'])
    assert edited[('Default', '$STATE@Hole')] == before[('Default', '$STATE@Hole')] == "''"
    assert edited[('Wide', '$STATE@Hole')] == before[('Wide', '$STATE@Hole')] == 'None'
    assert edited[('Thin', '$STATE@Hole')] == before[('Thin', '$STATE@Hole')]
    assert edited[('Default', 'Pad.depth')] == before[('Default', 'Pad.depth')]
    assert edited[('Thin', 'Pad.depth')] != before[('Thin', 'Pad.depth')]
