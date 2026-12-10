"""
kenforma.ui.product_commands.cmd_42_knit
========================================
Ctrl+K Knit Surfaces… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_knit import (
    KEY_KNIT,
    KNIT_KEYWORDS,
    TITLE_KNIT,
    bind_knit_surfaces,
    knit_command_enabled,
    knit_disabled_reason,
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
                    KEY_KNIT,
                    TITLE_KNIT,
                    KNIT_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=knit_command_enabled,
                ),
                bind=bind_knit_surfaces,
                disabled_reason=knit_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
