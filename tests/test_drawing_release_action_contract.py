"""
tests/test_drawing_release_action_contract.py
=============================================
Release action preflight and content-error conversion.

``DrawingVerb.run`` for ``id='release'`` is already shipped as
``_run_release``. Existing ``tests/test_drawing_commands.py`` covers one
``.pdf`` refusal by substring, a happy capture, an existing-path block,
and ``ReleaseRefused`` / ``AnchorUnresolved`` by partial message. This
module is the remaining static action-boundary matrix:

* exact missing-path / ``.pdf`` / no-suffix refusals, with zero backend
  calls
* existing ``.tex`` bytes and directory membership left untouched
* explicit ``.tex``, case-insensitive ``.TEX``, and derived
  ``sheet.kendraw`` → adjacent ``sheet.tex``, forcing ``backend='latex'``
  and ``compile=False`` with no invented defaults
* ``ReleaseRefused`` plus every declared content-error member converted
  to a refused ``ActionResult``
* ``RuntimeError`` and ``KeyboardInterrupt`` propagating unwrapped

The tests call the public ``run`` callback from ``drawing_verbs()``.
Only ``Drawing.release`` is replaced, with a recording stub, so TeX,
converters, OCC, and the shell are not invoked. Production
``kenforma/drawing/commands.py`` and ``tests/test_drawing_commands.py``
are not edited.

Messages are independent literals, not production constants. Preflight
non-write is proven by zero stub calls. Exception cases pin conversion
and fixture state, not backend transactionality.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.drawing.backend._backend_base import (
    AnchorUnresolved,
    AnnotationUnsupported,
)
from kenforma.drawing.commands import (
    ActionResult,
    Refusal,
    _content_errors,
    drawing_verbs,
)
from kenforma.drawing.document import Drawing, DrawingMetadata, ReleaseRefused
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.orthographic import (
    UnboundFaceError,
    UnknownEndpointError,
)


# Independent oracles — not imported from _run_release / RELEASE_BACKEND.
NEEDS_PATH = 'Release needs a path.'
NEEDS_PATH_HINT = (
    'Pass path, or give the drawing a source_path to sit the LaTeX beside.'
)
PDF_MESSAGE = 'Release writes LaTeX, not .pdf.'
NO_SUFFIX_MESSAGE = 'Release writes LaTeX, not a file with no suffix.'
TEX_PATH_HINT = 'Pass a .tex path.'
EXISTS_HINT = 'Release does not overwrite an existing LaTeX file.'
REFUSED_SUMMARY = 'Release refused.'
SHEET_NOTES = 'Inspect all edges before release.'
EXISTING_NOTE_BYTES = b'See general notes on the sheet.\n'
NEIGHBOR_BYTES = b'leave this neighbor alone\n'
RELEASE_REFUSED_TEXT = 'GD&T is not release-typeset'
ANCHOR_TEXT = 'datum A has no declared position'
UNSUPPORTED_TEXT = 'weld callout is not typeset'
UNBOUND_TEXT = 'Pad.top is not bound in this view'
UNBOUND_REASON = "'Pad.top is not bound in this view'"
UNKNOWN_ENDPOINT_TEXT = 'endpoint at=centroid is unknown'
NOT_IMPLEMENTED_TEXT = 'surface finish is not implemented'
RUNTIME_TEXT = 'backend failed while writing notes'
INTERRUPT_TEXT = 'release interrupted while writing notes'

# Independent family. Not taken from _content_errors(), so a removed
# member still has a case here.
_DECLARED_CONTENT_ERRORS = (
    AnchorUnresolved,
    AnnotationUnsupported,
    UnboundFaceError,
    UnknownEndpointError,
    NotImplementedError,
)
_CONTENT_CASES = (
    (ReleaseRefused, RELEASE_REFUSED_TEXT, RELEASE_REFUSED_TEXT),
    (AnchorUnresolved, ANCHOR_TEXT, ANCHOR_TEXT),
    (AnnotationUnsupported, UNSUPPORTED_TEXT, UNSUPPORTED_TEXT),
    (UnboundFaceError, UNBOUND_TEXT, UNBOUND_REASON),
    (UnknownEndpointError, UNKNOWN_ENDPOINT_TEXT, UNKNOWN_ENDPOINT_TEXT),
    (NotImplementedError, NOT_IMPLEMENTED_TEXT, NOT_IMPLEMENTED_TEXT),
)


class _ReleaseProbe:
    """Recording stand-in for ``Drawing.release``. Never writes or compiles."""

    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def __call__(self, path, **kwargs):
        self.calls.append((path, dict(kwargs)))
        if self.error is not None:
            raise self.error
        return path


def _release_verb():
    """The shipped ``release`` action, from ``drawing_verbs()``."""
    matches = [verb for verb in drawing_verbs() if verb.id == 'release']
    assert len(matches) == 1
    verb = matches[0]
    assert verb.kind == 'action'
    assert callable(verb.run)
    return verb


def _blank_drawing(*, source_path=None, notes=SHEET_NOTES):
    drawing = Drawing(
        sheet=Sheet.A(scale='1:1'),
        metadata=DrawingMetadata(title='Release action sheet', notes=notes),
        source_path=source_path,
    )
    return drawing


def _install_probe(drawing, error=None):
    probe = _ReleaseProbe(error=error)
    drawing.release = probe
    return probe


def _drawing_state(drawing):
    """Live drawing fields the action must not rewrite."""
    return (
        drawing.source_path,
        id(drawing.source_path) if drawing.source_path is not None else None,
        drawing.metadata,
        drawing.metadata.notes,
        drawing.metadata.title,
        drawing.sheet,
        tuple(drawing.views),
        tuple(drawing.annotations),
        tuple(drawing.part_refs),
        tuple(drawing.revisions),
        drawing.release_info,
        drawing.pinned_relevance_hash,
        drawing.last_export_skips,
        drawing.last_export_paths,
        drawing.default_tolerance,
    )


def _assert_refused(result, *, message, hint):
    assert isinstance(result, ActionResult)
    assert type(result.refused) is Refusal
    assert result.refused.message == message
    assert result.refused.hint == hint
    assert result.summary == message
    assert result.path is None
    assert result.findings == ()


def _assert_unchanged(drawing, before, path=None, path_id=None):
    assert _drawing_state(drawing) == before
    if path is not None:
        assert id(path) == path_id
        assert path == Path(path)


def test_release_preflight_exact_and_no_backend_calls(tmp_path):
    verb = _release_verb()

    drawing = _blank_drawing()
    assert drawing.source_path is None
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing)
    _assert_refused(result, message=NEEDS_PATH, hint=NEEDS_PATH_HINT)
    assert probe.calls == []
    _assert_unchanged(drawing, before)

    pdf = tmp_path / 'sheet.pdf'
    pdf_id = id(pdf)
    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=pdf)
    _assert_refused(result, message=PDF_MESSAGE, hint=TEX_PATH_HINT)
    assert probe.calls == []
    _assert_unchanged(drawing, before, path=pdf, path_id=pdf_id)
    assert not pdf.exists()

    bare = tmp_path / 'sheet'
    bare_id = id(bare)
    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=bare)
    _assert_refused(result, message=NO_SUFFIX_MESSAGE, hint=TEX_PATH_HINT)
    assert probe.calls == []
    _assert_unchanged(drawing, before, path=bare, path_id=bare_id)
    assert not bare.exists()

    existing = tmp_path / 'sheet.tex'
    existing.write_bytes(EXISTING_NOTE_BYTES)
    existing_id = id(existing)
    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=existing)
    _assert_refused(
        result,
        message=f'{existing} already exists.',
        hint=EXISTS_HINT,
    )
    assert probe.calls == []
    _assert_unchanged(drawing, before, path=existing, path_id=existing_id)
    assert existing.read_bytes() == EXISTING_NOTE_BYTES


def test_existing_tex_bytes_untouched(tmp_path):
    verb = _release_verb()
    existing = tmp_path / 'sheet.tex'
    neighbor = tmp_path / 'keep.txt'
    existing.write_bytes(EXISTING_NOTE_BYTES)
    neighbor.write_bytes(NEIGHBOR_BYTES)
    names_before = sorted(path.name for path in tmp_path.iterdir())
    bytes_before = {
        path.name: path.read_bytes()
        for path in tmp_path.iterdir()
        if path.is_file()
    }

    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    existing_id = id(existing)
    result = verb.run(drawing, path=existing)
    _assert_refused(
        result,
        message=f'{existing} already exists.',
        hint=EXISTS_HINT,
    )
    assert probe.calls == []
    _assert_unchanged(drawing, before, path=existing, path_id=existing_id)

    names_after = sorted(path.name for path in tmp_path.iterdir())
    bytes_after = {
        path.name: path.read_bytes()
        for path in tmp_path.iterdir()
        if path.is_file()
    }
    assert names_after == names_before
    assert bytes_after == bytes_before
    assert existing.read_bytes() == EXISTING_NOTE_BYTES
    assert neighbor.read_bytes() == NEIGHBOR_BYTES


def test_release_explicit_and_derived_paths_force_latex_no_compile(tmp_path):
    verb = _release_verb()
    forced_kwargs = {'backend': 'latex', 'compile': False}

    explicit = tmp_path / 'sheet.tex'
    explicit_id = id(explicit)
    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=explicit)
    assert probe.calls == [(explicit, forced_kwargs)]
    assert isinstance(result, ActionResult)
    assert result.refused is None
    assert result.path == explicit
    assert result.summary == f'Wrote release LaTeX to {explicit}.'
    assert result.findings == ()
    _assert_unchanged(drawing, before, path=explicit, path_id=explicit_id)
    assert not explicit.exists()

    upper = tmp_path / 'sheet.TEX'
    upper_id = id(upper)
    drawing = _blank_drawing()
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=upper)
    assert len(probe.calls) == 1
    called_path, called_kwargs = probe.calls[0]
    assert called_path == upper
    assert called_path.suffix == '.TEX'
    assert called_kwargs == forced_kwargs
    assert result.refused is None
    assert result.path == upper
    assert result.summary == f'Wrote release LaTeX to {upper}.'
    _assert_unchanged(drawing, before, path=upper, path_id=upper_id)
    assert not upper.exists()

    source = tmp_path / 'sheet.kendraw'
    derived = tmp_path / 'sheet.tex'
    drawing = _blank_drawing(source_path=source)
    assert drawing.source_path == source
    probe = _install_probe(drawing)
    before = _drawing_state(drawing)
    result = verb.run(drawing)
    assert probe.calls == [(derived, forced_kwargs)]
    assert result.refused is None
    assert result.path == derived
    assert result.summary == f'Wrote release LaTeX to {derived}.'
    _assert_unchanged(drawing, before)
    assert drawing.source_path is source
    assert not source.exists()
    assert not derived.exists()


@pytest.mark.parametrize(
    'exc_type, ctor_text, reason',
    _CONTENT_CASES,
    ids=[case[0].__name__ for case in _CONTENT_CASES],
)
def test_declared_content_error_family_is_refused(
        tmp_path, exc_type, ctor_text, reason):
    assert _content_errors() == _DECLARED_CONTENT_ERRORS
    verb = _release_verb()
    tex = tmp_path / 'fresh.tex'
    tex_id = id(tex)
    error = exc_type(ctor_text)
    assert type(error) is exc_type
    drawing = _blank_drawing()
    probe = _install_probe(drawing, error=error)
    before = _drawing_state(drawing)
    result = verb.run(drawing, path=tex)
    assert probe.calls == [(tex, {'backend': 'latex', 'compile': False})]
    assert isinstance(result, ActionResult)
    assert type(result.refused) is Refusal
    assert result.refused.message == reason
    assert result.refused.hint == ''
    assert result.summary == REFUSED_SUMMARY
    assert result.path is None
    assert result.findings == ()
    _assert_unchanged(drawing, before, path=tex, path_id=tex_id)
    assert not tex.exists()


def test_unexpected_or_interrupt_error_propagates(tmp_path):
    verb = _release_verb()
    cases = (
        RuntimeError(RUNTIME_TEXT),
        KeyboardInterrupt(INTERRUPT_TEXT),
    )
    for error in cases:
        tex = tmp_path / f'{type(error).__name__}.tex'
        tex_id = id(tex)
        drawing = _blank_drawing()
        probe = _install_probe(drawing, error=error)
        before = _drawing_state(drawing)
        with pytest.raises(type(error)) as caught:
            verb.run(drawing, path=tex)
        assert caught.value is error
        assert caught.value.args == (error.args[0],)
        assert probe.calls == [(tex, {'backend': 'latex', 'compile': False})]
        _assert_unchanged(drawing, before, path=tex, path_id=tex_id)
        assert not tex.exists()
