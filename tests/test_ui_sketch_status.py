"""
tests/test_ui_sketch_status.py
==============================
AIDL DOF chrome: ConstraintSystemStatus → overlay labels / colours.

No Qt. Same enum as #649; kernel status is Jacobian rank.
No AIDL DSL emit.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.solver import (
    ConstraintSystemStatus,
    diagnose_constraint_status,
    diagnose_sketch,
    entity_dof,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, inch, mm
from kenforma.color import ColorRegistry
from kenforma.solver.config import EntityDof, EntityDofReport
from kenforma.ui.sketch_status import (
    CONFLICT_GLYPH,
    CONFLICT_STROKE_PATTERN,
    CONSTRAINT_STATUS_COLOR_KEYS,
    OVERDEFINED_GLYPH,
    SketchDefinitionState,
    UNSOLVABLE_GLYPH,
    chip_label_color_key,
    chip_text_jumps,
    constraint_status_color_key,
    definition_state,
    dof_left_count,
    entity_color_key,
    entity_state_glyph,
    entity_stroke_pattern,
    report_chip_text,
    status_colour_key_tooltip,
    status_for_sketch,
    stored_system_status,
    worst_constraint_status,
)


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


def _report(status, total, **states):
    by_id = {
        entity_id: EntityDof(dof, state)
        for entity_id, (dof, state) in states.items()
    }
    return EntityDofReport(by_id=by_id, total_dof=total, status=status)


class TestChromeMapping:

    def test_chip_text_names_the_three_strings(self):
        under = ConstraintSystemStatus.UNDERCONSTRAINED
        well = ConstraintSystemStatus.WELL_CONSTRAINED
        over = ConstraintSystemStatus.OVERCONSTRAINED
        assert report_chip_text(_report(under, 4, L=(4, under))) == '4 DOF left'
        assert report_chip_text(_report(under, 3, L=(3, under))) == '3 DOF left'
        assert report_chip_text(_report(under, 1, L=(1, under))) == '1 DOF left'
        assert report_chip_text(_report(well, 0, L=(0, well))) == 'Fully constrained'
        assert report_chip_text(_report(over, 3, L=(3, over))) == 'Over-defined'
        from kenforma.ui.sketch_status import chip_paint_text
        assert chip_paint_text('Over-defined') == f'Over-defined {CONFLICT_GLYPH}'
        assert chip_paint_text('Unsolvable') == f'Unsolvable {UNSOLVABLE_GLYPH}'
        assert report_chip_text(_report(
            ConstraintSystemStatus.UNKNOWN, -1,
        )) == ''
        assert report_chip_text(_report(
            ConstraintSystemStatus.UNKNOWN, 0,
        )) == ''
        assert report_chip_text(_report(
            well, 0, L=(0, well), A=(0, ConstraintSystemStatus.UNKNOWN),
        )) == '0 DOF left · 1 unknown'
        assert report_chip_text(_report(
            under, 3, L=(3, under), A=(0, ConstraintSystemStatus.UNKNOWN),
            B=(0, ConstraintSystemStatus.UNKNOWN),
        )) == '3 DOF left · 2 unknown'
        assert chip_text_jumps('3 DOF left · 2 unknown') is True
        assert chip_text_jumps('0 DOF left · 1 unknown') is False
        assert chip_text_jumps('4 DOF left') is True
        assert chip_label_color_key('0 DOF left · 1 unknown') == (
            'underconstrained'
        )

    def test_dof_left_count_accepts_both_literals(self):
        assert dof_left_count('4 DOF left') == 4
        assert dof_left_count('3 DOF left · 2 unknown') == 3
        assert dof_left_count('0 DOF left · 2 unknown') == 0
        assert dof_left_count('Fully constrained') is None
        assert dof_left_count('Over-defined') is None

    def test_colour_keys_match_the_overlay_palette(self):
        assert constraint_status_color_key(
            ConstraintSystemStatus.UNDERCONSTRAINED) == 'underconstrained'
        assert constraint_status_color_key(
            ConstraintSystemStatus.WELL_CONSTRAINED) == 'well_constrained'
        assert constraint_status_color_key(
            ConstraintSystemStatus.OVERCONSTRAINED) == 'overconstrained'
        assert constraint_status_color_key(
            ConstraintSystemStatus.UNKNOWN) == 'active'
        assert entity_color_key(
            ConstraintSystemStatus.UNDERCONSTRAINED) == 'underconstrained'
        assert entity_color_key(
            ConstraintSystemStatus.UNKNOWN) == 'active'

    def test_every_mapped_status_has_a_colour_key(self):
        for status in CONSTRAINT_STATUS_COLOR_KEYS:
            assert CONSTRAINT_STATUS_COLOR_KEYS[status]


class TestWorstStatus:

    def test_empty_is_unknown(self):
        assert worst_constraint_status(()) is ConstraintSystemStatus.UNKNOWN

    def test_over_beats_under_beats_well(self):
        assert worst_constraint_status((
            ConstraintSystemStatus.WELL_CONSTRAINED,
            ConstraintSystemStatus.UNDERCONSTRAINED,
        )) is ConstraintSystemStatus.UNDERCONSTRAINED
        assert worst_constraint_status((
            ConstraintSystemStatus.UNDERCONSTRAINED,
            ConstraintSystemStatus.OVERCONSTRAINED,
        )) is ConstraintSystemStatus.OVERCONSTRAINED

    def test_accepts_enum_values(self):
        assert worst_constraint_status((
            'well_constrained', 'overconstrained',
        )) is ConstraintSystemStatus.OVERCONSTRAINED


class TestDiagnoseSketch:

    def test_a_free_point_is_underconstrained(self):
        sk = _sketch()
        sk.point(1.0 * inch, 0.0 * inch, name='A')
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED
        assert stored_system_status(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_origin_only_is_well_constrained(self):
        """Origin is registry-fixed; no free vars, no residuals."""
        sk = _sketch()
        assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_fixed_and_coincident_is_well_constrained(self):
        """Chrome still consumes WELL from the rank path."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
        assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_more_residuals_than_free_vars_is_overconstrained(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        # 4 free coords. Each fixed_point is two residuals; coincident
        # is two more → 6 residuals > 4 free.
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.coincident(a, b))
        assert diagnose_sketch(sk) is ConstraintSystemStatus.OVERCONSTRAINED

    def test_status_for_sketch_prefers_a_stored_solve(self):
        sk = _sketch()
        sk.point(1.0 * inch, 0.0 * inch, name='A')
        sk._system_status = ConstraintSystemStatus.WELL_CONSTRAINED
        assert status_for_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_count_fallback_and_rank_share_the_chrome_enum(self):
        assert diagnose_constraint_status(2, 0) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)
        assert diagnose_constraint_status(2, 2) is (
            ConstraintSystemStatus.WELL_CONSTRAINED)
        assert diagnose_constraint_status(1, 3) is (
            ConstraintSystemStatus.OVERCONSTRAINED)
        assert diagnose_constraint_status(4, 4, rank=2) is (
            ConstraintSystemStatus.OVERCONSTRAINED)
        assert set(ConstraintSystemStatus) == {
            ConstraintSystemStatus.UNKNOWN,
            ConstraintSystemStatus.WELL_CONSTRAINED,
            ConstraintSystemStatus.UNDERCONSTRAINED,
            ConstraintSystemStatus.OVERCONSTRAINED,
        }


