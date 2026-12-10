"""
kenforma.ui.product_commands.cmd_54_delete_mate
===============================================
Ctrl+K Delete Mate… — feature-local provider.

Always appends ``asm.delete_mate(...)`` after the last top-level
statement. It does not delete the original mate declaration line.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not solve an assembly. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_delete_mate import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    delete_mate_command_enabled,
    delete_mate_disabled_reason,
)


_PRODUCT_COMMANDS = None


def bind(window):
    """Zero-arg palette trigger. Imports the shared dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField, open_clear_dialog,
        )
        from kenforma.ui.product_delete_mate import bind_delete_mate
        bind_delete_mate(window)()
        return ComboClearDialog, ComboField, open_clear_dialog

    return _run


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
                    KEY,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=delete_mate_command_enabled,
                ),
                bind=bind,
                disabled_reason=delete_mate_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
