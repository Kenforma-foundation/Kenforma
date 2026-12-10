"""
kenforma.ui.product_commands.cmd_92_sketch_3d
=============================================
Ctrl+K 3D Sketch… — feature-local provider (slice 1: points, a line
chain with axis locks, or a spline, over ``Part.sketch_3d``).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_sketch_3d import (
    GROUP_SKETCH_3D,
    KEY_SKETCH_3D,
    SKETCH_3D_KEYWORDS,
    TITLE_SKETCH_3D,
    bind_sketch_3d,
    sketch_3d_command_enabled,
    sketch_3d_disabled_reason,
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
                    KEY_SKETCH_3D,
                    TITLE_SKETCH_3D,
                    SKETCH_3D_KEYWORDS,
                    '',
                    GROUP_SKETCH_3D,
                    contexts=frozenset(('part',)),
                    enabled=sketch_3d_command_enabled,
                ),
                bind=bind_sketch_3d,
                disabled_reason=sketch_3d_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