class TestNoAidlDslEmit:

    def test_chrome_module_has_no_emit(self):
        path = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'sketch_status.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {node.name for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef)}
        assert 'emit' not in names
        assert not any(n.startswith('emit_') for n in names)
        text = path.read_text(encoding='utf-8')
        assert 'emit_aidl' not in text
        assert 'aidl_dsl' not in text

    def test_overlay_has_no_aidl_emit(self):
        root = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui'
        banned = []
        for path in root.glob('sketch_*.py'):
            text = path.read_text(encoding='utf-8')
            if 'emit_aidl' in text or 'aidl_dsl' in text:
                banned.append(path.name)
        assert banned == []


def _under_report():
    return _report(ConstraintSystemStatus.UNDERCONSTRAINED, 4, L=(4, ConstraintSystemStatus.UNDERCONSTRAINED))


def _fully_report():
    return _report(ConstraintSystemStatus.WELL_CONSTRAINED, 0, L=(0, ConstraintSystemStatus.WELL_CONSTRAINED))


def _conflict_report():
    return EntityDofReport(
        by_id={'L': EntityDof(3, ConstraintSystemStatus.OVERCONSTRAINED)},
        total_dof=3,
        status=ConstraintSystemStatus.OVERCONSTRAINED,
        findings=(),
        provisional=False,
        complete=True,
    )


