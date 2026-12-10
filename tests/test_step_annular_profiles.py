"""
tests/test_step_annular_profiles.py
====================================
A sketch of two concentric circles must build a **ring**, not a disc.

``FeatureEvaluator._sketch_to_face`` took ``circles[0]`` and ignored the
rest, so every annular profile in the shipped examples extruded to a
solid cylinder with no bore: wrong mass, wrong section, wrong drawing.
These tests pin the geometry that replaces it — face count, bore radius,
and volume against the closed form for a ring.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')


from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent

#: Radii that group as the same feature, matching the feature catalog.
RADIUS_TOL_MM = 1e-6


def _evaluate(part_name: str):
    """``(compound, warnings)`` for a shipped example.

    ``FeatureEvaluator.evaluate`` returns ``(compound, solids)`` — the
    warnings are on the evaluator, not in the tuple. Reading them out of
    the tuple is what made the warning assertion below pass vacuously
    when it was first written.
    """
    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    evaluator = FeatureEvaluator(part)
    compound, _solids = evaluator.evaluate()
    return compound, list(evaluator.warnings)


def _faces(compound) -> list:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    out = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        out.append(occ_face_attrs(topods.Face(explorer.Current())))
        explorer.Next()
    return out


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _cylinder_radii(compound) -> list:
    return sorted(round(f['radius'], 6) for f in _faces(compound)
                  if f['kind'] == 'cylinder')


def _ring_volume(r_outer: float, r_inner: float, depth: float) -> float:
    return math.pi * (r_outer ** 2 - r_inner ** 2) * depth


# ── gearbox_flange: one annular extrude, so the part IS the ring ─────────────

class TestGearboxFlangeIsARing:
    """`FlangeBody` is a 101.6 / 38.1 mm annulus extruded 19.05 mm.

    It used to be the *only* feature the evaluator built — the bolt cuts
    and the keyway were sketched on the face the flange was built up
    from, so their tools sat entirely below it and removed nothing. The
    bolt cuts enter from the top face now, so the solid is the ring less
    ten bolt holes, still a closed form. (The keyway is still a no-op;
    see tests/test_step_ellipse_profiles.py for why it was left.)
    """

    R_OUTER, R_INNER, DEPTH = 101.6, 38.1, 19.05
    R_BOLT, N_BOLTS = 6.35, 10
    #: The keyway, 0.75 x 0.375 inch through the full thickness. It sits
    #: outside the bore radius and tangent to it, so it removes a plain
    #: rectangular prism of the ring — no overlap with the bore to
    #: subtract twice.
    KEY_W, KEY_D = 19.05, 9.525

    @property
    def _bolt_volume(self) -> float:
        return self.N_BOLTS * math.pi * self.R_BOLT ** 2 * self.DEPTH

    @property
    def _key_volume(self) -> float:
        return self.KEY_W * self.KEY_D * self.DEPTH

    def test_the_bore_exists_as_a_cylinder(self):
        compound, _ = _evaluate('gearbox_flange')
        assert any(abs(r - self.R_INNER) < RADIUS_TOL_MM
                   for r in _cylinder_radii(compound))

    def test_the_outer_wall_is_still_there(self):
        compound, _ = _evaluate('gearbox_flange')
        assert any(abs(r - self.R_OUTER) < RADIUS_TOL_MM
                   for r in _cylinder_radii(compound))

    def test_bore_and_wall_are_two_distinct_faces(self):
        """The ring's own two walls, told apart from the bolt holes.

        This asserted a bare count of two, which held only while the
        bolt cuts reached nothing. The claim it was making is the one
        below: the annulus contributes exactly two radii of its own.
        """
        compound, _ = _evaluate('gearbox_flange')
        radii = _cylinder_radii(compound)
        ring = sorted({r for r in radii if r > 10.0})
        assert ring == [pytest.approx(self.R_INNER),
                        pytest.approx(self.R_OUTER)], radii

    def test_the_bolt_holes_are_the_rest_of_the_cylinders(self):
        compound, _ = _evaluate('gearbox_flange')
        radii = _cylinder_radii(compound)
        holes = [r for r in radii if r < 10.0]
        assert len(holes) == self.N_BOLTS
        for r in holes:
            assert r == pytest.approx(self.R_BOLT)

    def test_the_volume_is_the_ring_not_the_disc(self):
        compound, _ = _evaluate('gearbox_flange')
        expected = (_ring_volume(self.R_OUTER, self.R_INNER, self.DEPTH)
                    - self._bolt_volume - self._key_volume)
        assert _volume(compound) == pytest.approx(expected, rel=1e-9)

    def test_the_bore_removed_exactly_its_own_cylinder(self):
        # The disc this used to build was pi*R^2*d; the ring is that
        # less pi*r^2*d. Stated as its own assertion because it is the
        # number a machinist would check.
        compound, _ = _evaluate('gearbox_flange')
        disc = math.pi * self.R_OUTER ** 2 * self.DEPTH
        bore = math.pi * self.R_INNER ** 2 * self.DEPTH
        assert _volume(compound) == pytest.approx(
            disc - bore - self._bolt_volume - self._key_volume, rel=1e-9)


# ── turbine_vane: a ring plus 18 cooling holes ───────────────────────────────

class TestTurbineVaneDiskIsARing:
    R_OUTER, R_INNER, DEPTH = 114.3, 50.8, 7.62

    def test_the_bore_exists(self):
        compound, _ = _evaluate('turbine_vane')
        assert any(abs(r - self.R_INNER) < RADIUS_TOL_MM
                   for r in _cylinder_radii(compound))

    def test_the_cooling_holes_are_untouched(self):
        # 18 holes at r = 1.016; the ring must not have disturbed them.
        compound, _ = _evaluate('turbine_vane')
        holes = [r for r in _cylinder_radii(compound) if r < 2.0]
        assert len(holes) == 18

    def test_the_volume_is_the_ring_plus_vanes_less_holes(self):
        # This asserted the solid was *under* the ring, which held only
        # while the ellipse-profile vanes weren't built. They are now, so
        # the disk carries 18 of them: the volume sits between the bare
        # ring less its cooling holes and the ring plus every vane.
        compound, _ = _evaluate('turbine_vane')
        ring = _ring_volume(self.R_OUTER, self.R_INNER, self.DEPTH)
        holes = 18 * math.pi * 1.016 ** 2 * self.DEPTH
        vanes = 18 * math.pi * 22.86 * 2.794 * 17.78
        assert ring - holes < _volume(compound) < ring + vanes


# ── volute_casing: two rings that overlap other geometry ─────────────────────

class TestVoluteCasingRingsHaveBores:
    """Both rings are 120 / 60 mm. They sit at either end of the scroll
    body and overlap it, so there is no closed form for the part volume
    — but each bore must exist as its own face, at its own height.

    ``ImpellerBore`` is a third 60 mm cylinder now. It used to reach
    nothing (sketched on the face the casing was built up from), so
    these tests could say "both" and mean it; it cuts the full 50 mm
    casing width today, which is what a bore for an impeller is for.
    """

    WALL, WIDTH = 8.0, 50.0

    def _bore_spans(self):
        compound, _ = _evaluate('volute_casing')
        return sorted((round(f['bbox'][2], 3), round(f['bbox'][5], 3))
                      for f in _faces(compound)
                      if f['kind'] == 'cylinder'
                      and abs(f['radius'] - 60.0) < 1e-6)

    def test_the_two_ring_bores_and_the_impeller_bore_exist(self):
        compound, _ = _evaluate('volute_casing')
        bores = [f for f in _faces(compound)
                 if f['kind'] == 'cylinder' and abs(f['radius'] - 60.0) < 1e-6]
        assert len(bores) == 3

    def test_the_ring_bores_are_at_different_heights(self):
        # One at each end of the casing, WALL deep, matching the ring
        # extrusions. The impeller bore is the one that is not.
        rings = [s for s in self._bore_spans()
                 if s[1] - s[0] == pytest.approx(self.WALL, abs=1e-6)]
        assert len(rings) == 2
        assert rings[0] != rings[1]
        assert rings[0][0] == pytest.approx(0.0, abs=1e-6)
        assert rings[1][1] == pytest.approx(self.WIDTH, abs=1e-6)

    def test_the_impeller_bore_spans_the_whole_casing(self):
        deep = [s for s in self._bore_spans()
                if s[1] - s[0] > self.WALL + 1e-6]
        assert deep == [(pytest.approx(0.0, abs=1e-6),
                         pytest.approx(self.WIDTH, abs=1e-6))]


# ── What must NOT change ─────────────────────────────────────────────────────

class TestNonAnnularProfilesAreUnchanged:
    def test_a_single_circle_is_still_a_disc(self):
        # tapped_flange's Disc is one circle. It must contribute exactly
        # one cylinder — its OD — and no bore of its own; the four small
        # cylinders are the M6 holes cut into it.
        compound, _ = _evaluate('tapped_flange')
        radii = _cylinder_radii(compound)
        assert [r for r in radii if r > 10.0] == [pytest.approx(30.0)]
        assert len([r for r in radii if r < 10.0]) == 4

    def test_a_single_circle_keeps_its_full_volume(self):
        # A solid 60 mm disc 8 mm thick, less the four M6 holes through
        # it. If the Disc had grown a phantom bore this would drop by
        # far more than the holes account for.
        compound, _ = _evaluate('tapped_flange')
        disc = math.pi * 30.0 ** 2 * 8.0
        holes = 4 * math.pi * 2.5 ** 2 * 8.0  # re-pinned for ISO tap drill D-P (M6 Ø5.0)
        assert _volume(compound) == pytest.approx(disc - holes, rel=1e-6)

    def test_two_non_concentric_circles_are_not_a_ring(self):
        # sae_manifold's port sketches are single circles at different
        # centres across separate features; nothing here is an annulus,
        # so no bore may appear.
        #
        # This used to assert "no duplicated radius", which was a proxy
        # for "no phantom inner wall paired with an outer one". The
        # proxy stopped working on 2026-09-09, when the example gained
        # an R1/8 edge break on `Block.bottom`: a whole-face fillet
        # contributes one cylinder per rounded edge, all at the same
        # radius, and four equal radii are not an annulus. Naming the
        # radii says what the test actually means, and is what the
        # sibling `test_a_single_circle_is_still_a_disc` already does.
        compound, _ = _evaluate('sae_manifold')
        radii = _cylinder_radii(compound)

        # The SAE-08 inlet: a 0.875 in counterbore over a 0.391 in tap
        # drill. Coaxial and at different depths — a stepped bore, not
        # a ring — so each appears exactly once.
        ports = [r for r in radii if r > 4.0]
        assert ports == [pytest.approx(4.9657, abs=1e-3),
                         pytest.approx(11.1125, abs=1e-3)]

        # Everything else is the edge break: four rounded edges of the
        # block outline, one cylinder each, all at R1/8.
        rounding = [r for r in radii if r <= 4.0]
        assert rounding == [pytest.approx(3.175, abs=1e-3)] * 4

    def test_a_polyline_profile_is_unaffected(self):
        compound, _ = _evaluate('bracket')
        # Four bolt-hole walls and no others.
        assert len(_cylinder_radii(compound)) == 4

    def test_the_evaluator_reports_no_new_warnings_on_shipped_parts(self):
        for name in ('gearbox_flange', 'turbine_vane', 'volute_casing',
                     'tapped_flange', 'bracket'):
            _, warnings = _evaluate(name)
            profile_warnings = [w for w in warnings
                                if 'circle' in str(w).lower()
                                or 'ellipse' in str(w).lower()]
            assert profile_warnings == [], (name, profile_warnings)

    def test_the_helper_reads_warnings_from_the_evaluator(self):
        # Guards the mistake this helper used to make: evaluate() returns
        # (compound, solids), so unpacking warnings out of it silently
        # gave a list of shapes and every warning assertion passed.
        #
        # This used to read spur_gear, whose KeyCut reached nothing. It
        # reaches its material now, and so does every other cut in the
        # examples, so the guard builds its own offender instead of
        # depending on a shipped part staying broken — which is exactly
        # the dependency that would rot next time one gets fixed.
        from kenforma.color import ColorRegistry
        from kenforma.export.step import FeatureEvaluator
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(units=UnitSystem(length=mm, angle=degree), name='miss',
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def slab(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='O'),
                      radius=10 * mm, name='c')
            return sk

        part.extrude(slab, depth=5 * mm, name='Slab')

        # Sketched on XY_plane, so the tool aims -Z, away from a body
        # extruded +Z. It builds, and it removes nothing.
        @part.sketch(part.XY_plane)
        def miss(sk):
            sk.circle(sk.point(0 * mm, 0 * mm, name='P'),
                      radius=2 * mm, name='d')
            return sk

        part.cut_extrude(miss, depth=5 * mm, name='MissCut')

        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        warnings = evaluator.warnings
        assert all(isinstance(w, str) for w in warnings), warnings
        assert any('MissCut' in w for w in warnings), warnings
