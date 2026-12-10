"""The eight ``display and occ`` loft-fallback pins, and their hw-full log.

Hardware full's xvfb step selects ``-m 'display and occ'`` on
``tests/test_gl_loft_viewport_coverage.py``. Pytest treats a skip as
green, so the step also runs ``--check-log`` here and fails unless
every pin printed ``PASSED`` and none printed ``SKIPPED``.

Importing this module does not import PyQt6, OpenGL, or OCC.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


OCC_DISPLAY_MARKER = 'display and occ'
OCC_DISPLAY_FILE = 'tests/test_gl_loft_viewport_coverage.py'
OCC_DISPLAY_PINS: tuple[str, ...] = (
    'test_viewport_notice_is_visible',
    'test_hub_hides_a_refused_loft_behind_it',
    'test_difference_draws_the_block_minus_the_reducer',
    'test_intersection_draws_only_the_overlap',
    'test_fallback_height_matches_sdf_twin',
    'test_sky_and_grid_survive_with_fallback',
    'test_fallback_depth_readback_is_not_half',
    'test_nearer_overlay_wins_over_fallback',
)

_PASSED = re.compile(
    r'::(?P<name>test_[A-Za-z0-9_]+)\s+PASSED\b')
_SKIPPED = re.compile(
    r'::(?P<name>test_[A-Za-z0-9_]+)\s+SKIPPED\b')


def check_occ_display_log(text: str) -> list[str]:
    """Problems in a ``-v -rs`` pytest log. Empty means the eight passed."""
    passed = {match.group('name') for match in _PASSED.finditer(text)}
    skipped = {match.group('name') for match in _SKIPPED.finditer(text)}
    problems: list[str] = []
    for name in OCC_DISPLAY_PINS:
        if name in skipped:
            problems.append(f'{name} SKIPPED')
        elif name not in passed:
            problems.append(f'{name} did not PASS')
    extra = sorted(skipped - set(OCC_DISPLAY_PINS))
    for name in extra:
        problems.append(f'{name} SKIPPED')
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog='tests.occ_display_pins')
    parser.add_argument('--check-log', required=True, type=Path)
    args = parser.parse_args(argv)
    text = args.check_log.read_text(encoding='utf-8', errors='replace')
    problems = check_occ_display_log(text)
    if problems:
        print('occ display pins: FAIL', file=sys.stderr)
        for item in problems:
            print(item, file=sys.stderr)
        return 1
    print(f'occ display pins: {len(OCC_DISPLAY_PINS)} PASSED, 0 SKIPPED')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
