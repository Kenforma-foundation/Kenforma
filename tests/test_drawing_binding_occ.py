"""
tests/test_drawing_binding_occ.py
==================================
End-to-end face binding against real OCC geometry.

``tests/test_drawing_binding_expected.py`` and its siblings check what
the predictor *says*; this file checks that what it says lands on the
right ``TopoDS_Face`` of a shipped part. It is the regression net for
the sketch-frame fix and for cylindrical prediction: each test names
faces that could not bind before and asserts they bind now, and to the
face with the right geometry rather than merely to some face.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for face binding')


from kenforma.drawing.binding import (
    assign_matches,
    assign_matches_multi,
    expected_attrs,
)
from kenforma.drawing.binding.occ_attrs import occ_face_attrs, seam_split_groups
from kenforma.export.step import FeatureEvaluator
from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent


def _bind(part_name: str) -> dict:
    """Run the whole binding pipeline on a shipped example.

    Returns ``{identifier: occ_attrs}`` for every NamedFace that bound,
    which is what the assertions below want: not just *whether* a face
    bound but *what geometry* it bound to.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    # Pass the seam groups, because production does: a boolean can leave
    # one surface as several faces and the binder scores it once. A
    # helper that skipped this would be testing a pipeline nothing runs.
    assignments = assign_matches(
        [(nf, expected_attrs(nf, part)) for nf in named], occ_with_attrs,
        groups=seam_split_groups(occ_faces))

    by_id = {id(f): attrs for f, attrs in occ_with_attrs}
    return {nf.identifier: by_id[id(f)] for nf, f in assignments.items()}


def _bind_multi(part_name: str) -> dict:
    """``{identifier: (occ_attrs, ...)}`` — every face each name owns.

    The same pipeline as ``_bind``, read through ``assign_matches_multi``
    so a surface a boolean split shows up as the several faces it is
    rather than as its representative alone.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named], occ_with_attrs,
        groups=seam_split_groups(occ_faces))

    by_id = {id(f): attrs for f, attrs in occ_with_attrs}
    return {nf.identifier: tuple(by_id[id(f)] for f in faces)
            for nf, faces in assignments.items()}


def _bind_multi_faces(part_name: str) -> dict:
    """``{identifier: (occ_face, ...)}`` — the faces themselves.

    ``_bind_multi`` returns each face's *attrs*, which is what the
    geometry assertions want. Counting distinct faces wants the faces,
    so that the count is of OCC objects rather than of dicts that
    happen to be one per face.
    """
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    compound, _ = FeatureEvaluator(part).evaluate()

    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()

    named = list(part._face_registry.active_faces())
    assignments = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named],
        [(f, occ_face_attrs(f)) for f in occ_faces],
        groups=seam_split_groups(occ_faces))
    return {nf.identifier: tuple(faces) for nf, faces in assignments.items()}


def _named_face_count(part_name: str) -> int:
    source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
    part = execute_kenforma_source(source)['part']
    return len(list(part._face_registry.active_faces()))


# ── An extrude of a single circle binds its lateral cylinder ─────────────────

class TestCircleExtrudeLateralBinds:
    """tapped_flange's ``Disc`` is a 60 mm circle extruded 8 mm. Its
    ``.lateral`` used to report ``unknown`` — 'needs curve-sketch
    parsing' — and could never bind."""

    def test_disc_lateral_binds(self):
        assert 'Disc.lateral' in _bind('tapped_flange')

    def test_disc_lateral_binds_to_a_cylinder(self):
        assert _bind('tapped_flange')['Disc.lateral']['kind'] == 'cylinder'

    def test_disc_lateral_binds_at_the_profile_radius(self):
        # OD 60 mm → radius 30 mm.
        attrs = _bind('tapped_flange')['Disc.lateral']
        assert attrs['radius'] == pytest.approx(30.0, rel=1e-6)

    def test_disc_lateral_axis_is_the_extrusion_axis(self):
        attrs = _bind('tapped_flange')['Disc.lateral']
        assert abs(attrs['axis'][2]) == pytest.approx(1.0)

    def test_the_discs_own_caps_bind_too(self):
        bound = _bind('tapped_flange')
        assert {'Disc.top', 'Disc.bottom'} <= set(bound)

    def test_bolt_shank_lateral_binds_to_its_own_radius(self):
        # bolt.kenforma stacks two circular extrudes of different
        # diameters; each .lateral must find its own cylinder.
        bound = _bind('bolt')
        laterals = {k: v['radius'] for k, v in bound.items()
                    if k.endswith('.lateral')}
        assert len(laterals) >= 2
        assert len(set(round(r, 6) for r in laterals.values())) == len(laterals)


# ── An extrude of a polyline binds its side faces ────────────────────────────

class TestPolylineSidesBind:
    """sae_manifold's ``Block`` and transparency_inner's vanes are
    ``sk.polyline`` profiles. The registry named their ``side_N`` faces
    but the predictor had no way to place them."""

    def test_manifold_block_sides_all_bind(self):
        bound = _bind('sae_manifold')
        assert {f'Block.side_{i}' for i in range(4)} <= set(bound)

    def test_manifold_block_sides_bind_to_distinct_faces(self):
        bound = _bind('sae_manifold')
        normals = [tuple(round(c, 6) for c in bound[f'Block.side_{i}']['normal'])
                   for i in range(4)]
        assert len(set(normals)) == 4

    def test_manifold_binds_every_named_face(self):
        assert len(_bind('sae_manifold')) == _named_face_count('sae_manifold')

    def test_patterned_vane_sides_bind(self):
        # transparency_inner patterns a polyline vane four times; every
        # instance's sides must find their own faces.
        bound = _bind('transparency_inner')
        assert any(k.startswith('VanePattern.instance_') and '.side_' in k
                   for k in bound)

    def test_transparency_inner_binds_most_of_its_faces(self):
        # 0 of 25 before the sketch-frame fix.
        bound = _bind('transparency_inner')
        assert len(bound) >= 20, sorted(bound)

    def test_volute_casing_polyline_sides_bind_in_bulk(self):
        # The volute's equation-driven contours account for 146 of the
        # 170 polyline side faces in the example set; 2 bound before.
        bound = _bind('volute_casing')
        assert sum(1 for k in bound if '.side_' in k) >= 100


# ── The sketch frame, end to end ─────────────────────────────────────────────

