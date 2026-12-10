"""
tests/test_side_order_survives_the_profile_spelling.py
======================================================
`side_<i>` means the same face whether the profile is a chain of
`sk.line` calls or one `sk.polyline`.

**The question this answers**, from
`docs/handoffs/seat-kernel-2026-09-09.md` §7 item 2. `examples/bracket.kenforma`
has no fillet because the SDF viewport draws a constrained-line host as
its sketch's *bounding box* and refuses to round that; the two ways out
are for seat 4 to teach the viewport line chains, or to rewrite
`flange_profile` as a polyline. The second *"needs someone to confirm
`side_0..3` keeps its order, since datums B and C point at `side_3` and
`side_0`"* (`drawings/bracket_gdt.kendraw:89-90`). Re-spelling a profile
and silently rotating a GD&T reference frame by 90° is the kind of
change that passes every test and ships a wrong sheet.

**It keeps its order.** Measured on the real bracket profile: all four
of `Boss1.side_0..3` predict to the same point and the same normal under
both spellings, so B and C keep their faces. This file generalises that
to any closed polygon rather than pinning the bracket, because the
property is about the two derivations and not about one part.

**Two derivations, and that is why this can drift.** The names come from
`_resolve_sketch_n_sides`, which counts sides. The *positions* come from
whichever predictor `expected.py` picks, and it picks by profile kind —
`resolve_extrude_side_plane` handles line chains and refuses polylines
outright (`if not lines or polylines: return None`), so a polyline
profile is answered by a different code path entirely. Nothing before
this file asserted the two paths agree about which side is `side_0`.
They do; that is a fact about two independent walks of the same polygon,
and it stays true only for as long as something checks.

**Not asserted here: the geometry hash.** The two spellings hash
differently — `bracket` moves from `abf9381d…` to `a596c686…` — because
`feature_geometry_hash` covers the sketch's entities and the entities
really did change. Whether that is right is a question for whoever
proposes the rewrite (`EXAMPLE_HASHES`' own note says *"a pose is not
geometry"*, and an argument that a re-spelling is not either would be
the same argument); it is recorded in
`docs/bracket-profile-spelling-2026-09-09.md`, not decided here.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.binding import expected_attrs
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

#: The bracket's own flange, in the winding `flange_profile` uses.
RECTANGLE = [(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)]

#: A six-sided profile, so the test is not only about the case where
#: every side is axis-aligned and the count is even.
ELL = [(0.0, 0.0), (6.0, 0.0), (6.0, 1.5), (2.0, 1.5), (2.0, 4.0),
       (0.0, 4.0)]

PROFILES = {'rectangle': RECTANGLE, 'ell': ELL}


def _part(points, *, spelling: str) -> Part:
    """The same closed polygon, extruded, spelled two ways.

    `lines` is the bracket's shape: one `sk.point` per corner, one
    `sk.line` per side, in order. `polyline` is the one call. Nothing
    else differs — same points, same winding, same depth.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='spelling', material=Material.aluminum())

    if spelling == 'lines':
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            pts = [sk.point(x * inch, y * inch) for x, y in points]
            for i, a in enumerate(pts):
                sk.line(a, pts[(i + 1) % len(pts)])
            return sk
    elif spelling == 'polyline':
        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            sk.polyline([(x * inch, y * inch) for x, y in points],
                        name='outline')
            return sk
    else:                                   # pragma: no cover - typo guard
        raise ValueError(spelling)

    part.extrude(profile, depth=0.25 * inch, name='Boss1')
    return part


def _sides(part, n):
    out = []
    for i in range(n):
        attrs = expected_attrs(part.named_face(f'Boss1.side_{i}'), part)
        assert attrs.get('kind') == 'plane', attrs.get('reason')
        out.append((tuple(round(v, 6) for v in attrs['point']),
                    tuple(round(v, 6) for v in attrs['normal'])))
    return out


@pytest.mark.parametrize('shape', sorted(PROFILES))
class TestTheTwoSpellingsAgree:

    def test_the_names_are_the_same(self, shape):
        points = PROFILES[shape]
        lines = sorted(f.identifier for f in
                       _part(points, spelling='lines')
                       ._face_registry.all_faces())
        poly = sorted(f.identifier for f in
                      _part(points, spelling='polyline')
                      ._face_registry.all_faces())
        assert lines == poly
        assert f'Boss1.side_{len(points) - 1}' in lines
        assert f'Boss1.side_{len(points)}' not in lines

    def test_each_side_is_the_same_face(self, shape):
        """The assertion the rewrite waits on.

        Not "the same set of planes" — the same plane *at the same
        index*. A set comparison would pass on a profile whose sides had
        been rotated by one, which is exactly the failure that would
        move datum B onto datum C's face.
        """
        points = PROFILES[shape]
        assert _sides(_part(points, spelling='lines'), len(points)) \
            == _sides(_part(points, spelling='polyline'), len(points))

    def test_the_sides_are_distinct(self, shape):
        """Guards the guard: if the predictor answered with one plane
        for every index, the comparison above would pass and mean
        nothing."""
        sides = _sides(_part(PROFILES[shape], spelling='lines'),
                       len(PROFILES[shape]))
        assert len(set(sides)) == len(sides)


class TestTheBracketsOwnDatumFaces:
    """The bracket-specific half, spelled out because it is what the
    handoff note asked and what a reviewer will want to see.

    `bracket.kenforma` declares A = `Boss1.bottom`, B = `Boss1.side_3`,
    C = `Boss1.side_0`. B is the left-hand face (normal -X) and C the
    front (normal -Y) under both spellings.
    """

    @pytest.mark.parametrize('spelling', ['lines', 'polyline'])
    def test_datum_b_is_the_minus_x_face(self, spelling):
        point, normal = _sides(_part(RECTANGLE, spelling=spelling), 4)[3]
        assert normal == (-1.0, -0.0, -0.0), normal
        assert point[0] == 0.0

    @pytest.mark.parametrize('spelling', ['lines', 'polyline'])
    def test_datum_c_is_the_minus_y_face(self, spelling):
        point, normal = _sides(_part(RECTANGLE, spelling=spelling), 4)[0]
        assert normal == (0.0, -1.0, 0.0), normal
        assert point[1] == 0.0
