"""
tests/test_extrude_side_index_is_write_order.py
===============================================
``<Extrude>.side_<i>`` is the profile's i-th segment, in the order the
profile was written.

**Why this needed proving.** K1 step 5 wires whole-face rounding into the
SDF viewport (#283). `.top` and `.bottom` are wired; `side_<i>` is
**refused**, and the refusal is not about the operator — the design doc
measures the seam construction working on `Box.side_0` against a real
B-rep. What was unproven was the *index*. The registry names `side_<i>`
through ``_resolve_sketch_n_sides`` and predicts its geometry through
``resolve_extrude_side_plane`` / ``_polygon_side_plane``, both of which
reason about winding; ``GlslSdfCompiler``'s polygon emitter, meanwhile,
just walks ``polyline.points_si`` in order. If those two disagreed by so
much as a rotation, the viewport would round a different face than the
exporter — and it would look entirely plausible, which is the failure
mode this project has already paid for once, when the gusset weldment's
``Web.side_0`` alias was written down as the −X flank and is the
underside.

So this file is the missing half of that decision. It compares the
registry's predicted plane for `side_<i>` against the i-th segment of the
profile as written, over the configurations that could plausibly reorder
them: both windings, both profile spellings, all three sketch planes,
both extrude directions, and a profile whose segment count is not four.

**They agree in every case.** The resolvers were written to do this — the
outward-normal convention is documented on ``resolve_extrude_side_plane``
— but "documented" and "measured across the cases that would break it"
are different claims, and only the second one lets the viewport wire
`side_<i>` without guessing.

**What this does not license.** A closed ``sk.line`` chain indexes
correctly here, but ``GlslSdfCompiler`` does not emit its profile at all
— it falls through to the bounding box of the sketch, which #283 refuses
for exactly that reason. Only single-``sk.polyline`` profiles are both
correctly indexed *and* emitted as a real polygon.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.drawing.binding import expected_attrs
from kenforma.geometry._propagation import _resolve_sketch_n_sides
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

MM_PER_INCH = 25.4

#: A rectangle, wound counter-clockwise. Deliberately not a square: a
#: square is symmetric under the rotation this test is trying to detect.
CCW = [(0.0, 0.0), (3.0, 0.0), (3.0, 2.0), (0.0, 2.0)]
CW = list(reversed(CCW))
#: Three sides, so an off-by-one in a four-sided profile cannot hide as a
#: coincidence of the count.
TRIANGLE = [(0.0, 0.0), (3.0, 0.0), (1.0, 2.5)]

#: Sketch (u, v) to world, for the planes the compiler handles.
LIFT = {
    'XY': lambda u, v: (u, v, 0.0),
    'XZ': lambda u, v: (u, 0.0, v),
    'YZ': lambda u, v: (0.0, u, v),
}


def _part(points, *, plane='XY', direction='+Z', as_lines=False):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='sides', material=Material.aluminum())
    plane_obj = {'XY': part.XY_plane, 'XZ': part.XZ_plane,
                 'YZ': part.YZ_plane}[plane]

    if as_lines:
        @part.sketch(plane_obj, name='sk')
        def sk_(sk):
            handles = [sk.point(x * inch, y * inch) for x, y in points]
            for i in range(len(handles)):
                sk.line(handles[i], handles[(i + 1) % len(handles)])
            return sk
    else:
        @part.sketch(plane_obj, name='sk')
        def sk_(sk):
            sk.polyline([(x * inch, y * inch) for x, y in points])
            return sk

    part.extrude(sk_, depth=1.0 * inch, direction=direction, name='Box')
    return part


def _winding(points) -> float:
    """+1 counter-clockwise, -1 clockwise, by the shoelace formula.

    Needed because the outward normal of segment i is the tangent turned
    one way for a CCW loop and the other for a CW one. Getting this wrong
    in the *test* reads exactly like the registry being wrong, which it
    did on the first run of this probe.
    """
    area = sum(points[i][0] * points[(i + 1) % len(points)][1]
               - points[(i + 1) % len(points)][0] * points[i][1]
               for i in range(len(points)))
    return 1.0 if area > 0 else -1.0


def _segment_outward_normal(points, i, plane):
    """The outward normal of the profile's i-th segment, in world coords."""
    a = np.array(points[i], float) * MM_PER_INCH
    b = np.array(points[(i + 1) % len(points)], float) * MM_PER_INCH
    d = b - a
    n = np.array([d[1], -d[0]]) * _winding(points)
    n = n / np.linalg.norm(n)
    return np.array(LIFT[plane](n[0], n[1]), float)


CASES = [
    ('polyline, CCW, XY, +Z', CCW, {}),
    ('polyline, CW, XY, +Z', CW, {}),
    ('polyline, CCW, XY, -Z', CCW, {'direction': '-Z'}),
    ('polyline, CCW, XZ, +Y', CCW, {'plane': 'XZ', 'direction': '+Y'}),
    ('polyline, CCW, YZ, +X', CCW, {'plane': 'YZ', 'direction': '+X'}),
    ('polyline triangle, CCW, XY', TRIANGLE, {}),
    ('sk.line chain, CCW, XY', CCW, {'as_lines': True}),
    ('sk.line chain, CW, XY', CW, {'as_lines': True}),
]


@pytest.mark.parametrize('label,points,kwargs',
                         CASES, ids=[c[0] for c in CASES])
def test_side_i_is_the_i_th_segment_as_written(label, points, kwargs):
    plane = kwargs.get('plane', 'XY')
    part = _part(points, **kwargs)
    node = part._feature_index['Box']

    assert _resolve_sketch_n_sides(node, part) == len(points), (
        f'{label}: the registry does not name one side per segment')

    for i in range(len(points)):
        attrs = expected_attrs(part.named_face(f'Box.side_{i}'), part)
        assert attrs.get('kind') == 'plane', (
            f'{label}: side_{i} predicted as {attrs.get("kind")!r} — '
            f'{attrs.get("reason")}')
        np.testing.assert_allclose(
            np.array(attrs['normal'], float),
            _segment_outward_normal(points, i, plane),
            atol=1e-9,
            err_msg=f'{label}: side_{i} does not face the way the {i}th '
                    f'segment of the profile does')


def test_the_rectangle_is_not_a_square():
    """The fixture's own guard.

    Every assertion above compares a normal. A square profile is
    invariant under the 90° reindexing this test exists to catch, so a
    square would pass while reordered. Three by two inches does not.
    """
    xs = {p[0] for p in CCW}
    ys = {p[1] for p in CCW}
    assert max(xs) - min(xs) != max(ys) - min(ys)


def test_a_circular_profile_names_no_sides():
    """The other half of ``_resolve_sketch_n_sides``'s contract, and the
    reason a rounding on ``.lateral`` is a different question entirely."""
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='cyl', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.circle(sk.point(0 * inch, 0 * inch), radius=1.0 * inch)
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Cyl')

    assert _resolve_sketch_n_sides(part._feature_index['Cyl'], part) is None
