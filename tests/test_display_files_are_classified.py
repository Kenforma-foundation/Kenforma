"""
tests/test_display_files_are_classified.py
==========================================
#3726 guard: a display-marked test file is either collected by hardware
quick's xvfb step (``quick_xvfb_files``) or named in the frozen
``NOT_QUICK`` set, so a new display file cannot silently skip xvfb.
"""

from __future__ import annotations

from tests.display_not_quick_files import (
    NOT_QUICK,
    NOT_QUICK_SEED_SIZE,
    REPO,
    display_marked_files,
    unclassified_display_files,
)
from tests.gl_viewport_files import has_display_marker, quick_xvfb_files

# Built from parts so this file does not itself carry the display mark.
_MARKED = ('import pytest\n\n\n@pytest.mark.' + 'display'
           + '\ndef test_x():\n    pass\n')


def test_every_display_marked_file_is_classified():
    missing = unclassified_display_files()
    assert missing == [], (
        'display-marked test files in neither quick_xvfb_files() nor '
        'tests/display_not_quick_files.NOT_QUICK (#3726): add each to the '
        'xvfb quick list, or classify it as NOT_QUICK: ' + ', '.join(missing))


def test_not_quick_is_frozen_and_never_grows():
    assert len(NOT_QUICK) <= NOT_QUICK_SEED_SIZE


def test_not_quick_entries_are_live_unlisted_display_files():
    quick = set(quick_xvfb_files())
    stale = sorted(
        rel for rel in NOT_QUICK
        if not (REPO / rel).is_file()
        or not has_display_marker((REPO / rel).read_text(encoding='utf-8'))
        or rel in quick)
    assert stale == []


def test_the_guard_flags_a_new_marked_unlisted_file(tmp_path):
    tests = tmp_path / 'tests'
    tests.mkdir()
    (tests / 'test_new_thing_display.py').write_text(_MARKED, encoding='utf-8')
    (tests / 'test_plain.py').write_text('def test_y():\n    pass\n',
                                         encoding='utf-8')
    assert display_marked_files(tmp_path) == (
        'tests/test_new_thing_display.py',)
    assert unclassified_display_files(
        tmp_path, frozenset(), quick=frozenset()) == [
        'tests/test_new_thing_display.py']
    assert unclassified_display_files(
        tmp_path, frozenset({'tests/test_new_thing_display.py'}),
        quick=frozenset()) == []
    assert unclassified_display_files(
        tmp_path, frozenset(),
        quick=frozenset({'tests/test_new_thing_display.py'})) == []
