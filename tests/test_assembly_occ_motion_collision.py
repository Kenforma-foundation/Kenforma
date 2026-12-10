"""Tests for OCC B-Rep assembly motion clearance and collision verifier."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    MotionStudyEngine,
    MotorDriver,
    PartInstance,
)
from kenforma.assembly.occ_motion_collision import (
    OCCMotionCollisionResult,
    OCCMotionStepClearance,
    evaluate_occ_motion_clearance,
)
from kenforma.units import UnitSystem, mm, second

_UNITS = UnitSystem('mm', 'degree')


class _BoxPart:
    def __init__(self, lo_mm: tuple[float, float, float], hi_mm: tuple[float, float, float]):
        self._lo = tuple(v * 1e-3 for v in lo_mm)
        self._hi = tuple(v * 1e-3 for v in hi_mm)

    def bbox_si(self):
        return self._lo, self._hi


def _inst(
    name: str,
    lo_mm: tuple[float, float, float],
    hi_mm: tuple[float, float, float],
) -> PartInstance:
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=_BoxPart(lo_mm, hi_mm),
        units=_UNITS,
    )


# ---------------------------------------------------------------------------
# Plain-tier (zero-OCC) tests
# ---------------------------------------------------------------------------


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.assembly.occ_motion_collision must pull zero OCC/PyQt6/OpenGL."""
    code = (
        'import sys, kenforma.assembly.occ_motion_collision; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_missing_shape_and_invalid_tolerance_refusals():
    """Missing shapes and negative/invalid collision tolerance raise before loading OCC."""
    asm = Assembly('refusal_asm', _UNITS, base_path=Path('/tmp'))
    asm._instances.extend((
        _inst('a', (0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        _inst('b', (20.0, 0.0, 0.0), (30.0, 10.0, 10.0)),
    ))
    traj = MotionStudyEngine(asm).run(duration=1.0 * second, n_steps=5)

    with pytest.raises(ValueError, match="Missing OCC shape for assembly instance 'b'"):
        evaluate_occ_motion_clearance({'a': object()}, traj)

    with pytest.raises(ValueError, match="Missing OCC shape for assembly instance 'a'"):
        evaluate_occ_motion_clearance({'a': None, 'b': object()}, traj)

    with pytest.raises(ValueError, match='collision_tol_mm'):
        evaluate_occ_motion_clearance({'a': object(), 'b': object()}, traj, collision_tol_mm=-0.1)

    with pytest.raises(TypeError, match='collision_tol_mm'):
        evaluate_occ_motion_clearance({'a': object(), 'b': object()}, traj, collision_tol_mm=True)


# ---------------------------------------------------------------------------
# OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_non_colliding_boxes_moving_apart_exact_clearance():
    """Two OCC boxes moving apart report zero collisions and exact analytical gap."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    asm = Assembly('apart_asm', _UNITS, base_path=Path('/tmp'))
    asm._instances.extend((
        _inst('base', (0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        _inst('slider', (20.0, 0.0, 0.0), (30.0, 10.0, 10.0)),
    ))

    engine = MotionStudyEngine(asm)
    engine.add_driver(
        MotorDriver.linear_velocity('slider', 20.0 * mm / second, axis=(1.0, 0.0, 0.0))
    )
    traj = engine.run(duration=1.0 * second, n_steps=6)

    shapes = {
        'base': BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(10.0, 10.0, 10.0)).Shape(),
        'slider': BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), gp_Pnt(30.0, 10.0, 10.0)).Shape(),
    }

    res = evaluate_occ_motion_clearance(shapes, traj, collision_tol_mm=1e-3)
    assert isinstance(res, OCCMotionCollisionResult)
    assert res.has_brep_collision is False
    assert res.first_collision_time_s is None
    assert res.colliding_pair is None
    assert res.steps_evaluated == 6
    assert res.min_brep_clearance_mm == pytest.approx(10.0, abs=1e-4)

    for rec in res.step_clearances:
        assert isinstance(rec, OCCMotionStepClearance)
        assert rec.pair == ('base', 'slider')
        assert rec.is_colliding is False
        expected_gap_mm = 10.0 + 20.0 * rec.time_s
        assert rec.min_distance_mm == pytest.approx(expected_gap_mm, abs=1e-4)


@pytest.mark.occ
def test_approaching_box_detects_exact_impact_time():
    """Moving OCC box approaching a stationary block hits at the analytical impact time."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    asm = Assembly('impact_asm', _UNITS, base_path=Path('/tmp'))
    asm._instances.extend((
        _inst('slider', (0.0, 0.0, 0.0), (10.0, 10.0, 10.0)),
        _inst('target', (20.0, 0.0, 0.0), (30.0, 10.0, 10.0)),
    ))

    # Initial gap = 10 mm; speed = 10 mm/s along +X -> impact at t = 1.0 s
    engine = MotionStudyEngine(asm)
    engine.add_driver(
        MotorDriver.linear_velocity('slider', 10.0 * mm / second, axis=(1.0, 0.0, 0.0))
    )
    traj = engine.run(duration=2.0 * second, n_steps=21)

    shapes = {
        'slider': BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(10.0, 10.0, 10.0)).Shape(),
        'target': BRepPrimAPI_MakeBox(gp_Pnt(20.0, 0.0, 0.0), gp_Pnt(30.0, 10.0, 10.0)).Shape(),
    }

    res = evaluate_occ_motion_clearance(shapes, traj, collision_tol_mm=1e-3)
    assert res.has_brep_collision is True
    assert res.first_collision_time_s == pytest.approx(1.0, abs=1e-6)
    assert res.colliding_pair == ('slider', 'target')
    assert res.min_brep_clearance_mm <= 1e-3
    assert res.steps_evaluated == 21

    # Verify clearance before impact decreases linearly and is zero at/after impact
    by_t = {round(r.time_s, 6): r for r in res.step_clearances}
    assert by_t[0.0].min_distance_mm == pytest.approx(10.0, abs=1e-4)
    assert by_t[0.5].min_distance_mm == pytest.approx(5.0, abs=1e-4)
    assert by_t[0.5].is_colliding is False
    assert by_t[1.0].is_colliding is True
    assert by_t[1.5].is_colliding is True

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['has_brep_collision'] is True
    assert decoded['first_collision_time_s'] == pytest.approx(1.0, abs=1e-6)
    assert decoded['colliding_pair'] == ['slider', 'target']
