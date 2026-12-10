"""Joined body sources after a later cut, and the seed-share guard.

#4319 K4: a later cut into a joined Boss remints every face of the
fused body, so no lineage survives and sk.silhouette('Boss') read as
missing. The fused solid still holds most of the Boss seed, and it is
the one solid that does. KR-B N3 on #4319: a Common that reports
errors must not count as the seed being inside.

No Qt: the part text comes from the cache-on module, which inlines it.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for linked curves')

from kenforma.sketch import _linked as linked  # noqa: E402

from .test_sketch_linked_curves_cache_on_occ import (  # noqa: E402
    CUT, PAD_BOSS, _curve_key, _linking, _run, _warm,
)
from .test_sketch_linked_curves_join_occ import _box, _cut  # noqa: E402

# A blind hole from Boss.top, clear of the XZ plane (y = 7..13 mm) and
# of every Boss wall, so the XZ silhouette and section do not change.
HOLE = """
@part.sketch(part.plane_from_face('Boss.top'))
def hole_profile(sk):
    centre = sk.point(10.0 * mm, 10.0 * mm)
    sk.circle(centre, 3.0 * mm)
    return sk

part.cut_extrude(hole_profile, depth=4.0 * mm, name='Hole')
"""


def _holed_linking(call, consumer):
    plain = _linking(call, consumer)
    assert plain.startswith(PAD_BOSS)
    return PAD_BOSS + HOLE + plain[len(PAD_BOSS):]


@pytest.mark.parametrize('consumer', ['link_profile()', CUT],
                         ids=['called', 'consumed'])
@pytest.mark.parametrize('call', [
    "sk.silhouette('Boss')",
    "sk.intersection_curve('Boss')",
], ids=['silhouette', 'intersection'])
def test_later_cut_into_a_joined_boss_keeps_its_body(call, consumer):
    plain = _run(_linking(call, consumer))
    _warm(plain['part'])
    holed = _run(_holed_linking(call, consumer))
    _warm(holed['part'])
    assert _curve_key(holed) == _curve_key(plain)


class TestMajorityHolder:
    # mm boxes; the guard only compares shapes, so units do not matter.
    def test_joined_seed_with_a_hole_is_held_by_the_fused_solid(self):
        seed = _box(0, 0, 8, 20, 20, 18)
        fused = _cut(_box(0, 0, 0, 40, 40, 18), _box(7, 7, 14, 13, 13, 18))
        assert linked._seed_material_inside(seed, fused) is False
        assert linked._majority_holder([fused], seed) is fused

    def test_cut_away_seed_has_no_holder(self):
        seed = _box(0, 0, 0, 20, 10, 5)
        left = _cut(_box(0, 0, 0, 40, 10, 10), seed)
        assert linked._majority_holder([left], seed) is None

    def test_seed_held_by_two_solids_has_no_holder(self):
        seed = _box(0, 0, 0, 20, 10, 5)
        own = _box(0, 0, 0, 20, 10, 5)
        bigger = _box(0, 0, 0, 40, 10, 5)
        assert linked._majority_holder([own, bigger], seed) is None

    # An exact half is not a majority. The Common's volume comes back
    # as 0.5000000000000002 on some dimensions, and that must refuse
    # like 0.5 does (Kernel r747_ K1, QA2 FU-1 on #4335).
    # The margin itself refuses too, so '>' cannot become '>='
    # (KR-B r766_ N1 on #4339).
    @pytest.mark.parametrize('share', [
        None, 0.5, 0.5000000000000002,
        linked._SEED_MAJORITY + linked._SEED_INSIDE_REL,
    ], ids=['boxes', 'exact', 'float-noise', 'margin'])
    def test_seed_half_inside_has_no_holder(self, monkeypatch, share):
        seed = _box(0, 0, 0, 20, 10, 5)
        half = _box(0, 0, 0, 10, 10, 5)
        if share is not None:
            monkeypatch.setattr(
                linked, '_seed_volume_share',
                lambda _seed, _solid: share)
        assert linked._majority_holder([half], seed) is None

    def test_a_share_just_past_the_margin_is_the_holder(self, monkeypatch):
        seed = _box(0, 0, 0, 20, 10, 5)
        half = _box(0, 0, 0, 10, 10, 5)
        share = linked._SEED_MAJORITY + 2 * linked._SEED_INSIDE_REL
        monkeypatch.setattr(
            linked, '_seed_volume_share', lambda _seed, _solid: share)
        assert linked._majority_holder([half], seed) is half

    def test_seed_mostly_cut_away_has_no_holder(self):
        seed = _box(0, 0, 8, 20, 20, 18)
        left = _cut(_box(0, 0, 0, 40, 40, 18), _box(0, 0, 9, 20, 20, 18))
        assert linked._majority_holder([left], seed) is None


@pytest.mark.parametrize('done,errors', [(True, True), (False, False)],
                         ids=['done-with-errors', 'not-done'])
def test_failed_common_is_not_seed_material(monkeypatch, done, errors):
    seed = _box(0, 0, 8, 20, 20, 18)
    fused = _box(0, 0, 0, 40, 40, 18)
    assert linked._seed_material_inside(seed, fused) is True

    class _Fake:
        def __init__(self, *args, **kwargs):
            pass

        def IsDone(self):
            return done

        def HasErrors(self):
            return errors

        def Shape(self):
            return seed

    monkeypatch.setattr('OCC.Core.BRepAlgoAPI.BRepAlgoAPI_Common', _Fake)
    assert linked._seed_material_inside(seed, fused) is False
    assert linked._majority_holder([fused], seed) is None


class _Bug(Exception):
    pass


# The share refuses only the errors pythonocc raises for OCC failures;
# any other exception is a bug and must surface (QA2 FU-3 on #4335).
@pytest.mark.parametrize('exc', [RuntimeError, TypeError, ValueError, _Bug],
                         ids=['runtime', 'type', 'value', 'bug'])
def test_seed_share_refuses_only_occ_errors(monkeypatch, exc):
    seed = _box(0, 0, 8, 20, 20, 18)
    fused = _box(0, 0, 0, 40, 40, 18)

    class _Raising:
        def __init__(self, *args, **kwargs):
            raise exc('Common failed')

    monkeypatch.setattr('OCC.Core.BRepAlgoAPI.BRepAlgoAPI_Common', _Raising)
    if exc is _Bug:
        with pytest.raises(_Bug):
            linked._seed_volume_share(seed, fused)
    else:
        assert linked._seed_volume_share(seed, fused) is None
