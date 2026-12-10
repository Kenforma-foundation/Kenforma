"""
tests/test_nested_patterns.py
=============================
A pattern of a pattern builds every instance, names every instance, and
predicts each one where it is.

**Replaces `test_nested_pattern_builds_nothing.py`**, which pinned the
defect and said to delete it rather than adjust its numbers when the fix
landed. This is that deletion's other half.

The defect
----------
`_cache_seed_shape` is called only from the extrude, revolve and sweep
branches, so a pattern whose seed was another pattern found nothing in
the cache, warned *"seed feature 'RowPattern' has no cached shape —
pattern skipped"*, and returned the solid unchanged. Five shipped parts
asked for a 2 × 2 bolt pattern: **intended 4, built 2, named 3** — three
different numbers, all reachable
(`docs/pattern-mirror-audit-2026-09-09.md`).

The fix is one product in three places
--------------------------------------
Every level's instances compose, and all three consumers now compute the
same product of the same factors rather than three constructions that
have to be argued equal:

* `FeatureEvaluator._flatten_pattern` walks *down* to the primitive seed
  and composes the transforms coming back up, so the solid carries the
  full cross product;
* `_subtree_identifiers` includes the inner pattern's **seed** subtree,
  not just its namespace, so the names do too;
* `_decompose_identifier` peels the whole prefix chain, so each name
  predicts through every level.

**Each was independently wrong**, which is why all three are asserted
here against one part. Building four and naming three is the #302
family; naming four and predicting three is the case #302's own test
file calls out as *worse* than naming three, because a wrong prediction
binds to something.

Why the seed matters, on both sides
-----------------------------------
A pattern's own contribution is instances 1..n-1; instance 0 is the
seed and keeps its bare identifier. So "clone what the inner pattern
contributed" gives the outer pattern the (i, j>0) instances and never
the (i, 0) column — the same hole on the building side that
`RowPattern`-prefix matching left on the naming side. Both fixes reach
past the pattern to the thing it repeats.

Which tier each test belongs to
-------------------------------
Anything calling `FeatureEvaluator.evaluate()` needs OpenCASCADE and
carries **both** `@pytest.mark.occ` and an `importorskip` — the marker
selects the tier, the importorskip does the skipping, and a marker alone
skips nothing (#320). Three tests here reached the evaluator with
neither when this file first landed, putting **seven failures on the
pure-Python tier of `main`** and costing three other seats a red run they
had to rule out as not theirs. The naming assertions need no OCC and
stay on the pure tier, which is the point of separating them.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner
from kenforma.units import degree, inch

EXAMPLES = Path(__file__).parent.parent / 'examples'

#: Every shipped part whose feature tree patterns a pattern.
NESTED = {
    'mount_plate': ('mount_plate.kenforma', None),
    'bolt_stack:plate_bottom': ('bolt_stack.kenforma', 'plate_bottom'),
    'bolt_stack:plate_top': ('bolt_stack.kenforma', 'plate_top'),
    'engine_mount:plate_1': ('engine_mount.kenforma', 'plate_1'),
    'rocker_arm:base_plate': ('rocker_arm.kenforma', 'base_plate'),
}

#: The 2 × 2 the five files ask for.
HOLES = 4

#: `mount_plate`'s grid, in millimetres: the seed at (19.05, 19.05),
#: +X by 114.3 (`RowPattern`), +Y by 63.5 (`BoltPattern`).
GRID_MM = {
    'Cut1.wall': (19.05, 19.05),
    'RowPattern.instance_1.Cut1.wall': (133.35, 19.05),
    'BoltPattern.instance_1.Cut1.wall': (19.05, 82.55),
    'BoltPattern.instance_1.RowPattern.instance_1.Cut1.wall': (133.35, 82.55),
}


def _part(label):
    stem, instance = NESTED[label]
    result = KenformaRunner().run(str(EXAMPLES / stem))
    assert result.errors == [], result.errors
    if instance is None:
        return result.part
    return next(i.part for i in result.assembly.instances
                if i.name == instance)


def _walls(part):
    return sorted(f.identifier for f in part._face_registry.all_faces()
                  if f.identifier.endswith('.wall'))


def _hole_centres(part):
    """``{(x, y)}`` of every cylindrical face on the built solid, mm."""
    pytest.importorskip('OCC.Core', reason='needs the built solid')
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
    centres = set()
    for i in range(1, seen.Size() + 1):
        surface = BRepAdaptor_Surface(topods.Face(seen.FindKey(i)))
        if surface.GetType() != GeomAbs_Cylinder:
            continue
        location = surface.Cylinder().Location()
        centres.add((round(location.X(), 3), round(location.Y(), 3)))
    return centres


# ── Naming ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize('label', sorted(NESTED))
class TestEveryInstanceIsNamed:

    def test_four_walls_not_three(self, label):
        assert len(_walls(_part(label))) == HOLES

    def test_the_outer_pattern_names_the_inner_seed(self, label):
        """`BoltPattern.instance_1.Cut1.wall` — the (i, 0) column, and
        the name that was missing. It is what `_subtree_identifiers`
        reaching past `RowPattern` to `Cut1` produces."""
        assert any(w.startswith('BoltPattern.instance_1.Cut1')
                   for w in _walls(_part(label))), _walls(_part(label))

    @pytest.mark.occ
    def test_the_evaluator_no_longer_skips_anything(self, label):
        """Needs the evaluator, so it needs OpenCASCADE — the marker
        selects the tier and the importorskip does the skipping. A
        marker alone skips nothing (#320), which is exactly how this
        file went red on the pure tier for three other seats."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(_part(label))
        evaluator.evaluate()
        assert evaluator.warnings == []


class TestTheIdentifiersAreTheGrid:
    """`mount_plate` spelled out, because a count is not a placement."""

    def test_the_four_names_are_exactly_these(self):
        assert _walls(_part('mount_plate')) == sorted(GRID_MM)


# ── Against the solid ────────────────────────────────────────────────────────


@pytest.mark.occ
@pytest.mark.parametrize('label', sorted(NESTED))
def test_built_equals_named(label):
    """Four cylinders, four names. Was two against three."""
    part = _part(label)
    assert len(_hole_centres(part)) == len(_walls(part)) == HOLES


@pytest.mark.occ
class TestEachNameIsItsOwnHole:
    """A count would pass on four holes stacked on two positions, and on
    four names all predicting the seed. Neither is a 2 × 2 plate.
    """

    def test_the_solid_carries_the_grid(self):
        assert _hole_centres(_part('mount_plate')) == set(GRID_MM.values())

    @pytest.mark.parametrize('identifier', sorted(GRID_MM))
    def test_each_name_predicts_its_own_hole(self, identifier):
        """**Index by index**, including the doubly-nested one, which
        used to come back `unknown` because `_decompose_identifier`
        peeled one level and handed `RowPattern` to a per-kind
        derivation that has none.
        """
        from kenforma.drawing.binding import expected_attrs

        part = _part('mount_plate')
        attrs = expected_attrs(part.named_face(identifier), part)
        assert attrs.get('kind') == 'cylinder', attrs.get('reason')
        x, y = GRID_MM[identifier]
        assert (round(attrs['point'][0], 3),
                round(attrs['point'][1], 3)) == (x, y)

    def test_the_predictions_are_four_distinct_holes(self):
        """Guards the guard: four names each predicting the same place
        would satisfy every per-name assertion above."""
        from kenforma.drawing.binding import expected_attrs

        part = _part('mount_plate')
        seen = {
            (round(expected_attrs(part.named_face(i), part)['point'][0], 3),
             round(expected_attrs(part.named_face(i), part)['point'][1], 3))
            for i in GRID_MM
        }
        assert seen == set(GRID_MM.values())


# ── What still cannot be built now refuses by name ──────────────────────────


def _plate_with(part_builder):
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem

    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='nest', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * inch, 0 * inch), (6 * inch, 0 * inch),
                     (6 * inch, 4 * inch), (0 * inch, 4 * inch)])
        return sk

    plate = part.extrude(outline, depth=0.5 * inch, name='Plate')
    part_builder(part, plate)
    return part


