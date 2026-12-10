"""
tests/test_drawing_loader.py
=============================
Tests for ``Drawing.load_part`` and the ``kenforma draw`` CLI runner
(Phase D2 Commit 2).

The loader and runner are tightly coupled (the runner's strict-pins
behavior depends on the loader's module-level flag), so we test them
together. Three concern areas:

1. Path resolution — relative paths resolve against the caller_file's
   parent; absolute paths pass through.
2. Hash machinery — match (no-op), mismatch + autorewrite (default),
   mismatch + strict mode (raises).
3. The runner — locates the Drawing in the namespace, exports it,
   surfaces errors as exit codes, save+restores the strict-pins flag.

Test isolation: every test that mutates a .kendraw file does it in a
``tmp_path`` fixture so test ordering doesn't matter. The shipped
``examples/bracket.kenforma`` is used as the loaded part — it's the
canonical D1-validated test bracket.
"""

from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

import pytest

from kenforma.drawing import (
    Drawing,
    Sheet,
    PartLoadError,
    PartHashMismatchError,
)
from kenforma.drawing.document import _set_strict_pins
from kenforma.drawing._runner import (
    DrawResult,
    draw_kendraw_file,
    _locate_drawing,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def bracket_path() -> Path:
    """The real bracket part shipped in examples/. SHA-256 stable across
    sessions; one of the four D1-validated parts."""
    repo_root = Path(__file__).parent.parent
    p = repo_root / 'examples' / 'bracket.kenforma'
    assert p.exists(), f'Test fixture missing: {p}'
    return p


@pytest.fixture
def bracket_hash(bracket_path: Path) -> str:
    """Live SHA-256 of the bracket source. Recomputed per-test so
    edits to bracket.kenforma don't break the tests."""
    return hashlib.sha256(bracket_path.read_text(encoding='utf-8').encode('utf-8')).hexdigest()


@pytest.fixture(autouse=True)
def _reset_strict_pins():
    """Restore the module-level strict flag after every test so failures
    don't poison the run."""
    yield
    _set_strict_pins(False)


def _write_kendraw(tmp_path: Path, content: str, name: str = 'test.kendraw') -> Path:
    """Helper: write a .kendraw file and return its path."""
    p = tmp_path / name
    p.write_text(textwrap.dedent(content), encoding='utf-8')
    return p


# ── Path resolution ───────────────────────────────────────────────────────────

class TestPathResolution:
    """Resolving the .kenforma path against the caller's __file__."""

    def test_relative_path_resolves_against_caller_dir(self, tmp_path, bracket_path):
        # Create a fake .kendraw in tmp_path. The relative path should
        # resolve against tmp_path, not the CWD.
        fake_kendraw = tmp_path / 'fake.kendraw'
        fake_kendraw.write_text('# placeholder', encoding='utf-8')

        # Symlink the real bracket into tmp_path so a "../" path works.
        (tmp_path / 'parts').mkdir()
        target = tmp_path / 'parts' / 'bracket.kenforma'
        target.write_text(bracket_path.read_text(encoding='utf-8'), encoding='utf-8')

        d = Drawing(sheet=Sheet.B())
        part = d.load_part(str(fake_kendraw), 'parts/bracket.kenforma')
        assert part.name == 'bracket'

    def test_absolute_path_passes_through(self, bracket_path):
        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        assert part.name == 'bracket'

    def test_missing_file_raises_helpful_error(self, tmp_path):
        fake_kendraw = tmp_path / 'fake.kendraw'
        fake_kendraw.write_text('# placeholder', encoding='utf-8')
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(FileNotFoundError, match='not found'):
            d.load_part(str(fake_kendraw), 'does_not_exist.kenforma')


# ── Hash machinery ────────────────────────────────────────────────────────────

class TestHashMatch:
    """When file_hash matches the live source — no action, no warning."""

    def test_correct_hash_loads_quietly(self, bracket_path, bracket_hash, caplog):
        d = Drawing(sheet=Sheet.B())
        part = d.load_part(
            '/anywhere/fake.kendraw',
            str(bracket_path),
            file_hash=bracket_hash,
        )
        assert part.name == 'bracket'
        # No warning was logged
        assert 'auto-updating' not in caplog.text

    def test_none_hash_skips_check(self, bracket_path, caplog):
        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        assert part.name == 'bracket'
        assert 'auto-updating' not in caplog.text

    def test_part_ref_carries_actual_hash(self, bracket_path, bracket_hash):
        # PartRef always stores the freshly-computed hash, never the
        # passed-in (possibly-stale) one.
        d = Drawing(sheet=Sheet.B())
        d.load_part(
            '/anywhere/fake.kendraw',
            str(bracket_path),
            file_hash='deadbeef' * 8,   # 64 chars, wrong
            update_pins=True,
        )
        # Loader rewrites .kendraw on disk — but our caller_file is fake,
        # so the rewrite call will silently no-op (logged). The PartRef
        # still holds the live hash.
        assert len(d.part_refs) == 1
        assert d.part_refs[0].file_hash == bracket_hash


class TestHashAutorewrite:
    """Mismatch + update_pins=True (default) → warn + rewrite."""

    def test_mismatch_warns_and_rewrites(self, tmp_path, bracket_path, bracket_hash, caplog):
        stale = 'a' * 64
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(
                __file__,
                {str(bracket_path)!r},
                file_hash={stale!r},
            )
        """)
        import logging
        with caplog.at_level(logging.WARNING):
            result = draw_kendraw_file(kd)
        assert result.success
        assert any('auto-updating' in r.message for r in caplog.records)
        # The .kendraw on disk now has the fresh hash
        rewritten = kd.read_text(encoding='utf-8')
        assert bracket_hash in rewritten
        assert stale not in rewritten

    def test_rewrite_preserves_trailing_comma(self, tmp_path, bracket_path):
        # The bug that ate the trailing comma when adding a date comment.
        # Make sure the rewritten line is syntactically valid Python.
        stale = 'b' * 64
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(
                __file__,
                {str(bracket_path)!r},
                file_hash={stale!r},
            )
        """)
        result = draw_kendraw_file(kd)
        assert result.success
        # Second run on the rewritten file should be clean — proves
        # the rewritten source is valid Python and the hash matches.
        result2 = draw_kendraw_file(kd)
        assert result2.success

    def test_missing_old_hash_in_source_warns_but_does_not_fail(
        self, tmp_path, bracket_path, bracket_hash, caplog,
    ):
        # If the user typed the hash literal but it doesn't appear in
        # the .kendraw source (e.g. they computed it elsewhere), the
        # rewriter no-ops with a warning. load_part still succeeds —
        # the in-memory PartRef gets the live hash.
        import logging
        # Pass file_hash explicitly via Python (not as a literal in the
        # .kendraw source) so there's nothing to rewrite.
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(
                __file__,
                {str(bracket_path)!r},
                file_hash='c' * 64,  # the actual computed value below
            )
        """)
        with caplog.at_level(logging.WARNING):
            result = draw_kendraw_file(kd)
        assert result.success
        # The 'c' string IS in the source, so rewrite happens.
        # For the not-found case, mock by editing the source between
        # construction and load — easier: test rewrite_hash_in_kendraw
        # directly.
        from kenforma.drawing.document import _rewrite_hash_in_kendraw
        ghost = 'ffff' * 16  # 64 chars, definitely not in any source
        with caplog.at_level(logging.WARNING):
            _rewrite_hash_in_kendraw(kd, old=ghost, new=bracket_hash)
        assert any('Could not locate' in r.message for r in caplog.records)


class TestHashStrictMode:
    """Mismatch + update_pins=False (per-call) or _STRICT_PINS (module-level)
    → raises PartHashMismatchError."""

    def test_per_call_strict_raises(self, bracket_path):
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(PartHashMismatchError, match='mismatch'):
            d.load_part(
                '/anywhere/fake.kendraw',
                str(bracket_path),
                file_hash='dead' * 16,
                update_pins=False,
            )

    def test_module_strict_raises(self, bracket_path):
        _set_strict_pins(True)
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(PartHashMismatchError, match='mismatch'):
            d.load_part(
                '/anywhere/fake.kendraw',
                str(bracket_path),
                file_hash='dead' * 16,
            )

    def test_module_strict_overrides_permissive_per_call(self, bracket_path):
        # update_pins=True (per-call default) is overridden by
        # _STRICT_PINS=True (module-level) — strict mode wins.
        _set_strict_pins(True)
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(PartHashMismatchError):
            d.load_part(
                '/anywhere/fake.kendraw',
                str(bracket_path),
                file_hash='dead' * 16,
                update_pins=True,
            )

    def test_strict_mode_does_not_rewrite(self, tmp_path, bracket_path):
        stale = 'd' * 64
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(
                __file__,
                {str(bracket_path)!r},
                file_hash={stale!r},
            )
        """)
        result = draw_kendraw_file(kd, no_update_pins=True)
        assert not result.success
        assert any('mismatch' in e for e in result.errors)
        # The stale hash is still in the file — strict mode never rewrites.
        assert stale in kd.read_text(encoding='utf-8')


