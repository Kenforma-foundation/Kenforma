"""
kenforma.ui.product_commands.cmd_58_component_circular_pattern
==============================================================
Ctrl+K Component Circular Pattern… — feature-local provider.

Always appends ``asm.pattern_circular(...)`` after the last top-level
statement. Discovery and ``bind(window)`` import no dialog, construct
no Qt widgets, touch no settings or documents, import no OpenCASCADE,
and do not solve an assembly. The trigger imports the form on
activation. ``PRODUCT_COMMANDS`` is built on first access so import
stays Qt-free.
"""

from kenforma.ui.product_component_circular_pattern import (
    CTX,
    GROUP,
    KEY,
    KEYWORDS,
    TITLE,
    bind_component_circular_pattern,
    component_circular_pattern_command_enabled,
    component_circular_pattern_disabled_reason,
)


_PRODUCT_COMMANDS = None


def bind(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""
    return bind_component_circular_pattern(window)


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
                    enabled=component_circular_pattern_command_enabled,
                ),
                bind=bind,
                disabled_reason=component_circular_pattern_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
