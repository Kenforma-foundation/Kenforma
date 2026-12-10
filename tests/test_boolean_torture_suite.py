"""Tests for deterministic OCC boolean torture suite."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.boolean_torture_suite import (
    TORTURE_CASE_IDS,
    run_boolean_torture_suite,
)


def test_boolean_torture_metadata_and_zero_occ_import() -> None:
    assert len(TORTURE_CASE_IDS) == 5
    code = (
        "import sys; import kenforma.geometry.boolean_torture_suite as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert len(m.TORTURE_CASE_IDS) == 5"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_run_boolean_torture_suite_all_5_pass() -> None:
    rep = run_boolean_torture_suite()
    assert rep.total_cases == 5
    assert rep.passed_cases == 5, [c for c in rep.cases if not c.passed]
    assert rep.all_passed is True
    assert '"all_passed": true' in json.dumps(rep.to_dict())