class TestNonXYSketchesBindToTheRightFace:
    def test_mug_finger_hole_wall_binds(self):
        # A circle on the XZ plane cut along the plane normal. The
        # predictor used to place it as though the sketch were on XY.
        assert 'FingerHole.wall' in _bind('coffee_mug')

    def test_mug_finger_hole_wall_axis_is_world_y(self):
        attrs = _bind('coffee_mug')['FingerHole.wall']
        assert abs(attrs['axis'][1]) == pytest.approx(1.0)

    def test_mug_finger_hole_wall_has_the_profile_radius(self):
        attrs = _bind('coffee_mug')['FingerHole.wall']
        assert attrs['radius'] == pytest.approx(8.255, rel=1e-6)

    def test_mug_handle_top_binds_to_the_handles_far_end(self):
        # The handle is a YZ-plane extrude, so it runs along world +x.
        # This face used to bind to the mug's bottom disc.
        attrs = _bind('coffee_mug')['Handle.top']
        assert abs(attrs['normal'][0]) == pytest.approx(1.0)
        assert attrs['point'][0] == pytest.approx(68.58, rel=1e-3)

    def test_mug_handle_sides_bind(self):
        bound = _bind('coffee_mug')
        assert {f'Handle.side_{i}' for i in range(4)} <= set(bound)


# ── Bindings stay one-to-one ─────────────────────────────────────────────────

AUDIT_PARTS = ['bracket', 'coffee_mug', 'pipe_reducer', 'b165_flange',
               'tapped_flange', 'sae_manifold', 'transparency_inner',
               'b165_rtj_flange']


