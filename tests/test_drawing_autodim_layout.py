"""
tests/test_drawing_autodim_layout.py
=====================================
Tests for Phase D4.2.e — layout pass + `kenforma autodim` CLI.

Pure-Python tests for the layout pass (sheet-bounds clamping, baseline
stacking, snippet regeneration) and the output formatter. OCC-gated
tests run autodim_drawing end-to-end on the bracket and verify the
assembled output.
"""

from __future__ import annotations

import sys
from types import SimpleNamespace
from pathlib import Path

import pytest

from kenforma.drawing.autodim import (
    DimensionIntent,
    CatalogNote,
    autodim_drawing,
    format_autodim_output,
)
from kenforma.drawing.autodim._layout import (
    _clamp_to_sheet,
    _replace_pos,
    _regenerate_snippet,
    _SHEET_MARGIN_MM,
    _BASELINE_STACK_STEP_MM,
)


# ── Test helpers ──────────────────────────────────────────────────────────────

def _axis_in(code: str) -> str:
    """Read the ``axis='x'`` argument back out of a snippet."""
    import re
    m = re.search(r"axis='([xy])'", code)
    return m.group(1) if m else ''


def _make_intent(*, kind='diametral', pos=(100, 100), view='top',
                 feature_refs=('Cut1.wall',),
                 rationale='test intent', priority=1,
                 suggested_code='d.annotate(...)\n    pos=(100.000, 100.000),\n)'):
    return DimensionIntent(
        kind=kind,
        feature_refs=feature_refs,
        view_name=view,
        priority=priority,
        suggested_pos=pos,
        rationale=rationale,
        suggested_code=suggested_code,
    )


# ── _clamp_to_sheet ───────────────────────────────────────────────────────────

class TestClampToSheet:

    def test_inside_passthrough(self):
        # Within bounds → unchanged.
        pos = _clamp_to_sheet((100, 100), 432, 279)
        assert pos == (100, 100)

    def test_right_overflow_clamped(self):
        pos = _clamp_to_sheet((500, 100), 432, 279)
        assert pos[0] == 432 - _SHEET_MARGIN_MM
        assert pos[1] == 100

    def test_top_overflow_clamped(self):
        pos = _clamp_to_sheet((100, 350), 432, 279)
        assert pos[0] == 100
        assert pos[1] == 279 - _SHEET_MARGIN_MM

    def test_negative_clamped_to_margin(self):
        pos = _clamp_to_sheet((-50, -50), 432, 279)
        assert pos == (_SHEET_MARGIN_MM, _SHEET_MARGIN_MM)

    def test_both_axes_clamped(self):
        pos = _clamp_to_sheet((-100, 500), 432, 279)
        assert pos == (_SHEET_MARGIN_MM, 279 - _SHEET_MARGIN_MM)


# ── _regenerate_snippet ───────────────────────────────────────────────────────

class TestRegenerateSnippet:

    def test_rewrites_pos_line(self):
        original_code = (
            'd.annotate(DiametralDimension(\n'
            "    circle=top.circle(part.named_face('Cut1.wall')),\n"
            '    pos=(500.000, 500.000),\n'
            '    tolerance=BilateralTol(0.025),\n'
            '))'
        )
        intent = _make_intent(pos=(500, 500), suggested_code=original_code)
        new_code = _regenerate_snippet(intent, (200.5, 100.25))
        assert 'pos=(200.500, 100.250)' in new_code
        assert 'pos=(500.000, 500.000)' not in new_code

    def test_indentation_preserved(self):
        original = '    pos=(500.000, 500.000),'
        intent = _make_intent(pos=(500, 500), suggested_code=original)
        new_code = _regenerate_snippet(intent, (200, 100))
        # 4-space indent preserved.
        assert new_code == '    pos=(200.000, 100.000),'

    def test_no_pos_line_passes_through(self):
        original = 'd.annotate(...)  # no pos here'
        intent = _make_intent(pos=(0, 0), suggested_code=original)
        new_code = _regenerate_snippet(intent, (1, 2))
        # If no pos= line exists, the snippet is returned as-is.
        assert new_code == original


# ── _replace_pos ──────────────────────────────────────────────────────────────

