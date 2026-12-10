"""
kenforma.ui.product_commands.cmd_48_clear_tolerance
===================================================
Ctrl+K Clear Tolerance… — feature-local provider.

Always appends ``part.clear_tolerance(...)`` after the last top-level
statement. It does not delete the original ``.tolerance(...)`` line, so
earlier reads in the script (for example PMI export) still see the
cleared tolerance.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_clear_tolerance import (
    CLEAR_TOLERANCE_CONTEXTS,
    CLEAR_TOLERANCE_GROUP,
    CLEAR_TOLERANCE_KEYWORDS,
    CLEAR_TOLERANCE_STEM,
    KEY_CLEAR_TOLERANCE,
    TITLE_CLEAR_TOLERANCE,
    bind_clear_tolerance,
    clear_tolerance_command_enabled,
    clear_tolerance_disabled_reason,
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
                    KEY_CLEAR_TOLERANCE,
                    TITLE_CLEAR_TOLERANCE,
                    CLEAR_TOLERANCE_KEYWORDS,
                    '',
                    CLEAR_TOLERANCE_GROUP,
                    stem=CLEAR_TOLERANCE_STEM,
                    contexts=CLEAR_TOLERANCE_CONTEXTS,
                    enabled=clear_tolerance_command_enabled,
                ),
                bind=bind_clear_tolerance,
                disabled_reason=clear_tolerance_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
