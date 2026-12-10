"""
tests/test_ui_extrude_place.py
==============================
Extruded Boss/Base through the real user action. Display tier.

Select a sketch, trigger Features ▸ Extrude, set a depth, accept.
Asserts the source edit, one undo, the rebuilt solid volume, and
the refusal cases. Listed in QUICK_XVFB_EXTRA so hardware quick
xvfb collects the file.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings, QTimer  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog  # noqa: E402

from kenforma.ui.extrude_dialog import (  # noqa: E402
    ExtrudeDialog, ask_extrude_place, default_extrude_depth,
)
from kenforma.ui.extrude_emit import ALREADY_USED_NOTE  # noqa: E402
from kenforma.ui.extrude_place import (  # noqa: E402
    AMBIGUOUS_SITTING, ASSEMBLY_REFUSAL, NO_SKETCH, NO_SKETCH_FIX,
    NOT_A_SKETCH,
)
from kenforma.ui.feature_edit import ExtrudeEdit  # noqa: E402
from kenforma.ui.primary_chrome import PRIMARY_TOOLBAR  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard  # noqa: E402
from ._ui_window import closing, remember_built_gl_widget, reset_main_window

# Thread method: dialog.exec() blocks the test thread. A hang must
# fail this test (30 s) instead of the 10-minute xvfb step.
pytestmark = [
    pytest.mark.display,
    pytest.mark.timeout(30, method='thread'),
]

PAD = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

pad_profile()
'''

TWO = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))
side = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='First')
def first_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='one',
    )
    return sk

@part.sketch(part.XY_plane, name='Second')
def second_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='two',
    )
    return sk

first_profile()
second_profile()
'''

SWAPPED = TWO.replace(
    'first_profile()\nsecond_profile()\n',
    'second_profile()\nfirst_profile()\n',
)

EXTRUDED = PAD + "\npart.extrude(pad_profile, depth=8.0 * mm, name='Boss1')\n"

EXTRUDE_TOOLTIP = 'Extruded Boss/Base — extrude the selected sketch'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def shared_window(qapp, tmp_path_factory):
    settings_file = tmp_path_factory.mktemp('kf') / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    patch = pytest.MonkeyPatch()
    patch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    win = KenformaMainWindow()
    remember_built_gl_widget(win)
    yield win
    closing(win, destroy=True)
    patch.undo()


@pytest.fixture
def window(shared_window):
    """Reset helper: sit via the test, exit before the live-child guard."""
    reset_main_window(shared_window)
    shared_window._sitting_sketch_node = None
    yield shared_window
    reset_main_window(shared_window)


def _run_source(window, source: str):
    window._editor.setText(source)
    window._file_path = None
    window._dirty = False
    window._run_timer.stop()
    window._run()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    window._last_part = result.part
    return result.part


def _tree(window):
    return window._viewport._feature_tree_widget


def _select_sketch(window, part, name=None):
    sketches = [f for f in part.features if f.kind == 'sketch']
    if name is not None:
        sketch = next(f for f in sketches if f.name == name)
    else:
        assert len(sketches) == 1
        sketch = sketches[0]
    assert _tree(window).select_feature(sketch.name)
    window._selected_feature_name = sketch.name
    assert _tree(window).selected_feature_node() is sketch
    return sketch


def _accept_depth(depth='10'):
    def fill():
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, ExtrudeDialog) and widget.isVisible():
                widget._depth.setText(depth)
                widget.accept()
                return
        # A raise inside exec()'s loop is swallowed; reject so the
        # modal cannot sit until the xvfb step dies.
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, ExtrudeDialog):
                widget.reject()
        raise AssertionError('Extrude dialog did not open')
    QTimer.singleShot(0, fill)


def _refuse_if_dialog_opens(window):
    """Refusal tests must not enter ExtrudeDialog.exec()."""

    def fail_if_dialog(*_args, **_kwargs):
        raise AssertionError('dialog must not open on a refusal')

    window._ask_extrude_place = fail_if_dialog


def _bbox_volume_m3(part) -> float:
    lo, hi = part.bbox_si()
    return float(
        (hi[0] - lo[0]) * (hi[1] - lo[1]) * (hi[2] - lo[2]))


def _status(window) -> str:
    return window._statusbar._msg_label.text()


def _extrude_calls(text: str) -> list:
    return [
        line.strip() for line in text.splitlines()
        if line.strip().startswith('part.extrude(')
    ]


def _features_action(window, label: str):
    for top in window.menuBar().actions():
        menu = top.menu()
        if menu is None or top.text().replace('&', '') != 'Features':
            continue
        for action in menu.actions():
            if action.text().replace('&', '') == label:
                return action
    raise AssertionError(f'Features ▸ {label} was not found')


def _row_for(window, name: str):
    for item, feature in _tree(window)._feature_rows():
        if feature.name == name:
            return item, feature
    raise AssertionError(f'no tree row for {name!r}')


def test_ask_extrude_place_shows_the_kernel_name(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['title'] = self.windowTitle()
        seen['sketch'] = self._sketch.text()
        seen['depth'] = self._depth.text()
        seen['note'] = self._note.text()
        self._depth.setText('12')
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ExtrudeDialog, 'exec', fake_exec)
    depth = ask_extrude_place(None, sketch_name='outline', unit='mm')
    assert seen['title'] == 'Extruded Boss/Base'
    assert seen['sketch'] == 'outline'
    assert seen['depth'] == '10'
    assert seen['note'] == ''
    assert depth == pytest.approx(12.0)
    assert default_extrude_depth('mm') == pytest.approx(10.0)
    assert default_extrude_depth('inch') == pytest.approx(0.25)


def test_ask_extrude_place_notes_an_already_used_sketch(qapp, monkeypatch):
    seen = {}

    def fake_exec(self):
        seen['note'] = self._note.text()
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ExtrudeDialog, 'exec', fake_exec)
    depth = ask_extrude_place(
        None, sketch_name='outline', unit='mm', already_used=True)
    assert seen['note'] == ALREADY_USED_NOTE
    assert depth == pytest.approx(10.0)


@pytest.mark.quarantine(issue="#3050")
def test_select_sketch_extrude_writes_source_and_volume(window):
    part = _run_source(window, PAD)
    _select_sketch(window, part)
    before = window._editor.text()
    _accept_depth('10')
    window._extrude_action.trigger()
    text = window._editor.text()
    assert text != before
    assert 'part.extrude(pad_profile, depth=10.0 * mm)' in text
    built = window._last_part
    assert built is not None
    kinds = [f.kind for f in built.features]
    assert 'extrude' in kinds
    assert _bbox_volume_m3(built) == pytest.approx(1.6e-5)
    assert window._apply_source_undo() is True
    assert window._editor.text() == before


def test_second_sketch_by_identity_writes_its_function(window):
    part = _run_source(window, TWO)
    sketch = _select_sketch(window, part, name='Second')
    assert sketch.name == 'Second'
    _accept_depth('6')
    window._extrude_action.trigger()
    assert _extrude_calls(window._editor.text()) == [
        'part.extrude(second_profile, depth=6.0 * mm)',
    ]
    assert window._last_part is not None
    assert any(f.kind == 'extrude' for f in window._last_part.features)


def test_swapped_calls_select_second_writes_second_profile(window):
    """Tree order is call order. Binding must still use function identity."""
    part = _run_source(window, SWAPPED)
    sketches = [f for f in part.features if f.kind == 'sketch']
    assert [f.name for f in sketches] == ['Second', 'First']
    _select_sketch(window, part, name='Second')
    _accept_depth('6')
    window._extrude_action.trigger()
    assert _extrude_calls(window._editor.text()) == [
        'part.extrude(second_profile, depth=6.0 * mm)',
    ]


def test_no_selection_refuses(window):
    _run_source(window, PAD)
    _refuse_if_dialog_opens(window)
    _tree(window)._tree.setCurrentItem(None)
    window._selected_feature_name = ''
    overlay = window._viewport._sketch_overlay()
    if overlay is not None:
        overlay.set_selected_sketches(())
    before = window._editor.text()
    window._extrude_action.trigger()
    assert window._editor.text() == before
    assert _status(window) == f'✗ {NO_SKETCH} {NO_SKETCH_FIX}'


def test_selected_extrude_refuses(window):
    part = _run_source(window, EXTRUDED)
    _refuse_if_dialog_opens(window)
    boss = next(f for f in part.features if f.kind == 'extrude')
    assert _tree(window).select_feature(boss.name)
    window._selected_feature_name = boss.name
    before = window._editor.text()
    window._extrude_action.trigger()
    assert window._editor.text() == before
    assert _status(window) == f'✗ {NOT_A_SKETCH.format(name=boss.name)}'


def test_assembly_refuses(window, monkeypatch):
    window._mate_result = SimpleNamespace(assembly=SimpleNamespace())

    def fail_if_dialog(*_args, **_kwargs):
        raise AssertionError('dialog must not open on an assembly')

    monkeypatch.setattr(window, '_ask_extrude_place', fail_if_dialog)
    window._extrude_action.trigger()
    assert _status(window) == f'✗ {ASSEMBLY_REFUSAL}'


def test_cancel_writes_nothing(window):
    part = _run_source(window, PAD)
    _select_sketch(window, part)
    before = window._editor.text()
    window._ask_extrude_place = lambda name, already_used=False: None
    window._extrude_action.trigger()
    assert window._editor.text() == before


def test_sitting_unique_unused_sketch_extrudes(window):
    unused = PAD.replace('pad_profile()\n', '')
    _run_source(window, unused)
    placed = place_on_standard('xy')
    assert not isinstance(placed, Refusal)
    window._sitting_sketch_node = None
    window._apply_sketch_plane(placed)
    assert window._viewport.sketch_plane is not None
    _accept_depth('10')
    window._extrude_action.trigger()
    assert 'part.extrude(pad_profile, depth=10.0 * mm)' in window._editor.text()
    built = window._last_part
    assert built is not None
    assert _bbox_volume_m3(built) == pytest.approx(1.6e-5)
    assert window._viewport.sketch_plane is None


def test_sitting_two_sketches_without_a_pick_refuses(window):
    part = _run_source(window, TWO)
    _refuse_if_dialog_opens(window)
    placed = place_on_standard('xy')
    window._sitting_sketch_node = None
    window._apply_sketch_plane(placed)
    overlay = window._viewport._sketch_overlay()
    if overlay is not None:
        overlay._part = part
        overlay._active_label = 'XY'
    _tree(window)._tree.setCurrentItem(None)
    window._selected_feature_name = ''
    if overlay is not None:
        overlay.set_selected_sketches(())
    sitting, ambiguous = window._sitting_extrude_sketch()
    assert sitting is None
    assert ambiguous is True
    before = window._editor.text()
    window._extrude_action.trigger()
    assert window._editor.text() == before
    assert _status(window) == f'✗ {AMBIGUOUS_SITTING}'


def test_viewport_highlight_selects_the_sketch(window):
    part = _run_source(window, TWO)
    second = next(f for f in part.features if f.name == 'Second')
    _tree(window)._tree.setCurrentItem(None)
    window._selected_feature_name = ''
    overlay = window._viewport._sketch_overlay()
    if overlay is None:
        stub = SimpleNamespace(
            _selected_sketches={second.name}, _part=part)
        window._viewport._gl_widget = SimpleNamespace(_overlay=stub)
    else:
        overlay._part = part
        overlay.set_selected_sketches({second.name})
    _accept_depth('4')
    window._extrude_action.trigger()
    assert 'part.extrude(second_profile, depth=4.0 * mm)' in window._editor.text()


def test_edit_sketch_then_extrude_uses_the_sitting_node(window):
    part = _run_source(window, TWO)
    first = next(f for f in part.features if f.name == 'First')
    window._selected_feature_name = first.name
    window._edit_feature(first.name)
    assert window._sitting_sketch_node is first
    _accept_depth('7')
    window._extrude_action.trigger()
    assert 'part.extrude(first_profile, depth=7.0 * mm)' in window._editor.text()
    assert window._last_part is not None
    assert any(f.kind == 'extrude' for f in window._last_part.features)


def test_extrude_tooltip_and_label_are_the_shipped_strings(window):
    assert window._extrude_action.toolTip() == EXTRUDE_TOOLTIP
    assert window._extrude_action.text().replace('&', '') == 'Extrude'
    chrome = next(item for item in PRIMARY_TOOLBAR if item.key == 'extrude')
    assert chrome.tooltip == EXTRUDE_TOOLTIP
    assert chrome.stem == 'Extrude'


def test_sketch_on_standard_two_xy_stale_pin_refuses(window):
    """#3378 pin, not overlay._sketch_is_sitting. Two XY sketches refuse."""
    part = _run_source(window, TWO)
    _refuse_if_dialog_opens(window)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    stale = SimpleNamespace(kind='sketch', method='sketch', name='Ghost')
    window._sitting_sketch_node = stale
    overlay = window._viewport._sketch_overlay()
    if overlay is not None:
        def boom(*_args, **_kwargs):
            raise AssertionError(
                'overlay._sketch_is_sitting must not be the sitting pin')
        overlay._sketch_is_sitting = boom
        overlay.set_selected_sketches(())
    _tree(window)._tree.setCurrentItem(None)
    window._selected_feature_name = ''
    sitting, ambiguous = window._sitting_extrude_sketch()
    assert sitting is None
    assert ambiguous is True
    before = window._editor.text()
    window._extrude_action.trigger()
    assert window._editor.text() == before
    assert _status(window) == f'✗ {AMBIGUOUS_SITTING}'
    assert part is window._last_part


