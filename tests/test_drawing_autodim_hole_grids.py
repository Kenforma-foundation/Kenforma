"""
tests/test_drawing_autodim_hole_grids.py
=========================================
2D hole grids — the item D4.2.a's design doc §C locked out.

What was actually wrong
-----------------------
§C says a 2D pattern "becomes two 1D patterns plus the user noticing".
Checked by running the detector rather than reading the doc: it does
not. ``_identify_hole_patterns`` tests each principal axis by requiring
the *other two* to be constant, and on a grid that fails for every
axis — the X test is defeated by the Y spread and the Y test by the X
spread. A 4×2 bolt pattern came out of the catalog with **no pattern at
all**: a diametral callout reading ``8× ⌀9.525``, and not one dimension
locating any of the eight. ``TestTheGapThisCloses`` pins that, because
a fix whose motivation is wrong tends to be the wrong fix.

Two baseline chains, not a third rule
--------------------------------------
Y14.5 dimensions a rectangular pattern by locating one corner hole and
giving one row's and one column's spacings; the rest of the array is
implied. That is two baseline chains from a shared origin — which is
already, exactly, what ``baseline_rule`` and ``pattern_position_rule``
emit for a plain row. So a grid is decomposed into two ``HolePattern``s
and those rules dimension it without knowing grids exist. The only
thing either rule has to be told is not to locate the shared origin
hole twice, which is what ``grid_role`` is for.

The consequence to keep testing is the one at the bottom:
``TestNoRedundantDimensions``. A grid that emitted four position
dimensions instead of two would still render, still look plausible, and
be a drawing that contradicts itself the moment one of the pair is
edited.
"""

from __future__ import annotations

import math
import random

import pytest

from kenforma.drawing.autodim import (
    CylindricalFeature,
    FeatureCatalog,
    HoleGrid,
    LinearEdgeFeature,
)
from kenforma.drawing.autodim._catalog import (
    GRID_COINCIDENCE_TOL_MM,
    GRID_MIN_PER_AXIS,
    _identify_hole_grids,
    _identify_hole_patterns,
    _one_centroid_per_hole,
)


# ── Fixtures ─────────────────────────────────────────────────────────────────

def _cyl(centroids) -> CylindricalFeature:
    """A cylinder group holding one hole per centroid.

    Pure Python: the catalog's OCC half turns faces into centroids, and
    everything under test here operates on the centroids.
    """
    centroids = tuple(tuple(float(v) for v in c) for c in centroids)
    return CylindricalFeature(
        named_faces=tuple(f'Cut1.wall_{i}' for i in range(len(centroids))),
        radius_mm=4.7625,
        axis=(0.0, 0.0, 1.0),
        centroids=centroids,
        bbox=(0.0, 0.0, 0.0, 100.0, 60.0, 10.0),
    )


def _grid_cyl(nx, ny, *, dx=20.0, dy=15.0, x0=10.0, y0=8.0, z=5.0):
    """An ``nx`` × ``ny`` lattice of holes on the XY plane."""
    return _cyl([(x0 + i * dx, y0 + j * dy, z)
                 for j in range(ny) for i in range(nx)])


def _catalog(**kwargs) -> FeatureCatalog:
    kwargs.setdefault('part_name', 'test')
    kwargs.setdefault('cylinders', ())
    kwargs.setdefault('linear_edges', ())
    kwargs.setdefault('hole_patterns', ())
    kwargs.setdefault('bbox', (0, 0, 0, 100, 60, 10))
    return FeatureCatalog(**kwargs)


def _edges():
    return [
        LinearEdgeFeature(named_faces=('Boss1.side_0', 'Boss1.side_2'),
                          axis='x', distance_mm=100.0, dimensionable=True),
        LinearEdgeFeature(named_faces=('Boss1.side_1', 'Boss1.side_3'),
                          axis='y', distance_mm=60.0, dimensionable=True),
    ]


def _drawing_and_view():
    from types import SimpleNamespace
    view = SimpleNamespace(projection='top', pos=(216.0, 180.0))
    return SimpleNamespace(views=[view]), view


# ── The gap this closes ──────────────────────────────────────────────────────

