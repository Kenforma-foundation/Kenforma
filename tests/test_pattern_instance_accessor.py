"""
tests/test_pattern_instance_accessor.py
=======================================
``part.pattern('P').instance(2).face('wall')`` — D1 Commit 5, the one
promise in that design a user would notice missing.

The identifiers have resolved as strings since D1 shipped, so this is an
addressing layer, not a new lookup path. That shapes what is worth
asserting: not *"the face can be found"* — it always could — but the
three things the string spelling gets wrong.

**One: instance 0 is spelled differently from every other instance.**
It keeps the patterned feature's own identifiers (``Hole.wall``) while
1..N-1 are namespaced (``Grid.instance_1.Hole.wall``). A loop building
the string by hand needs a special case, and the failure mode when it is
missing is not an exception — ``Grid.instance_0.Hole.wall`` simply does
not exist, or worse, the caller "fixes" it by reading instance 0's face
on every pass and gets a plausible answer N times.

**Two: how many instances there are is not obvious from the call.** A
linear pattern's second axis counts only when direction, spacing and a
count above one are all present (``linear_pattern_extent``, #302/#310),
and a circular pattern's ``skip`` list removes geometry without
renumbering. Both are places a caller who assumed ``count`` would
address something that is not there.

**Three: a role name is not unique on its own.** For instance 0 the
prefix is empty, so a bare role goes to a registry that resolves
aliases first — a face aliased ``'wall'`` anywhere on the part would
answer. That one is a trap this accessor introduced and closes; it is
pinned below because nothing else would catch it.

**The circular-``skip`` half, closed.** A skipped instance used to be
*named* and never *built* — ``_pattern_propagate`` read ``count`` and
never looked at ``skip``, while the evaluator's loop did. Measured on a
6-hole ring with ``skip=[1, 3]``: 4 cut, 6 named, and
``part.named_face('Ring.instance_1.Hole.wall')`` answered for a hole
that was never cut. This accessor refused such an index rather than
inherit the disagreement; the propagator honours ``skip`` now, so the
name is absent and the refusal is gone. What is left is the message —
asking a skipped instance for a face says it was skipped — and
``TestTheNamesMatchTheSolidWhenInstancesAreSkipped``, which counts the
cylinders OCC actually cut rather than trusting either side's arithmetic.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kenforma.geometry import FaceStatus
from kenforma.geometry.pattern_ref import NotAPatternError
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch

sys.path.insert(0, str(Path(__file__).parent))
from test_pattern_2d_names_every_instance import plate   # noqa: E402


@pytest.fixture
def examples_dir():
    return Path(__file__).parent.parent / 'examples'


def ring(skip=None, count=6):
    """A disc with a circular pattern of through-holes.

    ``skip`` is the parameter no shipped example uses and the one that
    makes naming and building disagree.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree), name='ring',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), radius=3 * inch)
        return sk

    part.extrude(disc, depth=0.5 * inch, name='Disc')

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(2 * inch, 0 * inch), radius=0.2 * inch)
        return sk

    cut = part.cut_extrude(hole_sk, depth=1.0 * inch, direction='+Z',
                           name='Hole')
    part.pattern_circular(cut, axis=part.axis.Z, count=count,
                          angle=360 * degree, skip=skip or [], name='Ring')
    return part


# ── The doc's own example ────────────────────────────────────────────────────


class TestTheDocumentedExampleResolves:
    """``docs/phase-d1-named-faces-design.md`` §B4 and "Pattern instance
    addressing" both spell this out, against a shipped part."""

    def test_the_spur_gear_example_from_the_design_doc(self, examples_dir):
        result = KenformaRunner().run(
            str(examples_dir / 'spur_gear.kenforma'))
        assert result.success, result.errors
        part = result.part

        face = part.pattern('ToothPattern').instance(2).face('wall')
        assert face.identifier == 'ToothPattern.instance_2.GapCut.wall'

    def test_it_is_the_same_face_the_string_spelling_reaches(
            self, examples_dir):
        """The accessor is addressing, not a second lookup."""
        part = KenformaRunner().run(
            str(examples_dir / 'spur_gear.kenforma')).part

        assert (part.pattern('ToothPattern').instance(2).face('wall')
                is part.named_face('ToothPattern.instance_2.GapCut.wall'))

    def test_the_doc_s_count_of_namespaced_faces_is_right(self, examples_dir):
        """The doc says *"spur_gear has 23 of them"*. It has 24 teeth —
        23 namespaced plus instance 0, which is the asymmetry restated
        as a number."""
        part = KenformaRunner().run(
            str(examples_dir / 'spur_gear.kenforma')).part

        pattern = part.pattern('ToothPattern')
        assert pattern.count == 24

        namespaced = [f for f in part._face_registry.all_faces()
                      if f.identifier.endswith('.GapCut.wall')]
        assert len(namespaced) == 23
        assert pattern.instance(0).identifier('wall') == 'GapCut.wall'