# ── Source execution ─────────────────────────────────────────────────────────

class TestSourceExecution:
    def test_load_part_returns_part(self, bracket_path):
        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        # Real Part — has the named-faces API from D1
        assert hasattr(part, 'named_faces')
        assert part.n_features > 0

    def test_load_part_registers_partref(self, bracket_path):
        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        assert len(d.part_refs) == 1
        ref = d.part_refs[0]
        assert ref.part is part
        assert ref.file_hash is not None

    def test_two_load_parts_register_two_refs(self, bracket_path):
        d = Drawing(sheet=Sheet.B())
        d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        assert len(d.part_refs) == 2

    def test_git_ref_is_stored_verbatim(self, bracket_path):
        """Still unvalidated; D6 enforces it."""
        d = Drawing(sheet=Sheet.B())
        d.load_part('/anywhere/fake.kendraw', str(bracket_path),
                    git_ref='abc123')
        assert d.part_refs[0].git_ref == 'abc123'

    def test_geometry_hash_is_computed_not_echoed(self, bracket_path):
        """This asserted the pin was "stored but not validated in D2".

        It is validated now: the kernel built the hash D1 §C4 specified
        (round 9), so the loader computes the real one and records that
        rather than whatever the caller passed.
        """
        from kenforma.geometry import part_geometry_hash

        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(bracket_path))
        assert d.part_refs[0].geometry_hash == part_geometry_hash(part)

    def test_a_matching_geometry_pin_loads(self, bracket_path):
        from kenforma.geometry import part_geometry_hash

        first = Drawing(sheet=Sheet.B())
        expected = part_geometry_hash(
            first.load_part('/anywhere/fake.kendraw', str(bracket_path)))

        d = Drawing(sheet=Sheet.B())
        d.load_part('/anywhere/fake.kendraw', str(bracket_path),
                    geometry_hash=expected)
        assert d.part_refs[0].geometry_hash == expected

    def test_a_stale_geometry_pin_is_recorded_not_raised(self, bracket_path):
        """D6 item 2, Andrew's answer: the loader records and release
        decides.

        This test used to assert the opposite — that ``load_part``
        raises in every mode — and its reasoning was sound for what it
        could see: a geometry mismatch means the geometry moved, which
        a pinned drawing must not absorb quietly. What it could not see
        is *whether the sheet cares*, because at ``load_part`` time a
        ``.kendraw`` has no annotations yet. That was the conservative
        fallback ``docs/drawings-architecture.md`` always described as
        temporary. It is not absorbed quietly now either — it is
        recorded here, warned at export, and refused at release, which
        is the moment the question is answerable.
        """
        d = Drawing(sheet=Sheet.B())

        d.load_part('/anywhere/fake.kendraw', str(bracket_path),
                    geometry_hash='sha256:9f81', update_pins=True)

        ref = d.part_refs[0]
        assert ref.geometry_changed
        assert ref.pinned_geometry_hash == 'sha256:9f81'
        assert ref.geometry_hash != 'sha256:9f81'
        assert d.stale_part_refs() == [ref]

    def test_the_stale_pin_is_logged_at_load(self, bracket_path, caplog):
        """Recorded is not silent."""
        import logging

        d = Drawing(sheet=Sheet.B())
        with caplog.at_level(logging.WARNING):
            d.load_part('/anywhere/fake.kendraw', str(bracket_path),
                        geometry_hash='sha256:9f81')

        assert any('sha256:9f81' in r.getMessage() for r in caplog.records)

    def test_the_stale_pin_error_is_a_hash_mismatch(self, bracket_path):
        """Subclassed, so anything already catching the older error
        catches this one."""
        from kenforma.drawing.document import (
            PartGeometryChangedError, PartHashMismatchError,
        )
        assert issubclass(PartGeometryChangedError, PartHashMismatchError)

    def test_kenforma_with_no_part_variable_raises(self, tmp_path):
        bad = tmp_path / 'noparts.kenforma'
        bad.write_text('x = 1\n', encoding='utf-8')   # no 'part' assignment
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(PartLoadError, match="did not define"):
            d.load_part('/anywhere/fake.kendraw', str(bad))

    def test_kenforma_with_runtime_error_raises(self, tmp_path):
        bad = tmp_path / 'broken.kenforma'
        bad.write_text('raise RuntimeError("intentional test failure")\n', encoding='utf-8')
        d = Drawing(sheet=Sheet.B())
        with pytest.raises(PartLoadError, match='RuntimeError'):
            d.load_part('/anywhere/fake.kendraw', str(bad))

    def test_load_part_injects_file_so_a_sibling_json_resolves(self):
        """A part that reads ``Path(__file__).parent / 'dims.json'``.

        ``KenformaRunner.run`` injects ``__file__`` and
        ``__kenforma_base__``. ``Drawing.load_part`` used to execute
        without them, so this fixture raised ``NameError`` under a
        ``.kendraw`` even though ``kenforma run`` succeeded.
        """
        fixture = (
            Path(__file__).resolve().parent
            / 'fixtures' / 'drawing_load_sibling' / 'block.kenforma'
        )
        d = Drawing(sheet=Sheet.B())
        part = d.load_part('/anywhere/fake.kendraw', str(fixture))
        assert part.name == 'sibling_block'
        assert part.n_features > 0


