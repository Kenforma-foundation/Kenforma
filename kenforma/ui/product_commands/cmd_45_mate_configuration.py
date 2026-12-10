"""
kenforma.ui.product_commands.cmd_45_mate_configuration
======================================================
Ctrl+K Configure Mate… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_mate_configuration import (
    CTX_MATE_CONFIGURATION,
    GROUP_MATE_CONFIGURATION,
    KEY_MATE_CONFIGURATION,
    MATE_CONFIGURATION_KEYWORDS,
    TITLE_MATE_CONFIGURATION,
    bind_mate_configuration,
    mate_configuration_command_enabled,
    mate_configuration_disabled_reason,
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
                    KEY_MATE_CONFIGURATION,
                    TITLE_MATE_CONFIGURATION,
                    MATE_CONFIGURATION_KEYWORDS,
                    '',
                    GROUP_MATE_CONFIGURATION,
                    contexts=frozenset((CTX_MATE_CONFIGURATION,)),
                    enabled=mate_configuration_command_enabled,
                ),
                bind=bind_mate_configuration,
                disabled_reason=mate_configuration_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
