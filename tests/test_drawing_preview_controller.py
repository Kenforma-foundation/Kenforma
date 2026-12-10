"""
tests/test_drawing_preview_controller.py
========================================
Pure-Python tests for the drawing preview's controller.

No PyQt6 import, and no test renders a real drawing: ``render_drawing``
takes a ``_runner`` seam and the tests hand it fakes, so nothing here
needs OpenCASCADE. The widget is covered in
``tests/test_drawing_preview.py`` (display tier).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui.drawing_preview_controller import (
    PDF_BACKEND,
    SKIP_PREFIX,
    SVG_BACKEND,
    DrawingRenderResult,
    SkipEntry,
    backend_for_suffix,
    export_drawing,
    is_skip_warning,
    parse_skip,
    preview_path_for,
    render_drawing,
    skip_summary,
    split_warnings,
)

SKIP_ONE = f'{SKIP_PREFIX} — LinearDimension: face Boss1.side_0 is unbound'
SKIP_TWO = f'{SKIP_PREFIX} — DiametralDimension: circle has no radius'
OTHER_WARNING = 'autocommit skipped: not a git repository'

SVG_BODY = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
            '<rect width="200" height="100" fill="white"/></svg>')


# ── Fakes ─────────────────────────────────────────────────────────────────────

class FakeDrawResult:
    """Stands in for ``kenforma.drawing._runner.DrawResult``."""

    def __init__(self, *, success=True, output_path=None, warnings=(),
                 errors=(), exception=None):
        self.success = success
        self.output_path = output_path
        self.warnings = list(warnings)
        self.errors = list(errors)
        self.exception = exception
        self.commit_sha = None


class FakeRunner:
    """A stand-in for ``draw_kendraw_file`` that records its kwargs.

    Writes the SVG body to whatever ``out`` it is given, so the
    controller's "is there a file?" check is exercised for real.
    """

    def __init__(self, *, write=True, success=True, warnings=(), errors=(),
                 exception=None, raises=None, body=SVG_BODY):
        self._write = write
        self._success = success
        self._warnings = warnings
        self._errors = errors
        self._exception = exception
        self._raises = raises
        self._body = body
        self.calls: list = []

    def __call__(self, path, **kwargs):
        self.calls.append({'path': path, **kwargs})
        if self._raises is not None:
            raise self._raises
        out = kwargs.get('out')
        written = None
        if self._write and out:
            written = Path(out)
            written.parent.mkdir(parents=True, exist_ok=True)
            written.write_text(self._body, encoding='utf-8')
        return FakeDrawResult(success=self._success, output_path=written,
                              warnings=self._warnings, errors=self._errors,
                              exception=self._exception)


@pytest.fixture
def kendraw(tmp_path):
    p = tmp_path / 'bracket.kendraw'
    p.write_text('# not executed by the fake runner\n', encoding='utf-8')
    return p


@pytest.fixture
def out_path(tmp_path):
    return tmp_path / 'out' / 'bracket.svg'


# ── Skip parsing ──────────────────────────────────────────────────────────────

class TestSkipParsing:

    def test_the_prefix_matches_the_backend(self):
        """This module keeps the prefix as a literal so it does not drag
        the backend package in; pin the two together."""
        from kenforma.drawing.backend._backend_base import SKIP_LOG_PREFIX
        assert SKIP_PREFIX == SKIP_LOG_PREFIX

    def test_a_skip_warning_is_recognised(self):
        assert is_skip_warning(SKIP_ONE)

    def test_an_unrelated_warning_is_not(self):
        assert not is_skip_warning(OTHER_WARNING)

    def test_parsing_splits_type_and_reason(self):
        entry = parse_skip(SKIP_ONE)
        assert entry.annotation_type == 'LinearDimension'
        assert entry.reason == 'face Boss1.side_0 is unbound'
        assert entry.text == SKIP_ONE

    def test_a_real_skipped_annotation_round_trips(self):
        """Built from the backend's own dataclass, so the format this
        parses is the format the backend emits."""
        from kenforma.drawing.backend._backend_base import SkippedAnnotation
        skip = SkippedAnnotation(annotation=object(),
                                 annotation_type='RadialDimension',
                                 reason='arc centre not projected')
        entry = parse_skip(str(skip))
        assert entry.annotation_type == 'RadialDimension'
        assert entry.reason == 'arc centre not projected'

    def test_an_unparseable_skip_keeps_the_whole_message(self):
        """A changed format should cost tidiness, never the warning."""
        entry = parse_skip(f'{SKIP_PREFIX} something unexpected')
        assert 'something unexpected' in entry.reason
        assert entry.annotation_type == 'annotation'

    def test_str_is_the_original_text(self):
        assert str(parse_skip(SKIP_ONE)) == SKIP_ONE


class TestSplitWarnings:

    def test_skips_and_others_are_separated(self):
        skips, other = split_warnings([SKIP_ONE, OTHER_WARNING, SKIP_TWO])
        assert len(skips) == 2
        assert other == (OTHER_WARNING,)

    def test_empty_input(self):
        assert split_warnings([]) == ((), ())
        assert split_warnings(None) == ((), ())

    def test_skips_come_back_parsed(self):
        skips, _ = split_warnings([SKIP_ONE])
        assert isinstance(skips[0], SkipEntry)


class TestSkipSummary:

    def test_no_skips_is_empty(self):
        assert skip_summary(()) == ''

    def test_one_skip_is_singular(self):
        assert skip_summary([parse_skip(SKIP_ONE)]) == '1 annotation skipped'

    def test_several_skips_are_plural(self):
        skips, _ = split_warnings([SKIP_ONE, SKIP_TWO])
        assert skip_summary(skips) == '2 annotations skipped'


# ── Where a preview goes ──────────────────────────────────────────────────────

class TestPreviewPath:

    def test_it_uses_the_drawing_stem_and_backend(self, tmp_path):
        p = preview_path_for('/somewhere/bracket.kendraw', directory=tmp_path)
        assert p == tmp_path / 'bracket.svg'

    def test_the_backend_sets_the_suffix(self, tmp_path):
        p = preview_path_for('bracket.kendraw', backend=PDF_BACKEND,
                             directory=tmp_path)
        assert p.suffix == '.pdf'

    def test_it_is_not_beside_the_drawing(self, tmp_path):
        """The runner's default writes next to the source; a preview that
        did so would drop a file in the author's project on every F5."""
        source = tmp_path / 'project' / 'bracket.kendraw'
        p = preview_path_for(source, directory=tmp_path / 'scratch')
        assert p.parent != source.parent


