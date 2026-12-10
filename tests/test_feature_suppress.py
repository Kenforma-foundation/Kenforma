"""Suppress / unsuppress: names, sources, hashes, and the empty solid.

Volume rows live in ``tests/test_active_feature_brep.py`` (occ).
"""

from __future__ import annotations

import copy
import pickle

import pytest

from kenforma.part import FeatureNode, Material, Part
from kenforma.part.active import (
    active_feature_nodes,
    feature_sources,
    has_active_solid,
    no_active_solid_error,
    rebuild_notices,
    skipped_dependents,
    source_run,
)
from kenforma.part.feature_names import FeatureNameError
from kenforma.units import UnitSystem, degree, mm


def _part(name='box'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _sketch(part, name, origin=(0.0, 0.0), size=(10.0, 10.0)):
    x0, y0 = origin
    w, h = size

    @part.sketch(part.XY_plane, name=name)
    def profile(sk, x0=x0, y0=y0, w=w, h=h):
        sk.polyline([
            (x0 * mm, y0 * mm),
            ((x0 + w) * mm, y0 * mm),
            ((x0 + w) * mm, (y0 + h) * mm),
            (x0 * mm, (y0 + h) * mm),
        ])
        return sk

    return profile


def _extrude(part, sketch_name, origin, size, depth, feature_name=None):
    profile = _sketch(part, sketch_name, origin, size)
    kwargs = {}
    if feature_name is not None:
        kwargs['name'] = feature_name
    return part.extrude(profile, depth=depth * mm, **kwargs)


def _circle(part, name, centre=(5.0, 5.0), radius=5.0):
    cx, cy = centre

    @part.sketch(part.XY_plane, name=name)
    def profile(sk, cx=cx, cy=cy, radius=radius):
        o = sk.point(cx * mm, cy * mm, name='O')
        sk.circle(o, radius=radius * mm, name='C')
        return sk

    return profile


def _notices(part):
    return rebuild_notices(part)


class TestNames:
    def test_program_suppress_of_an_unknown_name_raises_at_the_call(self):
        part = _part()
        _extrude(part, 'A', (0, 0), (10, 10), 10, 'Boss1')
        undo = len(part._undo_stack)
        with pytest.raises(FeatureNameError) as exc:
            part.suppress('Nope')
        assert str(exc.value) == "No feature is named 'Nope'."
        with pytest.raises(FeatureNameError) as exc:
            part.unsuppress('Nope')
        assert str(exc.value) == "No feature is named 'Nope'."
        assert part._pending_suppress == []
        assert len(part._undo_stack) == undo
        assert part.get_feature('Boss1').suppressed is False

    def test_duplicate_bare_name_uses_ambiguous_name_message(self):
        part = _part()
        _extrude(part, 'A', (0, 0), (10, 10), 5, 'Rib')
        _extrude(part, 'B', (30, 0), (10, 10), 5, 'Rib')
        undo = len(part._undo_stack)
        with pytest.raises(FeatureNameError) as exc:
            part.suppress('Rib')
        assert str(exc.value) == (
            "Feature name 'Rib' is ambiguous. Name the occurrence: "
            "'Rib' (extrude), 'Rib.occ_2' (extrude)."
        )
        assert len(part._undo_stack) == undo
        assert all(not node.suppressed for node in part.features)

    def test_occurrence_stem_is_accepted(self):
        part = _part()
        first = _extrude(part, 'A', (0, 0), (10, 10), 5, 'Rib')
        second = _extrude(part, 'B', (30, 0), (10, 10), 5, 'Rib')
        part.suppress('Rib.occ_2')
        assert first.suppressed is False
        assert second.suppressed is True

    def test_suppress_shared_name_suppresses_the_extrude(self):
        part = _part()
        profile = _sketch(part, 'Base')
        extrude = part.extrude(profile, depth=5 * mm, name='Base')
        sketch = next(
            node for node in part.features
            if node.kind == 'sketch' and node.name == 'Base')
        part.suppress('Base')
        assert extrude.suppressed is True
        assert sketch.suppressed is False

    def test_a_pending_name_claimed_later_raises_and_pushes_nothing(self):
        part = _part()
        profile = _sketch(part, 'profile')()
        undo = len(part._undo_stack)
        with source_run():
            part.suppress('Boss1')
            assert part._pending_suppress == ['Boss1']
            with pytest.raises(FeatureNameError) as exc:
                part.extrude(profile, depth=5 * mm, name='Boss1')
        assert str(exc.value) == "Suppress 'Boss1' after the feature is defined."
        assert len(part._undo_stack) == undo
        assert all(not node.suppressed for node in part.features)
        assert not any(node.name == 'Boss1' for node in part.features)

    def test_runner_raises_for_a_name_still_pending(self, tmp_path):
        from kenforma.runner import KenformaRunner

        path = tmp_path / 'pending.kenforma'
        path.write_text(
            'from kenforma.part import Part\n'
            'part = Part(name="pending")\n'
            'part.suppress("Nope")\n',
            encoding='utf-8',
        )
        result = KenformaRunner().run(str(path))
        assert result.success is False
        assert result.errors == ["No feature is named 'Nope'."]


class TestSources:
    def _boss(self):
        part = _part()
        boss = _extrude(part, 'pad', (0, 0), (10, 10), 10, 'Boss')
        return part, boss

    def test_sketch_source_face(self):
        part, boss = self._boss()
        plane = part.plane_from_face('Boss.top', name='OnTop')
        @part.sketch(plane, name='Profile')
        def profile(sk):
            sk.polyline([
                (1 * mm, 1 * mm), (4 * mm, 1 * mm),
                (4 * mm, 4 * mm), (1 * mm, 4 * mm),
            ])
            return sk
        profile()
        sketch = part.get_feature('Profile')
        assert boss in feature_sources(sketch, part.features)
        part.suppress(boss)
        assert sketch not in active_feature_nodes(part)
        assert "Feature 'Profile' skipped: its source 'Boss' is suppressed" in _notices(part)

    def test_extrude_and_cut_up_to(self):
        part, boss = self._boss()
        other = _extrude(part, 'other', (30, 0), (10, 10), 10, 'Lid')
        other.params['up_to'] = 'Boss.top'
        assert boss in feature_sources(other, part.features)
        cut = part.cut_extrude(
            _sketch(part, 'hole', (1, 1), (2, 2)),
            depth=10 * mm, up_to='Boss.top', name='Cut1')
        assert boss in feature_sources(cut, part.features)

    def test_fillet_selectors(self):
        part, boss = self._boss()
        fillet = part.fillet('Boss.top.edge_0', radius=1 * mm, name='Round')
        assert boss in feature_sources(fillet, part.features)
        assert any(
            'Boss.top.edge_0' in str(fillet.params.get('selectors'))
            for _ in (0,)
        )

    def test_draft_faces_and_neutral(self):
        part, boss = self._boss()
        draft = part.draft(
            'Boss.side_0', 2 * degree, neutral='Boss.bottom', name='Taper')
        sources = feature_sources(draft, part.features)
        assert boss in sources

    def test_shell_openings(self):
        part, boss = self._boss()
        shell = part.shell(2 * mm, openings='Boss.top', name='Tray')
        assert boss in feature_sources(shell, part.features)

    def test_loft_sketches(self):
        part = _part()
        start = _circle(part, 'start', (0, 0), 5)
        @part.sketch(part.offset_plane(part.XY_plane, offset=20 * mm), name='end')
        def end(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=3 * mm, name='C')
            return sk
        loft = part.loft(start, end, name='Duct')
        sources = feature_sources(loft, part.features)
        names = {node.name for node in sources}
        assert 'start' in names and 'end' in names

    def test_suppressed_spine_skips_sweep_and_cut_sweep(self):
        part = _part('sweep')

        @part.sketch(part.XY_plane, name='path')
        def path(sk):
            o = sk.point(0 * mm, 0 * mm, name='C')
            sk.arc(o, radius=10 * mm, start_angle=0 * degree,
                   sweep_angle=90 * degree, name='spine')
            return sk

        @part.sketch(part.XZ_plane, name='profile')
        def profile(sk):
            o = sk.point(10 * mm, 0 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='pipe')
            return sk

        sweep = part.sweep(profile, spine=path, name='Sweep1')
        path_node = part.get_feature('path')
        assert path_node in feature_sources(sweep, part.features)
        part.suppress(path_node)
        assert sweep not in active_feature_nodes(part)
        assert any('Sweep1' in line and 'path' in line for line in _notices(part))

        part2 = _part('cut_sweep')

        @part2.sketch(part2.XY_plane, name='path')
        def path2(sk):
            o = sk.point(0 * mm, 0 * mm, name='C')
            sk.arc(o, radius=10 * mm, start_angle=0 * degree,
                   sweep_angle=90 * degree, name='spine')
            return sk

        @part2.sketch(part2.XZ_plane, name='profile')
        def profile2(sk):
            o = sk.point(10 * mm, 0 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='pipe')
            return sk

        _extrude(part2, 'stock', (0, 0), (30, 30), 20, 'Stock')
        section = profile2()
        cut = part2.cut_sweep(
            section, section, length=10 * mm, spine=path2,
            name='CutSweep1')
        assert part2.get_feature('path') in feature_sources(cut, part2.features)
        part2.suppress(part2.get_feature('path'))
        assert cut not in active_feature_nodes(part2)

    def test_feature_sources_sees_every_reference_argument(self):
        """A param that resolves to a feature must come back out."""
        part, boss = self._boss()
        rib = _extrude(part, 'rib', (40, 0), (10, 10), 8, 'Rib')
        built = [
            part.fillet('Boss.top.edge_0', radius=1 * mm, name='Fillet1'),
            part.chamfer('Rib.top.edge_0', distance=1 * mm, name='Chamfer1'),
            part.draft('Boss.side_0', 2 * degree,
                       neutral='Boss.bottom', name='Draft1'),
            part.shell(1 * mm, openings='Rib.top', name='Shell1'),
        ]
        plane = part.plane_from_face('Boss.top')
        @part.sketch(plane, name='OnFace')
        def on_face(sk):
            sk.polyline([
                (1 * mm, 1 * mm), (3 * mm, 1 * mm),
                (3 * mm, 3 * mm), (1 * mm, 3 * mm),
            ])
            return sk
        on_face()
        built.append(part.get_feature('OnFace'))
        start = _circle(part, 'loft_a', (0, 0), 4)
        @part.sketch(part.offset_plane(part.XY_plane, offset=15 * mm),
                     name='loft_b')
        def loft_b(sk):
            o = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(o, radius=2 * mm, name='C')
            return sk
        built.append(part.loft(start, loft_b, name='Loft1'))
        for node in built:
            sources = feature_sources(node, part.features)
            for value in (node.params or {}).values():
                for owner in _resolved(value, part.features):
                    assert owner in sources, (node.kind, owner.name)
        assert boss in feature_sources(part.get_feature('OnFace'), part.features)
        assert rib in feature_sources(
            next(node for node in built if node.name == 'Chamfer1'),
            part.features)

    def test_mirror_about_boss_top_skips_when_boss_is_suppressed(self):
        part = _part('mirror')
        boss = _extrude(part, 'boss', (0, 0), (10, 10), 10, 'Boss')
        rib = _extrude(part, 'rib', (30, 0), (8, 8), 6, 'Rib')
        plane = part.plane_from_face('Boss.top')
        mir = part.mirror(rib, plane, name='Mir1')
        assert mir.plane_source_face == 'Boss.top'
        assert 'Boss.top' not in str(mir.params.get('plane_source_face', ''))
        assert mir.params.get('plane_source_face', None) is None or (
            'plane_source_face' not in mir.params)
        part.suppress(boss)
        active = active_feature_nodes(part)
        assert rib in active
        assert mir not in active
        assert _notices(part) == [
            "Feature 'Mir1' skipped: its source 'Boss' is suppressed",
        ]

    def test_mirror_plane_source_face_leaves_the_hash_unchanged(self):
        from kenforma.geometry.hashing import (
            GEOMETRY_HASH_VERSION, feature_geometry_hash, part_geometry_hash,
        )

        assert GEOMETRY_HASH_VERSION == 1
        part = _part('hash')
        _extrude(part, 'boss', (0, 0), (10, 10), 10, 'Boss')
        rib = _extrude(part, 'rib', (30, 0), (8, 8), 6, 'Rib')
        plane = part.plane_from_face('Boss.top')
        mir = part.mirror(rib, plane, name='Mir1')
        before = feature_geometry_hash(mir, part)
        whole = part_geometry_hash(part)
        assert mir.plane_source_face == 'Boss.top'
        assert 'plane_source_face' not in mir.params
        cleared = copy.copy(mir)
        cleared.plane_source_face = None
        assert feature_geometry_hash(cleared, part) == before
        assert part_geometry_hash(part) == whole

    def test_mirror_plane_source_face_survives_copy_pickle_and_undo(self):
        part = _part('keep')
        _extrude(part, 'boss', (0, 0), (10, 10), 10, 'Boss')
        rib = _extrude(part, 'rib', (30, 0), (8, 8), 6, 'Rib')
        plane = part.plane_from_face('Boss.top')
        mir = part.mirror(rib, plane, name='Mir1')
        assert mir.plane_source_face == 'Boss.top'
        assert copy.copy(mir).plane_source_face == 'Boss.top'
        assert copy.deepcopy(mir).plane_source_face == 'Boss.top'
        assert pickle.loads(pickle.dumps(mir)).plane_source_face == 'Boss.top'
        fresh = FeatureNode('Old', 'mirror', {'plane': 'XY'})
        assert fresh.plane_source_face is None
        assert 'plane_source_face' not in mir.to_dict()
        part.suppress(rib)
        assert part.undo() is True
        restored = part.get_feature('Mir1')
        assert restored.plane_source_face == 'Boss.top'
        assert part.independent_copy().get_feature('Mir1').plane_source_face == (
            'Boss.top')

    def test_boolean_operands_use_children_when_names_repeat(self):
        part = _part('ribs')
        first = _extrude(part, 'a', (0, 0), (10, 10), 10, 'Rib')
        second = _extrude(part, 'b', (40, 0), (10, 10), 10, 'Rib')
        base = _extrude(part, 'c', (0, 40), (10, 10), 10, 'Base')
        diff = part.difference(base, second, name='Diff1')
        assert diff.children[1] is second
        part.suppress(first)
        active = active_feature_nodes(part)
        assert second in active
        assert diff in active
        assert first not in active


def _resolved(value, feats):
    from kenforma.part.active import _resolve_value
    return _resolve_value(value, feats)


class TestChainAndEmpty:
    def test_fillet_on_a_skipped_pattern_face_does_not_raise(self):
        from kenforma.geometry.hashing import part_geometry_hash

        def build(*, suppress: bool):
            part = _part('chain')
            boss = _extrude(part, 'boss', (0, 0), (20, 20), 10, 'Boss1')
            if suppress:
                part.suppress(boss)
            plane = part.plane_from_face('Boss1.top')
            @part.sketch(plane, name='Profile')
            def profile(sk):
                sk.polyline([
                    (2 * mm, 2 * mm), (6 * mm, 2 * mm),
                    (6 * mm, 6 * mm), (2 * mm, 6 * mm),
                ])
                return sk
            cut = part.cut_extrude(profile, depth=5 * mm, name='Cut1')
            part.pattern_linear(
                cut, direction='+X', spacing=8 * mm, count=2, name='Pat1')
            reg = part._registration_registry
            face = next(
                item.identifier for item in reg.all_faces()
                if item.identifier.startswith('Pat1'))
            part.fillet(face, radius=0.5 * mm, name='Fillet1')
            if suppress:
                part.unsuppress(boss)
            return part

        original = build(suppress=False)
        again = build(suppress=True)
        assert part_geometry_hash(again) == part_geometry_hash(original)

    def test_chain_names_each_direct_source_once(self):
        part = _part('chain')
        boss = _extrude(part, 'boss', (0, 0), (30, 20), 10, 'Boss1')
        plane = part.plane_from_face('Boss1.top')
        @part.sketch(plane, name='Profile')
        def profile(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (8 * mm, 2 * mm),
                (8 * mm, 8 * mm), (2 * mm, 8 * mm),
            ])
            return sk
        cut = part.cut_extrude(profile, depth=4 * mm, name='Cut1')
        part.pattern_linear(
            cut, direction='+X', spacing=10 * mm, count=2, name='Pat1')
        reg = part._registration_registry
        face = next(
            item.identifier for item in reg.all_faces()
            if 'Pat1' in item.identifier)
        part.fillet(face, radius=0.4 * mm, name='Fillet1')
        # Register the fillet while Pat1 is skipped: suppress first,
        # then the same fillet call must not KeyError. The chain
        # above registered before the suppress, which is the other
        # order. Rebuild the skipped registration here.
        part.suppress(boss)
        assert _notices(part) == [
            "Feature 'Profile' skipped: its source 'Boss1' is suppressed",
            "Feature 'Cut1' skipped: its source 'Profile' is skipped",
            "Feature 'Pat1' skipped: its source 'Cut1' is skipped",
            "Feature 'Fillet1' skipped: its source 'Pat1' is skipped",
        ]
        from kenforma.geometry.hashing import part_geometry_hash
        before = part_geometry_hash(part)
        part.unsuppress(boss)
        assert part.get_feature('Fillet1').suppressed is False
        assert part.get_feature('Profile').suppressed is False
        assert has_active_solid(part) is True
        # Suppress then unsuppress is the same bytes as the flagged
        # node with the flag clear. Compare against a twin.
        twin = _part('chain2')
        _extrude(twin, 'boss', (0, 0), (30, 20), 10, 'Boss1')
        # The twin is not a byte match for a part that also has the
        # chain. The unsuppressed part hash equals the hash taken
        # after the flag is clear, which is `before` only if the
        # flag is not in the digest of dependents. Dependents stay
        # unsuppressed, so the part hash moves when Boss1's flag
        # clears and returns when we suppress again.
        assert part_geometry_hash(part) != before
        part.suppress(boss)
        assert part_geometry_hash(part) == before
        part.unsuppress(boss)

    def test_standing_boss0_is_not_nothing_to_cut(self):
        part = _part('two')
        _extrude(part, 'b0', (0, 0), (10, 10), 10, 'Boss0')
        boss = _extrude(part, 'b1', (40, 0), (20, 20), 10, 'Boss1')
        plane = part.plane_from_face('Boss1.top')
        @part.sketch(plane, name='Profile')
        def profile(sk):
            sk.polyline([
                (2 * mm, 2 * mm), (6 * mm, 2 * mm),
                (6 * mm, 6 * mm), (2 * mm, 6 * mm),
            ])
            return sk
        part.cut_extrude(profile, depth=4 * mm, name='Cut1')
        part.suppress(boss)
        assert has_active_solid(part) is True
        text = _notices(part)
        assert "Feature 'Cut1' skipped: its source 'Profile' is skipped" in text
        assert not any('nothing to cut' in line for line in text)

    def test_nothing_to_cut_when_the_sketch_is_on_a_datum(self):
        part = _part('datum')
        boss = _extrude(part, 'boss', (0, 0), (20, 20), 10, 'Boss1')
        cut = part.cut_extrude(
            _sketch(part, 'hole', (2, 2), (4, 4)),
            depth=10 * mm, name='Cut1')
        part.suppress(boss)
        assert cut not in active_feature_nodes(part)
        assert (
            "Feature 'Cut1' skipped: nothing to cut: 'Boss1' is suppressed"
            in _notices(part)
        )
        assert has_active_solid(part) is False
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'Boss1' is suppressed"
        )

    def test_bracket_with_only_flange_profile_suppressed(self):
        from tests.test_active_feature_brep import _bracket

        part = _bracket()
        part.suppress(part.get_feature('flange_profile'))
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'flange_profile' is suppressed"
        )
        assert has_active_solid(part) is False

    def test_two_suppressed_names_join_with_a_comma(self):
        part = _part('two_names')
        _extrude(part, 'a', (0, 0), (10, 10), 10, 'A')
        _extrude(part, 'b', (30, 0), (10, 10), 10, 'B')
        part.suppress(part.get_feature('A'))
        part.suppress(part.get_feature('B'))
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'A', 'B' are suppressed"
        )

    def test_no_active_solid_caps_at_three_names(self):
        part = _part('cap')
        for index, name in enumerate(('A', 'B', 'C', 'D', 'E')):
            _extrude(part, f's{index}', (index * 20.0, 0), (10, 10), 10, name)
        for name in ('A', 'B', 'C', 'D', 'E'):
            part.suppress(part.get_feature(name))
        assert str(no_active_solid_error(part)) == (
            "no active solid: 'A', 'B', 'C' and 2 more are suppressed"
        )

    def test_empty_part_with_no_bar(self):
        part = _part('empty')
        assert str(no_active_solid_error(part)) == (
            'no active solid: the part has no features'
        )
        assert 'bar' not in str(no_active_solid_error(part))

    def test_string_form_and_node_form_hash_the_same(self):
        from kenforma.geometry.hashing import part_geometry_hash

        def build():
            part = _part('same')
            return part, _extrude(part, 'a', (0, 0), (10, 10), 10, 'Boss1')

        left, left_boss = build()
        right, right_boss = build()
        left.suppress(left_boss)
        with source_run():
            right.suppress('Boss1')
        assert part_geometry_hash(left) == part_geometry_hash(right)
        left.unsuppress(left_boss)
        with source_run():
            right.unsuppress('Boss1')
        plain, _node = build()
        assert part_geometry_hash(left) == part_geometry_hash(plain)
        assert right_boss.suppressed is False


