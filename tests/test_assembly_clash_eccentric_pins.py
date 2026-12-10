"""
tests/test_assembly_clash_eccentric_pins.py
===========================================
Off-centre pressed pins with the crossing probe off (#4556 follow-up).

Andrew, 2026-11-30 12:40 CT ("Recs", item 2): "#4556: the non-thin
pressed-pin check measures the real overlap for off-center pins. The
result change is approved."

Every fixture is a bore r = 5 mm (tube r 5..12, z 0..20) and a pin
from z = -5 to 25. A revolved solid's vertices sit on its seam at
+X, and its edge and face mid-samples at u = 0 and u = pi. On main a
pin pushed off-axis toward -X or +/-Y crossed the bore wall where
none of those lie, so ``thin=False`` reported no clash. The truth
column is ``BRepAlgoAPI_Common``: a positive common volume and the
analytic radial penetration ``r + e - 5``.

Plain offscreen. No display marker. Every case builds its own parts.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly.clash import Clash, clash, find_clashes
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

_MM = UnitSystem(length=mm, angle=degree)

#: Witness depth against the analytic penetration, millimetres.
DEPTH_TOL_MM = 1e-6

#: Boolean common volumes measured on main 4780fa0f, mm^3.
VOLUME_TOL_MM3 = 1e-3


def _part(name: str) -> Part:
    return Part(units=_MM, name=name, material=Material.aluminum())


def _revolve(name: str, corners) -> Part:
    part = _part(name)

    @part.sketch(part.XZ_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([(r * mm, z * mm) for r, z in corners])
        return sk

    part.revolve(profile, name=name)
    return part


def _bore() -> PartInstance:
    return _instance('bore', _revolve(
        'bore', ((5.0, 0.0), (12.0, 0.0), (12.0, 20.0), (5.0, 20.0))))


def _pin(radius, *, dx=0.0, dy=0.0, tilt_deg=0.0) -> PartInstance:
    inst = _instance('pin', _revolve(
        'pin', ((0.0, -5.0), (radius, -5.0), (radius, 25.0), (0.0, 25.0))))
    if tilt_deg:
        inst.rotate_y(tilt_deg * degree)
    if dx or dy:
        inst.translate(dx * mm, dy * mm, 0 * mm)
    return inst


def _bored_block() -> PartInstance:
    """80 mm square, 20 mm thick, through-bore r = 5 on Z."""
    part = _part('block')

    @part.sketch(part.XY_plane, name='block_sk')
    def outline(sk):
        sk.polyline([
            (-40 * mm, -40 * mm), (40 * mm, -40 * mm),
            (40 * mm, 40 * mm), (-40 * mm, 40 * mm),
        ])
        return sk

    box = part.extrude(outline, depth=20 * mm, name='box')

    @part.sketch(part.XZ_plane, name='bore_sk')
    def profile(sk):
        sk.polyline([
            (0 * mm, -1 * mm), (5 * mm, -1 * mm),
            (5 * mm, 21 * mm), (0 * mm, 21 * mm),
        ])
        return sk

    tool = part.revolve(profile, name='bore_tool')
    part.difference(box, tool, name='block')
    return _instance('block', part)


def _instance(name: str, part: Part) -> PartInstance:
    return PartInstance(
        name=name, source_path=Path(f'{name}.kenforma'), part=part, units=_MM,
    )


def _assembly(*instances) -> Assembly:
    asm = Assembly(name='eccentric_pins', units=_MM)
    asm._instances.extend(instances)
    return asm


def _common_volume_mm3(a, b) -> float:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.assembly.clash import _placed_solid

    common = BRepAlgoAPI_Common(_placed_solid(a, {}), _placed_solid(b, {}))
    common.Build()
    props = GProp_GProps()
    brepgprop.VolumeProperties(common.Shape(), props)
    return abs(props.Mass())


def _expect_both_modes(a, b, expected):
    """``find_clashes`` and ``clash`` in both orders, probe on and off."""
    hits = [] if expected is None else [expected]
    asm = _assembly(a, b)
    for thin in (False, True):
        assert find_clashes(asm, thin=thin) == hits, thin
        for precheck in (True, False):
            assert clash(a, b, precheck=precheck, thin=thin) == expected
            assert clash(b, a, precheck=precheck, thin=thin) == expected


# (id, radius, dx, dy, analytic penetration mm, boolean common mm^3)
ECCENTRIC = [
    ('r500_dx-0.05', 5.00, -0.05, 0.0, 0.05, 10.0000),
    ('r500_dy+0.05', 5.00, 0.0, 0.05, 0.05, 10.0000),
    ('r500_dx-0.5', 5.00, -0.5, 0.0, 0.5, 99.9583),
    ('r490_dx-0.2', 4.90, -0.2, 0.0, 0.1, 13.5583),
    ('r490_dy-0.2', 4.90, 0.0, -0.2, 0.1, 13.5583),
    ('r505_dx-0.3', 5.05, -0.3, 0.0, 0.35, 76.9174),
]


@pytest.mark.occ
class TestEccentricPressedPins:

    def setup_method(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    @pytest.mark.parametrize(
        'radius,dx,dy,depth,volume',
        [case[1:] for case in ECCENTRIC],
        ids=[case[0] for case in ECCENTRIC],
    )
    def test_off_centre_pin_clashes_with_the_probe_off(
            self, radius, dx, dy, depth, volume):
        bore, pin = _bore(), _pin(radius, dx=dx, dy=dy)
        assert _common_volume_mm3(bore, pin) == pytest.approx(
            volume, abs=VOLUME_TOL_MM3)
        _expect_both_modes(bore, pin, Clash(a='bore', b='pin', distance_si=0.0))

    @pytest.mark.parametrize(
        'radius,dx,dy,depth',
        [case[1:5] for case in ECCENTRIC],
        ids=[case[0] for case in ECCENTRIC],
    )
    def test_the_witness_is_the_deepest_wall_point(
            self, monkeypatch, radius, dx, dy, depth):
        """The confirming sample's depth is the real penetration, r + e - 5."""
        import importlib

        mod = importlib.import_module('kenforma.assembly.clash')
        from kenforma.assembly.clash import (
            _bnd, _classifiers, _eccentric_cylinder_overlap, _overlap,
            _placed_solid,
        )

        bore, pin = _bore(), _pin(radius, dx=dx, dy=dy)
        solid_bore = _placed_solid(bore, {})
        solid_pin = _placed_solid(pin, {})
        seen = []
        real = mod._boundary_depth_mm

        def record(solid, point, classifiers=None):
            value = real(solid, point, classifiers)
            seen.append(value)
            return value

        monkeypatch.setattr(mod, '_boundary_depth_mm', record)
        overlap = _overlap(_bnd(solid_bore), _bnd(solid_pin))
        assert _eccentric_cylinder_overlap(
            solid_bore, solid_pin, overlap,
            _classifiers(solid_bore), _classifiers(solid_pin),
        ) is True
        assert seen
        assert seen[-1] == pytest.approx(depth, abs=DEPTH_TOL_MM)
        assert max(seen) == pytest.approx(depth, abs=DEPTH_TOL_MM)

    def test_a_tilted_pin_clashes_with_the_probe_off(self):
        """r 4.9 tilted -1 degree about Y at the origin: the wall leaves
        the hole toward -X near z = 20 (boolean 13.2863 mm^3)."""
        bore, pin = _bore(), _pin(4.90, tilt_deg=-1.0)
        assert _common_volume_mm3(bore, pin) == pytest.approx(
            13.2863, abs=VOLUME_TOL_MM3)
        _expect_both_modes(bore, pin, Clash(a='bore', b='pin', distance_si=0.0))

    def test_off_centre_pin_in_a_bored_block(self):
        block, pin = _bored_block(), _pin(5.00, dy=0.05)
        assert _common_volume_mm3(block, pin) > 1.0
        _expect_both_modes(block, pin, Clash(a='block', b='pin', distance_si=0.0))


