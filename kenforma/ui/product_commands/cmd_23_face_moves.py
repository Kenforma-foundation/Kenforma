"""
kenforma.ui.product_commands.cmd_23_face_moves
==============================================
Ctrl+K Move Face… and Rotate Face… — feature-local provider.

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, import no OpenCASCADE, and
do not call Part.move_face / Part.rotate_face. The trigger imports
the dialog on activation.
"""

from kenforma.ui.primary_chrome import CommandSpec
from kenforma.ui.product_command_loader import ProductCommand
from kenforma.ui.product_face_moves import (
    KEY_MOVE_FACE,
    KEY_ROTATE_FACE,
    MOVE_FACE_KEYWORDS,
    ROTATE_FACE_KEYWORDS,
    TITLE_MOVE_FACE,
    TITLE_ROTATE_FACE,
    bind_move_face,
    bind_rotate_face,
    face_moves_command_enabled,
    face_moves_disabled_reason,
)


PRODUCT_COMMANDS = (
    ProductCommand(
        rank=10,
        spec=CommandSpec(
            KEY_MOVE_FACE,
            TITLE_MOVE_FACE,
            MOVE_FACE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=face_moves_command_enabled,
        ),
        bind=bind_move_face,
        disabled_reason=face_moves_disabled_reason,
    ),
    ProductCommand(
        rank=20,
        spec=CommandSpec(
            KEY_ROTATE_FACE,
            TITLE_ROTATE_FACE,
            ROTATE_FACE_KEYWORDS,
            '',
            'Features',
            contexts=frozenset(('part',)),
            enabled=face_moves_command_enabled,
        ),
        bind=bind_rotate_face,
        disabled_reason=face_moves_disabled_reason,
    ),
)
