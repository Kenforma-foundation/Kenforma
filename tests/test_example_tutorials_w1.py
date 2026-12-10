"""
tests/test_example_tutorials_w1.py
==================================
Seat E week-1 one-feature tutorials: ``cut_plate``, ``filleted_block``,
``chamfered_block``.

The examples sweep already asserts each file builds. This sibling pins
that each file actually teaches the feature its name claims — a host
extrude plus one taught node — so a later rewrite that drops the cut,
the fillet, or the chamfer cannot stay green.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _run(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _kinds(part):
    return [n.kind for n in part._features if n.kind != 'sketch']


class TestCutPlateTeachesCutExtrude:

    def test_the_taught_feature_is_the_through_cut(self):
        part = _run('cut_plate.kenforma')
        assert _kinds(part) == ['extrude', 'cut_extrude']
        cut = part.get_feature('Cut1')
        assert cut.kind == 'cut_extrude'
        assert part.named_face('Slab.top')
        assert part.named_face('Cut1.wall')


class TestFilletedBlockTeachesFillet:

    def test_the_taught_feature_is_a_whole_face_fillet(self):
        part = _run('filleted_block.kenforma')
        assert _kinds(part) == ['extrude', 'fillet']
        node = part.get_feature('TopRound')
        assert node.kind == 'fillet'
        assert node.params.get('whole_face') is True
        assert node.params.get('selector') == 'Block.top'
        from kenforma.build_order import check_build_order
        assert check_build_order(part) == []


class TestChamferedBlockTeachesChamfer:

    def test_the_taught_feature_is_a_whole_face_chamfer(self):
        part = _run('chamfered_block.kenforma')
        assert _kinds(part) == ['extrude', 'chamfer']
        node = part.get_feature('TopBreak')
        assert node.kind == 'chamfer'
        assert node.params.get('whole_face') is True
        assert node.params.get('selector') == 'Pad.top'
        from kenforma.build_order import check_build_order
        assert check_build_order(part) == []
