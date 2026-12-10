"""Tests for Sprint 9 Track 2 — In-Context References & Product Envelopes.

Covers:
- Exact SE(3) rigid-transform projection (``T_target^{-1} @ T_source``) for
  ``point``, ``axis``, and ``plane`` references under coupled translations + rotations
- Automatic ``InContextGraph`` refresh after ``assembly.solve()``
- Topological ordering and cycle detection (self, 2-node, and 3-node cycles)
- ``BoxEnvelope`` and ``CylinderEnvelope`` classification (``inside``, ``outside``,
  ``crossing``) and ``keep_in`` / ``keep_out`` violation reporting
- Strict Pint ``TypeError`` refusals on bare floats/ints
- Fresh-subprocess zero-OCC import probe
"""

from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    BoxEnvelope,
    CylinderEnvelope,
    EnvelopeQueryResult,
    InContextGraph,
    InContextReference,
    PartInstance,
    ResolvedInContextGeometry,
    query_envelope,
)
from kenforma.units import UnitSystem, degree, mm

_UNITS = UnitSystem('mm', 'degree')


class _BoxPart:
    """Minimal Part-like stub exposing ``bbox_si()`` in SI metres."""

    def __init__(self, lo_mm: tuple[float, float, float], hi_mm: tuple[float, float, float]):
        self._lo = tuple(v * 1e-3 for v in lo_mm)
        self._hi = tuple(v * 1e-3 for v in hi_mm)

    def bbox_si(self) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        return self._lo, self._hi


def _inst(name: str, lo_mm=(0.0, 0.0, 0.0), hi_mm=(10.0, 10.0, 10.0)) -> PartInstance:
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=_BoxPart(lo_mm, hi_mm),
        units=_UNITS,
    )


# ---------------------------------------------------------------------------
# 1. Zero-OCC import probe
# ---------------------------------------------------------------------------


