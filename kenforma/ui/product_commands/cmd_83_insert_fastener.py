"""
kenforma.ui.product_commands.cmd_83_insert_fastener
===================================================
Ctrl+K Insert Fastener… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_insert_fastener import (
    KEY_INSERT_FASTENER,
    INSERT_FASTENER_KEYWORDS,
    TITLE_INSERT_FASTENER,
    bind_insert_fastener,
    insert_fastener_command_enabled,
    insert_fastener_disabled_reason,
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
                    KEY_INSERT_FASTENER,
                    TITLE_INSERT_FASTENER,
                    INSERT_FASTENER_KEYWORDS,
                    '',
                    'Assembly',
                    contexts=frozenset(('assembly',)),
                    enabled=insert_fastener_command_enabled,
                ),
                bind=bind_insert_fastener,
                disabled_reason=insert_fastener_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