class TestOneNamePerFace:
    @pytest.mark.parametrize('part_name', AUDIT_PARTS)
    def test_no_occ_face_is_claimed_twice(self, part_name):
        # A face claimed by two names means at least one dimension would
        # anchor to the wrong feature. Role names are the exception:
        # they sit on the same surface as the geometric name they
        # alias, so they are dropped from this uniqueness check.
        source = (REPO_ROOT / 'examples' / f'{part_name}.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        bound = _bind(part_name)
        geometric = {
            k: v for k, v in bound.items()
            if not expected_attrs(part.named_face(k), part).get('alongside')
        }
        keys = [(a['kind'],
                 tuple(round(c, 9) for c in a.get('bbox') or ()),
                 tuple(round(c, 9) for c in a.get('point') or ()))
                for a in geometric.values()]
        assert len(keys) == len(set(keys)), part_name

    def test_flange_bolt_holes_do_not_share_one_face(self):
        # Eight bolt-hole walls, eight distinct cylinders.
        bound = _bind('b165_flange')
        walls = [tuple(round(c, 6) for c in a['point'])
                 for k, a in bound.items() if k.endswith('.wall')]
        assert len(walls) == len(set(walls))
        assert len(walls) >= 8


# ── No part lost ground ──────────────────────────────────────────────────────

#: **Names** bound per part, as measured over the shipped examples.
#: These are floors: a part may bind more than this, never less. Raised
#: as each round of prediction work lands, so a later change that trades
#: one part's bindings for another's fails here instead of hiding inside
#: a flat total.
#:
#: Names, not faces. This comment used to say "distinct OCC faces
#: bound", and it was wrong from the moment a name could own more than
#: one face: ``_bind`` returns one entry per *name*, so the assertion
#: below has always counted names. The two were the same number until
#: the seam rule (PR #54) let a name own every piece of a surface a
#: boolean split, and nobody noticed the comment had stopped being
#: true. ``DISTINCT_FACE_FLOOR`` below is the other metric, and it is
#: the one that matters more — see docs/face-binding-status.md.
BINDING_FLOOR = {
    'bracket':            10,
    'b165_flange':        16,
    'b165_rtj_flange':    19,
    'bolt':                5,
    'coffee_mug':         11,
    'm8_hex_bolt':         7,
    'mount_plate':         8,
    'gearbox_flange':     17,
    'oring_endcap':        6,
    'oring_housing':       6,
    'oring_piston':        9,
    'pipe_reducer':        6,
    'sae_manifold':       10,
    'spur_gear':          30,
    'tapped_flange':       7,
    'transparency_inner': 28,
    'transparency_shell':  5,
    'turbine_vane':       58,
    'turbopump_impeller': 78,
    'nozzle':            130,
    'volute_casing':     158,  # +ScrollBody.bottom same-side share
    # The starfighter showcase (examples/starfighter*.kenforma), measured
    # with this file's own _bind rather than guessed. Its four parts are
    # the first shipped example built around a revolve about an arbitrary
    # axis (the fuselage's astromech socket, turned about Y at one
    # station), so they guard a path nothing else here covers.
    'starfighter_fuselage': 36,
    'starfighter_wing':     16,  # +Boss.bottom (panel-split cap remnants)
    'starfighter_engine':    7,
    'starfighter_cannon':    9,
}
#: Distinct **OCC faces** bound per part — the metric the status doc
#: argues is the one that matters, because two names on one face is not
#: two bindings but at least one dimension anchored to the wrong
#: feature. It differs from ``BINDING_FLOOR`` exactly where a boolean
#: split a surface and one name owns every piece: spur_gear's 24 gap
#: walls are 24 names over 48 faces, so 30 names cover 55 faces.
#:
#: Without this table those extra 25 faces were unprotected — the seam
#: rule could regress to binding one piece per name and every floor
#: above would still pass.
DISTINCT_FACE_FLOOR = {
    'b165_flange':        16,
    'b165_rtj_flange':    19,
    'bolt':                5,
    'bracket':            10,
    'coffee_mug':         11,
    'gearbox_flange':     18,
    'm8_hex_bolt':         7,
    'mount_plate':         8,
    'nozzle':            130,
    'oring_endcap':        6,
    'oring_housing':       6,
    'oring_piston':        9,
    'pipe_reducer':        6,
    'sae_manifold':       10,
    'spur_gear':          55,
    'tapped_flange':       7,
    'transparency_inner': 28,
    'transparency_shell':  5,
    'turbine_vane':       58,
    'turbopump_impeller': 78,
    'volute_casing':     159,
    'starfighter_fuselage': 36,
    'starfighter_wing':     18,  # Boss.bottom ×2 + Boss.top sliver
    'starfighter_engine':    7,
    'starfighter_cannon':    9,
}

#: **turbine_vane 40 -> 58 and turbopump_impeller 45 -> 57** are the
#: elliptical-profile anchor fix: ``_profile_center_mm`` did not read
#: ``_ellipses``, so a vane's prism was anchored at the sketch origin
#: instead of over the vane. Both tables move together because for
#: these two parts a bound name owns exactly one face.
#:
#: **oring_endcap 3 -> 5, oring_housing 2 -> 6 and transparency_shell
#: 1 -> 4** are not that change; those three measured above their name
#: floor already and are simply tightened to what they bind. A floor
#: is an inequality, so slack was never a failure — it was three parts
#: protected at a fraction of what they had.
#:
#: **starfighter_wing 8 -> 16 names / 8 -> 18 faces** is plane-cap
#: remnant grouping: ``Boss.bottom`` binds both proud pieces of the
#: panel-split start cap, and ``Boss.top`` picks up the small
#: above-panel sliver. The name floor was slack (15 already bound);
#: this slice adds the missing name and two extra faces.
#:
#: **b165_rtj_flange 16 -> 19, oring_piston 6 -> 9, transparency_shell
#: 4 -> 5 and turbopump_impeller 57 -> 78** are the segment-placement
#: terms: a revolved profile that revisits a radius or a station makes
#: faces identical on every other term, and ``outer_radius`` /
#: ``axial_center`` are what tell them apart. turbopump_impeller now
#: binds every face its solid has.
#:
#: **volute_casing 151 -> 159 and oring_endcap 5 -> 6** are the same
#: placement terms reaching an *extrude*: its two rings share both radii
#: and differ only in station, and its caps are coplanar rings differing
#: only in how far they reach out. Nothing else in the tree moved.
#:
#: volute_casing is the one floor that has ever come *down*, and only
#: because three of the faces it counted stopped existing. Its
#: ImpellerBore used to reach nothing; it cuts the casing now, and the
#: last three segments of the scroll wall lie inside the bore radius, so
#: the boolean consumes them. TestScrollWallInsideTheBore below pins
#: exactly which three and proves why from the profile itself — a floor
#: that drops silently is the thing this table exists to prevent.


class TestNoRegressionAgainstTheAuditBaseline:
    @pytest.mark.parametrize('part_name,floor', sorted(BINDING_FLOOR.items()))
    def test_part_binds_at_least_its_baseline(self, part_name, floor):
        assert len(_bind(part_name)) >= floor

    @pytest.mark.parametrize('part_name,floor',
                             sorted(DISTINCT_FACE_FLOOR.items()))
    def test_part_covers_at_least_its_baseline_faces(self, part_name, floor):
        covered = {id(f) for faces in _bind_multi_faces(part_name).values()
                   for f in faces}
        assert len(covered) >= floor

    def test_every_part_with_a_name_floor_has_a_face_floor(self):
        """The two tables cover the same parts.

        A part in one and not the other is half-guarded, which is how
        m8_hex_bolt and oring_piston came to be in neither: both build
        and bind, and either could have fallen to zero without the
        table noticing.
        """
        assert set(BINDING_FLOOR) == set(DISTINCT_FACE_FLOOR)

    @pytest.mark.parametrize('part_name', sorted(BINDING_FLOOR))
    def test_a_part_never_covers_fewer_faces_than_names(self, part_name):
        """A name owns at least one face, so faces >= names always.

        Stated because the inequality is what makes two tables safe to
        keep side by side: if it ever inverted, one of them would be
        measuring something other than what its comment says.
        """
        assert DISTINCT_FACE_FLOOR[part_name] >= BINDING_FLOOR[part_name]

    def test_volute_casing_trades_three_scroll_sides_for_the_bore(self):
        """The three names the floor above came down for.

        Left alone this reads as a regression. It is not: the scroll
        polyline's last four points sit at radius 57.0 to 59.3 mm, and
        ImpellerBore removes everything inside 60 mm, so the three side
        faces spanning them are gone from the solid. The registry still
        names them — propagation is pure Python and cannot see an OCC
        boolean — so they are named and unbindable, which is the honest
        state and the reason the count is 150 and not 153.
        """
        import math

        source = (REPO_ROOT / 'examples' / 'volute_casing.kenforma').read_text(encoding='utf-8')
        namespace = execute_kenforma_source(source)
        profile = namespace['scroll_profile']
        r_imp = float(namespace['R_IMP'].to('mm').magnitude)

        def radius(pt):
            return math.hypot(*(float(c.to('mm').magnitude) for c in pt))

        inside = [i for i, pt in enumerate(profile) if radius(pt) < r_imp]
        assert inside == [142, 143, 144, 145]

        bound = _bind('volute_casing')
        for i in (142, 143, 144):
            assert f'ScrollBody.side_{i}' not in bound
        assert 'ScrollBody.side_141' in bound
        assert 'ImpellerBore.wall' in bound

    def test_bracket_still_binds_its_four_hole_walls(self):
        bound = _bind('bracket')
        assert sum(1 for k in bound if k.endswith('Cut1.wall')) == 4

    def test_bracket_through_cut_bottoms_stay_unbound(self):
        # They don't exist as separate OCC faces; binding them would be
        # a false positive, not a win.
        bound = _bind('bracket')
        assert not [k for k in bound if k.endswith('Cut1.bottom')]


# ── Sweeps: a frustum's three faces ──────────────────────────────────────────

class TestSweptFacesBind:
    """pipe_reducer is four sweeps and bound nothing at all: ``_sweep_attrs``
    returned a kind and no geometry, so every candidate scored zero and the
    ambiguity gate rejected all of them."""

    def test_pipe_reducer_binds_every_face_its_solid_has(self):
        # Six OCC faces survive the fusions and the bore; all six are
        # claimed, and the six unbound names are interior faces the
        # booleans consumed.
        assert len(_bind('pipe_reducer')) == 6

    def test_the_constant_radius_stubs_bind_to_cylinders(self):
        bound = _bind('pipe_reducer')
        for name, radius in (('LargeStub.lateral', 30.1625),
                             ('SmallStub.lateral', 24.13)):
            assert bound[name]['kind'] == 'cylinder', name
            assert bound[name]['radius'] == pytest.approx(radius, rel=1e-6)

    def test_the_taper_binds_to_a_cone(self):
        attrs = _bind('pipe_reducer')['TaperBody.lateral']
        assert attrs['kind'] == 'cone'
        assert attrs['apex'][2] == pytest.approx(469.9, rel=1e-6)

    def test_the_bore_binds_to_its_own_cone_not_the_tapers(self):
        # Both cones are coaxial and similar in angle. Apex position is
        # what separates them.
        bound = _bind('pipe_reducer')
        assert bound['FullBore.lateral']['apex'][2] == pytest.approx(
            642.078, rel=1e-6)
        assert bound['TaperBody.lateral']['apex'][2] != \
            pytest.approx(bound['FullBore.lateral']['apex'][2])

    def test_the_two_real_end_caps_bind(self):
        bound = _bind('pipe_reducer')
        assert bound['LargeStub.bottom']['point'][2] == pytest.approx(0.0)
        assert bound['SmallStub.top']['point'][2] == pytest.approx(139.7)

    def test_interior_caps_stay_unbound(self):
        # LargeStub.top and TaperBody.bottom are the same plane inside a
        # fused solid; neither survives as a face, so neither should bind.
        bound = _bind('pipe_reducer')
        for name in ('LargeStub.top', 'TaperBody.bottom',
                     'TaperBody.top', 'SmallStub.bottom'):
            assert name not in bound, name


# ── Revolves: one name over the outer skin ───────────────────────────────────

class TestRevolveLateralsBind:
    """A revolve makes one OCC face per profile segment under a single
    ``.lateral`` name. Predicting only "a curved surface on this axis"
    tied every candidate at zero; predicting the outermost segment picks
    one out."""

    def test_the_mugs_outer_wall_binds_to_its_cone(self):
        attrs = _bind('coffee_mug')['MugBody.lateral']
        assert attrs['kind'] == 'cone'
        assert attrs['apex'][2] == pytest.approx(-609.6, rel=1e-6)

    def test_the_mugs_bore_binds_to_a_different_cone(self):
        # Two coaxial cones a few hundredths of a radian apart in taper.
        bound = _bind('coffee_mug')
        assert bound['MugBore.lateral']['apex'][2] == pytest.approx(
            -547.116, rel=1e-6)
        assert bound['MugBore.lateral']['apex'][2] != \
            pytest.approx(bound['MugBody.lateral']['apex'][2])

    def test_the_flange_binds_its_outer_rim(self):
        # The profile reaches 114.3 mm twice: the disc face running out
        # to the rim, and the rim itself. The rim is the outer skin.
        attrs = _bind('b165_flange')['Flange.lateral']
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(114.3, rel=1e-6)

    def test_the_rtj_flanges_two_revolves_bind_to_different_faces(self):
        bound = _bind('b165_rtj_flange')
        laterals = [k for k in bound if k.endswith('.lateral')]
        assert len(laterals) >= 2
        radii = [bound[k].get('radius') for k in laterals]
        assert len(set(radii)) == len(radii)


class TestPartialRevolveCapsBind:
    """A 90° revolve already builds two meridian faces. They used to
    stay unnamed (propagator read ``angle_rad_si``) or, when named,
    predicted as axis-only planes that score 0.0 against every plane.
    """

    def _wedge(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='wedge_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.steel())

        @part.sketch(part.XZ_plane, name='meridian')
        def meridian(sk):
            sk.polyline([
                (0.5 * inch, 0 * inch),
                (1.0 * inch, 0 * inch),
                (1.0 * inch, 1 * inch),
                (0.5 * inch, 1 * inch),
            ], name='ring')
            return sk

        part.revolve(meridian, axis=part.axis.Z, angle=90 * degree,
                     name='Wedge')
        return part

    def test_caps_bind_as_distinct_meridian_planes(self):
        bound = _bind_part(self._wedge())
        assert bound['Wedge.start_cap']['kind'] == 'plane'
        assert bound['Wedge.end_cap']['kind'] == 'plane'
        start_n = bound['Wedge.start_cap']['normal']
        end_n = bound['Wedge.end_cap']['normal']
        # XZ sketch: start is ±Y; end is that normal spun +90° about +Z.
        assert abs(start_n[1]) == pytest.approx(1.0, abs=0.05)
        assert abs(end_n[0]) == pytest.approx(1.0, abs=0.05)
        assert bound['Wedge.start_cap']['point'] != bound['Wedge.end_cap']['point']

    def test_laterals_still_bind(self):
        bound = _bind_part(self._wedge())
        assert bound['Wedge.lateral']['kind'] == 'cylinder'
        assert bound['Wedge.lateral']['radius'] == pytest.approx(25.4, abs=0.05)
        assert bound['Wedge.start_cap']['kind'] != 'cylinder'
        assert bound['Wedge.end_cap']['kind'] != 'cylinder'


# ── Annular profiles ─────────────────────────────────────────────────────────

class TestAnnularLateralsBind:
    """An annulus extrudes to two cylinders. Until the kernel split the
    name, one ``.lateral`` stood for both and neither could bind."""

    def test_the_gearbox_flanges_outer_ring_binds(self):
        attrs = _bind('gearbox_flange')['FlangeBody.lateral_outer']
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(101.6, rel=1e-6)

    def test_the_turbine_disks_outer_ring_binds(self):
        attrs = _bind('turbine_vane')['Disk.lateral_outer']
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(114.3, rel=1e-6)

    def test_the_outer_ring_is_not_confused_with_a_bolt_hole(self):
        # gearbox_flange's bolt cuts are cylinders too, on the same axis.
        bound = _bind('gearbox_flange')
        assert bound['FlangeBody.lateral_outer']['radius'] > 100.0

    @pytest.mark.parametrize('part_name,feature,radius', [
        ('gearbox_flange', 'FlangeBody', 38.1),
        ('turbine_vane',   'Disk',       50.8),
    ])
    def test_inner_rings_bind_to_the_bore(self, part_name, feature, radius):
        # These asserted the opposite until the evaluator learned to
        # build an annulus as a ring: it used to take the first circle
        # only, so the bore the registry named was not in the B-rep.
        attrs = _bind(part_name)[f'{feature}.lateral_inner']
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(radius, rel=1e-6)

    @pytest.mark.parametrize('part_name,feature', [
        ('gearbox_flange', 'FlangeBody'),
        ('turbine_vane',   'Disk'),
    ])
    def test_a_rings_two_walls_are_different_faces(self, part_name, feature):
        bound = _bind(part_name)
        outer = bound[f'{feature}.lateral_outer']
        inner = bound[f'{feature}.lateral_inner']
        assert outer['radius'] > inner['radius']
        assert outer['bbox'] != inner['bbox']


# ── Polygonal cut walls ──────────────────────────────────────────────────────

class TestPolygonalCutPredictions:
    """gearbox_flange's keyway is a four-line cut profile. Its walls used
    to report an unknown suffix; they are predicted now, though the
    evaluator doesn't build them either."""

    def test_the_keyway_walls_are_predicted_not_unknown(self):
        from kenforma.drawing.binding import expected_attrs

        source = (REPO_ROOT / 'examples' / 'gearbox_flange.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        by_id = {f.identifier: f for f in part._face_registry.active_faces()}
        for i in range(4):
            attrs = expected_attrs(by_id[f'KeyCut.wall_{i}'], part)
            assert attrs['kind'] == 'plane', i

    def test_the_keyway_floor_is_a_through_cut(self):
        from kenforma.drawing.binding import expected_attrs

        source = (REPO_ROOT / 'examples' / 'gearbox_flange.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        face = next(f for f in part._face_registry.active_faces()
                    if f.identifier == 'KeyCut.bottom')
        # The keyway is cut the full thickness of the flange, so its
        # floor merges into the underside rather than existing.
        assert expected_attrs(face, part)['kind'] == 'nonexistent'


# ── Indexed revolve laterals, end to end ─────────────────────────────────────

class TestIndexedRevolveLateralsBind:
    """A revolve names one lateral per face-producing profile segment.
    Before the binder could predict those, `nozzle` bound 1 of its 130
    faces — it named 1 too."""

    def test_the_nozzle_binds_every_face_of_its_contour(self):
        # 130 OCC faces, every one claimed: 129 indexed segments plus the
        # deprecated '.lateral', which takes the widest one so its own
        # index goes unbound. Exclusive assignment is what keeps that a
        # trade rather than a double-claim.
        bound = _bind('nozzle')
        assert len(bound) == 130
        assert len([k for k in bound if '.lateral_' in k]) == 129
        assert 'NozzleBody.lateral' in bound

    def test_each_nozzle_segment_binds_to_a_distinct_face(self):
        bound = _bind('nozzle')
        keys = [(v['kind'],
                 tuple(round(c, 9) for c in v.get('bbox') or ()))
                for k, v in bound.items() if '.lateral_' in k]
        assert len(set(keys)) == len(keys)

    def test_the_impellers_hub_segments_bind(self):
        bound = _bind('turbopump_impeller')
        assert len([k for k in bound if '.lateral_' in k]) >= 38

    def test_the_flanges_segments_bind_to_their_own_radii(self):
        # b165_flange's revolve sweeps the rim at r = 114.3, the hub at
        # 67.437, the raised-face OD at 78.613, and four annuli. The
        # 58.039 bore is a cut, not part of this profile.
        # re-pinned for #3908: slip-on bore B per B16.5
        bound = _bind('b165_flange')
        laterals = {k: v for k, v in bound.items() if 'lateral' in k}
        radii = sorted(round(v['radius'], 3) for v in laterals.values()
                       if v['kind'] == 'cylinder')
        assert radii == [67.437, 78.613, 114.3]
        assert sum(1 for v in laterals.values() if v['kind'] == 'plane') == 4

    def test_the_mugs_wall_and_bore_are_indexed_separately(self):
        bound = _bind('coffee_mug')
        body = [k for k in bound if k.startswith('MugBody.lateral_')]
        bore = [k for k in bound if k.startswith('MugBore.lateral_')]
        assert body and bore
        assert not set(body) & set(bore)

    def test_the_deprecated_alias_still_binds_alongside_its_index(self):
        # '.lateral' names the widest segment, which also has an index.
        # Assignment is exclusive, so exactly one of the pair keeps the
        # face and the other stays unbound — never both, never neither.
        bound = _bind('b165_flange')
        widest = [k for k in bound
                  if k == 'Flange.lateral'
                  or (k.startswith('Flange.lateral_')
                      and bound[k].get('radius') == pytest.approx(114.3,
                                                                  rel=1e-6))]
        assert len(widest) == 1, widest


def _bind_part(part) -> dict:
    """Same pipeline as ``_bind``, for an in-memory part."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    compound, _ = FeatureEvaluator(part).evaluate()
    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches(
        [(nf, expected_attrs(nf, part)) for nf in named], occ_with_attrs,
        groups=seam_split_groups(occ_faces))
    by_id = {id(f): attrs for f, attrs in occ_with_attrs}
    return {nf.identifier: by_id[id(f)] for nf, f in assignments.items()}


def _bind_part_multi(part) -> dict:
    """``{identifier: (occ_attrs, ...)}`` for an in-memory part."""
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    compound, _ = FeatureEvaluator(part).evaluate()
    occ_faces = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        occ_faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    occ_with_attrs = [(f, occ_face_attrs(f)) for f in occ_faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches_multi(
        [(nf, expected_attrs(nf, part)) for nf in named], occ_with_attrs,
        groups=seam_split_groups(occ_faces))
    by_id = {id(f): attrs for f, attrs in occ_with_attrs}
    return {nf.identifier: tuple(by_id[id(f)] for f in faces)
            for nf, faces in assignments.items()}


class TestLoftFacesBind:
    """Loft names used to predict nothing. Caps and coaxial laterals bind."""

    def test_eccentric_reducer_binds_its_caps(self):
        bound = _bind('eccentric_reducer')
        assert bound['Reducer.start']['kind'] == 'plane'
        assert bound['Reducer.end']['kind'] == 'plane'
        assert 'Reducer.lateral' not in bound

    def test_eccentric_caps_sit_on_the_section_stations(self):
        bound = _bind('eccentric_reducer')
        start = bound['Reducer.start']
        end = bound['Reducer.end']
        assert abs(start['point'][2]) < 1e-3 or abs(
            start['normal'][2]) == pytest.approx(1.0, abs=1e-6)
        # Distinct planes: 2 in apart.
        n = end.get('normal') or (0.0, 0.0, 1.0)
        d = tuple(a - b for a, b in zip(end['point'], start['point']))
        assert abs(sum(c * ni for c, ni in zip(d, n))) == pytest.approx(
            50.8, abs=0.05)

    def test_concentric_circle_loft_binds_its_cone(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='concentric_loft_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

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
        bound = _bind_part(part)
        assert bound['Reducer.start']['kind'] == 'plane'
        assert bound['Reducer.end']['kind'] == 'plane'
        assert bound['Reducer.lateral']['kind'] == 'cone'
        assert abs(bound['Reducer.lateral']['half_angle']) == pytest.approx(
            math.atan(0.25), abs=1e-4)

    def test_polygon_loft_binds_its_sides(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='polygon_loft_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='inlet')
        def inlet(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        top = part.offset_plane(part.XY_plane, offset=1 * inch)

        @part.sketch(top, name='outlet')
        def outlet(sk):
            sk.polyline([(0.25 * inch, 0.25 * inch),
                         (1.75 * inch, 0.25 * inch),
                         (1.75 * inch, 1.75 * inch),
                         (0.25 * inch, 1.75 * inch)])
            return sk

        part.loft(inlet, outlet, name='Duct')
        bound = _bind_part(part)
        assert bound['Duct.start']['kind'] == 'plane'
        assert bound['Duct.end']['kind'] == 'plane'
        for i in range(4):
            assert bound[f'Duct.side_{i}']['kind'] == 'plane'


class TestSpineSweepFacesBind:
    """Spine-sweep names used to predict nothing (missing ``length_si``)."""

    def test_elbow_binds_its_caps_and_torus(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='elbow_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            o = sk.point(0 * inch, 0 * inch, name='C')
            sk.arc(o, radius=1 * inch, start_angle=0 * degree,
                   sweep_angle=90 * degree, name='spine')
            return sk

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            o = sk.point(1 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Elbow')
        bound = _bind_part(part)
        assert bound['Elbow.bottom']['kind'] == 'plane'
        assert bound['Elbow.top']['kind'] == 'plane'
        assert bound['Elbow.lateral']['kind'] == 'torus'
        assert bound['Elbow.lateral']['major_radius'] == pytest.approx(
            25.4, abs=0.05)
        assert bound['Elbow.lateral']['minor_radius'] == pytest.approx(
            6.35, abs=0.05)

    def test_line_spine_binds_its_cylinder(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='line_spine_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XZ_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(0 * inch, 2 * inch, name='b')
            sk.line(a, b, name='spine')
            return sk

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Tube')
        bound = _bind_part(part)
        assert bound['Tube.bottom']['kind'] == 'plane'
        assert bound['Tube.top']['kind'] == 'plane'
        assert bound['Tube.lateral']['kind'] == 'cylinder'
        assert bound['Tube.lateral']['radius'] == pytest.approx(6.35, abs=0.05)

    def test_tapered_arc_binds_caps_and_canal(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='tapered_elbow_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            o = sk.point(0 * inch, 0 * inch, name='C')
            sk.arc(o, radius=1 * inch, start_angle=0 * degree,
                   sweep_angle=90 * degree, name='spine')
            return sk

        @part.sketch(part.XZ_plane, name='start')
        def start(sk):
            o = sk.point(1 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='end')
        def end(sk):
            o = sk.point(1 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.125 * inch, name='pipe')
            return sk

        part.sweep(start, end, spine=path, name='Taper')
        bound = _bind_part(part)
        assert bound['Taper.bottom']['kind'] == 'plane'
        assert bound['Taper.top']['kind'] == 'plane'
        # MakePipeShell leaves the taper as a BSpline (``other``,
        # Wave 162 ``bspline_surface``, or Wave 163 ``canal``),
        # not a torus. The canal prediction must land on that
        # face and must not invent a torus.
        assert bound['Taper.lateral']['kind'] in (
            'other', 'canal', 'bspline_surface', 'pipe')
        assert bound['Taper.lateral']['kind'] != 'torus'
        assert bound['Taper.lateral']['kind'] != 'plane'

    def test_line_chain_binds_caps_and_laterals(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='chain_spine_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(1 * inch, 0 * inch, name='b')
            c = sk.point(1 * inch, 1 * inch, name='c')
            sk.line(a, b, name='s0')
            sk.line(b, c, name='s1')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Bend')
        bound = _bind_part(part)
        assert bound['Bend.bottom']['kind'] == 'plane'
        assert bound['Bend.top']['kind'] == 'plane'
        assert bound['Bend.bottom']['point'][0] == pytest.approx(0.0, abs=0.05)
        assert bound['Bend.top']['point'][0] == pytest.approx(25.4, abs=0.05)
        assert bound['Bend.top']['point'][1] == pytest.approx(25.4, abs=0.05)
        assert bound['Bend.lateral']['kind'] == 'cylinder'
        assert bound['Bend.lateral']['radius'] == pytest.approx(6.35, abs=0.05)

    def test_line_chain_lateral_owns_both_cylinders(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='chain_spine_multi_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(1 * inch, 0 * inch, name='b')
            c = sk.point(1 * inch, 1 * inch, name='c')
            sk.line(a, b, name='s0')
            sk.line(b, c, name='s1')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Bend')
        bound = _bind_part_multi(part)
        laterals = bound['Bend.lateral']
        assert len(laterals) == 2
        assert all(face['kind'] == 'cylinder' for face in laterals)
        assert all(face['radius'] == pytest.approx(6.35, abs=0.05)
                   for face in laterals)
        axes = {tuple(round(abs(c), 3) for c in face['axis'])
                for face in laterals}
        assert (1.0, 0.0, 0.0) in axes
        assert (0.0, 1.0, 0.0) in axes
        assert bound['Bend.bottom'][0]['kind'] == 'plane'
        assert bound['Bend.top'][0]['kind'] == 'plane'

    def test_tapered_line_chain_binds_caps_and_laterals(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='tapered_chain_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(1 * inch, 0 * inch, name='b')
            c = sk.point(1 * inch, 1 * inch, name='c')
            sk.line(a, b, name='s0')
            sk.line(b, c, name='s1')
            return sk

        @part.sketch(part.YZ_plane, name='start')
        def start(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='end')
        def end(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.125 * inch, name='pipe')
            return sk

        part.sweep(start, end, spine=path, name='TaperBend')
        bound = _bind_part(part)
        assert bound['TaperBend.bottom']['kind'] == 'plane'
        assert bound['TaperBend.top']['kind'] == 'plane'
        assert bound['TaperBend.lateral']['kind'] == 'cone'
        assert abs(bound['TaperBend.lateral']['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=0.02)

    def test_tapered_line_chain_lateral_owns_both_cones(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='tapered_chain_multi_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            a = sk.point(0 * inch, 0 * inch, name='a')
            b = sk.point(1 * inch, 0 * inch, name='b')
            c = sk.point(1 * inch, 1 * inch, name='c')
            sk.line(a, b, name='s0')
            sk.line(b, c, name='s1')
            return sk

        @part.sketch(part.YZ_plane, name='start')
        def start(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='end')
        def end(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.125 * inch, name='pipe')
            return sk

        part.sweep(start, end, spine=path, name='TaperBend')
        bound = _bind_part_multi(part)
        laterals = bound['TaperBend.lateral']
        assert len(laterals) == 2
        assert all(face['kind'] == 'cone' for face in laterals)
        axes = {tuple(round(abs(c), 3) for c in face['axis'])
                for face in laterals}
        assert (1.0, 0.0, 0.0) in axes
        assert (0.0, 1.0, 0.0) in axes
        assert bound['TaperBend.bottom'][0]['kind'] == 'plane'
        assert bound['TaperBend.top'][0]['kind'] == 'plane'

    def test_polyline_chain_binds_caps_and_laterals(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='polyline_spine_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([(0 * inch, 0 * inch),
                         (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch)], name='spine')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Bend')
        bound = _bind_part(part)
        assert bound['Bend.bottom']['kind'] == 'plane'
        assert bound['Bend.top']['kind'] == 'plane'
        assert bound['Bend.bottom']['point'][0] == pytest.approx(0.0, abs=0.05)
        assert bound['Bend.top']['point'][0] == pytest.approx(25.4, abs=0.05)
        assert bound['Bend.top']['point'][1] == pytest.approx(25.4, abs=0.05)
        assert bound['Bend.lateral']['kind'] == 'cylinder'
        assert bound['Bend.lateral']['radius'] == pytest.approx(6.35, abs=0.05)

    def test_polyline_chain_lateral_owns_both_cylinders(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='polyline_spine_multi_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([(0 * inch, 0 * inch),
                         (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch)], name='spine')
            return sk

        @part.sketch(part.YZ_plane, name='profile')
        def profile(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        part.sweep(profile, spine=path, name='Bend')
        bound = _bind_part_multi(part)
        laterals = bound['Bend.lateral']
        assert len(laterals) == 2
        assert all(face['kind'] == 'cylinder' for face in laterals)
        assert all(face['radius'] == pytest.approx(6.35, abs=0.05)
                   for face in laterals)
        axes = {tuple(round(abs(c), 3) for c in face['axis'])
                for face in laterals}
        assert (1.0, 0.0, 0.0) in axes
        assert (0.0, 1.0, 0.0) in axes
        assert bound['Bend.bottom'][0]['kind'] == 'plane'
        assert bound['Bend.top'][0]['kind'] == 'plane'

    def test_tapered_polyline_binds_caps_and_laterals(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='tapered_polyline_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([(0 * inch, 0 * inch),
                         (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch)], name='spine')
            return sk

        @part.sketch(part.YZ_plane, name='start')
        def start(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='end')
        def end(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.125 * inch, name='pipe')
            return sk

        part.sweep(start, end, spine=path, name='TaperBend')
        bound = _bind_part(part)
        assert bound['TaperBend.bottom']['kind'] == 'plane'
        assert bound['TaperBend.top']['kind'] == 'plane'
        assert bound['TaperBend.lateral']['kind'] == 'cone'
        assert abs(bound['TaperBend.lateral']['half_angle']) == pytest.approx(
            math.atan(0.0625), abs=0.02)

    def test_tapered_polyline_lateral_owns_both_cones(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, inch

        part = Part(name='tapered_polyline_multi_occ',
                    units=UnitSystem(length=inch, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            sk.polyline([(0 * inch, 0 * inch),
                         (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch)], name='spine')
            return sk

        @part.sketch(part.YZ_plane, name='start')
        def start(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.25 * inch, name='pipe')
            return sk

        @part.sketch(part.YZ_plane, name='end')
        def end(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, radius=0.125 * inch, name='pipe')
            return sk

        part.sweep(start, end, spine=path, name='TaperBend')
        bound = _bind_part_multi(part)
        laterals = bound['TaperBend.lateral']
        assert len(laterals) == 2
        assert all(face['kind'] == 'cone' for face in laterals)
        axes = {tuple(round(abs(c), 3) for c in face['axis'])
                for face in laterals}
        assert (1.0, 0.0, 0.0) in axes
        assert (0.0, 1.0, 0.0) in axes
        assert bound['TaperBend.bottom'][0]['kind'] == 'plane'
        assert bound['TaperBend.top'][0]['kind'] == 'plane'


# ── Part.hole countersink .wall ──────────────────────────────────────────────


class TestCountersinkWallBinds:
    """``Part.hole(kind='countersink')`` already writes #656 cone
    stamps and STEP already builds ``MakeCone``. The predictor used
    to emit a cylinder from the large-end circle — score ``inf``
    against that cone, or outbid the bore. Laptop HW is the bind
    proof; this class skips without pythonocc.
    """

    def _plate(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='csk_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 30 * mm, name='c')
            return sk

        part.extrude(disc, depth=10 * mm, name='Slab')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)
        part.hole(plane=top, center=(0 * mm, 0 * mm),
                  kind='countersink', size='M8', through=True)
        return part

    def _sink_name(self, part):
        return next(f.name for f in part._features
                    if f.params.get('hole_role') == 'countersink')

    def _bore_name(self, part):
        return next(f.name for f in part._features
                    if f.params.get('hole_role') == 'bore')

    def test_sink_wall_binds_as_the_cone(self):
        part = self._plate()
        bound = _bind_part(part)
        wall = bound[f'{self._sink_name(part)}.wall']
        assert wall['kind'] == 'cone'
        assert abs(wall['half_angle']) == pytest.approx(math.pi / 4.0,
                                                        abs=1e-6)
        assert wall['apex'][2] == pytest.approx(2.0, abs=0.05)

    def test_bore_sibling_stays_a_cylinder(self):
        part = self._plate()
        bound = _bind_part(part)
        bore = bound[f'{self._bore_name(part)}.wall']
        assert bore['kind'] == 'cylinder'
        assert bore['radius'] == pytest.approx(4.5, abs=0.05)

    def test_sink_wall_is_not_a_plane_or_cylinder(self):
        part = self._plate()
        bound = _bind_part(part)
        wall = bound[f'{self._sink_name(part)}.wall']
        assert wall['kind'] == 'cone'
        assert wall['kind'] != 'plane'
        assert wall['kind'] != 'cylinder'


# ── Part.draft host faces ─────────────────────────────────────────────────────


class TestDraftedHostFacesBind:
    """``Part.draft`` already writes angle / direction / faces /
    neutral. The predictor used to emit the un-drafted plane or
    cylinder — cylinder vs the OCC cone is ``inf``. During
    ``_draft`` the solid is still the cylinder; ``_building_feature``
    keeps that lookup from predicting the cone too soon. Laptop
    HW is the bind proof; this class skips without pythonocc.
    """

    def _cylinder(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='draft_cyl_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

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

    def _box(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='draft_box_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        part.draft(
            [f'Boss.side_{i}' for i in range(4)],
            5 * degree, direction='+Z',
            neutral='Boss.bottom', name='Taper',
        )
        return part

    def test_drafted_lateral_binds_as_the_cone(self):
        part = self._cylinder()
        bound = _bind_part(part)
        wall = bound['Boss.lateral']
        angle = math.radians(5.0)
        assert wall['kind'] == 'cone'
        assert abs(wall['half_angle']) == pytest.approx(angle, abs=1e-6)
        assert wall['apex'][2] == pytest.approx(
            10.0 / math.tan(angle), abs=0.05)

    def test_drafted_lateral_is_not_a_plane_or_cylinder(self):
        part = self._cylinder()
        bound = _bind_part(part)
        wall = bound['Boss.lateral']
        assert wall['kind'] == 'cone'
        assert wall['kind'] != 'plane'
        assert wall['kind'] != 'cylinder'

    def test_undrafted_caps_still_bind(self):
        part = self._cylinder()
        bound = _bind_part(part)
        assert bound['Boss.top']['kind'] == 'plane'
        assert bound['Boss.bottom']['kind'] == 'plane'

    def test_drafted_side_binds_as_a_plane(self):
        part = self._box()
        bound = _bind_part(part)
        for i in range(4):
            side = bound[f'Boss.side_{i}']
            assert side['kind'] == 'plane'
            # 5° off the original wall normal (shrinks the free end).
            horiz = math.hypot(side['normal'][0], side['normal'][1])
            assert horiz == pytest.approx(
                math.cos(math.radians(5.0)), abs=1e-3)


# ── hole-rim fillet torus ─────────────────────────────────────────────────────


class TestHoleRimFilletBinds:
    """The propagator already names ``<cap>.<hole>.rim.fillet``.
    ``Part.fillet`` already writes ``radius_si`` / ``selector``.
    The predictor used to return unknown — no torus to score.
    Laptop HW is the bind proof; this class skips without pythonocc.
    """

    def _plate(self, *, two_holes=False):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='rim_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                         (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(20 * mm, 0 * mm), radius=5 * mm)
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, direction='-Z', name='Hole')
        if two_holes:
            @part.sketch(top, name='hole2_sk')
            def hole2_sk(sk):
                sk.circle(sk.point(-20 * mm, 0 * mm), radius=5 * mm)
                return sk

            part.cut_extrude(hole2_sk, depth=10 * mm,
                             direction='-Z', name='Hole2')
        part.fillet(part.named_face('Plate.top'), radius=2 * mm, name='EB')
        return part

    def test_rim_binds_as_the_torus(self):
        part = self._plate()
        bound = _bind_part(part)
        rim = bound['Plate.top.Hole.rim.fillet']
        assert rim['kind'] == 'torus'
        assert rim['major_radius'] == pytest.approx(7.0, abs=0.05)
        assert rim['minor_radius'] == pytest.approx(2.0, abs=0.05)
        assert rim['center'][0] == pytest.approx(20.0, abs=0.05)
        assert rim['center'][1] == pytest.approx(0.0, abs=0.05)
        assert rim['center'][2] == pytest.approx(8.0, abs=0.05)

    def test_rim_is_not_a_plane_or_cylinder(self):
        part = self._plate()
        bound = _bind_part(part)
        rim = bound['Plate.top.Hole.rim.fillet']
        assert rim['kind'] == 'torus'
        assert rim['kind'] != 'plane'
        assert rim['kind'] != 'cylinder'

    def test_two_rims_bind_to_distinct_centres(self):
        part = self._plate(two_holes=True)
        bound = _bind_part(part)
        a = bound['Plate.top.Hole.rim.fillet']
        b = bound['Plate.top.Hole2.rim.fillet']
        assert a['kind'] == 'torus' and b['kind'] == 'torus'
        assert a['center'][0] == pytest.approx(20.0, abs=0.05)
        assert b['center'][0] == pytest.approx(-20.0, abs=0.05)
        assert id(a) != id(b) or a['center'] != b['center']


class TestHoleRimChamferBinds:
    """The propagator already names ``<cap>.<hole>.rim.chamfer``.
    ``Part.chamfer`` already writes ``distance_si`` / ``selector``.
    The predictor used to return unknown — no cone to score.
    Laptop HW is the bind proof; this class skips without pythonocc.
    """

    def _plate(self, *, two_holes=False):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='rim_chamfer_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(-40 * mm, -40 * mm), (40 * mm, -40 * mm),
                         (40 * mm, 40 * mm), (-40 * mm, 40 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=10 * mm)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(20 * mm, 0 * mm), radius=5 * mm)
            return sk

        part.cut_extrude(hole_sk, depth=10 * mm, direction='-Z', name='Hole')
        if two_holes:
            @part.sketch(top, name='hole2_sk')
            def hole2_sk(sk):
                sk.circle(sk.point(-20 * mm, 0 * mm), radius=5 * mm)
                return sk

            part.cut_extrude(hole2_sk, depth=10 * mm,
                             direction='-Z', name='Hole2')
        part.chamfer(part.named_face('Plate.top'), distance=2 * mm, name='EB')
        return part

    def test_rim_binds_as_the_cone(self):
        part = self._plate()
        bound = _bind_part(part)
        rim = bound['Plate.top.Hole.rim.chamfer']
        assert rim['kind'] == 'cone'
        assert abs(rim['half_angle']) == pytest.approx(math.pi / 4, abs=0.02)
        assert rim['apex'][0] == pytest.approx(20.0, abs=0.05)
        assert rim['apex'][1] == pytest.approx(0.0, abs=0.05)
        assert rim['apex'][2] == pytest.approx(3.0, abs=0.05)

    def test_rim_is_not_a_plane_cylinder_or_torus(self):
        part = self._plate()
        bound = _bind_part(part)
        rim = bound['Plate.top.Hole.rim.chamfer']
        assert rim['kind'] == 'cone'
        assert rim['kind'] != 'plane'
        assert rim['kind'] != 'cylinder'
        assert rim['kind'] != 'torus'

    def test_two_rims_bind_to_distinct_apexes(self):
        part = self._plate(two_holes=True)
        bound = _bind_part(part)
        a = bound['Plate.top.Hole.rim.chamfer']
        b = bound['Plate.top.Hole2.rim.chamfer']
        assert a['kind'] == 'cone' and b['kind'] == 'cone'
        assert a['apex'][0] == pytest.approx(20.0, abs=0.05)
        assert b['apex'][0] == pytest.approx(-20.0, abs=0.05)
        assert id(a) != id(b) or a['apex'] != b['apex']


class TestShellInnerBinds:
    """The propagator already names ``Skin.inner`` / ``Skin.outer``.
    ``Part.shell`` already writes ``thickness_si`` / ``openings``.
    The predictor used to return unknown — no offset to score.
    Laptop HW is the bind proof; this class skips without pythonocc.
    """

    def _pipe(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='shell_pipe_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='disc')
        def disc(sk):
            o = sk.point(0 * mm, 0 * mm, name='o')
            sk.circle(o, 10 * mm, name='c')
            return sk

        part.extrude(disc, depth=20 * mm, name='Boss')
        part.shell(2 * mm, openings=['Boss.top', 'Boss.bottom'], name='Skin')
        return part

    def _tray(self):
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(name='shell_tray_occ',
                    units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        part.extrude(outline, depth=10 * mm, name='Boss')
        part.shell(2 * mm, openings='Boss.top', name='Skin')
        return part

    def test_pipe_inner_binds_as_the_smaller_cylinder(self):
        bound = _bind_part(self._pipe())
        inner = bound['Skin.inner']
        assert inner['kind'] == 'cylinder'
        assert inner['radius'] == pytest.approx(8.0, abs=0.05)
        assert abs(inner['axis'][2]) == pytest.approx(1.0, abs=1e-6)

    def test_pipe_inner_is_not_the_host_lateral(self):
        bound = _bind_part(self._pipe())
        inner = bound['Skin.inner']
        host = bound['Boss.lateral']
        assert inner['kind'] == 'cylinder'
        assert host['kind'] == 'cylinder'
        assert inner['radius'] == pytest.approx(8.0, abs=0.05)
        assert host['radius'] == pytest.approx(10.0, abs=0.05)

    def test_pipe_outer_shares_the_host_lateral(self):
        bound = _bind_part(self._pipe())
        assert bound['Skin.outer']['kind'] == 'cylinder'
        assert bound['Skin.outer']['radius'] == pytest.approx(10.0, abs=0.05)
        assert bound['Boss.lateral']['radius'] == pytest.approx(10.0, abs=0.05)

    def test_tray_inner_owns_the_five_cavity_planes(self):
        multi = _bind_part_multi(self._tray())
        inners = multi['Skin.inner']
        assert len(inners) == 5
        assert all(face['kind'] == 'plane' for face in inners)
        floors = [face for face in inners if abs(face['normal'][2]) > 0.9]
        assert len(floors) == 1
        # Inward offset of the z=0 cap is the cavity floor at z=2.
        z = floors[0]['point'][2]
        assert z == pytest.approx(2.0, abs=0.15)

    def test_tray_host_names_still_bind(self):
        bound = _bind_part(self._tray())
        assert bound['Boss.bottom']['kind'] == 'plane'
        assert bound['Boss.bottom']['point'][2] == pytest.approx(0.0, abs=0.15)
        for i in range(4):
            assert bound[f'Boss.side_{i}']['kind'] == 'plane'

    def test_shipped_open_box_binds_skin_inner(self):
        multi = _bind_multi('open_box')
        inners = multi['Skin.inner']
        assert len(inners) >= 5
        assert all(face['kind'] == 'plane' for face in inners)
