"""CLI smoke tests for python -m kenforma.pid."""

from __future__ import annotations

import subprocess
import sys

import pytest

pytest.importorskip('networkx')

from kenforma.pid.cli import main


def test_help_exits_zero():
    with pytest.raises(SystemExit) as exc:
        main(['--help'])
    assert exc.value.code == 0


def test_module_help():
    completed = subprocess.run(
        [sys.executable, '-m', 'kenforma.pid', '--help'],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 0
    assert 'new-pass' in completed.stdout
    assert 'build' in completed.stdout
    assert 'check' in completed.stdout
    assert 'diff' in completed.stdout
    assert 'freeze' in completed.stdout


def test_missing_networkx_message(monkeypatch):
    import kenforma.pid.deps as deps
    from kenforma.pid.errors import MissingExtraError

    def boom():
        raise MissingExtraError(deps.NETWORKX_HINT)

    monkeypatch.setattr(deps, 'require_networkx', boom)
    with pytest.raises(MissingExtraError, match='kenforma\\[pid\\]'):
        deps.require_networkx()


def test_build_set_cli_on_demo_loop_names_the_next_step():
    from pathlib import Path

    demo = Path(__file__).resolve().parent.parent / 'examples' / 'pid' / 'demo_loop' / 'passes' / 'pass-01'
    completed = subprocess.run(
        [sys.executable, '-m', 'kenforma.pid', 'build-set', str(demo)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == 1
    err = completed.stderr
    assert 'not a drawing set' in err
    assert 'drawing_set: true' in err
    assert 'sheets.yaml' in err
    assert 'python -m kenforma.pid build' in err
    assert 'FileNotFoundError' not in err
    assert 'Traceback' not in err
