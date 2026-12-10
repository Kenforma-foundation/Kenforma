"""
kenforma.ui.product_commands.cmd_47_clear_datum
===============================================
Ctrl+K Clear Datum… — feature-local provider.

``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_clear_datum import (
    CTX,
    GROUP,
    KEY_CLEAR_DATUM,
    KEYWORDS,
    TITLE,
    bind_clear_datum,
    clear_datum_command_enabled,
    clear_datum_disabled_reason,
)


_PRODUCT_COMMANDS = None


def __getattr__(name):
    global _PRODUCT_COMMANDS
    if name != 'PRODUCT_COMMANDS':
        raise AttributeError(
            f'module {__name__!r} has no attribute {name!r}')
    if _PRODUCT_COMMANDS is None:
        from kenforma.ui.primary_chrome import CommandSpec
        from kenforma.ui.product_command_loader import ProductCommand
        _PRODUCT_COMMANDS = (
            ProductCommand(
                rank=10,
                spec=CommandSpec(
                    KEY_CLEAR_DATUM,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=clear_datum_command_enabled,
                ),
                bind=bind_clear_datum,
                disabled_reason=clear_datum_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