def _single_body_union(part):
    """A union of one body, then a pattern of that union.

    ``Part.union`` refuses fewer than two bodies. This is the
    unbuildable tree ``test_a_pattern_of_a_boolean_raises_and_names_it``
    builds, registered the same way, so the walk can be pinned
    without the evaluator.
    """
    boss = _extrude(part, 'boss_sk', (0, 0), (10, 10), 10, 'Boss')
    joined = part._register_feature(FeatureNode(
        name='Join',
        kind='union',
        params={'bodies': [boss.name]},
        children=[boss],
    ))
    row = part.pattern_linear(
        joined, direction='+Y', spacing=10 * mm, count=3, name='UnionRow')
    return boss, joined, row


class TestSingleBodyUnionStaysActive:
    def test_nothing_suppressed_keeps_the_union_and_its_pattern(self):
        part = _part('one_body')
        _single_body_union(part)
        assert skipped_dependents(part) == []
        assert rebuild_notices(part) == []
        assert active_feature_nodes(part) == list(part.features)

    def test_suppressing_boss_skips_join_then_the_pattern(self):
        part = _part('one_body')
        boss, joined, row = _single_body_union(part)
        part.suppress(boss)
        assert joined not in active_feature_nodes(part)
        assert row not in active_feature_nodes(part)
        assert skipped_dependents(part) == [
            (joined, "its body 'Boss' is suppressed"),
            (row, "its source 'Join' is skipped"),
        ]
        assert rebuild_notices(part) == [
            "Feature 'Join' skipped: its body 'Boss' is suppressed",
            "Feature 'UnionRow' skipped: its source 'Join' is skipped",
        ]
