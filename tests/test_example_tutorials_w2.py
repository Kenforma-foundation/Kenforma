"""
tests/test_example_tutorials_w2.py
==================================
Seat E week-2 one-feature tutorials: ``shelled_block``, ``gdt_pad``,
``patterned_plate``.

The examples sweep already asserts each file builds. This sibling pins
that each file actually teaches the feature its name claims, so a later
rewrite that drops the shell, the datum furniture, or the pattern
cannot stay green.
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


class TestShelledBlockTeachesShell:

    def test_the_taught_feature_is_an_open_shell(self):
        part = _run('shelled_block.kenforma')
        assert _kinds(part) == ['extrude', 'shell']
        node = part.get_feature('Skin')
        assert node.kind == 'shell'
        assert node.params.get('openings') == ['Block.top']
        assert part.named_face('Skin.inner')
        assert part.named_face('Skin.outer')
        assert part.named_face('Block.bottom')


class TestGdtPadTeachesSimpleFurniture:

    def test_the_taught_furniture_is_datums_and_flatness(self):
        from kenforma.drawing.annotation import Characteristic

        part = _run('gdt_pad.kenforma')
        assert _kinds(part) == ['extrude']
        assert sorted(part.datums) == ['A', 'B', 'C']
        assert part.named_face('Pad.bottom').datum.letter == 'A'
        assert part.named_face('Pad.side_0').datum.letter == 'B'
        assert part.named_face('Pad.side_3').datum.letter == 'C'
        declared = part.named_face('Pad.top').tolerances
        assert [t.characteristic for t in declared] == [Characteristic.FLATNESS]
        assert declared[0].datums == ()
        assert declared[0].zone.value == 0.05


class TestPatternedPlateTeachesLinearPattern:

    def test_the_taught_feature_is_the_linear_pattern(self):
        part = _run('patterned_plate.kenforma')
        assert _kinds(part) == ['extrude', 'cut_extrude', 'pattern_linear']
        node = part.get_feature('HolePattern')
        assert node.kind == 'pattern_linear'
        assert node.params.get('feature') == 'Cut1'
        assert node.params.get('direction') == '+X'
        assert node.params.get('count') == 3
        assert part.named_face('Cut1.wall')
        assert part.named_face('HolePattern.instance_1.Cut1.wall')
        assert part.named_face('HolePattern.instance_2.Cut1.wall')
