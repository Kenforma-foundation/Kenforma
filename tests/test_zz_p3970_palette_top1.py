"""Pin Ctrl+K top-1 rows that Component Linear Pattern… must not steal."""

from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_component_linear_pattern import TITLE

HOLD = {
    'pat': 'Hour path',
    'comp': 'Configure Component…',
    'compo': 'Configure Component…',
    'compon': 'Configure Component…',
    'compone': 'Configure Component…',
    'componen': 'Configure Component…',
    'component': 'Configure Component…',
    'component ': 'Configure Component…',
    'lin': 'Line',
    'line': 'Line',
    'li': 'Line',
    'configure': 'Configure Component…',
}


def _specs():
    _clear_product_command_cache()
    found = list(discover_product_commands(force=True))
    return [c.spec for c in found] + list(COMMAND_REGISTRY)


def test_existing_top1_rows_hold():
    specs = _specs()
    failed = []
    for query, want in HOLD.items():
        rows = filter_commands(query, specs)
        first = rows[0].title if rows else None
        if first != want:
            failed.append((query, first, want))
    assert failed == [], failed


def test_component_linear_pattern_still_reachable():
    specs = _specs()
    for query in ('linear pattern', 'component linear'):
        rows = filter_commands(query, specs)
        first = rows[0].title if rows else None
        assert first == TITLE, (query, first)