class TestBackendForSuffix:

    @pytest.mark.parametrize('suffix,expected', [
        ('.pdf', PDF_BACKEND), ('.PDF', PDF_BACKEND),
        ('.svg', SVG_BACKEND), ('.txt', SVG_BACKEND), ('', SVG_BACKEND),
    ])
    def test_it_maps_the_suffix(self, suffix, expected):
        assert backend_for_suffix(suffix) == expected


# ── Rendering ─────────────────────────────────────────────────────────────────

class TestRenderDrawing:

    def test_a_clean_render_is_ok_and_complete(self, kendraw, out_path):
        result = render_drawing(kendraw, out=out_path,
                                _runner=FakeRunner())
        assert result.ok and result.complete
        assert result.path == out_path
        assert result.skips == ()

    def test_the_svg_markup_comes_back(self, kendraw, out_path):
        result = render_drawing(kendraw, out=out_path, _runner=FakeRunner())
        assert result.svg_text.startswith('<svg')

    def test_it_always_passes_an_explicit_out(self, kendraw, out_path):
        runner = FakeRunner()
        render_drawing(kendraw, out=out_path, _runner=runner)
        assert runner.calls[0]['out'] == str(out_path)

    def test_without_out_it_still_passes_one(self, kendraw, tmp_path,
                                             monkeypatch):
        """Never None: the runner's default writes beside the source."""
        monkeypatch.setattr(
            'kenforma.ui.drawing_preview_controller.preview_dir',
            lambda: tmp_path / 'scratch')
        runner = FakeRunner()
        render_drawing(kendraw, _runner=runner)
        assert runner.calls[0]['out']
        assert Path(runner.calls[0]['out']).parent == tmp_path / 'scratch'

    def test_a_skipped_annotation_still_renders(self, kendraw, out_path):
        """success is False when anything is skipped, but the sheet is
        there — showing it is the whole point of the panel."""
        result = render_drawing(
            kendraw, out=out_path,
            _runner=FakeRunner(success=False, warnings=[SKIP_ONE, SKIP_TWO]))
        assert result.ok
        assert not result.complete
        assert len(result.skips) == 2

    def test_unrelated_warnings_are_kept_apart_from_skips(self, kendraw,
                                                          out_path):
        result = render_drawing(
            kendraw, out=out_path,
            _runner=FakeRunner(success=False,
                               warnings=[SKIP_ONE, OTHER_WARNING]))
        assert len(result.skips) == 1
        assert result.warnings == (OTHER_WARNING,)

    def test_no_output_file_is_a_failure(self, kendraw, out_path):
        result = render_drawing(
            kendraw, out=out_path,
            _runner=FakeRunner(write=False, success=False,
                               errors=['HLRUnavailableError: needs OCC']))
        assert not result.ok
        assert 'HLRUnavailableError' in result.error

    def test_a_multi_line_error_gives_a_headline_and_a_detail(self, kendraw,
                                                              out_path):
        """The first line names the problem; the rest often says what to
        install, which belongs in the error panel rather than lost."""
        message = ('HLRUnavailableError during export: pythonocc-core is '
                   'required.\nInstall with: conda install -c conda-forge …')
        result = render_drawing(kendraw, out=out_path,
                                _runner=FakeRunner(write=False, success=False,
                                                   errors=[message]))
        assert result.error == ('HLRUnavailableError during export: '
                                'pythonocc-core is required.')
        assert 'conda install' in result.detail

    def test_a_traceback_is_only_a_last_resort(self, kendraw, out_path):
        """errors first; the exception traceback is the least useful
        thing to put in front of a user."""
        result = render_drawing(
            kendraw, out=out_path,
            _runner=FakeRunner(write=False, success=False,
                               errors=['the real problem'],
                               exception='Traceback (most recent call last):'))
        assert result.error == 'the real problem'

    def test_a_missing_drawing(self, tmp_path):
        result = render_drawing(tmp_path / 'nope.kendraw',
                                _runner=FakeRunner())
        assert not result.ok and 'not found' in result.error

    def test_a_non_kendraw_is_refused_without_rendering(self, tmp_path):
        part = tmp_path / 'bracket.kenforma'
        part.write_text('# a part\n', encoding='utf-8')
        runner = FakeRunner()
        result = render_drawing(part, _runner=runner)
        assert not result.ok
        assert 'not a .kendraw' in result.error
        assert runner.calls == []

    def test_a_raising_runner_is_reported_not_propagated(self, kendraw,
                                                         out_path):
        result = render_drawing(kendraw, out=out_path,
                                _runner=FakeRunner(raises=RuntimeError('boom')))
        assert not result.ok and 'boom' in result.error

    def test_read_text_can_be_turned_off(self, kendraw, out_path):
        result = render_drawing(kendraw, out=out_path, read_text=False,
                                _runner=FakeRunner())
        assert result.ok and result.svg_text == ''


