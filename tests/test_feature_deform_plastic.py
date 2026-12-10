"""Tests for Sprint 12 Track 1: Plastic & Freeform Part Plugins.

Covers:
- ``Part.deform`` (localized point-push / pull freeform deformation)
- ``Part.stud`` (mounting stud boss with optional root undercut & tip chamfer)
- ``Part.snap_hook_groove`` (mating snap-hook receiver groove cut)
- Pint ``TypeError`` refusals & geometric validation
- Fresh-subprocess zero-OCC import probe
- ``@pytest.mark.occ`` watertight B-Rep volume & validity checks.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.features.registry import get_feature
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_housing_block(sx: float = 40.0, sy: float = 30.0, sz: float = 12.0) -> Part:
    part = Part(
        name='housing',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    w, d = sx * mm, sy * mm

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([(zero, zero), (w, zero), (w, d), (zero, d)], name='outline')
        return sk

    part.extrude(profile, depth=sz * mm, name='Housing')
    return part


class TestDeformPlasticPluginsPlain:
    """Plain-tier tests (zero OCC required)."""

    def test_plugins_discovered_and_bvh_classified(self):
        for kind in ('deform', 'stud', 'snap_hook_groove'):
            spec = get_feature(kind)
            assert spec is not None, f'Plugin {kind!r} was not auto-discovered'
            assert spec.part_method == kind
            assert spec.modifies_faces is True
            assert hasattr(Part, kind)

    def test_fresh_subprocess_zero_occ_import_probe(self):
        code = (
            'import sys\n'
            'import kenforma.features.deform\n'
            'import kenforma.features.stud\n'
            'import kenforma.features.snap_hook_groove\n'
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

    def test_pint_and_validation_refusals(self):
        part = _make_housing_block()

        # deform refusals
        with pytest.raises(TypeError):
            part.deform('Housing.top', 2.0, 6.0 * mm)
        with pytest.raises(TypeError):
            part.deform('Housing.top', 2.0 * mm, 6.0)
        with pytest.raises(ValueError):
            part.deform('Housing.top', 0.0 * mm, 6.0 * mm)
        with pytest.raises(ValueError):
            part.deform('Housing.top', 2.0 * mm, -1.0 * mm)

        # stud refusals
        with pytest.raises(TypeError):
            part.stud('Housing.top', 8.0, 12.0 * mm)
        with pytest.raises(TypeError):
            part.stud('Housing.top', 8.0 * mm, 12.0)
        with pytest.raises(ValueError):
            part.stud('Housing.top', 8.0 * mm, 12.0 * mm, undercut_depth=4.0 * mm)
        with pytest.raises(ValueError):
            part.stud('Housing.top', 8.0 * mm, 12.0 * mm, chamfer=5.0 * mm)

        # snap_hook_groove refusals
        with pytest.raises(TypeError):
            part.snap_hook_groove('Housing.top', 6.0, 3.0 * mm, 10.0 * mm)
        with pytest.raises(TypeError):
            part.snap_hook_groove('Housing.top', 6.0 * mm, 3.0 * mm, 10.0 * mm, clearance=0.2)
        with pytest.raises(ValueError):
            part.snap_hook_groove('Housing.top', 6.0 * mm, 3.0 * mm, 10.0 * mm, clearance=-0.1 * mm)

    def test_propagation_registers_named_faces(self):
        part = _make_housing_block()
        part.deform('Housing.top', 2.0 * mm, 6.0 * mm, name='Push1')
        part.stud('Housing.top', 8.0 * mm, 10.0 * mm, name='Stud1')
        part.snap_hook_groove('Housing.bottom', 6.0 * mm, 3.0 * mm, 10.0 * mm, name='Groove1')

        assert part.named_face('Push1.bump').identifier == 'Push1.bump'
        assert part.named_face('Stud1.shaft').identifier == 'Stud1.shaft'
        assert part.named_face('Stud1.tip').identifier == 'Stud1.tip'
        assert part.named_face('Groove1.floor').identifier == 'Groove1.floor'
        assert part.named_face('Groove1.wall').identifier == 'Groove1.wall'


@pytest.mark.occ
class TestDeformPlasticPluginsOcc:
    """OpenCASCADE B-Rep evaluation tests."""

    def test_deform_push_and_pull_modify_volume_watertight(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        base_vol = 40.0 * 30.0 * 12.0  # 14400 mm^3

        # Positive push adds spherical cap volume V = (pi * h / 6) * (3*r^2 + h^2)
        p_push = _make_housing_block()
        p_push.deform('Housing.top', 3.0 * mm, 8.0 * mm, name='OutwardPush')
        solid_push, _ = FeatureEvaluator(p_push).evaluate()
        assert BRepCheck_Analyzer(solid_push).IsValid()
        props_push = GProp_GProps()
        brepgprop.VolumeProperties(solid_push, props_push)
        expected_cap = (math.pi * 3.0 / 6.0) * (3.0 * 8.0 * 8.0 + 3.0 * 3.0)
        assert math.isclose(float(props_push.Mass()), base_vol + expected_cap, rel_tol=2e-2)

        # Negative pull removes spherical cap volume
        p_pull = _make_housing_block()
        p_pull.deform('Housing.top', -3.0 * mm, 8.0 * mm, name='InwardDimple')
        solid_pull, _ = FeatureEvaluator(p_pull).evaluate()
        assert BRepCheck_Analyzer(solid_pull).IsValid()
        props_pull = GProp_GProps()
        brepgprop.VolumeProperties(solid_pull, props_pull)
        assert math.isclose(float(props_pull.Mass()), base_vol - expected_cap, rel_tol=2e-2)

    def test_stud_with_undercut_and_chamfer_builds_valid_solid(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        base_vol = 40.0 * 30.0 * 12.0
        part = _make_housing_block()
        part.stud(
            'Housing.top',
            diameter=10.0 * mm,
            height=15.0 * mm,
            undercut_depth=1.0 * mm,
            chamfer=1.5 * mm,
            name='M10Stud',
        )
        solid, _ = FeatureEvaluator(part).evaluate()
        assert BRepCheck_Analyzer(solid).IsValid()

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        vol = float(props.Mass())
        full_cyl = math.pi * (5.0 ** 2) * 15.0
        # Stud with undercut & chamfer adds positive volume strictly less than a plain cylinder
        assert base_vol + 0.70 * full_cyl < vol < base_vol + full_cyl

    def test_snap_hook_groove_cuts_exact_clearance_pocket(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        base_vol = 40.0 * 30.0 * 12.0
        part = _make_housing_block()
        part.snap_hook_groove(
            'Housing.top',
            width=8.0 * mm,
            depth=4.0 * mm,
            hook_length=12.0 * mm,
            clearance=0.5 * mm,
            name='CatchGroove',
        )
        solid, _ = FeatureEvaluator(part).evaluate()
        assert BRepCheck_Analyzer(solid).IsValid()

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        # Effective pocket: (8+1) x (12+1) x (4+0.5) = 9 * 13 * 4.5 = 526.5 mm^3
        expected_cut = 9.0 * 13.0 * 4.5
        assert math.isclose(float(props.Mass()), base_vol - expected_cut, rel_tol=1e-3)
