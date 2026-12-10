"""
kenforma.ui.product_commands.cmd_98_sketch_picture
==================================================
Ctrl+K Sketch Picture… — a sketch-local provider over the shipped
``Sketch.picture`` API.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The trigger
imports the form on activation. ``PRODUCT_COMMANDS`` is built on first
access so import stays Qt-free.
"""

from kenforma.ui.product_sketch_picture import (
    SKETCH_PICTURE_KEYWORDS,
    KEY_SKETCH_PICTURE,
    TITLE_SKETCH_PICTURE,
    bind_sketch_picture,
    sketch_picture_command_enabled,
    sketch_picture_disabled_reason,
)


_PRODUCT_COMMANDS = None


def __getattr__(name):
    global _PRODUCT_COMMANDS
    if name != "PRODUCT_COMMANDS":
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    if _PRODUCT_COMMANDS is None:
        from kenforma.ui.primary_chrome import CommandSpec
        from kenforma.ui.product_command_loader import ProductCommand

        _PRODUCT_COMMANDS = (
            ProductCommand(
                rank=10,
                spec=CommandSpec(
                    KEY_SKETCH_PICTURE,
                    TITLE_SKETCH_PICTURE,
                    SKETCH_PICTURE_KEYWORDS,
                    "",
                    "Sketch",
                    contexts=frozenset(("part",)),
                    enabled=sketch_picture_command_enabled,
                ),
                bind=bind_sketch_picture,
                disabled_reason=sketch_picture_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
