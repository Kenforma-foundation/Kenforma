"""
tests/test_ui_feature_dag.py
============================
The feature DAG, read from the Part the runner already built.

No Qt. The panel is a thin shell over ``kenforma.ui.feature_dag``;
these tests are the claim that the graph is the one on
``Part.features`` — ``FeatureNode.children`` plus the geometry-hash
reference keys — and not a second parent/child scheme.

The fixture is a small slab with a hole and a linear pattern of that
hole: two sketches, an extrude, a cut, a pattern. That is enough to
see both a one-edge chain (sketch → solid) and a two-edge chain
(sketch → cut → pattern).
"""

from __future__ import annotations

import pytest

from kenforma.geometry.hashing import referenced_feature_names
from kenforma.part import Material, Part
from kenforma.ui.feature_dag import FeatureDag, feature_dag
from kenforma.units import UnitSystem, degree, inch


def _part(name: str = 'bracket') -> Part:
    return Part(name=name, units=UnitSystem(length=inch, angle=degree),
                material=Material.aluminum())


def _slab_with_pattern(name: str = 'bracket') -> Part:
    part = _part(name)

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(profile, depth=0.5 * inch, name='Boss1')

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        centre = sk.point(1 * inch, 0.5 * inch, name='hole_centre')
        sk.circle(center=centre, radius=0.1 * inch)
        return sk
    cut = part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    part.pattern_linear(cut, direction='+X', spacing=0.4 * inch,
                        count=2, name='Holes')
    return part


@pytest.fixture
def part():
    return _slab_with_pattern()


@pytest.fixture
def dag(part):
    return feature_dag(part)


# ── Shape of the graph ────────────────────────────────────────────────────────

class TestTheFixtureDag:
    """The small part this panel exists to show."""

    def test_every_feature_is_a_node_in_build_order(self, part, dag):
        assert dag.names() == tuple(f.name for f in part.features)
        assert [n.index for n in dag.nodes] == list(range(len(part.features)))

    def test_the_extrude_uses_its_sketch(self, dag):
        assert dag.node('Boss1').uses == ('profile',)
        assert ('profile', 'Boss1') in dag.edges

    def test_the_cut_uses_its_sketch(self, dag):
        assert dag.node('Cut1').uses == ('hole',)
        assert ('hole', 'Cut1') in dag.edges

    def test_the_pattern_uses_the_cut(self, dag):
        """``FeatureNode.children`` and ``params['feature']`` name the
        same seed; the graph lists it once."""
        assert dag.node('Holes').uses == ('Cut1',)
        assert ('Cut1', 'Holes') in dag.edges

    def test_sketches_do_not_name_another_feature(self, dag):
        assert dag.node('profile').uses == ()
        assert dag.node('hole').uses == ()

    def test_used_by_is_the_inverse_of_uses(self, dag):
        assert dag.node('profile').used_by == ('Boss1',)
        assert dag.node('hole').used_by == ('Cut1',)
        assert dag.node('Cut1').used_by == ('Holes',)
        assert dag.node('Holes').used_by == ()

    def test_roots_are_the_sketches(self, dag):
        assert [n.name for n in dag.roots()] == ['profile', 'hole']

    def test_dependents_walk_build_order(self, dag):
        assert [n.name for n in dag.dependents('hole')] == ['Cut1']
        assert [n.name for n in dag.dependents('Cut1')] == ['Holes']

    def test_edge_labels_are_used_then_user(self, dag):
        assert 'profile → Boss1' in dag.edge_labels()
        assert 'hole → Cut1' in dag.edge_labels()
        assert 'Cut1 → Holes' in dag.edge_labels()

    def test_the_part_name_is_carried(self, dag):
        assert dag.part_name == 'bracket'

    def test_len_is_the_feature_count(self, part, dag):
        assert len(dag) == len(part.features)


class TestAMissingName:
    def test_node_raises_for_an_unknown_feature(self, dag):
        with pytest.raises(KeyError):
            dag.node('no-such-feature')


class TestAnEmptyPart:
    def test_there_are_no_nodes_and_no_edges(self):
        dag = feature_dag(_part('empty'))
        assert dag.nodes == ()
        assert dag.edges == ()
        assert dag.roots() == ()
        assert dag.edge_labels() == ()


class TestABooleanDiamond:
    """``union`` records its inputs on ``FeatureNode.children`` and in
    ``params['bodies']``. Either would be enough; both must not
    duplicate the edge."""

    def test_the_join_uses_both_bosses_once(self):
        part = _part('join')

        @part.sketch(part.XY_plane, name='a')
        def a(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)])
            return sk
        boss_a = part.extrude(a, depth=0.5 * inch, name='BossA')

        @part.sketch(part.XY_plane, name='b')
        def b(sk):
            sk.polyline([(1 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 1 * inch), (1 * inch, 1 * inch)])
            return sk
        boss_b = part.extrude(b, depth=0.5 * inch, name='BossB')
        part.union(boss_a, boss_b, name='Join')

        dag = feature_dag(part)
        assert dag.node('Join').uses == ('BossA', 'BossB')
        assert dag.edges.count(('BossA', 'Join')) == 1
        assert dag.edges.count(('BossB', 'Join')) == 1
        assert set(dag.node('BossA').used_by) == {'Join'}
        assert set(dag.node('BossB').used_by) == {'Join'}


class TestAFilletUsesTheFaceItRounds:
    """A fillet stores a face selector, not a feature name. The DAG
    resolves it through the face registry's ``created_by`` — the same
    field the hash already treats as the face's origin."""

    def test_the_round_uses_the_boss(self):
        part = _part('round')

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 1 * inch), (0 * inch, 1 * inch)])
            return sk
        part.extrude(outline, depth=0.5 * inch, name='Boss1')
        part.fillet('Boss1.top', radius=0.05 * inch, name='Round')

        dag = feature_dag(part)
        assert dag.node('Round').uses == ('Boss1',)
        assert ('Boss1', 'Round') in dag.edges


class TestTheHashReferenceKeysAreTheSource:
    """A cut's sketch name is a geometry-hash reference key. Reading
    that list here, rather than a second key table, is the contract."""

    def test_an_extrude_names_its_sketch(self, part):
        boss = part.get_feature('Boss1')
        assert 'profile' in referenced_feature_names(boss)

    def test_a_pattern_names_its_seed(self, part):
        holes = part.get_feature('Holes')
        assert referenced_feature_names(holes) == ('Cut1',)

    def test_a_sketch_does_not_name_itself(self, part):
        """``params['sketch']`` holds the Sketch object; its name is
        the feature. That is not an edge."""
        sketch = part.get_feature('profile')
        assert referenced_feature_names(sketch) == ()


class TestUnknownNamesAreDropped:
    def test_a_placeholder_is_not_an_edge(self):
        part = _part('ghost')

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            sk.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                         (1 * inch, 1 * inch), (0 * inch, 1 * inch)])
            return sk
        part.extrude(profile, depth=0.5 * inch, name='Boss1')
        boss = part.get_feature('Boss1')
        boss.params['sketch'] = 'unknown'
        dag = feature_dag(part)
        assert dag.node('Boss1').uses == ()
        assert dag.edges == ()


class TestTheDagType:
    def test_an_empty_dag_has_no_part_name(self):
        from kenforma.ui.feature_dag import empty_dag
        dag = empty_dag()
        assert dag == FeatureDag(part_name='', nodes=(), edges=())
