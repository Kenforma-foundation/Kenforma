"""Body names must survive a frozen-prefix resume and a checkpoint
restore, and a part with any B15 body op must not cache.

OCC HIGH-1 / Kernel K-HIGH-2 for #3643: both the disk checkpoint
and the freeze resume skip ``_apply_feature`` for the prefix, so
``sync_body_map`` never runs and ``_body_shapes`` starts empty.
The evaluator walks cold (no checkpoint load/store, no frozen
seed/resume) when the tree has any body op.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ
pytest.importorskip('OCC.Core')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.units import mm

from tests.test_b15_ops_occ import _box


def _split_then(op):
    part = _box()
    part.split(part.offset_plane(part.YZ_plane, 5 * mm, name='Mid'),
               names=('A', 'B'), name='S')
    if op == 'move':
        part.move_body('A', translate=(20 * mm, 0 * mm, 0 * mm), name='Op')
    else:
        part.delete_body('B', name='Op')
    return part


def _solids(part):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    ev = FeatureEvaluator(part, posed=False)
    compound, _ = ev.evaluate()
    assert not ev._warnings, ev._warnings
    exp = TopExp_Explorer(compound, TopAbs_SOLID)
    n = 0
    while exp.More():
        n += 1
        exp.Next()
    return n


def _split_then_boss():
    part = _box()
    part.split(
        part.offset_plane(part.YZ_plane, 5 * mm, name='Mid'),
        names=('A', 'B'), name='S',
    )

    @part.sketch(part.XY_plane, name='Bk')
    def bk(sk):
        sk.polyline(
            [(1 * mm, 1 * mm), (3 * mm, 1 * mm),
             (3 * mm, 3 * mm), (1 * mm, 3 * mm)],
            closed=True,
        )
        return sk

    part.extrude(bk, 3 * mm, name='Boss')
    return part


def _evaluate(part):
    return FeatureEvaluator(part, posed=False).evaluate()


@pytest.mark.parametrize('op, n', [('move', 2), ('delete', 1)])
def test_freeze_after_split_then_body_op_rebuilds(monkeypatch, op, n):
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')
    part = _split_then(op)
    part.freeze(after='S')
    assert _solids(part) == n          # builds and stores the frozen solid
    assert _solids(part) == n          # resumes after the bar: must still resolve 'A'/'B'


def test_checkpoint_after_split_then_edit_body_op(monkeypatch, tmp_path):
    # On-disk checkpoints are on for users; pytest turns them off unless
    # KENFORMA_BREP_CACHE_DIR is set.
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path))
    part = _split_then('move')
    assert _solids(part) == 2
    part._features[-1].params['translate_si'] = (0.03, 0.0, 0.0)
    assert _solids(part) == 2          # restores the checkpoint through 'S'


def test_freeze_resume_after_split_still_refuses_a_plain_extrude(monkeypatch):
    """Kernel probe: a resumed prefix must not drop the multi-body guard."""
    monkeypatch.setenv('KENFORMA_NO_CACHE', '1')

    def _refuse(part):
        with pytest.raises(FeatureBuildError, match='extrude needs one solid') as caught:
            _evaluate(part)
        message = str(caught.value)
        assert 'union (merge=False)' not in message
        assert 'Use merge=True' not in message
        assert 'multi-body split' in message
        return message

    cold = _split_then_boss()
    _refuse(cold)

    frozen = _split_then_boss()
    frozen.freeze(after='S')
    _refuse(frozen)                    # 1st evaluate with the freeze bar
    _refuse(frozen)                    # 2nd evaluate: the resume must also raise


def _pad_and_round():
    """Extrude then fillet: a prefix exists, so checkpoints can store."""
    part = _box()
    part.fillet(part.named_face('Pad.top'), radius=1.0 * mm, name='Round')
    return part


def test_a_part_with_a_body_op_does_not_store_or_load_checkpoints(
        monkeypatch, tmp_path):
    from kenforma.geometry import disk_cache as dc
    from kenforma.geometry.disk_cache import (
        CACHE_DIR_ENV, last_checkpoint_resume, reset_stats,
    )

    monkeypatch.setenv(CACHE_DIR_ENV, str(tmp_path / 'brep'))
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)

    seen = {'load_eval': 0, 'store_eval': 0, 'load_ck': 0, 'store_ck': 0}
    real = {
        'load_evaluated': dc.load_evaluated,
        'store_evaluated': dc.store_evaluated,
        'load_latest_checkpoint': dc.load_latest_checkpoint,
        'store_checkpoint': dc.store_checkpoint,
    }

    def _wrap(name):
        def wrapped(*args, **kwargs):
            seen[name] += 1
            return real[{
                'load_eval': 'load_evaluated',
                'store_eval': 'store_evaluated',
                'load_ck': 'load_latest_checkpoint',
                'store_ck': 'store_checkpoint',
            }[name]](*args, **kwargs)
        return wrapped

    monkeypatch.setattr(dc, 'load_evaluated', _wrap('load_eval'))
    monkeypatch.setattr(dc, 'store_evaluated', _wrap('store_eval'))
    monkeypatch.setattr(dc, 'load_latest_checkpoint', _wrap('load_ck'))
    monkeypatch.setattr(dc, 'store_checkpoint', _wrap('store_ck'))

    reset_stats()
    for key in seen:
        seen[key] = 0
    FeatureEvaluator(_pad_and_round(), posed=False).evaluate()
    assert seen['store_ck'] >= 1 or seen['store_eval'] >= 1
    for key in seen:
        seen[key] = 0
    FeatureEvaluator(_pad_and_round(), posed=False).evaluate()
    assert seen['load_eval'] >= 1 or seen['load_ck'] >= 1

    for key in seen:
        seen[key] = 0
    part = _split_then('move')
    FeatureEvaluator(part, posed=False).evaluate()
    assert seen == {
        'load_eval': 0, 'store_eval': 0, 'load_ck': 0, 'store_ck': 0,
    }
    assert last_checkpoint_resume() is None
    FeatureEvaluator(part, posed=False).evaluate()
    assert seen == {
        'load_eval': 0, 'store_eval': 0, 'load_ck': 0, 'store_ck': 0,
    }
    assert last_checkpoint_resume() is None

    # A warmed prefix from before the body op must not be resumed.
    warmed = _pad_and_round()
    FeatureEvaluator(warmed, posed=False).evaluate()
    warmed.split(
        warmed.offset_plane(warmed.YZ_plane, 5 * mm, name='Mid'),
        names=('A', 'B'), name='S',
    )
    for key in seen:
        seen[key] = 0
    reset_stats()
    FeatureEvaluator(warmed, posed=False).evaluate()
    assert seen['load_eval'] == 0
    assert seen['load_ck'] == 0
    assert seen['store_eval'] == 0
    assert seen['store_ck'] == 0
    assert last_checkpoint_resume() is None
