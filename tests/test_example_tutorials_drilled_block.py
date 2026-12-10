"""
tests/test_example_tutorials_drilled_block.py
============================================
Examples backlog E1: ``drilled_block`` teaches ``part.difference``
on overlapping geometry.

``first_hour`` ships Union only — its boss sits on ``Pad.top`` and
shares no volume, so a cut there removes nothing. This sibling is
a 40 × 40 × 24 mm block and a Ø8 mm pin that goes through it.
The examples sweep already asserts the file builds. This file pins
the taught node, the hole-wall name #2519's propagator keeps, and
(when OCC is present) the volume drop FeatureEvaluator measured.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.geometry.face import FaceStatus
from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'

#: FeatureEvaluator on pythonocc 7.9.0, ``rollback_to('Block')``
#: then the full tree. The drop is the Ø8 mm through-hole.
BEFORE_MM3 = 38399.99999999999
AFTER_MM3 = 37193.62842102152
REMOVED_MM3 = 1206.3715789784692


def _run(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _kinds(part):
    return [n.kind for n in part._features if n.kind != 'sketch']


def _names(part, status):
    return {
        face.identifier for face in part.all_named_faces()
        if face.status is status
    }


class TestDrilledBlockTeachesDifference:

    def test_the_example_parses_and_runs(self):
        """The same KenformaRunner path the examples sweep uses."""
        part = _run('drilled_block.kenforma')
        assert part.name == 'drilled_block'
        assert part.part_number == 'KF-DRL-0001'
        assert _kinds(part) == ['extrude', 'extrude', 'difference']

    def test_the_taught_feature_is_the_through_hole(self):
        part = _run('drilled_block.kenforma')
        bored = part.get_feature('Bored')
        assert bored.kind == 'difference'
        assert bored.params.get('base') == 'Block'
        assert bored.params.get('tool') == 'Drill'
        assert part.get_feature('Block').kind == 'extrude'
        assert part.get_feature('Drill').kind == 'extrude'


class TestDrilledBlockNamesTheHoleWall:

    def test_the_hole_wall_is_named_and_the_tool_caps_are_gone(self):
        """#2519: the cavity wall stays; tool faces outside the
        base become REMOVED. No ghost ``Drill.top`` / ``Drill.bottom``.
        """
        part = _run('drilled_block.kenforma')
        active = _names(part, FaceStatus.ACTIVE)
        removed = _names(part, FaceStatus.REMOVED)
        assert 'Drill.lateral' in active
        assert 'Drill.top' in removed
        assert 'Drill.bottom' in removed
        ghosts = {
            name for name in active
            if name.startswith('Drill.') and name != 'Drill.lateral'
        }
        assert ghosts == set()
        assert part.named_face('Block.top')
        assert part.named_face('Block.bottom')
        assert part.named_face('Block.side_0')
        assert part.named_face('Block.side_2')


@pytest.mark.occ
class TestDrilledBlockVolumeDrop:

    def test_the_cut_removes_the_measured_hole_and_stays_valid(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP evaluate')
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from kenforma.export.step import FeatureEvaluator

        part = _run('drilled_block.kenforma')

        def volume_and_solid(body):
            _compound, solids = FeatureEvaluator(body).evaluate()
            assert len(solids) == 1
            return FeatureEvaluator._solid_volume(solids[0]), solids[0]

        after, after_solid = volume_and_solid(part)
        part.rollback_to('Block')
        before, before_solid = volume_and_solid(part)

        assert BRepCheck_Analyzer(before_solid).IsValid()
        assert BRepCheck_Analyzer(after_solid).IsValid()
        assert before == pytest.approx(BEFORE_MM3, rel=1e-6)
        assert after == pytest.approx(AFTER_MM3, rel=1e-6)
        assert (before - after) == pytest.approx(REMOVED_MM3, rel=1e-6)
        assert after < before
