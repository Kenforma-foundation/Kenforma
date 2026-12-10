"""
tests/test_feature_part_advanced.py
===================================
Plain-tier and OCC-tier tests for the three advanced part ``@register_feature``
plugins:
- ``Part.center_of_mass`` (exact volume, surface area, mass, centroid, 3x3 inertia)
- ``Part.split_part`` (plane split with keep='both'|'positive'|'negative')
- ``Part.mirror_part`` (plane mirror with merge=True|False)
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pytest

from kenforma.features import discover_features, get_feature
from kenforma.features.center_of_mass import MassProperties
from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.units import UnitSystem, mm


REPO_ROOT = Path(__file__).resolve().parent.parent
_UNITS = UnitSystem('mm', 'degree')


def _box_part(w=40.0, h=20.0, d=10.0, *, x0=0.0, y0=0.0) -> Part:
    part = Part(name='adv_box', units=_UNITS, material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline(
            [(x0 * mm, y0 * mm), ((x0 + w) * mm, y0 * mm),
             ((x0 + w) * mm, (y0 + h) * mm), (x0 * mm, (y0 + h) * mm)],
            name='rect',
        )
        return sk

    part.extrude(box_sk, depth=d * mm, name='Box')
    return part


class TestAdvancedPartPluginsPlain:
    """Discovery, zero-OCC probe, Pint validation, and face propagation."""

    def test_plugins_discovered_and_registered(self):
        found = discover_features()
        for kind in ('center_of_mass', 'split_part', 'mirror_part'):
            assert kind in found
            assert get_feature(kind) is not None
            assert kind in SHIPPED_FEATURE_KINDS
            assert kind in _PUBLIC_PART_METHODS
            assert hasattr(Part, kind)

    def test_fresh_subprocess_zero_occ_import_probe(self):
        script = (
            'import sys\n'
            'sys.modules["OCC"] = None\n'
            'import kenforma.part as kp\n'
            'from kenforma.geometry.format_spec import SHIPPED_FEATURE_KINDS\n'
            'for name in ("center_of_mass", "split_part", "mirror_part"):\n'
            '    assert hasattr(kp.Part, name), name\n'
            '    assert name in kp._PUBLIC_PART_METHODS, name\n'
            '    assert name in SHIPPED_FEATURE_KINDS, name\n'
            'occ = [m for m in sys.modules if m.startswith("OCC.")]\n'
            'assert not occ, occ\n'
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

    def test_validation_and_pint_refusals(self):
        part = _box_part()
        with pytest.raises(ValueError, match='keep'):
            part.split_part(part.YZ_plane, keep='invalid')
        # Bare float origin tuple raises TypeError
        with pytest.raises(TypeError, match='length Quantity'):
            part.split_part(((10.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
        with pytest.raises(TypeError, match='length Quantity'):
            part.mirror_part(((0.0, 0.0, 0.0), (1.0, 0.0, 0.0)))
        with pytest.raises(ValueError, match='> 0'):
            part.center_of_mass(density=-5.0)
        with pytest.raises(TypeError):
            part.center_of_mass(density='heavy')  # type: ignore[arg-type]

    def test_split_part_propagates_child_body_anchors(self):
        part = _box_part()
        part.split_part(
            part.offset_plane(part.YZ_plane, offset=20 * mm),
            keep='both',
            name='MidSplit',
        )
        ids = {f.identifier for f in part.named_faces()}
        assert {'MidSplit.body_0', 'MidSplit.body_1'} <= ids


@pytest.mark.occ
class TestAdvancedPartPluginsOcc:
    """OCC-tier analytical verification of mass properties, split, and mirror."""

    def test_center_of_mass_matches_analytical_box_properties(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.export.step import FeatureEvaluator

        # 40 x 20 x 10 mm box (a=0.04, b=0.02, c=0.01 m) at density 2700 kg/m^3
        part = _box_part(40.0, 20.0, 10.0)
        node = part.center_of_mass(density=2700.0, name='COM1')
        ev = FeatureEvaluator(part)
        solid, _ = ev.evaluate(use_cache=False)
        assert solid is not None

        mp = ev._mass_properties['COM1']
        assert isinstance(mp, MassProperties)
        assert mp.volume_mm3 == pytest.approx(8000.0, rel=1e-5)
        assert mp.surface_area_mm2 == pytest.approx(2.0 * (40 * 20 + 40 * 10 + 20 * 10), rel=1e-5)
        expected_mass = 2700.0 * 8000.0 * 1e-9
        assert mp.mass_kg == pytest.approx(expected_mass, rel=1e-5)
        assert mp.centroid_mm == pytest.approx((20.0, 10.0, 5.0), abs=1e-6)

        # Analytical principal moments: I_xx = M/12*(b^2+c^2), I_yy = M/12*(a^2+c^2), I_zz = M/12*(a^2+b^2)
        a, b, c = 0.04, 0.02, 0.01
        ixx = expected_mass * (b * b + c * c) / 12.0
        iyy = expected_mass * (a * a + c * c) / 12.0
        izz = expected_mass * (a * a + b * b) / 12.0
        I_mat = np.array(mp.inertia_tensor_kg_m2)
        assert np.allclose(np.diag(I_mat), [ixx, iyy, izz], rtol=1e-4)
        assert mp.principal_moments_kg_m2 == pytest.approx(sorted([ixx, iyy, izz]), rel=1e-4)
        assert node.params['mass_properties']['volume_mm3'] == pytest.approx(8000.0, rel=1e-5)

    def test_split_part_conserves_volume_50_50(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from kenforma.export.step import FeatureEvaluator

        def _vol(shape) -> float:
            p = GProp_GProps()
            brepgprop.VolumeProperties(shape, p)
            return float(p.Mass())

        # Split 40x20x10 mm box at x = 20 mm -> two exact 4000 mm^3 halves
        for keep, expected_vol in (('both', 8000.0), ('positive', 4000.0), ('negative', 4000.0)):
            part = _box_part(40.0, 20.0, 10.0)
            mid_pl = part.offset_plane(part.YZ_plane, offset=20 * mm)
            part.split_part(mid_pl, keep=keep, name='HalfSplit')
            ev = FeatureEvaluator(part)
            solid, _ = ev.evaluate(use_cache=False)
            assert BRepCheck_Analyzer(solid).IsValid()
            assert _vol(solid) == pytest.approx(expected_vol, rel=1e-4)
            if keep == 'both':
                bodies = ev._split_bodies['HalfSplit']
                assert _vol(bodies['body_0']) == pytest.approx(4000.0, rel=1e-4)
                assert _vol(bodies['body_1']) == pytest.approx(4000.0, rel=1e-4)

    def test_mirror_part_doubles_volume_merged_and_unmerged(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_SOLID
        from OCC.Core.TopExp import TopExp_Explorer
        from kenforma.export.step import FeatureEvaluator

        def _vol(shape) -> float:
            p = GProp_GProps()
            brepgprop.VolumeProperties(shape, p)
            return float(p.Mass())

        def _n_solids(shape) -> int:
            exp = TopExp_Explorer(shape, TopAbs_SOLID)
            c = 0
            while exp.More():
                c += 1
                exp.Next()
            return c

        # Merged across YZ plane (x=0, touching face): 1 solid, 2x volume = 16000 mm^3
        p_merge = _box_part(40.0, 20.0, 10.0, x0=0.0)
        p_merge.mirror_part(p_merge.YZ_plane, merge=True, name='MirrorMerged')
        s_merge, _ = FeatureEvaluator(p_merge).evaluate(use_cache=False)
        assert BRepCheck_Analyzer(s_merge).IsValid()
        assert _n_solids(s_merge) == 1
        assert _vol(s_merge) == pytest.approx(16000.0, rel=1e-4)

        # Unmerged across YZ plane with gap (x0=5 mm): 2 solids, 2x volume = 16000 mm^3
        p_sep = _box_part(40.0, 20.0, 10.0, x0=5.0)
        p_sep.mirror_part(p_sep.YZ_plane, merge=False, name='MirrorSep')
        s_sep, _ = FeatureEvaluator(p_sep).evaluate(use_cache=False)
        assert BRepCheck_Analyzer(s_sep).IsValid()
        assert _n_solids(s_sep) == 2
        assert _vol(s_sep) == pytest.approx(16000.0, rel=1e-4)