class TestTheGapThisCloses:
    """Not "does the new code work" — what the old code actually did.

    The design doc's §C describes a graceful degradation that never
    happened, and a reader who trusted it would conclude a 4×2 pattern
    was over-dimensioned rather than un-dimensioned.
    """

    @pytest.mark.parametrize('nx,ny', [(4, 2), (2, 3), (3, 3), (2, 2)])
    def test_the_1d_detector_finds_nothing_in_a_grid(self, nx, ny):
        assert _identify_hole_patterns([_grid_cyl(nx, ny)]) == []

    def test_and_now_the_grid_detector_does(self):
        grids, patterns = _identify_hole_grids([_grid_cyl(4, 2)])

        assert len(grids) == 1
        assert grids[0].counts == (4, 2)
        assert len(patterns) == 2


# ── Detection ────────────────────────────────────────────────────────────────

class TestDetection:

    def test_counts_spacings_and_origin(self):
        (grid,), _ = _identify_hole_grids([_grid_cyl(4, 2, dx=20.0, dy=15.0,
                                                     x0=10.0, y0=8.0)])

        assert grid.axes == ('x', 'y')
        assert grid.counts == (4, 2)
        assert grid.spacings_mm == ((20.0, 20.0, 20.0), (15.0,))
        assert grid.origin == pytest.approx((10.0, 8.0, 5.0))
        assert grid.count == 8

    def test_uneven_spacings_are_still_a_grid(self):
        # A lattice does not have to be evenly spaced — the baseline
        # chain carries whatever the spacings are. Refusing this would
        # rule out a hole pattern with a wider gap for a cable.
        (grid,), _ = _identify_hole_grids([_cyl([
            (0, 0, 5), (10, 0, 5), (35, 0, 5),
            (0, 12, 5), (10, 12, 5), (35, 12, 5),
        ])])

        assert grid.counts == (3, 2)
        assert grid.spacings_mm == ((10.0, 25.0), (12.0,))

    def test_a_grid_on_the_xz_plane(self):
        (grid,), _ = _identify_hole_grids([_cyl([
            (0, 4, 0), (30, 4, 0), (0, 4, 9), (30, 4, 9),
        ])])

        assert grid.axes == ('x', 'z')
        assert grid.counts == (2, 2)

    def test_the_axis_order_is_canonical_not_arrival_order(self):
        """One physical grid, one description. If the pair order came
        from the data, the same holes fed in twice could describe
        themselves two ways and a cached prompt would miss."""
        (grid,), _ = _identify_hole_grids([_cyl([
            (0, 0, 5), (0, 20, 5), (11, 0, 5), (11, 20, 5),
        ])])

        assert grid.axes == ('x', 'y')

    def test_shuffling_the_holes_changes_nothing(self):
        holes = [(10 + i * 20.0, 8 + j * 15.0, 5.0)
                 for j in range(2) for i in range(4)]
        first, _ = _identify_hole_grids([_cyl(holes)])
        random.Random(20260908).shuffle(holes)
        second, _ = _identify_hole_grids([_cyl(holes)])

        assert first[0].counts == second[0].counts
        assert first[0].spacings_mm == second[0].spacings_mm
        assert first[0].origin == pytest.approx(second[0].origin)

    def test_a_wall_and_a_bore_at_one_centroid_are_one_hole(self):
        """``part.hole`` names both faces on one cylinder.

        Counting both makes a 2×2 look like eight points on four cells,
        and the lattice test refuses the grid. The kept anchor is the
        wall: that is the circle a position dimension hits.
        """
        faces = []
        centroids = []
        for x, y, name in ((0, 0, 'a'), (20, 0, 'b'), (0, 20, 'c'), (20, 20, 'd')):
            for suffix in ('bore', 'wall'):
                faces.append(f'{name}.{suffix}')
                centroids.append((float(x), float(y), 5.0))
        group = CylindricalFeature(
            named_faces=tuple(faces),
            radius_mm=4.5,
            axis=(0.0, 0.0, 1.0),
            centroids=tuple(centroids),
            bbox=(0.0, 0.0, 0.0, 40.0, 40.0, 10.0),
        )

        (grid,), (row, column) = _identify_hole_grids([group])

        assert grid.counts == (2, 2)
        assert grid.count == 4
        assert all(name.endswith('.wall')
                   for name in row.cylinders[0].named_faces)
        assert all(name.endswith('.wall')
                   for name in column.cylinders[0].named_faces)

    def test_two_walls_at_one_point_stay_two_entries(self):
        """A different stem is a different hole, even at one point.

        ``a.wall`` and ``b.wall`` are not one counterbore's wall and
        bore. Collapsing them would drop a real hole.
        """
        faces, points = _one_centroid_per_hole(
            ['a.wall', 'b.wall'],
            [(0.0, 0.0, 5.0), (0.0, 0.0, 5.0)],
            GRID_COINCIDENCE_TOL_MM,
        )

        assert faces == ['a.wall', 'b.wall']
        assert len(points) == 2


