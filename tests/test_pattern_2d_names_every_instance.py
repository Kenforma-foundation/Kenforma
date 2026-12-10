"""
tests/test_pattern_2d_names_every_instance.py
=============================================
A two-axis linear pattern names every instance it builds, and names each
one where it is.

**The defect**, found by the drawings seat (#291) and measured here
before the fix. `Part.pattern_linear` accepts `direction_2` /
`spacing_2` / `count_2`; `FeatureEvaluator._apply_pattern_linear` tiles
the full ``count × count_2`` grid. Two other places disagreed:

* ``geometry/_propagation.py``'s ``_pattern_propagate`` read only
  ``count``, so a 3×2 grid built six holes and named three;
* ``drawing/binding/expected.py``'s ``_apply_pattern_transform``
  offset only along the first axis, so the three it did name were all
  predicted in a row.

The second one is why fixing the first alone would not have been a fix.
HLR projects the *solid*, so the sheet already showed six holes: naming
six and predicting them along one row would have swapped "three holes
nobody can dimension" for "six names, half of them bound to the wrong
hole" — which looks better and is worse.

**Why this file asserts against the solid.** Both counts come from the
same feature tree but by different routes: the registry from the
propagator, the faces from OpenCASCADE. Asserting the registry against
a hardcoded six would pass if the evaluator's grid changed underneath
it. Counting the cylinders OCC actually built is the assertion that
cannot drift, and it is the one that catches a propagator and an
evaluator disagreeing about what a pattern *is* — which is the whole
bug.

``linear_pattern_extent`` is now the single definition of how big that
grid is, and the guard on the second axis is copied from the evaluator
deliberately: a partial second axis (a direction with no spacing, say)
makes the evaluator build a 1-D pattern, and a propagator that named a
2-D one would name instances that do not exist. The last two tests pin
that case in both directions.
"""

from __future__ import annotations

import pytest

from kenforma.geometry._propagation import (
    linear_pattern_cell, linear_pattern_extent,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

HOLE_RADIUS = 0.1875 * inch


def plate(count=3, count_2=2, *, direction_2='+Y', spacing_2=2.0 * inch,
          spacing=2.0 * inch, hole_depth=1.0 * inch):
    """A plate with a grid of through-holes cut into it.

    The plate is **sized to the grid**, with an inch of margin past the
    last hole on each axis. That is not tidiness: the first draft used a
    fixed 6×4 in plate, and at 4×1 and 2×3 the outermost holes fell off
    it, so OCC built fewer walls than the pattern asked for and the
    count assertions failed for a reason that had nothing to do with
    naming. A fixture that silently drops instances cannot be used to
    check that every instance is named.
    """
    span_x = 2.0 + 2.0 * max(count - 1, 0)
    span_y = 2.0 + 2.0 * max(count_2 - 1, 0)
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * inch, 0 * inch), (span_x * inch, 0 * inch),
                     (span_x * inch, span_y * inch), (0 * inch, span_y * inch)])
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Plate')

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(1 * inch, 1 * inch), radius=HOLE_RADIUS)
        return sk

    # '+Z' rather than the default '-Z': the plate extrudes up from z=0,
    # so a downward cut misses it entirely and the evaluator says so.
    hole = part.cut_extrude(hole_sk, depth=hole_depth, direction='+Z',
                            name='Hole')
    part.pattern_linear(hole, direction='+X', spacing=spacing,
                        count=count, direction_2=direction_2,
                        spacing_2=spacing_2, count_2=count_2, name='Grid')
    return part


def named_walls(part):
    """Every ``Grid.instance_N.Hole.wall`` the registry carries."""
    return sorted(f.identifier for f in part._face_registry.all_faces()
                  if f.identifier.startswith('Grid.')
                  and f.identifier.endswith('.Hole.wall'))


# ── The grid, without OCC ────────────────────────────────────────────────────


class TestTheExtentIsOneDefinition:
    """``linear_pattern_extent`` is what the three call sites now share."""

    def test_a_full_second_axis_counts(self):
        assert linear_pattern_extent(plate()._feature_index['Grid'].params) \
            == (3, 2)

    @pytest.mark.parametrize('missing', ['direction_2', 'spacing_2'])
    def test_a_partial_second_axis_does_not(self, missing):
        """The evaluator builds a 1-D pattern here, so nothing else may
        name or predict a 2-D one."""
        kwargs = {'direction_2': None} if missing == 'direction_2' \
            else {'spacing_2': None}
        params = plate(**kwargs)._feature_index['Grid'].params
        assert linear_pattern_extent(params) == (3, 1)

    def test_a_second_count_of_one_does_not(self):
        params = plate(count_2=1)._feature_index['Grid'].params
        assert linear_pattern_extent(params) == (3, 1)

    def test_the_second_axis_stands_on_its_own(self):
        """Was ``test_a_first_count_of_one_gates_the_whole_pattern``.

        The evaluator used to return on ``spacing_si is None or count
        <= 1`` *before* looking at the second axis, so ``count=1,
        count_2=3`` built one instance, and this function mirrored the
        quirk to avoid naming holes that did not exist. Both are fixed
        together: naming and building have to agree, and agreeing on the
        wrong number is not better than disagreeing.
        """
        params = plate(count=1, count_2=3)._feature_index['Grid'].params
        assert linear_pattern_extent(params) == (1, 3)

    def test_neither_axis_is_no_pattern(self):
        """The one case that really is nothing to do."""
        params = plate(count=1, count_2=1)._feature_index['Grid'].params
        assert linear_pattern_extent(params) == (1, 1)

    def test_a_column_with_no_first_axis_spacing_at_all(self):
        """The second axis used alone, spelled the way an author would.

        ``spacing=None`` rather than a spacing with ``count=1``: both
        make ``axis_1`` false, but only this one leaves ``spacing_si``
        unset, and that is the input the binder's early return used to
        swallow.
        """
        params = plate(count=1, count_2=3,
                       spacing=None)._feature_index['Grid'].params
        assert params['spacing_si'] is None
        assert linear_pattern_extent(params) == (1, 3)

    def test_the_cell_order_is_the_evaluator_s(self):
        """``index = j * count + i``. Any other order still yields
        ``count × count_2`` names, each naming a hole somewhere else."""
        assert [linear_pattern_cell(k, 3) for k in range(6)] == [
            (0, 0), (1, 0), (2, 0), (0, 1), (1, 1), (2, 1)]


