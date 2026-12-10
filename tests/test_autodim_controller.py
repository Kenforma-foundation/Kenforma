"""
tests/test_autodim_controller.py
================================
Pure-Python tests for the "Suggest dimensions" controller.

No PyQt6 import and no network call: ``run_autodim`` takes a ``_runner``
seam and the tests hand it fakes, so nothing here needs OpenCASCADE or
an API key. Real ``DimensionIntent`` and ``CatalogNote`` records are
used throughout, since they are plain frozen dataclasses.

The widget shell is covered in tests/test_suggest_dimensions_panel.py
(display tier).
"""

from __future__ import annotations

import textwrap

import pytest

from kenforma.drawing.autodim import format_autodim_output
from kenforma.drawing.autodim._rules import CatalogNote, DimensionIntent
from kenforma.ui.autodim_controller import (
    BLOCK_HEADER,
    BLOCK_IMPORTS,
    BLOCK_NOTE,
    DIMENSION_KINDS,
    AutodimResult,
    SuggestionBlock,
    blocks_from_run,
    header_text,
    imports_block_text,
    run_autodim,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _intent(kind: str, refs: tuple, code: str) -> DimensionIntent:
    return DimensionIntent(
        kind=kind, feature_refs=refs, view_name='top', priority=1,
        suggested_pos=(10.0, 20.0), rationale='because', suggested_code=code,
    )


DIAMETRAL = _intent('diametral', ('Cut1.wall',), textwrap.dedent("""\
    d.annotate(DiametralDimension(
        circle    = top.circle(part.named_face('Cut1.wall')),
        pos       = (95, 220),
        tolerance = BilateralTol(0.025),
    ))"""))

LINEAR = _intent('linear', ('Boss1.side_0', 'Boss1.side_2'), textwrap.dedent("""\
    d.annotate(LinearDimension(
        a    = top.edge(part.named_face('Boss1.side_0')),
        b    = top.edge(part.named_face('Boss1.side_2')),
        axis = 'x',
    ))"""))

BASELINE = _intent('baseline', ('Boss1.side_0',), textwrap.dedent("""\
    d.annotate(BaselineDimension(
        origin = top.edge(part.named_face('Boss1.side_0')),
        axis   = 'x',
    ))"""))

INFO_NOTE    = CatalogNote(severity='info',
                           message='side faces are not named', feature_kind='linear')
WARNING_NOTE = CatalogNote(severity='warning',
                           message='pattern spacing ambiguous', feature_kind='baseline')


class FakeRun:
    """Stands in for ``kenforma.drawing.AutodimRun``.

    Built with the real formatter, so ``text`` is exactly what the
    pipeline would have produced for these intents and notes.
    """

    def __init__(self, intents=(), notes=(), *, classification=None,
                 errors=(), name='bracket.kendraw', text=None):
        self.intents = tuple(intents)
        self.notes = tuple(notes)
        self.classification = classification
        self.errors = tuple(errors)
        self.text = (format_autodim_output(list(intents), list(notes),
                                           kendraw_path=name)
                     if text is None else text)

    @property
    def ok(self) -> bool:
        return not self.errors


class FakeRunner:
    """A stand-in for ``autodim_for_kendraw`` that records its kwargs."""

    def __init__(self, run=None, raises=None):
        self._run = run
        self._raises = raises
        self.calls: list = []

    def __call__(self, path, **kwargs):
        self.calls.append({'path': path, **kwargs})
        if self._raises is not None:
            raise self._raises
        return self._run if self._run is not None else FakeRun()


@pytest.fixture
def full_run():
    return FakeRun([DIAMETRAL, LINEAR, LINEAR, BASELINE],
                   [INFO_NOTE, WARNING_NOTE])


@pytest.fixture
def kendraw(tmp_path):
    """A path with the right suffix. Content is irrelevant to the fake."""
    p = tmp_path / 'thing.kendraw'
    p.write_text('# not executed by the fake runner\n', encoding='utf-8')
    return p


# ── Blocks, built from intents rather than parsed ─────────────────────────────

class TestBlocksFromRun:

    def test_an_empty_run_yields_no_blocks(self):
        assert blocks_from_run(FakeRun(text='')) == []

    def test_the_header_is_the_runs_own_summary_lines(self, full_run):
        head = blocks_from_run(full_run)[0]
        assert head.kind == BLOCK_HEADER
        assert not head.insertable
        assert 'Auto-dim suggestions for bracket.kendraw' in head.text
        # The counts line comes along, and nothing past the blank line.
        assert len(head.text.splitlines()) == 2

    def test_one_block_per_intent(self, full_run):
        dims = [b for b in blocks_from_run(full_run) if b.is_dimension]
        assert len(dims) == 4

    def test_block_text_is_the_intents_own_snippet(self, full_run):
        first = next(b for b in blocks_from_run(full_run)
                     if b.kind == 'diametral')
        assert first.text == DIAMETRAL.suggested_code

    def test_blocks_carry_the_intents_kind(self, full_run):
        kinds = [b.kind for b in blocks_from_run(full_run) if b.is_dimension]
        assert kinds == ['diametral', 'linear', 'linear', 'baseline']

    def test_kinds_are_grouped_in_the_formatters_order(self):
        """The list has to match the text pane beside it."""
        run = FakeRun([BASELINE, LINEAR, DIAMETRAL])
        kinds = [b.kind for b in blocks_from_run(run) if b.is_dimension]
        assert kinds == ['diametral', 'linear', 'baseline']

    def test_one_block_per_note_carrying_severity(self, full_run):
        notes = [b for b in blocks_from_run(full_run) if b.kind == BLOCK_NOTE]
        assert len(notes) == 2
        assert '[info] side faces are not named' in notes[0].text
        assert '[warning]' in notes[1].text

    def test_notes_are_not_insertable(self, full_run):
        assert not any(b.insertable for b in blocks_from_run(full_run)
                       if b.kind == BLOCK_NOTE)

    def test_a_run_with_notes_but_no_dimensions_has_no_imports(self):
        blocks = blocks_from_run(FakeRun([], [INFO_NOTE]))
        assert not any(b.kind == BLOCK_IMPORTS for b in blocks)
        assert any(b.kind == BLOCK_NOTE for b in blocks)

    def test_a_run_with_no_notes_has_no_note_blocks(self):
        blocks = blocks_from_run(FakeRun([DIAMETRAL]))
        assert not any(b.kind == BLOCK_NOTE for b in blocks)

    def test_every_insertable_block_is_imports_or_a_dimension(self, full_run):
        for b in blocks_from_run(full_run):
            assert b.insertable == (b.kind == BLOCK_IMPORTS
                                    or b.kind in DIMENSION_KINDS)

    def test_concatenating_insertable_blocks_is_valid_python(self, full_run):
        """What Insert all writes into the .kendraw has to parse."""
        import ast
        blocks = [b for b in blocks_from_run(full_run) if b.insertable]
        ast.parse('\n\n'.join(b.text for b in blocks))


class TestImportsBlock:

    def test_no_kinds_yields_nothing_to_import(self):
        assert imports_block_text([]) is None

    def test_one_kind_imports_it_and_the_tolerance(self):
        text = imports_block_text(['diametral'])
        assert 'DiametralDimension' in text
        assert 'BilateralTol' in text
        assert 'LinearDimension' not in text

    def test_duplicate_kinds_are_imported_once(self):
        text = imports_block_text(['linear', 'linear', 'linear'])
        assert text.count('LinearDimension') == 1

    def test_a_generator_argument_is_not_exhausted_early(self):
        """Regression: blocks_from_run passes a generator over the
        intents, and rebuilding the set per iteration dropped every
        import but the first."""
        text = imports_block_text(k for k in ('linear', 'baseline'))
        assert 'LinearDimension' in text
        assert 'BaselineDimension' in text

    def test_kinds_appear_in_the_canonical_order(self):
        text = imports_block_text(['baseline', 'linear', 'diametral'])
        assert text.index('DiametralDimension') < text.index('LinearDimension')
        assert text.index('LinearDimension') < text.index('BaselineDimension')

    @pytest.mark.parametrize('intents', [
        [DIAMETRAL],
        [LINEAR],
        [BASELINE],
        [DIAMETRAL, LINEAR],
        [DIAMETRAL, LINEAR, BASELINE],
    ])
    def test_it_matches_what_the_real_formatter_emits(self, intents):
        """This module mirrors the formatter's imports block because the
        formatter does not expose it. Pin the mirror so the two cannot
        drift apart silently."""
        run = FakeRun(intents)
        generated = imports_block_text(i.kind for i in intents)
        assert generated is not None
        assert generated in run.text


class TestHeaderText:

    def test_it_stops_at_the_first_blank_line(self, full_run):
        assert '\n\n' not in header_text(full_run.text)

    def test_empty_input_yields_empty(self):
        assert header_text('') == ''
        assert header_text(None) == ''


class TestBlockLabels:

    def test_dimension_label_names_its_faces(self):
        block = next(b for b in blocks_from_run(FakeRun([DIAMETRAL]))
                     if b.kind == 'diametral')
        assert block.label == 'diametral · Cut1.wall'

    def test_two_face_label_shows_both(self):
        block = next(b for b in blocks_from_run(FakeRun([LINEAR]))
                     if b.kind == 'linear')
        assert block.label == 'linear · Boss1.side_0 → Boss1.side_2'

    def test_repeated_face_is_not_repeated_in_the_label(self):
        code = ("d.annotate(LinearDimension(\n"
                "    a = top.edge(part.named_face('Boss1.top')),\n"
                "    b = top.edge(part.named_face('Boss1.top')),\n"
                "))")
        block = next(b for b in blocks_from_run(
                        FakeRun([_intent('linear', (), code)]))
                     if b.kind == 'linear')
        assert block.label == 'linear · Boss1.top'

    def test_label_falls_back_to_kind_and_index_without_face_refs(self):
        block = next(b for b in blocks_from_run(
                        FakeRun([_intent('linear', (), 'x = 1')]))
                     if b.kind == 'linear')
        assert block.label == 'linear 1'

    def test_note_label_shows_severity_and_message(self):
        block = next(b for b in blocks_from_run(FakeRun([], [WARNING_NOTE]))
                     if b.kind == BLOCK_NOTE)
        assert block.label == 'note [warning] · pattern spacing ambiguous'

    def test_imports_label_names_the_module(self):
        block = next(b for b in blocks_from_run(FakeRun([DIAMETRAL]))
                     if b.kind == BLOCK_IMPORTS)
        assert block.label == 'imports · kenforma.drawing.annotation'


class TestSuggestionBlock:

    def test_is_dimension_is_true_only_for_dimension_kinds(self):
        assert SuggestionBlock('linear', 'x', 'l').is_dimension
        assert not SuggestionBlock(BLOCK_NOTE, 'x', 'l').is_dimension
        assert not SuggestionBlock(BLOCK_IMPORTS, 'x', 'l').is_dimension


# ── Running ───────────────────────────────────────────────────────────────────

class TestRunAutodimHappyPath:

    def test_it_returns_the_runs_text(self, kendraw, full_run):
        result = run_autodim(kendraw, _runner=FakeRunner(full_run))
        assert result.ok
        assert result.text == full_run.text.strip('\n')

    def test_it_builds_blocks_from_the_intents(self, kendraw, full_run):
        result = run_autodim(kendraw, _runner=FakeRunner(full_run))
        assert len(result.dimension_blocks) == 4
        assert len(result.note_blocks) == 2
        assert len(result.insertable_blocks) == 5      # 4 dims + imports

    def test_it_calls_the_api_once(self, kendraw, full_run):
        """One call means the author's .kendraw is executed once per
        click, not twice as the old shim-plus-probe did."""
        runner = FakeRunner(full_run)
        run_autodim(kendraw, _runner=runner)
        assert len(runner.calls) == 1

    def test_it_passes_the_path(self, kendraw, full_run):
        runner = FakeRunner(full_run)
        run_autodim(kendraw, _runner=runner)
        assert runner.calls[0]['path'] == str(kendraw)

    def test_the_runner_is_called_with_the_path_only(self, kendraw, full_run):
        runner = FakeRunner(full_run)
        run_autodim(kendraw, _runner=runner)
        assert runner.calls[0] == {'path': str(kendraw)}

    def test_a_clean_run_has_no_warnings(self, kendraw, full_run):
        result = run_autodim(kendraw, _runner=FakeRunner(full_run))
        assert result.warnings == ()
        assert result.error == ''

class TestRunAutodimFailures:

    def test_missing_file(self, tmp_path):
        result = run_autodim(tmp_path / 'nope.kendraw', _runner=FakeRunner())
        assert not result.ok
        assert 'not found' in result.error

    def test_wrong_suffix_is_refused_without_running(self, tmp_path):
        part = tmp_path / 'part.kenforma'
        part.write_text('# a part, not a drawing\n', encoding='utf-8')
        runner = FakeRunner()
        result = run_autodim(part, _runner=runner)
        assert not result.ok
        assert 'not a .kendraw' in result.error
        assert runner.calls == []

    def test_a_pipeline_error_surfaces_its_message(self, kendraw):
        run = FakeRun(text='', errors=(
            "ERROR: autodim pipeline raised: No module named 'OCC'",
            '', 'Traceback (most recent call last):\n  ...',
        ))
        result = run_autodim(kendraw, _runner=FakeRunner(run))
        assert not result.ok
        assert result.error == "autodim pipeline raised: No module named 'OCC'"

    def test_the_error_prefix_and_traceback_are_stripped(self, kendraw):
        run = FakeRun(text='', errors=('ERROR: boom', '',
                                       'Traceback (most recent call last):'))
        result = run_autodim(kendraw, _runner=FakeRunner(run))
        assert result.error == 'boom'

    def test_a_message_without_the_prefix_still_surfaces(self, kendraw):
        run = FakeRun(text='', errors=('something went sideways',))
        result = run_autodim(kendraw, _runner=FakeRunner(run))
        assert result.error == 'something went sideways'

    def test_silent_failure_still_reports_something(self, kendraw):
        result = run_autodim(kendraw, _runner=FakeRunner(FakeRun(text='')))
        assert not result.ok
        assert result.error

    def test_a_failed_run_has_no_blocks(self, kendraw):
        result = run_autodim(kendraw, _runner=FakeRunner(FakeRun(text='')))
        assert result.blocks == ()
        assert result.insertable_blocks == []

    def test_an_api_that_raises_is_reported_not_propagated(self, kendraw):
        result = run_autodim(
            kendraw, _runner=FakeRunner(raises=RuntimeError('kaboom')))
        assert not result.ok
        assert 'kaboom' in result.error


class TestAutodimResultSummary:

    def test_summary_of_a_failed_run(self):
        assert AutodimResult(ok=False).summary() == 'no suggestions'

    def test_summary_counts_suggestions_and_notes(self, kendraw, full_run):
        result = run_autodim(kendraw, _runner=FakeRunner(full_run))
        assert result.summary() == '4 suggestions, 2 notes'

    def test_summary_singularises(self, kendraw):
        run = FakeRun([DIAMETRAL], [INFO_NOTE])
        result = run_autodim(kendraw, _runner=FakeRunner(run))
        assert result.summary() == '1 suggestion, 1 note'

# ── Against the real API ──────────────────────────────────────────────────────

class TestRealApiContract:
    """The seam is only honest if the real function has this shape."""

    def test_autodim_for_kendraw_is_importable_from_the_package(self):
        from kenforma.drawing import autodim_for_kendraw
        assert callable(autodim_for_kendraw)

    def test_it_does_not_accept_a_model_or_a_key(self):
        import inspect
        from kenforma.drawing import autodim_for_kendraw
        params = inspect.signature(autodim_for_kendraw).parameters
        assert list(params) == ['kendraw_path']

    def test_autodim_run_exposes_the_fields_the_controller_reads(self):
        from kenforma.drawing import AutodimRun
        run = AutodimRun()
        for field in ('text', 'intents', 'notes', 'classification', 'errors'):
            assert hasattr(run, field), field

    def test_a_missing_file_is_returned_as_an_error_not_raised(self, tmp_path):
        """The controller relies on errors coming back as data."""
        from kenforma.drawing import autodim_for_kendraw
        run = autodim_for_kendraw(str(tmp_path / 'nope.kendraw'))
        assert run.errors
        assert not run.ok

    def test_the_repo_drawing_runs_through_the_controller(self):
        """End to end against the real pipeline, no fake. Without
        OpenCASCADE this reports the pipeline error; with it, real
        suggestions come back. Either way the controller returns an
        AutodimResult rather than raising, and never asks for AI."""
        from pathlib import Path
        kendraw = Path(__file__).parent.parent / 'drawings' / 'bracket.kendraw'
        result = run_autodim(kendraw)
        assert isinstance(result, AutodimResult)
        assert result.ok or result.error