class TestWhatIsNotAGrid:
    """Each of these renders as *something*; none of them is dimensioned
    by two baseline chains, so calling any of them a grid would put a
    wrong instruction on a sheet rather than merely miss a right one."""

    @pytest.mark.parametrize('nx,ny', [(4, 1), (1, 4), (2, 1), (1, 2)])
    def test_a_single_row_or_column(self, nx, ny):
        assert _identify_hole_grids([_grid_cyl(nx, ny)]) == ((), ())

    def test_a_bolt_circle(self):
        ring = _cyl([(30 + 20 * math.cos(math.radians(a)),
                      30 + 20 * math.sin(math.radians(a)), 5.0)
                     for a in range(0, 360, 60)])

        assert _identify_hole_grids([ring]) == ((), ())

    def test_a_staggered_array(self):
        # Three holes then two between them — real, common, and not a
        # lattice: the cell count and the hole count disagree.
        staggered = _cyl([(10, 8, 5), (30, 8, 5), (50, 8, 5),
                          (20, 23, 5), (40, 23, 5)])

        assert _identify_hole_grids([staggered]) == ((), ())

    def test_a_lattice_with_one_cell_empty(self):
        # 3×2 minus a corner. Five holes, six cells — the count test
        # rejects it, and it should: two baseline chains would imply a
        # hole that is not there.
        holes = [(x, y, 5.0) for y in (0.0, 12.0) for x in (0.0, 10.0, 20.0)]
        del holes[-1]

        assert _identify_hole_grids([_cyl(holes)]) == ((), ())

    def test_holes_at_different_depths(self):
        # A grid lies in a plane. Two rows at different Z are two rows.
        assert _identify_hole_grids([_cyl([
            (0, 0, 5), (20, 0, 5), (0, 15, 9), (20, 15, 9),
        ])]) == ((), ())

    def test_below_the_minimum_per_axis(self):
        assert GRID_MIN_PER_AXIS == 2
        assert _identify_hole_grids([_cyl([(0, 0, 5), (10, 0, 5),
                                           (20, 0, 5)])]) == ((), ())


class TestTheTwoDetectorsAreDisjoint:
    """Asserted rather than reasoned about in a comment, because if it
    stopped being true the symptom would be a duplicate dimension on a
    real sheet, not an exception."""

    @pytest.mark.parametrize('nx,ny', [(4, 1), (1, 5), (4, 2), (3, 3)])
    def test_no_hole_group_is_ever_both(self, nx, ny):
        group = _grid_cyl(nx, ny)
        rows = _identify_hole_patterns([group])
        grids, _ = _identify_hole_grids([group])

        assert not (rows and grids)


# ── Decomposition ────────────────────────────────────────────────────────────

class TestDecomposition:

    def test_a_row_and_a_column_through_one_corner(self):
        _grids, (row, column) = _identify_hole_grids([_grid_cyl(4, 2)])

        assert (row.pattern_axis, row.grid_role) == ('x', 'row')
        assert (column.pattern_axis, column.grid_role) == ('y', 'column')
        assert row.count == 4
        assert column.count == 2

    def test_they_share_the_origin_hole(self):
        """The whole reason the position dims are emitted once: the two
        chains start from the same physical hole."""
        _grids, (row, column) = _identify_hole_grids([_grid_cyl(4, 2)])

        assert (row.cylinders[0].named_faces[0]
                == column.cylinders[0].named_faces[0])
        assert (row.cylinders[0].centroids[0]
                == column.cylinders[0].centroids[0])

    def test_each_half_carries_its_own_axis_spacings(self):
        (grid,), (row, column) = _identify_hole_grids([_grid_cyl(4, 2)])

        assert row.spacings_mm == grid.spacings_mm[0]
        assert column.spacings_mm == grid.spacings_mm[1]

    def test_a_half_keeps_the_parents_radius_and_axis(self):
        parent = _grid_cyl(4, 2)
        _grids, (row, _column) = _identify_hole_grids([parent])

        assert row.cylinders[0].radius_mm == parent.radius_mm
        assert row.cylinders[0].axis == parent.axis

    def test_a_plain_row_has_no_grid_role(self):
        (pattern,), = [_identify_hole_patterns([_grid_cyl(4, 1)])]
        assert pattern.grid_role == ''


