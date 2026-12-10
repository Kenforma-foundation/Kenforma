"""Pins: #3971 must not change existing Ctrl+K top-1 rows against main.

These lock the typist-visible catalog rank (COMMAND_REGISTRY + discovered
product commands). They PASS on origin/main 3f27d9a7 and FAIL on
994861f6 for the displaced queries.
"""
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_component_circular_pattern import TITLE

# Existing top-1 on main 3f27d9a7 (full catalog).
HOLD = {
    'pat': 'Hour path',
    'comp': 'Configure Component…',
    'compo': 'Configure Component…',
    'compon': 'Configure Component…',
    'compone': 'Configure Component…',
    'componen': 'Configure Component…',
    'component': 'Configure Component…',
    'component ': 'Configure Component…',
    'component c': 'Configure Component…',
    'cir': 'Circle',
    'circ': 'Circle',
    'circle': 'Circle',
    'rot': 'Rotate Entities',
    'axis': 'Axis…',
    'ang': '3 Point Center Rectangle',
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


def test_component_circular_pattern_still_reachable():
    specs = _specs()
    for query in ('circular pattern', 'component circular'):
        rows = filter_commands(query, specs)
        first = rows[0].title if rows else None
        assert first == TITLE, (query, first)
