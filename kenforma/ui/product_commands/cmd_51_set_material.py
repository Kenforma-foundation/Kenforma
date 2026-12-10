"""
kenforma.ui.product_commands.cmd_51_set_material
================================================
Ctrl+K Set Material… — feature-local provider.

Writes the chosen shipped ``Material`` preset into the ``Part(...)``
constructor's ``material=`` keyword. It does not append
``part.material = ...``.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not build a Part. The trigger imports the form on activation.
``PRODUCT_COMMANDS`` is built on first access so import stays Qt-free.
"""

from kenforma.ui.product_set_material import (
    CTX,
    GROUP,
    KEY_SET_MATERIAL,
    KEYWORDS,
    TITLE,
    set_material_command_enabled,
    set_material_disabled_reason,
)


_PRODUCT_COMMANDS = None


def bind(window):
    """Zero-arg palette trigger. Imports the shared dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField, open_clear_dialog,
        )
        from kenforma.ui.product_set_material import bind_set_material
        bind_set_material(window)()
        return ComboClearDialog, ComboField, open_clear_dialog

    return _run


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
                    KEY_SET_MATERIAL,
                    TITLE,
                    KEYWORDS,
                    '',
                    GROUP,
                    contexts=frozenset((CTX,)),
                    enabled=set_material_command_enabled,
                ),
                bind=bind,
                disabled_reason=set_material_disabled_reason,
            ),
        )
    return _PRODUCT_COMMANDS
