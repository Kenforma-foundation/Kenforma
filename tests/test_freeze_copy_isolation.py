"""Freeze cache must not alias shapes after an OCC copy failure.

A failed or invalid ``BRepBuilderAPI_Copy`` is a cache miss. The
working solid is never published, and reuse never hands out the
cached original. No-OCC cases use distinguishable mutable sentinels
so aliasing is identity, not equal values.
"""

from __future__ import annotations

import sys
import types

import pytest

from kenforma.part import Material, Part
from kenforma.part import _freeze as freeze_mod
from kenforma.part._freeze import _FROZEN_SOLIDS
from kenforma.units import UnitSystem, degree, mm


# Pin the existing freeze-edit refusal independently of FREEZE_EDIT.
_FREEZE_EDIT_PAD = "Cannot edit 'Pad': the feature is frozen."


class _MutableShape:
    """Sentinel whose identity and mutations are observable."""

    def __init__(self, tag):
        self.tag = tag
        self.payload = [tag]


class _CopyCtorFails:
    def __init__(self, *args, **kwargs):
        raise RuntimeError('copy constructor failed')


class _CopyShapeFails:
    def __init__(self, *args, **kwargs):
        pass

    def IsDone(self):
        return True

    def Shape(self):
        raise RuntimeError('Shape() failed')


class _CopyNotDone:
    """Reports incomplete even if Shape() would yield a distinct object."""

    def __init__(self, shape, *args, **kwargs):
        self._shape = shape

    def IsDone(self):
        return False

    def Shape(self):
        clone = _MutableShape(f'not-done:{self._shape.tag}')
        clone.payload = list(self._shape.payload)
        return clone


class _NullShape:
    def __init__(self):
        self.tag = 'null'
        self.payload = ['null']

    def IsNull(self):
        return True


class _CopyYieldsNull:
    def __init__(self, *args, **kwargs):
        pass

    def IsDone(self):
        return True

    def Shape(self):
        return _NullShape()


class _CopyYieldsNone:
    def __init__(self, *args, **kwargs):
        pass

    def IsDone(self):
        return True

    def Shape(self):
        return None


class _CopySucceeds:
    def __init__(self, shape, *args, **kwargs):
        self._shape = shape

    def IsDone(self):
        return True

    def Shape(self):
        clone = _MutableShape(f'copy:{self._shape.tag}')
        clone.payload = list(self._shape.payload)
        return clone


def _frozen_pad():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='copy_iso',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(profile, depth=10.0 * mm, name='Pad')
    part.freeze(after='Pad')
    key = part._frozen_cache_key()
    assert key is not None
    assert part.freeze_after == 'Pad'
    return part


def _install_copy(monkeypatch, copy_cls):
    """Inject ``BRepBuilderAPI_Copy`` through the freeze import site."""
    name = 'OCC.Core.BRepBuilderAPI'
    existing = sys.modules.get(name)
    if existing is not None:
        monkeypatch.setattr(existing, 'BRepBuilderAPI_Copy', copy_cls)
        return
    occ = sys.modules.get('OCC')
    if occ is None:
        occ = types.ModuleType('OCC')
        monkeypatch.setitem(sys.modules, 'OCC', occ)
    core = sys.modules.get('OCC.Core')
    if core is None:
        core = types.ModuleType('OCC.Core')
        occ.Core = core
        monkeypatch.setitem(sys.modules, 'OCC.Core', core)
    brep = types.ModuleType(name)
    brep.BRepBuilderAPI_Copy = copy_cls
    core.BRepBuilderAPI = brep
    monkeypatch.setitem(sys.modules, name, brep)


def _assert_no_reusable_seed(part):
    assert part not in _FROZEN_SOLIDS
    assert part._frozen_solid() is None
    assert part._copy_frozen_solid() is None


def _assert_bar_unchanged(part, *, after='Pad', ready=True):
    assert part.freeze_after == after
    assert part._frozen_geometry_ready is ready
    assert part.freeze_table() == {'version': 1, 'after': after}
    with pytest.raises(ValueError) as caught:
        part.get_feature('Pad').params['depth_si'] = 0.001
    assert str(caught.value) == _FREEZE_EDIT_PAD


