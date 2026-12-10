"""CLI status glyphs must not crash a cp1252 stdout (#3319).

``kenforma check`` / ``run`` / ``tour`` print U+2705 / U+2032 / U+2713 /
U+2717 / U+2192 / U+2500. On Windows, a redirected pipe is cp1252 and
those prints used to raise UnicodeEncodeError after a successful run
(exit 1). This file runs the real CLI in a subprocess with
PYTHONIOENCODING=cp1252. It fails on main, where runner.main() never
reconfigures stdout.
"""

from __future__ import annotations

import os
import subprocess
import sys
from io import StringIO
from pathlib import Path

import pytest

from kenforma.runner import _glyph, configure_stdio, fold_glyphs


REPO = Path(__file__).resolve().parent.parent
FIRST_HOUR = REPO / 'examples' / 'first_hour.kenforma'
FILLETED = REPO / 'examples' / 'filleted_block.kenforma'


def _cli(*args: str) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env['PYTHONIOENCODING'] = 'cp1252'
    return subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', *args],
        cwd=REPO,
        capture_output=True,
        timeout=180,
        env=env,
    )


@pytest.mark.parametrize('args', [
    ('check', str(FIRST_HOUR)),
    ('tour',),
    ('run', str(FIRST_HOUR)),
    ('check', '-v', str(FIRST_HOUR)),
    ('check', str(FIRST_HOUR), str(FILLETED)),
])
def test_cli_exits_0_when_stdout_is_cp1252(args):
    result = _cli(*args)
    assert result.returncode == 0, result.stderr.decode('cp1252', 'replace')


def test_check_first_token_is_ok_under_cp1252():
    result = _cli('check', str(FIRST_HOUR))
    assert result.returncode == 0, result.stderr.decode('cp1252', 'replace')
    assert result.stdout.decode('cp1252').split()[0] == 'OK'


def test_configure_stdio_replaces_on_a_cp1252_buffer(tmp_path):
    path = tmp_path / 'out.txt'
    with path.open('w', encoding='cp1252', errors='strict', newline='') as handle:
        configure_stdio(handle, handle)
        handle.write('\u2705 OK\n')
    assert path.read_bytes() == b'? OK\n'


def test_glyph_falls_back_when_the_stream_is_cp1252(tmp_path):
    with (tmp_path / 'out.txt').open('w', encoding='cp1252', errors='strict') as handle:
        assert _glyph('\u2705', 'OK', stream=handle) == 'OK'
        assert _glyph('OK', 'X', stream=handle) == 'OK'


def test_fold_glyphs_rewrites_a_cp1252_summary():
    class _Cp1252:
        encoding = 'cp1252'

    stream = _Cp1252()
    assert fold_glyphs('\u2705 OK \u2500 \u2032 \u2192', stream=stream) == (
        "OK OK - ' ->"
    )
    assert fold_glyphs('\u2717', stream=stream) == 'x'


def test_configure_stdio_when_sys_stdout_is_none(monkeypatch):
    monkeypatch.setattr(sys, 'stdout', None)
    monkeypatch.setattr(sys, 'stderr', None)
    assert configure_stdio() is None


def test_configure_stdio_when_stdout_is_stringio(monkeypatch):
    buf = StringIO()
    monkeypatch.setattr(sys, 'stdout', buf)
    monkeypatch.setattr(sys, 'stderr', buf)
    assert configure_stdio() is None
    assert buf.getvalue() == ''


def test_main_reconfigures_stdio_before_argparse():
    import ast

    tree = ast.parse((REPO / 'kenforma' / 'runner.py').read_text(encoding='utf-8'))
    main = next(
        node for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name == 'main'
    )
    first = next(
        stmt for stmt in main.body
        if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Constant)
    )
    assert isinstance(first, ast.Expr)
    assert isinstance(first.value, ast.Call)
    assert isinstance(first.value.func, ast.Name)
    assert first.value.func.id == 'configure_stdio'
