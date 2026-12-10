"""Git autocommit / collab run_git must decode UTF-8 on Windows (Refs #3340).

The four leftover ``subprocess.run(..., text=True)`` sites from KR-A
review 5458866106 (Lead 2 ruling 6063446315) used the locale. On
cp1252, ``Ángulo.kendraw`` (byte 0x81) or ``flange═.kendraw`` (byte
0x90) raises ``UnicodeDecodeError`` *after* git has already committed.
This file forces that decode on Linux CI and reads the call sites.
It fails at b66d374a (no encoding).
"""

from __future__ import annotations

import ast
import locale
import subprocess
from pathlib import Path

import pytest

from kenforma.collab import _git
from kenforma.drawing._runner import _git_autocommit
from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet

REPO = Path(__file__).resolve().parent.parent
MODULES = (
    REPO / 'kenforma' / 'drawing' / '_runner.py',
    REPO / 'kenforma' / 'collab' / '_git.py',
)
ANGULO = 'Ángulo.kendraw'
FLANGE = 'flange═.kendraw'
BOX_L = 'subject \u2550 \u0141\n'  # ═ Ł
BOX_L_UTF8 = BOX_L.encode('utf-8')


def _force_locale_cp1252(monkeypatch):
    """Windows locale: ``text=True`` subprocess pipes decode as cp1252."""
    monkeypatch.setattr(locale, 'getpreferredencoding', lambda *a, **k: 'cp1252')
    if hasattr(locale, 'getencoding'):
        monkeypatch.setattr(locale, 'getencoding', lambda *a, **k: 'cp1252')


def _init_git_repo(repo_root: Path) -> None:
    subprocess.run(['git', 'init', '-q'], cwd=repo_root, check=True)
    subprocess.run(
        ['git', 'config', 'user.email', 'test@kenforma.local'],
        cwd=repo_root, check=True,
    )
    subprocess.run(
        ['git', 'config', 'user.name', 'Kenforma Test'],
        cwd=repo_root, check=True,
    )
    subprocess.run(
        ['git', 'config', 'commit.gpgsign', 'false'],
        cwd=repo_root, check=True,
    )


def _text_runs(path: Path) -> list[tuple[str, int, dict]]:
    """``(filename, lineno, constant kwargs)`` for each text=True run."""
    tree = ast.parse(path.read_text(encoding='utf-8'))
    found = []
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'run'):
            continue
        kws = {}
        for keyword in call.keywords:
            if keyword.arg and isinstance(keyword.value, ast.Constant):
                kws[keyword.arg] = keyword.value.value
        if kws.get('text') is True:
            found.append((path.name, call.lineno, kws))
    return found


@pytest.mark.parametrize('filename', [ANGULO, FLANGE])
def test_git_autocommit_non_ascii_name_under_cp1252(
    tmp_path, monkeypatch, filename,
):
    _init_git_repo(tmp_path)
    kendraw = tmp_path / filename
    kendraw.write_text(
        'from kenforma.drawing import Drawing, Sheet\n'
        'd = Drawing(sheet=Sheet.B())\n',
        encoding='utf-8',
    )
    drawing = Drawing(sheet=Sheet.B())
    _force_locale_cp1252(monkeypatch)
    sha, warnings = _git_autocommit(kendraw, drawing, 'svg')
    assert sha is not None, warnings
    assert warnings == []
    log = subprocess.run(
        ['git', 'log', '-1', '--pretty=%s'],
        cwd=tmp_path, capture_output=True, encoding='utf-8', check=True,
    )
    assert filename in log.stdout


def test_run_git_non_ascii_subject_under_cp1252(tmp_path, monkeypatch):
    _init_git_repo(tmp_path)
    part = tmp_path / ANGULO.replace('.kendraw', '.kenforma')
    part.write_text('# Classification: UNCONTROLLED\n', encoding='utf-8')
    _force_locale_cp1252(monkeypatch)
    _git.run_git(['add', '--', part.name], cwd=tmp_path)
    result = _git.run_git(['commit', '-m', BOX_L.strip()], cwd=tmp_path)
    assert result.returncode == 0
    logged = _git.run_git(['log', '-1', '--pretty=%s'], cwd=tmp_path)
    assert '\u2550' in logged.stdout
    assert '\u0141' in logged.stdout


def test_text_true_runs_name_utf8_replace():
    runs = []
    for path in MODULES:
        runs.extend(_text_runs(path))
    assert len(runs) == 4, runs
    names = {name for name, _lineno, _kws in runs}
    assert names == {'_runner.py', '_git.py'}
    for name, lineno, kws in runs:
        assert kws.get('encoding') == 'utf-8', (name, lineno, kws)
        assert kws.get('errors') == 'replace', (name, lineno, kws)


def test_git_kwargs_decode_box_drawing_and_l_stroke():
    """UTF-8 ═ / Ł under the product kwargs. Missing encoding → cp1252."""
    runs = []
    for path in MODULES:
        runs.extend(_text_runs(path))
    assert runs
    for name, lineno, kws in runs:
        encoding = kws.get('encoding') or 'cp1252'
        errors = kws.get('errors') or 'strict'
        text = BOX_L_UTF8.decode(encoding, errors)
        assert text == BOX_L, (name, lineno, encoding, errors, text)
