"""Tests for Sprint 9 Track 1: Class-A Surfacing & Fillet Depth.

Covers:
- ``Part.mid_surface`` (thin-wall mid-surface extraction)
- ``Part.radiate_surface`` (parting-line radiated surface)
- ``Part.fillet_setback`` (setback corner fillet)
- ``compute_loft_tangent_handles`` (G0/G1/G2 Hermite/cubic loft tangency)
- Pint ``TypeError`` refusals & input validation
- Fresh-subprocess zero-OCC import probe
- ``@pytest.mark.occ`` B-Rep evaluation verifying mid-surface area/offset,
  radiate surface area, and setback fillet valid solid.
"""

from __future__ import annotations

import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.features.fillet_setback import compute_loft_tangent_handles
from kenforma.features.registry import get_feature
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_plate_part(width_mm: float = 40.0, depth_mm: float = 20.0, thickness_mm: float = 4.0) -> Part:
    part = Part(
        name='plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    w = width_mm * mm
    d = depth_mm * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def plate_profile(sk):
        sk.polyline(
            [(zero, zero), (w, zero), (w, d), (zero, d)],
            name='plate_outline',
        )
        return sk

    part.extrude(plate_profile, depth=thickness_mm * mm, name='Plate')
    return part


class TestSurfacingFilletsPlain:
    """Plain-tier tests (zero OCC required)."""

    def test_plugins_discovered_and_registered(self):
        for kind in ('mid_surface', 'radiate_surface', 'fillet_setback'):
            spec = get_feature(kind)
            assert spec is not None, f'Plugin {kind!r} was not auto-discovered'
            assert spec.part_method == kind
            assert hasattr(Part, kind)

    def test_fresh_subprocess_zero_occ_import_probe(self):
        code = (
            'import sys\n'
            'import kenforma.features.mid_surface\n'
            'import kenforma.features.radiate_surface\n'
            'import kenforma.features.fillet_setback\n'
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

    def test_pint_and_input_validation_refusals(self):
        part = _make_plate_part()

        # mid_surface refusals
        with pytest.raises(ValueError, match='distinct'):
            part.mid_surface('Plate.top', 'Plate.top')
        with pytest.raises(TypeError):
            part.mid_surface(123, 'Plate.bottom')

        # radiate_surface Pint TypeError & direction refusals
        with pytest.raises(TypeError):
            part.radiate_surface('Plate.top', (0.0, 0.0, 1.0), 10.0)
        with pytest.raises(ValueError):
            part.radiate_surface('Plate.top', (0.0, 0.0, 0.0), 10.0 * mm)
        with pytest.raises(ValueError):
            part.radiate_surface('Plate.top', (0.0, 0.0, 1.0), -2.0 * mm)

        # fillet_setback Pint TypeError & value refusals
        with pytest.raises(TypeError):
            part.fillet_setback('Plate.top', 2.0, 4.0 * mm)
        with pytest.raises(TypeError):
            part.fillet_setback('Plate.top', 2.0 * mm, 4.0)
        with pytest.raises(ValueError):
            part.fillet_setback('Plate.top', 0.0 * mm, 4.0 * mm)
        with pytest.raises(ValueError):
            part.fillet_setback('Plate.top', 2.0 * mm, -1.0 * mm)

    def test_propagation_registers_named_faces(self):
        part = _make_plate_part()
        part.mid_surface('Plate.top', 'Plate.bottom', name='Mid1')
        part.radiate_surface('Plate.top', (0.0, 0.0, 1.0), 10.0 * mm, name='Rad1')
        part.fillet_setback('Plate.top', 1.5 * mm, 3.0 * mm, name='Setback1')

        assert part.named_face('Mid1.sheet').identifier == 'Mid1.sheet'
        assert part.named_face('Rad1.sheet').identifier == 'Rad1.sheet'
        assert part.named_face('Setback1.blend').identifier == 'Setback1.blend'

    def test_g1_g2_loft_tangency_math(self):
        start_pts = [(0.0, 0.0, 0.0), (10.0, 0.0, 0.0)]
        end_pts = [(0.0, 0.0, 10.0), (10.0, 5.0, 10.0)]

        # G0 straight span has zero curvature everywhere
        g0 = compute_loft_tangent_handles(
            start_pts, end_pts, start_continuity='G0', end_continuity='G0'
        )
        assert np.allclose(g0.evaluate(0.0), start_pts)
        assert np.allclose(g0.evaluate(1.0), end_pts)
        assert np.allclose(g0.start_curvatures, 0.0, atol=1e-9)
        assert np.allclose(g0.end_curvatures, 0.0, atol=1e-9)

        # G1 matches requested boundary tangents exactly
        g1 = compute_loft_tangent_handles(
            start_pts,
            end_pts,
            start_continuity='G1',
            end_continuity='G1',
            start_normal=(1.0, 0.0, 0.0),
            end_normal=(0.0, 0.0, 1.0),
            start_weight=1.2,
            end_weight=0.8,
        )
        assert np.allclose(g1.tangent_at(0.0)[0], [1.0, 0.0, 0.0], atol=1e-9)
        assert np.allclose(g1.tangent_at(1.0)[0], [0.0, 0.0, 1.0], atol=1e-9)

        # G2 minimizes bending energy relative to an arbitrary high-weight G1
        g1_heavy = compute_loft_tangent_handles(
            [(0.0, 0.0, 0.0)],
            [(10.0, 0.0, 10.0)],
            start_continuity='G1',
            end_continuity='G1',
            start_normal=(1.0, 0.0, 0.0),
            end_normal=(0.0, 0.0, 1.0),
            start_weight=2.0,
            end_weight=2.0,
        )
        g2_opt = compute_loft_tangent_handles(
            [(0.0, 0.0, 0.0)],
            [(10.0, 0.0, 10.0)],
            start_continuity='G2',
            end_continuity='G2',
            start_normal=(1.0, 0.0, 0.0),
            end_normal=(0.0, 0.0, 1.0),
        )
        assert np.allclose(g2_opt.tangent_at(0.0)[0], [1.0, 0.0, 0.0], atol=1e-9)
        assert np.allclose(g2_opt.tangent_at(1.0)[0], [0.0, 0.0, 1.0], atol=1e-9)
        assert g2_opt.bending_energies[0] < g1_heavy.bending_energies[0]
        assert g2_opt.curvature_at(0.5)[0] > 0.0

        # Invalid continuity / weights refused
        with pytest.raises(ValueError):
            compute_loft_tangent_handles(start_pts, end_pts, start_continuity='G3')
        with pytest.raises(ValueError):
            compute_loft_tangent_handles(start_pts, end_pts, start_weight=0.0)


@pytest.mark.occ
class TestSurfacingFilletsOcc:
    """OpenCASCADE B-Rep evaluation tests."""

    def test_mid_surface_extracts_exact_midplane_and_area(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        part = _make_plate_part(width_mm=40.0, depth_mm=20.0, thickness_mm=4.0)
        node = part.mid_surface('Plate.top', 'Plate.bottom', name='MidPlate')

        ev = FeatureEvaluator(part)
        ev.evaluate()
        assert 'MidPlate' in ev._surface_bodies
        sheet = ev._surface_bodies['MidPlate']

        props = GProp_GProps()
        brepgprop.SurfaceProperties(sheet, props)
        area_mm2 = float(props.Mass())
        c = props.CentreOfMass()

        # Expected: 40 x 20 = 800 mm^2 at mid-height z = 2.0 mm
        assert math.isclose(area_mm2, 800.0, rel_tol=1e-4)
        assert math.isclose(c.X(), 20.0, abs_tol=1e-3)
        assert math.isclose(c.Y(), 10.0, abs_tol=1e-3)
        assert math.isclose(c.Z(), 2.0, abs_tol=1e-3)

        metrics = node.params['_mid_surface_metrics']
        assert math.isclose(metrics.wall_thickness_m, 0.004, rel_tol=1e-4)
        assert math.isclose(metrics.area_m2, 800.0e-6, rel_tol=1e-4)

    def test_radiate_surface_produces_expected_area(self):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        part = _make_plate_part(width_mm=40.0, depth_mm=20.0, thickness_mm=4.0)
        node = part.radiate_surface(
            'Plate.top',
            (0.0, 0.0, 1.0),
            10.0 * mm,
            name='PartingSkirt',
        )

        ev = FeatureEvaluator(part)
        ev.evaluate()
        assert 'PartingSkirt' in ev._surface_bodies
        sheet = ev._surface_bodies['PartingSkirt']

        props = GProp_GProps()
        brepgprop.SurfaceProperties(sheet, props)
        area_mm2 = float(props.Mass())
        # Perimeter of 40 x 20 rectangle is 120 mm; swept 10 mm -> 1200 mm^2
        assert math.isclose(area_mm2, 1200.0, rel_tol=1e-4)
        assert math.isclose(node.params['_radiate_area_m2'], 1200.0e-6, rel_tol=1e-4)

    def test_fillet_setback_builds_valid_reduced_volume_solid(self):
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export._step.evaluator import FeatureEvaluator

        part = _make_plate_part(width_mm=40.0, depth_mm=20.0, thickness_mm=10.0)
        part.fillet_setback('Plate.top', 2.0 * mm, 4.0 * mm, name='CornerSetback')

        ev = FeatureEvaluator(part)
        solid, _warnings = ev.evaluate()
        assert BRepCheck_Analyzer(solid).IsValid()

        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        vol_mm3 = float(props.Mass())
        box_vol_mm3 = 40.0 * 20.0 * 10.0
        # Fillet removes positive volume from the 8000 mm^3 block
        assert 0.90 * box_vol_mm3 < vol_mm3 < box_vol_mm3
