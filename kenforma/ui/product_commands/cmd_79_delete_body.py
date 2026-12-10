"""
kenforma.ui.product_commands.cmd_79_delete_body
==================================================
Ctrl+K Delete Whole Body… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_delete_body import (
    KEY_DELETE_BODY,
    DELETE_BODY_KEYWORDS,
    TITLE_DELETE_BODY,
    bind_delete_body,
    delete_body_command_enabled,
    delete_body_disabled_reason,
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
                    KEY_DELETE_BODY,
                    TITLE_DELETE_BODY,
                    DELETE_BODY_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=delete_body_command_enabled,
                ),
                bind=bind_delete_body,
                disabled_reason=delete_body_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
