"""
kenforma.ui.product_commands.cmd_62_surface_revolve
===================================================
Ctrl+K Surface Revolve… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_surface_revolve import (
    KEY_SURFACE_REVOLVE,
    SURFACE_REVOLVE_KEYWORDS,
    TITLE_SURFACE_REVOLVE,
    bind_surface_revolve,
    surface_revolve_command_enabled,
    surface_revolve_disabled_reason,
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
                    KEY_SURFACE_REVOLVE,
                    TITLE_SURFACE_REVOLVE,
                    SURFACE_REVOLVE_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=surface_revolve_command_enabled,
                ),
                bind=bind_surface_revolve,
                disabled_reason=surface_revolve_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