@pytest.mark.occ
class TestConcentricAndClearPinsUnchanged:

    def setup_method(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    def test_concentric_r505_still_clashes(self):
        _expect_both_modes(
            _bore(), _pin(5.05), Clash(a='bore', b='pin', distance_si=0.0))

    def test_concentric_r505_in_a_bored_block_still_clashes(self):
        _expect_both_modes(
            _bored_block(), _pin(5.05),
            Clash(a='block', b='pin', distance_si=0.0))

    def test_the_new_pass_leaves_concentric_pins_to_the_vertex_pass(self):
        from kenforma.assembly.clash import (
            _bnd, _classifiers, _eccentric_cylinder_overlap, _overlap,
            _placed_solid,
        )

        solid_bore = _placed_solid(_bore(), {})
        solid_pin = _placed_solid(_pin(5.05), {})
        overlap = _overlap(_bnd(solid_bore), _bnd(solid_pin))
        assert _eccentric_cylinder_overlap(
            solid_bore, solid_pin, overlap,
            _classifiers(solid_bore), _classifiers(solid_pin),
        ) is False

    @pytest.mark.parametrize('radius,dx,dy,tilt', [
        (4.90, -0.05, 0.0, 0.0),     # 0.05 mm gap on -X
        (4.90, 0.0, 0.09, 0.0),      # 0.01 mm gap on +Y
        (4.90, -0.1, 0.0, 0.0),      # walls tangent on a line
        (4.90, 0.0, 0.0, -0.2),      # tilted, 0.03 mm clear at z = 20
        (4.00, 0.5, 0.5, 0.0),       # loose pin, well clear
    ], ids=['gap_0.05', 'gap_0.01', 'tangent', 'tilt_clear', 'loose'])
    def test_clear_off_centre_pin_is_not_a_clash(self, radius, dx, dy, tilt):
        bore, pin = _bore(), _pin(radius, dx=dx, dy=dy, tilt_deg=tilt)
        assert _common_volume_mm3(bore, pin) == pytest.approx(
            0.0, abs=VOLUME_TOL_MM3)
        _expect_both_modes(bore, pin, None)

    def test_geometry_of_the_fixture(self):
        """The fixture's revolved faces are analytic cylinders."""
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder

        from kenforma.assembly.clash import _faces, _placed_solid

        radii = sorted(
            round(BRepAdaptor_Surface(face).Cylinder().Radius(), 6)
            for face in _faces(_placed_solid(_bore(), {}))
            if BRepAdaptor_Surface(face).GetType() == GeomAbs_Cylinder
        )
        assert radii == [5.0, 12.0]
        assert math.isclose(radii[0], 5.0)
