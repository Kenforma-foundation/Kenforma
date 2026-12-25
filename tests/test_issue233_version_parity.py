"""Tests for Issue #233: __version__ and setup.py metadata parity at 0.5.7."""

from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import kenforma

REPO_ROOT = Path(__file__).resolve().parent.parent


def _parse_setup_call() -> ast.Call:
    tree = ast.parse((REPO_ROOT / 'setup.py').read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'setup':
            return node
    raise AssertionError('setup() call not found in setup.py')


def test_kenforma_version_is_0_5_7() -> None:
    assert kenforma.__version__ == '0.5.7'


def test_setup_py_reads_version_dynamically_matching_package() -> None:
    setup_text = (REPO_ROOT / 'setup.py').read_text(encoding='utf-8')
    assert "version      = '0.2.0'" not in setup_text
    assert 'encoding=' in setup_text

    # Run `python setup.py --version` in a subprocess without importing kenforma.
    proc = subprocess.run(
        [sys.executable, 'setup.py', '--version'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == kenforma.__version__ == '0.5.7'


def test_setup_py_declares_kenforma_ui_console_script() -> None:
    call = _parse_setup_call()
    ep_kw = next((kw for kw in call.keywords if kw.arg == 'entry_points'), None)
    assert ep_kw is not None, 'entry_points missing from setup()'
    ep_dict = ast.literal_eval(ep_kw.value)
    scripts = ep_dict.get('console_scripts', [])
    assert 'kenforma=kenforma.runner:main' in scripts
    assert 'kenforma-ui=kenforma.ui:launch' in scripts
    assert 'kenforma-dof-worker=kenforma.ui.dof_process:console_main' in scripts
