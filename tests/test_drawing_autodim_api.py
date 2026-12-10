"""
tests/test_drawing_autodim_api.py
=================================
Tests for ``autodim_for_kendraw`` — the programmatic surface behind
``kenforma autodim``.

The CLI is a thin printer over this function, so these tests cover the
outcomes the CLI turns into exit codes and stderr lines: a missing
file, a file that raises, a file with no Drawing, a file with no part
ref, and a clean run. The optional LLM polish, and
``tests/test_drawing_autodim_polish.py``, were removed before the
public release (2026-09-26). Deterministic output is what these
tests pin.

Most of these need no OCC: the failure paths never reach the geometry
pipeline. The end-to-end run does, and is marked accordingly.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from kenforma.drawing.autodim_api import AutodimRun, autodim_for_kendraw


REPO_ROOT = Path(__file__).parent.parent


# ── AutodimRun ────────────────────────────────────────────────────────────────

class TestAutodimRun:

    def test_defaults_are_empty_and_ok(self):
        run = AutodimRun()
        assert run.text == ''
        assert run.intents == ()
        assert run.notes == ()
        assert run.classification is None
        assert run.errors == ()
        assert run.ok

    def test_errors_make_it_not_ok(self):
        run = AutodimRun(errors=('ERROR: boom',))
        assert not run.ok

    def test_is_frozen(self):
        run = AutodimRun()
        with pytest.raises(Exception):
            run.text = 'nope'


# ── Failure paths (no OCC needed) ─────────────────────────────────────────────

class TestFailurePaths:

    def test_missing_file(self, tmp_path):
        run = autodim_for_kendraw(tmp_path / 'nope.kendraw')
        assert not run.ok
        assert len(run.errors) == 1
        assert 'not found' in run.errors[0]
        # Nothing to show the user.
        assert run.text == ''
        assert run.intents == ()

    def test_kendraw_that_raises(self, tmp_path):
        bad = tmp_path / 'bad.kendraw'
        bad.write_text('raise RuntimeError("boom")\n', encoding='utf-8')
        run = autodim_for_kendraw(bad)
        assert not run.ok
        assert 'failed to execute bad.kendraw' in run.errors[0]
        assert 'boom' in run.errors[0]
        # The traceback comes back too, so the CLI can print it.
        assert any('Traceback' in e for e in run.errors)
        assert run.text == ''

    def test_kendraw_without_a_drawing(self, tmp_path):
        empty = tmp_path / 'nodrawing.kendraw'
        empty.write_text('x = 1\n', encoding='utf-8')
        run = autodim_for_kendraw(empty)
        assert not run.ok
        assert 'does not define a Drawing' in run.errors[0]
        assert run.text == ''

    def test_drawing_without_a_part_ref(self, tmp_path):
        no_part = tmp_path / 'nopart.kendraw'
        no_part.write_text(textwrap.dedent('''
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        ''').lstrip(), encoding='utf-8')
        run = autodim_for_kendraw(no_part)
        assert not run.ok
        assert 'has no part_refs' in run.errors[0]
        assert run.text == ''

    def test_errors_are_plain_strings(self, tmp_path):
        # The CLI prints these straight to stderr, so they must be
        # printable as-is rather than exception objects.
        run = autodim_for_kendraw(tmp_path / 'nope.kendraw')
        assert all(isinstance(e, str) for e in run.errors)


# ── Exposed from the package root ─────────────────────────────────────────────

def test_exported_from_kenforma_drawing():
    import kenforma.drawing as drawing_pkg
    assert drawing_pkg.autodim_for_kendraw is autodim_for_kendraw
    assert drawing_pkg.AutodimRun is AutodimRun
    assert 'autodim_for_kendraw' in drawing_pkg.__all__
    assert 'AutodimRun' in drawing_pkg.__all__


def test_unknown_attribute_still_raises():
    import kenforma.drawing as drawing_pkg
    with pytest.raises(AttributeError):
        drawing_pkg.definitely_not_a_real_name


# ── End-to-end on the shipped bracket drawing ─────────────────────────────────

try:
    import OCC.Core  # noqa: F401
    OCC_AVAILABLE = True
except ImportError:
    OCC_AVAILABLE = False


@pytest.mark.occ
@pytest.mark.skipif(not OCC_AVAILABLE, reason='OCC not available')
class TestAutodimForKendrawOnBracket:

    @pytest.fixture
    def bracket_kendraw(self):
        path = REPO_ROOT / 'drawings' / 'bracket.kendraw'
        if not path.is_file():
            pytest.skip('bracket.kendraw not shipped')
        return path

    def test_clean_run(self, bracket_kendraw):
        run = autodim_for_kendraw(bracket_kendraw)
        assert run.ok
        assert run.errors == ()
        assert run.text

    def test_text_matches_the_formatter(self, bracket_kendraw):
        # `text` is exactly what the CLI prints.
        from kenforma.drawing.autodim import format_autodim_output
        run = autodim_for_kendraw(bracket_kendraw)
        assert run.text == format_autodim_output(
            list(run.intents), list(run.notes),
            kendraw_path='bracket.kendraw',
        )

    def test_intents_are_structured_not_just_text(self, bracket_kendraw):
        run = autodim_for_kendraw(bracket_kendraw)
        assert run.intents
        for intent in run.intents:
            assert intent.kind in ('diametral', 'linear', 'baseline')
            assert intent.suggested_code
            assert len(intent.suggested_pos) == 2

    def test_header_names_the_kendraw(self, bracket_kendraw):
        run = autodim_for_kendraw(bracket_kendraw)
        assert 'bracket.kendraw' in run.text.splitlines()[0]

    def test_classification_is_reported(self, bracket_kendraw):
        # The bracket carries no ITAR header, so it reads as uncontrolled.
        # Reporting the header does not start a model call.
        from kenforma.runner import Classification
        run = autodim_for_kendraw(bracket_kendraw)
        assert run.classification == Classification.UNCONTROLLED

    def test_the_call_takes_only_the_path(self, bracket_kendraw):
        import inspect
        assert list(inspect.signature(autodim_for_kendraw).parameters) == [
            'kendraw_path',
        ]
        run = autodim_for_kendraw(bracket_kendraw)
        assert run.ok

    def test_uses_the_kendraw_own_variable_names(self, bracket_kendraw):
        # bracket.kendraw names its Drawing `d`, its part `part` and
        # its view `top`, so the pasteable snippets must too.
        run = autodim_for_kendraw(bracket_kendraw)
        assert 'd.annotate(' in run.text
        assert 'part.named_face(' in run.text
        assert 'top.' in run.text

    def test_matches_the_cli(self, bracket_kendraw, capsys):
        # The CLI is meant to be a thin printer over this function.
        from types import SimpleNamespace
        from kenforma.drawing._runner import run_autodim_subcommand

        run = autodim_for_kendraw(bracket_kendraw)
        code = run_autodim_subcommand(SimpleNamespace(
            kendraw_path=str(bracket_kendraw), init_rubric=False,
        ))
        printed = capsys.readouterr().out
        assert code == 0
        assert printed.strip() == run.text.strip()