# ── What the rules then do with it ───────────────────────────────────────────

class TestTheRulesDimensionIt:

    def _catalog_for_grid(self, nx=4, ny=2):
        group = _grid_cyl(nx, ny)
        grids, patterns = _identify_hole_grids([group])
        return _catalog(cylinders=(group,), hole_patterns=patterns,
                        linear_edges=_edges(), hole_grids=grids)

    def test_baseline_chains_run_in_both_directions(self):
        """(nx − 1) + (ny − 1). This is the dimension count a 4×2 grid
        used to get zero of."""
        from kenforma.drawing.autodim import baseline_rule
        drawing, view = _drawing_and_view()

        intents, notes = baseline_rule(
            self._catalog_for_grid(4, 2), drawing=drawing,
            view_var_map={id(view): 'top'})

        assert notes == []
        assert len(intents) == 3 + 1
        assert {i.kind for i in intents} == {'baseline'}

    def test_the_chains_are_on_different_axes(self):
        from kenforma.drawing.autodim import baseline_rule
        drawing, view = _drawing_and_view()

        intents, _ = baseline_rule(
            self._catalog_for_grid(4, 2), drawing=drawing,
            view_var_map={id(view): 'top'})
        axes = {line.split("axis=")[1][:3]
                for i in intents for line in [i.suggested_code]}

        assert axes == {"'x'", "'y'"}


class TestNoRedundantDimensions:
    """Y14.5's convention, and the one thing the decomposition could
    plausibly get wrong."""

    def _catalog_for_grid(self):
        group = _grid_cyl(4, 2)
        grids, patterns = _identify_hole_grids([group])
        return _catalog(cylinders=(group,), hole_patterns=patterns,
                        linear_edges=_edges(), hole_grids=grids)

    def test_the_origin_hole_is_located_once_not_twice(self):
        from kenforma.drawing.autodim import pattern_position_rule
        drawing, view = _drawing_and_view()

        intents, notes = pattern_position_rule(
            self._catalog_for_grid(), drawing=drawing,
            view_var_map={id(view): 'top'})

        # Two: one along the row's axis, one across it. Four would be
        # the same two dimensions repeated from the column half.
        assert len(intents) == 2
        assert notes == []

    def test_no_two_position_dims_measure_the_same_thing(self):
        from kenforma.drawing.autodim import pattern_position_rule
        drawing, view = _drawing_and_view()

        intents, _ = pattern_position_rule(
            self._catalog_for_grid(), drawing=drawing,
            view_var_map={id(view): 'top'})

        assert len({i.feature_refs for i in intents}) == len(intents)

    def test_a_plain_1d_pattern_still_gets_its_two(self):
        """The regression guard on the skip: it must fire on a grid's
        column half and on nothing else."""
        from kenforma.drawing.autodim import pattern_position_rule
        group = _grid_cyl(4, 1)
        catalog = _catalog(cylinders=(group,),
                           hole_patterns=tuple(_identify_hole_patterns([group])),
                           linear_edges=_edges())
        drawing, view = _drawing_and_view()

        intents, _ = pattern_position_rule(
            catalog, drawing=drawing, view_var_map={id(view): 'top'})

        assert len(intents) == 2


# ── End to end, and the kernel defect it found ───────────────────────────────

