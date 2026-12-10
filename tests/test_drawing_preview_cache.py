"""
tests/test_drawing_preview_cache.py
===================================
Re-rendering a drawing without re-executing it.

Executing a ``.kendraw`` rebuilds its part and re-runs the HLR
projection to arrive at a ``Drawing`` identical to the one the previous
render already had, and the preview pane did that on every F5.
``kenforma.drawing.draw_drawing`` (landed by the drawings seat) renders
a ``Drawing`` in hand, so an unchanged drawing costs a write instead.

**The whole risk here is a stale sheet**, which is worse than a slow
one: a drawing that silently shows yesterday's geometry is a drawing
somebody sends to a vendor. So most of this file is the invalidation
rule rather than the fast path -- in particular the case that is easy
to miss, where the ``.kendraw`` is untouched and the ``.kenforma``
behind it is the thing that changed.

No Qt, no OpenCASCADE: the runner and the re-render entry point are
both seams, and the fakes record what they were called with.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui.drawing_preview_controller import (
    DrawingCache,
    file_digest,
    render_drawing,
    source_fingerprint,
)

SVG_BODY = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
            '<rect width="200" height="100" fill="white"/></svg>')


# ── Fakes ─────────────────────────────────────────────────────────────────────

class FakePartRef:
    def __init__(self, path):
        self.path = path


class FakeDrawing:
    """Stands in for ``kenforma.drawing.Drawing``.

    Only ``part_refs`` matters here -- it is what tells the fingerprint
    which ``.kenforma`` files a sheet was built from.
    """

    def __init__(self, part_paths=(), name='sheet'):
        self.part_refs = [FakePartRef(p) for p in part_paths]
        self.name = name


class FakeResult:
    def __init__(self, *, output_path=None, drawing=None, success=True):
        self.success = success
        self.output_path = output_path
        self.drawing = drawing
        self.warnings = []
        self.errors = []
        self.exception = None


class Recorder:
    """A runner or a re-render entry point, whichever it is handed to."""

    def __init__(self, drawing=None, *, write=True, raises=None):
        self.drawing = drawing
        self.calls = []
        self._write = write
        self._raises = raises

    def _emit(self, out):
        written = None
        if self._write and out:
            written = Path(out)
            written.parent.mkdir(parents=True, exist_ok=True)
            written.write_text(SVG_BODY, encoding='utf-8')
        return FakeResult(output_path=written, drawing=self.drawing)

    def as_runner(self, path, **kwargs):
        self.calls.append(('execute', path, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._emit(kwargs.get('out'))

    def as_reuse(self, drawing, out, **kwargs):
        self.calls.append(('reuse', drawing, kwargs))
        if self._raises is not None:
            raise self._raises
        return self._emit(out)


@pytest.fixture
def part(tmp_path):
    p = tmp_path / 'bracket.kenforma'
    p.write_text('# part v1\n', encoding='utf-8')
    return p


@pytest.fixture
def kendraw(tmp_path):
    p = tmp_path / 'bracket.kendraw'
    p.write_text('# drawing v1\n', encoding='utf-8')
    return p


@pytest.fixture
def drawing(part):
    return FakeDrawing([part])


@pytest.fixture
def out_path(tmp_path):
    return tmp_path / 'out' / 'bracket.svg'


# ── Hashing ───────────────────────────────────────────────────────────────────

class TestFileDigest:

    def test_the_same_bytes_hash_the_same(self, tmp_path):
        a = tmp_path / 'a'
        b = tmp_path / 'b'
        a.write_text('same', encoding='utf-8')
        b.write_text('same', encoding='utf-8')
        assert file_digest(a) == file_digest(b)

    def test_different_bytes_hash_differently(self, tmp_path):
        a = tmp_path / 'a'
        a.write_text('one', encoding='utf-8')
        first = file_digest(a)
        a.write_text('two', encoding='utf-8')
        assert file_digest(a) != first

    def test_a_missing_file_has_the_empty_digest(self, tmp_path):
        assert file_digest(tmp_path / 'nope') == ''

    def test_the_empty_digest_never_matches_a_real_one(self, tmp_path):
        real = tmp_path / 'real'
        real.write_text('', encoding='utf-8')
        assert file_digest(real) != ''

    def test_mtime_alone_does_not_change_it(self, kendraw):
        """The editor autosaves on every run, so an mtime moves when
        nothing about the drawing did. Hashing content is what makes
        the cache hit in the case it exists for."""
        import os
        before = file_digest(kendraw)
        os.utime(kendraw, (0, 0))
        assert file_digest(kendraw) == before


class TestTheFingerprint:

    def test_it_covers_the_drawing_file(self, kendraw, drawing):
        before = source_fingerprint(kendraw, drawing)
        kendraw.write_text('# drawing v2\n', encoding='utf-8')
        assert source_fingerprint(kendraw, drawing) != before

    def test_it_covers_the_parts_the_drawing_loaded(self, kendraw, drawing,
                                                    part):
        before = source_fingerprint(kendraw, drawing)
        part.write_text('# part v2\n', encoding='utf-8')
        assert source_fingerprint(kendraw, drawing) != before

    def test_a_drawing_with_no_parts_still_fingerprints(self, kendraw):
        assert source_fingerprint(kendraw, FakeDrawing()) != ()

    def test_no_drawing_at_all_still_fingerprints(self, kendraw):
        assert source_fingerprint(kendraw, None) != ()

    def test_the_order_parts_were_loaded_in_does_not_matter(self, tmp_path,
                                                            kendraw):
        first = tmp_path / 'a.kenforma'
        second = tmp_path / 'b.kenforma'
        first.write_text('a', encoding='utf-8')
        second.write_text('b', encoding='utf-8')
        one = source_fingerprint(kendraw, FakeDrawing([first, second]))
        other = source_fingerprint(kendraw, FakeDrawing([second, first]))
        assert one == other

    def test_a_ref_with_no_path_is_skipped(self, kendraw, part):
        class Bare:
            path = None

        drawing = FakeDrawing([part])
        drawing.part_refs.append(Bare())
        assert source_fingerprint(kendraw, drawing)  # must not raise


# ── The cache itself ──────────────────────────────────────────────────────────

class TestTheCache:

    def test_it_starts_empty(self, kendraw):
        assert DrawingCache().get(kendraw) is None

    def test_it_hands_back_what_was_stored(self, kendraw, drawing):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        assert cache.get(kendraw) is drawing

    def test_a_different_drawing_file_misses(self, kendraw, drawing, tmp_path):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        other = tmp_path / 'other.kendraw'
        other.write_text('# other\n', encoding='utf-8')
        assert cache.get(other) is None

    def test_editing_the_drawing_invalidates_it(self, kendraw, drawing):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        kendraw.write_text('# drawing v2\n', encoding='utf-8')
        assert cache.get(kendraw) is None

    def test_editing_the_part_invalidates_it(self, kendraw, drawing, part):
        """The case worth the whole mechanism: the drawing is untouched
        and the geometry behind it is not."""
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        part.write_text('# part v2\n', encoding='utf-8')
        assert cache.get(kendraw) is None

    def test_deleting_the_part_invalidates_it(self, kendraw, drawing, part):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        part.unlink()
        assert cache.get(kendraw) is None

    def test_rewriting_a_file_with_the_same_bytes_still_hits(
            self, kendraw, drawing, part):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        part.write_text('# part v1\n', encoding='utf-8')   # identical
        assert cache.get(kendraw) is drawing

    def test_storing_nothing_clears_it(self, kendraw, drawing):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        cache.store(kendraw, None)
        assert cache.get(kendraw) is None

    def test_clear_empties_it(self, kendraw, drawing):
        cache = DrawingCache()
        cache.store(kendraw, drawing)
        cache.clear()
        assert cache.get(kendraw) is None

    def test_it_holds_one_entry(self, tmp_path, kendraw, drawing):
        """A second drawing replaces the first rather than joining it:
        the preview shows one sheet, and a Drawing holds a Part alive."""
        cache = DrawingCache()
        other = tmp_path / 'other.kendraw'
        other.write_text('# other\n', encoding='utf-8')
        cache.store(kendraw, drawing)
        cache.store(other, FakeDrawing())
        assert cache.get(kendraw) is None


# ── Through render_drawing ────────────────────────────────────────────────────

class TestRenderingThroughTheCache:

    def _render(self, kendraw, out_path, cache, recorder):
        return render_drawing(
            kendraw, out=out_path, cache=cache,
            _runner=recorder.as_runner, _reuse=recorder.as_reuse)

    def test_the_first_render_executes_the_file(self, kendraw, out_path,
                                                drawing):
        recorder = Recorder(drawing)
        result = self._render(kendraw, out_path, DrawingCache(), recorder)
        assert result.ok
        assert [call[0] for call in recorder.calls] == ['execute']

    def test_the_second_render_reuses_the_drawing(self, kendraw, out_path,
                                                  drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        self._render(kendraw, out_path, cache, recorder)
        assert [call[0] for call in recorder.calls] == ['execute', 'reuse']

    def test_the_reuse_gets_the_drawing_the_first_render_built(
            self, kendraw, out_path, drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        self._render(kendraw, out_path, cache, recorder)
        assert recorder.calls[1][1] is drawing

    def test_a_reused_render_still_produces_a_sheet(self, kendraw, out_path,
                                                    drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        result = self._render(kendraw, out_path, cache, recorder)
        assert result.ok
        assert result.svg_text.startswith('<svg')

    def test_editing_the_drawing_executes_again(self, kendraw, out_path,
                                                drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        kendraw.write_text('# drawing v2\n', encoding='utf-8')
        self._render(kendraw, out_path, cache, recorder)
        assert [call[0] for call in recorder.calls] == ['execute', 'execute']

    def test_editing_the_part_executes_again(self, kendraw, out_path,
                                             drawing, part):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        part.write_text('# part v2\n', encoding='utf-8')
        self._render(kendraw, out_path, cache, recorder)
        assert [call[0] for call in recorder.calls] == ['execute', 'execute']

    def test_a_render_that_built_no_drawing_caches_nothing(
            self, kendraw, out_path):
        cache = DrawingCache()
        recorder = Recorder(None)
        self._render(kendraw, out_path, cache, recorder)
        self._render(kendraw, out_path, cache, recorder)
        assert [call[0] for call in recorder.calls] == ['execute', 'execute']

    def test_passing_no_cache_executes_every_time(self, kendraw, out_path,
                                                  drawing):
        recorder = Recorder(drawing)
        for _ in range(3):
            render_drawing(kendraw, out=out_path, cache=None,
                           _runner=recorder.as_runner,
                           _reuse=recorder.as_reuse)
        assert [call[0] for call in recorder.calls] == ['execute'] * 3

    def test_a_raising_runner_leaves_nothing_cached(self, kendraw, out_path,
                                                    drawing):
        """Whatever the cache holds is implicated in a crash, so it goes."""
        cache = DrawingCache()
        good = Recorder(drawing)
        self._render(kendraw, out_path, cache, good)
        boom = Recorder(drawing, raises=RuntimeError('backend exploded'))
        result = self._render(kendraw, out_path, cache, boom)
        assert not result.ok
        assert cache.get(kendraw) is None

    def test_the_backend_is_passed_through_on_reuse(self, kendraw, tmp_path,
                                                    drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        out = tmp_path / 'out' / 'sheet.pdf'
        render_drawing(kendraw, out=out, backend='pdf', cache=cache,
                       _runner=recorder.as_runner, _reuse=recorder.as_reuse)
        render_drawing(kendraw, out=out, backend='pdf', cache=cache,
                       _runner=recorder.as_runner, _reuse=recorder.as_reuse)
        assert recorder.calls[1][2]['backend'] == 'pdf'

    def test_the_source_path_is_passed_through_on_reuse(self, kendraw,
                                                        out_path, drawing):
        """``draw_drawing`` has no .kendraw to derive provenance from,
        so the caller has to say where the drawing came from."""
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, cache, recorder)
        self._render(kendraw, out_path, cache, recorder)
        assert recorder.calls[1][2]['kendraw_path'] == str(kendraw)


class TestTheRealEntryPoint:
    """The seam is only honest if the real function matches it."""

    def test_draw_drawing_is_on_the_package(self):
        import kenforma.drawing as pkg
        assert 'draw_drawing' in pkg.__all__
        assert callable(pkg.draw_drawing)

    def test_it_takes_the_keywords_the_controller_passes(self):
        import inspect
        from kenforma.drawing import draw_drawing
        params = inspect.signature(draw_drawing).parameters
        for name in ('drawing', 'out', 'backend', 'kendraw_path'):
            assert name in params, name

    def test_draw_result_carries_the_drawing_back(self):
        """Without this field there is nothing to cache."""
        from kenforma.drawing._runner import DrawResult
        result = DrawResult(kendraw_path=Path('x.kendraw'), success=True)
        assert hasattr(result, 'drawing')


# ── End to end, with the real runner ──────────────────────────────────────────

KENDRAW_SOURCE = """
from pathlib import Path
from kenforma.drawing import Drawing, Sheet

