"""
kenforma.ui.product_commands.cmd_50_clear_mate_override
=======================================================
Ctrl+K Clear Mate Override… — feature-local provider.

Always appends ``Assembly.clear_mate_override`` after the last
top-level statement. Discovery and ``bind(window)`` import no dialog,
construct no Qt widgets, touch no settings or documents, import no
OpenCASCADE, and do not solve an assembly. The trigger imports the
shared ComboClearDialog on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_clear_mate_override import (
    CTX,
    GROUP,
    KEY_CLEAR_MATE_OVERRIDE,
    KEYWORDS,
    TITLE,
    bind_clear_mate_override,
    clear_mate_override_command_enabled,
    clear_mate_override_disabled_reason,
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
                    KEY_CLEAR_MATE_OVERRIDE,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=clear_mate_override_command_enabled,
                ),
                bind=bind_clear_mate_override,
                disabled_reason=clear_mate_override_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
