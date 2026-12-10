"""
kenforma.ui.product_commands.cmd_44_component_configuration
===========================================================
Ctrl+K Configure Component… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build an Assembly. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_component_configuration import (
    COMPONENT_CONFIGURATION_KEYWORDS,
    CTX_ASSEMBLY,
    GROUP_COMPONENT_CONFIGURATION,
    KEY_COMPONENT_CONFIGURATION,
    TITLE_COMPONENT_CONFIGURATION,
    bind_component_configuration,
    component_configuration_command_enabled,
    component_configuration_disabled_reason,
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
                    KEY_COMPONENT_CONFIGURATION,
                    TITLE_COMPONENT_CONFIGURATION,
                    COMPONENT_CONFIGURATION_KEYWORDS,
                    '',
                    GROUP_COMPONENT_CONFIGURATION,
                    contexts=frozenset((CTX_ASSEMBLY,)),
                    enabled=component_configuration_command_enabled,
                ),
                bind=bind_component_configuration,
                disabled_reason=component_configuration_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