class TestEveryInstanceIsNamed:

    def test_a_3x2_grid_names_five_extra_instances(self):
        """Six cells, instance 0 already in the registry unprefixed."""
        assert named_walls(plate()) == [
            f'Grid.instance_{i}.Hole.wall' for i in range(1, 6)]

    def test_a_1d_pattern_is_unchanged(self):
        """The flat index was chosen so this stays true: a `.kendraw`
        naming ``Grid.instance_2`` keeps meaning what it meant."""
        assert named_walls(plate(count_2=1)) == [
            f'Grid.instance_{i}.Hole.wall' for i in range(1, 3)]

    def test_a_partial_second_axis_names_a_row(self):
        assert named_walls(plate(spacing_2=None)) == [
            f'Grid.instance_{i}.Hole.wall' for i in range(1, 3)]


# ── Against the solid OpenCASCADE actually builds ───────────────────────────


@pytest.mark.occ
class TestTheNamesMatchTheSolid:
    """The assertion that cannot drift.

    Both counts come from one feature tree by different routes — the
    registry through the propagator, the faces through OCC. A hardcoded
    six would pass if the evaluator's grid changed underneath it.
    """

    def _cylindrical_faces(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[1][0]
        assert evaluator.warnings == [], evaluator.warnings

        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        return sum(
            1 for i in range(1, seen.Size() + 1)
            if BRepAdaptor_Surface(
                topods.Face(seen.FindKey(i))).GetType() == GeomAbs_Cylinder)

    @pytest.mark.parametrize('count,count_2', [
        (3, 2), (2, 2), (4, 1), (1, 3), (2, 3), (1, 2), (3, 1), (1, 1)])
    def test_one_name_per_hole(self, count, count_2):
        part = plate(count=count, count_2=count_2)
        built = self._cylindrical_faces(part)
        # instance 0 is named without the pattern prefix, so the
        # namespaced ones are one fewer than the holes.
        assert len(named_walls(part)) == built - 1, (
            f'{count}x{count_2}: OCC built {built} hole walls and the '
            f'registry names {len(named_walls(part)) + 1} of them')

    def test_the_3x2_case_the_drawings_seat_reported(self):
        """Six built, three named, before the fix."""
        part = plate()
        assert self._cylindrical_faces(part) == 6
        assert len(named_walls(part)) == 5

    def test_a_second_axis_only_pattern_builds_its_column(self):
        """The case the evaluator used to refuse outright.

        ``count=1, count_2=3`` is a column of three, and it now builds
        and names three. Asserted against the solid, like every count
        here — the point is that the evaluator and the registry agree,
        not that either matches a literal.
        """
        for spacing in (2.0 * inch, None):
            part = plate(count=1, count_2=3, spacing=spacing)
            assert self._cylindrical_faces(part) == 3
            assert len(named_walls(part)) == 2


@pytest.mark.occ
class TestEachNameBindsToItsOwnHole:
    """Naming six and predicting them in a row would be worse than
    naming three: it swaps holes nobody can dimension for names bound to
    the wrong hole, which looks right on a sheet."""

    def test_a_second_axis_only_column_is_predicted_down_its_axis(self):
        """The binder half of the same fix.

        Every instance of a second-axis-only pattern sits at ``i = 0``,
        and ``_apply_pattern_transform`` used to return early when there
        was no first-axis spacing — predicting the whole column on top of
        the seed. Three distinct Y positions is the assertion.
        """
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.drawing.binding import expected_attrs

        part = plate(count=1, count_2=3, spacing=None)
        ys = set()
        for identifier in ['Hole.wall'] + named_walls(part):
            attrs = expected_attrs(part.named_face(identifier), part)
            assert attrs.get('kind') == 'cylinder', attrs.get('reason')
            ys.add(round(attrs['point'][1], 4))

        first_y = 1.0 * 25.4
        assert ys == {round(first_y + j * 2.0 * 25.4, 4) for j in range(3)}

    def test_the_predicted_centres_are_the_grid(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.drawing.binding import expected_attrs

        part = plate()
        spacing_mm = 2.0 * 25.4
        first = (1.0 * 25.4, 1.0 * 25.4)

        want = {(round(first[0] + i * spacing_mm, 4),
                 round(first[1] + j * spacing_mm, 4))
                for j in range(2) for i in range(3)}

        got = set()
        for identifier in ['Hole.wall'] + [w for w in named_walls(part)]:
            attrs = expected_attrs(part.named_face(identifier), part)
            assert attrs.get('kind') == 'cylinder', (
                f'{identifier}: {attrs.get("kind")} — {attrs.get("reason")}')
            point = attrs['point']
            got.add((round(point[0], 4), round(point[1], 4)))

        assert got == want, (
            'the predicted hole centres are not the grid the evaluator '
            f'builds: {sorted(got)}')
