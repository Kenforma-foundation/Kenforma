"""
tests/test_ui_explode_animate_replay.py
=======================================
Exploded Views: Animate after a row click replays the view from
collapsed instead of collapsing it (#3736, #3731 UXC MED). Offscreen.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly, PartInstance         # noqa: E402
from kenforma.assembly.explode import (                      # noqa: E402
    apply_explode,
    explode_state,
    instance_display_transform,
    instance_solved_transform,
)
from kenforma.ui.explode_panel import (                      # noqa: E402
    ANIMATE_LABEL,
    COLLAPSE_LABEL,
    ExplodePanel,
    explode_active_name,
)
from kenforma.ui.undo_scope import ChromeUndoStack           # noqa: E402
from kenforma.units import UnitSystem, mm                    # noqa: E402


class _Cube:
    def __init__(self, name, side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)


def _attach(assembly, name, tz=0.0):
    inst = PartInstance(name, Path(f'{name}.kenforma'), _Cube(name),
                        assembly._units)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _assembly():
    asm = Assembly(name='replay_case', units=UnitSystem('mm', 'degree'))
    _attach(asm, 'base')
    _attach(asm, 'cover', tz=0.012)
    asm.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=20.0 * mm)
    return asm


def _cover_dz(asm) -> float:
    inst = next(i for i in asm.instances if i.name == 'cover')
    return float(instance_display_transform(inst)[2, 3]
                 - instance_solved_transform(inst)[2, 3])


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ExplodePanel()
    yield p
    p._stop_animation()
    p.deleteLater()


def test_labels_unchanged():
    assert ANIMATE_LABEL == '▶ Animate'
    assert COLLAPSE_LABEL == 'Collapse'


def test_animate_after_row_apply_starts_collapsed_and_explodes(panel):
    asm = _assembly()
    chrome = ChromeUndoStack()
    panel.bind_chrome(chrome)
    panel.load(asm)
    panel.apply_named_view('service')            # what a row click does
    assert explode_active_name(asm) == 'service'
    assert _cover_dz(asm) == pytest.approx(0.020, abs=1e-12)
    panel.animate('service', duration_s=10.0)
    assert panel._anim_timer is not None
    assert panel._anim_collapsing is False
    assert _cover_dz(asm) == pytest.approx(0.0, abs=1e-12)
    panel._anim_started -= 5.0                   # half way
    panel._on_anim_tick()
    assert _cover_dz(asm) == pytest.approx(0.010, abs=2e-4)
    panel._anim_started -= 10.0                  # past the end
    panel._on_anim_tick()
    assert panel._anim_timer is None
    assert explode_active_name(asm) == 'service'
    assert _cover_dz(asm) == pytest.approx(0.020, abs=1e-12)
    assert chrome.kinds == ('explode',)          # replay adds no step


def test_reduce_motion_replay_keeps_view_applied(panel, monkeypatch):
    monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
    asm = _assembly()
    panel.load(asm)
    panel.apply_named_view('service')
    panel.animate('service')
    assert explode_active_name(asm) == 'service'
    other = _assembly()
    apply_explode(other, 'service')
    assert explode_state(asm) == explode_state(other)


def test_collapse_button_still_collapses(panel):
    asm = _assembly()
    panel.load(asm)
    panel.apply_named_view('service')
    panel._on_collapse_clicked()
    assert explode_active_name(asm) is None
    assert _cover_dz(asm) == pytest.approx(0.0, abs=1e-12)
