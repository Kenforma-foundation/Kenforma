"""Pins for the eight hw-full ``display and occ`` loft-fallback tests."""

from __future__ import annotations

import ast
from pathlib import Path

from tests.occ_display_pins import (
    OCC_DISPLAY_FILE,
    OCC_DISPLAY_MARKER,
    OCC_DISPLAY_PINS,
    check_occ_display_log,
)


REPO = Path(__file__).resolve().parent.parent


def test_the_eight_occ_display_pins_are_marked_in_the_coverage_file():
    path = REPO / OCC_DISPLAY_FILE
    tree = ast.parse(path.read_text(encoding='utf-8'))
    has_display = False
    occ_names: set[str] = set()
    for node in tree.body:
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id == 'pytestmark'
                for target in node.targets)
        ):
            has_display = 'display' in ast.dump(node.value)
        if not isinstance(node, ast.FunctionDef):
            continue
        marks = []
        for decorator in node.decorator_list:
            dumped = ast.dump(decorator)
            if 'occ' in dumped:
                marks.append('occ')
        if 'occ' in marks:
            occ_names.add(node.name)
    assert has_display
    assert OCC_DISPLAY_MARKER == 'display and occ'
    assert tuple(sorted(OCC_DISPLAY_PINS)) == tuple(sorted(occ_names))
    assert len(OCC_DISPLAY_PINS) == 8
    assert len(set(OCC_DISPLAY_PINS)) == 8


def test_check_log_requires_eight_passed_and_rejects_a_skip():
    lines = [
        f'tests/test_gl_loft_viewport_coverage.py::{name} PASSED'
        for name in OCC_DISPLAY_PINS
    ]
    assert check_occ_display_log('\n'.join(lines)) == []
    skipped = lines.copy()
    skipped[0] = skipped[0].replace('PASSED', 'SKIPPED')
    problems = check_occ_display_log('\n'.join(skipped))
    assert OCC_DISPLAY_PINS[0] + ' SKIPPED' in problems
    missing = '\n'.join(lines[1:])
    assert any('did not PASS' in item for item in check_occ_display_log(missing))
