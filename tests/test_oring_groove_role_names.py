"""
tests/test_oring_groove_role_names.py
=====================================
An o-ring gland's faces get role names, alongside the indexed ones.

**What this is.** `docs/handoffs/seat-kernel-2026-09-09.md` §3 recorded
role names for the standards helpers as feasible but blocked on two
decisions: *replace the primitive names or add alongside* (aliases are
not a third option — part-global and single-valued, so two grooves
collide), and *what the names should be*. `docs/decisions.md`'s
role-names entry answers both. **Add alongside**:
`FaceGroove.lateral_2` keeps working and `FaceGroove.groove_floor`
starts working; nothing is renamed and nothing is taken away.

**The spelling is Andrew's.** `docs/decisions.md`'s role-names entry
names `bore` / `groove_floor` / `raised_face_top` as the shape a
standards helper's role takes, so the floor is `groove_floor` and the
sides follow it as `groove_flank_0` / `groove_flank_1` rather than
being shortened.

**Why it is worth a name at all.** Both helpers draw the gland as the
same rectangle in ``(r, z)`` and hand it to `cut_revolve`, so the four
`lateral_<i>` names come out in profile-walk order and *which one is the
floor depends on which way the cut goes*: `lateral_2` for a face seal,
`lateral_1` for a female radial gland, `lateral_3` for a male one. That
is a lookup table a user should not be keeping in their head to
dimension a groove depth.

**The mouth is deliberately unnamed.** The rectangle has four sides but
the trough has three faces: the fourth lies *in* the sealing surface and
OpenCASCADE fuses it into that surface. `propagate_revolve` names four
laterals either way — an older gap, not this change's — but minting a
friendlier name for the one face provably not on the solid would be
#302's defect in a nicer wrapper. `TestTheMouthGetsNoRole` measures the
absence on the B-rep rather than asserting it from the profile.

Three `EXAMPLE_HASHES` rows move, and that is expected: `oring_endcap`,
`oring_housing` and `oring_piston` each gain names, and
`part_geometry_hash` composes face identifiers.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry._propagation import _groove_roles
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

SPEC = 'AS568-214'
DISC_R = 1.5 * inch
DISC_T = 0.5 * inch


def _part() -> Part:
    return Part(name='gland_probe', material=Material.steel(),
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry())


def axial(groove: bool = True) -> Part:
    """A disc, with a face-seal groove cut into its top unless
    ``groove=False`` — the control the face count is taken against."""
    part = _part()

    @part.sketch(part.XY_plane, name='disc_sk')
    def disc_sk(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), DISC_R, name='outer')
        return sk

    part.extrude(disc_sk, depth=DISC_T, name='Disc')
    if groove:
        part.oring_groove(
            plane=part.offset_plane(part.XY_plane, offset=DISC_T),
            spec=SPEC, name='FaceGroove')
    return part


SEAL_DIA = 1.0 * inch
BODY_LEN = 2.0 * inch


def radial(gland: str, groove: bool = True) -> Part:
    """A body whose sealing surface is at ``SEAL_DIA`` — a shaft of that
    OD for a male gland, a bore of that ID for a female one — cut the
    way `oring_piston` and `oring_housing` cut theirs.

    The sealing surface has to *be* the gland's reference diameter or
    the groove is a buried annular void rather than a groove, and the
    mouth measurement in `TestTheMouthGetsNoRole` would be measuring a
    cavity wall.
    """
    part = _part()
    zero = 0 * inch

    if gland == 'male':
        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([(zero, zero), (SEAL_DIA / 2, zero),
                         (SEAL_DIA / 2, BODY_LEN), (zero, BODY_LEN)])
            return sk
    else:
        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([(SEAL_DIA / 2, zero), (SEAL_DIA, zero),
                         (SEAL_DIA, BODY_LEN), (SEAL_DIA / 2, BODY_LEN)])
            return sk

    part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                 name='Body')
    if groove:
        part.oring_groove_radial(spec=SPEC, seal_dia=SEAL_DIA,
                                 z_center=BODY_LEN / 2, gland_type=gland,
                                 name='RadGroove')
    return part


def suffixes(part: Part, feature: str) -> list[str]:
    return sorted(f.identifier.split('.', 1)[1]
                  for f in part._face_registry.all_faces()
                  if f.identifier.startswith(feature + '.'))


def roles_of(part: Part, feature: str) -> dict[int, str]:
    return _groove_roles(part._feature_index[feature], part) or {}


# ── Added alongside, never in place of ───────────────────────────────────────


class TestTheRolesAreAddedNotSubstituted:
    """The decision the handoff note was blocked on, pinned. Replacing
    `lateral_2` with `groove_floor` would break every drawing and every
    `.kenforma` that already names one; this adds a second door to the
    same face."""

    @pytest.mark.parametrize('part,feature', [
        (axial(), 'FaceGroove'),
        (radial('male'), 'RadGroove'),
        (radial('female'), 'RadGroove'),
    ])
    def test_every_indexed_name_survives(self, part, feature):
        have = set(suffixes(part, feature))
        assert {'lateral', 'lateral_0', 'lateral_1', 'lateral_2',
                'lateral_3'} <= have

    @pytest.mark.parametrize('part,feature', [
        (axial(), 'FaceGroove'),
        (radial('male'), 'RadGroove'),
        (radial('female'), 'RadGroove'),
    ])
    def test_and_the_three_roles_are_there_too(self, part, feature):
        assert suffixes(part, feature) == [
            'groove_flank_0', 'groove_flank_1', 'groove_floor',
            'lateral', 'lateral_0', 'lateral_1', 'lateral_2', 'lateral_3']

    def test_a_role_resolves_through_named_face(self):
        """Not a second lookup path — role names are ordinary
        identifiers, so aliases and the not-ACTIVE diagnostics apply to
        them unchanged."""
        part = axial()
        assert part.named_face('FaceGroove.groove_floor').identifier \
            == 'FaceGroove.groove_floor'

    def test_two_grooves_on_one_part_do_not_collide(self):
        """Why aliases were not the third option: an alias is
        part-global and single-valued, so the second gland's `groove_floor`
        would have had to fight the first's. Qualified identifiers do
        not have that problem, and `oring_piston` ships two."""
        part = _part()
        zero = 0 * inch

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([(zero, zero), (SEAL_DIA / 2, zero),
                         (SEAL_DIA / 2, 3.0 * inch), (zero, 3.0 * inch)])
            return sk

        part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Body')
        for i, z in enumerate((0.8 * inch, 2.2 * inch), start=1):
            part.oring_groove_radial(spec=SPEC, seal_dia=SEAL_DIA,
                                     z_center=z, gland_type='male',
                                     name=f'Seal{i}')
        assert (part.named_face('Seal1.groove_floor').identifier,
                part.named_face('Seal2.groove_floor').identifier) \
            == ('Seal1.groove_floor', 'Seal2.groove_floor')


# ── Pinned index by index ────────────────────────────────────────────────────


class TestEachRolePointsAtTheRightSegment:
    """The lookup table this change exists to remove, written down once
    here so a future change to the profile order fails loudly instead of
    quietly moving `groove_floor` onto a flank."""

    def test_a_face_seal_floors_on_lateral_2(self):
        """`[(r_in, z_top), (r_out, z_top), (r_out, z_bot), (r_in, z_bot)]`
        cut -Z from the sealing face: segment 2 is the annulus at
        ``z_bot``, and 1 and 3 are the outer and inner cylinders."""
        assert roles_of(axial(), 'FaceGroove') == {
            2: 'groove_floor', 3: 'groove_flank_0', 1: 'groove_flank_1'}

    def test_a_male_gland_floors_on_lateral_3(self):
        """Cuts inward from the shaft OD, so the floor is the *smaller*
        cylinder — segment 3 — and the walls are the two annuli."""
        assert roles_of(radial('male'), 'RadGroove') == {
            3: 'groove_floor', 2: 'groove_flank_0', 0: 'groove_flank_1'}

    def test_a_female_gland_floors_on_lateral_1(self):
        """Cuts outward from the bore ID: same rectangle, opposite
        answer. Three gland types, three different floors — which is the
        whole argument for the role name."""
        assert roles_of(radial('female'), 'RadGroove') == {
            1: 'groove_floor', 2: 'groove_flank_0', 0: 'groove_flank_1'}

    def test_groove_flank_0_is_the_lower_of_the_two_either_way(self):
        """The walls are separated along exactly one coordinate — radius
        for a face seal, z for a radial gland — and are ordered along
        it, ascending. So `groove_flank_0` is the inner side of a face seal and
        the lower side of a radial one without the caller having to know
        which kind they are holding.

        `flank`, not `wall`: `wall_<i>` is already a polygonal cut's
        numbered side, and `test_side_plane_implementations_agree`
        gathers every `.wall_<i>` on the shipped examples and hands it
        to a side-plane predictor written for extrusions. Two grooves'
        worth of revolve faces went through it before this file borrowed
        the machinist's word instead."""
        assert roles_of(axial(), 'FaceGroove')[3] == 'groove_flank_0'
        assert roles_of(radial('male'), 'RadGroove')[2] == 'groove_flank_0'