class TestReplacePos:

    def test_returns_new_instance(self):
        original = _make_intent(pos=(100, 100))
        new = _replace_pos(original, (200, 200), 'new code')
        assert new is not original
        assert new.suggested_pos == (200, 200)
        assert new.suggested_code == 'new code'

    def test_other_fields_preserved(self):
        original = _make_intent(
            pos=(100, 100), kind='diametral', view='top', priority=2,
            rationale='specific note', feature_refs=('a', 'b'),
        )
        new = _replace_pos(original, (200, 200), 'new code')
        assert new.kind == 'diametral'
        assert new.view_name == 'top'
        assert new.priority == 2
        assert new.rationale == 'specific note'
        assert new.feature_refs == ('a', 'b')


# ── autodim_drawing end-to-end (mocked rules) ─────────────────────────────────

class TestAutodimDrawing:
    """The layout pass calls catalog + 3 rules under the hood. To
    test it without OCC, we monkeypatch the rule functions to return
    fixed intents/notes."""

    def _patch_rules(self, monkeypatch, intents_per_rule, notes_per_rule=None):
        """Set up monkeypatches so each rule returns a canned list."""
        import kenforma.drawing.autodim._layout as layout_mod
        # We also need build_feature_catalog to not require OCC.
        from kenforma.drawing.autodim import FeatureCatalog
        empty_catalog = FeatureCatalog(
            part_name='stub',
            cylinders=(), linear_edges=(), hole_patterns=(),
            bbox=(0, 0, 0, 100, 50, 10),
        )

        def fake_build(part):
            return empty_catalog
        monkeypatch.setattr(
            'kenforma.drawing.autodim.build_feature_catalog', fake_build,
        )
        monkeypatch.setattr(layout_mod, 'build_feature_catalog', fake_build,
                            raising=False)

        # Each of the three rules just returns its pre-set intents.
        rules = ['diametral_rule', 'linear_rule', 'baseline_rule']
        for i, name in enumerate(rules):
            intents = intents_per_rule[i] if i < len(intents_per_rule) else []
            notes   = notes_per_rule[i] if notes_per_rule and i < len(notes_per_rule) else []
            def make_rule(intents_, notes_):
                return lambda catalog, **kw: (intents_, notes_)
            fake_rule = make_rule(intents, notes)
            monkeypatch.setattr(
                f'kenforma.drawing.autodim.{name}', fake_rule,
            )

    def _make_drawing_and_part(self, sheet_w=432, sheet_h=279):
        sheet = SimpleNamespace(width_mm=sheet_w, height_mm=sheet_h)
        return SimpleNamespace(sheet=sheet, views=[]), SimpleNamespace()

    def test_collects_intents_from_all_three_rules(self, monkeypatch):
        intents = [
            _make_intent(kind='diametral'),
            _make_intent(kind='linear'),
            _make_intent(kind='baseline'),
        ]
        self._patch_rules(
            monkeypatch,
            intents_per_rule=[[intents[0]], [intents[1]], [intents[2]]],
        )
        drawing, part = self._make_drawing_and_part()
        result_intents, result_notes = autodim_drawing(drawing, part)
        assert len(result_intents) == 3
        kinds = {i.kind for i in result_intents}
        assert kinds == {'diametral', 'linear', 'baseline'}

    def test_notes_concatenated(self, monkeypatch):
        notes = [
            CatalogNote(severity='info', message='from linear',
                        feature_kind='linear'),
        ]
        self._patch_rules(
            monkeypatch,
            intents_per_rule=[[], [], []],
            notes_per_rule=[[], notes, []],
        )
        drawing, part = self._make_drawing_and_part()
        _, result_notes = autodim_drawing(drawing, part)
        assert len(result_notes) == 1

    def test_off_sheet_pos_clamped(self, monkeypatch):
        # Intent with pos far off the sheet → should be clamped.
        intent = _make_intent(
            kind='diametral', pos=(1000, 1000),
            suggested_code='d.annotate(\n    pos=(1000.000, 1000.000),\n)',
        )
        self._patch_rules(monkeypatch, intents_per_rule=[[intent], [], []])
        drawing, part = self._make_drawing_and_part(sheet_w=432, sheet_h=279)

        result, _ = autodim_drawing(drawing, part)
        assert result[0].suggested_pos[0] <= 432 - _SHEET_MARGIN_MM
        assert result[0].suggested_pos[1] <= 279 - _SHEET_MARGIN_MM

    def test_clamping_regenerates_snippet(self, monkeypatch):
        intent = _make_intent(
            kind='diametral', pos=(1000, 1000),
            suggested_code=(
                'd.annotate(DiametralDimension(\n'
                '    pos=(1000.000, 1000.000),\n'
                '))'
            ),
        )
        self._patch_rules(monkeypatch, intents_per_rule=[[intent], [], []])
        drawing, part = self._make_drawing_and_part(sheet_w=432, sheet_h=279)

        result, _ = autodim_drawing(drawing, part)
        # Snippet should mention the new pos, not the old.
        assert 'pos=(1000.000, 1000.000)' not in result[0].suggested_code

    def test_baseline_chain_stacks(self, monkeypatch):
        # 3 baseline intents on the same view with the same pos and
        # X-axis rationale → 3 different positions after layout.
        intents = [
            _make_intent(
                kind='baseline', pos=(216, 260), view='top',
                rationale='X-axis hole position (1)',
            ),
            _make_intent(
                kind='baseline', pos=(216, 260), view='top',
                rationale='X-axis hole position (2)',
            ),
            _make_intent(
                kind='baseline', pos=(216, 260), view='top',
                rationale='X-axis hole position (3)',
            ),
        ]
        self._patch_rules(monkeypatch, intents_per_rule=[[], [], intents])
        drawing, part = self._make_drawing_and_part()

        result, _ = autodim_drawing(drawing, part)
        # All 3 intents survived.
        baselines = [i for i in result if i.kind == 'baseline']
        assert len(baselines) == 3
        # Their Y positions differ (X-axis baselines stack vertically).
        y_positions = [i.suggested_pos[1] for i in baselines]
        assert len(set(y_positions)) == 3

    def test_baseline_chain_y_axis_stacks_horizontally(self, monkeypatch):
        # Y-axis baselines stack along X (rather than Y).
        intents = [
            _make_intent(
                kind='baseline', pos=(300, 180), view='top',
                rationale='Y-axis hole position (1)',
            ),
            _make_intent(
                kind='baseline', pos=(300, 180), view='top',
                rationale='Y-axis hole position (2)',
            ),
        ]
        self._patch_rules(monkeypatch, intents_per_rule=[[], [], intents])
        drawing, part = self._make_drawing_and_part()

        result, _ = autodim_drawing(drawing, part)
        baselines = [i for i in result if i.kind == 'baseline']
        x_positions = [i.suggested_pos[0] for i in baselines]
        assert len(set(x_positions)) == 2


