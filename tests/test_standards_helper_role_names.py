"""
tests/test_standards_helper_role_names.py
=========================================
Standards-helper faces get role names, alongside the geometric ones.

``oring_groove`` shipped first (PR #436). The next three —
``thread_hole``, ``sae_port`` and ``flange`` — shipped in PR #467.
This file now also covers ``thread_bolt``, the last of the five:
one revolve whose profile changes with shank / runout / tip.

**Add alongside.** `docs/decisions.md`'s role-names entry: a friendlier
name is appended next to the primitive-composition name, never in
place of it. ``M6_hole_1.wall`` keeps working and ``M6_hole_1.bore``
starts working. ``Bolt_shaft.lateral_1`` keeps working and
``Bolt_shaft.shank`` starts working. Aliases are not a third option
— part-global and single-valued, so two holes collide.

**The spelling is Andrew's, adapted from D1.** The same entry names
``bore`` / ``groove_floor`` / ``raised_face_top`` as the shape a
standards helper's role takes. The SAE counterbore floor follows
that as ``counterbore_floor``; a B16.5 bolt hole is ``bolt_hole``.
D1's original ``thread_bolt`` row promised ``head_top`` /
``head_side`` / ``shank_lateral`` / ``thread_lateral`` / ``tip``.
The ``_lateral`` suffix is dropped the same way #467 dropped it
from D1's ``bore_lateral``. ``runout`` is newly coined — D1 had no
name for the taper.

**Why it is worth a name at all.** The helpers do not emit a node kind
of their own, so faces carry the primitives they compose from
(``Flange_bolt_seed.wall``, ``InletPort_counterbore.bottom``,
``Bolt_shaft.lateral_3``). The counterbore floor is the port's seal
face; the raised-face top is ``lateral_6`` on both RF and RTJ; the
threaded cylinder is ``lateral_3`` on a shank-and-runout bolt and
``lateral_2`` on a fully-threaded one. That is a lookup table a
user should not keep to dimension a standard feature.

Five ``EXAMPLE_HASHES`` rows have moved across the two passes:
``tapped_flange``, ``sae_manifold``, ``b165_flange``,
``b165_rtj_flange`` (#467), and ``m8_hex_bolt`` (this pass).
``part_geometry_hash`` composes face identifiers.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry._propagation import (
    _bolt_roles, _cut_roles, _flange_roles,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


def _part(length=inch) -> Part:
    return Part(name='helper_probe', material=Material.steel(),
                units=UnitSystem(length=length, angle=degree),
                registry=ColorRegistry())


def suffixes(part: Part, feature: str) -> list[str]:
    return sorted(f.identifier.split('.', 1)[1]
                  for f in part._face_registry.all_faces()
                  if f.identifier.startswith(feature + '.')
                  and '.' not in f.identifier[len(feature) + 1:])


def cut_roles_of(part: Part, feature: str) -> dict[str, str]:
    return _cut_roles(part._feature_index[feature], part) or {}


def flange_roles_of(part: Part, feature: str) -> dict[int, str]:
    return _flange_roles(part._feature_index[feature], part) or {}


def bolt_roles_of(part: Part, feature: str) -> dict[int, str]:
    return _bolt_roles(part._feature_index[feature], part) or {}


def bolted(**kwargs) -> Part:
    """An M8 bolt. Defaults match ``examples/m8_hex_bolt.kenforma``:
    30 mm under the head, 20 mm thread, hex head, runout, tip
    chamfer. ``name`` defaults to ``Bolt`` so the faces are
    ``Bolt_head.*`` / ``Bolt_shaft.*``."""
    part = _part(mm)
    opts = dict(spec='M8x1.25', length=30.0 * mm,
                thread_length=20.0 * mm, head='hex',
                runout=True, tip_chamfer=True, name='Bolt')
    opts.update(kwargs)
    part.thread_bolt(**opts)
    return part


def tapped(*, through: bool) -> Part:
    """A disc with one M8 tap. ``through=False`` uses a plate thick
    enough that the allowance still leaves a floor."""
    part = _part(mm)
    thick = 8 * mm if through else 40 * mm

    @part.sketch(part.XY_plane, name='disc_sk')
    def disc_sk(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 30 * mm, name='outer')
        return sk

    part.extrude(disc_sk, depth=thick, name='Disc')
    part.thread_hole(
        plane=part.offset_plane(part.XY_plane, offset=thick),
        center=(0 * mm, 0 * mm), spec='M8x1.25',
        depth=thick if through else 12 * mm,
        through=through, name='Tap')
    return part


def ported() -> Part:
    part = _part(inch)

    @part.sketch(part.XY_plane, name='block_sk')
    def block_sk(sk):
        sk.polyline([(0 * inch, 0 * inch), (3 * inch, 0 * inch),
                     (3 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(block_sk, depth=1.5 * inch, name='Block')
    part.sae_port(
        plane=part.offset_plane(part.XY_plane, offset=1.5 * inch),
        center=(1.5 * inch, 1.0 * inch), spec='SAE-08', name='InletPort')
    return part


def flanged(face_type: str = 'RF') -> Part:
    part = _part(inch)
    cls = 300 if face_type == 'RTJ' else 150
    part.flange(nps=4, pressure_class=cls, face_type=face_type, name='Flange')
    return part


# ── Added alongside, never in place of ───────────────────────────────────────


class TestTheRolesAreAddedNotSubstituted:
    """The decision the handoff note was blocked on, pinned."""

    def test_a_tapped_hole_keeps_its_wall(self):
        have = set(suffixes(tapped(through=True), 'Tap'))
        assert {'wall', 'bore'} <= have

    def test_a_port_keeps_its_primitive_names(self):
        part = ported()
        assert {'wall', 'bottom'} <= set(suffixes(part, 'InletPort'))
        assert {'wall', 'bottom'} <= set(suffixes(part, 'InletPort_counterbore'))

    def test_and_gains_the_roles_too(self):
        part = ported()
        assert 'bore' in suffixes(part, 'InletPort')
        assert {'counterbore', 'counterbore_floor'} <= set(
            suffixes(part, 'InletPort_counterbore'))

    def test_a_flange_keeps_its_laterals_and_walls(self):
        part = flanged('RF')
        have = set(suffixes(part, 'Flange'))
        assert {'lateral', 'lateral_0', 'lateral_6', 'raised_face_top'} <= have
        assert {'wall', 'bore'} <= set(suffixes(part, 'Flange_bore'))
        assert {'wall', 'bolt_hole'} <= set(suffixes(part, 'Flange_bolt_seed'))

    def test_a_role_resolves_through_named_face(self):
        part = tapped(through=True)
        assert part.named_face('Tap.bore').identifier == 'Tap.bore'

    def test_a_bolt_keeps_its_laterals(self):
        part = bolted()
        head = set(suffixes(part, 'Bolt_head'))
        shaft = set(suffixes(part, 'Bolt_shaft'))
        assert {'lateral', 'lateral_0', 'lateral_1', 'lateral_2',
                'head_top', 'head_side'} <= head
        assert {'lateral', 'lateral_0', 'lateral_1', 'lateral_2',
                'lateral_3', 'lateral_4',
                'shank', 'runout', 'thread', 'tip'} <= shaft

    def test_a_bolt_role_resolves_through_named_face(self):
        part = bolted()
        assert part.named_face('Bolt_shaft.thread').identifier == (
            'Bolt_shaft.thread')
        assert part.named_face('Bolt_head.head_top').identifier == (
            'Bolt_head.head_top')

    def test_two_bolts_on_one_part_do_not_collide(self):
        part = _part(mm)
        part.thread_bolt(spec='M8', length=30.0 * mm, name='A')
        part.thread_bolt(spec='M8', length=30.0 * mm, name='B')
        assert (part.named_face('A_shaft.thread').identifier,
                part.named_face('B_shaft.thread').identifier) == (
                    'A_shaft.thread', 'B_shaft.thread')

    def test_two_holes_on_one_part_do_not_collide(self):
        part = _part(mm)

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 30 * mm)
            return sk

        part.extrude(disc_sk, depth=8 * mm, name='Disc')
        top = part.offset_plane(part.XY_plane, offset=8 * mm)
        part.thread_hole(plane=top, center=(10 * mm, 0 * mm),
                         spec='M6', depth=8 * mm, through=True, name='A')
        part.thread_hole(plane=top, center=(-10 * mm, 0 * mm),
                         spec='M6', depth=8 * mm, through=True, name='B')
        assert (part.named_face('A.bore').identifier,
                part.named_face('B.bore').identifier) == ('A.bore', 'B.bore')


# ── Pinned mapping ───────────────────────────────────────────────────────────


class TestEachRolePointsAtTheRightFace:

    def test_a_tapped_hole_roles_its_wall(self):
        assert cut_roles_of(tapped(through=True), 'Tap') == {'wall': 'bore'}

    def test_a_port_roles_the_bore_and_the_seal_face(self):
        part = ported()
        assert cut_roles_of(part, 'InletPort') == {'wall': 'bore'}
        assert cut_roles_of(part, 'InletPort_counterbore') == {
            'wall': 'counterbore', 'bottom': 'counterbore_floor'}

    def test_an_rf_flange_floors_raised_face_on_lateral_6(self):
        """Hub back and RF top share a radius on NPS 4 Class 150
        (hub OD = RF OD). Highest z is what separates them."""
        assert flange_roles_of(flanged('RF'), 'Flange') == {6: 'raised_face_top'}

    def test_an_rtj_flange_floors_raised_face_on_lateral_6_too(self):
        assert flange_roles_of(flanged('RTJ'), 'Flange') == {6: 'raised_face_top'}

    def test_a_flat_face_has_no_raised_face_top(self):
        part = flanged('FF')
        assert flange_roles_of(part, 'Flange') == {}
        assert 'raised_face_top' not in suffixes(part, 'Flange')

    def test_a_hex_bolt_roles_the_head_and_the_shaft(self):
        """Shank + runout + tip: the threaded cylinder is
        ``lateral_3``, not ``lateral_1``. That is the lookup table."""
        part = bolted()
        assert bolt_roles_of(part, 'Bolt_head') == {
            1: 'head_side', 2: 'head_top'}
        assert bolt_roles_of(part, 'Bolt_shaft') == {
            1: 'shank', 2: 'runout', 3: 'thread', 4: 'tip'}

    def test_a_fully_threaded_bolt_has_no_shank(self):
        part = bolted(thread_length=30.0 * mm)
        assert bolt_roles_of(part, 'Bolt_shaft') == {
            1: 'runout', 2: 'thread', 3: 'tip'}
        assert 'shank' not in suffixes(part, 'Bolt_shaft')

    def test_without_runout_the_shoulder_is_unnamed(self):
        """The helper draws a radial step, not a taper. D1 did not
        name the step and it is not the runout."""
        part = bolted(runout=False)
        roles = bolt_roles_of(part, 'Bolt_shaft')
        assert roles == {1: 'shank', 3: 'thread', 4: 'tip'}
        assert 'runout' not in suffixes(part, 'Bolt_shaft')

    def test_a_flat_tip_is_still_tip(self):
        """D1 did not distinguish the chamfer from the end disc."""
        part = bolted(tip_chamfer=False)
        assert bolt_roles_of(part, 'Bolt_shaft')[4] == 'tip'
        assert 'tip' in suffixes(part, 'Bolt_shaft')

    def test_a_flat_head_floors_head_top_on_lateral_0(self):
        """The flush face is the highest z; the cone is the side.
        Hex puts ``head_top`` on ``lateral_2`` — same role, different
        index, which is the whole argument for the name."""
        part = bolted(head='flat')
        assert bolt_roles_of(part, 'Bolt_head') == {
            0: 'head_top', 1: 'head_side'}

    def test_a_stud_has_no_head_roles(self):
        part = bolted(head='none')
        assert 'Bolt_head' not in part._feature_index
        assert bolt_roles_of(part, 'Bolt_shaft') == {
            1: 'shank', 2: 'runout', 3: 'thread', 4: 'tip'}

    def test_the_shaft_junction_disc_gets_no_role(self):
        """``lateral_0`` is the z=0 disc. After the head fuse it is
        interior; minting a friendlier name for it would be #302's
        defect. D1 did not name it either."""
        part = bolted()
        assert 0 not in bolt_roles_of(part, 'Bolt_shaft')
        assert 'bearing_face' not in suffixes(part, 'Bolt_shaft')
        assert 'bearing_face' not in suffixes(part, 'Bolt_head')

    def test_a_bolt_pattern_copies_the_seed_role(self):
        part = flanged('RF')
        assert 'bolt_hole' in suffixes(part, 'Flange_bolt_seed')
        assert part.named_face(
            'Flange_bolt_pattern.instance_1.Flange_bolt_seed.bolt_hole'
        ).identifier.endswith('.bolt_hole')


# ── What it refuses ──────────────────────────────────────────────────────────


class TestItRefusesRatherThanGuessing:

    def test_an_ordinary_circular_cut_gets_no_roles(self):
        part = _part(mm)

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 20 * mm)
            return sk

        part.extrude(disc_sk, depth=8 * mm, name='Disc')

        @part.sketch(part.offset_plane(part.XY_plane, offset=8 * mm),
                     name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 4 * mm)
            return sk

        part.cut_extrude(hole_sk, depth=8 * mm, name='Hole')
        assert cut_roles_of(part, 'Hole') == {}
        assert 'bore' not in suffixes(part, 'Hole')

    def test_thread_spec_alone_is_not_what_decides(self):
        """SAE ports stamp ``thread_spec`` on the tap-drill bore too.
        A recogniser keyed on that string would be right for
        ``thread_hole`` and wrong the moment anything else tagged a
        thread for STEP. Roles follow the helper-stamped role key."""
        part = tapped(through=True)
        node = part._feature_index['Tap']
        del node.params['hole_role']
        assert node.params.get('thread_spec')
        assert _cut_roles(node, part) is None

    def test_an_ordinary_revolve_gets_no_bolt_roles(self):
        part = _part(inch)

        @part.sketch(part.XZ_plane, name='prof')
        def prof(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        part.revolve(prof, axis=part.axis.Z, name='Body')
        assert bolt_roles_of(part, 'Body') == {}
        assert 'shank' not in suffixes(part, 'Body')
        assert 'head_top' not in suffixes(part, 'Body')

    def test_fastener_role_is_what_decides_not_thread_spec(self):
        """Same shape as the hole test: SAE ports stamp
        ``thread_spec`` too. A recogniser keyed on that string would
        be right for ``thread_bolt`` and wrong the moment anything
        else tagged a thread for STEP."""
        part = bolted()
        node = part._feature_index['Bolt_shaft']
        del node.params['fastener_role']
        assert node.params.get('thread_spec')
        assert _bolt_roles(node, part) is None

    def test_an_ordinary_revolve_gets_no_flange_roles(self):
        part = _part(inch)

        @part.sketch(part.XZ_plane, name='prof')
        def prof(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        part.revolve(prof, axis=part.axis.Z, name='Body')
        assert flange_roles_of(part, 'Body') == {}
        assert 'raised_face_top' not in suffixes(part, 'Body')


# ── The params have to exist when the faces are named ────────────────────────


class TestTheParamsAreVisibleWhenTheFacesAreNamed:
    """Same bug the o-ring glands had: helpers stamp after
    ``cut_extrude`` / ``revolve`` registers, and registration is what
    propagates names. A helper that is the last feature on the part
    used to get no roles."""

    def test_a_hole_that_is_the_last_feature_still_gets_roles(self):
        assert 'bore' in suffixes(tapped(through=True), 'Tap')

    def test_and_a_port_that_is_the_last_feature_names_both_cuts(self):
        part = ported()
        assert 'bore' in suffixes(part, 'InletPort')
        assert 'counterbore_floor' in suffixes(part, 'InletPort_counterbore')

    def test_and_a_flange_that_is_the_last_feature_names_the_raised_face(self):
        assert 'raised_face_top' in suffixes(flanged('RF'), 'Flange')

    def test_and_a_bolt_that_is_the_last_feature_names_the_shaft(self):
        """The shaft is the terminal feature. Without the rebuild
        after the post-registration stamp, ``fastener_role`` would
        not exist when its faces were named."""
        part = bolted()
        assert 'thread' in suffixes(part, 'Bolt_shaft')
        assert 'shank' in suffixes(part, 'Bolt_shaft')
        assert 'head_top' in suffixes(part, 'Bolt_head')

    def test_and_a_hole_restored_by_redo_still_has_them(self):
        part = tapped(through=True)
        part.undo()
        assert 'Tap' not in part._feature_index
        part.redo()
        assert 'bore' in suffixes(part, 'Tap')

    def test_and_a_bolt_restored_by_redo_still_has_them(self):
        part = bolted()
        part.undo()
        assert 'Bolt_shaft' not in part._feature_index
        part.redo()
        assert 'thread' in suffixes(part, 'Bolt_shaft')
        assert 'head_top' in suffixes(part, 'Bolt_head')


# ── Against the solid OpenCASCADE actually builds ────────────────────────────


@pytest.mark.occ
class TestTheRolesNameSurfacesTheSolidCarries:

    def _surfaces(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[1][0]
        assert evaluator.warnings == [], evaluator.warnings

        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()

        out = []
        for i in range(1, seen.Size() + 1):
            face = seen.FindKey(i)
            kind = BRepAdaptor_Surface(face).GetType()
            if kind == GeomAbs_Plane:
                out.append('plane')
            elif kind == GeomAbs_Cylinder:
                out.append('cyl')
            else:
                out.append('other')
        return out

    def test_a_through_tap_adds_one_cylinder(self):
        """The hole's only role is ``bore``, and the solid gains one
        cylinder — the wall. No floor, so no floor role."""
        part = tapped(through=True)
        bare = tapped(through=True)
        # Rebuild a control without the hole by undoing it.
        bare.undo()
        added = len(self._surfaces(part)) - len(self._surfaces(bare))
        assert added == 1
        assert cut_roles_of(part, 'Tap') == {'wall': 'bore'}

    def test_a_port_adds_the_counterbore_floor(self):
        """Three roles, and the solid carries the three surfaces: two
        cylinders (counterbore + tap-drill) and the seal-face annulus."""
        part = ported()
        roles = (list(cut_roles_of(part, 'InletPort').values())
                 + list(cut_roles_of(part, 'InletPort_counterbore').values()))
        assert sorted(roles) == ['bore', 'counterbore', 'counterbore_floor']
        kinds = self._surfaces(part)
        assert kinds.count('cyl') >= 2
        assert kinds.count('plane') >= 1

    def test_a_bolt_names_the_surfaces_the_helper_drew(self):
        """Six roles, and the solid carries them: two head planes
        (top + underhead), the head cylinder, the shank cylinder,
        the thread cylinder, plus the runout and tip cones. The
        junction disc is interior after the fuse and has no role."""
        part = bolted()
        roles = (list(bolt_roles_of(part, 'Bolt_head').values())
                 + list(bolt_roles_of(part, 'Bolt_shaft').values()))
        assert sorted(roles) == [
            'head_side', 'head_top', 'runout', 'shank', 'thread', 'tip']
        kinds = self._surfaces(part)
        assert kinds.count('cyl') >= 3
        assert kinds.count('plane') >= 1


@pytest.mark.occ
class TestTheRolesDoNotDisturbTheBinder:
    """``assign_matches_multi`` is a global assignment. A role that
    predicted the same surface as its geometric name used to put the
    two in competition, so ``expected_attrs`` returned ``unknown``
    and the bound set stayed unchanged.

    The drawings binder now places the roles. They share the face
    their geometric name already owned (``alongside``), so a drawing
    dimensioning ``InletPort.wall`` still resolves and
    ``InletPort.bore`` starts resolving too. The bound *geometric*
    set is what must not move."""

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
        seen = TopTools_IndexedMapOfShape()
        walk = TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        occ = [(seen.FindKey(i), occ_face_attrs(seen.FindKey(i)))
               for i in range(1, seen.Size() + 1)]
        faces = sorted(part._face_registry.all_faces(),
                       key=lambda f: f.identifier)
        if drop_roles:
            roles = set()
            for node in part._features:
                roles.update((_cut_roles(node, part) or {}).values())
                roles.update((_flange_roles(node, part) or {}).values())
                roles.update((_bolt_roles(node, part) or {}).values())
            faces = [f for f in faces
                     if f.identifier.rsplit('.', 1)[-1] not in roles]
        named = [(f, expected_attrs(f, part)) for f in faces]
        return sorted(face.identifier
                      for face in assign_matches_multi(named, occ))

    @pytest.mark.parametrize('factory', [
        lambda: tapped(through=True),
        ported,
        lambda: flanged('RF'),
        bolted,
    ], ids=['thread_hole', 'sae_port', 'flange', 'thread_bolt'])
    def test_the_bound_set_is_the_same_name_for_name(self, factory):
        part = factory()
        roles = set()
        for node in part._features:
            roles.update((_cut_roles(node, part) or {}).values())
            roles.update((_flange_roles(node, part) or {}).values())
            roles.update((_bolt_roles(node, part) or {}).values())
        with_roles = self._bound(part)
        without = self._bound(part, drop_roles=True)
        geometric = [name for name in with_roles
                     if name.rsplit('.', 1)[-1] not in roles]
        assert geometric == without
        assert [name for name in with_roles
                if name.rsplit('.', 1)[-1] in roles]