# Every execution of this file appends a line. The count is how many
# times the preview actually ran the drawing, which is the thing the
# cache exists to keep at one.
with Path({log!r}).open('a', encoding='utf-8') as _log:
    _log.write('ran\\n')

d = Drawing(sheet=Sheet(297.0, 210.0))
d.metadata.title = {title!r}
"""


class TestEndToEnd:
    """No fakes: the real ``draw_kendraw_file`` and the real
    ``draw_drawing``, on a real ``.kendraw``.

    A sheet with no views needs no OpenCASCADE, so this runs on the
    cloud tier -- and it is the only test here that proves the two
    entry points actually fit together rather than that the seam does.
    """

    @pytest.fixture
    def log(self, tmp_path):
        return tmp_path / 'executions.log'

    @pytest.fixture
    def kendraw(self, tmp_path, log):
        p = tmp_path / 'sheet.kendraw'
        p.write_text(
            KENDRAW_SOURCE.format(log=str(log), title='first'),
            encoding='utf-8')
        return p

    def _runs(self, log):
        if not log.exists():
            return 0
        return len([line for line in
                    log.read_text(encoding='utf-8').splitlines() if line])

    def test_the_first_render_executes_the_drawing(self, kendraw, out_path,
                                                   log):
        cache = DrawingCache()
        result = render_drawing(kendraw, out=out_path, cache=cache)
        assert result.ok, result.error
        assert self._runs(log) == 1

    def test_the_second_render_does_not(self, kendraw, out_path, log):
        cache = DrawingCache()
        render_drawing(kendraw, out=out_path, cache=cache)
        result = render_drawing(kendraw, out=out_path, cache=cache)
        assert result.ok, result.error
        assert self._runs(log) == 1, 'the drawing was executed twice'

    def test_the_reused_render_writes_the_same_sheet(self, kendraw, out_path,
                                                     tmp_path):
        cache = DrawingCache()
        first = render_drawing(kendraw, out=out_path, cache=cache)
        second = render_drawing(kendraw, out=tmp_path / 'out' / 'again.svg',
                                cache=cache)
        assert first.svg_text == second.svg_text
        assert first.svg_text.startswith('<svg') or '<svg' in first.svg_text

    def test_editing_the_drawing_executes_it_again(self, kendraw, out_path,
                                                   log):
        cache = DrawingCache()
        render_drawing(kendraw, out=out_path, cache=cache)
        kendraw.write_text(
            KENDRAW_SOURCE.format(log=str(log), title='second'),
            encoding='utf-8')
        result = render_drawing(kendraw, out=out_path, cache=cache)
        assert result.ok, result.error
        assert self._runs(log) == 2

    def test_the_re_execution_is_what_lands_on_the_sheet(self, kendraw,
                                                         out_path, log):
        """The point of invalidating: the new title has to appear."""
        cache = DrawingCache()
        render_drawing(kendraw, out=out_path, cache=cache)
        kendraw.write_text(
            KENDRAW_SOURCE.format(log=str(log), title='second'),
            encoding='utf-8')
        result = render_drawing(kendraw, out=out_path, cache=cache)
        assert 'second' in result.svg_text

    def test_without_a_cache_it_executes_every_time(self, kendraw, out_path,
                                                    log):
        render_drawing(kendraw, out=out_path, cache=None)
        render_drawing(kendraw, out=out_path, cache=None)
        assert self._runs(log) == 2


# ── The Drawing the run already built ─────────────────────────────────────────

class TestASuppliedDrawing:
    """``RunResult.drawing`` (kernel seat's #96) removes the question the
    cache exists to answer.

    The cache has to *decide* whether a stored Drawing still matches the
    file. A Drawing handed over by the run that just executed that file
    needs no such decision -- it is the current file's by construction,
    including the helper-module case the cache's own docstring admits it
    cannot see.
    """

    def _render(self, kendraw, out_path, drawing, cache, recorder):
        return render_drawing(
            kendraw, out=out_path, drawing=drawing, cache=cache,
            _runner=recorder.as_runner, _reuse=recorder.as_reuse)

    def test_it_is_not_executed(self, kendraw, out_path, drawing):
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, drawing, DrawingCache(), recorder)
        assert [call[0] for call in recorder.calls] == ['reuse']

    def test_the_supplied_drawing_is_the_one_rendered(self, kendraw,
                                                      out_path, drawing):
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, drawing, DrawingCache(), recorder)
        assert recorder.calls[0][1] is drawing

    def test_it_still_produces_a_sheet(self, kendraw, out_path, drawing):
        recorder = Recorder(drawing)
        result = self._render(kendraw, out_path, drawing, DrawingCache(),
                              recorder)
        assert result.ok
        assert result.svg_text.startswith('<svg')

    def test_it_beats_a_stale_cache_entry(self, kendraw, out_path, drawing):
        """The cache could be holding an older Drawing for this path; the
        run's is newer by definition."""
        cache = DrawingCache()
        stale = FakeDrawing(name='stale')
        cache.store(kendraw, stale)
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, drawing, cache, recorder)
        assert recorder.calls[0][1] is drawing

    def test_it_seeds_the_cache(self, kendraw, out_path, drawing):
        """So a later render with nothing to hand still skips the
        execution."""
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, drawing, cache, recorder)
        assert cache.get(kendraw) is drawing

    def test_a_later_render_without_one_reuses_it(self, kendraw, out_path,
                                                  drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, drawing, cache, recorder)
        render_drawing(kendraw, out=out_path, cache=cache,
                       _runner=recorder.as_runner, _reuse=recorder.as_reuse)
        assert [call[0] for call in recorder.calls] == ['reuse', 'reuse']

    def test_none_falls_back_to_the_cache_rules(self, kendraw, out_path,
                                                drawing):
        cache = DrawingCache()
        recorder = Recorder(drawing)
        self._render(kendraw, out_path, None, cache, recorder)
        assert [call[0] for call in recorder.calls] == ['execute']

    def test_it_works_with_no_cache_at_all(self, kendraw, out_path, drawing):
        recorder = Recorder(drawing)
        result = render_drawing(
            kendraw, out=out_path, drawing=drawing, cache=None,
            _runner=recorder.as_runner, _reuse=recorder.as_reuse)
        assert result.ok
        assert [call[0] for call in recorder.calls] == ['reuse']


class TestTheRunnerHandsOneBack:
    """The contract this depends on, checked against the real runner."""

    def test_run_result_has_the_field(self):
        import dataclasses
        from kenforma.runner import RunResult
        names = {f.name for f in dataclasses.fields(RunResult)}
        assert 'drawing' in names

    def test_a_kendraw_run_carries_its_drawing(self, tmp_path):
        from kenforma.runner import KenformaRunner
        source = tmp_path / 'sheet.kendraw'
        source.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'd = Drawing(sheet=Sheet(297.0, 210.0))\n',
            encoding='utf-8')
        result = KenformaRunner().run(str(source))
        assert result.success, result.errors
        assert result.drawing is not None

    def test_a_part_run_carries_none(self):
        """Only a .kendraw has one; a part run must not pretend."""
        from pathlib import Path as _Path
        from kenforma.runner import KenformaRunner
        root = _Path(__file__).parent.parent
        result = KenformaRunner().run(str(root / 'examples' / 'bracket.kenforma'))
        assert result.success, result.errors
        assert result.drawing is None
