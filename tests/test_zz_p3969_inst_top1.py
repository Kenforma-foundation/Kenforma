"""Pin the new r1 universe displacement: 'inst'…'instance' must stay Configure Component…"""
from kenforma.ui.primary_chrome import COMMAND_REGISTRY, filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)

HOLD = {
    'inst': 'Configure Component…',
    'insta': 'Configure Component…',
    'instan': 'Configure Component…',
    'instanc': 'Configure Component…',
    'instance': 'Configure Component…',
    'instance ': 'Configure Component…',
}


def _specs():
    _clear_product_command_cache()
    return (
        [row.spec for row in discover_product_commands(force=True)]
        + list(COMMAND_REGISTRY)
    )


def test_inst_prefixes_hold_configure_component():
    specs = _specs()
    failed = []
    for query, want in HOLD.items():
        rows = filter_commands(query, specs)
        first = rows[0].title if rows else None
        if first != want:
            failed.append((query, first, want))
    assert failed == [], failed
