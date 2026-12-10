"""
spikes/k1_fillet_ordering_probe.py
==================================
Reproduces every number in ``docs/k1-fillet-ordering-2026-09-09.md``.

The question this answers: **where in the feature tree does a whole-face
fillet go?** The two tiers that build one disagree, and the disagreement
is invisible until an example actually carries a rounding — which is
what makes it a spike rather than a test. Nothing in ``examples/`` is
filleted, so nothing exercises the conflict, so nothing fails.

The three things measured here:

1. The SDF viewport refuses a rounding that does not **immediately
   follow** its host feature, by name (``FeatureBuildError``).
2. ``kenforma/build_order.py`` warns unless a rounding comes **last**.
3. Those are not two spellings of one rule. On the bracket they cannot
   both be satisfied — and the two orders build **different solids**, so
   there is no "either is fine" answer to fall back on.

Needs pythonocc-core (conda-forge) for the volumes; the viewport half is
pure Python. Run:

    python spikes/k1_fillet_ordering_probe.py
"""

from __future__ import annotations

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

#: The bracket's own dimensions, so the numbers here are the numbers a
#: filleted ``examples/bracket.kenforma`` would produce.
WIDTH, HEIGHT, THICK = 6.0 * inch, 4.0 * inch, 0.25 * inch
HOLE_DIA, HOLE_EDGE = 0.375 * inch, 0.75 * inch
N_HOLES = 4

#: R1/16. Chosen so datums B and C — the flanks ``Boss1.side_3`` and
#: ``Boss1.side_0`` — keep three quarters of their height; a top-face
#: fillet takes its radius out of them.
EDGE_BREAK = 0.0625 * inch


def bracket(fillet_position: str) -> Part:
    """The bracket, with its edge break in one of three places.

    ``'after_host'``  — immediately after ``Boss1``, what the viewport
                        demands.
    ``'last'``        — after the hole pattern, what the B-rep demands.
    ``'none'``        — unfilleted, as it ships today.
    """
    part = Part(units=UnitSystem('inch', 'degree'), name='bracket',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='flange_profile')
    def flange(sk):
        sk.polyline([(0 * inch, 0 * inch), (WIDTH, 0 * inch),
                     (WIDTH, HEIGHT), (0 * inch, HEIGHT)])
        return sk

    part.extrude(flange, depth=THICK, name='Boss1')

    def edge_break():
        part.fillet(part.named_face('Boss1.top'), radius=EDGE_BREAK,
                    name='EdgeBreak')

    if fillet_position == 'after_host':
        edge_break()

    bolt_plane = part.offset_plane(part.XY_plane, offset=THICK)

    @part.sketch(bolt_plane, name='hole_profile')
    def hole(sk):
        sk.circle(sk.point(HOLE_EDGE, HOLE_EDGE), radius=HOLE_DIA / 2.0,
                  name='BoltHole')
        return sk

    cut = part.cut_extrude(hole, depth=THICK, name='Cut1')
    part.pattern_linear(cut, direction='+X',
                        spacing=(WIDTH - 2.0 * HOLE_EDGE) / (N_HOLES - 1),
                        count=N_HOLES, name='HolePattern')

    if fillet_position == 'last':
        edge_break()
    return part


def brep(part):
    """``(volume_mm3, warnings)`` for the B-rep tier.

    Two warning channels, and they are easy to confuse: the evaluator's
    own (``FeatureEvaluator.warnings``, about what OCC could not do) and
    the build-order check (``kenforma/build_order.py``, about the shape
    of the feature list). The ordering rule lives in the second, which
    is why reading only the first makes this conflict disappear.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.build_order import check_build_order
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    shape, _solids = evaluator.evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass(), list(evaluator.warnings) + check_build_order(part)


def viewport(part):
    """``(ok, detail)`` from the GLSL SDF compiler."""
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    try:
        glsl = GlslSdfCompiler().compile(part)
    except Exception as exc:                       # noqa: BLE001
        return False, f'{type(exc).__name__}: {exc}'
    return True, f'{len(glsl)} chars, rounded seam: ' \
                 f'{"sdf_round_intersect" in glsl}'


def main() -> None:
    print(__doc__.strip().split('\n\n')[0])
    print()

    for position in ('none', 'after_host', 'last'):
        part = bracket(position)
        volume, warnings = brep(part)
        ok, detail = viewport(part)

        print(f'── fillet {position} ' + '─' * (52 - len(position)))
        print(f'   B-rep   : {volume:.6f} mm3')
        for w in warnings:
            print(f'             WARNING {w}')
        if not warnings:
            print('             no warnings')
        print(f'   viewport: {"compiles" if ok else "REFUSES"} — {detail}')
        print()

    plain, _ = brep(bracket('none'))
    first, _ = brep(bracket('after_host'))
    last, _ = brep(bracket('last'))
    print('── the part that leaves no way out ' + '─' * 25)
    print(f'   round-then-drill : {first:.6f} mm3  ({plain - first:+.6f})')
    print(f'   drill-then-round : {last:.6f} mm3  ({plain - last:+.6f})')
    print(f'   difference       : {abs(first - last):.6f} mm3')
    print()
    print('   The two orders are different parts, so neither tier is')
    print('   merely being fussy about spelling. Whichever order ships,')
    print('   the other tier is being asked to build something it says')
    print('   it cannot.')


if __name__ == '__main__':
    main()
