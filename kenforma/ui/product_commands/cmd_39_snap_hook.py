"""
kenforma.ui.product_commands.cmd_39_snap_hook
=============================================
Ctrl+K Snap Hook… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not cut a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_snap_hook import (
    KEY_SNAP_HOOK,
    SNAP_HOOK_KEYWORDS,
    TITLE_SNAP_HOOK,
    bind_snap_hook,
    snap_hook_command_enabled,
    snap_hook_disabled_reason,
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
                    KEY_SNAP_HOOK,
                    TITLE_SNAP_HOOK,
                    SNAP_HOOK_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=snap_hook_command_enabled,
                ),
                bind=bind_snap_hook,
                disabled_reason=snap_hook_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
