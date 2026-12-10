"""Plain-tier pins for fuse copy-inclusion (#3430)."""

from __future__ import annotations

from kenforma.export._boolean_confirm import (
    BooleanConfirm,
    _DENSE_INCLUSION_AXIS_COUNT,
    _FUSE_GROUP_PROBE_FAILED,
    _FUSE_SIBLING_VOL_EPS_MM3,
    _FUSE_VOLUME_GATE_REL,
    _aabbs_overlap,
)
from kenforma.export.step import FeatureEvaluator


class _Probe(BooleanConfirm):
    """Volume-gate doubles without OCC: volumes, AABBs, and Commons."""

    def __init__(self):
        self.volumes = {}
        self.boxes = {}
        self.commons = {}
        self.group_union = 'union'

    def _bbox_corners_mm(self, op):
        return self.boxes.get(op)

    def _common_volume(self, a, b):
        return self.commons.get((a, b), self.commons.get((b, a), 0.0))

    def _cached_solid_volume(self, s):
        return self.volumes[s]

    def _fuse_copy_group(self, smalls):
        return self.group_union


def _disjoint_probe():
    probe = _Probe()
    base, a, b, result = 'base', 'a', 'b', 'result'
    probe.volumes = {
        base: 1000.0, a: 100.0, b: 100.0, result: 1200.0,
    }
    probe.boxes = {
        base: (0.0, 0.0, 0.0, 10.0, 10.0, 10.0),
        a: (20.0, 0.0, 0.0, 25.0, 5.0, 5.0),
        b: (40.0, 0.0, 0.0, 45.0, 5.0, 5.0),
        result: (0.0, 0.0, 0.0, 45.0, 10.0, 10.0),
    }
    return probe, base, a, b, result


def _overlap_probe():
    probe = _Probe()
    base, a, b, result = 'base', 'a', 'b', 'result'
    probe.volumes = {
        base: 1000.0, a: 100.0, b: 100.0,
        'union': 150.0, result: 1130.0,
    }
    probe.boxes = {
        base: (0.0, 0.0, 0.0, 10.0, 10.0, 10.0),
        a: (5.0, 0.0, 8.0, 15.0, 10.0, 18.0),
        b: (10.0, 0.0, 8.0, 20.0, 10.0, 18.0),
        'union': (5.0, 0.0, 8.0, 20.0, 10.0, 18.0),
        result: (0.0, 0.0, 0.0, 20.0, 10.0, 18.0),
    }
    probe.commons[('a', 'b')] = 50.0
    probe.commons[('union', base)] = 20.0
    return probe, base, a, b, result


def test_pattern_copies_use_volume_conservation_gate():
    """#3430 / KR-A B1: two copies skip inclusion only on a tight match."""
    probe, base, a, b, result = _disjoint_probe()
    live = [base, a, b]
    volumes = [1000.0, 100.0, 100.0]
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1200.0, 1e-6) is True
    probe.volumes[result] = 1100.0
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1100.0, 1e-6) is False
    assert _FUSE_VOLUME_GATE_REL == 1e-6
    assert _FUSE_SIBLING_VOL_EPS_MM3 == 1e-3
    assert _FUSE_GROUP_PROBE_FAILED == float('inf')
    assert FeatureEvaluator._pattern_copy_volume_conserved is (
        BooleanConfirm._pattern_copy_volume_conserved)
    assert FeatureEvaluator._fuse_copy_group is (
        BooleanConfirm._fuse_copy_group)


def test_one_operand_no_growth_stays_inconclusive():
    """Contained 2-body fuse (result ≈ largest) does not take the gate."""
    probe, base, a, _b, result = _disjoint_probe()
    probe.volumes[result] = 1000.0
    assert probe._pattern_copy_volume_conserved(
        result, [base, a], [1000.0, 100.0], 0, 1000.0, 1e-3) is None


