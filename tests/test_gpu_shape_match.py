"""
tests/test_gpu_shape_match.py
=============================
The CAD-instancing fingerprint and the Bauer/Li update-policy stub.

Nothing here needs a GPU or a display. The matcher groups instances that
can share a BLAS; the policy names reuse / refit / rebuild. Neither
renders. See ``docs/performance-hybrid-bvh-instancing-2026-09-13.md``.
"""

from __future__ import annotations

import types

import pytest

from kenforma.gpu import shape_match as sm


def _inst(key, slot_hash=None):
    part = types.SimpleNamespace(geometry_hash=slot_hash if slot_hash is not None
                                 else key)
    return types.SimpleNamespace(part=part)


class TestFingerprints:

    def test_a_stored_geometry_hash_wins(self):
        part = types.SimpleNamespace(geometry_hash='sha256:aaa')
        assert sm.instance_shape_key(part) == 'hash:sha256:aaa'

    def test_compiled_text_wins_over_the_hash(self):
        """The compiler's share key is the emitted body. Two Parts that
        hash differently but emit the same GLSL still share a BLAS."""
        part = types.SimpleNamespace(geometry_hash='sha256:aaa')
        a = sm.instance_shape_key(part, compiled_text='float sdf_scene...')
        b = sm.instance_shape_key(
            types.SimpleNamespace(geometry_hash='sha256:bbb'),
            compiled_text='float sdf_scene...')
        assert a == b
        assert a.startswith('text:')

    def test_identity_is_last_resort(self):
        part = types.SimpleNamespace()
        assert sm.instance_shape_key(part) == f'id:{id(part)}'

    def test_an_empty_hash_is_not_a_fingerprint(self):
        part = types.SimpleNamespace(geometry_hash='')
        assert sm.instance_shape_key(part) == f'id:{id(part)}'


class TestGrouping:

    def test_a_thousand_copies_of_one_shape_are_one_bucket(self):
        """The 1k-bracket scene: one BLAS, a thousand TLAS leaves."""
        insts = [_inst('bracket') for _ in range(1000)]
        report = sm.match_instance_shapes(insts)
        assert report.instance_count == 1000
        assert report.unique_shapes == 1
        assert report.instance_ratio == 1000.0
        assert report.shared_instance_count == 1000
        assert report.buckets[0].is_shared

    def test_two_shapes_stay_two_buckets(self):
        insts = [_inst('bracket'), _inst('engine'), _inst('bracket')]
        report = sm.match_instance_shapes(insts)
        assert report.unique_shapes == 2
        assert report.instance_ratio == pytest.approx(1.5)
        assert report.buckets[0].instance_indices == (0, 2)
        assert report.buckets[1].instance_indices == (1,)

    def test_a_partless_slot_is_skipped(self):
        insts = [
            _inst('a'),
            types.SimpleNamespace(part=None),
            _inst('a'),
        ]
        report = sm.match_instance_shapes(insts)
        assert report.instance_count == 2
        assert report.buckets[0].instance_indices == (0, 2)

    def test_compiled_text_collapses_distinct_objects(self):
        insts = [_inst('left'), _inst('right')]
        texts = {0: 'same body', 1: 'same body'}
        report = sm.match_instance_shapes(insts, compiled_texts=texts)
        assert report.unique_shapes == 1
        assert report.buckets[0].instance_count == 2

    def test_empty_is_zero_not_nan(self):
        report = sm.match_instance_shapes([])
        assert report.instance_count == 0
        assert report.unique_shapes == 0
        assert report.instance_ratio == 0.0


