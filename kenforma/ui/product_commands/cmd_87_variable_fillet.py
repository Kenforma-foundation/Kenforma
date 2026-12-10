"""
kenforma.ui.product_commands.cmd_87_variable_fillet
===================================================
Ctrl+K Variable Size Fillet… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_variable_fillet import (
    KEY_VARIABLE_FILLET,
    VARIABLE_FILLET_KEYWORDS,
    TITLE_VARIABLE_FILLET,
    bind_variable_fillet,
    variable_fillet_command_enabled,
    variable_fillet_disabled_reason,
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
                    KEY_VARIABLE_FILLET,
                    TITLE_VARIABLE_FILLET,
                    VARIABLE_FILLET_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=variable_fillet_command_enabled,
                ),
                bind=bind_variable_fillet,
                disabled_reason=variable_fillet_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
