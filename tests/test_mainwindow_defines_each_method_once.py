"""
KenformaMainWindow must not define the same method twice.

PR #2803 added ``_commit_source_edit`` near the sketch writer. PR #2633
adds a different ``_commit_source_edit`` (source_undo, dirty, re-run)
farther up the file. Git would merge both hunks; Python would keep only
the later ``def``. The sketch writer is ``_write_sketch_source_edit``.
``_drawing_hit`` is already a property getter+setter pair on main.
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

MAINWINDOW = Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'mainwindow.py'

ALLOWED_DUPLICATES = frozenset({'_drawing_hit'})


def _mainwindow_class() -> ast.ClassDef:
    tree = ast.parse(MAINWINDOW.read_text(encoding='utf-8'), filename=str(MAINWINDOW))
    return next(
        node for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == 'KenformaMainWindow'
    )


def _class_body_method_names(cls: ast.ClassDef) -> list[str]:
    names = []
    for node in cls.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            names.append(node.name)
    return names


def test_mainwindow_defines_each_method_once():
    names = _class_body_method_names(_mainwindow_class())
    counts = Counter(names)
    dupes = {
        name: n for name, n in counts.items()
        if n > 1 and name not in ALLOWED_DUPLICATES
    }
    assert dupes == {}, (
        'KenformaMainWindow defines these methods more than once: '
        f'{sorted(dupes)}'
    )
    assert counts.get('_drawing_hit', 0) == 2
    assert counts.get('_write_sketch_source_edit', 0) == 1
