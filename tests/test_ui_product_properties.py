"""
tests/test_ui_product_properties.py
==================================
Part Properties… on the Configuration dock. Display tier.

Length/angle add and update through the existing dock bind_apply
callback. The kernel table and link solve are
``tests/test_part_prop_link.py``. This file does not edit that
module, the palette, or the save format.

Display limits
--------------
``QT_QPA_PLATFORM=offscreen``. Screenshots are ``widget.grab()``
(``/tmp/ui_13_x_*.png``), not a GPU viewport. Keyboard Tab / Esc
use ``xdist_group real_display_focus``.
"""

from __future__ import annotations

import math
import os

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog            # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.runner import KenformaRunner                   # noqa: E402
from kenforma.solver import ConstraintSolver                 # noqa: E402
from kenforma.ui.configuration_panel import (                # noqa: E402
    ACTIVATE_LABEL,
    ADD_LABEL,
    ConfigurationPanel,
)
from kenforma.ui.picking import Refusal                      # noqa: E402
from kenforma.ui.product_properties import (                 # noqa: E402
    apply_part_properties_source,
    preview_part_properties,
)
from kenforma.ui.product_properties_dialog import (          # noqa: E402
    ProductPropertiesDialog,
)
from kenforma.ui.theme import (                              # noqa: E402
    PALETTE_B,
    chrome_tokens,
    contrast_ratio,
)
from kenforma.units import UnitSystem, degree, inch, mm      # noqa: E402

pytestmark = pytest.mark.display


_LINKED_WIDTH_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(zero, zero, name='A')
    b = sk.point(10.0 * mm, zero, name='B')
    line = sk.line(a, b, name='AB')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.distance(a, b) == part.prop('Width'),
    )
    return sk

profile()
"""

_LENGTH_ANGLE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
part.set_prop('Tilt', 45.0 * degree)
"""

_INCH_ONLY_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 1.0 * inch)
"""

_ALIASED_INCH_AS_MM_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch as mm

part = Part(
    name='block',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 1.0 * mm)
"""

_DYNAMIC_NAME_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
prop_name = 'Width'
part.set_prop(prop_name, 20.0 * mm)
"""

_SMALL_LENGTH_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 0.00001 * mm)
"""

_SMALL_ANGLE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, radian

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Tilt', 0.00001 * radian)
"""

_YARD_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm, yard

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Span', 1 * yard)
part.set_prop('Width', 20.0 * mm)
"""

_REBOUND_MM_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
mm = inch
part.set_prop('Width', 20.0 * mm)
"""

_REBIND_IF_TRUE_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
if True: mm = inch
part.set_prop('Width', 20.0 * mm)
"""

_REBIND_FOR_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
for mm in (inch,): pass
part.set_prop('Width', 20.0 * mm)
"""

_REBIND_WITH_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
x = type('x', (), {'__enter__': lambda s: inch, '__exit__': lambda *a: False})()
with x as mm: pass
part.set_prop('Width', 20.0 * mm)
"""

_REBIND_WALRUS_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
(mm := inch)
part.set_prop('Width', 20.0 * mm)
"""

_REBIND_DEF_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
def mm():
    return None
"""

_NESTED_ALIAS_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
def _helper():
    from kenforma.units import inch as mm
    return mm
"""

_STAR_IMPORT_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import *

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
part.set_prop('Width', 20.0 * mm)
"""

_NON_ASCII_SOURCE = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

