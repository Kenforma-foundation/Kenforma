"""Pin Ctrl+K top-1 ranking for Delete Component… (#3969).

A displayed title of Delete Component… is a startswith hit for
``del`` / ``delete`` / ``delete c``. Ranking uses ``_RANK_TITLE`` so
those prefixes keep main's winners while the displayed title stays in
the haystack. This file must fail without that ranking entry.
"""

from __future__ import annotations

import re
from dataclasses import replace
from types import SimpleNamespace

from kenforma.ui.command_palette import bind_catalog
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    _RANK_TITLE,
    filter_commands,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_delete_component import (
    ASSEMBLY_ONLY,
    CONFIG_OVERRIDES,
    HAS_MATES,
    HAS_UNNAMED_MATES,
    IN_PATTERN,
    KEY,
    NEED_COMPONENT,
    NOT_WRITTEN,
    TITLE,
    UNCHANGED,
    VERIFY_FAILED,
)


HOLD = {
    'del': 'Delete Face…',
    'dele': 'Delete Face…',
    'delet': 'Delete Face…',
    'delete': 'Delete Face…',
    'delete ': 'Delete Face…',
    'delete c': 'Display/Delete Relations',
    'delete co': 'Display/Delete Relations',
    'delete f': 'Delete Face…',
    'delete m': 'Delete Mate…',
    'comp': 'Configure Component…',
    'component': 'Configure Component…',
    'inst': 'Configure Component…',
    'insta': 'Configure Component…',
    'instan': 'Configure Component…',
    'instanc': 'Configure Component…',
    'instance': 'Configure Component…',
    'rem': 'Clear Datum…',
    'remove': 'Clear Datum…',
    'delete component': 'Delete Component…',
    'delete comp': 'Delete Component…',
}

_FORBIDDEN_RANK_PREFIXES = (
    'del', 'inst', 'comp', 'rem', 'part', 'dis', 'conf',
)
_REMEDY_STRINGS = (
    ASSEMBLY_ONLY, NEED_COMPONENT, HAS_MATES, HAS_UNNAMED_MATES,
    IN_PATTERN, CONFIG_OVERRIDES, VERIFY_FAILED, NOT_WRITTEN, UNCHANGED,
)
_NAMED_COMMAND = re.compile(
    r'(?:reopen|Ctrl\+K)\s+([^.,]+)',
)


def _catalog_specs():
    _clear_product_command_cache()
    return (
        [row.spec for row in discover_product_commands(force=True)]
        + list(COMMAND_REGISTRY)
    )


def top(query, specs):
    rows = filter_commands(query, specs)
    return rows[0].title if rows else None


def _live_part_specs():
    live = bind_catalog(
        SimpleNamespace(_mate_result=None, _last_part=object(), _file_path=None),
        context='part',
    )
    part_specs = [row.spec for row in live]
    bound = {spec.key for spec in part_specs}
    return part_specs + [
        spec for spec in COMMAND_REGISTRY if spec.key not in bound]


def test_p3969_palette_top1():
    specs = _catalog_specs()
    rank = _RANK_TITLE[KEY]
    assert rank == 'zz unlink body…'
    assert not any(rank.startswith(prefix) for prefix in _FORBIDDEN_RANK_PREFIXES)
    assert rank > 'display/delete relations'
    assert rank > 'configure component…'
    assert 'instance' not in rank
    failed = []
    for query, want in HOLD.items():
        first = top(query, specs)
        if first != want:
            failed.append((query, first, want))
    assert failed == [], failed

    part_specs = _live_part_specs()
    live_failed = []
    for query, want in HOLD.items():
        first = top(query, part_specs)
        if first != want:
            live_failed.append((query, first, want))
    assert live_failed == [], live_failed


def test_p3969_remedy_titles_resolve_in_live_palette():
    specs = _catalog_specs()
    names = []
    for text in _REMEDY_STRINGS:
        names.extend(match.group(1).strip() for match in _NAMED_COMMAND.finditer(text))
    assert 'Delete Component…' in names
    assert TITLE == 'Delete Component…'
    ours = next(spec for spec in specs if spec.key == KEY)
    assert ours.title == TITLE
    for name in names:
        rows = filter_commands(name, specs)
        assert rows, name
        assert rows[0].title == name
        if name == TITLE:
            assert rows[0].key == KEY

    mutant = replace(ours, title='Delete Instance…')
    mutant_specs = [mutant if spec.key == KEY else spec for spec in specs]
    rows = filter_commands(TITLE, mutant_specs)
    first = rows[0] if rows else None
    try:
        assert first is not None and first.key == KEY and first.title == TITLE
    except AssertionError:
        return
    raise AssertionError('mutant renaming the palette title must fail the pin')