# ── format_autodim_output ─────────────────────────────────────────────────────

class TestFormatAutodimOutput:

    def test_empty_intents_and_notes(self):
        output = format_autodim_output([], [])
        # Still includes a header line.
        assert '# Auto-dim' in output
        # Mentions no dimensions.
        assert 'no dimensions' in output.lower()

    def test_kendraw_path_in_header(self):
        output = format_autodim_output(
            [], [], kendraw_path='drawings/bracket.kendraw',
        )
        assert 'drawings/bracket.kendraw' in output

    def test_imports_block_only_for_kinds_present(self):
        intent = _make_intent(kind='diametral')
        output = format_autodim_output([intent], [])
        assert 'DiametralDimension' in output
        assert 'LinearDimension' not in output
        assert 'BaselineDimension' not in output
        # BilateralTol is always included when any dim is present.
        assert 'BilateralTol' in output

    def test_imports_block_all_kinds(self):
        intents = [
            _make_intent(kind='diametral'),
            _make_intent(kind='linear'),
            _make_intent(kind='baseline'),
        ]
        output = format_autodim_output(intents, [])
        assert 'DiametralDimension' in output
        assert 'LinearDimension' in output
        assert 'BaselineDimension' in output

    def test_no_imports_block_when_no_intents(self):
        notes = [
            CatalogNote(severity='info', message='nothing to dim',
                        feature_kind='linear'),
        ]
        output = format_autodim_output([], notes)
        assert 'from kenforma.drawing.annotation' not in output

    def test_intents_grouped_by_kind(self):
        intents = [
            _make_intent(kind='linear', suggested_code='# LINEAR INTENT'),
            _make_intent(kind='diametral', suggested_code='# DIAMETRAL INTENT'),
            _make_intent(kind='baseline', suggested_code='# BASELINE INTENT'),
        ]
        output = format_autodim_output(intents, [])
        # Diametral comes first regardless of input order.
        d_idx = output.find('# DIAMETRAL INTENT')
        l_idx = output.find('# LINEAR INTENT')
        b_idx = output.find('# BASELINE INTENT')
        assert d_idx < l_idx < b_idx

    def test_section_headers_show_counts(self):
        intents = [
            _make_intent(kind='diametral', suggested_code='d#1'),
            _make_intent(kind='diametral', suggested_code='d#2'),
        ]
        output = format_autodim_output(intents, [])
        # The "Diametral dimensions (2)" section header appears.
        assert '(2)' in output

    def test_notes_section_appears_when_notes_present(self):
        notes = [
            CatalogNote(severity='info', message='x not addressable',
                        feature_kind='linear'),
        ]
        output = format_autodim_output([], notes)
        assert 'Notes' in output
        assert 'x not addressable' in output

    def test_no_notes_section_when_no_notes(self):
        output = format_autodim_output([_make_intent()], [])
        # No "Notes" header.
        assert 'Notes' not in output

    def test_summary_line_counts_correctly(self):
        intents = [
            _make_intent(kind='diametral'),
            _make_intent(kind='baseline'),
            _make_intent(kind='baseline'),
        ]
        notes = [
            CatalogNote(severity='info', message='m', feature_kind='linear'),
        ]
        output = format_autodim_output(intents, notes)
        # Summary should mention 1 diametral and 2 baseline.
        assert '1 diametral' in output
        assert '2 baseline' in output
        assert '1 note' in output

    def test_singular_note_text(self):
        notes = [
            CatalogNote(severity='info', message='m', feature_kind='linear'),
        ]
        output = format_autodim_output([], notes)
        # "1 note" not "1 notes".
        assert '1 note' in output
        assert '1 notes' not in output

    def test_plural_notes_text(self):
        notes = [
            CatalogNote(severity='info', message='m1', feature_kind='linear'),
            CatalogNote(severity='info', message='m2', feature_kind='linear'),
        ]
        output = format_autodim_output([], notes)
        assert '2 notes' in output


