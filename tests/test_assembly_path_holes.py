"""
tests/test_assembly_path_holes.py
=================================
Tests for Phase 2 Assembly features:
- True curve-following ``Assembly.mate_path`` (polylines, circular arcs,
  3D cubic splines / helices, closest-point projection, ``follow_tangent``)
- Top-down multi-part ``Assembly.hole_series`` with strict Pint validation
  and per-component local frames.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest
from scipy.spatial.transform import Rotation

from kenforma.assembly import (
    Assembly,
    ComponentHoleEntry,
    HoleSeries,
    HoleStageSpec,
    PartInstance,
    PathCurve,
)
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
_UNITS = UnitSystem('mm', 'degree')


def _inst(name: str) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'), part=None, units=_UNITS,
    )


def _world(inst: PartInstance, local: np.ndarray) -> np.ndarray:
    return (inst.transform @ np.append(np.asarray(local, float), 1.0))[:3]


class TestCurvePathMate:
    """True curve-following mate_path: arc, 3D helix/spline, polyline, tangent."""

    def test_circular_arc_free_and_follow_tangent_converge(self):
        asm = Assembly('curve_arc_tangent', _UNITS, base_path=Path('/tmp'))
        track, carriage = _inst('track'), _inst('carriage')
        asm._instances.extend((track, carriage))
        asm.mate_fixed(track, name='ground')

        # Quarter-circle arc of radius 40 mm in XY plane (0 -> 90 deg)
        arc = PathCurve.from_arc(
            center=(0 * mm, 0 * mm, 0 * mm),
            radius=40 * mm,
            normal=(0.0, 0.0, 1.0),
            start_angle=0 * degree,
            sweep_angle=90 * degree,
        )
        assert arc.total_length == pytest.approx(0.040 * math.pi / 2.0, rel=1e-9)

        carriage.translate(20 * mm, 25 * mm, 10 * mm)
        asm.mate_path(
            carriage.vertex('pin', point=np.zeros(3)),
            track.path('arc_rail', curve=arc),
            percent=0.5,
            pitch_control='follow_tangent',
            name='arc_follow',
        )
        res = asm.solve()
        assert res.converged, res.summary()
        assert res.residual < 1e-7

        # Midpoint at 45 deg: (R cos 45, R sin 45, 0)
        p_w = _world(carriage, np.zeros(3))
        expected_p = np.array([0.040 * math.cos(math.pi / 4.0),
                               0.040 * math.sin(math.pi / 4.0), 0.0])
        assert np.allclose(p_w, expected_p, atol=1e-6)

        # Follower +X axis must align with arc tangent (-sin 45, cos 45, 0)
        x_w = carriage.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
        expected_t = np.array([-math.sin(math.pi / 4.0), math.cos(math.pi / 4.0), 0.0])
        assert np.allclose(x_w, expected_t, atol=1e-6)

    def test_circular_arc_free_closest_point_projection(self):
        asm = Assembly('curve_arc_free', _UNITS, base_path=Path('/tmp'))
        track, pin = _inst('track'), _inst('pin')
        asm._instances.extend((track, pin))
        asm.mate_fixed(track, name='ground')

        arc = PathCurve.from_arc(
            center=(0 * mm, 0 * mm, 0 * mm),
            radius=30 * mm,
            start_angle=0 * degree,
            sweep_angle=180 * degree,
        )
        pin.translate(0 * mm, 45 * mm, 8 * mm)
        asm.mate_path(
            pin.vertex('tip', point=np.zeros(3)),
            track.path('semi', curve=arc),
            name='arc_free',
        )
        res = asm.solve()
        assert res.converged, res.summary()
        assert res.residual < 1e-7
        p_w = _world(pin, np.zeros(3))
        assert np.allclose(p_w, [0.0, 0.030, 0.0], atol=1e-6)

    def test_3d_helix_spline_follow_tangent_converges(self):
        asm = Assembly('curve_helix_3d', _UNITS, base_path=Path('/tmp'))
        cam, follower = _inst('cam'), _inst('follower')
        asm._instances.extend((cam, follower))
        asm.mate_fixed(cam, name='ground')

        helix = PathCurve.from_helix(radius=25 * mm, pitch=20 * mm, turns=1.0)
        follower.translate(10 * mm, 10 * mm, 5 * mm)
        asm.mate_path(
            follower.vertex('roller', point=np.zeros(3)),
            cam.path('groove', curve=helix),
            percent=0.25,
            pitch_control='follow_tangent',
            name='helix_mate',
        )
        res = asm.solve()
        assert res.converged, res.summary()
        assert res.residual < 1e-7

        q_exp, t_exp, _ = helix.evaluate_percent(0.25)
        assert np.allclose(_world(follower, np.zeros(3)), q_exp, atol=1e-6)
        x_w = follower.transform[:3, :3] @ np.array([1.0, 0.0, 0.0])
        assert np.allclose(x_w, t_exp, atol=1e-6)

    def test_multipoint_3d_polyline_auto_curve(self):
        asm = Assembly('curve_poly_3d', _UNITS, base_path=Path('/tmp'))
        rail, slider = _inst('rail'), _inst('slider')
        asm._instances.extend((rail, slider))
        asm.mate_fixed(rail, name='ground')

        pts = np.array([
            [0.0, 0.0, 0.0],
            [0.020, 0.0, 0.0],
            [0.020, 0.020, 0.0],
            [0.020, 0.020, 0.020],
        ])
        slider.translate(5 * mm, 12 * mm, 3 * mm)
        asm.mate_path(
            slider.vertex('tip', point=np.zeros(3)),
            rail.path('l_track', points=pts),
            distance=30 * mm,  # 20 mm along +X, then 10 mm along +Y
            name='poly_dist',
        )
        res = asm.solve()
        assert res.converged, res.summary()
        assert res.residual < 1e-7
        assert np.allclose(_world(slider, np.zeros(3)), [0.020, 0.010, 0.0], atol=1e-6)

    def test_invalid_pitch_control_and_distance_refused(self):
        asm = Assembly('curve_bad', _UNITS, base_path=Path('/tmp'))
        rail, slider = _inst('rail'), _inst('slider')
        asm._instances.extend((rail, slider))
        arc = PathCurve.from_arc((0 * mm, 0 * mm, 0 * mm), 20 * mm)
        with pytest.raises(ValueError, match='pitch_control'):
            asm.mate_path(
                slider.vertex('tip', point=np.zeros(3)),
                rail.path('a', curve=arc),
                pitch_control='invalid_mode',
            )
        with pytest.raises(ValueError):
            asm.mate_path(
                slider.vertex('tip', point=np.zeros(3)),
                rail.path('a', curve=arc),
                distance=500 * mm,  # exceeds arc length (~31.4 mm)
            )


class TestAssemblyHoleSeries:
    """Top-down multi-part aligned Hole Series across mated components."""

    def test_three_plate_mated_stack_local_frames_and_stages(self):
        asm = Assembly('three_plate_stack', _UNITS, base_path=Path('/tmp'))
        top, mid, bot = _inst('top_plate'), _inst('mid_spacer'), _inst('bot_block')
        asm._instances.extend((top, mid, bot))

        # Place 3 plates along Z with different translations and a 90-deg Z rotation on mid
        top.transform = np.eye(4)
        top.transform[:3, 3] = [0.0, 0.0, 0.020]

        mid.transform = np.eye(4)
        mid.transform[:3, :3] = Rotation.from_euler('Z', 90.0, degrees=True).as_matrix()
        mid.transform[:3, 3] = [0.005, -0.003, 0.012]

        bot.transform = np.eye(4)
        bot.transform[:3, 3] = [0.0, 0.0, 0.0]

        hs = asm.hole_series(
            [top, mid, bot],
            origin=(15 * mm, 10 * mm, 28 * mm),
            axis=(0.0, 0.0, -1.0),
            start_type='counterbore',
            start_diameter=6.6 * mm,
            cbore_diameter=11.0 * mm,
            cbore_depth=6.0 * mm,
            middle_diameter=7.0 * mm,
            end_type='tapped',
            end_diameter=5.0 * mm,
            end_depth=12.0 * mm,
            thread_spec='M6x1.0',
            component_thicknesses=(8 * mm, 8 * mm, 12 * mm),
            name='M6_Stack',
        )
        assert isinstance(hs, HoleSeries)
        assert len(hs.entries) == 3
        assert asm.hole_series_list == [hs]

        e_top = hs.entry_for('top_plate')
        e_mid = hs.entry_for('mid_spacer')
        e_bot = hs.entry_for('bot_block')

        assert e_top.role == 'start' and e_top.stage.hole_type == 'counterbore'
        assert e_top.stage.cbore_diameter_si == pytest.approx(0.011)
        assert e_top.stage.cbore_depth_si == pytest.approx(0.006)
        assert e_mid.role == 'middle' and e_mid.stage.hole_type == 'clearance'
        assert e_mid.stage.diameter_si == pytest.approx(0.007)
        assert e_bot.role == 'end' and e_bot.stage.hole_type == 'tapped'
        assert e_bot.stage.thread_spec == 'M6x1.0'
        assert e_bot.stage.depth_si == pytest.approx(0.012)

        # Every component's local entry point & axis maps back to the exact world ray
        for inst, entry in ((top, e_top), (mid, e_mid), (bot, e_bot)):
            assert np.allclose(_world(inst, entry.entry_point_local), entry.entry_point_world, atol=1e-12)
            ax_w = inst.transform[:3, :3] @ entry.axis_local
            assert np.allclose(ax_w, [0.0, 0.0, -1.0], atol=1e-12)

        # World entry Z descends by each plate thickness: 28 -> 20 -> 12 mm
        assert e_top.entry_point_world[2] == pytest.approx(0.028)
        assert e_mid.entry_point_world[2] == pytest.approx(0.020)
        assert e_bot.entry_point_world[2] == pytest.approx(0.012)

        d = hs.to_dict()
        assert d['name'] == 'M6_Stack'
        assert len(d['entries']) == 3

    def test_pint_typeerror_and_validation_refusals(self):
        asm = Assembly('hs_refusals', _UNITS, base_path=Path('/tmp'))
        a, b = _inst('a'), _inst('b')
        asm._instances.extend((a, b))

        # Bare float origin raises TypeError
        with pytest.raises(TypeError):
            asm.hole_series(
                [a, b], origin=(0.0, 0.0, 10.0),
                start_type='clearance', start_diameter=6 * mm,
                end_type='clearance',
            )
        # Bare float diameter raises TypeError
        with pytest.raises(TypeError):
            asm.hole_series(
                [a, b], origin=(0 * mm, 0 * mm, 10 * mm),
                start_type='clearance', start_diameter=6.0,
                end_type='clearance',
            )
        # Fewer than 2 components raises ValueError
        with pytest.raises(ValueError, match='at least 2'):
            asm.hole_series(
                [a], origin=(0 * mm, 0 * mm, 10 * mm),
                start_type='clearance', start_diameter=6 * mm,
                end_type='clearance',
            )
        # Counterbore smaller than through-hole raises ValueError
        with pytest.raises(ValueError, match='cbore_diameter'):
            asm.hole_series(
                [a, b], origin=(0 * mm, 0 * mm, 10 * mm),
                start_type='counterbore', start_diameter=8 * mm,
                cbore_diameter=6 * mm, cbore_depth=3 * mm,
                end_type='clearance',
            )
        # Blind end without end_depth raises ValueError
        with pytest.raises(ValueError, match='end_depth'):
            asm.hole_series(
                [a, b], origin=(0 * mm, 0 * mm, 10 * mm),
                start_type='clearance', start_diameter=6 * mm,
                end_type='blind',
            )

    def test_fresh_subprocess_zero_occ_import_probe(self):
        script = (
            'import sys\n'
            'from kenforma.assembly import Assembly, PathCurve, HoleSeries\n'
            'assert hasattr(Assembly, "hole_series")\n'
            'assert hasattr(Assembly, "mate_path")\n'
            'occ = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
            'assert not occ, f"Unexpected OCC imports: {occ}"\n'
            'print("PROBE OK")\n'
        )
        env = dict(os.environ)
        env['PYTHONPATH'] = str(REPO_ROOT)
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=60,
        )
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        assert 'PROBE OK' in proc.stdout
