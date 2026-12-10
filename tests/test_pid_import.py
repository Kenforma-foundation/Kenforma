"""Importing kenforma.pid must not pull in networkx (or Graphviz / pyDEXPI)."""

from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PID_INIT = REPO / 'kenforma' / 'pid' / '__init__.py'


def test_pid_package_init_has_no_eager_optional_imports():
    tree = ast.parse(PID_INIT.read_text(encoding='utf-8'))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split('.')[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split('.')[0])
    assert 'networkx' not in imported
    assert 'pydexpi' not in imported
    assert 'yaml' not in imported


def test_import_kenforma_does_not_load_pid():
    import sys
    # Drop any leftover from this worker, then import the top package.
    sys.modules.pop('kenforma.pid', None)
    import kenforma
    assert 'kenforma.pid' not in sys.modules
    assert kenforma.__version__