def test_edit_feature_menu_and_tree_write_depth_back(window):
    """Features ▸ Edit Feature… and the tree Edit Feature are real routes.

    File starts at 8.0. The dialog must see 8.0; the stub returns 13.0;
    each route must then read 13.0. A no-op write-back leaves 8.0 and dies.
    """
    seen = []

    def stub(edit, unit='mm'):
        seen.append(float(edit.depth))
        return ExtrudeEdit(name=edit.name, depth=13.0, call_kind='extrude')

    window._ask_extrude_edit = stub

    def load():
        part = _run_source(window, EXTRUDED)
        _tree(window).clear_edit_marks()
        boss = next(f for f in part.features if f.kind == 'extrude')
        assert _tree(window).select_feature(boss.name)
        window._selected_feature_name = boss.name
        assert _extrude_calls(window._editor.text()) == [
            "part.extrude(pad_profile, depth=8.0 * mm, name='Boss1')",
        ]
        return boss

    def assert_wrote_thirteen(before):
        assert len(seen) == before + 1
        assert seen[-1] == pytest.approx(8.0)
        assert _extrude_calls(window._editor.text()) == [
            "part.extrude(pad_profile, depth=13.0 * mm, name='Boss1')",
        ]

    load()
    n = len(seen)
    _features_action(window, 'Edit Feature…').trigger()
    assert_wrote_thirteen(n)

    boss = load()
    rows = _tree(window)._context_actions(boss)
    assert rows[0] == ('edit', f'Edit extrude "{boss.name}"…')
    n = len(seen)
    _tree(window).feature_edit_requested.emit(boss.name)
    assert_wrote_thirteen(n)

    boss = load()
    item, _feature = _row_for(window, boss.name)
    n = len(seen)
    _tree(window)._on_item_activated(item, 1)
    assert_wrote_thirteen(n)
    assert seen == pytest.approx([8.0, 8.0, 8.0])


