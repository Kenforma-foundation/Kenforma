"""
kenforma.features
=================
Self-registering feature plugin architecture.

Each feature kind can live in its own self-contained module under
``kenforma/features/<kind>.py`` and register a :class:`FeatureSpec` via
:func:`register_feature`. The package itself is pure Python and must
never import OCC, PyQt6, or OpenGL at import time.
"""

from __future__ import annotations

from kenforma.features.registry import (
    FeatureSpec,
    all_features,
    discover_features,
    get_feature,
    plugin_face_modifying_methods,
    plugin_non_face_moving_methods,
    register_feature,
    resolve_hook,
    unregister_feature,
)

__all__ = [
    'FeatureSpec',
    'all_features',
    'discover_features',
    'get_feature',
    'plugin_face_modifying_methods',
    'plugin_non_face_moving_methods',
    'register_feature',
    'resolve_hook',
    'unregister_feature',
]
