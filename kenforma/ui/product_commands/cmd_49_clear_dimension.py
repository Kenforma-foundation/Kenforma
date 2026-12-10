"""
kenforma.ui.product_commands.cmd_49_clear_dimension
===================================================
Ctrl+K Clear Dimension… — feature-local provider.

Always appends ``part.clear_dimension(...)`` after the last top-level
statement. It does not delete the original ``.dimension(...)`` line, so
earlier reads in the script still see the cleared dimension.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_clear_dimension import (
    CTX,
    GROUP,
    KEY_CLEAR_DIMENSION,
    KEYWORDS,
    TITLE,
    clear_dimension_command_enabled,
    clear_dimension_disabled_reason,
)


_PRODUCT_COMMANDS = None


def bind(window):
    """Zero-arg palette trigger. Imports the shared dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, open_clear_dialog,
        )
        from kenforma.ui.product_clear_dimension import bind_clear_dimension
        bind_clear_dimension(window)()
        return ComboClearDialog, open_clear_dialog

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
                    KEY_CLEAR_DIMENSION,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=clear_dimension_command_enabled,
                ),
                bind=bind,
                disabled_reason=clear_dimension_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