# ── OCC-gated end-to-end ──────────────────────────────────────────────────────

try:
    import OCC.Core  # noqa: F401
    OCC_AVAILABLE = True
except ImportError:
    OCC_AVAILABLE = False


@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestAutodimDrawingOnBracket:
    """End-to-end: load the bracket .kenforma, build a stub Drawing,
    run autodim_drawing, check the assembled output has the expected
    shape."""

    @pytest.fixture
    def bracket_setup(self):
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        from kenforma.drawing.view import OrthographicView

        bracket_path = (Path(__file__).parent.parent
                        / 'examples' / 'bracket.kenforma')
        if not bracket_path.is_file():
            pytest.skip(f'bracket fixture not at {bracket_path}')
        result = KenformaRunner().run(str(bracket_path))
        if not result.success or result.part is None:
            pytest.skip(f'bracket fixture failed: {result.errors}')

        # Build a minimal Drawing with top + front views.
        d = Drawing(sheet=Sheet.B())
        top = d.view(OrthographicView(
            part=result.part, projection='top', pos=(216, 220),
        ))
        front = d.view(OrthographicView(
            part=result.part, projection='front', pos=(216, 80),
        ))
        return d, result.part, top, front

    def test_bracket_produces_nine_intents_no_notes(self, bracket_setup):
        # The bracket is fabrication-complete as of the D4 tail:
        #   1 diametral  — 4× ⌀9.525 (one count-prefixed callout)
        #   3 linear     — X/Y/Z bbox spans (152.4 / 101.6 / 6.35)
        #                  from linear_rule
        #   5 baseline   — the 4-hole chain (38.1 / 76.2 / 114.3) plus
        #                  the two edge-to-pattern position dims
        #                  (19.05 each) from pattern_position_rule
        # and no notes: 097a098 made the Boss1.side_N faces
        # resolvable, so the X and Y bbox edges became dimensionable
        # and stopped emitting "consider adding named-face aliases"
        # info notes.
        #
        # The two position dims are BaselineDimensions rather than
        # LinearDimensions: they have to measure ALONG an axis, and
        # LinearDimension measures straight-line distance, which
        # between a datum edge and a hole centre is the diagonal
        # (26.941 mm here) rather than the 19.050 mm intended.
        d, part, top, front = bracket_setup
        intents, notes = autodim_drawing(
            d, part,
            view_var_map={id(top): 'top', id(front): 'front'},
        )
        assert len(intents) == 9
        assert notes == []

        by_kind = {}
        for i in intents:
            by_kind.setdefault(i.kind, []).append(i)
        assert len(by_kind['diametral']) == 1
        assert len(by_kind['linear']) == 3
        assert len(by_kind['baseline']) == 5

        # Every intent is priority 1 and lands on a named view.
        assert {i.priority for i in intents} == {1}
        assert {i.view_name for i in intents} == {'top', 'front'}

        # The diametral callout collapses the 4 identical holes.
        diametral = by_kind['diametral'][0]
        assert diametral.feature_refs == ('Cut1.wall',)
        assert diametral.view_name == 'top'
        assert '4× ⌀9.525 mm' in diametral.rationale
        assert 'count=4' in diametral.suggested_code

        # The three linear dims are the bbox spans. named_faces is
        # (geometric_low, geometric_high) as of c120e95, so the X span
        # reads side_3 → side_1.
        linear_refs = {i.feature_refs: i for i in by_kind['linear']}
        assert set(linear_refs) == {
            ('Boss1.side_3', 'Boss1.side_1'),    # X bbox, 152.4
            ('Boss1.side_0', 'Boss1.side_2'),    # Y bbox, 101.6
            ('Boss1.bottom', 'Boss1.top'),       # Z bbox, 6.35
        }
        assert '152.400 mm' in linear_refs[
            ('Boss1.side_3', 'Boss1.side_1')].rationale
        assert '101.600 mm' in linear_refs[
            ('Boss1.side_0', 'Boss1.side_2')].rationale
        assert '6.350 mm' in linear_refs[
            ('Boss1.bottom', 'Boss1.top')].rationale
        # The Z span is the only one that needs the front view.
        assert linear_refs[('Boss1.bottom', 'Boss1.top')].view_name == 'front'
        # Each span anchors on a bounding EDGE of each face, not the
        # face centroid: the view showing a span sees both bounding
        # faces edge-on, where a centroid anchor doesn't resolve and
        # the renderer drops the dimension.
        for intent in by_kind['linear']:
            assert '.edges[' in intent.suggested_code
            assert intent.suggested_code.count("at='midpoint'") == 2

        # Five baselines: the 4-hole chain plus the two position dims.
        chain = [i for i in by_kind['baseline']
                 if i.feature_refs[0] == 'Cut1.wall']
        positions = [i for i in by_kind['baseline']
                     if i.feature_refs[0] != 'Cut1.wall']
        assert len(chain) == 3 and len(positions) == 2

        # The chain measures each non-origin hole back to Cut1.wall at
        # the cumulative pattern spacing.
        assert [i.feature_refs[1] for i in chain] == [
            'HolePattern.instance_1.Cut1.wall',
            'HolePattern.instance_2.Cut1.wall',
            'HolePattern.instance_3.Cut1.wall',
        ]
        for level, distance in enumerate(('38.100', '76.200', '114.300')):
            assert f'level={level}' in chain[level].suggested_code
            assert f'{distance} mm from origin' in chain[level].rationale

        # Both position dims measure 19.050 mm from the geometric-low
        # side face to the first hole, one along X and one along Y.
        assert {i.feature_refs for i in positions} == {
            ('Boss1.side_3', 'Cut1.wall'),       # X edge→first hole
            ('Boss1.side_0', 'Cut1.wall'),       # Y edge→hole row
        }
        for intent in positions:
            assert '19.050 mm' in intent.suggested_code
            assert '.edges[' in intent.suggested_code
        assert {_axis_in(i.suggested_code) for i in positions} == {'x', 'y'}

    def test_bracket_output_contains_all_dim_kinds(self, bracket_setup):
        d, part, top, front = bracket_setup
        intents, notes = autodim_drawing(
            d, part,
            view_var_map={id(top): 'top', id(front): 'front'},
        )
        kinds = {i.kind for i in intents}
        assert kinds == {'diametral', 'linear', 'baseline'}

    def test_bracket_assembled_output_well_formed(self, bracket_setup):
        d, part, top, front = bracket_setup
        intents, notes = autodim_drawing(
            d, part,
            view_var_map={id(top): 'top', id(front): 'front'},
        )
        output = format_autodim_output(
            intents, notes, kendraw_path='bracket.kendraw',
        )
        # Output contains all expected sections.
        assert 'bracket.kendraw' in output
        assert 'DiametralDimension' in output
        assert 'LinearDimension' in output
        assert 'BaselineDimension' in output
        assert 'BilateralTol' in output
        # Summary header reflects the nine-intent breakdown.
        assert '1 diametral, 3 linear, 5 baseline + 0 notes' in output
        # Per-kind section headers carry the same counts.
        assert 'Diametral dimensions (1)' in output
        assert 'Linear dimensions (3)' in output
        assert 'Baseline dimensions (5)' in output
        # No Notes section: every bounding face on the bracket is
        # addressable since 097a098, so no rule has anything to
        # report as unaddressable.
        assert 'Notes' not in output
        # Snippet syntactically resembles Python (closing-paren counts).
        assert output.count('d.annotate(') == 9
