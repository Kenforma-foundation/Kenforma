"""Hole features are later-cut tools for the guided-loft fallback (#3394).

Every ``Part.hole`` kind and the ``thread_hole`` bore are stored as
``kind='cut_extrude'`` nodes, and ``_is_cut_tool_node`` accepts
``cut_extrude`` unconditionally. These pins fail if holes ever get a
node kind of their own, which would let the viewport fallback draw a
blade copy uncut through a hole.
"""

from __future__ import annotations

import pytest

from kenforma.ui.gl import loft_fallback as lf
from kenforma.units import mm
from tests.test_gl_loft_fallback import attached_hub_patterned_guided_blades


HOLE_KINDS = ('simple', 'counterbore', 'countersink')


# Cut nodes each kind adds after the blades, in tree order.
CUT_NAMES = {
    'simple': ['H1'],
    'counterbore': ['H1_counterbore', 'H1'],
    'countersink': ['H1_countersink', 'H1'],
}


def _blades_with_hole(kind, *, name='H1'):
    part = attached_hub_patterned_guided_blades(bore=False, count=4)
    node = part.hole(
        plane=part.XY_plane, center=(0 * mm, 47 * mm), kind=kind,
        size='M3', through=True, name=name)
    return part, node


@pytest.mark.parametrize('kind', HOLE_KINDS)
def test_hole_through_a_blade_is_a_later_cut_tool(kind):
    part, node = _blades_with_hole(kind)
    added = [n for n in part.features if n.name in CUT_NAMES[kind]]
    assert [n.name for n in added] == CUT_NAMES[kind]
    assert node.name == 'H1'
    for n in added:
        assert n.kind == 'cut_extrude'
        assert lf._is_cut_tool_node(n)
    later = [n.name for n in lf._iter_later_cut_nodes(part, 'Blade')]
    assert later == CUT_NAMES[kind]


@pytest.mark.parametrize('kind', HOLE_KINDS)
def test_hole_after_the_loft_stops_it_reaching_final(kind):
    part, _node = _blades_with_hole(kind)
    assert not lf.loft_reaches_final(part, 'Blade')


def test_blade_without_a_hole_reaches_final():
    part = attached_hub_patterned_guided_blades(bore=False, count=4)
    assert lf.loft_reaches_final(part, 'Blade')
    assert list(lf._iter_later_cut_nodes(part, 'Blade')) == []


def test_suppressed_simple_hole_is_not_a_later_cut_tool():
    part, node = _blades_with_hole('simple')
    part.suppress(node.name)
    assert list(lf._iter_later_cut_nodes(part, 'Blade')) == []
