"""
kenforma.ui.product_commands.cmd_68_vent
========================================
Ctrl+K Vent… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_vent import (
    KEY_VENT,
    TITLE_VENT,
    VENT_KEYWORDS,
    bind_vent,
    vent_command_enabled,
    vent_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_vent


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
                    KEY_VENT,
                    TITLE_VENT,
                    VENT_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=vent_command_enabled,
                ),
                bind=bind_vent,
                disabled_reason=vent_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
