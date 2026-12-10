"""
kenforma.ui.product_commands.cmd_80_move_body
=============================================
Ctrl+K Move/Copy Body… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_move_body import (
    KEY_MOVE_BODY,
    MOVE_BODY_KEYWORDS,
    TITLE_MOVE_BODY,
    bind_move_body,
    move_body_command_enabled,
    move_body_disabled_reason,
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
                    KEY_MOVE_BODY,
                    TITLE_MOVE_BODY,
                    MOVE_BODY_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=move_body_command_enabled,
                ),
                bind=bind_move_body,
                disabled_reason=move_body_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