def _place_extrude(window, part, depth='10'):
    _select_sketch(window, part)
    before = window._editor.text()
    _accept_depth(depth)
    window._extrude_action.trigger()
    assert 'part.extrude(' in window._editor.text()
    assert window._last_part is not None
    assert any(f.kind == 'extrude' for f in window._last_part.features)
    return before


def _assert_extrude_undone(window, before):
    assert window._editor.text() == before
    built = window._last_part
    assert built is not None
    assert not any(f.kind == 'extrude' for f in built.features)


def test_extrude_then_edit_undo_removes_the_feature(window):
    """Edit ▸ Undo rewinds the file and the model together."""
    part = _run_source(window, PAD)
    before = _place_extrude(window, part)
    window._refresh_undo_redo_actions()
    assert window._undo_action.isEnabled()
    window._undo_action.trigger()
    _assert_extrude_undone(window, before)


def test_extrude_then_viewport_ctrl_z_removes_the_feature(window, monkeypatch):
    """Viewport Ctrl+Z is the window history QAction, not Part.undo."""
    part = _run_source(window, PAD)
    before = _place_extrude(window, part)
    monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
    monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
    window._refresh_undo_redo_actions()
    assert window._undo_key_action is not None
    window._undo_key_action.trigger()
    _assert_extrude_undone(window, before)