# ── What it refuses ──────────────────────────────────────────────────────────


class TestItRefusesRatherThanGuessing:

    def test_an_ordinary_revolve_gets_no_roles(self):
        """`coffee_mug` is a revolve too. Roles are for the shapes the
        standards helpers stamp, and nothing else — a revolve whose
        segments the tree cannot identify gets the indexed names it
        always had."""
        part = _part()

        @part.sketch(part.XZ_plane, name='prof')
        def prof(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        part.revolve(prof, axis=part.axis.Z, name='Body')
        assert roles_of(part, 'Body') == {}
        assert 'groove_floor' not in suffixes(part, 'Body')

    def test_a_square_section_is_refused(self):
        """Width and depth within 1% of each other and the two are no
        longer separable by length, so which side is the floor is a
        guess. AS568 glands are never square — Parker makes the groove
        wider than the o-ring's cross-section and shallower than it — so
        this costs nothing real and buys a refusal instead of a wrong
        `floor`."""
        part = axial()
        node = part._feature_index['FaceGroove']
        node.params['groove_depth_si'] = node.params['groove_width_si']
        assert _groove_roles(node, part) is None

    def test_an_unknown_gland_type_is_refused(self):
        part = radial('male')
        node = part._feature_index['RadGroove']
        node.params['groove_gland_type'] = 'floating'
        assert _groove_roles(node, part) is None

    def test_the_seal_type_string_is_not_what_decides(self):
        """`oring_groove(seal_type='static_radial')` stamps
        ``oring_seal_type='static_radial'`` and still cuts the *axial*
        profile — the helper warns, and `part/_oring.py` says v1 renders
        only the axial gland. A recogniser keyed on that string would
        put this part's floor on a flank. Roles follow the geometry that
        was built."""
        part = _part()

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            sk.circle(sk.point(0 * inch, 0 * inch), DISC_R, name='outer')
            return sk

        part.extrude(disc_sk, depth=DISC_T, name='Disc')
        with pytest.warns(UserWarning):
            part.oring_groove(
                plane=part.offset_plane(part.XY_plane, offset=DISC_T),
                spec=SPEC, seal_type='static_radial', name='Mislabelled')

        node = part._feature_index['Mislabelled']
        assert node.params['oring_seal_type'] == 'static_radial'
        assert roles_of(part, 'Mislabelled') == {
            2: 'groove_floor', 3: 'groove_flank_0', 1: 'groove_flank_1'}


# ── The params have to exist when the faces are named ────────────────────────


class TestTheParamsAreVisibleWhenTheFacesAreNamed:
    """The bug this change had to fix to work at all, kept as a test.

    Both helpers stamp their params **after** `cut_revolve` has
    registered the feature, and registration is what propagates names —
    so at naming time none of the keys `_groove_roles` reads existed
    yet. It did not fail uniformly, which is what made it worth pinning:
    a groove got its roles if and only if some *later* feature happened
    to trigger a rebuild. On `oring_piston` that meant the first of two
    identical grooves was named and the second was not.
    """

    def test_a_groove_that_is_the_last_feature_still_gets_roles(self):
        assert 'groove_floor' in suffixes(axial(), 'FaceGroove')

    def test_and_a_groove_restored_by_redo_still_has_them(self):
        """The other route to a registry: `_restore_state` propagates
        from the snapshotted feature list rather than from the helper,
        so it never runs the rebuild the helper does. It does not need
        to — by then the params are on the node — but the fix would be
        easy to write in a way that only worked on the way in."""
        part = axial()
        part.undo()
        assert 'FaceGroove' not in part._feature_index
        part.redo()
        assert 'groove_floor' in suffixes(part, 'FaceGroove')

    def test_and_so_does_the_last_of_several(self):
        part = _part()
        zero = 0 * inch

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([(zero, zero), (SEAL_DIA / 2, zero),
                         (SEAL_DIA / 2, 3.0 * inch), (zero, 3.0 * inch)])
            return sk

        part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Body')
        for i, z in enumerate((0.8 * inch, 2.2 * inch), start=1):
            part.oring_groove_radial(spec=SPEC, seal_dia=SEAL_DIA,
                                     z_center=z, gland_type='male',
                                     name=f'Seal{i}')
        assert ['groove_floor' in suffixes(part, f'Seal{i}') for i in (1, 2)] \
            == [True, True]


# ── Against the solid OpenCASCADE actually builds ────────────────────────────

#: `FeatureEvaluator` builds in millimetres; the propagator's params and
#: profile points are SI metres.
_MM_PER_SI = 1000.0


@pytest.mark.occ
class TestTheMouthGetsNoRole:
    """The claim the role vocabulary rests on, measured rather than
    reasoned: a four-sided profile makes a **three**-faced trough.

    The fourth side lies in the sealing surface, and OpenCASCADE does
    not build it — it splits that surface in two around the groove
    instead. Asserting this from the profile would be asserting the
    thing that needs checking; what is asserted here is that the
    annulus (or cylinder) the mouth would be is on the B-rep at the
    floor's end of the cut and absent at the mouth's.

    If a future evaluator does build a mouth face, these fail and the
    answer is to give it a role in `_groove_roles` — the naming side
    following the geometry, as `UNBUILT_FEATURE_KINDS` has it.
    """

    def _surfaces(self, part):
        """``[(kind, key_mm, area_mm2), ...]`` for every face on the
        solid — ``key`` being z for a plane and radius for a cylinder."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[1][0]
        assert evaluator.warnings == [], evaluator.warnings

        seen, walk = TopTools_IndexedMapOfShape(), None
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        out = []
        for i in range(1, seen.Size() + 1):
            face = seen.FindKey(i)
            surface = BRepAdaptor_Surface(face)
            props = GProp_GProps()
            brepgprop.SurfaceProperties(face, props)
            if surface.GetType() == GeomAbs_Plane:
                out.append(('plane', surface.Plane().Location().Z(),
                            props.Mass()))
            elif surface.GetType() == GeomAbs_Cylinder:
                out.append(('cyl', surface.Cylinder().Radius(),
                            props.Mass()))
        return out

    def _rect(self, part, feature):
        """The gland rectangle in millimetres — ``(r_in, r_out, z_bot,
        z_top)`` — read off the profile the helper drew."""
        from kenforma.geometry._propagation import _revolve_profile_points

        points = _revolve_profile_points(part._feature_index[feature], part)
        radii = [p[0] * _MM_PER_SI for p in points]
        zs = [p[1] * _MM_PER_SI for p in points]
        return min(radii), max(radii), min(zs), max(zs)

    def _count(self, surfaces, kind, key, area):
        return sum(1 for k, v, a in surfaces
                   if k == kind and v == pytest.approx(key, abs=1e-6)
                   and a == pytest.approx(area, rel=1e-6))

    def _swept(self, part, feature, position):
        """``(kind, key_mm, area_mm2)`` for the surface the profile
        segment behind ``lateral_<position>`` sweeps — computed from the
        profile, so it can be looked for on the B-rep."""
        from kenforma.geometry._propagation import (
            _revolve_profile_points, _revolve_segments,
        )

        node = part._feature_index[feature]
        points = _revolve_profile_points(node, part)
        index = _revolve_segments(node, part)[position][0]
        r0, z0 = (points[index][0] * _MM_PER_SI,
                  points[index][1] * _MM_PER_SI)
        r1, z1 = (points[(index + 1) % len(points)][0] * _MM_PER_SI,
                  points[(index + 1) % len(points)][1] * _MM_PER_SI)

        if z0 == z1:
            return ('plane', z0,
                    math.pi * (max(r0, r1) ** 2 - min(r0, r1) ** 2))
        return ('cyl', r0, 2 * math.pi * r0 * abs(z1 - z0))

    @pytest.mark.parametrize('part,feature', [
        (axial(), 'FaceGroove'),
        (radial('male'), 'RadGroove'),
        (radial('female'), 'RadGroove'),
    ])
    def test_every_role_names_a_surface_the_solid_carries(self, part, feature):
        """The end-to-end assertion, and the one that cannot drift.

        `TestEachRolePointsAtTheRightSegment` pins the mapping against
        literals worked out by hand; this walks it the other way —
        `floor` → its profile segment → the surface that segment sweeps
        → is that surface on the B-rep. Get the mapping wrong in
        `_groove_roles` and a role lands on the mouth, whose surface is
        not there, and this fails for all three gland types at once.
        """
        surfaces = self._surfaces(part)
        roles = roles_of(part, feature)
        assert len(roles) == 3

        missing = [role for position, role in sorted(roles.items())
                   if self._count(surfaces, *self._swept(
                       part, feature, position)) != 1]
        assert missing == []

    @pytest.mark.parametrize('part,feature', [
        (axial(), 'FaceGroove'),
        (radial('male'), 'RadGroove'),
        (radial('female'), 'RadGroove'),
    ])
    def test_and_the_one_left_unnamed_is_the_one_not_there(self, part, feature):
        """The other half. Three roles for four laterals is only honest
        if the fourth is the absent one — otherwise the vocabulary has
        simply lost a face the solid carries."""
        surfaces = self._surfaces(part)
        unroled = [p for p in range(4) if p not in roles_of(part, feature)]
        assert len(unroled) == 1
        assert self._count(surfaces,
                           *self._swept(part, feature, unroled[0])) == 0

    def test_a_face_seal_has_the_annulus_at_the_bottom_and_not_the_top(self):
        part = axial()
        surfaces = self._surfaces(part)
        r_in, r_out, z_bot, z_top = self._rect(part, 'FaceGroove')
        annulus = math.pi * (r_out ** 2 - r_in ** 2)

        assert self._count(surfaces, 'plane', z_bot, annulus) == 1, 'groove_floor'
        assert self._count(surfaces, 'plane', z_top, annulus) == 0, 'mouth'

    def test_and_both_of_a_face_seal_s_walls_are_there(self):
        """So the test above is not passing because the groove built
        nothing."""
        part = axial()
        surfaces = self._surfaces(part)
        r_in, r_out, z_bot, z_top = self._rect(part, 'FaceGroove')
        depth = z_top - z_bot

        assert self._count(surfaces, 'cyl', r_in,
                           2 * math.pi * r_in * depth) == 1, 'groove_flank_0'
        assert self._count(surfaces, 'cyl', r_out,
                           2 * math.pi * r_out * depth) == 1, 'groove_flank_1'

    @pytest.mark.parametrize('gland', ['male', 'female'])
    def test_a_radial_gland_has_the_cylinder_at_the_root_and_not_the_seal(
            self, gland):
        """Mirror image of the face seal, and the two glands are mirror
        images of each other: the male's root is the *inner* cylinder
        and the female's the outer, while the surface neither of them
        builds is the one at the sealing diameter."""
        part = radial(gland)
        surfaces = self._surfaces(part)
        r_in, r_out, z_bot, z_top = self._rect(part, 'RadGroove')
        width = z_top - z_bot
        root, seal = (r_in, r_out) if gland == 'male' else (r_out, r_in)

        assert self._count(surfaces, 'cyl', root,
                           2 * math.pi * root * width) == 1, 'groove_floor'
        assert self._count(surfaces, 'cyl', seal,
                           2 * math.pi * seal * width) == 0, 'mouth'

    @pytest.mark.parametrize('gland', ['male', 'female'])
    def test_and_both_of_a_radial_gland_s_walls_are_there(self, gland):
        part = radial(gland)
        surfaces = self._surfaces(part)
        r_in, r_out, z_bot, z_top = self._rect(part, 'RadGroove')
        annulus = math.pi * (r_out ** 2 - r_in ** 2)

        assert [self._count(surfaces, 'plane', z, annulus)
                for z in (z_bot, z_top)] == [1, 1]

    @pytest.mark.parametrize('with_groove,without,feature', [
        (axial(), axial(groove=False), 'FaceGroove'),
        (radial('male'), radial('male', groove=False), 'RadGroove'),
        (radial('female'), radial('female', groove=False), 'RadGroove'),
    ])
    def test_the_groove_adds_four_faces_and_names_three(
            self, with_groove, without, feature):
        """The count, stated the way the pattern files state theirs.

        Four, not five: three faces of its own, plus the sealing
        surface splitting in two around it. The registry gains three
        role names, so **roles and built faces agree at three** — which
        is the property #302's family is about, and the reason the
        mouth is left unnamed.

        Taken against a part built without ever calling the helper.
        Suppressing the feature instead does not work: `FeatureEvaluator`
        builds it anyway, so the control would have carried the groove
        and the delta would have been zero.
        """
        added = len(self._surfaces(with_groove)) - len(self._surfaces(without))
        assert added == 4
        assert len(roles_of(with_groove, feature)) == 3


@pytest.mark.occ
class TestTheRolesDoNotDisturbTheBinder:
    """The safety property, measured whole-part rather than argued.

    `assign_matches_multi` is a **global** assignment: every name
    competes for every face, so a name added anywhere can move a
    binding somewhere else. A role predicting the same surface as the
    `lateral_<i>` it names would put the two in competition for one
    OCC face, and whichever lost would go unbound — so a drawing
    dimensioning `FaceGroove.lateral_2` could quietly stop resolving
    because `FaceGroove.groove_floor` had been added.

    The drawings binder now places the roles. They share the face
    their ``lateral_<i>`` already owned, so a drawing dimensioning
    `FaceGroove.lateral_2` still resolves and `FaceGroove.groove_floor`
    starts resolving too. The bound *geometric* set is what must not
    move.
    """

    def _bound(self, part, *, drop_roles=False):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.drawing.binding.expected import expected_attrs
        from kenforma.drawing.binding.match import assign_matches_multi
        from kenforma.drawing.binding.occ_attrs import occ_face_attrs
        from kenforma.export.step import FeatureEvaluator

        solid = FeatureEvaluator(part).evaluate()[1][0]
        seen, walk = TopTools_IndexedMapOfShape(), None
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        occ = [(seen.FindKey(i), occ_face_attrs(seen.FindKey(i)))
               for i in range(1, seen.Size() + 1)]
        faces = sorted(part._face_registry.all_faces(),
                       key=lambda f: f.identifier)
        if drop_roles:
            roles = {role
                     for node in part._features
                     for role in (_groove_roles(node, part) or {}).values()}
            faces = [f for f in faces if f.identifier.split('.', 1)[1]
                     not in roles]
        named = [(f, expected_attrs(f, part)) for f in faces]
        return sorted(face.identifier
                      for face in assign_matches_multi(named, occ))

    @pytest.mark.parametrize('part', [
        axial(), radial('male'), radial('female'),
    ], ids=['axial', 'male', 'female'])
    def test_the_bound_set_is_the_same_name_for_name(self, part):
        """The control is the same solid with the role names withheld
        from the assignment — not a part built without the groove,
        which binds differently because the groove splits the sealing
        surface in two and that name stops resolving on its own
        account."""
        roles = {role
                 for node in part._features
                 for role in (_groove_roles(node, part) or {}).values()}
        with_roles = self._bound(part)
        without = self._bound(part, drop_roles=True)
        geometric = [name for name in with_roles
                     if name.split('.', 1)[1] not in roles]
        assert geometric == without
        assert [name for name in with_roles
                if name.split('.', 1)[1] in roles]

    @pytest.mark.parametrize('part,feature', [
        (axial(), 'FaceGroove'),
        (radial('male'), 'RadGroove'),
        (radial('female'), 'RadGroove'),
    ])
    def test_no_role_takes_a_face_from_the_lateral_that_names_it(
            self, part, feature):
        """The competition that would matter, stated directly: the
        laterals that were bound before roles existed still are, and
        the roles now bind *with* them rather than instead of them."""
        bound = self._bound(part)
        roles = set(roles_of(part, feature).values())

        assert [b for b in bound
                if b.split('.', 1)[1] in roles] != []
        assert [b for b in bound if b.startswith(feature + '.lateral')] != []
