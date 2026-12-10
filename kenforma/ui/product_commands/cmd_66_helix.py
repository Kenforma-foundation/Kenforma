"""
kenforma.ui.product_commands.cmd_66_helix
=========================================
Ctrl+K Helix… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_helix import (
    KEY_HELIX,
    HELIX_KEYWORDS,
    TITLE_HELIX,
    bind_helix,
    helix_command_enabled,
    helix_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_helix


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
                    KEY_HELIX,
                    TITLE_HELIX,
                    HELIX_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=helix_command_enabled,
                ),
                bind=bind_helix,
                disabled_reason=helix_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
