"""
kenforma.ui.gl_viewport
=======================
Compatibility shim — the GL viewport was split into the
``kenforma.ui.gl`` subpackage during Tier 2.4 of the audit.

This module re-exports the public surface so existing imports continue
to work:

    from kenforma.ui.gl_viewport import KenformaGLViewport, _GL_AVAILABLE

still resolves correctly. New code should prefer the canonical paths:

    from kenforma.ui.gl            import _GL_AVAILABLE, _GL_IMPORT_ERROR
    from kenforma.ui.gl.viewport   import KenformaGLViewport, camera_drag_for
    from kenforma.ui.gl.camera     import OrbitCamera
    from kenforma.ui.gl.compiler   import GlslSdfCompiler
    from kenforma.ui.gl.shaders    import _VERT_SRC, _FRAG_TEMPLATE, _part_material

See ``kenforma/ui/gl/__init__.py`` for the package overview.
"""

from __future__ import annotations

# Public sentinels
from kenforma.ui.gl import _GL_AVAILABLE, _GL_IMPORT_ERROR

# Public classes
from kenforma.ui.gl.camera   import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport, camera_drag_for

# Public module-level symbols that some callers (diagnose_vane.py, tests)
# reach through this module by name.
from kenforma.ui.gl.shaders import (
    _VERT_SRC,
    _FRAG_TEMPLATE,
    _MATERIAL_PRESETS,
    _RANDOM_PALETTE,
    _part_material,
)

__all__ = [
    '_GL_AVAILABLE', '_GL_IMPORT_ERROR',
    'OrbitCamera', 'GlslSdfCompiler', 'KenformaGLViewport',
    'camera_drag_for',
    '_VERT_SRC', '_FRAG_TEMPLATE', '_MATERIAL_PRESETS',
    '_RANDOM_PALETTE', '_part_material',
]
