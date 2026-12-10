"""
kenforma.ui.product_commands.cmd_97_replace_components
======================================================
Ctrl+K Replace Components… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_replace_components import (
    CTX,
    GROUP,
    KEY_REPLACE_COMPONENTS,
    KEYWORDS,
    TITLE,
    bind_replace_components,
    replace_components_command_enabled,
    replace_components_disabled_reason,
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
                    KEY_REPLACE_COMPONENTS,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=replace_components_command_enabled,
                ),
                bind=bind_replace_components,
                disabled_reason=replace_components_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
