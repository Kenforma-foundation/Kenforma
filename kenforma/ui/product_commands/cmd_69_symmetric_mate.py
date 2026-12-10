"""
kenforma.ui.product_commands.cmd_69_symmetric_mate
=================================================
Ctrl+K Symmetric Mate… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on
activation. ``PRODUCT_COMMANDS`` is built on first access so import
stays Qt-free.
"""

from kenforma.ui.product_symmetric_mate import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    bind_symmetric_mate,
    symmetric_mate_command_enabled,
    symmetric_mate_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_symmetric_mate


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
                    KEY,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=symmetric_mate_command_enabled,
                ),
                bind=bind_symmetric_mate,
                disabled_reason=symmetric_mate_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