def _assert_not_published_alias(part, working):
    entry = _FROZEN_SOLIDS.get(part)
    if entry is not None:
        assert entry[2] is not working
        payload = getattr(entry[2], 'payload', None)
        assert payload is not working.payload
    _assert_no_reusable_seed(part)
    working.payload.append('mutated-after-miss')
    entry = _FROZEN_SOLIDS.get(part)
    assert entry is None


class TestStoreCopyFailureDoesNotAlias:
    def test_constructor_failure_does_not_publish_original(self, monkeypatch):
        _install_copy(monkeypatch, _CopyCtorFails)
        part = _frozen_pad()
        working = _MutableShape('working-store-ctor')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)
        _assert_bar_unchanged(part)

    def test_shape_failure_does_not_publish_original(self, monkeypatch):
        _install_copy(monkeypatch, _CopyShapeFails)
        part = _frozen_pad()
        working = _MutableShape('working-store-shape')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)
        _assert_bar_unchanged(part)

    def test_import_failure_does_not_publish_original(self, monkeypatch):
        monkeypatch.setitem(sys.modules, 'OCC.Core.BRepBuilderAPI', None)
        part = _frozen_pad()
        working = _MutableShape('working-store-import')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)
        _assert_bar_unchanged(part)


class TestReuseCopyFailureDoesNotReturnCached:
    def _seed(self, monkeypatch, tag):
        _install_copy(monkeypatch, _CopySucceeds)
        part = _frozen_pad()
        working = _MutableShape(tag)
        part._store_frozen_solid(working)
        cached = part._frozen_solid()
        assert cached is not None
        assert cached is not working
        assert cached.payload is not working.payload
        assert cached.payload == working.payload
        return part, working, cached

    def test_constructor_failure_drops_cache_keeps_bar(self, monkeypatch):
        part, working, cached = self._seed(monkeypatch, 'reuse-ctor')
        bar = part.freeze_after
        ready = part._frozen_geometry_ready
        _install_copy(monkeypatch, _CopyCtorFails)
        got = part._copy_frozen_solid()
        assert got is None
        assert got is not cached
        assert got is not working
        _assert_no_reusable_seed(part)
        working.payload.append('mutated-working')
        cached.payload.append('mutated-cached')
        _assert_bar_unchanged(part, after=bar, ready=ready)

    def test_shape_failure_drops_cache_keeps_bar(self, monkeypatch):
        part, working, cached = self._seed(monkeypatch, 'reuse-shape')
        bar = part.freeze_after
        ready = part._frozen_geometry_ready
        _install_copy(monkeypatch, _CopyShapeFails)
        got = part._copy_frozen_solid()
        assert got is None
        assert got is not cached
        assert got is not working
        _assert_no_reusable_seed(part)
        _assert_bar_unchanged(part, after=bar, ready=ready)


class TestCopyCompletionAndNullAreUnusable:
    def test_not_done_store_is_miss(self, monkeypatch):
        _install_copy(monkeypatch, _CopyNotDone)
        part = _frozen_pad()
        working = _MutableShape('working-not-done')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)

    def test_not_done_reuse_is_miss(self, monkeypatch):
        _install_copy(monkeypatch, _CopySucceeds)
        part = _frozen_pad()
        working = _MutableShape('reuse-not-done')
        part._store_frozen_solid(working)
        cached = part._frozen_solid()
        assert cached is not None
        _install_copy(monkeypatch, _CopyNotDone)
        got = part._copy_frozen_solid()
        assert got is None
        assert got is not cached
        _assert_no_reusable_seed(part)
        _assert_bar_unchanged(part)

    def test_null_shape_store_is_miss(self, monkeypatch):
        _install_copy(monkeypatch, _CopyYieldsNull)
        part = _frozen_pad()
        working = _MutableShape('working-null')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)

    def test_none_shape_store_is_miss(self, monkeypatch):
        _install_copy(monkeypatch, _CopyYieldsNone)
        part = _frozen_pad()
        working = _MutableShape('working-none')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)

    def test_null_shape_reuse_is_miss(self, monkeypatch):
        _install_copy(monkeypatch, _CopySucceeds)
        part = _frozen_pad()
        part._store_frozen_solid(_MutableShape('reuse-null'))
        assert part._frozen_solid() is not None
        _install_copy(monkeypatch, _CopyYieldsNull)
        got = part._copy_frozen_solid()
        assert got is None
        _assert_no_reusable_seed(part)
        _assert_bar_unchanged(part)


