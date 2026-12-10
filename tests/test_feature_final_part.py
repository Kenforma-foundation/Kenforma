"""Tests for Sprint 10 Track 2: Final P2 Surfacing & Part Plugins.

Covers:
- ``Part.surface_sweep`` (swept open surface along 2D/3D path)
- ``Part.pattern_table`` + ``load_pattern_table_csv`` (coordinate/CSV pattern)
- ``Part.insert_part`` (derived/insert solid from Part or ``.kenforma`` path)
- Pint ``TypeError`` refusals & input validation
- Fresh-subprocess zero-OCC import probe
- ``@pytest.mark.occ`` B-Rep evaluation verifying surface sweep area,
  coordinate-table pattern volume multiplication, and derived part insertion
  (both in-memory ``Part`` and ``.kenforma`` file path).
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.features.pattern_table import load_pattern_table_csv
from kenforma.features.registry import get_feature
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_block_part(name: str = 'block', sx: float = 10.0, sy: float = 10.0, sz: float = 10.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    w = sx * mm
    d = sy * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(zero, zero), (w, zero), (w, d), (zero, d)], name='outline')
        return sk

    part.extrude(profile, depth=sz * mm, name='Block')
    return part


class TestFinalPartPluginsPlain:
    """Plain-tier tests (zero OCC required)."""

    def test_plugins_discovered_and_bvh_classified(self):
        for kind in ('surface_sweep', 'pattern_table', 'insert_part'):
            spec = get_feature(kind)
            assert spec is not None, f'Plugin {kind!r} was not auto-discovered'
            assert spec.part_method == kind
            assert spec.modifies_faces is True
            assert hasattr(Part, kind)

    def test_fresh_subprocess_zero_occ_import_probe(self):
        code = (
            'import sys\n'
            'import kenforma.features.surface_sweep\n'
            'import kenforma.features.pattern_table\n'
            'import kenforma.features.insert_part\n'
            'occ_loaded = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.")]\n'
            'assert not occ_loaded, f"Unexpected OCC imports: {occ_loaded}"\n'
            'print("ZERO_OCC_OK")\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout
        assert 'ZERO_OCC_OK' in proc.stdout

    def test_csv_loader_and_pint_refusals(self):
        rows = load_pattern_table_csv('x,y,z\n20,0,0\n0,20,0\n20,20,5\n')
        assert len(rows) == 3
        assert math.isclose(rows[0][0].to('mm').magnitude, 20.0)
        assert math.isclose(rows[2][2].to('mm').magnitude, 5.0)

        part = _make_block_part()

        # surface_sweep Pint TypeError refusal on bare float coordinates
        with pytest.raises(TypeError):
            part.surface_sweep([(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)], [(0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)])
        with pytest.raises(ValueError):
            part.surface_sweep([(0 * mm, 0 * mm, 0 * mm)], [(0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 10 * mm)])

        # pattern_table Pint TypeError & empty refusals
        with pytest.raises(TypeError):
            part.pattern_table('Block', [(20.0, 0.0)])
        with pytest.raises(ValueError):
            part.pattern_table('Block', [])

        # insert_part self-insert & Pint offset refusals
        with pytest.raises(ValueError, match='itself'):
            part.insert_part(part)
        other = _make_block_part('other')
        with pytest.raises(TypeError):
            part.insert_part(other, offset=(10.0, 0.0 * mm, 0.0 * mm))
        with pytest.raises(TypeError):
            part.insert_part(12345)

    def test_propagation_registers_named_anchors(self):
        part = _make_block_part()
        other = _make_block_part('donor')

        part.surface_sweep(
            [(0 * mm, 0 * mm, 0 * mm), (10 * mm, 0 * mm, 0 * mm)],
            [(0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 25 * mm)],
            name='Skin1',
        )
        part.pattern_table(
            'Block',
            [(20 * mm, 0 * mm, 0 * mm), (40 * mm, 0 * mm, 0 * mm)],
            name='Tbl1',
        )
        part.insert_part(other, offset=(60 * mm, 0 * mm, 0 * mm), name='Ins1')

        assert part.named_face('Skin1.sheet').identifier == 'Skin1.sheet'
        assert part.named_face('Tbl1.instance_0').identifier == 'Tbl1.instance_0'
        assert part.named_face('Tbl1.instance_1').identifier == 'Tbl1.instance_1'
        assert part.named_face('Ins1.body').identifier == 'Ins1.body'


@pytest.mark.occ
class TestFinalPartPluginsOcc:
    """OpenCASCADE B-Rep evaluation tests."""

    def test_surface_sweep_builds_valid_sheet_with_exact_area(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        part = _make_block_part()
        # Sweep a 10 mm horizontal segment along a 25 mm vertical spine -> 250 mm^2 sheet
        node = part.surface_sweep(
            [(0 * mm, 0 * mm, 0 * mm), (10 * mm, 0 * mm, 0 * mm)],
            [(0 * mm, 0 * mm, 0 * mm), (0 * mm, 0 * mm, 25 * mm)],
            name='SweptSheet',
        )

        ev = FeatureEvaluator(part)
        ev.evaluate()
        assert 'SweptSheet' in ev._surface_bodies
        sheet = ev._surface_bodies['SweptSheet']

        props = GProp_GProps()
        brepgprop.SurfaceProperties(sheet, props)
        area_mm2 = float(props.Mass())
        assert math.isclose(area_mm2, 250.0, rel_tol=1e-4)
        assert math.isclose(node.params['_surface_sweep_area_m2'], 250.0e-6, rel_tol=1e-4)

    def test_pattern_table_multiplies_volume_from_csv_coordinates(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        part = _make_block_part(sx=10.0, sy=10.0, sz=10.0)
        coords = load_pattern_table_csv('x,y,z\n20,0,0\n40,0,0\n0,20,0\n')
        part.pattern_table('Block', coords, merge=False, name='GridCopy')

        ev = FeatureEvaluator(part)
        solid, _warnings = ev.evaluate()
        assert BRepCheck_Analyzer(solid).IsValid()

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # Seed (1000 mm^3) + 3 disjoint copies = 4000 mm^3
        assert math.isclose(float(props.Mass()), 4000.0, rel_tol=1e-4)

    def test_insert_part_in_memory_and_from_kenforma_file(self, tmp_path):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        # 1. Insert in-memory Part with merge=True (touching at x=10 mm)
        donor = _make_block_part('donor', sx=10.0, sy=10.0, sz=10.0)
        host = _make_block_part('host', sx=10.0, sy=10.0, sz=10.0)
        host.insert_part(donor, offset=(10 * mm, 0 * mm, 0 * mm), merge=True, name='JoinedDonor')

        ev = FeatureEvaluator(host)
        solid, _warnings = ev.evaluate()
        assert BRepCheck_Analyzer(solid).IsValid()
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        assert math.isclose(float(props.Mass()), 2000.0, rel_tol=1e-4)

        # 2. Insert from a .kenforma file path into an empty derived Part
        kf_path = tmp_path / 'base_block.kenforma'
        kf_path.write_text(
            '# Classification: UNCONTROLLED\n'
            'from kenforma.color import ColorRegistry\n'
            'from kenforma.part import Material, Part\n'
            'from kenforma.units import UnitSystem, mm\n'
            'part = Part(name="base", units=UnitSystem("mm", "degree"), '
            'material=Material.aluminum(), registry=ColorRegistry())\n'
            '@part.sketch(part.XY_plane)\n'
            'def p(sk):\n'
            '    sk.polyline([(0*mm, 0*mm), (20*mm, 0*mm), (20*mm, 10*mm), (0*mm, 10*mm)], name="o")\n'
            '    return sk\n'
            'part.extrude(p, depth=5*mm, name="Base")\n',
            encoding='utf-8',
        )
        derived = Part(
            name='derived',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )
        derived.insert_part(kf_path, name='ImportedBase')
        ev2 = FeatureEvaluator(derived)
        solid2, _warnings2 = ev2.evaluate()
        assert BRepCheck_Analyzer(solid2).IsValid()
        props2 = GProp_GProps()
        brepgprop.VolumeProperties(solid2, props2)
        assert math.isclose(float(props2.Mass()), 1000.0, rel_tol=1e-4)
