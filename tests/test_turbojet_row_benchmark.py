"""Pins for the #3402-style turbojet four-row timing harness."""

from __future__ import annotations

from pathlib import Path

from tests.turbojet_row_benchmark import (
    DEFAULT_REPEATS,
    HEAD_LABEL,
    MAIN_LABEL,
    MAX_RATIO,
    TreeTiming,
    format_markdown,
    ratio_ok,
)

REPO = Path(__file__).resolve().parents[1]


def test_same_session_bar_is_fifteen_percent():
    """Lead 2 #3351 ruling 6069791399: head within +15% of same-session main."""
    assert MAX_RATIO == 1.15
    assert DEFAULT_REPEATS >= 3
    head = TreeTiming(
        label=HEAD_LABEL, directory=REPO, median_s=11.5, trials_s=(11.0, 11.5, 12.0),
        volume_mm3=1.0, n_faces=10, n_solids=4, valid=True, self_intersection=0)
    main = TreeTiming(
        label=MAIN_LABEL, directory=REPO, median_s=10.0, trials_s=(9.5, 10.0, 10.5),
        volume_mm3=1.0, n_faces=10, n_solids=4, valid=True, self_intersection=0)
    assert ratio_ok([head, main])
    over = TreeTiming(
        label=HEAD_LABEL, directory=REPO, median_s=11.51, trials_s=(11.51,),
        volume_mm3=1.0, n_faces=10, n_solids=4, valid=True, self_intersection=0)
    assert not ratio_ok([over, main])
    table = format_markdown([head, main], repeats=3)
    assert '`head`' in table
    assert '`main`' in table
    assert '1.1500' in table
    assert 'BRepCheck' in table
    assert 'Self-x' in table
    assert str(MAX_RATIO) in table or '1.15' in table
