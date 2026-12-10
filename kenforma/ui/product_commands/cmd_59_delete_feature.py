"""
kenforma.ui.product_commands.cmd_59_delete_feature
==================================================
Ctrl+K Delete Feature… — feature-local provider.

Always appends ``part.delete_feature(...)`` after the last top-level
statement. It does not delete the original definition line.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not rebuild a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_delete_feature import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    bind_delete_feature,
    delete_feature_command_enabled,
    delete_feature_disabled_reason,
)


_PRODUCT_COMMANDS = None


def bind(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""
    return bind_delete_feature(window)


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
                    enabled=delete_feature_command_enabled,
                ),
                bind=bind,
                disabled_reason=delete_feature_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
