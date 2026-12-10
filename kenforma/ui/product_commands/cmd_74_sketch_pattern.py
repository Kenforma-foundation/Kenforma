"""
kenforma.ui.product_commands.cmd_74_sketch_pattern
==================================================
Ctrl+K Linear Sketch Pattern… and Polar Sketch Pattern… —
sketch-local providers (two rows, one backend, no mode toggle).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_sketch_pattern import (
    CIRCULAR_KEYWORDS,
    KEY_CIRCULAR,
    KEY_LINEAR,
    LINEAR_KEYWORDS,
    TITLE_CIRCULAR,
    TITLE_LINEAR,
    bind_circular,
    bind_linear,
    sketch_command_enabled,
    sketch_disabled_reason,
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

        _PRODUCT_COMMANDS = tuple(
            ProductCommand(
                rank=rank,
                spec=CommandSpec(
                    key, title, keywords, '', 'Sketch',
                    contexts=frozenset(('part',)),
                    enabled=sketch_command_enabled,
                ),
                bind=bind,
                disabled_reason=sketch_disabled_reason,
            )
            for rank, key, title, keywords, bind in (
                (10, KEY_LINEAR, TITLE_LINEAR, LINEAR_KEYWORDS, bind_linear),
                (20, KEY_CIRCULAR, TITLE_CIRCULAR, CIRCULAR_KEYWORDS,
                 bind_circular),
            )
        )
    return _PRODUCT_COMMANDS