class TestAPatternOfSomethingUnbuildableRaises:
    """**Andrew's warn-versus-raise question, answered the conservative
    way for nested trees only** (the lead, 2026-09-09).

    A pattern whose seed chain does not end at a buildable primitive
    would place instances that are not there. It now raises
    `FeatureBuildError` naming the feature, rather than warning and
    exporting a part with some of its holes. Half a bolt circle leaving
    for a vendor without complaint is the failure this replaces, and it
    is the same reasoning as the K1 ruling on a rounding that cannot
    build.

    A pattern of a boolean (still unbuilt) is the remaining case this
    class pins. A pattern of a mirror now builds: the mirror caches
    its reflected seed, so `_flatten_pattern` finds a shape. A
    pattern of a loft builds too — loft caches its ThruSections
    solid the same way an extrude does. A shell is a modifier of
    the current solid, not a seed a pattern can place.
    """

    @pytest.mark.occ
    def test_a_pattern_of_a_boolean_raises_and_names_it(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureBuildError
        from kenforma.part import FeatureNode

        def build(part, plate):
            top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

            @part.sketch(top, name='boss_sk')
            def boss_sk(sk):
                sk.polyline([(1 * inch, 1 * inch), (2 * inch, 1 * inch),
                             (2 * inch, 2 * inch), (1 * inch, 2 * inch)])
                return sk

            boss = part.extrude(boss_sk, depth=0.5 * inch, name='Boss')
            joined = part._register_feature(FeatureNode(
                name='Join', kind='union',
                params={'bodies': [boss.name]},
                children=[boss],
            ))
            part.pattern_linear(joined, direction='+Y', spacing=1 * inch,
                                count=3, name='UnionRow')

        part = _plate_with(build)
        from kenforma.export.step import FeatureEvaluator

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert 'union' in message, message

    def test_a_pattern_of_a_mirror_names_the_copies(self):
        def build(part, plate):
            top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

            @part.sketch(top, name='boss_sk')
            def boss_sk(sk):
                sk.polyline([(1 * inch, 1 * inch), (2 * inch, 1 * inch),
                             (2 * inch, 2 * inch), (1 * inch, 2 * inch)])
                return sk

            boss = part.extrude(boss_sk, depth=0.5 * inch, name='Boss')
            mirrored = part.mirror(boss, plane=part.YZ_plane, name='Mir')
            part.pattern_linear(mirrored, direction='+Y', spacing=1 * inch,
                                count=3, name='MirRow')

        part = _plate_with(build)
        names = {f.identifier for f in part._face_registry.all_faces()}
        assert 'Mir.Boss.top' in names
        assert 'MirRow.instance_1.Mir.Boss.top' in names
        assert 'MirRow.instance_2.Mir.Boss.top' in names


class TestAMirrorOfAPatternBuilds:
    """The other order. A mirror of a pattern flattens the pattern
    and reflects every instance, including the seed, so the names
    include ``MirOfRow.Boss.top`` as well as
    ``MirOfRow.BossRow.instance_1.Boss.top``.
    """

    def _part(self):
        def build(part, plate):
            top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

            @part.sketch(top, name='boss_sk')
            def boss_sk(sk):
                sk.polyline([(1 * inch, 1 * inch), (2 * inch, 1 * inch),
                             (2 * inch, 2 * inch), (1 * inch, 2 * inch)])
                return sk

            boss = part.extrude(boss_sk, depth=0.5 * inch, name='Boss')
            row = part.pattern_linear(boss, direction='+X',
                                      spacing=1.5 * inch, count=2,
                                      name='BossRow')
            part.mirror(row, plane=part.YZ_plane, name='MirOfRow')

        return _plate_with(build)

    @pytest.mark.occ
    def test_it_exports(self):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        FeatureEvaluator(self._part()).evaluate()

    def test_it_names_the_seed_and_the_instance(self):
        names = {f.identifier
                 for f in self._part()._face_registry.all_faces()}
        assert 'MirOfRow.Boss.top' in names
        assert 'MirOfRow.BossRow.instance_1.Boss.top' in names

    def test_the_pattern_underneath_is_unaffected(self):
        names = {f.identifier
                 for f in self._part()._face_registry.all_faces()}
        assert 'BossRow.instance_1.Boss.top' in names
