"""
tests/test_draft_analysis_occ.py
================================
Draft analysis on real B-rep faces. OpenCASCADE only.

Classification samples ``BRepLProp_SLProps`` normals on a UV
grid (never the analytic type). A face is straddle only when
those samples actually span both signs. Face orientation
``REVERSED`` flips the normal to the material side so a drafted
hole is reported the same way as a drafted boss.

Pins
----
* A 5° drafted cone (cylinder + ``Part.draft``): lateral is
  positive at 1° and still requires draft at 10°.
* A 5° drafted hole wall: positive at 1° (material-side
  normals). An undrafted hole wall requires draft.
* A whole-face fillet on a box: the rails require draft at 1°,
  they do not straddle.
* An imported sphere: the spherical face straddles +Z.
* A concentric circle loft: the lateral is a sampled cone,
  positive at 1°, not a guessed type.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.analysis.draft import (
    KIND_NEGATIVE,
    KIND_POSITIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    _binder_occ_faces,
    _fallback_occ_faces,
    classify_span,
    sample_face_drafts,
    sample_named_face_drafts,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, deg, degree, inch, mm


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepAdaptor  # noqa: F401
        import OCC.Core.BRepLProp  # noqa: F401
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


def _units():
    return UnitSystem('mm', 'degree')


def _ids(part: Part) -> list[str]:
    return sorted(face.identifier for face in part.named_faces())


def _wall_name(part: Part, *stems: str) -> str:
    ids = _ids(part)
    for stem in stems:
        for suffix in ('.wall', '.lateral', '.side_0'):
            ident = f'{stem}{suffix}'
            if ident in ids:
                return ident
    for ident in ids:
        if ident.endswith(('.wall', '.lateral')):
            return ident
    raise AssertionError(f'no wall face in {ids}')


def _assert_brep_ok(part: Part):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator

    compound, solids = FeatureEvaluator(part, posed=True).evaluate()
    shape = solids[0] if solids else compound
    assert shape is not None
    assert BRepCheck_Analyzer(shape).IsValid(), 'BRepCheck_Analyzer rejected the solid'


def _assert_matches_samples(part, ident: str, pull, angle):
    _assert_brep_ok(part)
    report = part.draft_analysis(pull=pull, angle=angle)
    samples = sample_named_face_drafts(part, ident, report.pull)
    assert samples, f'{ident} produced no B-rep samples'
    expected = classify_span(min(samples), max(samples), report.angle_rad)
    assert report.kind_of(ident) == expected
    return report, samples


class TestDraftedCone:
    def _part(self) -> Part:
        part = Part(name='cone_probe', units=_units(), material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 10 * mm, name='c')
            return sk

        part.extrude(disc, depth=20 * mm, name='Boss')
        part.draft(
            'Boss.lateral', 5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )
        return part

    def test_five_degree_cone_passes_a_one_degree_check(self):
        part = self._part()
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', 'Z', 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_POSITIVE
        assert min(samples) == pytest.approx(math.radians(5.0), abs=2e-3)
        assert max(samples) == pytest.approx(math.radians(5.0), abs=2e-3)
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE

    def test_five_degree_cone_fails_a_ten_degree_check(self):
        part = self._part()
        _assert_brep_ok(part)
        report = part.draft_analysis(pull='Z', angle=10 * deg)
        assert report.kind_of('Boss.lateral') == KIND_REQUIRES_DRAFT

    def test_minus_z_makes_the_cone_negative(self):
        part = self._part()
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', '-Z', 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_NEGATIVE
        assert max(samples) == pytest.approx(-math.radians(5.0), abs=2e-3)
        assert report.kind_of('Boss.top') == KIND_NEGATIVE
        assert report.kind_of('Boss.bottom') == KIND_POSITIVE

    def test_an_oblique_pull_straddles_the_cone(self):
        part = self._part()
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', (1.0, 0.0, 1.0), 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_STRADDLE
        assert min(samples) < 0.0
        assert max(samples) > 0.0

    def test_a_posed_cone_keeps_part_local_pull(self):
        part = self._part()
        part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', 'Z', 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_POSITIVE
        assert min(samples) == pytest.approx(math.radians(5.0), abs=2e-3)


class TestDraftedHole:
    def _plate(self, *, drafted: bool) -> Part:
        part = Part(name='hole_probe', units=_units(), material=Material.aluminum())
        side = 20.0 * mm
        thick = 10.0 * mm
        zero = 0.0 * mm

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            sk.polyline([
                (zero, zero), (side, zero), (side, side), (zero, side),
            ], name='outline')
            return sk

        part.extrude(plate, depth=thick, name='Pad')
        top = part.offset_plane(part.XY_plane, offset=thick)

        @part.sketch(top, name='bore')
        def bore(sk):
            o = sk.point(10 * mm, 10 * mm, name='c')
            sk.circle(o, 4 * mm, name='rim')
            return sk

        part.cut_extrude(bore, depth=thick + 1 * mm, name='Bore')
        if drafted:
            part.draft(
                'Bore.wall', 5 * degree, direction='+Z',
                neutral='Pad.bottom', name='Taper',
            )
        return part

    def test_an_undrafted_hole_wall_requires_draft(self):
        part = self._plate(drafted=False)
        wall = _wall_name(part, 'Bore')
        report, samples = _assert_matches_samples(part, wall, 'Z', 1 * deg)
        assert report.kind_of(wall) == KIND_REQUIRES_DRAFT
        assert min(samples) == pytest.approx(0.0, abs=2e-3)
        assert max(samples) == pytest.approx(0.0, abs=2e-3)

    def test_reversed_wall_flips_through_occ_faces(self):
        from OCC.Core.TopAbs import TopAbs_REVERSED

        part = self._plate(drafted=False)
        wall = _wall_name(part, 'Bore')
        _assert_brep_ok(part)
        bound = _binder_occ_faces(part, wall)
        assert len(bound) == 1, bound
        occ = bound[0]
        assert occ.Orientation() == TopAbs_REVERSED
        assert _fallback_occ_faces(part, wall) == ()
        samples = sample_face_drafts(occ, (0.0, 0.0, 1.0))
        assert samples
        assert min(samples) == pytest.approx(0.0, abs=2e-3)
        # Material-side normal points into the hole (toward the axis).
        from kenforma.analysis.draft import _normal_at
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        surf = BRepAdaptor_Surface(occ, True)
        umid = 0.5 * (surf.FirstUParameter() + surf.LastUParameter())
        vmid = 0.5 * (surf.FirstVParameter() + surf.LastVParameter())
        unit = _normal_at(occ, surf, umid, vmid)
        assert unit is not None
        pnt = surf.Value(umid, vmid)
        radial = (float(pnt.X()) - 10.0, float(pnt.Y()) - 10.0, 0.0)
        rmag = math.sqrt(radial[0] ** 2 + radial[1] ** 2)
        assert rmag > 1e-6
        inward = (-radial[0] / rmag, -radial[1] / rmag, 0.0)
        assert (unit[0] * inward[0] + unit[1] * inward[1]) > 0.7
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        assert report.kind_of(wall) == KIND_REQUIRES_DRAFT

    def test_a_drafted_hole_is_positive_on_the_material_side(self):
        part = self._plate(drafted=True)
        wall = _wall_name(part, 'Bore')
        report, samples = _assert_matches_samples(part, wall, 'Z', 1 * deg)
        assert report.kind_of(wall) == KIND_POSITIVE, (
            f'{wall} samples {min(samples):.6f}…{max(samples):.6f} '
            f'(REVERSED flip missing would report negative)'
        )
        assert min(samples) == pytest.approx(math.radians(5.0), abs=3e-3)
        assert max(samples) == pytest.approx(math.radians(5.0), abs=3e-3)

    def test_a_posed_drafted_hole_stays_positive(self):
        part = self._plate(drafted=True)
        part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=90 * degree)
        wall = _wall_name(part, 'Bore')
        report, samples = _assert_matches_samples(part, wall, 'Z', 1 * deg)
        assert report.kind_of(wall) == KIND_POSITIVE
        assert min(samples) == pytest.approx(math.radians(5.0), abs=3e-3)


class TestFilletedBox:
    def _part(self) -> Part:
        part = Part(name='fillet_probe', units=_units(), material=Material.aluminum())
        size = 40.0 * mm
        zero = 0.0 * mm

        @part.sketch(part.XY_plane)
        def block_profile(sk):
            sk.polyline([
                (zero, zero), (size, zero), (size, size), (zero, size),
            ], name='outline')
            return sk

        part.extrude(block_profile, depth=size, name='Block')
        part.fillet(part.named_face('Block.top'), radius=3.0 * mm, name='TopRound')
        return part

    def test_a_top_fillet_requires_draft_and_does_not_straddle(self):
        part = self._part()
        _assert_brep_ok(part)
        fillets = [ident for ident in _ids(part) if ident.endswith('.fillet')]
        assert len(fillets) == 4, fillets
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        for ident in fillets:
            samples = sample_named_face_drafts(part, ident, report.pull)
            assert samples, f'{ident} produced no B-rep samples'
            assert min(samples) >= -1e-4, (ident, min(samples), max(samples))
            assert max(samples) > math.radians(1.0)
            assert report.kind_of(ident) == KIND_REQUIRES_DRAFT
            assert report.kind_of(ident) != KIND_STRADDLE
        assert report.kind_of('Block.top') == KIND_POSITIVE
        assert report.kind_of('Block.bottom') == KIND_NEGATIVE


class TestSphere:
    def _part(self, tmp_path: Path) -> Part:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Pnt

        step = tmp_path / 'sphere.step'
        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 10.0).Solid(),
            STEPControl_AsIs,
        )
        assert int(writer.Write(str(step))) == int(IFSelect_RetDone)
        part = Part(name='sphere_probe', units=_units(), material=Material.aluminum())
        part.import_step(step, name='Ball')
        return part

    def test_a_sphere_straddles_the_pull(self, tmp_path):
        part = self._part(tmp_path)
        _assert_brep_ok(part)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        straddles = [face for face in report.faces if face.kind == KIND_STRADDLE]
        assert straddles, [
            (face.identifier, face.kind, face.draft_min_rad, face.draft_max_rad)
            for face in report.faces
        ]
        face = straddles[0]
        samples = sample_named_face_drafts(part, face.identifier, report.pull)
        assert min(samples) < -0.2
        assert max(samples) > 0.2
        assert classify_span(min(samples), max(samples), report.angle_rad) == (
            KIND_STRADDLE
        )


class TestLoftedFace:
    def _reducer(self) -> Part:
        part = Part(
            name='loft_circle_probe',
            units=UnitSystem(length=inch, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='large')
        def large(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=1 * inch, name='outer')
            return sk

        top = part.offset_plane(part.XY_plane, offset=2 * inch)

        @part.sketch(top, name='small')
        def small(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.5 * inch, name='outer')
            return sk

        part.loft(large, small, name='Reducer')
        return part

    def test_a_circle_loft_lateral_is_sampled_not_typed(self):
        part = self._reducer()
        half = math.atan(0.5 / 2.0)
        report, samples = _assert_matches_samples(
            part, 'Reducer.lateral', 'Z', 1 * deg)
        assert report.kind_of('Reducer.lateral') == KIND_POSITIVE
        assert min(samples) == pytest.approx(half, abs=3e-3)
        assert max(samples) == pytest.approx(half, abs=3e-3)
        tight = part.draft_analysis(pull='Z', angle=20 * deg)
        assert tight.kind_of('Reducer.lateral') == KIND_REQUIRES_DRAFT

    def test_a_circle_loft_pulled_across_its_axis_straddles(self):
        part = self._reducer()
        report, samples = _assert_matches_samples(
            part, 'Reducer.lateral', 'X', 1 * deg)
        assert report.kind_of('Reducer.lateral') == KIND_STRADDLE
        assert min(samples) < 0.0
        assert max(samples) > 0.0


class TestCylinderSamples:
    def _part(self) -> Part:
        part = Part(name='cyl_occ', units=_units(), material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disk')
        def disk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), radius=5 * mm, name='rim')
            return sk

        part.extrude(disk, depth=10 * mm, name='Boss')
        return part

    def test_a_lateral_pulled_across_its_axis_straddles(self):
        part = self._part()
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', 'X', 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_STRADDLE
        assert min(samples) < 0.0
        assert max(samples) > 0.0
        assert report.kind_of('Boss.top') == KIND_REQUIRES_DRAFT
        assert report.kind_of('Boss.bottom') == KIND_REQUIRES_DRAFT

    def test_a_lateral_pulled_along_its_axis_needs_draft(self):
        part = self._part()
        report, samples = _assert_matches_samples(
            part, 'Boss.lateral', 'Z', 1 * deg)
        assert report.kind_of('Boss.lateral') == KIND_REQUIRES_DRAFT
        assert min(samples) == pytest.approx(0.0, abs=2e-3)
        assert report.kind_of('Boss.top') == KIND_POSITIVE
        assert report.kind_of('Boss.bottom') == KIND_NEGATIVE


class TestOppositeDraftCones:
    """Two parallel cones, same |angle|, opposite sense. B1.

    The fallback must pick exactly one posed face per identifier.
    Merging both would span both signs and report straddle on each.
    """

    def _part(self) -> Part:
        part = Part(
            name='two_cone_probe', units=_units(), material=Material.aluminum(),
        )
        side_x = 70.0 * mm
        side_y = 30.0 * mm
        thick = 10.0 * mm
        zero = 0.0 * mm

        @part.sketch(part.XY_plane, name='plate')
        def plate(sk):
            sk.polyline([
                (zero, zero), (side_x, zero), (side_x, side_y), (zero, side_y),
            ], name='outline')
            return sk

        part.extrude(plate, depth=thick, name='Pad')
        top = part.offset_plane(part.XY_plane, offset=thick)

        @part.sketch(top, name='bore_a')
        def bore_a(sk):
            sk.circle(sk.point(15 * mm, 15 * mm), 4 * mm, name='rim_a')
            return sk

        part.cut_extrude(bore_a, depth=thick + 1 * mm, name='BoreA')
        part.draft(
            'BoreA.wall', 5 * degree, direction='+Z',
            neutral='Pad.bottom', name='TaperA',
        )

        @part.sketch(top, name='bore_b')
        def bore_b(sk):
            sk.circle(sk.point(55 * mm, 15 * mm), 4 * mm, name='rim_b')
            return sk

        part.cut_extrude(bore_b, depth=thick + 1 * mm, name='BoreB')
        part.draft(
            'BoreB.wall', 5 * degree, direction='-Z',
            neutral='Pad.top', name='TaperB',
        )
        return part

    def test_opposite_cones_do_not_merge_or_straddle(self):
        part = self._part()
        _assert_brep_ok(part)
        wall_a = _wall_name(part, 'BoreA')
        wall_b = _wall_name(part, 'BoreB')
        assert wall_a != wall_b
        for ident in (wall_a, wall_b):
            hits = _fallback_occ_faces(part, ident)
            assert len(hits) <= 1, (ident, len(hits))
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        kind_a = report.kind_of(wall_a)
        kind_b = report.kind_of(wall_b)
        assert kind_a != KIND_STRADDLE, kind_a
        assert kind_b != KIND_STRADDLE, kind_b
        assert kind_a != kind_b, (kind_a, kind_b)
        samples_a = sample_named_face_drafts(part, wall_a, report.pull)
        samples_b = sample_named_face_drafts(part, wall_b, report.pull)
        assert samples_a and samples_b
        assert min(samples_a) * max(samples_a) >= -1e-8
        assert min(samples_b) * max(samples_b) >= -1e-8
        assert min(samples_a) * min(samples_b) < 0.0


class TestHemisphereDome:
    def _part(self, tmp_path: Path) -> Part:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
        from OCC.Core.IFSelect import IFSelect_RetDone
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
        from OCC.Core.gp import gp_Pnt

        # Latitude 0…π/2 is the +Z dome (all N·+Z ≥ 0).
        step = tmp_path / 'hemisphere.step'
        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 10.0, 0.0, math.pi / 2).Solid(),
            STEPControl_AsIs,
        )
        assert int(writer.Write(str(step))) == int(IFSelect_RetDone)
        part = Part(
            name='hemi_probe', units=_units(), material=Material.aluminum(),
        )
        part.import_step(step, name='Dome')
        return part

    def test_a_hemisphere_requires_draft_and_does_not_straddle(self, tmp_path):
        part = self._part(tmp_path)
        _assert_brep_ok(part)
        report = part.draft_analysis(pull='Z', angle=1 * deg)
        curved = [
            face for face in report.faces
            if face.kind != KIND_NEGATIVE and face.n_samples
        ]
        assert curved, [
            (face.identifier, face.kind, face.draft_min_rad, face.draft_max_rad)
            for face in report.faces
        ]
        found = None
        for face in curved:
            samples = sample_named_face_drafts(part, face.identifier, report.pull)
            if not samples:
                continue
            if min(samples) >= -1e-4 and max(samples) > math.radians(1.0):
                found = (face, samples)
                break
        assert found is not None, [
            (face.identifier, face.kind, face.draft_min_rad, face.draft_max_rad)
            for face in report.faces
        ]
        face, samples = found
        assert report.kind_of(face.identifier) == KIND_REQUIRES_DRAFT
        assert report.kind_of(face.identifier) != KIND_STRADDLE
        assert min(samples) >= -1e-4
        assert max(samples) > math.radians(1.0)
