"""
tests/test_drawing_binding_helper_roles.py
==========================================
Standards-helper role suffixes bind, on the faces they already name.

Naming shipped in #467 / #474 / #436. ``expected_attrs`` used to
return ``unknown`` for ``.bore``, ``.counterbore``,
``.counterbore_floor``, ``.raised_face_top``, ``.bolt_hole`` and the
bolt / groove roles, so a drawing could not hang a callout on them.
Placement is this file's job. No new names are minted — the kernel's
``_cut_roles`` / ``_flange_roles`` / ``_bolt_roles`` / ``_groove_roles``
are what decide which suffix is a role and which geometric name it
sits on.

**The competition answer.** Both names predict the same surface. The
matcher shares the OCC face when the role prediction carries
``alongside: True`` and the scores tie. Exclusive assignment still
holds for everything else (``.lateral`` vs ``.lateral_N``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.binding.expected import expected_attrs
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


REPO_ROOT = Path(__file__).parent.parent


def _part(length=inch) -> Part:
    return Part(name='helper_bind', material=Material.steel(),
                units=UnitSystem(length=length, angle=degree),
                registry=ColorRegistry())


def tapped() -> Part:
    part = _part(mm)

    @part.sketch(part.XY_plane, name='disc_sk')
    def disc_sk(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 30 * mm)
        return sk

    part.extrude(disc_sk, depth=8 * mm, name='Disc')
    part.thread_hole(
        plane=part.offset_plane(part.XY_plane, offset=8 * mm),
        center=(0 * mm, 0 * mm), spec='M8x1.25',
        depth=8 * mm, through=True, name='Tap')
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


def bolted() -> Part:
    part = _part(mm)
    part.thread_bolt(spec='M8x1.25', length=30.0 * mm,
                     thread_length=20.0 * mm, head='hex',
                     runout=True, tip_chamfer=True, name='Bolt')
    return part


def grooved() -> Part:
    part = _part(inch)

    @part.sketch(part.XY_plane, name='disc_sk')
    def disc_sk(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), 1.5 * inch)
        return sk

    part.extrude(disc_sk, depth=0.5 * inch, name='Disc')
    part.oring_groove(
        plane=part.offset_plane(part.XY_plane, offset=0.5 * inch),
        spec='AS568-214', name='FaceGroove')
    return part


def _attrs(part: Part, identifier: str) -> dict:
    return expected_attrs(part.named_face(identifier), part)


def _geometry(attrs: dict) -> dict:
    return {k: v for k, v in attrs.items() if k != 'alongside'}


# ── Prediction: a role is the geometric face it sits on ──────────────────────


class TestARolePredictsTheFaceItSitsOn:
    """The rewrite, pinned without OCC. Same surface, marked alongside."""

    def test_a_tapped_hole_bore_is_its_wall(self):
        part = tapped()
        bore = _attrs(part, 'Tap.bore')
        wall = _attrs(part, 'Tap.wall')
        assert bore['alongside'] is True
        assert 'alongside' not in wall
        assert _geometry(bore) == wall
        assert bore['kind'] == 'cylinder'

    def test_a_port_roles_the_bore_and_the_seal_face(self):
        part = ported()
        assert _geometry(_attrs(part, 'InletPort.bore')) == (
            _attrs(part, 'InletPort.wall'))
        assert _geometry(_attrs(part, 'InletPort_counterbore.counterbore')) == (
            _attrs(part, 'InletPort_counterbore.wall'))
        floor = _attrs(part, 'InletPort_counterbore.counterbore_floor')
        bottom = _attrs(part, 'InletPort_counterbore.bottom')
        assert floor['alongside'] is True
        assert _geometry(floor) == bottom
        assert floor['kind'] == 'plane'

    def test_a_flange_roles_the_raised_face_and_the_holes(self):
        part = flanged('RF')
        top = _attrs(part, 'Flange.raised_face_top')
        assert top['alongside'] is True
        assert _geometry(top) == _attrs(part, 'Flange.lateral_6')
        assert top['kind'] == 'plane'
        assert _geometry(_attrs(part, 'Flange_bore.bore')) == (
            _attrs(part, 'Flange_bore.wall'))
        assert _geometry(_attrs(part, 'Flange_bolt_seed.bolt_hole')) == (
            _attrs(part, 'Flange_bolt_seed.wall'))

    def test_a_patterned_bolt_hole_keeps_the_role(self):
        part = flanged('RF')
        role = ('Flange_bolt_pattern.instance_1.'
                'Flange_bolt_seed.bolt_hole')
        wall = ('Flange_bolt_pattern.instance_1.'
                'Flange_bolt_seed.wall')
        assert _geometry(_attrs(part, role)) == _attrs(part, wall)
        assert _attrs(part, role)['alongside'] is True

    def test_a_hex_bolt_roles_the_head_and_the_shaft(self):
        """The lookup table #474 named: thread is lateral_3, not 1."""
        part = bolted()
        pairs = (
            ('Bolt_head.head_side', 'Bolt_head.lateral_1'),
            ('Bolt_head.head_top', 'Bolt_head.lateral_2'),
            ('Bolt_shaft.shank', 'Bolt_shaft.lateral_1'),
            ('Bolt_shaft.runout', 'Bolt_shaft.lateral_2'),
            ('Bolt_shaft.thread', 'Bolt_shaft.lateral_3'),
            ('Bolt_shaft.tip', 'Bolt_shaft.lateral_4'),
        )
        for role, geometric in pairs:
            predicted = _attrs(part, role)
            assert predicted['alongside'] is True, role
            assert _geometry(predicted) == _attrs(part, geometric), role

    def test_a_groove_floor_is_its_lateral(self):
        part = grooved()
        floor = _attrs(part, 'FaceGroove.groove_floor')
        assert floor['alongside'] is True
        assert _geometry(floor) == _attrs(part, 'FaceGroove.lateral_2')

    def test_an_ordinary_circular_cut_is_still_unknown_as_bore(self):
        """A role follows the helper-stamped key, not the spelling."""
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
        assert _attrs(part, 'Hole.wall')['kind'] == 'cylinder'
        # The identifier is not on the registry; the predictor is
        # asked anyway, the way a drawing would misspell a name.
        from types import SimpleNamespace
        fake = SimpleNamespace(identifier='Hole.bore', created_by='Hole')
        assert expected_attrs(fake, part)['kind'] == 'unknown'


