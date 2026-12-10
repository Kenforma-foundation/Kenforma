"""
kenforma.ui.product_commands.cmd_85_route_pipes
===============================================
Ctrl+K Route Pipes… — route a table of pipe lines in a part and
write one frozen ``part.pipe_run(...)`` line per line (one undo).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_route_pipes import (
    KEY_ROUTE_PIPES,
    KEYWORDS_ROUTE_PIPES,
    TITLE_ROUTE_PIPES,
    bind_route_pipes,
    command_enabled,
    disabled_reason,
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
                rank=21,
                spec=CommandSpec(
                    KEY_ROUTE_PIPES, TITLE_ROUTE_PIPES, KEYWORDS_ROUTE_PIPES, '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=command_enabled,
                ),
                bind=bind_route_pipes,
                disabled_reason=disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
