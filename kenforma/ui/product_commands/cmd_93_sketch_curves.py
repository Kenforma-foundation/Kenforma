"""
kenforma.ui.product_commands.cmd_93_sketch_curves
=================================================
Ctrl+K Style Spline… and Pierce… — sketch-local providers (two rows, one
backend, no mode toggle) over the shipped ``Sketch.style_spline`` and
``Sketch.pierce`` API.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_sketch_curves import (
    KEY_PIERCE,
    KEY_STYLE,
    PIERCE_KEYWORDS,
    STYLE_KEYWORDS,
    TITLE_PIERCE,
    TITLE_STYLE,
    bind_pierce,
    bind_style,
    pierce_command_enabled,
    pierce_disabled_reason,
    sketch_disabled_reason,
    style_command_enabled,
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
                    enabled=enabled,
                ),
                bind=bind,
                disabled_reason=reason,
            )
            for rank, key, title, keywords, bind, enabled, reason in (
                (10, KEY_STYLE, TITLE_STYLE, STYLE_KEYWORDS, bind_style,
                 style_command_enabled, sketch_disabled_reason),
                (20, KEY_PIERCE, TITLE_PIERCE, PIERCE_KEYWORDS, bind_pierce,
                 pierce_command_enabled, pierce_disabled_reason),
            )
        )
    return _PRODUCT_COMMANDS
