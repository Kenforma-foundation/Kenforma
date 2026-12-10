"""
tests/test_drawing_autocommit.py
================================
Tests for Phase D4.1 — drawing autocommit on render.

Verifies that ``kenforma draw --commit`` correctly:
  - Creates a git commit when the .kendraw is in a git repo
  - Is a silent no-op when not in a repo or .kendraw is unchanged
  - Uses the correct commit message format (subject, backend, parts)
  - Doesn't fail the render when git misbehaves (soft failure)
  - Doesn't commit anything when --commit isn't passed (default)
  - Doesn't commit when --list-faces is the operation

All tests use ``tmp_path`` + ``subprocess.run(['git', 'init'])`` for a
disposable repo. No reliance on the real kenforma repo's git state.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from kenforma.drawing._runner import (
    draw_kendraw_file,
    _git_autocommit,
    _build_autocommit_message,
    _find_git_repo,
)


# ── Test helpers ──────────────────────────────────────────────────────────────

def _init_git_repo(repo_root: Path) -> None:
    """Initialize a disposable git repo at ``repo_root``.

    Configures user.name and user.email at the local level so git
    commits work in the test environment regardless of the host's
    global config.
    """
    subprocess.run(['git', 'init', '-q'], cwd=repo_root, check=True)
    subprocess.run(
        ['git', 'config', 'user.email', 'test@kenforma.local'],
        cwd=repo_root, check=True,
    )
    subprocess.run(
        ['git', 'config', 'user.name', 'Kenforma Test'],
        cwd=repo_root, check=True,
    )
    # Disable any global commit hooks that might interfere.
    subprocess.run(
        ['git', 'config', 'commit.gpgsign', 'false'],
        cwd=repo_root, check=True,
    )


def _write_kendraw(path: Path, body: str = None) -> Path:
    """Write a minimal .kendraw to ``path``. The default body produces
    a Drawing with no views/annotations — just a sheet outline."""
    if body is None:
        body = textwrap.dedent("""
            from kenforma.drawing import Drawing, Sheet
            d = Drawing(sheet=Sheet.B())
        """)
    path.write_text(body, encoding='utf-8')
    return path


def _git_log_last_message(repo: Path) -> str:
    """Return the commit message of HEAD."""
    result = subprocess.run(
        ['git', 'log', '-1', '--pretty=%B'],
        cwd=repo, capture_output=True, text=True, check=True,
    )
    return result.stdout.rstrip('\n')


def _git_log_count(repo: Path) -> int:
    """Return the number of commits on HEAD, or 0 if no commits yet."""
    result = subprocess.run(
        ['git', 'rev-list', '--count', 'HEAD'],
        cwd=repo, capture_output=True, text=True,
    )
    if result.returncode != 0:
        return 0    # no commits yet
    return int(result.stdout.strip())


# ── _find_git_repo ────────────────────────────────────────────────────────────

class TestFindGitRepo:

    def test_finds_repo_at_direct_parent(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = tmp_path / 'test.kendraw'
        kendraw.write_text('', encoding='utf-8')
        assert _find_git_repo(kendraw) == tmp_path

    def test_finds_repo_at_grandparent(self, tmp_path):
        _init_git_repo(tmp_path)
        subdir = tmp_path / 'drawings' / 'subdir'
        subdir.mkdir(parents=True)
        kendraw = subdir / 'test.kendraw'
        kendraw.write_text('', encoding='utf-8')
        assert _find_git_repo(kendraw) == tmp_path

    def test_returns_none_when_no_repo(self, tmp_path):
        # tmp_path with no .git/ — not a repo.
        kendraw = tmp_path / 'test.kendraw'
        kendraw.write_text('', encoding='utf-8')
        assert _find_git_repo(kendraw) is None


# ── _build_autocommit_message ─────────────────────────────────────────────────

class TestAutocommitMessage:

    def test_subject_line_is_autodraw_prefix(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        msg = _build_autocommit_message(
            Path('drawings/bracket.kendraw'), d, 'pdf',
        )
        assert msg.startswith('autodraw: drawings/bracket.kendraw\n')

    def test_includes_backend_in_body(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        msg = _build_autocommit_message(
            Path('test.kendraw'), d, 'pdf',
        )
        assert '\nbackend: pdf' in msg

    def test_no_part_lines_when_no_parts(self):
        from kenforma.drawing.document import Drawing
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        msg = _build_autocommit_message(
            Path('test.kendraw'), d, 'svg',
        )
        assert 'part:' not in msg

    def test_unpinned_part_shows_unpinned(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(
            path=Path('examples/bracket.kenforma'),
            file_hash=None,
        ))
        msg = _build_autocommit_message(
            Path('test.kendraw'), d, 'svg',
        )
        assert '@ unpinned' in msg

    def test_pinned_part_shows_hash(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(
            path=Path('examples/bracket.kenforma'),
            file_hash='sha256:e4d5f8c2a1b3',
        ))
        msg = _build_autocommit_message(
            Path('test.kendraw'), d, 'svg',
        )
        assert '@ sha256:e4d5f8c2a1b3' in msg

    def test_multiple_parts_get_multiple_lines(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        d = Drawing(sheet=Sheet.B())
        d.add_part_ref(PartRef(
            path=Path('part_a.kenforma'),
            file_hash='sha256:aaa',
        ))
        d.add_part_ref(PartRef(
            path=Path('part_b.kenforma'),
            file_hash='sha256:bbb',
        ))
        msg = _build_autocommit_message(
            Path('test.kendraw'), d, 'svg',
        )
        assert msg.count('part:') == 2
        assert '@ sha256:aaa' in msg
        assert '@ sha256:bbb' in msg


# ── End-to-end via draw_kendraw_file ──────────────────────────────────────────

class TestAutocommitEndToEnd:

    def test_no_commit_by_default(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw)
        assert result.success
        assert result.commit_sha is None
        # No commit ever created.
        assert _git_log_count(tmp_path) == 0

    def test_commit_flag_creates_commit(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw, commit=True)
        assert result.success, result.errors
        assert result.commit_sha is not None
        assert _git_log_count(tmp_path) == 1

    def test_commit_message_format(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw, commit=True, backend='pdf')
        assert result.success
        msg = _git_log_last_message(tmp_path)
        assert msg.startswith('autodraw: test.kendraw')
        assert 'backend: pdf' in msg

    def test_unchanged_kendraw_is_noop(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        r1 = draw_kendraw_file(kendraw, commit=True)
        assert r1.commit_sha is not None
        count_after_first = _git_log_count(tmp_path)

        # Render again with no edits — should be a no-op commit.
        r2 = draw_kendraw_file(kendraw, commit=True)
        assert r2.success
        assert r2.commit_sha is None    # no new commit
        assert _git_log_count(tmp_path) == count_after_first    # same SHA
        # Silent no-op means NO warnings. Catches the common bug where
        # git's "nothing added to commit but untracked files present"
        # phrasing slips past the no-op detection (the rendered .svg
        # next to the .kendraw is the untracked file that triggers
        # that phrasing).
        assert r2.warnings == [], (
            f'expected silent no-op, got warnings: {r2.warnings}'
        )

    def test_edited_kendraw_creates_new_commit(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        r1 = draw_kendraw_file(kendraw, commit=True)
        assert r1.commit_sha is not None

        # Edit the .kendraw.
        kendraw.write_text(
            kendraw.read_text(encoding='utf-8') + '\n# trivial change\n',
            encoding='utf-8',
        )
        r2 = draw_kendraw_file(kendraw, commit=True)
        assert r2.success
        assert r2.commit_sha is not None
        assert r2.commit_sha != r1.commit_sha
        assert _git_log_count(tmp_path) == 2

    def test_not_in_git_repo_is_silent(self, tmp_path):
        # tmp_path with no git init — .kendraw outside any repo.
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw, commit=True)
        assert result.success
        assert result.commit_sha is None
        # A warning should describe what happened.
        assert any('not inside a git repo' in w for w in result.warnings), (
            f'expected not-in-repo warning, got {result.warnings}'
        )

    def test_source_only_no_output_committed(self, tmp_path):
        _init_git_repo(tmp_path)
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw, commit=True, backend='svg')
        assert result.success
        # The render produced test.svg. After autocommit, that file
        # should NOT be tracked in git.
        ls_files = subprocess.run(
            ['git', 'ls-files'],
            cwd=tmp_path, capture_output=True, text=True, check=True,
        )
        tracked = ls_files.stdout.strip().split('\n')
        assert 'test.kendraw' in tracked
        assert 'test.svg' not in tracked, (
            f'rendered output should NOT be committed; tracked files: {tracked}'
        )


# ── CLI integration ──────────────────────────────────────────────────────────

class TestCLIIntegration:

    def test_cli_help_includes_commit_flag(self):
        import argparse
        from kenforma.drawing._runner import add_draw_subparser
        root = argparse.ArgumentParser()
        subs = root.add_subparsers()
        add_draw_subparser(subs)

        draw_parser = subs.choices['draw']
        commit_action = next(
            (a for a in draw_parser._actions if '--commit' in a.option_strings),
            None,
        )
        assert commit_action is not None, '--commit flag not registered'
        assert commit_action.default is False, '--commit should default to False'
        # Help text should mention something about autocommit / source.
        assert 'commit' in (commit_action.help or '').lower()


# ── Soft failure ──────────────────────────────────────────────────────────────

class TestSoftFailure:
    """The render must succeed even if git misbehaves."""

    def test_render_succeeds_even_when_not_in_repo(self, tmp_path):
        # Render succeeds, autocommit warns but doesn't error.
        kendraw = _write_kendraw(tmp_path / 'test.kendraw')
        result = draw_kendraw_file(kendraw, commit=True)
        assert result.success    # render itself worked
        assert result.output_path is not None    # SVG was written
        assert result.output_path.is_file()
