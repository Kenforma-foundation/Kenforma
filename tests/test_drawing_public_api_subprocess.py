"""
tests/test_drawing_public_api_subprocess.py
==========================================
A fresh interpreter still binds the public drawing names.

A recent merge silently dropped ``Drawing.auxiliary_view`` from the
package face when ``_LAZY`` / ``__init__`` wiring drifted. This file
starts a new subprocess so the in-process import cache cannot hide
that.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def _fresh(code: str) -> subprocess.CompletedProcess:
    env = dict(**{key: value for key, value in __import__('os').environ.items()})
    env['PYTHONPATH'] = (
        str(REPO) + (
            os_pathsep + env['PYTHONPATH']
            if env.get('PYTHONPATH') else ''
        )
    )
    return subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


os_pathsep = __import__('os').pathsep


def test_drawing_auxiliary_view_is_bound_in_a_fresh_subprocess():
    completed = _fresh(
        'from kenforma.drawing import Drawing\n'
        'assert callable(Drawing.auxiliary_view)\n'
        'from kenforma.drawing.document import DrawingSheet\n'
        'assert callable(DrawingSheet.auxiliary_view)\n'
        'print("ok")\n'
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == 'ok'


def test_r2013_and_kf1dwg_are_bound_in_a_fresh_subprocess():
    completed = _fresh(
        'from kenforma.drawing.backend import _BACKENDS, get_backend\n'
        'assert "dxf2013" in _BACKENDS\n'
        'assert "kf1dwg" in _BACKENDS\n'
        'assert "dwg" not in _BACKENDS\n'
        'backend = get_backend("dxf2013")\n'
        'assert type(backend).__name__ == "DXFR2013Backend"\n'
        'try:\n'
        '    get_backend("dwg")\n'
        'except ValueError as exc:\n'
        '    text = str(exc)\n'
        '    assert "kf1dwg" in text\n'
        '    assert "external converter" in text\n'
        'else:\n'
        '    raise AssertionError("backend=dwg must raise")\n'
        'print("ok")\n'
    )
    assert completed.returncode == 0, completed.stderr
    assert completed.stdout.strip() == 'ok'


@pytest.mark.skipif(
    __import__('importlib').util.find_spec('ezdxf') is None,
    reason='ezdxf required for the R2013 backend',
)
def test_setup_py_pins_ezdxf_below_2():
    text = (REPO / 'setup.py').read_text(encoding='utf-8')
    assert 'ezdxf>=1.1,<2' in text
