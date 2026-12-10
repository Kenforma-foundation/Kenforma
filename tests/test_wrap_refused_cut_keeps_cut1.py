"""#3659: a refused wrapped cut_extrude does not spend Cut1.

A wrapped section is not a planar profile, so cut_extrude refuses it.
The refusal must name the predicted 'Cut1', leave the feature list and
the auto-name counter as they were, and the next good unnamed cut must
still be Cut1. Plain, thin= and draft= calls are all covered.
"""

from __future__ import annotations

import pytest

from kenforma.geometry.wrap_sketch import WrapLoftError
from kenforma.units import degree, mm

from tests.test_wrap_sketch import _house, _part


def _setup():
    part = _part()
    part.extrude(_house(part, part.XY_plane, 'BaseSk'), depth=20 * mm,
                 name='Base')
    wrapped = part.wrap_section(
        _house(part, part.XY_plane, 'House'), radius=40 * mm, name='Inner')
    return part, wrapped


CALLS = {
    'plain': dict(depth=10 * mm),
    'thin': dict(depth=10 * mm, thin=1 * mm),
    'draft': dict(depth=10 * mm, draft=5 * degree),
}


@pytest.mark.parametrize('kind', sorted(CALLS))
def test_a_refused_wrapped_cut_keeps_cut1(kind):
    part, wrapped = _setup()
    features = list(part._features)
    counters = dict(part._counters)
    for _ in range(3):
        with pytest.raises(WrapLoftError) as caught:
            part.cut_extrude(wrapped, **CALLS[kind])
        assert str(caught.value) == (
            "'Cut1': sketch 'House' is a wrapped section; cut_extrude "
            "needs a planar profile. Loft wrapped sections instead.")
    assert list(part._features) == features
    assert dict(part._counters) == counters
    plain = _house(part, part.XY_plane, 'Plain')
    assert part.cut_extrude(plain, depth=5 * mm).name == 'Cut1'


def test_a_named_refused_wrapped_cut_keeps_cut1():
    part, wrapped = _setup()
    with pytest.raises(WrapLoftError) as caught:
        part.cut_extrude(wrapped, depth=10 * mm, name='Groove')
    assert str(caught.value).startswith("'Groove':")
    plain = _house(part, part.XY_plane, 'Plain')
    assert part.cut_extrude(plain, depth=5 * mm).name == 'Cut1'