# ── Drawing.export ───────────────────────────────────────────────────────────

class TestDrawingExport:
    """The minimal SVG export. Real backend in Commit 4."""

    def test_export_writes_svg_file(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        assert out.exists()
        assert out.read_text(encoding='utf-8').startswith('<?xml version="1.0"')

    def test_export_contains_sheet_dimensions(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        body = out.read_text(encoding='utf-8')
        # B = 17×11 in = 431.8×279.4 mm
        assert '431.8' in body
        assert '279.4' in body

    def test_export_metadata_title_in_svg(self, tmp_path):
        from kenforma.drawing import DrawingMetadata
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='Bracket — Mounting'),
        )
        out = d.export(tmp_path / 'out.svg')
        body = out.read_text(encoding='utf-8')
        # Title flows into <title> and (escaped) body
        assert 'Bracket' in body

    def test_export_xml_escapes_title(self, tmp_path):
        from kenforma.drawing import DrawingMetadata
        d = Drawing(
            sheet=Sheet.B(),
            metadata=DrawingMetadata(title='A & B <weird>'),
        )
        out = d.export(tmp_path / 'out.svg')
        body = out.read_text(encoding='utf-8')
        assert '&amp;' in body
        assert '&lt;weird&gt;' in body
        # Make sure we don't leak the raw characters
        assert '<weird>' not in body

    def test_export_rejects_unknown_backend(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        # 'pdf' shipped in D3 Thread C; 'jpeg' is the new "definitely
        # not a real backend" name.
        with pytest.raises(ValueError, match='Unknown drawing backend'):
            d.export(tmp_path / 'out.jpeg', backend='jpeg')

    def test_export_returns_resolved_path(self, tmp_path):
        d = Drawing(sheet=Sheet.B())
        out = d.export(tmp_path / 'out.svg')
        assert out.is_absolute()

    def test_export_clean_number_formatting(self, tmp_path):
        # Inch factories convert to mm via *25.4 which produces ugly
        # floats. _f() should trim them.
        d = Drawing(sheet=Sheet.B())  # 17 * 25.4 = 431.79999...
        out = d.export(tmp_path / 'out.svg')
        body = out.read_text(encoding='utf-8')
        assert '431.79999' not in body
        assert '431.8' in body


# ── Runner: _locate_drawing ───────────────────────────────────────────────────

class TestLocateDrawing:
    def test_finds_explicit_d(self):
        d = Drawing(sheet=Sheet.B())
        ns = {'d': d, 'unrelated': 'foo'}
        assert _locate_drawing(ns) is d

    def test_finds_explicit_dunder_drawing(self):
        d = Drawing(sheet=Sheet.B())
        ns = {'__drawing__': d}
        assert _locate_drawing(ns) is d

    def test_dunder_drawing_takes_priority_over_d(self):
        d1 = Drawing(sheet=Sheet.B())
        d2 = Drawing(sheet=Sheet.B())
        ns = {'__drawing__': d1, 'd': d2}
        assert _locate_drawing(ns) is d1

    def test_finds_single_unnamed_drawing(self):
        d = Drawing(sheet=Sheet.B())
        ns = {'sketch': d}   # not 'd' or '__drawing__'
        assert _locate_drawing(ns) is d

    def test_ambiguous_returns_none(self):
        d1 = Drawing(sheet=Sheet.B())
        d2 = Drawing(sheet=Sheet.B())
        ns = {'sketch': d1, 'detail': d2}
        assert _locate_drawing(ns) is None

    def test_no_drawing_returns_none(self):
        ns = {'x': 1, 'y': 'hello'}
        assert _locate_drawing(ns) is None

    def test_ignores_dunder_keys_in_fallback(self):
        # __builtins__ etc. shouldn't count
        d = Drawing(sheet=Sheet.B())
        ns = {'__builtins__': {}, 'd': d}
        assert _locate_drawing(ns) is d


# ── Runner: draw_kendraw_file ─────────────────────────────────────────────────

class TestDrawKendrawFile:
    def test_happy_path(self, tmp_path, bracket_path):
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(__file__, {str(bracket_path)!r})
        """)
        result = draw_kendraw_file(kd)
        assert result.success
        assert result.output_path == kd.with_suffix('.svg')
        assert result.output_path.exists()
        assert not result.errors

    def test_custom_out_path(self, tmp_path, bracket_path):
        kd = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            part = d.load_part(__file__, {str(bracket_path)!r})
        """)
        custom = tmp_path / 'custom.svg'
        result = draw_kendraw_file(kd, out=custom)
        assert result.success
        assert result.output_path == custom
        assert custom.exists()

    def test_missing_kendraw_returns_failure(self, tmp_path):
        result = draw_kendraw_file(tmp_path / 'does_not_exist.kendraw')
        assert not result.success
        assert any('not found' in e for e in result.errors)

    def test_no_drawing_in_namespace_returns_failure(self, tmp_path):
        kd = _write_kendraw(tmp_path, """
            x = 42
        """)
        result = draw_kendraw_file(kd)
        assert not result.success
        assert any('no Drawing' in e or 'Drawing' in e for e in result.errors)

    def test_exception_in_kendraw_returns_failure(self, tmp_path):
        kd = _write_kendraw(tmp_path, """
            raise ValueError("intentional test failure")
        """)
        result = draw_kendraw_file(kd)
        assert not result.success
        assert result.exception is not None
        assert 'ValueError' in result.exception

    def test_strict_pins_flag_does_not_leak(self, tmp_path, bracket_path):
        # Run with strict pins, then run without — the second call must
        # not still see strict mode.
        stale = 'e' * 64
        kd1 = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            d.load_part(__file__, {str(bracket_path)!r}, file_hash={stale!r})
        """, name='one.kendraw')
        r1 = draw_kendraw_file(kd1, no_update_pins=True)
        assert not r1.success

        from kenforma.drawing.document import _STRICT_PINS
        # Flag must be restored after the call
        assert _STRICT_PINS is False

        # Second call should succeed in permissive mode
        kd2 = _write_kendraw(tmp_path, f"""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
            d.load_part(__file__, {str(bracket_path)!r})
        """, name='two.kendraw')
        r2 = draw_kendraw_file(kd2)
        assert r2.success


# ── PDF backend dispatch (D3 Thread C) ────────────────────────────────────────

class TestRunnerPDFBackend:
    """Verify the runner accepts ``backend='pdf'`` and that the default
    output extension matches the chosen backend. Sandbox-friendly: the
    .kendraw doesn't reference any OCC-requiring parts.

    Added in D3 Thread C C1 after the CLI surfaced 'invalid choice'
    on --backend pdf — the argparse choices list was hardcoded and
    didn't update when PDF shipped. Tests pin the corrected behaviour
    so a similar omission can't recur for D5's LaTeX or D6's DXF.
    """

    def test_runner_accepts_backend_pdf(self, tmp_path):
        # Minimal kendraw with no views — exercises the PDFBackend's
        # lifecycle (begin → sheet → finalize) without needing OCC.
        kendraw = _write_kendraw(tmp_path, """
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        """)
        result = draw_kendraw_file(kendraw, backend='pdf')
        assert result.success, result.errors

    def test_pdf_default_output_uses_pdf_extension(self, tmp_path):
        kendraw = _write_kendraw(tmp_path, """
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        """)
        result = draw_kendraw_file(kendraw, backend='pdf')
        assert result.success, result.errors
        assert result.output_path is not None
        assert result.output_path.suffix == '.pdf'
        # And the file is a real PDF.
        assert result.output_path.read_bytes()[:5] == b'%PDF-'

    def test_svg_default_output_still_uses_svg_extension(self, tmp_path):
        # Regression guard — svg default behaviour hasn't drifted.
        kendraw = _write_kendraw(tmp_path, """
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        """)
        result = draw_kendraw_file(kendraw, backend='svg')
        assert result.success, result.errors
        assert result.output_path.suffix == '.svg'

    def test_explicit_out_path_overrides_default_extension(self, tmp_path):
        # User passes --out, the extension is whatever they typed.
        kendraw = _write_kendraw(tmp_path, """
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        """)
        out = tmp_path / 'custom.pdf'
        result = draw_kendraw_file(kendraw, out=out, backend='pdf')
        assert result.success
        assert result.output_path == out.resolve()


class TestCLIBackendChoices:
    """The argparse --backend choices list is derived from the backend
    registry so future backends become available on the CLI automatically.
    Pins this — historically the list was hardcoded and PDF was missing."""

    def test_cli_backend_choices_includes_all_registered(self):
        import argparse
        from kenforma.drawing._runner import add_draw_subparser
        from kenforma.drawing.backend import _BACKENDS

        root = argparse.ArgumentParser()
        subs = root.add_subparsers()
        add_draw_subparser(subs)

        # Inspect the parser's actions to find the --backend Choice.
        draw_parser = subs.choices['draw']
        backend_action = next(
            a for a in draw_parser._actions if '--backend' in a.option_strings
        )
        # Every registered backend should be in the choices.
        for name in _BACKENDS:
            assert name in backend_action.choices, (
                f'backend {name!r} registered but not in CLI --backend '
                f'choices {backend_action.choices}. The CLI choices list '
                f'should be derived from the registry.'
            )


# ── draw_drawing: rendering a Drawing already in hand (round 8) ───────────────
#
# The preview pane re-renders an unchanged .kendraw — at a new scale, on
# a backend switch — and re-executing the file to get back the same
# Drawing means rebuilding the part and re-running HLR for nothing.
# ``draw_drawing`` is the second half of ``draw_kendraw_file`` made
# reachable on its own, and ``DrawResult.drawing`` is what gives a
# caller something to pass back in.

class TestDrawDrawing:

    def _drawing(self):
        from kenforma.drawing import Drawing, Sheet
        return Drawing(sheet=Sheet.B())

    def test_renders_a_drawing_without_a_kendraw_file(self, tmp_path):
        from kenforma.drawing import draw_drawing

        result = draw_drawing(self._drawing(), tmp_path / 'x.svg')
        assert result.success
        assert result.output_path.is_file()

    def test_hands_the_drawing_back(self, tmp_path):
        from kenforma.drawing import draw_drawing

        d = self._drawing()
        assert draw_drawing(d, tmp_path / 'x.svg').drawing is d

    def test_draw_kendraw_file_also_hands_the_drawing_back(self, tmp_path):
        # The half that makes the round trip possible: render a file
        # once, keep the Drawing, redraw it without touching the file.
        from kenforma.drawing import draw_drawing, draw_kendraw_file

        src = tmp_path / 'd.kendraw'
        src.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'd = Drawing(sheet=Sheet.B())\n'
        , encoding='utf-8')
        first = draw_kendraw_file(src, out=tmp_path / 'a.svg')
        assert first.success
        assert first.drawing is not None

        second = draw_drawing(first.drawing, tmp_path / 'b.svg')
        assert second.success
        assert second.drawing is first.drawing
        assert (tmp_path / 'b.svg').read_text(encoding='utf-8') == (tmp_path / 'a.svg').read_text(encoding='utf-8')

    def test_a_skipped_annotation_is_not_a_success(self, tmp_path):
        # The contract that matters, carried over intact: the file on
        # disk would be missing a dimension.
        from kenforma.drawing import draw_drawing
        from kenforma.drawing.annotation import DatumFeatureSymbol

        d = self._drawing()
        d.annotations.append(DatumFeatureSymbol(datum='A'))   # no anchor
        result = draw_drawing(d, tmp_path / 'x.svg')

        assert result.success is False
        assert len(result.warnings) == 1
        assert result.output_path.is_file()     # the sheet still rendered

    def test_strict_turns_the_skip_into_an_error(self, tmp_path):
        from kenforma.drawing import draw_drawing
        from kenforma.drawing.annotation import DatumFeatureSymbol

        d = self._drawing()
        d.annotations.append(DatumFeatureSymbol(datum='A'))
        result = draw_drawing(d, tmp_path / 'x.svg', strict=True)

        assert result.success is False
        assert result.errors
        assert 'during export' in result.errors[0]

    def test_the_provenance_field_is_optional_and_never_executed(self,
                                                                 tmp_path):
        # kendraw_path is for the result's own bookkeeping. Passing a
        # path that does not exist must not make anything try to run it.
        from kenforma.drawing import draw_drawing

        result = draw_drawing(self._drawing(), tmp_path / 'x.svg',
                              kendraw_path=tmp_path / 'never-written.kendraw')
        assert result.success
        assert result.kendraw_path.name == 'never-written.kendraw'
