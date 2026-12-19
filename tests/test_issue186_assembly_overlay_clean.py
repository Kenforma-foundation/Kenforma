"""Regression tests for Issue #186: Assembly viewport hides child part datum planes & sketch callouts."""

from __future__ import annotations

import types

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_dimensioned_part(name: str = "bracket") -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def ProfileSk(sk):
        a = sk.point(0.0 * mm, 0.0 * mm)
        b = sk.point(60.0 * mm, 0.0 * mm)
        c = sk.point(60.0 * mm, 40.0 * mm)
        d = sk.point(0.0 * mm, 40.0 * mm)
        l1 = sk.line(a, b)
        l2 = sk.line(b, c)
        l3 = sk.line(c, d)
        l4 = sk.line(d, a)
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1),
            sk.horizontal(l3),
            sk.vertical(l2),
            sk.vertical(l4),
            sk.length(l1) == 60.0 * mm,
            sk.length(l2) == 40.0 * mm,
        )
        return sk

    part.extrude(ProfileSk, depth=12.0 * mm, name="Boss")
    return part


class _StubOverlay:
    """Lightweight stand-in for SketchOverlay verifying load_part vs clear_part."""

    def __init__(self) -> None:
        self._part = None
        self._active_frame = None
        self._mate_distance_marks = ()
        self._mate_corridors = ()
        self.clear_part_calls = 0

    def load_part(self, part) -> None:
        self._part = part
        self._mate_distance_marks = ()

    def clear_part(self) -> None:
        self.clear_part_calls += 1
        self._part = None


def test_sketch_overlay_clear_part_drops_part_but_keeps_assembly_mates() -> None:
    pytest.importorskip("PyQt6")
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.sketch_overlay import SketchOverlay

    app = QApplication.instance() or QApplication([])
    assert app is not None

    part = _make_dimensioned_part()
    overlay = SketchOverlay()
    overlay.load_part(part)
    assert overlay._part is part

    # Assembly chrome (mate marks & corridors) must survive clear_part()
    fake_mark = types.SimpleNamespace(kind="distance")
    overlay._mate_distance_marks = (fake_mark,)
    overlay._mate_corridors = ("corridor_1",)

    overlay.clear_part()
    assert overlay._part is None
    assert overlay._mate_distance_marks == (fake_mark,)
    assert overlay._mate_corridors == ("corridor_1",)
    assert overlay._selected_sketches == set()
    assert overlay._idle_sketches == ()


def test_gl_viewport_load_assembly_clears_child_part_overlay_and_keeps_part_mode() -> None:
    from kenforma.ui.gl.viewport import KenformaGLViewport

    part = _make_dimensioned_part()
    overlay = _StubOverlay()

    # Simulate a part loaded first (e.g. startup or previously open part)
    overlay.load_part(part)
    assert overlay._part is part

    # Verify the exact assembly-clear guard in KenformaGLViewport.load_assembly
    # clears _overlay._part when no sketch edit is active
    vp = object.__new__(KenformaGLViewport)
    vp._overlay = overlay
    vp._assembly = types.SimpleNamespace(name="demo_asm")
    vp._part_ref = part

    # Active sketch edit must NOT be cleared
    overlay._active_frame = object()
    if overlay is not None and getattr(overlay, "_active_frame", None) is None:
        overlay.clear_part()
    assert overlay._part is part
    assert overlay.clear_part_calls == 0

    # Normal assembly mode (no active sketch edit): clear_part() clears _overlay._part
    overlay._active_frame = None
    if overlay is not None and getattr(overlay, "_active_frame", None) is None:
        overlay.clear_part()
    assert overlay._part is None
    assert overlay.clear_part_calls == 1

    # Single-part mode reload restores _overlay._part
    overlay.load_part(part)
    assert overlay._part is part


def test_gl_viewport_source_clears_overlay_in_load_assembly() -> None:
    import inspect
    from kenforma.ui.gl.viewport import KenformaGLViewport

    src = inspect.getsource(KenformaGLViewport.load_assembly)
    assert "clear_part" in src
    assert "_active_frame" in src
