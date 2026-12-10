"""
tests/test_step_boolean_warn_and_write.py
=========================================
Decision 9 warn-and-write is revoked.

**Superseded 2026-09-20.** The 2026-09-13 ruling let ``union`` /
``difference`` / ``intersection`` / ``smooth_union`` export STEP
with a warning and leave the solid unchanged. That stub is gone:

* the three sharp booleans build (see ``tests/test_boolean_builds.py``)
* ``smooth_union`` stays unbuilt and **refuses**
* ``BOOLEAN_STEP_WARN_KINDS`` is empty

This file keeps the policy half so a later change cannot quietly
put the warn-and-write branch back. The volume / B-rep half lives
in ``test_boolean_builds.py``.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.export.step import BOOLEAN_STEP_WARN_KINDS
from kenforma.geometry._propagation import (
    BOOLEAN_BUILD_KINDS,
    UNBUILT_FEATURE_KINDS,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestTheWarnSetIsRevoked:

    def test_it_is_empty(self):
        assert BOOLEAN_STEP_WARN_KINDS == frozenset()

    def test_the_three_builders_are_not_in_unbuilt(self):
        assert BOOLEAN_BUILD_KINDS == frozenset({
            'union', 'difference', 'intersection',
        })
        assert not (BOOLEAN_BUILD_KINDS & UNBUILT_FEATURE_KINDS)

    def test_smooth_union_stays_unbuilt(self):
        assert UNBUILT_FEATURE_KINDS == frozenset({'smooth_union'})

    def test_the_evaluator_has_no_warn_and_write_branch(self):
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'BOOLEAN_STEP_WARN_KINDS' in source
        assert 'warning, not a refusal' not in source
        assert 'def _apply_boolean(' in source


@pytest.mark.occ
class TestSmoothUnionRefuses:
    """The remaining unbuilt public boolean is a refuse, not a skip."""

    def setup_method(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP evaluate')

    def test_evaluate_raises(self):
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='smooth_probe', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='a_sk')
        def a_sk(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
            return sk

        a = part.extrude(a_sk, depth=1 * inch, name='A')

        @part.sketch(part.XY_plane, name='b_sk')
        def b_sk(sk):
            sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                         (3 * inch, 3 * inch), (1 * inch, 3 * inch)])
            return sk

        b = part.extrude(b_sk, depth=1 * inch, name='B')
        part.smooth_union(a, b, blend_radius=0.1 * inch, name='Op')

        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert 'smooth_union' in str(caught.value)
        assert 'does not build' in str(caught.value)
