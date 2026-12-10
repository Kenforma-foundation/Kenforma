"""
kenforma.ui.product_commands.cmd_65_sae_port
============================================
Ctrl+K SAE Port… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_sae_port import (
    KEY_SAE_PORT,
    SAE_PORT_KEYWORDS,
    TITLE_SAE_PORT,
    bind_sae_port,
    sae_port_command_enabled,
    sae_port_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_sae_port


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
                    KEY_SAE_PORT,
                    TITLE_SAE_PORT,
                    SAE_PORT_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=sae_port_command_enabled,
                ),
                bind=bind_sae_port,
                disabled_reason=sae_port_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
