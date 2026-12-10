"""Viewport rounding follows the occurrence the B-rep rounds.

Two extrudes named Rib, 10×10×5 mm and 20×10×6 mm. ``fillet('Rib.top')``
rounds only the first; ``fillet('Rib.occ_2.top')`` rounds only the
second. The compiler used to key the pairing by ``feature.name``, so
the first selector rounded both ribs and the second rounded neither,
while the B-rep rounded exactly the selected one. This compiles to
GLSL text: one ``sdf_round_intersect``, on the primitive whose cap is
that rib's depth, and the other rib stays a sharp extrusion of its
own depth.
"""

from __future__ import annotations

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.gl.compiler import GlslSdfCompiler


def _ribs(selector):
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='ribs', material=Material.aluminum(),
    )
    for i, (depth, width) in enumerate(((5, 10), (6, 20))):
        x0 = 30.0 * i

        @part.sketch(part.XY_plane, name=f'Sk{i}')
        def profile(sk, x0=x0, width=width):
            sk.polyline([
                (x0 * mm, 0 * mm),
                ((x0 + width) * mm, 0 * mm),
                ((x0 + width) * mm, 10 * mm),
                (x0 * mm, 10 * mm),
            ])
            return sk

        part.extrude(profile, depth=depth * mm, name='Rib')
    part.fillet(selector, radius=1 * mm, name='F')
    return part


def _scene(selector: str) -> str:
    source = GlslSdfCompiler().compile(_ribs(selector))
    start = source.index('float sdf_scene')
    return source[start:]


class TestViewportRoundsTheSelectedRib:
    """One rounded-extrude op, on the rib the selector names."""

    def test_rib_top_rounds_only_the_first(self):
        scene = _scene('Rib.top')
        assert scene.count('sdf_round_intersect') == 1
        assert 'sdf_round_intersect(_poly1(p.xy), (1.0 * (p.z - 0.005000)), 0.001000)' in scene
        # The 6 mm rib stays sharp. Its half-depth is 3 mm.
        assert 'abs(p.z - 0.003000) - 0.003000' in scene
        assert 'abs(p.z - 0.002500) - 0.002500' not in scene
        assert 'p.z - 0.006000' not in scene

    def test_rib_occ_2_top_rounds_only_the_second(self):
        scene = _scene('Rib.occ_2.top')
        assert scene.count('sdf_round_intersect') == 1
        assert 'sdf_round_intersect(_poly3(p.xy), (1.0 * (p.z - 0.006000)), 0.001000)' in scene
        # The 5 mm rib stays sharp. Its half-depth is 2.5 mm.
        assert 'abs(p.z - 0.002500) - 0.002500' in scene
        assert 'abs(p.z - 0.003000) - 0.003000' not in scene
        assert 'p.z - 0.005000' not in scene

    def test_the_two_selectors_do_not_emit_the_same_primitive(self):
        first = _scene('Rib.top')
        second = _scene('Rib.occ_2.top')
        assert first != second
        assert first.count('sdf_round_intersect') == second.count('sdf_round_intersect') == 1