def test_in_context_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.assembly import (\n'
        '    InContextReference, ResolvedInContextGeometry, InContextGraph,\n'
        '    BoxEnvelope, CylinderEnvelope, EnvelopeQueryResult, query_envelope,\n'
        ')\n'
        'assert callable(query_envelope)\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


# ---------------------------------------------------------------------------
# 2. SE(3) rigid-transform projection & post-solve update
# ---------------------------------------------------------------------------


def test_in_context_se3_projection_point_axis_plane():
    asm = Assembly('se3_test', _UNITS, base_path=Path('/tmp'))
    src = _inst('housing')
    tgt = _inst('bracket')
    asm._instances.extend((src, tgt))

    # Source rotated +90 deg about Z and translated (100, 0, 20) mm
    src.rotate_z(90.0 * degree)
    src.translate(100.0 * mm, 0.0 * mm, 20.0 * mm)
    # Target rotated +90 deg about X and translated (100, 50, 20) mm
    tgt.rotate_x(90.0 * degree)
    tgt.translate(100.0 * mm, 50.0 * mm, 20.0 * mm)

    graph = InContextGraph(asm)
    graph.add_reference(
        InContextReference.point('boss_pt', 'housing', 'bracket', (10.0 * mm, 0.0 * mm, 0.0 * mm))
    )
    graph.add_reference(
        InContextReference.axis(
            'bore_axis', 'housing', 'bracket', (0.0 * mm, 0.0 * mm, 5.0 * mm), (1.0, 0.0, 0.0)
        )
    )
    graph.add_reference(
        InContextReference.plane(
            'mount_face', 'housing', 'bracket', (0.0 * mm, 0.0 * mm, 0.0 * mm), (0.0, 0.0, 1.0)
        )
    )

    resolved = graph.update()
    assert graph.update_count == 1
    assert graph.topological_order() == ['housing', 'bracket']

    # Verify exact T_target^{-1} @ T_source against direct matrix algebra
    T_rel = np.linalg.inv(tgt.transform) @ src.transform

    res_pt = resolved['boss_pt']
    assert isinstance(res_pt, ResolvedInContextGeometry)
    exp_pt = (T_rel @ np.array([0.010, 0.0, 0.0, 1.0]))[:3]
    assert np.allclose(res_pt.point_target_m, exp_pt, atol=1e-12)
    assert res_pt.direction_target is None

    res_ax = resolved['bore_axis']
    exp_ax_p = (T_rel @ np.array([0.0, 0.0, 0.005, 1.0]))[:3]
    exp_ax_d = T_rel[:3, :3] @ np.array([1.0, 0.0, 0.0])
    assert np.allclose(res_ax.point_target_m, exp_ax_p, atol=1e-12)
    assert np.allclose(res_ax.direction_target, exp_ax_d, atol=1e-12)

    res_pl = resolved['mount_face']
    exp_pl_n = T_rel[:3, :3] @ np.array([0.0, 0.0, 1.0])
    assert np.allclose(res_pl.direction_target, exp_pl_n, atol=1e-12)
    assert res_pl.to_dict()['kind'] == 'plane'


def test_in_context_auto_updates_after_assembly_solve():
    asm = Assembly('auto_update', _UNITS, base_path=Path('/tmp'))
    base = _inst('base')
    slider = _inst('slider')
    asm._instances.extend((base, slider))

    asm.mate_fixed(base, name='ground')
    slider.translate(5.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.mate_distance(
        base.face('+X', point=np.zeros(3)),
        slider.face('-X', point=np.zeros(3)),
        distance=40.0 * mm,
        name='slide_x',
    )

    graph = InContextGraph(asm)
    graph.add_reference(
        InContextReference.point('origin_ref', 'base', 'slider', (0.0 * mm, 0.0 * mm, 0.0 * mm))
    )
    assert graph.update_count == 0

    solve_res = asm.solve()
    assert solve_res.converged
    assert graph.update_count == 1

    # Slider is at x = +40 mm (with -X facing +X, or rotated), so check exact inverse
    T_rel = np.linalg.inv(slider.transform) @ base.transform
    expected = T_rel[:3, 3]
    assert np.allclose(graph.get_resolved('origin_ref').point_target_m, expected, atol=1e-9)


# ---------------------------------------------------------------------------
# 3. Cycle detection & DAG topological ordering
# ---------------------------------------------------------------------------


def test_in_context_cycle_detection_self_2node_and_3node():
    # Self-cycle refused on construction
    with pytest.raises(ValueError, match='Circular'):
        InContextReference.point('self', 'a', 'a', (0 * mm, 0 * mm, 0 * mm))

    # 2-node cycle: a -> b, then b -> a
    g2 = InContextGraph()
    g2.add_reference(InContextReference.point('ab', 'a', 'b', (0 * mm, 0 * mm, 0 * mm)))
    with pytest.raises(ValueError, match='cycle'):
        g2.add_reference(InContextReference.point('ba', 'b', 'a', (0 * mm, 0 * mm, 0 * mm)))
    # Graph remains valid & atomic after refusal
    assert g2.topological_order() == ['a', 'b']

    # 3-node cycle: a -> b -> c, then c -> a
    g3 = InContextGraph()
    g3.add_reference(InContextReference.point('ab', 'a', 'b', (0 * mm, 0 * mm, 0 * mm)))
    g3.add_reference(InContextReference.point('bc', 'b', 'c', (0 * mm, 0 * mm, 0 * mm)))
    assert g3.topological_order() == ['a', 'b', 'c']
    with pytest.raises(ValueError, match='cycle'):
        g3.add_reference(InContextReference.point('ca', 'c', 'a', (0 * mm, 0 * mm, 0 * mm)))
    assert g3.topological_order() == ['a', 'b', 'c']


# ---------------------------------------------------------------------------
# 4. BoxEnvelope & CylinderEnvelope keep_in / keep_out queries
# ---------------------------------------------------------------------------


def test_box_envelope_keep_in_and_keep_out():
    asm = Assembly('env_box', _UNITS, base_path=Path('/tmp'))
    p_in = _inst('inside_part', (10, 10, 10), (30, 30, 30))
    p_cross = _inst('crossing_part', (90, 10, 10), (110, 30, 30))
    p_out = _inst('outside_part', (150, 10, 10), (170, 30, 30))
    asm._instances.extend((p_in, p_cross, p_out))

    box = BoxEnvelope.from_quantities(
        'chassis_bay',
        (0.0 * mm, 0.0 * mm, 0.0 * mm),
        (100.0 * mm, 100.0 * mm, 100.0 * mm),
    )

    res_in = query_envelope(asm, box, mode='keep_in')
    assert isinstance(res_in, EnvelopeQueryResult)
    assert res_in.passed is False
    assert res_in.inside == ('inside_part',)
    assert res_in.crossing == ('crossing_part',)
    assert res_in.outside == ('outside_part',)
    assert res_in.violations == ('crossing_part', 'outside_part')

    res_out = query_envelope(asm, box, mode='keep_out')
    assert res_out.passed is False
    assert res_out.violations == ('inside_part', 'crossing_part')
    assert res_out.to_dict()['mode'] == 'keep_out'

    # Passing keep_in when all components are inside
    asm_ok = Assembly('env_ok', _UNITS, base_path=Path('/tmp'))
    asm_ok._instances.append(p_in)
    assert query_envelope(asm_ok, box, mode='keep_in').passed is True


def test_cylinder_envelope_keep_in_and_keep_out():
    asm = Assembly('env_cyl', _UNITS, base_path=Path('/tmp'))
    # Cylinder: origin (0,0,0), axis +Z, R=50 mm, H=100 mm
    p_in = _inst('core', (-10, -10, 10), (10, 10, 80))
    p_cross = _inst('rim', (40, -5, 20), (60, 5, 40))
    p_out_rad = _inst('far_radial', (70, 0, 20), (80, 10, 40))
    p_out_ax = _inst('far_axial', (-5, -5, 110), (5, 5, 120))
    asm._instances.extend((p_in, p_cross, p_out_rad, p_out_ax))

    cyl = CylinderEnvelope.from_quantities(
        'rotor_keepout',
        origin=(0.0 * mm, 0.0 * mm, 0.0 * mm),
        axis=(0.0, 0.0, 1.0),
        radius=50.0 * mm,
        height=100.0 * mm,
    )

    res_in = query_envelope(asm, cyl, mode='keep_in')
    assert res_in.inside == ('core',)
    assert res_in.crossing == ('rim',)
    assert res_in.outside == ('far_radial', 'far_axial')
    assert res_in.violations == ('rim', 'far_radial', 'far_axial')

    res_out = query_envelope(asm, cyl, mode='keep_out')
    assert res_out.violations == ('core', 'rim')

    # Check BoxEnvelope.from_center_size equivalence
    box_cs = BoxEnvelope.from_center_size(
        'centered',
        center=(0.0 * mm, 0.0 * mm, 50.0 * mm),
        size=(40.0 * mm, 40.0 * mm, 80.0 * mm),
    )
    assert np.allclose(box_cs.min_corner_m, (-0.02, -0.02, 0.01))
    assert np.allclose(box_cs.max_corner_m, (0.02, 0.02, 0.09))
    assert math.isclose(cyl.radius_m, 0.05)


# ---------------------------------------------------------------------------
# 5. Strict Pint TypeError & ValueError refusals
# ---------------------------------------------------------------------------


def test_in_context_and_envelope_pint_refusals():
    with pytest.raises(TypeError):
        InContextReference.point('bad', 'a', 'b', (10.0, 0.0 * mm, 0.0 * mm))
    with pytest.raises(TypeError):
        BoxEnvelope.from_quantities('bad', (0.0, 0.0, 0.0), (10.0 * mm, 10.0 * mm, 10.0 * mm))
    with pytest.raises(TypeError):
        CylinderEnvelope.from_quantities(
            'bad', (0 * mm, 0 * mm, 0 * mm), (0, 0, 1), 25.0, 50.0 * mm
        )
    with pytest.raises(ValueError):
        BoxEnvelope.from_quantities(
            'bad_bounds', (10 * mm, 0 * mm, 0 * mm), (5 * mm, 10 * mm, 10 * mm)
        )
    with pytest.raises(ValueError):
        asm = Assembly('bad_mode', _UNITS, base_path=Path('/tmp'))
        box = BoxEnvelope.from_quantities(
            'b', (0 * mm, 0 * mm, 0 * mm), (10 * mm, 10 * mm, 10 * mm)
        )
        query_envelope(asm, box, mode='invalid')