def _unsolvable_report():
    return EntityDofReport(
        by_id={'L': EntityDof(3, ConstraintSystemStatus.UNDERCONSTRAINED)},
        total_dof=3,
        status=ConstraintSystemStatus.UNDERCONSTRAINED,
        findings=(),
        provisional=True,
        complete=True,
    )


class TestDefinitionStates:
    """Row 11: six sketch-definition states → chip text and palette key."""

    @pytest.mark.parametrize(
        'factory, dangling, state, text, key',
        [
            (_under_report, 0, SketchDefinitionState.UNDER_DEFINED,
             '4 DOF left', 'underconstrained'),
            (_fully_report, 0, SketchDefinitionState.FULLY_DEFINED,
             'Fully constrained', 'well_constrained'),
            (_conflict_report, 0, SketchDefinitionState.CONFLICT,
             'Over-defined', 'conflict'),
            (_unsolvable_report, 0, SketchDefinitionState.UNSOLVABLE,
             'Unsolvable', 'unsolvable'),
            (_fully_report, 2, SketchDefinitionState.DANGLING,
             'Dangling · 2', 'dangling'),
        ],
    )
    def test_state_text_and_key(self, factory, dangling, state, text, key):
        report = factory()
        assert definition_state(report, dangling=dangling) == state
        assert report_chip_text(report, dangling=dangling) == text
        assert chip_label_color_key(text) == key

    def test_driven_is_a_palette_key_not_a_chip_state(self):
        assert SketchDefinitionState.DRIVEN == 'driven'
        assert chip_label_color_key('Fully constrained') != 'driven'

    def test_tooltip_lists_all_six_states(self):
        tip = status_colour_key_tooltip()
        assert tip == (
            'Teal: under-defined, can still move\n'
            'Paper: fully defined\n'
            'Yellow: conflict, click to list the conflicting relations\n'
            'Red: unsolvable, click to list the relations involved\n'
            'Peach: dangling, a relation points at geometry that is gone\n'
            'Grey: driven (reference) dimension'
        )
        assert tip.count('\n') == 5

    def test_painted_over_defined_chip_uses_conflict_colour(self):
        """F5: painted 'Over-defined ⚠ · N redundant' is conflict yellow."""
        assert chip_label_color_key('Over-defined ⚠ · 2 redundant') == (
            'conflict')
        assert chip_label_color_key('Over-defined ⚠') == 'conflict'

    def test_sound_under_and_fully_are_not_unsolvable(self):
        """F4: a real provisional=False report stays under / fully."""
        under = _sketch()
        a = under.point(0.0 * inch, 0.0 * inch, name='A')
        b = under.point(2.0 * inch, 1.0 * inch, name='B')
        under.line(a, b, name='L')
        under_report = entity_dof(under)
        assert under_report.provisional is False
        assert under_report.complete is True
        assert report_chip_text(under_report) == '4 DOF left'
        assert report_chip_text(under_report) != 'Unsolvable'

        fully = _sketch()
        p = fully.point(0.0 * inch, 0.0 * inch, name='P')
        q = fully.point(4.0 * inch, 2.0 * inch, name='Q')
        fully.constrain(fully.fixed_point(p), fully.coincident(p, q))
        fully_report = entity_dof(fully)
        assert fully_report.provisional is False
        assert fully_report.complete is True
        assert report_chip_text(fully_report) == 'Fully constrained'
        assert report_chip_text(fully_report) != 'Unsolvable'

    def test_six_state_colours_are_pairwise_distinct(self):
        from kenforma.ui.sketch_overlay import _SKETCH_RGBA

        keys = (
            'underconstrained', 'well_constrained', 'conflict',
            'unsolvable', 'dangling', 'driven',
        )
        for key in keys:
            assert key in _SKETCH_RGBA
            assert _SKETCH_RGBA[key][:3]  # non-black
        colours = [_SKETCH_RGBA[key] for key in keys]
        assert _SKETCH_RGBA['unsolvable'] == _SKETCH_RGBA['overconstrained']
        assert _SKETCH_RGBA['conflict'] == _SKETCH_RGBA['selected']
        assert len(set(colours)) == len(colours)

    def test_provisional_is_true_on_a_contradictory_sketch(self):
        """Kernel: provisional means the diagnosis solve failed.

        A line of length 10 mm whose ends are coincident cannot be
        placed. ``entity_dof`` reports ``provisional is True``. The
        chip is ``Over-defined`` (status OVER plus a conflicting
        finding), not Unsolvable — Unsolvable does not steal
        Conflict (Decision 5). A sound fully-defined sketch reports
        ``provisional is False``.
        """
        bad = _sketch()
        a = bad.point(0 * mm, 0 * mm, name='A')
        b = bad.point(10 * mm, 0 * mm, name='B')
        line = bad.line(a, b, name='L')
        bad.constrain(bad.length(line) == 10 * mm)
        bad.constrain(bad.coincident(a, b))
        bad_report = entity_dof(bad)
        assert bad_report.provisional is True
        assert bad_report.complete is True
        assert report_chip_text(bad_report) == 'Over-defined'
        assert definition_state(bad_report) == SketchDefinitionState.CONFLICT

        good = _sketch()
        p = good.point(0.0 * inch, 0.0 * inch, name='P')
        q = good.point(4.0 * inch, 2.0 * inch, name='Q')
        good.constrain(good.fixed_point(p), good.coincident(p, q))
        good_report = entity_dof(good)
        assert good_report.provisional is False
        assert good_report.complete is True

        clash = _sketch()
        c = clash.point(0 * mm, 0 * mm, name='C')
        d = clash.point(11 * mm, 0 * mm, name='D')
        cline = clash.line(c, d, name='M')
        clash.constrain(clash.length(cline) == 10 * mm)
        clash.constrain(clash.length(cline) == 12 * mm)
        clash_report = entity_dof(clash)
        assert clash_report.provisional is True
        assert report_chip_text(clash_report) == 'Over-defined'
        assert definition_state(clash_report) == SketchDefinitionState.CONFLICT


