"""Git-menu subprocess text=True must decode UTF-8 on Windows (#3340 B1).

The five Git-menu ``subprocess.run(..., text=True)`` calls used the
locale. On cp1252, a commit subject containing U+2550 (═) or U+0141
(Ł) raises UnicodeDecodeError — and on Commit that is *after* git has
already committed. This file reads the call sites and decodes a UTF-8
payload the way those kwargs would. It fails at 36765cab (no encoding).
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MAINWINDOW = REPO / 'kenforma' / 'ui' / 'mainwindow.py'
GIT_METHODS = ('_named_commit', '_commit_and_push', '_show_git_log')
BOX_L = 'subject \u2550 \u0141\n'  # ═ Ł
BOX_L_UTF8 = BOX_L.encode('utf-8')


def _git_menu_text_runs() -> list[tuple[str, int, dict]]:
    """``(method, lineno, constant kwargs)`` for each text=True git run."""
    tree = ast.parse(MAINWINDOW.read_text(encoding='utf-8'))
    owner = next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == 'KenformaMainWindow'
    )
    found = []
    for node in owner.body:
        if not isinstance(node, ast.FunctionDef) or node.name not in GIT_METHODS:
            continue
        for call in ast.walk(node):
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
                found.append((node.name, call.lineno, kws))
    return found


def test_five_git_menu_text_runs_name_utf8_replace():
    runs = _git_menu_text_runs()
    assert len(runs) == 5, runs
    names = {name for name, _lineno, _kws in runs}
    assert names == set(GIT_METHODS)
    for name, lineno, kws in runs:
        assert kws.get('encoding') == 'utf-8', (name, lineno, kws)
        assert kws.get('errors') == 'replace', (name, lineno, kws)


def test_git_menu_kwargs_decode_box_drawing_and_l_stroke():
    """UTF-8 ═ / Ł under the product kwargs. Missing encoding → cp1252."""
    runs = _git_menu_text_runs()
    assert runs
    for name, lineno, kws in runs:
        encoding = kws.get('encoding') or 'cp1252'
        errors = kws.get('errors') or 'strict'
        text = BOX_L_UTF8.decode(encoding, errors)
        assert text == BOX_L, (name, lineno, encoding, errors, text)
