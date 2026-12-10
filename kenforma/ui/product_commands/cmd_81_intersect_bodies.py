"""
kenforma.ui.product_commands.cmd_81_intersect_bodies
====================================================
Ctrl+K Intersect… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_intersect_bodies import (
    KEY_INTERSECT_BODIES,
    INTERSECT_BODIES_KEYWORDS,
    TITLE_INTERSECT_BODIES,
    bind_intersect_bodies,
    intersect_bodies_command_enabled,
    intersect_bodies_disabled_reason,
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
                    KEY_INTERSECT_BODIES,
                    TITLE_INTERSECT_BODIES,
                    INTERSECT_BODIES_KEYWORDS,
                    '',
                    'Features',
                    contexts=frozenset(('part',)),
                    enabled=intersect_bodies_command_enabled,
                ),
                bind=bind_intersect_bodies,
                disabled_reason=intersect_bodies_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
