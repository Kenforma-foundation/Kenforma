"""
kenforma.ui.product_commands.cmd_72_conic
=========================================
Ctrl+K Conic… and Parabola… — sketch-local providers (two rows, one
backend, no mode toggle).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_conic import (
    CONIC_KEYWORDS,
    KEY_CONIC,
    KEY_PARABOLA,
    PARABOLA_KEYWORDS,
    TITLE_CONIC,
    TITLE_PARABOLA,
    bind_conic,
    bind_parabola,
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
                (10, KEY_CONIC, TITLE_CONIC, CONIC_KEYWORDS, bind_conic),
                (20, KEY_PARABOLA, TITLE_PARABOLA, PARABOLA_KEYWORDS,
                 bind_parabola),
            )
        )
    return _PRODUCT_COMMANDS