@pytest.mark.occ
class TestOnARealPart:
    """Everything above works on centroids, because that is what the
    detector consumes. This builds an actual plate and asks the catalog.

    It is also how the defect below was found: the synthetic tests all
    passed and no real part could reach them.
    """

    @staticmethod
    def _plate(count_2=None):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, mm

        part = Part(name='grid_plate', units=UnitSystem('mm', 'degree'),
                    material=Material.steel(), registry=ColorRegistry())

        @part.sketch(part.XY_plane)
        def base(sk):
            A = sk.point(0.0 * mm, 0.0 * mm)
            B = sk.point(90.0 * mm, 0.0 * mm)
            C = sk.point(90.0 * mm, 50.0 * mm)
            D = sk.point(0.0 * mm, 50.0 * mm)
            L1, L2 = sk.line(A, B), sk.line(B, C)
            L3, L4 = sk.line(C, D), sk.line(D, A)
            sk.constrain(sk.coincident(A, sk.origin),
                         sk.horizontal(L1), sk.horizontal(L3),
                         sk.vertical(L2), sk.vertical(L4),
                         sk.length(L1) == 90.0 * mm,
                         sk.length(L2) == 50.0 * mm)
            return sk

        part.extrude(base, depth=8.0 * mm, name='Boss1')
        top = part.offset_plane(part.XY_plane, offset=8.0 * mm)

        @part.sketch(top)
        def hole(sk):
            c = sk.point(15.0 * mm, 15.0 * mm)
            sk.circle(c, radius=4.7625 * mm, name='h')
            sk.constrain(sk.fixed_point(c))
            return sk

        cut = part.cut_extrude(hole, depth=8.0 * mm, name='Cut1')
        kwargs = {}
        if count_2 is not None:
            kwargs = {'direction_2': '+Y', 'spacing_2': 20.0 * mm,
                      'count_2': count_2}
        part.pattern_linear(cut, direction='+X', spacing=30.0 * mm, count=3,
                            name='HoleGridPat', **kwargs)
        return part

    def test_a_one_direction_pattern_is_a_row_on_a_real_part(self):
        """The control. Whatever is wrong with the two-direction case
        below, it is not that the catalog cannot see a patterned hole."""
        from kenforma.drawing.autodim import build_feature_catalog

        catalog = build_feature_catalog(self._plate())

        assert catalog.hole_grids == ()
        (pattern,) = catalog.hole_patterns
        assert (pattern.pattern_axis, pattern.count) == ('x', 3)

    def test_a_two_direction_pattern_is_a_grid_on_a_real_part(self):
        """Was ``xfail(strict=True)`` on the kernel defect this file
        reported. The marker is deleted rather than relaxed, per its own
        instruction — the fix landed in ``_pattern_propagate`` and
        ``expected._apply_pattern_transform``."""
        from kenforma.drawing.autodim import build_feature_catalog

        catalog = build_feature_catalog(self._plate(count_2=2))

        (grid,) = catalog.hole_grids
        assert grid.counts == (3, 2)
        assert grid.count == 6

    def test_the_registry_names_every_one_of_the_six_holes(self):
        """Was ``test_the_registry_names_three_of_the_six_holes``, and it
        asserted the defect on both sides so the xfail above was measured
        rather than described. Both sides now agree at six.

        Kept, inverted, rather than deleted: it is the assertion that
        catches the defect coming back, and it is the only one here that
        compares the registry against the solid OCC actually builds
        rather than against a number written down. HLR projects the
        solid, so a registry naming fewer holes than the solid has is a
        sheet that shows six and can dimension three — a drawing that
        looks complete and is not, which is this package's worst failure
        shape."""
        # ``_plate`` carries this class's importorskip, so it is called
        # BEFORE the OCC imports below — importing them first would
        # raise ModuleNotFoundError in a sandbox without pythonocc
        # rather than skipping, which is the exact defect PR #288 fixed
        # in TestTheShippedWeldmentSheet. Caught here by running this
        # file in that sandbox rather than by remembering.
        part = self._plate(count_2=2)

        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods

        from kenforma.export.step import FeatureEvaluator

        walls = [f.identifier for f in part.named_faces()
                 if f.identifier.endswith('Cut1.wall')]

        shape, _ = FeatureEvaluator(part).evaluate()
        explorer = TopExp_Explorer(shape, TopAbs_FACE)
        cylinders = 0
        while explorer.More():
            surface = BRepAdaptor_Surface(topods.Face(explorer.Current()))
            if surface.GetType() == GeomAbs_Cylinder:
                cylinders += 1
            explorer.Next()

        assert cylinders == 6, 'the evaluator cuts the whole 3x2 lattice'
        assert len(walls) == 6, 'and the registry names all of it'


# ── The record itself ────────────────────────────────────────────────────────

class TestTheHoleGridRecord:

    def test_it_reads_as_a_grid(self):
        (grid,), _ = _identify_hole_grids([_grid_cyl(4, 2)])
        assert str(grid) == '4×2 grid on XY'

    def test_count_is_the_product(self):
        grid = HoleGrid(cylinders=(), axes=('x', 'y'), counts=(4, 2),
                        spacings_mm=((20.0,), (15.0,)), origin=(0, 0, 0))
        assert grid.count == 8

    def test_a_catalog_that_predates_grids_still_builds(self):
        # ``hole_grids`` defaults, so a FeatureCatalog built by older
        # code — or by a test that names the five original fields —
        # keeps working.
        assert _catalog().hole_grids == ()