def test_one_operand_heavy_growing_skips_volume_gate_common():
    """#3474: growing heavy 1-operand does not Common in the volume gate."""
    probe, base, a, _b, result = _capped_probe()
    probe.volumes[result] = 1080.0

    def boom(_a, _b):
        raise AssertionError('Common must not run on the heavy 1-operand gate')

    probe._common_volume = boom
    probe._inclusion_common_heavy = lambda _result, _op: True
    assert probe._pattern_copy_volume_conserved(
        result, [base, a], [1000.0, 100.0], 0, 1080.0, 1e-3) is None


def test_one_operand_light_growing_uses_volume_gate():
    """Lead 2 (c): light growing 1-operand still takes the volume gate."""
    probe, base, a, _b, result = _capped_probe()
    probe.volumes[result] = 1080.0
    commons = {'n': 0}

    def count_common(left, right):
        commons['n'] += 1
        return probe.commons.get((left, right), probe.commons.get((right, left), 0.0))

    probe._common_volume = count_common
    probe._inclusion_common_heavy = lambda _result, _op: False
    assert probe._pattern_copy_volume_conserved(
        result, [base, a], [1000.0, 100.0], 0, 1080.0, 1e-3) is True
    assert commons['n'] >= 1
    probe.volumes[result] = 1050.0
    assert probe._pattern_copy_volume_conserved(
        result, [base, a], [1000.0, 100.0], 0, 1050.0, 1e-3) is False


def test_overlapping_copies_use_union_volume_gate():
    """Lead 2 A1: sibling volume overlap fuses the group once."""
    probe, base, a, b, result = _overlap_probe()
    live = [base, a, b]
    volumes = [1000.0, 100.0, 100.0]
    assert probe._siblings_share_volume(
        [a, b], [probe.boxes[a], probe.boxes[b]], [100.0, 100.0])
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1130.0, 1e-6) is True
    probe.volumes[result] = 1050.0
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1050.0, 1e-6) is False


def test_failed_group_probe_is_a_mismatch_not_inconclusive():
    """#3463: overlapping AABBs, group Fuse None → Common, not dense.

    Main returned ``None`` (Round 1 dense). Dense misses a 1.5 mm
    off-line slot and accepted 18.4–64.6 % loss (KR-A S1). Mutant
    that restores ``return None`` on a failed group Fuse fails
    this assert (``is False``) and the OCC off-line pin.
    """
    probe, base, a, b, result = _overlap_probe()
    live = [base, a, b]
    volumes = [1000.0, 100.0, 100.0]
    assert _aabbs_overlap(probe.boxes[a], probe.boxes[b])
    probe.group_union = None
    shortfall = probe._union_added_volume_shortfall(result, base, [a, b])
    assert shortfall == _FUSE_GROUP_PROBE_FAILED
    assert shortfall == float('inf')
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1130.0, 1e-6) is False


def _capped_probe():
    """Copies overlap the base AABB; sibling AABBs miss (per-copy cap)."""
    probe = _Probe()
    base, a, b, result = 'base', 'a', 'b', 'result'
    probe.volumes = {
        base: 1000.0, a: 100.0, b: 100.0, result: 1160.0,
    }
    probe.boxes = {
        base: (0.0, 0.0, 0.0, 10.0, 10.0, 10.0),
        a: (8.0, 0.0, 0.0, 18.0, 4.0, 5.0),
        b: (8.0, 6.0, 0.0, 18.0, 10.0, 5.0),
        result: (0.0, 0.0, 0.0, 18.0, 10.0, 10.0),
    }
    probe.commons[('a', base)] = 20.0
    probe.commons[('b', base)] = 20.0
    return probe, base, a, b, result