def test_extrude_then_suppress_then_undo_twice(window, monkeypatch):
    """Suppress is a marked feature write, so Undo x2 reaches Extrude.

    An unmarked Suppress sat on the stack and Ctrl+Z fell through to
    Part.undo, so the Extrude could not be undone.
    """
    part = _run_source(window, PAD)
    before = _place_extrude(window, part)
    extruded = window._editor.text()
    boss = next(f for f in window._last_part.features if f.kind == 'extrude')
    window._selected_feature_name = boss.name
    window._suppress_selected_feature()
    assert 'suppress(' in window._editor.text()
    command = window._source_undo.peek_undo()
    assert command is not None
    assert command.feature is True
    monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
    monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
    window._refresh_undo_redo_actions()
    assert window._undo_action.isEnabled()
    window._undo_action.trigger()
    assert window._editor.text() == extruded
    assert 'suppress(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert any(f.kind == 'extrude' for f in built.features)
    window._refresh_undo_redo_actions()
    window._undo_action.trigger()
    _assert_extrude_undone(window, before)


SWEEP_PAD = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pipe', units=UnitSystem('mm', 'degree'))
r = 5.0 * mm
zero = 0.0 * mm
length = 20.0 * mm

@part.sketch(part.YZ_plane)
def profile(sk):
    sk.circle(sk.point(zero, zero), r)
    return sk

