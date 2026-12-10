"""
kenforma.ui.product_commands.cmd_75_pipe_run
============================================
Ctrl+K Pipe Run… — one ``part.pipe_run(...)`` line from a form.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_pipe_run import (
    KEY_PIPE_RUN,
    KEYWORDS_PIPE_RUN,
    TITLE_PIPE_RUN,
    bind_pipe_run,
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
                rank=20,
                spec=CommandSpec(
                    KEY_PIPE_RUN, TITLE_PIPE_RUN, KEYWORDS_PIPE_RUN, '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=command_enabled,
                ),
                bind=bind_pipe_run,
                disabled_reason=disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