class TestExportDrawing:

    def test_it_writes_where_asked(self, kendraw, tmp_path):
        target = tmp_path / 'deliverables' / 'bracket.svg'
        result = export_drawing(kendraw, target, _runner=FakeRunner())
        assert result.ok and result.path == target
        assert target.is_file()

    def test_it_does_not_read_the_markup_back(self, kendraw, tmp_path):
        """The user asked for a file, not a picture on screen."""
        result = export_drawing(kendraw, tmp_path / 'x.svg',
                                _runner=FakeRunner())
        assert result.svg_text == ''

    def test_the_backend_is_forwarded(self, kendraw, tmp_path):
        runner = FakeRunner()
        export_drawing(kendraw, tmp_path / 'x.pdf', backend=PDF_BACKEND,
                       _runner=runner)
        assert runner.calls[0]['backend'] == PDF_BACKEND

    def test_an_incomplete_export_still_writes_and_reports(self, kendraw,
                                                           tmp_path):
        target = tmp_path / 'bracket.svg'
        result = export_drawing(
            kendraw, target,
            _runner=FakeRunner(success=False, warnings=[SKIP_ONE]))
        assert result.ok and target.is_file()
        assert result.summary() == '1 annotation skipped'


class TestResultSummary:

    def test_a_failed_render(self):
        assert DrawingRenderResult(ok=False).summary() == 'not rendered'

    def test_a_clean_render(self):
        assert DrawingRenderResult(ok=True).summary() == 'complete'

    def test_an_incomplete_render_names_the_count(self):
        skips, _ = split_warnings([SKIP_ONE, SKIP_TWO])
        assert DrawingRenderResult(ok=True, skips=skips).summary() == \
            '2 annotations skipped'

    def test_complete_is_false_when_anything_skipped(self):
        skips, _ = split_warnings([SKIP_ONE])
        assert not DrawingRenderResult(ok=True, skips=skips).complete