class TestSuccessfulCopyIsolatesAndKeepsKeyValidation:
    def test_store_and_reuse_are_distinct_mutable_objects(self, monkeypatch):
        _install_copy(monkeypatch, _CopySucceeds)
        part = _frozen_pad()
        working = _MutableShape('working-ok')
        working.payload.append('mark')
        part._store_frozen_solid(working)
        cached = part._frozen_solid()
        assert cached is not None
        assert cached is not working
        assert cached.payload is not working.payload
        assert cached.payload == ['working-ok', 'mark']
        working.payload.append('working-only')
        assert cached.payload == ['working-ok', 'mark']

        reused = part._copy_frozen_solid()
        assert reused is not None
        assert reused is not cached
        assert reused is not working
        assert reused.payload is not cached.payload
        assert reused.payload == ['working-ok', 'mark']
        reused.payload.append('reused-only')
        assert cached.payload == ['working-ok', 'mark']
        assert working.payload == ['working-ok', 'mark', 'working-only']
        _assert_bar_unchanged(part)

    def test_prefix_key_mismatch_still_drops_cache(self, monkeypatch):
        _install_copy(monkeypatch, _CopySucceeds)
        part = _frozen_pad()
        part._store_frozen_solid(_MutableShape('keyed'))
        through, prefix_hash, stored = _FROZEN_SOLIDS[part]
        assert stored is not None
        _FROZEN_SOLIDS[part] = (through, 'stale-prefix-hash', stored)
        assert part._frozen_solid() is None
        assert part not in _FROZEN_SOLIDS
        _assert_bar_unchanged(part)


def _small_block():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='copy_iso_block',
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


def _occ_metrics(part, *, use_cache=True):
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate(use_cache=use_cache)
    assert shapes
    solid = shapes[0]
    return {
        'volume': FeatureEvaluator._solid_volume(solid),
        'bbox': evaluator._bbox_corners_mm(solid),
        'solid': solid,
    }


