"""
tests/test_drawing_release_written_result.py
============================================
Release action reports the backend-written path, not the requested path.

``_run_release`` stores ``written = drawing.release(...)`` and returns
``path=written`` with summary ``Wrote release LaTeX to {written}.``.
``tests/test_drawing_release_action_contract.py`` already covers
preflight, latex/no-compile kwargs, and content-error conversion, but
its stub echoes the requested input, so ``result.path`` and the
summary cannot tell requested from written (M10/M11).

This module is that remaining pin. It obtains the live ``release``
verb from ``drawing_verbs()`` and calls its public ``run`` on a
minimal real ``Drawing``. Only that fixture instance's ``release`` is
replaced, with a recording stub that returns a different supported
``Path`` under ``tmp_path``. TeX, converters, OCC, and the shell are
not invoked. The stub writes nothing; the returned file is not claimed
to exist.

Independent assertions catch a path-only substitution and a
summary-only substitution. Production is not edited.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.drawing.commands import ActionResult, drawing_verbs
from kenforma.drawing.document import Drawing, DrawingMetadata
from kenforma.drawing.sheet import Sheet


SHEET_NOTES = 'Check edge finish before release.'
SHEET_TITLE = 'Written-path release sheet'
FORCED_KWARGS = {'backend': 'latex', 'compile': False}
WRITTEN_SUMMARY = 'Wrote release LaTeX to {path}.'


class _WrittenPathProbe:
    """Recording stand-in for ``Drawing.release``. Never writes or compiles."""

    def __init__(self, written):
        self.written = written
        self.calls = []

    def __call__(self, path, **kwargs):
        self.calls.append((path, dict(kwargs)))
        return self.written


def _release_verb():
    """The shipped ``release`` action, from ``drawing_verbs()``."""
    matches = [verb for verb in drawing_verbs() if verb.id == 'release']
    assert len(matches) == 1
    verb = matches[0]
    assert verb.kind == 'action'
    assert callable(verb.run)
    return verb


def _blank_drawing(*, source_path=None, notes=SHEET_NOTES):
    return Drawing(
        sheet=Sheet.A(scale='1:1'),
        metadata=DrawingMetadata(title=SHEET_TITLE, notes=notes),
        source_path=source_path,
    )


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


def _route_paths(tmp_path, route):
    """Fresh requested/written Paths for one route. ``requested != written``."""
    if route == 'explicit':
        requested = tmp_path / 'explicit_sheet.tex'
        written = tmp_path / 'explicit_written.tex'
        source_path = None
        run_kwargs = {'path': requested}
    elif route == 'upper':
        requested = tmp_path / 'upper_sheet.TEX'
        written = tmp_path / 'upper_written.tex'
        source_path = None
        run_kwargs = {'path': requested}
    elif route == 'derived':
        source_path = tmp_path / 'derived_sheet.kendraw'
        requested = tmp_path / 'derived_sheet.tex'
        written = tmp_path / 'derived_written.tex'
        run_kwargs = {}
    else:
        raise AssertionError(f'unknown route {route!r}')
    assert requested != written
    assert requested.parent == tmp_path
    assert written.parent == tmp_path
    return requested, written, source_path, run_kwargs


@pytest.mark.parametrize(
    'route',
    ('explicit', 'upper', 'derived'),
    ids=('explicit_tex', 'case_insensitive_TEX', 'source_path_derived_tex'),
)
def test_release_result_and_summary_follow_distinct_backend_written_path(
        tmp_path, route):
    verb = _release_verb()
    requested, written, source_path, run_kwargs = _route_paths(tmp_path, route)
    requested_id = id(requested)
    written_id = id(written)

    drawing = _blank_drawing(source_path=source_path)
    if route == 'derived':
        assert drawing.source_path is source_path
        assert drawing.source_path.with_suffix('.tex') == requested
    else:
        assert drawing.source_path is None

    probe = _WrittenPathProbe(written)
    drawing.release = probe
    before = _drawing_state(drawing)

    result = verb.run(drawing, **run_kwargs)

    # Control: preflight sent the requested/derived target, not written.
    assert len(probe.calls) == 1
    called_path, called_kwargs = probe.calls[0]
    assert called_path == requested
    assert called_path is not written
    assert called_path != written
    assert called_kwargs == FORCED_KWARGS
    if route == 'upper':
        assert called_path.suffix == '.TEX'
        assert requested.suffix == '.TEX'

    assert isinstance(result, ActionResult)
    assert result.refused is None
    assert result.findings == ()
    assert result.path == written
    assert result.path is written
    assert result.path != requested
    assert result.summary == WRITTEN_SUMMARY.format(path=written)
    assert result.summary != WRITTEN_SUMMARY.format(path=requested)

    assert _drawing_state(drawing) == before
    if source_path is not None:
        assert drawing.source_path is source_path
        assert not source_path.exists()
    else:
        assert drawing.source_path is None
        assert id(requested) == requested_id
        assert requested == Path(requested)
    assert id(written) == written_id
    assert written == Path(written)
    assert not requested.exists()
    assert not written.exists()
    names = sorted(path.name for path in tmp_path.iterdir())
    assert names == []
