"""
kenforma.ui.product_commands.cmd_88_mechanical_mate
===================================================
Ctrl+K Mechanical Mate… — feature-local provider (gear, screw, limit
distance and limit angle mates in one form).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on
activation. ``PRODUCT_COMMANDS`` is built on first access so import
stays Qt-free.
"""

from kenforma.ui.product_mechanical_mate import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    bind_mechanical_mate,
    mechanical_mate_command_enabled,
    mechanical_mate_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_mechanical_mate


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
                    enabled=mechanical_mate_command_enabled,
                ),
                bind=bind_mechanical_mate,
                disabled_reason=mechanical_mate_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
