"""Tests for Sprint 15 Option B Track 2 — Motion Study Kinematics & Swept Envelopes.

Covers:
- Fresh-subprocess zero-OCC import probe
- Multi-stage gear-train ratio verification (external & internal mesh)
- Rack-and-pinion linear stroke verification
- Cam-follower harmonic lift curve & oscillating driver
- Dynamic AABB collision detection, ``first_collision_time_s`` interpolation,
  and union ``SweptVolumeEnvelope`` bounds across ``[0, T]``
- Strict Pint ``TypeError`` refusals and circular coupling cycle detection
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
    KinematicCoupling,
    MotionCollisionEvent,
    MotionStudyEngine,
    MotionTrajectoryResult,
    MotorDriver,
    PartInstance,
    SweptVolumeEnvelope,
)
from kenforma.units import UnitSystem, degree, mm, second

_UNITS = UnitSystem('mm', 'degree')


class _BoxPart:
    def __init__(self, lo_mm: tuple[float, float, float], hi_mm: tuple[float, float, float]):
        self._lo = tuple(v * 1e-3 for v in lo_mm)
        self._hi = tuple(v * 1e-3 for v in hi_mm)

    def bbox_si(self):
        return self._lo, self._hi


def _inst(name: str, lo_mm=(0.0, 0.0, 0.0), hi_mm=(10.0, 10.0, 10.0)) -> PartInstance:
    return PartInstance(
        name=name,
        source_path=Path(f'{name}.kenforma'),
        part=_BoxPart(lo_mm, hi_mm),
        units=_UNITS,
    )


def test_motion_kinematics_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.assembly import (\n'
        '    MotorDriver, KinematicCoupling, SweptVolumeEnvelope,\n'
        '    MotionCollisionEvent, MotionTrajectoryResult, MotionStudyEngine,\n'
        ')\n'
        'assert callable(MotionStudyEngine)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_gear_train_ratio_and_swept_envelope():
    asm = Assembly('gear_train', _UNITS, base_path=Path('/tmp'))
    g1 = _inst('pinion', (-10, -10, 0), (10, 10, 5))
    g2 = _inst('gear', (-20, -20, 0), (20, 20, 5))
    g3 = _inst('ring', (-30, -30, 0), (30, 30, 5))
    g2.translate(30.0 * mm, 0.0 * mm, 0.0 * mm)
    g3.translate(80.0 * mm, 0.0 * mm, 0.0 * mm)
    asm._instances.extend((g1, g2, g3))

    eng = MotionStudyEngine(asm)
    # 60 RPM -> 1 rev/sec = 2*pi rad in 1 s
    eng.add_driver(MotorDriver.rotary_rpm('pinion', 60.0, axis=(0, 0, 1)))
    eng.add_coupling(
        KinematicCoupling.gear(
            'pinion', 'gear', driver_teeth=12, driven_teeth=24, pivot=(30.0 * mm, 0.0 * mm, 0.0 * mm)
        )
    )
    eng.add_coupling(
        KinematicCoupling.gear(
            'gear', 'ring', driver_teeth=24, driven_teeth=48, pivot=(80.0 * mm, 0.0 * mm, 0.0 * mm), internal=True
        )
    )

    res = eng.run(1.0 * second, n_steps=17, check_collisions=False)
    assert isinstance(res, MotionTrajectoryResult)
    assert res.displacements['pinion'][-1] == pytest.approx(2.0 * math.pi)
    assert res.displacements['gear'][-1] == pytest.approx(-math.pi)
    assert res.displacements['ring'][-1] == pytest.approx(-0.5 * math.pi)

    # Pinion rotates full 360 deg: swept XY half-width expands to 10*sqrt(2) mm
    env = res.swept_envelopes['pinion']
    assert isinstance(env, SweptVolumeEnvelope)
    diag = 0.010 * math.sqrt(2.0)
    assert env.max_corner_m[0] == pytest.approx(diag, rel=1e-3)
    assert env.min_corner_m[0] == pytest.approx(-diag, rel=1e-3)


def test_rack_and_pinion_and_cam_follower():
    asm = Assembly('rack_cam', _UNITS, base_path=Path('/tmp'))
    shaft = _inst('shaft', (-5, -5, 0), (5, 5, 10))
    rack = _inst('rack', (0, 20, 0), (40, 30, 10))
    follower = _inst('follower', (-5, -5, 20), (5, 5, 30))
    asm._instances.extend((shaft, rack, follower))

    eng = MotionStudyEngine(asm)
    # 30 RPM -> 0.5 rev/s -> pi rad in 1.0 s
    eng.add_driver(MotorDriver.rotary_rpm('shaft', 30.0, axis=(0, 0, 1)))
    eng.add_coupling(
        KinematicCoupling.rack_and_pinion('shaft', 'rack', pitch_radius=20.0 * mm, axis=(1, 0, 0))
    )
    eng.add_coupling(
        KinematicCoupling.cam_follower('shaft', 'follower', lift=12.0 * mm, axis=(0, 0, 1), lobes=1)
    )

    res = eng.run(1.0 * second, n_steps=21, check_collisions=False)
    # Rack stroke = R * theta = 0.020 * pi m
    assert res.displacements['rack'][-1] == pytest.approx(0.020 * math.pi)
    assert res.trajectories['rack'][-1][0, 3] == pytest.approx(0.020 * math.pi)
    # At theta = pi, 1-lobe cam reaches peak lift = 12 mm = 0.012 m
    assert res.displacements['follower'][-1] == pytest.approx(0.012)
    assert res.swept_envelopes['follower'].max_corner_m[2] == pytest.approx(0.042)


def test_dynamic_collision_detection_and_first_collision_time():
    asm = Assembly('collision_check', _UNITS, base_path=Path('/tmp'))
    piston = _inst('piston', (0, 0, 0), (10, 10, 10))
    wall = _inst('wall', (30, 0, 0), (40, 10, 10))
    asm._instances.extend((piston, wall))

    eng = MotionStudyEngine(asm)
    # Piston moves +20 mm/s along +X; initial gap is 20 mm (x=10 to x=30) -> contact at t = 1.0 s!
    eng.add_driver(MotorDriver.linear_velocity('piston', 20.0 * mm / second, axis=(1, 0, 0)))

    res = eng.run(2.0 * second, n_steps=41)
    assert res.first_collision_time_s is not None
    assert res.first_collision_time_s == pytest.approx(1.0, abs=0.06)
    assert len(res.collisions) > 0
    assert isinstance(res.collisions[0], MotionCollisionEvent)
    assert res.min_clearance_m < 0.0
    assert res.to_dict()['n_collisions'] == len(res.collisions)

    # Assembly's initial transform must remain untouched
    assert np.allclose(piston.transform, np.eye(4))

    # Ignoring the pair yields zero collisions
    res_ign = eng.run(2.0 * second, n_steps=11, ignore_pairs=[('piston', 'wall')])
    assert res_ign.first_collision_time_s is None
    assert res_ign.collisions == ()


def test_oscillating_driver_pint_refusals_and_cycle_detection():
    drv = MotorDriver.oscillating('arm', 45.0 * degree, frequency_hz=1.0, phase=0.0 * degree)
    assert drv.displacement_at(0.25) == pytest.approx(math.pi / 4.0)

    with pytest.raises(TypeError):
        MotorDriver.linear_velocity('p', 10.0)
    with pytest.raises(TypeError):
        MotorDriver.oscillating('p', 45.0, frequency_hz=1.0)
    with pytest.raises(TypeError):
        KinematicCoupling.rack_and_pinion('a', 'b', pitch_radius=20.0)
    with pytest.raises(TypeError):
        KinematicCoupling.cam_follower('a', 'b', lift=10.0)

    asm = Assembly('cycle_test', _UNITS, base_path=Path('/tmp'))
    eng = MotionStudyEngine(asm)
    with pytest.raises(TypeError):
        eng.run(2.0)

    eng.add_coupling(KinematicCoupling.gear('a', 'b', driver_teeth=10, driven_teeth=20))
    with pytest.raises(ValueError, match='cycle'):
        eng.add_coupling(KinematicCoupling.gear('b', 'a', driver_teeth=20, driven_teeth=10))