def test_failed_cap_common_is_a_mismatch_not_inconclusive():
    """KR-A B1: failed copy∩base Common is Common-only, not dense.

    AABB-disjoint siblings take the per-copy cap. Main / #3474 r1
    returned ``None`` (Round 1 dense) and accepted a 1.5 mm slot.
    Mutant that restores ``return None`` fails this assert.
    """
    probe, base, a, b, result = _capped_probe()
    live = [base, a, b]
    volumes = [1000.0, 100.0, 100.0]
    assert not _aabbs_overlap(probe.boxes[a], probe.boxes[b])
    assert _aabbs_overlap(probe.boxes[a], probe.boxes[base])
    assert not probe._siblings_share_volume(
        [a, b], [probe.boxes[a], probe.boxes[b]], [100.0, 100.0])
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1160.0, 1e-6) is True
    probe.commons[('a', base)] = None
    shortfall = probe._added_volume_shortfall(
        result, base, [a, b], [100.0, 100.0])
    assert shortfall == _FUSE_GROUP_PROBE_FAILED
    assert probe._pattern_copy_volume_conserved(
        result, live, volumes, 0, 1160.0, 1e-6) is False


def test_failed_cap_common_guard_mutant_is_caught():
    """Mutant: failed cap Common as None is inconclusive (KR-A B1).

    Deleting the cap-failure mismatch in ``_added_volume_shortfall``
    fails ``test_failed_cap_common_is_a_mismatch_not_inconclusive``
    and the OCC forced-cap pins. This local mutant is that revert.
    """
    import inspect

    src = inspect.getsource(BooleanConfirm._added_volume_shortfall)
    assert '_FUSE_GROUP_PROBE_FAILED' in src
    assert 'return None' not in src
    probe, base, a, b, result = _capped_probe()
    real = probe._added_volume_shortfall

    def mutant(result_, base_, smalls, small_vols):
        boxes = [probe.boxes[op] for op in smalls]
        if probe._siblings_share_volume(smalls, boxes, small_vols):
            return real(result_, base_, smalls, small_vols)
        for op, box in zip(smalls, boxes):
            if _aabbs_overlap(box, probe.boxes[base]):
                if probe._common_volume(op, base) is None:
                    return None
        return real(result_, base_, smalls, small_vols)

    probe._added_volume_shortfall = mutant
    probe.commons[('a', base)] = None
    assert probe._pattern_copy_volume_conserved(
        result, [base, a, b], [1000.0, 100.0, 100.0],
        0, 1160.0, 1e-6) is None


def test_failed_group_probe_guard_mutant_is_caught():
    """Mutant check: deleting the failed-probe mismatch accepts.

    A copy of ``_union_added_volume_shortfall`` that returns
    ``None`` on ``_fuse_copy_group is None`` (main / #3457) makes
    the gate inconclusive. The overlapping-bbox pin above then
    fails, and the OCC 1.5 mm off-line slot is accepted.
    """
    import inspect

    src = inspect.getsource(BooleanConfirm._union_added_volume_shortfall)
    assert '_FUSE_GROUP_PROBE_FAILED' in src
    assert 'return None' not in src
    probe, base, a, b, result = _overlap_probe()
    real = probe._union_added_volume_shortfall

    def mutant(result_, base_, smalls):
        if probe._fuse_copy_group(smalls) is None:
            return None
        return real(result_, base_, smalls)

    probe._union_added_volume_shortfall = mutant
    probe.group_union = None
    assert probe._pattern_copy_volume_conserved(
        result, [base, a, b], [1000.0, 100.0, 100.0],
        0, 1130.0, 1e-6) is None


def test_negative_shortfall_is_a_mismatch():
    """N5: result larger than expected is not conserved (abs(shortfall))."""
    probe, base, a, b, result = _disjoint_probe()
    probe.volumes[result] = 1300.0
    shortfall = probe._added_volume_shortfall(
        result, base, [a, b], [100.0, 100.0])
    assert shortfall < 0
    assert probe._pattern_copy_volume_conserved(
        result, [base, a, b], [1000.0, 100.0, 100.0], 0, 1300.0, 1e-6) is False


def test_cheap_inclusion_runs_dense_samples_only_on_box_accept():
    """Dense axis count is the 16-sample groove net (KR-A S1)."""
    assert _DENSE_INCLUSION_AXIS_COUNT == 16
    assert FeatureEvaluator._dense_interior_sample_points is (
        BooleanConfirm._dense_interior_sample_points)