class TestUpdatePolicy:
    """Steal the policy, not the film path tracer."""

    def test_unchanged_is_reuse(self):
        assert sm.classify_instance_edit(
            before_key='hash:a', after_key='hash:a',
            transform_changed=False) == sm.REUSE

    def test_a_moved_instance_is_refit(self):
        """Same solid, new world AABB — TLAS leaf only, once that exists."""
        assert sm.classify_instance_edit(
            before_key='hash:a', after_key='hash:a',
            transform_changed=True) == sm.REFIT

    def test_a_changed_solid_is_rebuild(self):
        assert sm.classify_instance_edit(
            before_key='hash:a', after_key='hash:b',
            transform_changed=False) == sm.REBUILD

    def test_a_changed_solid_is_rebuild_even_if_it_also_moved(self):
        assert sm.classify_instance_edit(
            before_key='hash:a', after_key='hash:b',
            transform_changed=True) == sm.REBUILD

    def test_the_three_kinds_are_the_only_kinds(self):
        assert sm.UPDATE_KINDS == (sm.REUSE, sm.REFIT, sm.REBUILD)

    def test_a_mixed_edit_is_named_per_slot(self):
        kinds = sm.classify_edits(
            ['a', 'b', 'c'],
            ['a', 'b', 'd'],
            [False, True, False],
        )
        assert kinds == (sm.REUSE, sm.REFIT, sm.REBUILD)

    def test_a_length_mismatch_is_refused(self):
        with pytest.raises(ValueError, match='length mismatch'):
            sm.classify_edits(['a'], ['a', 'b'], [False])

    def test_any_rebuild_wins_the_scene(self):
        assert sm.scene_update_kind(
            (sm.REUSE, sm.REFIT, sm.REBUILD)) == sm.REBUILD

    def test_any_refit_without_rebuild_is_refit(self):
        assert sm.scene_update_kind((sm.REUSE, sm.REFIT)) == sm.REFIT

    def test_all_reuse_is_reuse(self):
        assert sm.scene_update_kind((sm.REUSE, sm.REUSE)) == sm.REUSE

    def test_a_transform_only_plan_skips_emit_and_shader(self):
        plan = sm.plan_gpu_upload((sm.REUSE, sm.REFIT, sm.REUSE))
        assert plan.kind == sm.REFIT
        assert plan.emit_glsl is False
        assert plan.rebuild_shader is False
        assert plan.upload_transforms is True
        assert plan.upload_bvh is True

    def test_a_rebuild_plan_does_everything(self):
        plan = sm.plan_for_kind(sm.REBUILD)
        assert plan.emit_glsl is True
        assert plan.rebuild_shader is True
        assert plan.upload_transforms is True
        assert plan.upload_bvh is True

    def test_a_reuse_plan_touches_nothing(self):
        plan = sm.plan_for_kind(sm.REUSE)
        assert plan.emit_glsl is False
        assert plan.rebuild_shader is False
        assert plan.upload_transforms is False
        assert plan.upload_bvh is False

    def test_spawn_of_an_existing_shape_is_refit(self):
        """Same fingerprint set, longer list — TLAS grow, no BLAS."""
        assert sm.list_update_kind(
            ['hash:a', 'hash:a'],
            ['hash:a', 'hash:a', 'hash:a'],
        ) == sm.REFIT

    def test_delete_of_a_placement_is_refit(self):
        assert sm.list_update_kind(
            ['hash:a', 'hash:a', 'hash:b'],
            ['hash:a', 'hash:a'],
        ) == sm.REFIT

    def test_shrinking_the_last_copy_of_a_shape_is_still_refit(self):
        """Unused sdf_partdef stays; GLSL does not need a re-emit."""
        assert sm.list_update_kind(
            ['hash:a', 'hash:b'],
            ['hash:a'],
        ) == sm.REFIT

    def test_a_new_fingerprint_is_rebuild(self):
        assert sm.list_update_kind(
            ['hash:a', 'hash:a'],
            ['hash:a', 'hash:a', 'hash:b'],
        ) == sm.REBUILD

    def test_same_length_solid_edit_is_still_rebuild(self):
        assert sm.list_update_kind(
            ['hash:a', 'hash:a'],
            ['hash:b', 'hash:a'],
            [False, False],
        ) == sm.REBUILD

    def test_plan_for_kind_refit_is_the_spawn_plan(self):
        plan = sm.plan_for_kind(sm.list_update_kind(
            ['hash:a'] * 8, ['hash:a'] * 9))
        assert plan.kind == sm.REFIT
        assert plan.emit_glsl is False
        assert plan.rebuild_shader is False
        assert plan.upload_transforms is True
        assert plan.upload_bvh is True
