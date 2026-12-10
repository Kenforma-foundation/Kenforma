"""
kenforma.ui.product_commands.cmd_76_planar_surface
==================================================
Ctrl+K Planar Surface… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_planar_surface import (
    KEY_PLANAR_SURFACE,
    PLANAR_SURFACE_KEYWORDS,
    TITLE_PLANAR_SURFACE,
    bind_planar_surface,
    planar_surface_command_enabled,
    planar_surface_disabled_reason,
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
                    KEY_PLANAR_SURFACE,
                    TITLE_PLANAR_SURFACE,
                    PLANAR_SURFACE_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=planar_surface_command_enabled,
                ),
                bind=bind_planar_surface,
                disabled_reason=planar_surface_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
