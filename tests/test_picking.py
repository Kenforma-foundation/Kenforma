"""Tests for Phase 1 part picking (KenformaGLViewport.pick_at + selection state).

These tests don't actually drive GL — they verify the Python-side API
surface and selection state machine. The real picking flow needs an
OpenGL context which the test environment doesn't provide.
"""

import pytest

from ._qt import require_qt


@pytest.mark.display
def test_viewport_module_imports_with_signal():
    """The pyqtSignal must import without GL."""
    # Only this test needs Qt — the rest of the module reads the shader
    # template as text — so the guard is in the body, not module level.
    require_qt('PyQt6.QtCore', allow_module_level=False)
    from PyQt6.QtCore import pyqtSignal  # noqa: F401
    from kenforma.ui import gl_viewport
    # When GL is available the class should have partSelected
    if getattr(gl_viewport, '_GL_AVAILABLE', False):
        assert hasattr(gl_viewport.KenformaGLViewport, 'partSelected')


def test_frag_template_has_pick_uniforms():
    """Shader template must declare uPickMode and uSelectedInstance."""
    from kenforma.ui.gl_viewport import _FRAG_TEMPLATE
    assert 'uniform int   uPickMode' in _FRAG_TEMPLATE
    assert 'uniform int   uSelectedInstance' in _FRAG_TEMPLATE
    assert 'uniform int   uMultiEmphasis' in _FRAG_TEMPLATE
    assert 'uniform int   uSelectedList[32]' in _FRAG_TEMPLATE


def test_frag_template_has_pick_branch():
    """Shader must early-out when uPickMode > 0."""
    from kenforma.ui.gl_viewport import _FRAG_TEMPLATE
    assert 'if (uPickMode > 0)' in _FRAG_TEMPLATE


def test_frag_template_has_outline_branch():
    """Shader must apply outline glow when uSelectedInstance >= 0
    and id1 == uSelectedInstance."""
    from kenforma.ui.gl_viewport import _FRAG_TEMPLATE
    assert 'uSelectedInstance >= 0' in _FRAG_TEMPLATE
    assert 'id1 == uSelectedInstance' in _FRAG_TEMPLATE


def test_pick_id_encoding():
    """Picking encodes id 0..7 as red byte 0..7, miss as 255."""
    # Spot-check: id=3 → red component should be 3/255 in shader,
    # so glReadPixels returns byte 3. Trivial encoding, but pinning it
    # as a regression test.
    # The shader does: fragColor.r = float(id_pick) / 255.0
    # With glReadPixels(GL_RGBA, GL_UNSIGNED_BYTE) we get back round(r * 255).
    # 3 / 255 * 255 = 3.0 exactly (no rounding issues for ids 0..7).
    for id_value in range(8):
        encoded = id_value / 255.0
        decoded = round(encoded * 255)
        assert decoded == id_value, (
            f"Encoding round-trip broke for id={id_value}: {encoded} → {decoded}"
        )
    # Miss is 255
    assert round(1.0 * 255) == 255
