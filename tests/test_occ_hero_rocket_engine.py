"""Tests for Hero Assembly v7 — OCC 5-solid liquid rocket engine (Sprint 85 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_hero_rocket_engine import (
    RocketEngineSpec,
    analyze_hero_rocket_engine,
    build_hero_rocket_engine_brep,
    export_hero_rocket_engine_step,
)
from kenforma.units import mm


def test_hero_rocket_engine_propulsion_analysis() -> None:
    spec = RocketEngineSpec(
        chamber_radius=55.0 * mm,
        throat_radius=30.0 * mm,
        exit_radius=95.0 * mm,
        chamber_pressure_mpa=6.5,
    )
    ana = analyze_hero_rocket_engine(spec)
    assert ana.expansion_ratio == pytest.approx((95.0 / 30.0) ** 2, rel=1e-4)
    assert ana.contraction_ratio == pytest.approx((55.0 / 30.0) ** 2, rel=1e-4)
    assert 0.5 < ana.l_star_m < 1.5
    assert ana.mass_flow_kg_s > 8.0
    assert ana.thrust_vac_kn > 25.0
    assert ana.thrust_vac_kn > ana.thrust_sl_kn > 20.0
    assert 280.0 < ana.isp_vac_s < 370.0
    assert ana.chamber_wall_sf > 4.0


def test_hero_rocket_engine_rejects_bad_inputs() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        analyze_hero_rocket_engine(RocketEngineSpec(throat_radius=30.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='throat_radius'):
        analyze_hero_rocket_engine(RocketEngineSpec(chamber_radius=25.0 * mm, throat_radius=30.0 * mm))


@pytest.mark.occ
def test_hero_rocket_engine_5solid_brep_and_step(tmp_path: Path) -> None:
    spec = RocketEngineSpec()
    res = build_hero_rocket_engine_brep(spec)
    assert res.is_valid is True
    assert res.n_solids == 5
    assert len(res.components) == 5
    assert [c.name for c in res.components] == [
        'regen_bell_nozzle',
        'pintle_injector_head',
        'propellant_manifold_ring',
        'gimbal_mount_yoke',
        'throat_cooling_jacket',
    ]
    for comp in res.components:
        assert comp.is_valid is True
        assert comp.volume_mm3 > 10_000.0
        assert comp.mass_kg > 0.1
    assert res.total_mass_kg > 10.0
    cx, cy, cz = res.overall_com_mm
    assert abs(cy) < 1.0
    assert -350.0 < cz < 50.0

    step_file = export_hero_rocket_engine_step(res, tmp_path / 'hero_rocket_engine.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 15_000


def test_hero_rocket_engine_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.occ_hero_rocket_engine import RocketEngineSpec, analyze_hero_rocket_engine\n'
        'ana = analyze_hero_rocket_engine(RocketEngineSpec())\n'
        'assert ana.thrust_vac_kn > 20.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