# ── Against the real runner ───────────────────────────────────────────────────

class TestRealRunnerContract:
    """The seam is only honest if the real function matches it."""

    def test_draw_kendraw_file_is_importable_where_we_import_it(self):
        from kenforma.drawing import draw_kendraw_file
        assert callable(draw_kendraw_file)

    def test_it_is_on_the_package(self):
        """Round seven inverted this. It used to assert the opposite --
        that the name was absent from kenforma.drawing -- which is why
        the controller imported from the private module. The package
        re-exports it now, so the controller reaches for it here."""
        import kenforma.drawing as pkg
        assert 'draw_kendraw_file' in pkg.__all__
        assert callable(pkg.draw_kendraw_file)

    def test_the_package_hands_back_the_module_s_own_function(self):
        """A re-export that is a different object would be worse than
        no re-export: the seam and the real thing must be one function."""
        import kenforma.drawing as pkg
        from kenforma.drawing._runner import draw_kendraw_file
        assert pkg.draw_kendraw_file is draw_kendraw_file

    def test_the_re_export_stays_lazy(self):
        """_runner drags the SVG and PDF backends in. Importing the
        package must not pay for them until the name is touched."""
        import subprocess
        import sys
        script = (
            'import sys, kenforma.drawing\n'
            'print(int("kenforma.drawing._runner" in sys.modules))\n'
        )
        out = subprocess.run([sys.executable, '-c', script],
                             capture_output=True, text=True, timeout=120)
        assert out.stdout.strip() == '0', out.stderr

    def test_it_accepts_the_keywords_the_controller_passes(self):
        import inspect
        from kenforma.drawing._runner import draw_kendraw_file
        params = inspect.signature(draw_kendraw_file).parameters
        for name in ('out', 'backend'):
            assert name in params, name

    def test_draw_result_exposes_the_fields_the_controller_reads(self):
        from kenforma.drawing._runner import DrawResult
        result = DrawResult(kendraw_path=Path('x.kendraw'), success=True)
        for field in ('success', 'output_path', 'warnings', 'errors',
                      'exception'):
            assert hasattr(result, field), field

    def test_a_missing_drawing_comes_back_as_data(self, tmp_path):
        from kenforma.drawing._runner import draw_kendraw_file
        result = draw_kendraw_file(str(tmp_path / 'nope.kendraw'),
                                   out=str(tmp_path / 'out.svg'))
        assert not result.success


