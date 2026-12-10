"""
kenforma.ui.product_commands.cmd_73_linked_curves
=================================================
Ctrl+K Intersection Curve…, Silhouette Entities… and Face Curves… —
sketch-local providers (three rows, one backend, no mode toggle).

Discovery and ``bind(window)`` import no dialog, construct no Qt
widgets, touch no settings or documents, and build no Part. The
trigger imports the form on activation. ``PRODUCT_COMMANDS`` is built
on first access so import stays Qt-free.
"""

from kenforma.ui.product_linked_curves import (
    KEY_FACE_CURVES,
    KEY_INTERSECTION,
    KEY_SILHOUETTE,
    KEYWORDS_FACE_CURVES,
    KEYWORDS_INTERSECTION,
    KEYWORDS_SILHOUETTE,
    TITLE_FACE_CURVES,
    TITLE_INTERSECTION,
    TITLE_SILHOUETTE,
    bind_face_curves,
    bind_intersection,
    bind_silhouette,
    face_command_enabled,
    face_disabled_reason,
    sketch_command_enabled,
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
                (10, KEY_INTERSECTION, TITLE_INTERSECTION,
                 KEYWORDS_INTERSECTION, bind_intersection,
                 sketch_command_enabled, sketch_disabled_reason),
                (20, KEY_SILHOUETTE, TITLE_SILHOUETTE,
                 KEYWORDS_SILHOUETTE, bind_silhouette,
                 sketch_command_enabled, sketch_disabled_reason),
                (30, KEY_FACE_CURVES, TITLE_FACE_CURVES,
                 KEYWORDS_FACE_CURVES, bind_face_curves,
                 face_command_enabled, face_disabled_reason),
            )
        )
    return _PRODUCT_COMMANDS