Café = Part(
    name='幅',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
Café.set_prop('Width', 20.0 * mm)
"""

_NON_ASCII_AFTER = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

Café = Part(
    name='幅',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
Café.set_prop('Width', 35.0 * mm)
"""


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


def _bind_source_run(panel, held):
    """Bind the production Apply callback, not a live-object shim."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.runner import run_editor_buffer

    held.setdefault('undo', [])
    held.setdefault('apply_calls', [])
    held.setdefault('writes', 0)
    held.setdefault('saved', False)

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
            held['undo_label'] = label
            return True

        def _update_title(self):
            return None

        def save(self):
            held['saved'] = True
            return True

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


def _run_bound(panel, source):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    held = {'text': source, 'part': result.part, 'undo': []}
    _bind_source_run(panel, held)
    panel.load(result.part)
    return held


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
    path = f'/tmp/ui_13_x_{name}.png'
    grabbed = widget.grab()
    assert not grabbed.isNull(), f'grab() was null for {name}'
    assert grabbed.save(path), f'failed to write {path}'
    assert os.path.isfile(path)
    return path


def _present(widget) -> None:
    widget.show()
    widget.raise_()
    widget.activateWindow()
    QApplication.processEvents()
    assert QTest.qWaitForWindowActive(widget, 2000)


def _wait_has_focus(widget, timeout_ms: int = 2000, *, descendants: bool = False) -> None:
    elapsed = 0
    step = 50
    while elapsed <= timeout_ms:
        QApplication.processEvents()
        got = QApplication.focusWidget()
        if widget.hasFocus() or got is widget:
            return
        if descendants and got is not None:
            try:
                if widget.isAncestorOf(got):
                    return
            except RuntimeError:
                pass
        QTest.qWait(step)
        elapsed += step
    got = QApplication.focusWidget()
    got_name = type(got).__name__ if got is not None else None
    raise AssertionError(
        f'{type(widget).__name__} did not receive focus (got {got_name})')


def _profile_sketch(part):
    for node in part.features:
        if getattr(node, 'kind', None) == 'sketch':
            return (getattr(node, 'params', None) or {}).get('sketch')
    return None


def _solved_b(part):
    sketch = _profile_sketch(part)
    assert sketch is not None
    result = ConstraintSolver().solve(sketch)
    assert result.converged, result.summary()
    return result.positions['B']


def test_configuration_dock_opens_part_properties_without_palette(panel):
    """Part Properties… is on the dock overflow and context menu."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    assert panel._overflow_btn.isEnabled() is True
    assert panel._overflow_btn.accessibleName() == 'Part Properties…'
    overflow = [act.text() for act in panel.overflow_menu().actions()]
    assert overflow == ['Part Properties…']
    assert panel.context_menu_labels() == (ACTIVATE_LABEL, ADD_LABEL)
    live = [act.text() for act in panel.live_context_menu().actions()]
    assert live[:2] == [ACTIVATE_LABEL, ADD_LABEL]
    assert 'Design Table…' in live
    assert 'Part Properties…' in live
    dlg = panel.open_part_properties()
    assert dlg is not None
    assert isinstance(dlg, ProductPropertiesDialog)
    assert dlg.windowTitle() == 'Part Properties'
    assert dlg.headers() == ('Name', 'Type', 'Value', 'Units', 'Current')
    dlg._ask_discard = lambda: True
    dlg.close()
    assert held['text'] == _LENGTH_ANGLE_SOURCE


def test_properties_disabled_for_assembly_stale_unbound(panel):
    """Non-Part, last-good, and missing bind do not mutate a live object."""
    asm = Assembly(
        name='stack',
        units=UnitSystem(length=mm, angle=degree),
    )
    panel.load(asm)
    assert panel._overflow_btn.isEnabled() is False
    assert panel._overflow_btn.toolTip() == (
        'Part properties are available on parts only. '
        'Add… and Activate still work on this assembly.'
    )
    assert panel.open_part_properties() is None
    live = panel.live_context_menu()
    props = [act for act in live.actions() if act.text() == 'Part Properties…']
    assert props and props[0].isEnabled() is False

    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    before = held['text']
    panel.mark_last_good()
    assert panel._overflow_btn.isEnabled() is False
    assert 'Last good run' in panel._overflow_btn.toolTip()
    assert panel.open_part_properties() is None
    assert held['text'] == before
    assert held['apply_calls'] == []

    panel.bind_source(None)
    panel.bind_apply(None)
    panel.load(held['part'])
    assert panel._overflow_btn.isEnabled() is False
    assert panel._overflow_btn.toolTip() == (
        'Part Properties… needs the editor source and Apply binding. '
        'It will not change a live evaluated object.'
    )
    assert panel.open_part_properties() is None
    assert held['part'].prop('Width').to(mm).magnitude == pytest.approx(20.0)


@pytest.mark.xdist_group('real_display_focus')
def test_narrow_panel_and_keyboard_focus(panel):
    """⋯ overflow stays usable at 220 px; Tab moves in the table."""
    tokens = chrome_tokens()
    assert contrast_ratio(tokens['text'], tokens['surface']) >= 4.5
    hover = chrome_tokens(PALETTE_B)
    assert contrast_ratio(
        hover['button_hover_fg'], hover['button_hover_bg']) >= 4.5

    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    panel.setFixedWidth(220)
    _present(panel)
    _shot(panel, 'dock_narrow')
    assert panel._overflow_btn.isVisible() is True
    assert panel._overflow_btn.width() <= 48
    assert panel.width() == 220
    panel._overflow_btn.setFocus()
    _wait_has_focus(panel._overflow_btn)
    assert panel._overflow_btn.hasFocus()

    dlg = panel.open_part_properties()
    _present(dlg)
    _shot(dlg, 'table')
    dlg.focus_cell(0, 0)
    _wait_has_focus(dlg._grid, descendants=True)
    _shot(dlg, 'focus')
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
    dlg._ask_discard = lambda: True
    dlg.close()
    assert held['writes'] == 0


def test_property_table_reads_existing_length_angle_and_units(panel):
    """The grid lists property_table() length, angle, and units."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    dlg = panel.open_part_properties()
    names = [dlg.cell_text(r, 0) for r in range(dlg.row_count())]
    assert names == ['Width', 'Tilt']
    assert dlg.cell_text(0, 1) == 'Length'
    assert dlg.cell_text(1, 1) == 'Angle'
    assert dlg.cell_text(0, 3) == 'mm'
    assert dlg.cell_text(1, 3) == 'degree'
    assert '20' in dlg.cell_text(0, 2)
    assert '45' in dlg.cell_text(1, 2)
    assert '20' in dlg.cell_text(0, 4)
    assert '45' in dlg.cell_text(1, 4)
    tip = dlg._grid.item(0, 0).toolTip()
    assert 'part.prop' in tip
    dlg._ask_discard = lambda: True
    dlg.close()
    assert held['apply_calls'] == []


def test_add_and_update_emit_one_source_edit(panel):
    """One Apply writes one SourceEdit that updates Width and adds Height."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    dlg.add_property('Height', value='10', unit='mm')
    preview = dlg.preview_text()
    _shot(dlg, 'preview')
    assert 'Before' in preview
    assert 'After' in preview
    assert 'Source impact' in preview
    assert 'Width' in preview
    assert 'Height' in preview
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is True, dlg.last_error
    assert len(held['apply_calls']) == 1
    assert held['writes'] == 1
    edit = held['apply_calls'][0]
    assert edit.text.count('set_prop') == 3
    assert "set_prop('Width', 35.0 * mm)" in edit.text
    assert "set_prop('Height', 10.0 * mm)" in edit.text
    assert "set_prop('Tilt', 45.0 * degree)" in edit.text
    assert held['part'].prop('Width').to(mm).magnitude == pytest.approx(35.0)
    assert held['part'].prop('Height').to(mm).magnitude == pytest.approx(10.0)
    dlg._ask_discard = lambda: True
    dlg.close()


def test_existing_link_tracks_20_to_35mm(panel):
    """Linked distance follows Width; the source keeps part.prop('Width')."""
    held = _run_bound(panel, _LINKED_WIDTH_SOURCE)
    x0, y0 = _solved_b(held['part'])
    assert math.hypot(x0 - 0.020, y0) <= 1e-9
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    held['apply_calls'].clear()
    assert dlg.commit() is True, dlg.last_error
    assert "part.prop('Width')" in held['text']
    assert '0.035' not in held['text']
    assert held['part'].prop('Width').to(mm).magnitude == pytest.approx(35.0)
    x1, y1 = _solved_b(held['part'])
    assert math.hypot(x1 - 0.035, y1) <= 1e-9
    dlg._ask_discard = lambda: True
    dlg.close()


def test_inch_document_quantity_import_is_safe(panel):
    """Inch-only files keep inch and never gain an undefined mm symbol."""
    held = _run_bound(panel, _INCH_ONLY_SOURCE)
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '2')
    assert dlg.commit() is True, dlg.last_error
    assert '2.0 * inch' in held['text']
    assert ' * mm' not in held['text']
    dlg._ask_discard = lambda: True
    dlg.close()


