"""
kenforma.ui.product_commands.cmd_89_sheet_metal
===============================================
Ctrl+K Sheet Metal Flat Pattern… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_sheet_metal import (
    KEY_SHEET_METAL,
    SHEET_METAL_KEYWORDS,
    TITLE_SHEET_METAL,
    bind_sheet_metal,
    sheet_metal_command_enabled,
    sheet_metal_disabled_reason,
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
                    KEY_SHEET_METAL,
                    TITLE_SHEET_METAL,
                    SHEET_METAL_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=sheet_metal_command_enabled,
                ),
                bind=bind_sheet_metal,
                disabled_reason=sheet_metal_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
