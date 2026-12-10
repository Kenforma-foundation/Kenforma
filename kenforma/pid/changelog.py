"""Append-only changelog. Past rows are never rewritten."""

from __future__ import annotations

from pathlib import Path

from kenforma.pid.errors import ChangelogRewriteError
from kenforma.pid.model import ChangelogRow, dump_yaml, load_yaml, _list_of


def rows_from_file(path: Path) -> list[ChangelogRow]:
    path = Path(path)
    if not path.is_file():
        return []
    raw = _list_of(load_yaml(path), 'changelog')
    return [ChangelogRow.from_dict(item) for item in raw]


def _row_key(row: ChangelogRow) -> tuple[str, str, str]:
    return (row.id, row.at, row.text)


def assert_prefix_unchanged(
    previous: list[ChangelogRow],
    current: list[ChangelogRow],
) -> None:
    """Refuse any rewrite of already-recorded rows, including spelling."""
    if len(current) < len(previous):
        raise ChangelogRewriteError(
            'changelog is append-only: rows were removed from the history'
        )
    for index, (old, new) in enumerate(zip(previous, current)):
        if _row_key(old) != _row_key(new):
            raise ChangelogRewriteError(
                f'changelog is append-only: row {index} id={old.id!r} was rewritten'
            )


def write_changelog(path: Path, rows: list[ChangelogRow]) -> None:
    """Write changelog.yaml, refusing to change any row already on disk."""
    path = Path(path)
    existing = rows_from_file(path)
    assert_prefix_unchanged(existing, rows)
    dump_yaml(path, {'changelog': [row.to_dict() for row in rows]})


def append_changelog(path: Path, *rows: ChangelogRow) -> list[ChangelogRow]:
    current = rows_from_file(path)
    updated = current + list(rows)
    write_changelog(path, updated)
    return updated
