"""
tests/test_configurations_design_table.py
=========================================
Tests for parametric Part Configurations, Design Tables (CSV/JSON),
parent/child inheritance with cycle detection, lightweight Assembly
configuration resolution, and OCC solid-volume parity across configs.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.part import (
    ConfigurationSpec,
    DesignTable,
    LightweightComponentRef,
    Part,
    ResolvedAssemblyConfig,
    resolve_assembly_configuration,
)
from kenforma.units import UnitSystem, degree, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
_UNITS = UnitSystem('mm', 'degree')


def _make_block_with_boss(width, height, depth, boss_height=10 * mm) -> Part:
    """Parametric part factory: rectangular block + optional top boss."""
    part = Part(name='family_block', units=_UNITS)

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (width, 0 * mm), (width, height), (0 * mm, height)],
            name='rect',
        )
        return sk

    part.extrude(base_sk, depth=depth, name='Base')

    top_pl = part.plane_from_face('Base.top')

    @part.sketch(top_pl, name='boss_sk')
    def boss_sk(sk):
        sk.polyline(
            [(2 * mm, 2 * mm), (12 * mm, 2 * mm), (12 * mm, 12 * mm), (2 * mm, 12 * mm)],
            name='boss_rect',
        )
        return sk

    part.extrude(boss_sk, depth=boss_height, name='TopBoss')
    return part


def _sample_table() -> DesignTable:
    return DesignTable(
        configs=[
            ConfigurationSpec(
                name='Small',
                params={'width': 20 * mm, 'height': 20 * mm, 'depth': 10 * mm, 'boss_height': 5 * mm},
            ),
            ConfigurationSpec(
                name='Medium',
                parent='Small',
                params={'width': 40 * mm, 'height': 30 * mm},
            ),
            ConfigurationSpec(
                name='Medium_NoBoss',
                parent='Medium',
                suppressed_features=frozenset({'TopBoss'}),
            ),
        ],
        dimensional_params={
            'width': 'length',
            'height': 'length',
            'depth': 'length',
            'boss_height': 'length',
        },
        name='BlockFamily',
    )


class TestDesignTableCore:
    """Part family tables, inheritance, cycle refusal, CSV/JSON round-trip, Pint checks."""

    def test_inheritance_and_build_part_suppression(self):
        table = _sample_table()
        assert table.names == ('Small', 'Medium', 'Medium_NoBoss')
        assert len(table) == 3

        resolved = table.resolve('Medium_NoBoss')
        assert resolved.params['width'].to('mm').magnitude == pytest.approx(40.0)
        assert resolved.params['height'].to('mm').magnitude == pytest.approx(30.0)
        assert resolved.params['depth'].to('mm').magnitude == pytest.approx(10.0)
        assert resolved.suppressed_features == frozenset({'TopBoss'})

        p_med = table.build_part(_make_block_with_boss, 'Medium')
        assert p_med._active_design_config == 'Medium'
        assert not p_med.get_feature('TopBoss').suppressed

        p_noboss = table.build_part(_make_block_with_boss, 'Medium_NoBoss')
        assert p_noboss._active_design_config == 'Medium_NoBoss'
        assert p_noboss.get_feature('TopBoss').suppressed is True

    def test_inheritance_cycle_and_unknown_parent_refused(self):
        # Self-cycle refused at ConfigurationSpec construction
        with pytest.raises(ValueError, match='cycle'):
            ConfigurationSpec(name='Loop', parent='Loop')

        # 2-node cycle A -> B -> A refused at resolve()
        table = DesignTable([
            ConfigurationSpec(name='A', parent='B'),
            ConfigurationSpec(name='B', parent='A'),
        ])
        with pytest.raises(ValueError, match='cycle'):
            table.resolve('A')

        # Unknown parent refused
        table2 = DesignTable([ConfigurationSpec(name='Orphan', parent='Missing')])
        with pytest.raises(KeyError, match='unknown parent'):
            table2.resolve('Orphan')

    def test_pint_typeerror_refusals(self):
        # Bare float for length param raises TypeError
        with pytest.raises(TypeError, match='Pint Quantity'):
            DesignTable(
                configs=[ConfigurationSpec(name='Bad', params={'width': 20.0})],
                dimensional_params={'width': 'length'},
            )
        # Angle passed for length param raises TypeError
        with pytest.raises(TypeError, match='length dimensionality'):
            DesignTable(
                configs=[ConfigurationSpec(name='BadUnit', params={'width': 45 * degree})],
                dimensional_params={'width': 'length'},
            )
        # Length passed for angle param raises TypeError
        with pytest.raises(TypeError, match='angle dimensionality'):
            DesignTable(
                configs=[ConfigurationSpec(name='BadAng', params={'tilt': 10 * mm})],
                dimensional_params={'tilt': 'angle'},
            )

    def test_json_and_csv_roundtrip(self, tmp_path):
        table = _sample_table()

        json_path = tmp_path / 'family.json'
        text_json = table.to_json(json_path)
        reloaded_json = DesignTable.from_json(json_path)
        assert reloaded_json.names == table.names
        assert DesignTable.from_json(text_json).resolve('Medium_NoBoss').params['width'] == 40 * mm
        assert reloaded_json.resolve('Medium_NoBoss').suppressed_features == frozenset({'TopBoss'})

        csv_path = tmp_path / 'family.csv'
        text_csv = table.to_csv(csv_path)
        assert 'width [mm]' in text_csv
        reloaded_csv = DesignTable.from_csv(
            csv_path, dimensional_params=table.dimensional_params)
        assert reloaded_csv.names == table.names
        res_csv = reloaded_csv.resolve('Medium_NoBoss')
        assert res_csv.params['width'].to('mm').magnitude == pytest.approx(40.0)
        assert res_csv.params['depth'].to('mm').magnitude == pytest.approx(10.0)
        assert res_csv.suppressed_features == frozenset({'TopBoss'})

    def test_lightweight_assembly_configuration_filtering(self):
        asm = Assembly('cfg_asm', _UNITS, base_path=Path('/tmp'))
        base = PartInstance(name='base', source_path=Path('base.kenforma'), part=None, units=_UNITS)
        cover = PartInstance(name='cover', source_path=Path('cover.kenforma'), part=None, units=_UNITS)
        fastener = PartInstance(name='fastener', source_path=Path('bolt.kenforma'), part=None, units=_UNITS)
        asm._instances.extend((base, cover, fastener))

        asm_table = DesignTable([
            ConfigurationSpec(
                name='Full',
                params={'base': 'Medium', 'cover': 'Small', 'fastener': 'M6'},
            ),
            ConfigurationSpec(
                name='Shipping',
                parent='Full',
                params={'base': 'Medium_NoBoss'},
                suppressed_features=frozenset({'cover', 'fastener'}),
            ),
        ])

        full_cfg = resolve_assembly_configuration(
            asm, 'Shipping', lightweight=False, design_table=asm_table)
        assert isinstance(full_cfg, ResolvedAssemblyConfig)
        assert full_cfg.active_instances == ('base',)
        assert full_cfg.suppressed_instances == ('cover', 'fastener')
        assert len(full_cfg.components) == 3  # full load includes suppressed descriptors
        assert full_cfg.component_configs['base'] == 'Medium_NoBoss'

        lw_cfg = resolve_assembly_configuration(
            asm, 'Shipping', lightweight=True, design_table=asm_table)
        assert lw_cfg.lightweight is True
        assert lw_cfg.active_instances == ('base',)
        assert lw_cfg.suppressed_instances == ('cover', 'fastener')
        # Lightweight selective load omits suppressed instances and defers geometry
        assert len(lw_cfg.components) == 1
        assert isinstance(lw_cfg.components[0], LightweightComponentRef)
        assert lw_cfg.components[0].instance_name == 'base'
        assert lw_cfg.components[0].loaded_geometry is False
        assert lw_cfg.to_dict()['lightweight'] is True

    def test_fresh_subprocess_zero_occ_import_probe(self):
        script = (
            'import sys\n'
            'from kenforma.part import (\n'
            '    ConfigurationSpec, DesignTable, resolve_assembly_configuration,\n'
            ')\n'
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


@pytest.mark.occ
class TestDesignTableOccVolumes:
    """Verify distinct, exact watertight B-Rep solid volumes across configs."""

    def test_distinct_volumes_for_small_medium_and_suppressed_boss(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export.step import FeatureEvaluator

        table = _sample_table()
        volumes: dict[str, float] = {}
        for cfg in ('Small', 'Medium', 'Medium_NoBoss'):
            part = table.build_part(_make_block_with_boss, cfg)
            solid, _ = FeatureEvaluator(part).evaluate(use_cache=False)
            assert solid is not None
            assert BRepCheck_Analyzer(solid).IsValid()
            props = GProp_GProps()
            brepgprop.VolumeProperties(solid, props)
            volumes[cfg] = float(props.Mass())

        # Small: 20*20*10 + 10*10*5 = 4,500 mm^3
        # Medium: 40*30*10 + 10*10*5 = 12,500 mm^3
        # Medium_NoBoss: 40*30*10 = 12,000 mm^3
        assert volumes['Small'] == pytest.approx(4500.0, rel=1e-4)
        assert volumes['Medium'] == pytest.approx(12500.0, rel=1e-4)
        assert volumes['Medium_NoBoss'] == pytest.approx(12000.0, rel=1e-4)