@pytest.mark.occ
class TestFreezeCopyIsolationOcc:
    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for the B-rep')

    def test_supported_copy_bindings_expose_isdone_and_isnull(self):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy
        from OCC.Core.TopoDS import TopoDS_Shape

        assert callable(getattr(BRepBuilderAPI_Copy, 'IsDone', None))
        null = TopoDS_Shape()
        assert callable(getattr(null, 'IsNull', None))
        assert null.IsNull() is True

    def test_real_null_shape_is_not_usable(self, monkeypatch):
        from OCC.Core.TopoDS import TopoDS_Shape

        class _YieldsRealNull:
            def __init__(self, *args, **kwargs):
                pass

            def IsDone(self):
                return True

            def Shape(self):
                return TopoDS_Shape()

        _install_copy(monkeypatch, _YieldsRealNull)
        part = _frozen_pad()
        working = _MutableShape('occ-null')
        part._store_frozen_solid(working)
        _assert_not_published_alias(part, working)
        _assert_bar_unchanged(part)

    def test_real_not_done_copy_is_not_usable(self, monkeypatch):
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy as RealCopy
        from kenforma.export.step import FeatureEvaluator

        class _RealNotDone:
            def __init__(self, *args, **kwargs):
                self._inner = RealCopy(*args, **kwargs)

            def IsDone(self):
                return False

            def Shape(self):
                return self._inner.Shape()

        part = _small_block()
        part.freeze(after='Pad')
        _compound, shapes = FeatureEvaluator(part).evaluate(
            stop_after='Pad', use_cache=False)
        solid = shapes[0]
        _install_copy(monkeypatch, _RealNotDone)
        part._store_frozen_solid(solid)
        assert part._frozen_solid() is None
        assert part not in _FROZEN_SOLIDS
        got = part._copy_frozen_solid()
        assert got is None
        assert got is not solid
        _assert_bar_unchanged(part)

    def test_successful_store_reuse_preserves_geometry(self):
        from kenforma.export.step import FeatureEvaluator

        unfrozen = _small_block()
        unfrozen_ev = FeatureEvaluator(unfrozen)
        _compound, shapes = unfrozen_ev.evaluate(
            stop_after='Pad', use_cache=False)
        expected_vol = FeatureEvaluator._solid_volume(shapes[0])
        expected_bbox = unfrozen_ev._bbox_corners_mm(shapes[0])

        part = _small_block()
        part.freeze(after='Pad')
        _compound, shapes = FeatureEvaluator(part).evaluate(
            stop_after='Pad', use_cache=False)
        solid = shapes[0]
        part._store_frozen_solid(solid)
        cached = part._frozen_solid()
        assert cached is not None
        assert cached is not solid
        reused = part._copy_frozen_solid()
        assert reused is not None
        assert reused is not cached
        assert reused is not solid
        assert FeatureEvaluator._solid_volume(cached) == pytest.approx(
            expected_vol, rel=1e-6)
        assert FeatureEvaluator._solid_volume(reused) == pytest.approx(
            expected_vol, rel=1e-6)
        cached_ev = FeatureEvaluator(part)
        assert cached_ev._bbox_corners_mm(cached) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)
        assert cached_ev._bbox_corners_mm(reused) == pytest.approx(
            expected_bbox, rel=1e-6, abs=1e-6)
        _assert_bar_unchanged(part)

    def test_copy_failure_evaluate_matches_unfrozen_then_repopulates(
            self, tmp_path, monkeypatch):
        from kenforma.export import export_step
        from kenforma.geometry.disk_cache import CACHE_DIR_ENV, reset_stats

        monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
        reset_stats()

        expected = _occ_metrics(_small_block(), use_cache=False)

        class _BoomCopy:
            def __init__(self, *args, **kwargs):
                raise RuntimeError('injected freeze copy failure')

        real_lookup = freeze_mod._brep_copy_type
        monkeypatch.setattr(freeze_mod, '_brep_copy_type', lambda: _BoomCopy)

        part = _small_block()
        part.freeze(after='Pad')
        got = _occ_metrics(part, use_cache=True)
        assert got['volume'] == pytest.approx(expected['volume'], rel=1e-6)
        assert got['bbox'] == pytest.approx(
            expected['bbox'], rel=1e-6, abs=1e-6)
        assert part not in _FROZEN_SOLIDS
        assert part._frozen_solid() is None
        _assert_bar_unchanged(part)

        step_path = tmp_path / 'copy_iso.step'
        written = export_step(part, step_path)
        assert written.success
        assert step_path.is_file()

        monkeypatch.setattr(freeze_mod, '_brep_copy_type', real_lookup)

        pad = part.get_feature('Pad')
        before_pad = getattr(pad, 'rebuild_count', 0)
        _occ_metrics(part, use_cache=True)
        assert part in _FROZEN_SOLIDS
        assert part._frozen_solid() is not None
        assert getattr(pad, 'rebuild_count', 0) == before_pad + 1
        first_pad = getattr(pad, 'rebuild_count', 0)
        again = _occ_metrics(part, use_cache=True)
        assert again['volume'] == pytest.approx(expected['volume'], rel=1e-6)
        assert again['bbox'] == pytest.approx(
            expected['bbox'], rel=1e-6, abs=1e-6)
        assert getattr(pad, 'rebuild_count', 0) == first_pad
        _assert_bar_unchanged(part)