@part.sketch(part.XY_plane)
def path(sk):
    a = sk.point(zero, zero)
    b = sk.point(length, zero)
    sk.line(a, b)
    return sk

profile()
path()
'''


def _place_sweep(window, monkeypatch):
    from kenforma.ui.feature_edit import SweepEdit
    from kenforma.ui import sweep_dialog

    monkeypatch.setattr(
        sweep_dialog, 'ask_sweep_place',
        lambda *a, **k: SweepEdit(
            name='Elbow', sketch_start='profile', spine='path',
            path_kind='sketch', creating=True,
        ),
    )
    _run_source(window, SWEEP_PAD)
    before = window._editor.text()
    window._place_sweep_from_menu()
    assert "part.sweep(profile, spine=path, name='Elbow')" in window._editor.text()
    return before


def _assert_sweep_undone(window, before):
    assert window._editor.text() == before
    assert 'part.sweep(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert not any(f.kind == 'sweep' for f in built.features)


def test_sweep_then_edit_undo_removes_the_call(window, monkeypatch):
    before = _place_sweep(window, monkeypatch)
    window._refresh_undo_redo_actions()
    assert window._undo_action.isEnabled()
    window._undo_action.trigger()
    _assert_sweep_undone(window, before)


def test_sweep_then_viewport_ctrl_z_removes_the_call(window, monkeypatch):
    before = _place_sweep(window, monkeypatch)
    monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
    monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
    window._refresh_undo_redo_actions()
    window._undo_key_action.trigger()
    _assert_sweep_undone(window, before)


def test_extrude_then_fillet_then_suppress_then_undo_twice(window):
    """A mixed feature-write stack: Undo x2 reaches the fillet, not Part."""
    from kenforma.ui.rounding_place import RoundingPlacement

    _run_source(window, EXTRUDED)
    extruded = window._editor.text()
    window._commit_rounding_placement(RoundingPlacement(
        kind='fillet', edge='Boss1.top', magnitude=3.0, name='TopRound'))
    filleted = window._editor.text()
    assert "part.fillet('Boss1.top'" in filleted
    built = window._last_part
    assert built is not None
    assert any(f.kind == 'fillet' and f.name == 'TopRound' for f in built.features)
    window._selected_feature_name = 'TopRound'
    window._suppress_selected_feature()
    assert 'suppress(' in window._editor.text()
    command = window._source_undo.peek_undo()
    assert command is not None
    assert command.feature is True
    window._refresh_undo_redo_actions()
    assert window._undo_action.toolTip() == 'Undo Suppress feature'
    window._undo_action.trigger()
    assert window._editor.text() == filleted
    assert 'suppress(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert any(f.kind == 'fillet' and f.name == 'TopRound' for f in built.features)
    window._refresh_undo_redo_actions()
    assert window._undo_action.toolTip() == (
        'Undo Placed fillet 3.0 mm on Boss1.top')
    window._undo_action.trigger()
    assert window._editor.text() == extruded
    assert 'part.fillet(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert not any(f.kind == 'fillet' for f in built.features)
    assert any(f.kind == 'extrude' for f in built.features)


def test_hole_then_edit_undo_removes_the_feature(window):
    from kenforma.ui.hole_place import HolePlacement

    _run_source(window, EXTRUDED)
    before = window._editor.text()
    window._write_hole_placement(HolePlacement(
        face='Boss1.top', kind='simple', size='M8', through=True,
        name='Bolt1'))
    assert 'part.hole(' in window._editor.text()
    built = window._last_part
    assert built is not None
    assert any(getattr(f, 'method', None) == 'hole' for f in built.features)
    window._refresh_undo_redo_actions()
    assert window._undo_action.toolTip() == 'Undo Hole Wizard'
    window._undo_action.trigger()
    assert window._editor.text() == before
    assert 'part.hole(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert not any(getattr(f, 'method', None) == 'hole' for f in built.features)


def test_shell_then_edit_undo_removes_the_feature(window):
    from kenforma.ui.shell_place import ShellPlacement

    _run_source(window, EXTRUDED)
    before = window._editor.text()
    window._write_shell_placement(ShellPlacement(
        thickness=2.0, openings=('Boss1.top',), name='Skin'))
    assert 'part.shell(' in window._editor.text()
    built = window._last_part
    assert built is not None
    assert any(f.kind == 'shell' for f in built.features)
    window._refresh_undo_redo_actions()
    assert window._undo_action.toolTip() == (
        'Undo Placed shell 2.0 mm opening Boss1.top')
    window._undo_action.trigger()
    assert window._editor.text() == before
    assert 'part.shell(' not in window._editor.text()
    built = window._last_part
    assert built is not None
    assert not any(f.kind == 'shell' for f in built.features)


def test_extrude_undo_redo_menu_labels_are_exact(window):
    part = _run_source(window, PAD)
    _place_extrude(window, part)
    window._refresh_undo_redo_actions()
    assert window._undo_action.toolTip() == 'Undo Extruded Boss/Base'
    window._undo_action.trigger()
    window._refresh_undo_redo_actions()
    assert window._redo_action.toolTip() == 'Redo Extruded Boss/Base'


def test_open_profile_refuses_before_the_dialog(window):
    from kenforma.ui.extrude_emit import OPEN_PROFILE, OPEN_PROFILE_FIX

    open_line = '''\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='pad', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane)
def open_profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(10.0 * mm, 0.0 * mm)
    sk.line(a, b)
    return sk

open_profile()
'''
    part = _run_source(window, open_line)
    _refuse_if_dialog_opens(window)
    _select_sketch(window, part)
    before = window._editor.text()
    window._extrude_action.trigger()
    assert window._editor.text() == before
    assert _status(window) == f'✗ {OPEN_PROFILE} {OPEN_PROFILE_FIX}'