class TestNonColourCues:
    """#3417: conflict / over / unsolvable readable without hue."""

    def test_conflict_and_over_dash_and_unsolvable_does_not(self):
        assert entity_stroke_pattern('conflict') == CONFLICT_STROKE_PATTERN
        assert entity_stroke_pattern('overconstrained') == CONFLICT_STROKE_PATTERN
        assert entity_stroke_pattern('unsolvable') == ''
        assert entity_stroke_pattern('selected') == ''
        assert entity_stroke_pattern('active') == ''
        assert CONFLICT_STROKE_PATTERN == 'dash'

    def test_entity_glyphs_split_over_from_unsolvable(self):
        assert entity_state_glyph('overconstrained') == OVERDEFINED_GLYPH
        assert entity_state_glyph('unsolvable') == UNSOLVABLE_GLYPH
        assert entity_state_glyph('conflict') == CONFLICT_GLYPH
        assert entity_state_glyph('selected') == ''
        assert entity_state_glyph(
            'active', sketch_state=SketchDefinitionState.UNSOLVABLE,
        ) == UNSOLVABLE_GLYPH
        assert entity_state_glyph(
            'active', sketch_state=SketchDefinitionState.CONFLICT,
        ) == OVERDEFINED_GLYPH
        assert OVERDEFINED_GLYPH == '!'
        assert UNSOLVABLE_GLYPH == '?'
        assert CONFLICT_GLYPH == '⚠'

    def test_chip_names_unsolvable_apart_from_over_defined(self):
        from kenforma.ui.sketch_status import chip_paint_text

        assert chip_paint_text('Over-defined') != chip_paint_text('Unsolvable')
        assert CONFLICT_GLYPH in chip_paint_text('Over-defined')
        assert UNSOLVABLE_GLYPH in chip_paint_text('Unsolvable')
        assert chip_label_color_key('Unsolvable ?') == 'unsolvable'
