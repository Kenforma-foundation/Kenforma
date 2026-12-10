"""
kenforma.ui.product_commands.cmd_90_sketch_blocks
=================================================
Ctrl+K Make Block… and Insert Block… — sketch-local providers (two
rows, one backend, no mode toggle) over the shipped ``Sketch.block`` /
``Sketch.insert_block`` API.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_sketch_blocks import (
    INSERT_KEYWORDS,
    KEY_INSERT,
    KEY_MAKE,
    MAKE_KEYWORDS,
    TITLE_INSERT,
    TITLE_MAKE,
    bind_insert,
    bind_make,
    insert_command_enabled,
    insert_disabled_reason,
    make_command_enabled,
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
                    enabled=enabled,
                ),
                bind=bind,
                disabled_reason=reason,
            )
            for rank, key, title, keywords, bind, enabled, reason in (
                (10, KEY_MAKE, TITLE_MAKE, MAKE_KEYWORDS, bind_make,
                 make_command_enabled, sketch_disabled_reason),
                (20, KEY_INSERT, TITLE_INSERT, INSERT_KEYWORDS, bind_insert,
                 insert_command_enabled, insert_disabled_reason),
            )
        )
    return _PRODUCT_COMMANDS