# ── Binding: the four #467 suffixes, and the cheap bolt / groove extras ──────


def _bind_part(part):
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding.match import assign_matches_multi
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from kenforma.export.step import FeatureEvaluator

    solid = FeatureEvaluator(part).evaluate()[1][0]
    occ_faces = []
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        occ_faces.append(topods.Face(walk.Current()))
        walk.Next()
    named = list(part._face_registry.active_faces())
    assignments = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named],
        [(f, occ_face_attrs(f)) for f in occ_faces],
        groups=seam_split_groups(occ_faces),
    )
    return {nf.identifier: faces for nf, faces in assignments.items()}


def _shipped(name: str) -> Part:
    from kenforma.units import execute_kenforma_source
    source = (REPO_ROOT / 'examples' / f'{name}.kenforma').read_text(encoding='utf-8')
    return execute_kenforma_source(source)['part']


@pytest.mark.occ
class TestTheFourSixSevenSuffixesBindOnShippedExamples:
    """Done-when: the #467 suffixes bind on a shipped part.

    ``sae_manifold`` carries ``.bore`` / ``.counterbore`` /
    ``.counterbore_floor``. ``b165_flange`` carries
    ``.raised_face_top`` and ``.bolt_hole``. ``tapped_flange`` is
    another ``.bore``. Each role owns the same OCC face as the
    geometric name it sits on.
    """

    def test_the_manifold_port_roles_bind(self):
        bound = _bind_part(_shipped('sae_manifold'))
        pairs = (
            ('InletPort.bore', 'InletPort.wall'),
            ('InletPort_counterbore.counterbore',
             'InletPort_counterbore.wall'),
            ('InletPort_counterbore.counterbore_floor',
             'InletPort_counterbore.bottom'),
        )
        for role, geometric in pairs:
            assert role in bound, role
            assert geometric in bound, geometric
            assert bound[role] == bound[geometric], role

    def test_the_flange_roles_bind(self):
        bound = _bind_part(_shipped('b165_flange'))
        pairs = (
            ('Flange.raised_face_top', 'Flange.lateral_6'),
            ('Flange_bore.bore', 'Flange_bore.wall'),
            ('Flange_bolt_seed.bolt_hole', 'Flange_bolt_seed.wall'),
            ('Flange_bolt_pattern.instance_1.Flange_bolt_seed.bolt_hole',
             'Flange_bolt_pattern.instance_1.Flange_bolt_seed.wall'),
        )
        for role, geometric in pairs:
            assert role in bound, role
            assert geometric in bound, geometric
            assert bound[role] == bound[geometric], role

    def test_a_tapped_flange_bore_binds(self):
        bound = _bind_part(_shipped('tapped_flange'))
        bores = [k for k in bound if k.endswith('.bore')]
        walls = [k for k in bound if k.endswith('.wall')]
        assert bores
        assert len(bores) == len(walls)
        for bore in bores:
            wall = bore[:-len('bore')] + 'wall'
            assert bound[bore] == bound[wall], bore


@pytest.mark.occ
class TestBoltAndGrooveRolesBindToo:
    """Cheap: same rewrite, same share. The last of the five helpers
    and the o-ring glands that shipped first."""

    def test_the_hex_bolt_roles_bind(self):
        from kenforma.drawing.binding.expected import (
            _decompose_identifier, _role_geometric_suffix,
        )

        part = _shipped('m8_hex_bolt')
        bound = _bind_part(part)
        roles = {
            'head_side', 'head_top', 'shank', 'runout', 'thread', 'tip',
        }
        found = []
        for nf in part._face_registry.active_faces():
            suffix = nf.identifier.rsplit('.', 1)[-1]
            if suffix not in roles:
                continue
            found.append(suffix)
            _chain, src, _suffix = _decompose_identifier(nf.identifier)
            geometric = _role_geometric_suffix(
                part._feature_index[src], suffix, part)
            stem = nf.identifier.rsplit('.', 1)[0]
            geometric_id = stem + '.' + geometric
            alias_id = stem + '.lateral'
            assert nf.identifier in bound, nf.identifier
            # Exclusive assignment still holds for ``.lateral`` vs
            # ``.lateral_N``: the deprecated alias sorts first and
            # keeps the widest segment, so the index can be unbound.
            partner = geometric_id if geometric_id in bound else alias_id
            assert partner in bound, geometric_id
            assert bound[nf.identifier] == bound[partner], nf.identifier
        assert set(found) == roles

    def test_an_oring_endcap_groove_floor_binds(self):
        bound = _bind_part(_shipped('oring_endcap'))
        assert 'FaceGroove.groove_floor' in bound
        assert 'FaceGroove.lateral_2' in bound
        assert bound['FaceGroove.groove_floor'] == bound['FaceGroove.lateral_2']