# ── Instance 0's asymmetry, which is the whole point ─────────────────────────


class TestInstanceZeroIsNotSpecialToACaller:

    def test_the_prefix_is_empty_only_for_instance_zero(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')

        assert pattern.instance(0).prefix == ''
        assert pattern.instance(1).prefix == 'Grid.instance_1.'
        assert pattern.instance(5).prefix == 'Grid.instance_5.'

    def test_every_instance_answers_the_same_role(self):
        """The loop a caller wants to write, and could not."""
        pattern = plate(count=3, count_2=2).pattern('Grid')

        walls = [pattern.instance(i).face('wall') for i in range(6)]
        assert [f.identifier for f in walls] == [
            'Hole.wall',
            'Grid.instance_1.Hole.wall',
            'Grid.instance_2.Hole.wall',
            'Grid.instance_3.Hole.wall',
            'Grid.instance_4.Hole.wall',
            'Grid.instance_5.Hole.wall',
        ]

    def test_the_six_faces_are_six_different_faces(self):
        """The failure mode of a missing special case is not an
        exception — it is reading instance 0 six times and getting a
        plausible answer every time."""
        pattern = plate(count=3, count_2=2).pattern('Grid')

        identifiers = {pattern.instance(i).face('wall').identifier
                       for i in range(6)}
        assert len(identifiers) == 6

    def test_a_negative_index_counts_from_the_end(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')

        assert pattern.instance(-1).index == 5
        assert pattern.instance(-6).index == 0
        assert (pattern.instance(-1).face('wall')
                is pattern.instance(5).face('wall'))


# ── Extent: the accessor cannot invent instances ─────────────────────────────


class TestTheExtentComesFromTheOneDefinition:
    """``linear_pattern_extent`` — the definition #302 established after
    three call sites disagreed, and #310 made per-axis."""

    def test_a_two_axis_grid(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert (pattern.grid, pattern.count) == ((3, 2), 6)

    def test_a_second_axis_only_pattern(self):
        """1×3 — the shape that built one instance before #310."""
        pattern = plate(count=1, count_2=3).pattern('Grid')
        assert (pattern.grid, pattern.count) == ((1, 3), 3)
        assert pattern.instance(2).identifier('wall') \
            == 'Grid.instance_2.Hole.wall'

    def test_a_pattern_with_no_spacing_has_one_instance(self):
        """Every instance would be coincident with the seed, so the
        evaluator builds one and this addresses one."""
        pattern = plate(count=3, count_2=1, direction_2=None,
                        spacing_2=None, spacing=None).pattern('Grid')
        assert pattern.count == 1
        with pytest.raises(IndexError):
            pattern.instance(1)

    def test_a_partly_specified_second_axis_does_not_count(self):
        """Direction, spacing and a count above one, or the axis is not
        there — the evaluator's own guard."""
        pattern = plate(count=3, count_2=2, direction_2=None).pattern('Grid')
        assert (pattern.grid, pattern.count) == ((3, 1), 3)

    def test_the_cell_decomposes_the_flat_index(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert [pattern.instance(i).cell for i in range(6)] == [
            (0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1),
        ]

    def test_a_circular_pattern_is_a_flat_run(self):
        pattern = ring(count=6).pattern('Ring')
        assert (pattern.grid, pattern.count) == ((6, 1), 6)
        assert pattern.instance(4).cell == (4, 0)


# ── The disagreement this layer refuses to inherit ───────────────────────────


class TestASkippedInstanceIsNotNamed:
    """`skip` removes geometry, and now removes the names with it.

    It did not always. `_pattern_propagate` read `count` and never
    looked at `skip`, while `_apply_pattern_circular` skipped — so a
    skipped instance was named and never built, and
    `part.named_face('Ring.instance_1.Hole.wall')` answered for a hole
    that was never cut. The typed accessor refused such an index rather
    than inherit the disagreement; with the propagator fixed there is
    nothing to refuse, and the refusal is gone.
    """

    def test_the_registry_does_not_name_a_skipped_instance(self):
        part = ring(skip=[1, 3])
        named = {f.identifier for f in part._face_registry.all_faces()
                 if f.identifier.endswith('Hole.wall')}

        assert 'Ring.instance_1.Hole.wall' not in named
        assert 'Ring.instance_3.Hole.wall' not in named
        assert len(named) == 4                     # four cut, four named

    def test_the_survivors_keep_their_own_indices(self):
        """Skipping does not renumber. Instance 4 is still at index 4 and
        still four steps around the axis, which is what lets the drawings
        binder go on positioning by `instance_idx` without knowing that
        `skip` exists."""
        part = ring(skip=[1, 3])
        named = sorted(f.identifier for f in part._face_registry.all_faces()
                       if f.identifier.endswith('Hole.wall'))

        assert named == [
            'Hole.wall',                       # instance 0, unnamespaced
            'Ring.instance_2.Hole.wall',
            'Ring.instance_4.Hole.wall',
            'Ring.instance_5.Hole.wall',
        ]

    def test_asking_for_a_skipped_instance_is_an_ordinary_lookup(self):
        """No pre-emptive refusal: `instance()` hands back a ref, and the
        failure arrives at the face lookup, where the message can say
        the instance was skipped rather than report a missing role."""
        pattern = ring(skip=[1, 3]).pattern('Ring')

        instance = pattern.instance(1)           # does not raise
        assert instance.index == 1

        with pytest.raises(KeyError) as caught:
            instance.face('wall')
        assert 'skip list' in str(caught.value)

    def test_count_still_includes_it_but_instances_does_not(self):
        """`skip` removes geometry without renumbering, so the index
        stays addressable — `count` is the extent, `instances()` is what
        carries geometry."""
        pattern = ring(skip=[1, 3]).pattern('Ring')

        assert pattern.count == 6
        assert [i.index for i in pattern.instances()] == [0, 2, 4, 5]
        assert [i.index for i in pattern] == [0, 2, 4, 5]

    def test_skipping_the_seed_is_not_honoured_either_way(self):
        """The evaluator's loop starts at 1, so `skip=[0]` never removes
        the seed. Reporting it as skipped would hide an instance that is
        really there."""
        pattern = ring(skip=[0]).pattern('Ring')

        assert pattern.skipped == frozenset()
        assert pattern.instance(0).identifier('wall') == 'Hole.wall'

    def test_a_linear_pattern_has_no_skip_list(self):
        assert plate().pattern('Grid').skipped == frozenset()

    def test_the_accessor_and_the_propagator_share_one_definition(self):
        """`circular_pattern_skips` is the single answer both use. Two
        call sites each working it out is how the linear extent came to
        disagree in three places (#302); this is that lesson applied
        before it happened again."""
        from kenforma.geometry._propagation import circular_pattern_skips

        part = ring(skip=[1, 3])
        node = part._feature_index['Ring']
        assert (part.pattern('Ring').skipped
                == circular_pattern_skips(node.params)
                == frozenset({1, 3}))


@pytest.mark.occ
class TestTheNamesMatchTheSolidWhenInstancesAreSkipped:
    """The assertion that cannot drift, the way #302 made it.

    Both counts come from one feature tree by different routes — the
    registry through the propagator, the faces through OCC. A hardcoded
    four would pass if the evaluator's skip handling changed underneath
    it. Measured before the fix: `skip=[1, 3]` cut four holes and named
    six.
    """

    def _hole_walls_built(self, part):
        # The marker picks the tier; the guard is what makes a plain
        # `pytest tests` skip instead of error. See #320.
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        solid = FeatureEvaluator(part).evaluate()[1][0]
        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        cylinders = sum(
            1 for i in range(1, seen.Size() + 1)
            if BRepAdaptor_Surface(
                topods.Face(seen.FindKey(i))).GetType() == GeomAbs_Cylinder)
        # The disc's own outer wall is cylindrical too, and is not a hole.
        return cylinders - 1

    @pytest.mark.parametrize('skip', [
        [], [1], [1, 3], [1, 2, 3, 4, 5], [0], [2, 4],
    ])
    def test_one_name_per_hole_that_was_cut(self, skip):
        part = ring(skip=skip)
        built = self._hole_walls_built(part)
        named = [f.identifier for f in part._face_registry.all_faces()
                 if f.identifier.endswith('Hole.wall')]

        assert len(named) == built, (
            f'skip={skip}: OCC cut {built} holes and the registry names '
            f'{len(named)} — {sorted(named)}')

    @pytest.mark.parametrize('skip', [[], [1], [1, 3], [2, 4]])
    def test_the_accessor_agrees_with_the_solid_too(self, skip):
        """`instances()` is what a caller loops over to touch geometry,
        so it is the number that has to match the holes."""
        part = ring(skip=skip)
        assert (len(part.pattern('Ring').instances())
                == self._hole_walls_built(part))


# ── Role resolution ──────────────────────────────────────────────────────────


class TestRoleResolution:

    def test_a_qualified_role_works_too(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert (pattern.instance(2).face('Hole.wall')
                is pattern.instance(2).face('wall'))

    def test_the_roles_are_listed_qualified(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert pattern.instance(2).roles() == ['Hole.wall']

    def test_faces_returns_only_this_instance_s_faces(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')

        for i in (0, 3):
            owned = {f.identifier for f in pattern.instance(i).faces()}
            assert owned == {f'{pattern.instance(i).prefix}Hole.wall'}

    def test_instance_zero_does_not_claim_the_whole_part(self):
        """Its prefix is empty, so "starts with the prefix" matches
        every face on the part. It owns the patterned feature's faces
        and nothing else — the plate's own top is not instance 0's."""
        part = plate(count=3, count_2=2)
        owned = {f.identifier for f in part.pattern('Grid').instance(0).faces()}

        assert owned == {'Hole.wall'}
        assert 'Plate.top' not in owned
        assert 'Plate.bottom' not in owned

    def test_an_alias_cannot_shadow_a_role_on_instance_zero(self):
        """The trap this accessor introduced.

        Instance 0's prefix is empty, so ``face('wall')`` probes the
        registry with the bare string ``'wall'`` — and ``find`` tries
        aliases before identifiers. Without the ownership check a face
        aliased ``'wall'`` on an unrelated feature answers, and the
        caller gets a face from a feature the pattern never touched with
        nothing raised.
        """
        part = plate(count=3, count_2=2)
        part.rename_face('Plate.top', 'wall')

        assert part.named_face('wall').identifier == 'Plate.top'
        assert (part.pattern('Grid').instance(0).face('wall').identifier
                == 'Hole.wall')

    def test_an_alias_on_the_instance_s_own_face_resolves_to_it(self):
        """The ownership check must not break the legitimate case, and
        the identifier comes back canonical rather than as the alias —
        the rule ``named_edge`` states for its face half."""
        part = plate(count=3, count_2=2)
        part.rename_face('Grid.instance_2.Hole.wall', 'gasket_seat')

        instance = part.pattern('Grid').instance(2)
        assert (instance.face('gasket_seat').identifier
                == 'Grid.instance_2.Hole.wall')
        assert instance.identifier('gasket_seat') \
            == 'Grid.instance_2.Hole.wall'

    def test_an_alias_is_refused_on_an_instance_that_does_not_own_it(self):
        """The half that makes accepting a bare alias safe.

        An alias is a whole-part name, so without the ownership check
        ``instance(3).face('gasket_seat')`` would answer with instance
        2's face — the accessor's own version of reading the same hole
        N times.
        """
        part = plate(count=3, count_2=2)
        part.rename_face('Grid.instance_2.Hole.wall', 'gasket_seat')

        with pytest.raises(KeyError):
            part.pattern('Grid').instance(3).face('gasket_seat')

    def test_an_ambiguous_role_raises_and_names_both(self):
        """``_pattern_propagate`` accepts a plural ``features``; no
        constructor writes it today, so the node is built by hand. The
        branch is reachable the moment a multi-feature pattern exists,
        and picking the first match would silently address a different
        face."""
        # A **blind** hole, because the ambiguity needs a role two
        # features share and a through hole names only `wall`, which
        # `Plate` has no counterpart for. At 0.25 in into a 0.5 in
        # plate, `Hole.bottom` is a real floor and collides with
        # `Plate.bottom`, which is the collision this is about.
        part = plate(count=3, count_2=2, hole_depth=0.25 * inch)
        node = part._feature_index['Grid']
        node.params.pop('feature')
        node.params['features'] = ['Hole', 'Plate']

        pattern = part.pattern('Grid')
        assert pattern.features == ['Hole', 'Plate']

        with pytest.raises(KeyError) as caught:
            pattern.instance(0).face('bottom')
        message = str(caught.value)
        assert 'Hole.bottom' in message and 'Plate.bottom' in message
        assert 'ambiguous' in message

    def test_an_unknown_role_lists_what_is_there(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')

        with pytest.raises(KeyError) as caught:
            pattern.instance(2).face('flange')
        assert 'Hole.wall' in str(caught.value)

    def test_identifier_and_face_agree(self):
        """``identifier`` is ``face`` without the final lookup, so a
        caller handing a string to a .kendraw gets the same answer."""
        pattern = plate(count=3, count_2=2).pattern('Grid')

        for i in range(6):
            instance = pattern.instance(i)
            assert (instance.identifier('wall')
                    == instance.face('wall').identifier)


# ── Refusals on the pattern itself ───────────────────────────────────────────


class TestRefusals:

    def test_an_unknown_feature_name(self):
        with pytest.raises(KeyError) as caught:
            plate().pattern('Nope')
        assert 'Nope' in str(caught.value)

    def test_a_feature_that_is_not_a_pattern_says_what_it_is(self):
        with pytest.raises(NotAPatternError) as caught:
            plate().pattern('Plate')
        assert 'extrude' in str(caught.value)

    def test_not_a_pattern_is_a_value_error(self):
        """The name was found; it just does not name something with
        instances. A ``KeyError`` would say it was not there."""
        with pytest.raises(ValueError):
            plate().pattern('Plate')

    def test_an_index_past_the_end_says_the_shape(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')

        with pytest.raises(IndexError) as caught:
            pattern.instance(6)
        message = str(caught.value)
        assert '3x2 grid' in message
        assert '0..5' in message

    def test_a_negative_index_past_the_start(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        with pytest.raises(IndexError):
            pattern.instance(-7)


# ── It is the same lookup, so the same diagnostics ───────────────────────────


class TestItDefersToNamedFace:

    def test_a_face_that_is_not_active_raises_the_registry_s_error(self):
        """``face()`` goes through ``Part.named_face``, so the
        split/removed/absorbed diagnostic is the one a string lookup
        would have produced. A second lookup path here would be a second
        set of error messages to keep in step."""
        from kenforma.geometry.registry import FaceNotActiveError

        part = plate(count=3, count_2=2)
        registry = part._face_registry
        registry.get('Grid.instance_2.Hole.wall').status = FaceStatus.REMOVED

        with pytest.raises(FaceNotActiveError):
            part.pattern('Grid').instance(2).face('wall')

    def test_an_inactive_face_is_not_listed_as_a_role(self):
        part = plate(count=3, count_2=2)
        part._face_registry.get(
            'Grid.instance_2.Hole.wall').status = FaceStatus.REMOVED

        # Instance 3 is the control. It used to be enough to assert the
        # survivor `['Hole.bottom']`, but a through hole names only the
        # wall, so the filtered list is empty — and an empty list alone
        # cannot tell "filtered it out" from "never had one".
        assert part.pattern('Grid').instance(2).roles() == []
        assert part.pattern('Grid').instance(3).roles() == ['Hole.wall']


# ── Sequence surface ─────────────────────────────────────────────────────────


class TestTheSequenceSurface:

    def test_len_is_the_addressable_count(self):
        assert len(plate(count=3, count_2=2).pattern('Grid')) == 6

    def test_subscript_is_instance(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert pattern[2] == pattern.instance(2)

    def test_iteration_skips_what_was_never_built(self):
        """``for i in pattern`` matches ``instances()`` rather than
        ``range(count)``: handing out an instance with no geometry by a
        shorter spelling is the same trap."""
        assert [i.index for i in ring(skip=[2]).pattern('Ring')] \
            == [0, 1, 3, 4, 5]

    def test_instances_compare_by_pattern_and_index(self):
        part = plate(count=3, count_2=2)
        assert part.pattern('Grid').instance(2) \
            == part.pattern('Grid').instance(2)
        assert part.pattern('Grid').instance(2) \
            != part.pattern('Grid').instance(3)

    def test_instances_from_different_parts_are_not_equal(self):
        assert plate().pattern('Grid').instance(1) \
            != plate().pattern('Grid').instance(1)

    def test_repr_names_the_pattern_and_the_instance(self):
        pattern = plate(count=3, count_2=2).pattern('Grid')
        assert repr(pattern) == "<PatternRef 'Grid' (pattern_linear, 6)>"
        assert repr(pattern.instance(2)) == '<InstanceRef Grid.instance_2>'
