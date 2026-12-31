"""Freeze bar skips FeatureEvaluator rebuild of the frozen prefix.

Requires pythonocc-core. Counter and refusal tests live in
``tests/test_part_freeze.py``.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

pytestmark = pytest.mark.occ


@pytest.fixture(autouse=True)
def _isolated_brep_cache(tmp_path, monkeypatch):
    from kenforma.geometry.disk_cache import CACHE_DIR_ENV, reset_stats
    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
    reset_stats()


def _evaluate(part, *, stop_after=None, use_cache=True):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator
    return FeatureEvaluator(part).evaluate(
        stop_after=stop_after, use_cache=use_cache,
    )


def _volume_mm3(part, *, stop_after=None) -> float:
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate(stop_after=stop_after)
    assert shapes
    return FeatureEvaluator._solid_volume(shapes[0])


def _block():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='freeze_block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='boss_profile')
    def boss_profile(sk):
        sk.polyline(
            [(2.0 * mm, 2.0 * mm), (8.0 * mm, 2.0 * mm),
             (8.0 * mm, 8.0 * mm), (2.0 * mm, 8.0 * mm)],
            name='boss_outline',
        )
        return sk

    part.extrude(boss_profile, depth=4.0 * mm, name='Boss')
    return part


class TestFreezeSkipsOccRebuild:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_evaluate_skips_frozen_prefix(self):
        part = _block()
        part.freeze(after='Pad')
        _evaluate(part)
        pad = part.get_feature('Pad')
        boss = part.get_feature('Boss')
        first_pad = getattr(pad, 'rebuild_count', 0)
        first_boss = getattr(boss, 'rebuild_count', 0)
        assert first_pad >= 1
        _evaluate(part)
        assert getattr(pad, 'rebuild_count', 0) == first_pad
        assert getattr(boss, 'rebuild_count', 0) == first_boss + 1
        part.unfreeze()
        _evaluate(part)
        assert getattr(pad, 'rebuild_count', 0) == first_pad + 1


def _count_subshapes(shape, kind) -> int:
    from OCC.Core.TopExp import TopExp_Explorer

    explorer = TopExp_Explorer(shape, kind)
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _metrics(part, *, use_cache=True):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID
    from kenforma.export.step import FeatureEvaluator

    _compound, shapes = FeatureEvaluator(part).evaluate(use_cache=use_cache)
    assert shapes
    solid = shapes[0]
    return {
        'volume': FeatureEvaluator._solid_volume(solid),
        'faces': _count_subshapes(solid, TopAbs_FACE),
        'edges': _count_subshapes(solid, TopAbs_EDGE),
        'solids': _count_subshapes(solid, TopAbs_SOLID),
        'valid': bool(BRepCheck_Analyzer(solid).IsValid()),
    }


def _assert_matches_unfrozen(part, expected):
    got = _metrics(part)
    assert got['valid'] is True
    assert expected['valid'] is True
    assert got['volume'] == pytest.approx(expected['volume'], rel=1e-6)
    assert got['faces'] == expected['faces']
    assert got['edges'] == expected['edges']
    assert got['solids'] == expected['solids']


class TestFreezeBarMoveMatchesUnfrozen:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_moving_bar_up_and_down_matches_unfrozen_rebuild(self):
        expected = _metrics(_block())
        part = _block()
        part.freeze(after='Boss')
        _assert_matches_unfrozen(part, expected)

        part.freeze(after='Pad')
        _assert_matches_unfrozen(part, expected)

        part.freeze(after='Boss')
        _assert_matches_unfrozen(part, expected)

    def test_moving_bar_through_undo_matches_unfrozen_rebuild(self):
        expected = _metrics(_block())
        part = _block()
        part.freeze(after='Boss')
        _assert_matches_unfrozen(part, expected)

        part.freeze(after='Pad')
        assert part.freeze_after == 'Pad'
        _assert_matches_unfrozen(part, expected)

        assert part.undo() is True
        assert part.freeze_after == 'Boss'
        _assert_matches_unfrozen(part, expected)

        part.freeze(after='Pad')
        part.freeze(after='Boss')
        assert part.freeze_after == 'Boss'
        _assert_matches_unfrozen(part, expected)

        assert part.undo() is True
        assert part.freeze_after == 'Pad'
        _assert_matches_unfrozen(part, expected)

    def test_prefix_param_change_matches_unfrozen_rebuild(self):
        edited = _block()
        edited.get_feature('Pad').params['depth_si'] = 0.015
        expected = _metrics(edited)

        part = _block()
        part.freeze(after='Boss')
        _evaluate(part)
        part.unfreeze()
        part.get_feature('Pad').params['depth_si'] = 0.015
        part.freeze(after='Pad')
        _assert_matches_unfrozen(part, expected)

    def test_prefix_hash_failure_rebuilds_and_caches_nothing(self, monkeypatch):
        from kenforma.geometry import hashing
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_block())
        part = _block()
        part.freeze(after='Boss')
        _evaluate(part)
        assert part in _FROZEN_SOLIDS

        def _boom(*_a, **_k):
            raise RuntimeError('prefix hash failed')

        monkeypatch.setattr(hashing, 'prefix_geometry_hash', _boom)
        _assert_matches_unfrozen(part, expected)
        assert part not in _FROZEN_SOLIDS


def _disjoint_pads():
    """Three non-overlapping pads. Mid sits before Cap in the tree."""
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='disjoint_pads',
        material=Material.aluminum(),
    )

    def add_box(name, x, y, size):
        x0 = x * mm
        y0 = y * mm
        x1 = (x + size) * mm
        y1 = (y + size) * mm

        @part.sketch(part.XY_plane, name=f'{name}_profile')
        def profile(sk, x0=x0, y0=y0, x1=x1, y1=y1):
            sk.polyline(
                [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                name=f'{name}_outline',
            )
            return sk

        part.extrude(profile, depth=size * mm, name=name)

    add_box('Pad', 0.0, 0.0, 10.0)
    add_box('Mid', 20.0, 0.0, 5.0)
    add_box('Cap', 40.0, 0.0, 8.0)
    return part


def _wrap_store(part):
    """Record every ``_store_frozen_solid`` call on ``part``."""
    calls = []
    orig = part._store_frozen_solid

    def wrapped(solid):
        calls.append(solid)
        return orig(solid)

    part._store_frozen_solid = wrapped
    return calls


def _raise_on_feature(monkeypatch, name, exc, active=None):
    from kenforma.export.step import FeatureEvaluator

    orig = FeatureEvaluator._apply_feature_kind

    def wrapped(self, node, current_solid):
        if getattr(node, 'name', None) == name and (
                active is None or active[0]):
            raise exc
        return orig(self, node, current_solid)

    monkeypatch.setattr(FeatureEvaluator, '_apply_feature_kind', wrapped)


def _bbox_mm(part, *, stop_after=None, use_cache=True):
    pytest.importorskip('OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate(
        stop_after=stop_after, use_cache=use_cache,
    )
    assert shapes
    return evaluator._bbox_corners_mm(shapes[0])


class TestFreezeHonorsStopAfterAndRollback:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_stop_after_before_freeze_bar_matches_unfrozen_volume(self):
        # _block: 0 pad_profile, 1 Pad, 2 boss_profile, 3 Boss
        expected = _volume_mm3(_block(), stop_after='Pad')
        full = _volume_mm3(_block())
        assert expected != pytest.approx(full, rel=1e-6)

        part = _block()
        part.freeze(after='Boss')
        _evaluate(part)
        got = _volume_mm3(part, stop_after='Pad')
        assert got == pytest.approx(expected, rel=1e-6)
        # Truncated walk must not poison the frozen prefix.
        assert _volume_mm3(part) == pytest.approx(full, rel=1e-6)

    def test_rollback_before_freeze_bar_matches_unfrozen_volume(self):
        unfrozen = _block()
        unfrozen.rollback_to('Pad')
        expected = _volume_mm3(unfrozen)
        full = _volume_mm3(_block())
        assert expected != pytest.approx(full, rel=1e-6)

        part = _block()
        part.freeze(after='Boss')
        _evaluate(part)
        part.rollback_to('Pad')
        got = _volume_mm3(part)
        assert got == pytest.approx(expected, rel=1e-6)

    def test_suppressed_feature_before_bar_excluded_on_frozen_seed(self):
        unfrozen = _disjoint_pads()
        unfrozen.suppress('Mid')
        expected = _volume_mm3(unfrozen)
        with_mid = _volume_mm3(_disjoint_pads())
        assert expected != pytest.approx(with_mid, rel=1e-6)

        part = _disjoint_pads()
        part.suppress('Mid')
        part.freeze(after='Cap')
        _evaluate(part)
        from kenforma.part._freeze import _FROZEN_SOLIDS
        assert part in _FROZEN_SOLIDS
        first_cap = getattr(part.get_feature('Cap'), 'rebuild_count', 0)
        got = _volume_mm3(part)
        assert got == pytest.approx(expected, rel=1e-6)
        assert getattr(part.get_feature('Cap'), 'rebuild_count', 0) == first_cap

    def test_stop_after_at_freeze_bar_reuses_frozen_solid(self):
        # KR-A S1: stop_index == freeze_through with a seeded prefix.
        expected = _volume_mm3(_block(), stop_after='Pad')
        full = _volume_mm3(_block())
        assert expected != pytest.approx(full, rel=1e-6)

        part = _block()
        part.freeze(after='Pad')
        _evaluate(part)
        pad = part.get_feature('Pad')
        first_pad = getattr(pad, 'rebuild_count', 0)
        assert first_pad >= 1
        from kenforma.part._freeze import _FROZEN_SOLIDS
        assert part in _FROZEN_SOLIDS
        got = _volume_mm3(part, stop_after='Pad')
        assert got == pytest.approx(expected, rel=1e-6)
        assert getattr(pad, 'rebuild_count', 0) == first_pad

    def test_stop_after_past_freeze_bar_reuses_frozen_solid(self):
        # KR-A S1: stop_index > freeze_through with a seeded prefix.
        expected = _volume_mm3(_block())
        part = _block()
        part.freeze(after='Pad')
        _evaluate(part)
        pad = part.get_feature('Pad')
        boss = part.get_feature('Boss')
        first_pad = getattr(pad, 'rebuild_count', 0)
        first_boss = getattr(boss, 'rebuild_count', 0)
        from kenforma.part._freeze import _FROZEN_SOLIDS
        assert part in _FROZEN_SOLIDS
        got = _volume_mm3(part, stop_after='Boss')
        assert got == pytest.approx(expected, rel=1e-6)
        assert getattr(pad, 'rebuild_count', 0) == first_pad
        assert getattr(boss, 'rebuild_count', 0) == first_boss + 1


class TestFreezePrefixFailClosed:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_boundary_feature_build_error_does_not_publish_partial_prefix(
            self, monkeypatch):
        from kenforma.export.step import FeatureBuildError
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _block()
        part.freeze(after='Boss')
        stores = _wrap_store(part)
        _raise_on_feature(
            monkeypatch, 'Boss', FeatureBuildError('boundary failed'),
        )
        with pytest.raises(FeatureBuildError, match='boundary failed'):
            _evaluate(part)
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None

        pad = part.get_feature('Pad')
        boss = part.get_feature('Boss')
        first_pad = getattr(pad, 'rebuild_count', 0)
        first_boss = getattr(boss, 'rebuild_count', 0)
        assert first_pad >= 1
        assert first_boss >= 1

        with pytest.raises(FeatureBuildError, match='boundary failed'):
            _evaluate(part)
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert getattr(boss, 'rebuild_count', 0) == first_boss + 1
        assert getattr(pad, 'rebuild_count', 0) == first_pad + 1

    def test_prefix_runtime_error_does_not_certify_partial_prefix(
            self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _raise_on_feature(
            monkeypatch, 'Mid', RuntimeError('OCC-style prefix failure'),
        )
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        assert any(
            "Feature 'Mid'" in warning and 'OCC-style prefix failure' in warning
            for warning in evaluator._warnings
        )
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None

        mid = part.get_feature('Mid')
        cap = part.get_feature('Cap')
        first_mid = getattr(mid, 'rebuild_count', 0)
        first_cap = getattr(cap, 'rebuild_count', 0)
        assert first_mid >= 1
        assert first_cap >= 1

        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        assert any(
            "Feature 'Mid'" in warning and 'OCC-style prefix failure' in warning
            for warning in evaluator._warnings
        )
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert getattr(mid, 'rebuild_count', 0) == first_mid + 1
        assert getattr(cap, 'rebuild_count', 0) == first_cap + 1

    def test_complete_prefix_stores_once_at_boundary_and_reuses(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_disjoint_pads())
        expected_bbox = _bbox_mm(_disjoint_pads(), use_cache=False)
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        _assert_matches_unfrozen(part, expected)
        got_bbox = _bbox_mm(part)
        assert got_bbox == pytest.approx(expected_bbox, rel=1e-6, abs=1e-6)

        pad = part.get_feature('Pad')
        mid = part.get_feature('Mid')
        cap = part.get_feature('Cap')
        first_pad = getattr(pad, 'rebuild_count', 0)
        first_mid = getattr(mid, 'rebuild_count', 0)
        first_cap = getattr(cap, 'rebuild_count', 0)
        _evaluate(part)
        assert len(stores) == 1
        assert getattr(pad, 'rebuild_count', 0) == first_pad
        assert getattr(mid, 'rebuild_count', 0) == first_mid
        assert getattr(cap, 'rebuild_count', 0) == first_cap

    def test_stop_after_before_bar_does_not_publish_frozen_solid(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part, stop_after='Pad')
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None

    def test_unfreeze_invalidates_frozen_solid_and_refreeze_rebuilds(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_disjoint_pads())
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        first_cap = getattr(part.get_feature('Cap'), 'rebuild_count', 0)
        part.unfreeze()
        assert part not in _FROZEN_SOLIDS
        part.freeze(after='Cap')
        _evaluate(part)
        assert len(stores) == 2
        assert part in _FROZEN_SOLIDS
        assert getattr(part.get_feature('Cap'), 'rebuild_count', 0) == first_cap + 1
        _assert_matches_unfrozen(part, expected)

    def test_checkpoint_resume_plus_boundary_matches_clean_build(
            self, tmp_path, monkeypatch):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.disk_cache import (
            CACHE_DIR_ENV, last_checkpoint_resume, reset_stats,
        )
        from kenforma.part._freeze import _FROZEN_SOLIDS
        from kenforma.part.feature_names import occurrence_of

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        reset_stats()

        clean = _disjoint_pads()
        clean_ev = FeatureEvaluator(clean)
        _compound, clean_shapes = clean_ev.evaluate(use_cache=False)
        expected_vol = FeatureEvaluator._solid_volume(clean_shapes[0])
        expected_bbox = clean_ev._bbox_corners_mm(clean_shapes[0])

        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part, stop_after='Pad')
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        pad_index = occurrence_of(part, part.get_feature('Pad'))

        reset_stats()
        evaluator = FeatureEvaluator(part)
        _compound, shapes = evaluator.evaluate()
        assert last_checkpoint_resume() == pad_index
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        assert FeatureEvaluator._solid_volume(shapes[0]) == pytest.approx(
            expected_vol, rel=1e-6)
        assert evaluator._bbox_corners_mm(shapes[0]) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)

    def test_failed_prefix_checkpoint_does_not_certify_frozen_solid(
            self, tmp_path, monkeypatch):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.disk_cache import CACHE_DIR_ENV, reset_stats
        from kenforma.part._freeze import _FROZEN_SOLIDS

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        reset_stats()
        expected = _metrics(_disjoint_pads(), use_cache=False)
        expected_bbox = _bbox_mm(_disjoint_pads(), use_cache=False)
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        active = [True]
        _raise_on_feature(
            monkeypatch, 'Mid', RuntimeError('OCC-style prefix failure'),
            active=active,
        )
        FeatureEvaluator(part).evaluate()
        assert stores == []
        assert part not in _FROZEN_SOLIDS

        FeatureEvaluator(part).evaluate(stop_after='Cap')
        assert stores == []
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None

        active[0] = False
        mid = part.get_feature('Mid')
        before_mid = getattr(mid, 'rebuild_count', 0)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        assert getattr(mid, 'rebuild_count', 0) == before_mid + 1
        _assert_matches_unfrozen(part, expected)
        assert _bbox_mm(part) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)

    def test_stop_after_before_bar_invalidates_frozen_on_prefix_failure(
            self, monkeypatch):
        from kenforma.export.step import FeatureBuildError
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_disjoint_pads())
        expected_bbox = _bbox_mm(_disjoint_pads(), use_cache=False)
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        active = [True]
        _raise_on_feature(
            monkeypatch, 'Mid', FeatureBuildError('prefix failed'),
            active=active,
        )
        with pytest.raises(FeatureBuildError, match='prefix failed'):
            _evaluate(part, stop_after='Mid')
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None
        with pytest.raises(FeatureBuildError, match='prefix failed'):
            _evaluate(part)
        assert part not in _FROZEN_SOLIDS

        active[0] = False
        mid = part.get_feature('Mid')
        before_mid = getattr(mid, 'rebuild_count', 0)
        _evaluate(part)
        assert len(stores) == 2
        assert getattr(mid, 'rebuild_count', 0) == before_mid + 1
        _assert_matches_unfrozen(part, expected)
        assert _bbox_mm(part) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)

    def test_rollback_before_bar_invalidates_frozen_on_prefix_failure(
            self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_disjoint_pads())
        expected_bbox = _bbox_mm(_disjoint_pads(), use_cache=False)
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        part.rollback_to('Pad')
        active = [True]
        _raise_on_feature(
            monkeypatch, 'Pad', RuntimeError('truncated fail'),
            active=active,
        )
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        assert any('truncated fail' in warning for warning in evaluator._warnings)
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None

        part.rollback_to(None)
        evaluator = FeatureEvaluator(part)
        evaluator.evaluate()
        assert any('truncated fail' in warning for warning in evaluator._warnings)
        assert part not in _FROZEN_SOLIDS

        active[0] = False
        pad = part.get_feature('Pad')
        before_pad = getattr(pad, 'rebuild_count', 0)
        _evaluate(part)
        assert len(stores) == 2
        assert getattr(pad, 'rebuild_count', 0) == before_pad + 1
        _assert_matches_unfrozen(part, expected)
        assert _bbox_mm(part) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)

    def test_error_marked_prefix_does_not_keep_frozen_and_recovers(self):
        from kenforma.part import FeatureStatus
        from kenforma.part._freeze import _FROZEN_SOLIDS

        expected = _metrics(_disjoint_pads())
        expected_bbox = _bbox_mm(_disjoint_pads(), use_cache=False)
        part = _disjoint_pads()
        part.freeze(after='Cap')
        stores = _wrap_store(part)
        _evaluate(part)
        assert len(stores) == 1
        assert part in _FROZEN_SOLIDS
        mid = part.get_feature('Mid')
        first_mid = getattr(mid, 'rebuild_count', 0)
        mid.status = FeatureStatus.ERROR
        _evaluate(part)
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None
        assert getattr(mid, 'rebuild_count', 0) == first_mid + 1
        assert len(stores) == 1

        mid.status = FeatureStatus.PENDING
        _evaluate(part)
        assert len(stores) == 2
        assert part in _FROZEN_SOLIDS
        assert getattr(mid, 'rebuild_count', 0) == first_mid + 2
        _assert_matches_unfrozen(part, expected)
        assert _bbox_mm(part) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)
