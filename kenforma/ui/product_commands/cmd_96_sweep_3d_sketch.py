"""
kenforma.ui.product_commands.cmd_96_sweep_3d_sketch
===================================================
Ctrl+K Swept Boss Along 3D Sketch… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_sweep_3d_sketch import (
    KEY_SWEEP_3D_SKETCH,
    SWEEP_3D_SKETCH_KEYWORDS,
    TITLE_SWEEP_3D_SKETCH,
    bind_sweep_3d_sketch,
    sweep_3d_sketch_command_enabled,
    sweep_3d_sketch_disabled_reason,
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
                    KEY_SWEEP_3D_SKETCH,
                    TITLE_SWEEP_3D_SKETCH,
                    SWEEP_3D_SKETCH_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=sweep_3d_sketch_command_enabled,
                ),
                bind=bind_sweep_3d_sketch,
                disabled_reason=sweep_3d_sketch_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
