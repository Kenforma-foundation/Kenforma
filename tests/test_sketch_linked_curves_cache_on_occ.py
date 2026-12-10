"""l39_309: linked body sources with the on-disk B-rep cache on.

pytest turns the cache off unless KENFORMA_BREP_CACHE_DIR is set
(disk_cache.cache_enabled), so every other linked-curves test runs
cold. Users run warm: a checkpoint resume hands back a solid whose
faces share no TShape with the freshly built seed, lineage fails, and
a joined Boss or Pad reads as missing. The linked-curves walk is cold.

No Qt: the part text is inlined here rather than imported from a UI
test module (KRB #4325 N3), so this file collects without PyQt6.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for linked curves')

from kenforma.geometry import disk_cache  # noqa: E402
from kenforma.sketch import SketchLine  # noqa: E402
from kenforma.sketch import _linked as linked  # noqa: E402

from .test_sketch_linked_curves_join_occ import (  # noqa: E402
    STEPPED_CORNERS, _corners, _found, _length_mm,
    _stepped_part,
)

# Pad 40x40x8 with a 20x20x10 Boss joined on Pad.top (the USED part of
# tests/test_ui_l39_linked_curves.py without its cut sketch).
PAD_BOSS = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='block')
z = 0.0 * mm
side = 40.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline([(z, z), (side, z), (side, side), (z, side)], name='pad')
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')

@part.sketch(part.plane_from_face('Pad.top'))
def boss_profile(sk):
    sk.polyline(
        [(z, z), (20.0 * mm, z), (20.0 * mm, 20.0 * mm), (z, 20.0 * mm)],
        name='boss',
    )
    return sk

part.extrude(boss_profile, depth=10.0 * mm, name='Boss')
"""

CUT = "part.cut_extrude(link_profile, depth=5.0 * mm, name='Cut2')"


@pytest.fixture
def cache_on(tmp_path, monkeypatch):
    root = tmp_path / 'brep-cache'
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(root))
    assert disk_cache.cache_enabled()
    assert disk_cache.checkpoints_enabled()
    return root


def _run(src):
    g = {}
    exec(compile(src, '<l39_309>', 'exec'), g)
    return g


def _linking(call, consumer):
    return (PAD_BOSS + '\n@part.sketch(part.XZ_plane)\n'
            'def link_profile(sk):\n'
            f'    {call}\n'
            '    return sk\n\n' + consumer + '\n')


def _link_sketch(g):
    for node in g['part']._features:
        if node.kind == 'sketch' and node.name == 'link_profile':
            return node.params['sketch']
    raise AssertionError('no sketch link_profile')


def _curve_key(g):
    found = linked.linked_entities(_link_sketch(g))
    assert found
    return sorted(
        (round(x * 1000.0, 6) + 0.0, round(y * 1000.0, 6) + 0.0)
        for entity in found for x, y in linked._points_si(entity))


def _warm(part):
    """The run the user just did: a full evaluate that stores checkpoints."""
    from kenforma.export.step import FeatureEvaluator
    FeatureEvaluator(part, posed=False).evaluate()
    return part


def _pad_boss_part():
    return _run(PAD_BOSS)['part']


def _wrote_entries(root) -> bool:
    return root.exists() and any(p.is_file() for p in root.rglob('*'))


def _kbc_files(root) -> int:
    return sum(1 for _ in root.rglob('*.kbc')) if root.exists() else 0


# The 8 result cells below (this class, cold-dir and warm-dir, and
# test_consumed_sketch_matches_the_called_sketch) are cache-on
# correctness pins (Lead 2, 21:57 CT on l39_321). With the majority
# holder in, reverting the cold linked walk alone (use_cache=True in
# _evaluate_model; QA2 FU-2 on #4330) changes none of their results:
# the use_cache=False spy, test_linked_walk_asks_for_a_cold_evaluate,
# is the single-revert pin. The 8 cells fail when the revert and the
# holder are both removed. Cells that passed either way (Boss on the
# stepped part, Boss silhouette and intersection on the Pad/Boss part,
# the face sources under a thin cut) are left to the cold-cache tests
# in test_sketch_linked_curves_join_occ.py and
# test_sketch_linked_curves_consumed_occ.py.
@pytest.mark.parametrize('rounds', [1, 2], ids=['cold-dir', 'warm-dir'])
class TestCacheOnJoinedSources:
    def test_pad_silhouette_of_the_stepped_body_closes(
            self, cache_on, rounds):
        for _ in range(rounds):
            found = _found(_warm(_stepped_part()), 'silhouette', 'Pad')
        assert len(found) == 6
        assert all(isinstance(e, SketchLine) for e in found)
        assert _corners(found) == STEPPED_CORNERS
        assert _length_mm(found) == pytest.approx(116.0, abs=1e-6)
        assert _wrote_entries(cache_on)

    def test_pad_intersection_of_the_pad_boss_part(self, cache_on, rounds):
        for _ in range(rounds):
            found = _found(_warm(_pad_boss_part()), 'intersection_curve', 'Pad')
        assert len(found) == 4
        assert _length_mm(found) == pytest.approx(96.0, abs=1e-6)
        assert _wrote_entries(cache_on)


@pytest.mark.parametrize('call', [
    "sk.intersection_curve('Pad')",
    "sk.silhouette('Boss')",
    "sk.silhouette('Pad')",
    "sk.intersection_curve('Boss')",
], ids=['pad-intersection', 'boss-silhouette', 'pad-silhouette',
        'boss-intersection'])
def test_consumed_sketch_matches_the_called_sketch(cache_on, call):
    # #4325's pre-sketch walk (_pre_sketch_compound) goes through the
    # same _evaluate_model, so a sketch consumed by a later cut must
    # still read what the unconsumed sketch reads. The first run fills
    # an empty cache dir and resumes nothing, so every cell runs twice:
    # the second run is the one a checkpoint resume can break.
    called = _run(_linking(call, 'link_profile()'))
    for _ in range(2):
        used = _run(_linking(call, CUT))
        _warm(used['part'])
    assert _curve_key(used) == _curve_key(called)
    assert _wrote_entries(cache_on)


def test_linked_walk_writes_the_queued_checkpoints(cache_on):
    # A cold evaluate drops the process-wide checkpoint queue, so the
    # linked walk must write the model run's prefixes first (Kernel K1
    # / KR-B N1 / QA2 FU-1 on #4330).
    from kenforma.export.step import FeatureEvaluator
    part = _pad_boss_part()
    disk_cache.flush_pending_checkpoints()
    for path in cache_on.rglob('*'):
        if path.is_file():
            path.unlink()
    FeatureEvaluator(part, posed=False).evaluate()
    queued = disk_cache.pending_checkpoints()
    written = _kbc_files(cache_on)
    assert queued >= 1
    linked._evaluate_model(part, stop_after='Pad')
    assert disk_cache.pending_checkpoints() == 0
    assert _kbc_files(cache_on) == written + queued


def test_linked_walk_asks_for_a_cold_evaluate(monkeypatch):
    from kenforma.export.step import FeatureEvaluator
    seen = []
    real = FeatureEvaluator.evaluate

    def spy(self, *a, **k):
        seen.append(k.get('use_cache', True))
        return real(self, *a, **k)

    monkeypatch.setattr(FeatureEvaluator, 'evaluate', spy)
    linked._evaluate_model(_stepped_part(), stop_after='Boss')
    assert seen == [False]
