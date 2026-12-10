"""
kenforma.ui.product_commands.cmd_71_thread_bolt
===============================================
Ctrl+K Bolt… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_thread_bolt import (
    KEY_THREAD_BOLT,
    TITLE_THREAD_BOLT,
    THREAD_BOLT_KEYWORDS,
    bind_thread_bolt,
    thread_bolt_command_enabled,
    thread_bolt_disabled_reason,
)


_PRODUCT_COMMANDS = None


bind = bind_thread_bolt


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
                    KEY_THREAD_BOLT,
                    TITLE_THREAD_BOLT,
                    THREAD_BOLT_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=thread_bolt_command_enabled,
                ),
                bind=bind_thread_bolt,
                disabled_reason=thread_bolt_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