def test_unknown_dynamic_target_refused(panel):
    """A non-literal set_prop name is refused before Apply writes."""
    held = _run_bound(panel, _DYNAMIC_NAME_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is False
    assert dlg.committed is False
    assert dlg.last_error == (
        'Line 12: part.set_prop(prop_name, 20.0 * mm) '
        'That set_prop call is not a literal name and quantity. '
        'Part Properties… will not guess a dynamic or computed definition.'
    )
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    assert held['text'] == before
    dlg._ask_discard = lambda: True
    dlg.close()


def test_length_angle_link_mismatch_refused_before_callback(panel):
    """A length-linked property cannot become an angle."""
    held = _run_bound(panel, _LINKED_WIDTH_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 1, 'Angle')
    dlg.set_cell(0, 3, 'degree')
    dlg.set_cell(0, 2, '45')
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is False
    assert dlg.committed is False
    assert dlg.last_error == (
        "Property 'Width' is an angle; a length dimension requires a "
        "length Quantity (e.g. 20 * mm). "
        "Keep this property a length; linked dimensions use it."
    )
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    assert held['text'] == before
    _shot(dlg, 'unit_refusal')
    dlg._ask_discard = lambda: True
    dlg.close()


def test_bad_value_duplicate_name_and_nan_no_write(panel):
    """Empty names, duplicates, and NaN stay in the cell and do not write."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    before = held['text']

    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, 'nan')
    held['apply_calls'].clear()
    assert dlg.commit() is False
    assert dlg.last_error == (
        "Value 'nan' is not a finite number. NaN and infinity are refused. "
        "Type a finite number. NaN and infinity are refused."
    )
    assert dlg.cell_error == (0, 2)
    assert held['apply_calls'] == []
    assert held['text'] == before
    dlg._ask_discard = lambda: True
    dlg.close()

    dlg2 = panel.open_part_properties()
    dlg2.add_property('', value='10', unit='mm')
    held['apply_calls'].clear()
    assert dlg2.commit() is False
    assert dlg2.last_error == (
        'Property name is empty. Type a name in the Name cell. '
        'Click the Name cell and type a name.'
    )
    assert held['apply_calls'] == []
    dlg2._ask_discard = lambda: True
    dlg2.close()

    dlg3 = panel.open_part_properties()
    dlg3.add_property('Width', value='12', unit='mm')
    held['apply_calls'].clear()
    assert dlg3.commit() is False
    assert dlg3.last_error == (
        "Property 'Width' is listed twice. Each name can appear once. "
        "Change one of the duplicate Name cells."
    )
    assert held['apply_calls'] == []
    assert held['text'] == before
    dlg3._ask_discard = lambda: True
    dlg3.close()


def test_stale_source_or_target_no_write(panel):
    """Apply refuses if the buffer or loaded part changed while open."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    held['text'] = before + '\n# edited while open\n'
    held['apply_calls'].clear()
    assert dlg.commit() is False
    assert dlg.last_error == (
        'The file changed while Part Properties… was open.')
    assert held['apply_calls'] == []
    dlg._ask_discard = lambda: True
    dlg.close()

    held['text'] = before
    dlg2 = panel.open_part_properties()
    dlg2.set_cell(0, 2, '35')
    other = Part(
        name='other',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    panel.load(other)
    held['apply_calls'].clear()
    assert dlg2.commit() is False
    assert dlg2.last_error == (
        'The loaded part changed while Part Properties… was open.')
    assert held['apply_calls'] == []
    dlg2._ask_discard = lambda: True
    dlg2.close()


@pytest.mark.xdist_group('real_display_focus')
def test_cancel_and_escape_preserve_undo(panel):
    """Esc / Cancel leave source and undo; Apply is one document undo."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    dlg._ask_discard = lambda: True
    dlg.show()
    QApplication.processEvents()
    QTest.keyClick(dlg, Qt.Key.Key_Escape)
    QApplication.processEvents()
    assert dlg.committed is False
    assert held['text'] == before
    assert held.get('undo') == []
    dlg.close()

    cancelled = panel.open_part_properties()
    cancelled.set_cell(0, 2, '35')
    cancelled._ask_discard = lambda: True
    cancelled.reject()
    assert cancelled.committed is False
    assert held['text'] == before
    cancelled.close()

    applied = panel.open_part_properties()
    applied.set_cell(0, 2, '35')
    assert applied.commit() is True, applied.last_error
    assert len(held['undo']) == 1
    assert held['part'].prop('Width').to(mm).magnitude == pytest.approx(35.0)
    assert _undo_source(panel, held) is True
    assert held['text'] == before
    assert held['part'].prop('Width').to(mm).magnitude == pytest.approx(20.0)


def test_apply_callback_once_one_source_undo_and_no_save(panel):
    """Production bind_apply runs once; the document stays dirty, unsaved."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    preview = dlg.preview_text()
    assert 'preflight' in preview
    assert 'inherited' in preview.lower() or 'again' in preview
    held['apply_calls'].clear()
    held['writes'] = 0
    held['saved'] = False
    assert dlg.commit() is True, dlg.last_error
    assert len(held['apply_calls']) == 1
    assert held['writes'] == 1
    assert len(held['undo']) == 1
    assert held['host']._dirty is True
    assert held['saved'] is False
    assert held.get('undo_label')
    dlg._ask_discard = lambda: True
    dlg.close()


def test_untouched_small_length_round_trips(panel):
    """Apply on 0.00001 mm is UNCHANGED and byte-identical."""
    held = _run_bound(panel, _SMALL_LENGTH_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    assert dlg.cell_text(0, 2) == '0.00001'
    assert dlg.cell_text(0, 3) == 'mm'
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is True, dlg.last_error
    assert held['text'] == before
    assert held['text'] == _SMALL_LENGTH_SOURCE
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    assert dlg.last_edit is not None
    assert dlg.last_edit.summary == 'UNCHANGED'
    assert dlg.last_edit.text == before
    dlg._ask_discard = lambda: True
    dlg.close()


def test_untouched_small_angle_round_trips(panel):
    """Apply on 0.00001 radian is UNCHANGED and byte-identical."""
    held = _run_bound(panel, _SMALL_ANGLE_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    assert dlg.cell_text(0, 2) == '0.00001'
    held['apply_calls'].clear()
    assert dlg.commit() is True, dlg.last_error
    assert held['text'] == before
    assert '0.00001 * radian' in held['text']
    assert '0.0 * radian' not in held['text']
    assert held['apply_calls'] == []
    assert dlg.last_edit.summary == 'UNCHANGED'
    dlg._ask_discard = lambda: True
    dlg.close()


def test_untouched_yard_stays_byte_identical(panel):
    """Unsupported 1 yard is left alone; Apply does not rewrite it to mm."""
    held = _run_bound(panel, _YARD_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    names = [dlg.cell_text(r, 0) for r in range(dlg.row_count())]
    assert names == ['Span', 'Width']
    assert dlg.cell_text(0, 2) == '1'
    assert dlg.cell_text(0, 3) == 'yard'
    held['apply_calls'].clear()
    assert dlg.commit() is True, dlg.last_error
    assert held['text'] == before
    assert '1 * yard' in held['text']
    assert ' * mm' in held['text']
    assert "set_prop('Span', 1 * mm)" not in held['text']
    assert held['apply_calls'] == []
    assert dlg.last_edit.summary == 'UNCHANGED'
    dlg._ask_discard = lambda: True
    dlg.close()


def test_edit_unsupported_yard_refused(panel):
    """Editing a yard row refuses with a pinned string and does not write mm."""
    held = _run_bound(panel, _YARD_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '2')
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is False
    assert dlg.last_error == (
        "Property 'Span' uses unit 'yard', which Part Properties… does not edit. "
        "Leave the row unchanged. Supported units are mm, inch, cm, meter, ft."
    )
    assert held['text'] == before
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    dlg._ask_discard = lambda: True
    dlg.close()


def test_unknown_unit_refused_not_mm(panel):
    """An unknown Units cell refuses; it does not default to mm."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 3, 'furlong')
    held['apply_calls'].clear()
    assert dlg.commit() is False
    assert dlg.last_error == (
        "Unit 'furlong' does not match a Length property. "
        "Pick one of: mm, inch, cm, meter, ft. "
        "Pick a unit from the Units column."
    )
    assert held['text'] == before
    assert held['apply_calls'] == []
    dlg._ask_discard = lambda: True
    dlg.close()


def test_aliased_unit_import_refused(panel):
    """`import inch as mm` is refused; no _kf_mm alias is invented."""
    held = _run_bound(panel, _ALIASED_INCH_AS_MM_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '2')
    held['apply_calls'].clear()
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Line 3: from kenforma.units import UnitSystem, inch as mm '
        'Part Properties… will not follow an aliased unit import '
        '(for example `inch as mm`). Import the unit under its own name.'
    )
    assert held['text'] == before
    assert held['apply_calls'] == []
    assert '_kf_mm' not in held['text']
    dlg._ask_discard = lambda: True
    dlg.close()


def test_rebound_unit_name_refused(panel):
    """`mm = inch` is refused; the source is not rewritten."""
    held = _run_bound(panel, _REBOUND_MM_SOURCE)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    held['apply_calls'].clear()
    assert dlg.commit() is False
    assert dlg.last_error == (
        'Line 11: mm = inch '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.'
    )
    assert held['text'] == before
    assert held['apply_calls'] == []
    dlg._ask_discard = lambda: True
    dlg.close()


@pytest.mark.parametrize('source, error', [
    (
        _REBIND_IF_TRUE_SOURCE,
        'Line 11: if True: mm = inch '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
    (
        _REBIND_FOR_SOURCE,
        'Line 11: for mm in (inch,): pass '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
    (
        _REBIND_WITH_SOURCE,
        'Line 12: with x as mm: pass '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
    (
        _REBIND_WALRUS_SOURCE,
        'Line 11: (mm := inch) '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
    (
        _REBIND_DEF_SOURCE,
        'Line 12: def mm(): '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
    (
        _NESTED_ALIAS_SOURCE,
        'This file mutates kenforma.units through an untrusted route '
        '(line 13: from kenforma.units import inch as mm). A rebound or '
        'second alias before the insertion point is refused. Nothing was '
        'written. Edit the source by hand.',
    ),
    (
        _STAR_IMPORT_SOURCE,
        'Line 3: from kenforma.units import * '
        'Part Properties… will not follow a rebound unit name '
        '(for example `mm = inch`). Leave imported units bound to themselves.',
    ),
])
def test_unit_name_bound_other_than_identity_import_refused(panel, source, error):
    """Any extra binding of a unit name is refused; Apply does not write."""
    held = _run_bound(panel, source)
    before = held['text']
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '2')
    held['apply_calls'].clear()
    held['writes'] = 0
    assert dlg.commit() is False
    assert dlg.last_error == error
    assert held['text'] == before
    assert held['apply_calls'] == []
    assert held['writes'] == 0
    dlg._ask_discard = lambda: True
    dlg.close()


def test_leading_zero_insert_emits_valid_python(panel):
    """Inserting 001 writes 1.0, not an invalid 001 integer literal."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    dlg = panel.open_part_properties()
    dlg.add_property('Pad', value='001', unit='mm')
    held['apply_calls'].clear()
    assert dlg.commit() is True, dlg.last_error
    assert "set_prop('Pad', 1.0 * mm)" in held['text']
    assert '001' not in held['text']
    compile(held['text'], '<leading-zero>', 'exec')
    assert held['part'].prop('Pad').to(mm).magnitude == pytest.approx(1.0)
    dlg._ask_discard = lambda: True
    dlg.close()


def test_leading_plus_insert_emits_valid_python(panel):
    """A leading + spelling is normalised to a Python float literal."""
    held = _run_bound(panel, _LENGTH_ANGLE_SOURCE)
    dlg = panel.open_part_properties()
    dlg.add_property('Pad', value='+2', unit='mm')
    held['apply_calls'].clear()
    assert dlg.commit() is True, dlg.last_error
    assert "set_prop('Pad', 2.0 * mm)" in held['text']
    assert '+2 * mm' not in held['text']
    compile(held['text'], '<leading-plus>', 'exec')
    assert held['part'].prop('Pad').to(mm).magnitude == pytest.approx(2.0)
    dlg._ask_discard = lambda: True
    dlg.close()


def test_non_ascii_source_update_exact_text(panel):
    """UTF-8 identifiers splice by character; preview never raises."""
    held = _run_bound(panel, _NON_ASCII_SOURCE)
    dlg = panel.open_part_properties()
    dlg.set_cell(0, 2, '35')
    preview = None
    try:
        preview = dlg.preview_text()
    except Exception as exc:  # pragma: no cover - must not happen
        pytest.fail(f'preview raised {type(exc).__name__}: {exc}')
    assert preview is not None
    assert not isinstance(preview, Refusal)
    rows = dlg.grid_as_rows()
    preview2 = None
    try:
        preview2 = preview_part_properties(
            _NON_ASCII_SOURCE, rows, part=held['part'],
            original_names=('Width',), base=_NON_ASCII_SOURCE)
    except Exception as exc:  # pragma: no cover
        pytest.fail(f'preview_part_properties raised {type(exc).__name__}: {exc}')
    assert isinstance(preview2, str)
    assert dlg.commit() is True, dlg.last_error
    assert held['text'] == _NON_ASCII_AFTER
    edit = apply_part_properties_source(
        _NON_ASCII_SOURCE, rows, part=held['part'],
        original_names=('Width',), base=_NON_ASCII_SOURCE)
    assert not isinstance(edit, Refusal)
    assert edit.text == _NON_ASCII_AFTER
    dlg._ask_discard = lambda: True
    dlg.close()
