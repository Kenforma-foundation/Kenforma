"""STEP export of the first of two same-named seeds.

The seed cache is keyed by the feature's position. A pattern or a
mirror of the first ``Rib`` places that rib's solid, not the later
rib that reused the name. Volumes tell them apart: the first pad is
10×10×5 mm (500 mm³) and the second is 10×10×20 mm (2000 mm³).
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

pytestmark = pytest.mark.occ


def _units():
    return UnitSystem(length=mm, angle=degree)


def _two_ribs():
    """Pads at x = 0 (depth 5) and x = 20 (depth 20), both named Rib."""
    part = Part(units=_units(), name='seeds', material=Material.aluminum())
    nodes = []
    for i, depth in enumerate((5, 20)):
        x0 = 20.0 * i

        @part.sketch(part.XY_plane, name=f'Sk{i}')
        def profile(sk, x0=x0):
            sk.polyline([
                (x0 * mm, 0 * mm), ((x0 + 10) * mm, 0 * mm),
                ((x0 + 10) * mm, 10 * mm), (x0 * mm, 10 * mm),
            ])
            return sk

        nodes.append(part.extrude(profile, depth=depth * mm, name='Rib'))
    return part, nodes


def _volume_mm3(shape) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _evaluated_volume(part) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate()
    return _volume_mm3(shapes[0])


def _exported_volume(part, path) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader

    from kenforma.export.step import export_step

    export_step(part, path)
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(path)) == IFSelect_RetDone
    reader.TransferRoots()
    return _volume_mm3(reader.OneShape())


# Volumes of rounding the first 10×10×5 mm rib in a three-rib part
# (depths 5, 20, 1 mm), measured on 3715ecfc. On that tree a repeated
# name is last-wins, so ``Rib.top`` there is the 1 mm rib and a 1 mm
# radius refuses it. The first occurrence — the rib that keeps
# ``Rib.top`` — is the depth-5 solid, and these are its volumes.
_FILLET_FIRST_MM3 = 2591.7994078867196
_CHAMFER_FIRST_MM3 = 2596.885333333333


def _three_ribs():
    part = Part(units=_units(), name='ribs', material=Material.aluminum())
    nodes = []
    for i, depth in enumerate((5, 20, 1)):
        x0 = 20.0 * i

        @part.sketch(part.XY_plane, name=f'Sk{i}')
        def profile(sk, x0=x0):
            sk.polyline([
                (x0 * mm, 0 * mm), ((x0 + 10) * mm, 0 * mm),
                ((x0 + 10) * mm, 10 * mm), (x0 * mm, 10 * mm),
            ])
            return sk

        nodes.append(part.extrude(profile, depth=depth * mm, name='Rib'))
    return part, nodes


class TestRoundingBuildsOnEachOccurrence:

    def test_fillet_of_the_first_matches_3715ecfc(self):
        part, _nodes = _three_ribs()
        part.fillet('Rib.top', radius=1 * mm, name='F')
        assert _evaluated_volume(part) == pytest.approx(_FILLET_FIRST_MM3)
        ids = [face.identifier for face in part.named_faces()]
        assert sum(ident.endswith('.fillet') for ident in ids) == 4
        assert all(
            ident.startswith('Rib.top.')
            for ident in ids if ident.endswith('.fillet'))

    def test_chamfer_of_the_first_matches_3715ecfc(self):
        part, _nodes = _three_ribs()
        part.chamfer('Rib.top', distance=0.4 * mm, name='C')
        assert _evaluated_volume(part) == pytest.approx(_CHAMFER_FIRST_MM3)
        ids = [face.identifier for face in part.named_faces()]
        assert sum(ident.endswith('.chamfer') for ident in ids) == 4
        assert all(
            ident.startswith('Rib.top.')
            for ident in ids if ident.endswith('.chamfer'))

    def test_fillet_and_chamfer_of_the_second_occurrence_build(self):
        part, _nodes = _three_ribs()
        part.fillet('Rib.occ_2.top', radius=1 * mm, name='F')
        assert _evaluated_volume(part) == pytest.approx(2591.7994078700467)
        ids = [face.identifier for face in part.named_faces()]
        assert any(ident.startswith('Rib.occ_2.top.') and ident.endswith('.fillet')
                   for ident in ids)

        part, _nodes = _three_ribs()
        part.chamfer('Rib.occ_2.top', distance=0.4 * mm, name='C')
        assert _evaluated_volume(part) == pytest.approx(_CHAMFER_FIRST_MM3)
        ids = [face.identifier for face in part.named_faces()]
        assert any(ident.startswith('Rib.occ_2.top.') and ident.endswith('.chamfer')
                   for ident in ids)
        assert not any(ident.startswith('Rib.top.') and ident.endswith('.chamfer')
                       for ident in ids)


class TestSharedSketchNameStillFillets:

    def test_base_top_matches_the_unique_name_volume_on_3715ecfc(self):
        part = Part(units=_units(), name='base', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='Base')
        def base(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (10 * mm, 0 * mm),
                (10 * mm, 10 * mm), (0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(base, depth=5 * mm, name='Base')
        part.fillet('Base.top', radius=1 * mm, name='F')
        # 10×10×5 mm pad, top fillet radius 1 mm. The same solid on
        # 3715ecfc when the sketch and the extrude do not share a name.
        assert _evaluated_volume(part) == pytest.approx(491.7994078851269)


class TestSuppressedSeedIsNotTheLiveNamesake:

    def test_pattern_of_a_suppressed_first_rib_is_the_second_only(self):
        part, nodes = _two_ribs()
        part.suppress(nodes[0])
        part.pattern_linear(
            nodes[0], direction='+Y', spacing=30 * mm, count=2, name='Pat')
        # The first rib is 500 mm³ and suppressed. The pattern of it
        # skips, so the solid is the live second rib (2000), not that
        # rib cloned (4000) and not an error.
        from kenforma.export.step import FeatureEvaluator
        evaluator = FeatureEvaluator(part)
        _compound, shapes = evaluator.evaluate()
        assert _volume_mm3(shapes[0]) == pytest.approx(2000.0)
        assert any('skipped' in item and 'suppressed' in item
                   for item in evaluator.warnings)


class TestFirstSeedIsTheOneExported:

    def test_pattern_of_the_first_rib(self, tmp_path):
        part, nodes = _two_ribs()
        part.pattern_linear(
            nodes[0], direction='+Y', spacing=20 * mm, count=2, name='Pat')
        # First rib cloned once (+500) plus the second rib (2000) is
        # 3000. The last same-named seed would add 2000 and total 4500.
        assert _evaluated_volume(part) == pytest.approx(3000.0)
        assert _exported_volume(part, tmp_path / 'pat.step') == pytest.approx(3000.0)

    def test_mirror_of_the_first_rib(self, tmp_path):
        part, nodes = _two_ribs()
        part.mirror(nodes[0], plane=part.YZ_plane, name='Mir')
        assert _evaluated_volume(part) == pytest.approx(3000.0)
        assert _exported_volume(part, tmp_path / 'mir.step') == pytest.approx(3000.0)
