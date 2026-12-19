"""Regression tests for Issue #214: _validate_boolean_volumes relative tolerance.

Covers:
1. Plain-tier direct unit test of ``FeatureEvaluator._validate_boolean_volumes``:
   - Accepts 0.000013% OCC BRepGProp float drift (5,503,416.277 vs 5,503,415.543 mm³);
   - Still refuses genuinely volume-inconsistent fuse (+1.0% excess) and under-sized fuse.
2. Live-OCC end-to-end test:
   - Part with multiple disjoint curved ``pipe_run`` sweeps evaluates cleanly via
     ``FeatureEvaluator(part).evaluate()`` and exports cleanly via
     ``Assembly.export_glb(..., use_occ=True, allow_fallback=False)``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.pipe import pipe_size
from kenforma.units import UnitSystem, mm


class _StubEvaluator(FeatureEvaluator):
    """Minimal FeatureEvaluator subclass with deterministic volumes (no OCC)."""

    def __init__(self, volumes_by_id: dict[int, float]) -> None:
        self._part = None
        self._volumes = volumes_by_id
        self._fuse_call_cache = None

    def _cached_solid_volume(self, shape) -> float:
        return self._volumes[id(shape)]


class TestValidateBooleanVolumesRelTol:
    def test_accepts_tiny_occ_bregprop_float_drift_on_large_disjoint_sweeps(self):
        base = object()
        tool = object()
        result = object()
        # Exact numbers from Issue #214: +0.734 mm³ over 5,503,415.543 mm³ (0.000013%).
        ev = _StubEvaluator({
            id(base): 4_400_000.000,
            id(tool): 1_103_415.543,
            id(result): 5_503_416.277,
        })
        ev._validate_boolean_volumes('fuse', result, [base, tool], inclusion=False)

    def test_still_refuses_one_percent_excess_fuse_volume(self):
        base = object()
        tool = object()
        result = object()
        v_sum = 5_503_415.543
        ev = _StubEvaluator({
            id(base): 4_400_000.000,
            id(tool): 1_103_415.543,
            id(result): v_sum * 1.01,
        })
        with pytest.raises(FeatureBuildError, match='exceeds the sum of its operands'):
            ev._validate_boolean_volumes('fuse', result, [base, tool], inclusion=False)

    def test_still_refuses_shrunk_fuse_volume_below_largest_operand(self):
        base = object()
        tool = object()
        result = object()
        ev = _StubEvaluator({
            id(base): 4_400_000.000,
            id(tool): 1_103_415.543,
            id(result): 4_350_000.000,
        })
        with pytest.raises(FeatureBuildError, match='smaller than its largest operand'):
            ev._validate_boolean_volumes('fuse', result, [base, tool], inclusion=False)


@pytest.mark.occ
def test_disjoint_curved_pipe_runs_evaluate_and_export_glb(tmp_path: Path):
    """Live OCC: multiple disjoint curved pipe_run sweeps fuse & export GLB cleanly."""
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    part = Part(
        name='disjoint_pipe_runs',
        units=UnitSystem('mm', 'degree'),
        material=Material.steel(),
        registry=ColorRegistry(),
    )
    for i in range(5):
        y_off = float(i) * 150.0
        part.pipe_run(
            [
                (0.0 * mm, y_off * mm, 0.0 * mm),
                (200.0 * mm, y_off * mm, 0.0 * mm),
                (200.0 * mm, (y_off + 80.0) * mm, 140.0 * mm),
                (380.0 * mm, (y_off + 80.0) * mm, 140.0 * mm),
            ],
            pipe_size(2, 40),
            bend_radius=80.0 * mm,
            name=f'PipeRun_{i}',
        )

    ev = FeatureEvaluator(part)
    solid, _warnings = ev.evaluate()
    assert solid is not None
    assert ev._solid_volume(solid) > 0.0

    asm = Assembly(name='PipeRunAsm', units=UnitSystem('mm', 'degree'))
    asm._instances.append(
        PartInstance(name='pipes_0', part=part, source_path='<inline>', units=part.units),
    )
    out_glb = tmp_path / 'pipes.glb'
    res = asm.export_glb(str(out_glb), use_occ=True, allow_fallback=False)
    assert out_glb.is_file()
    assert out_glb.stat().st_size > 0
    assert getattr(res, 'failed_leaves', ()) == ()
