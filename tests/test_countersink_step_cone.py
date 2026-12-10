"""
tests/test_countersink_step_cone.py
===================================
A ``Part.hole(kind='countersink')`` is a real cone in STEP.

#656 made the viewport ``sdf_frustum`` from the stamped 82°/90°
chart. STEP used to cut the large-end cylinder. That is now
``BRepPrimAPI_MakeCone`` from the same stamps, or
``FeatureBuildError`` if the stamps cannot make a truncated cone.

Place hole / HoleCallout / Decision 9 are unchanged.

The stamp/refuse arithmetic is pure Python (``kenforma.hole``).
The solid assertions need pythonocc-core and skip where it is not
installed.

Run with:
    pytest tests/test_countersink_step_cone.py -v
    pytest tests/test_countersink_step_cone.py -m occ -v
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureBuildError, countersink_cone_or_refuse
from kenforma.hole import countersink_cone
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _plate(thickness_mm: float = 10.0) -> Part:
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=thickness_mm * mm, name='Slab')
    return part


def _top(part: Part, thickness_mm: float = 10.0):
    return part.offset_plane(part.XY_plane, offset=thickness_mm * mm)


class TestTheRefusePathDoesNotNeedOcc:

    def test_stripped_stamps_raise_feature_build_error(self):
        """evaluate re-raises this; the wrapper does not need OCC."""
        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        csk = [f for f in part._features
               if f.params.get('hole_role') == 'countersink']
        assert len(csk) == 1
        csk[0].params.pop('hole_countersink_dia_si', None)
        csk[0].params.pop('hole_countersink_angle_deg', None)

        with pytest.raises(FeatureBuildError) as caught:
            countersink_cone_or_refuse(csk[0].params, name=csk[0].name)
        message = str(caught.value)
        assert f"'{csk[0].name}'" in message
        assert 'missing #656 cone stamps' in message
        assert 'cylinder' in message

    def test_a_modelled_countersink_returns_the_chart_cone(self):
        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        csk = [f for f in part._features
               if f.params.get('hole_role') == 'countersink']
        r_large, r_small, depth, angle = countersink_cone_or_refuse(
            csk[0].params, name=csk[0].name)
        assert r_large == pytest.approx(0.008)
        assert r_small == pytest.approx(0.0045)
        assert depth == pytest.approx(0.0035)
        assert angle == 90.0


@pytest.mark.occ
class TestTheSolidIsTheChartCone:

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for solid checks')

    def _evaluate(self, part):
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        compound, solids = evaluator.evaluate()
        return compound, solids, list(evaluator.warnings)

    def _surface_kinds(self, shape) -> dict[str, int]:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import (
            GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane,
        )
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        counts: dict[str, int] = {}
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            kind = BRepAdaptor_Surface(explorer.Current()).GetType()
            label = {
                GeomAbs_Cylinder: 'cylinder',
                GeomAbs_Plane:    'plane',
                GeomAbs_Cone:     'cone',
            }.get(kind, 'other')
            counts[label] = counts.get(label, 0) + 1
            explorer.Next()
        return counts

    def _cone_semi_angles_deg(self, shape) -> list[float]:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cone
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        angles = []
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            surf = BRepAdaptor_Surface(explorer.Current())
            if surf.GetType() == GeomAbs_Cone:
                angles.append(math.degrees(abs(surf.Cone().SemiAngle())))
            explorer.Next()
        return sorted(angles)

    def _cylinder_radii_mm(self, shape) -> list[float]:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer

        radii = []
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        while explorer.More():
            surf = BRepAdaptor_Surface(explorer.Current())
            if surf.GetType() == GeomAbs_Cylinder:
                radii.append(surf.Cylinder().Radius())
            explorer.Next()
        return radii

    def _volume_mm3(self, shape) -> float:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    def test_an_m8_countersink_exports_a_cone_not_a_cylinder(self):
        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        compound, solids, warnings = self._evaluate(part)
        assert solids, 'expected a solid'
        assert not any('countersink' in w.lower() for w in warnings)
        kinds = self._surface_kinds(compound)
        assert kinds.get('cone', 0) >= 1, (
            f"expected a conical sink wall, got {kinds}"
        )
        # 90° included → 45° from the axis. The #645 cylinder had no
        # cone face at all.
        semis = self._cone_semi_angles_deg(compound)
        assert any(abs(a - 45.0) < 0.05 for a in semis), semis

        # Disc Ø60 × 10 minus frustum (R=8, r=4.5, h=3.5) minus the
        # remaining Ø9 bore through 6.5 mm. The old cylinder-lie
        # volume was ~27157 mm³.
        v_plate = math.pi * 30.0 ** 2 * 10.0
        v_frustum = math.pi * 3.5 / 3.0 * (8.0 ** 2 + 8.0 * 4.5 + 4.5 ** 2)
        v_bore_rest = math.pi * 4.5 ** 2 * 6.5
        expected = v_plate - v_frustum - v_bore_rest
        assert self._volume_mm3(compound) == pytest.approx(expected, rel=2e-3)
        assert self._volume_mm3(compound) > 27300.0

    def test_a_simple_hole_still_has_no_cone(self):
        part = _plate()
        part.hole(plane=_top(part), kind='simple', size='M8', through=True)
        compound, _solids, warnings = self._evaluate(part)
        kinds = self._surface_kinds(compound)
        assert kinds.get('cone', 0) == 0, kinds
        assert kinds.get('cylinder', 0) >= 1
        assert not any('countersink' in w.lower() for w in warnings)

    def test_un_82_degree_uses_the_shallower_taper(self):
        part = _plate(thickness_mm=12.0)
        part.hole(plane=_top(part, 12.0), kind='countersink',
                  size='#10-24', through=True)
        compound, _solids, warnings = self._evaluate(part)
        assert not any('countersink' in w.lower() for w in warnings)
        kinds = self._surface_kinds(compound)
        assert kinds.get('cone', 0) >= 1, kinds
        semis = self._cone_semi_angles_deg(compound)
        assert any(abs(a - 41.0) < 0.05 for a in semis), semis
        from kenforma.hole import hole_spec
        row = hole_spec('#10-24', kind='countersink')
        assert row.bore_dia == pytest.approx(0.221, abs=1e-6)
        bore = [f for f in part._features
                if f.params.get('hole_role') == 'bore']
        assert bore[0].params['hole_diameter_si'] == pytest.approx(
            0.221 * 0.0254, abs=1e-6)
        radii = self._cylinder_radii_mm(compound)
        assert any(
            abs(radius - (0.221 * 25.4 / 2.0)) < 1e-3 for radius in radii
        ), radii

    def test_missing_stamps_refuse_rather_than_export_a_cylinder(self):
        part = _plate()
        part.hole(plane=_top(part), kind='countersink', size='M8',
                  through=True)
        csk = [f for f in part._features
               if f.params.get('hole_role') == 'countersink']
        del csk[0].params['hole_countersink_dia_si']
        del csk[0].params['hole_countersink_angle_deg']
        with pytest.raises(FeatureBuildError) as caught:
            self._evaluate(part)
        message = str(caught.value)
        assert "'CSink_M8_countersink'" in message or 'countersink' in message
        assert 'cylinder' in message or 'stamps' in message
        assert 'missing' in message

    def test_the_chart_depth_is_the_truncated_cone(self):
        """Sanity: M8 stamps still match ``countersink_cone``."""
        depth, r_large, r_small = countersink_cone(0.016, 0.009, 90.0)
        assert r_large == pytest.approx(0.008)
        assert r_small == pytest.approx(0.0045)
        assert depth == pytest.approx(0.0035)
