"""
kenforma.ui.product_commands.cmd_63_width_mate
==============================================
Ctrl+K Width Mate… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on
activation. ``PRODUCT_COMMANDS`` is built on first access so import
stays Qt-free.
"""

from kenforma.ui.product_width_mate import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    bind_width_mate,
    width_mate_command_enabled,
    width_mate_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_width_mate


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
                    enabled=width_mate_command_enabled,
                ),
                bind=bind_width_mate,
                disabled_reason=width_mate_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