# ── The sheet's right-click ring ──────────────────────────────────────────────
#
# Added with the wheel menu (Andrew, 2026-09-08). Which entries appear,
# which are enabled and how the toggle reads are rules, not pixels, so
# they live here beside the rest of the panel's plain-Python half.

from kenforma.ui.drawing_preview_controller import (           # noqa: E402
    SHEET_ACTUAL_SIZE, SHEET_EXPORT_PDF, SHEET_EXPORT_SVG, SHEET_FIT,
    SHEET_MOVE_VIEWS, SHEET_RERENDER, SHEET_SHOW_3D, SHEET_SUGGEST,
    SHEET_TARGET_DIMENSION, SHEET_TARGET_VIEW, sheet_menu_entries,
)


def _sheet_ring(**kw):
    defaults = dict(has_sheet=True, move_mode=False, movable_views=1)
    defaults.update(kw)
    return sheet_menu_entries(**defaults)


_SHEET_BACKGROUND = [
    SHEET_MOVE_VIEWS, SHEET_FIT, SHEET_ACTUAL_SIZE, SHEET_SUGGEST,
    SHEET_EXPORT_PDF, SHEET_EXPORT_SVG, SHEET_RERENDER, SHEET_SHOW_3D,
]


def test_the_sheet_background_menu_is_eight_stable_rows():
    """Within the sheet target the rows stay put. They grey out; they
    do not appear and disappear. Eight is the ring's maximum."""
    for kw in ({}, dict(has_sheet=False), dict(movable_views=0),
               dict(move_mode=True)):
        assert [e.key for e in _sheet_ring(**kw)] == _SHEET_BACKGROUND
        assert len(_SHEET_BACKGROUND) <= 8


def test_a_ring_sized_for_a_ring():
    from kenforma.ui.radial_menu_model import fits_a_ring

    assert fits_a_ring(len(_sheet_ring())) is True


def test_with_no_sheet_geometry_rows_say_why():
    """Edit / Fit / Actual size need a rendered sheet. The other rows
    stay, and a row that can still run does not grow a tooltip."""
    entries = _sheet_ring(has_sheet=False, movable_views=0)
    by_key = {e.key: e for e in entries}
    for key in (SHEET_MOVE_VIEWS, SHEET_FIT, SHEET_ACTUAL_SIZE):
        assert by_key[key].enabled is False
        assert by_key[key].tooltip
    assert len(entries) <= 8


def test_move_views_needs_views_it_can_actually_pick_up():
    disabled = _sheet_ring(movable_views=0)[0]
    assert disabled.enabled is False
    assert 'F5' in disabled.tooltip
    assert _sheet_ring(movable_views=2)[0].enabled is True


def test_move_views_carries_the_modes_own_state():
    assert _sheet_ring(move_mode=False)[0].checked is False
    assert _sheet_ring(move_mode=True)[0].checked is True


def test_an_enabled_entry_has_nothing_to_explain():
    for entry in _sheet_ring():
        if entry.enabled:
            assert entry.tooltip == ''


def test_view_and_dimension_menus_stay_within_eight():
    view = sheet_menu_entries(
        has_sheet=True, move_mode=False, movable_views=1,
        target=SHEET_TARGET_VIEW)
    dimension = sheet_menu_entries(
        has_sheet=True, move_mode=False, movable_views=0,
        resizable_dimensions=1, target=SHEET_TARGET_DIMENSION)
    assert [e.key for e in view] and len(view) <= 8
    assert [e.key for e in dimension] and len(dimension) <= 8
    assert all('part' not in e.label.casefold() or 'show part' in e.label.casefold()
               for e in view)
    assert not any(e.label.startswith('Mark as') for e in dimension)
