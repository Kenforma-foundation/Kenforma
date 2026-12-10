"""
tests/test_audit_face_binding.py
================================
The face-binding audit injects ``__file__``, the way the runner does.

STATUS.md §4 item 19: ``spikes/drawings/audit_face_binding.py`` called
``execute_kenforma_source(path.read_text())`` with no extra globals.
Assembly files do ``base_path=__file__`` (or auto-detect it from the
caller's globals) so ``insert()`` can resolve the part next to them.
Without that name they raise, and the audit printed "did not build"
for all six shipped assemblies — a bug in the audit, not in the six
files, which do build.

This is the audit's own call, not a re-test of the runner. Pure
Python: executing an assembly file does not need OpenCASCADE.

Run with:
    pytest tests/test_audit_face_binding.py -v
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from kenforma.units import execute_kenforma_source


REPO_ROOT = Path(__file__).parent.parent
AUDIT = REPO_ROOT / 'spikes' / 'drawings' / 'audit_face_binding.py'
ANGLE_BRACKET = REPO_ROOT / 'examples' / 'angle_bracket.kenforma'


def _audit():
    """Load the spike by path — ``spikes/`` is not a package."""
    spec = importlib.util.spec_from_file_location('audit_face_binding', AUDIT)
    module = importlib.util.module_from_spec(spec)
    sys.modules['audit_face_binding'] = module
    spec.loader.exec_module(module)
    return module


def test_audit_injects_file_so_an_assembly_example_builds():
    """Without ``__file__`` this file's ``base_path=__file__`` is a NameError.

    That is the whole defect: the audit swallowed it as "did not build".
    Passing the path in, the way ``runner.py`` does, is what makes
    ``insert()`` resolve ``bracket.kenforma`` next to this file.
    """
    path = ANGLE_BRACKET

    with pytest.raises(NameError, match='__file__'):
        execute_kenforma_source(path.read_text(encoding='utf-8'))

    result = _audit().audit_part(path)
    assert 'error' not in result, result.get('error')
    assert result.get('assembly') is True
