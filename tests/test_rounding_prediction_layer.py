"""
tests/test_rounding_prediction_layer.py
=======================================
What the pure-Python layer must answer about a rounding.

K1's outline §3c lists five things a fillet needs from the layer that has
no solid evaluator: `Part.feature_bbox_si`, `build_order.check_build_order`,
the named-face propagators, `drawing/binding/expected.py`, and
`geometry/hashing.py`. Closing the phase meant checking each rather than
assuming, and three were already covered — the propagators by
`tests/test_propagation_fillet.py` and `tests/test_rounding_face_names.py`,
the binder by `tests/test_rounding_face_names.py`, and the build-order
rule by `tests/test_part_fillet_chamfer.py`, which pins that a rounding
warns when a later feature reaches its seam and not when the feature
misses it.

The two here were not, and they fail differently if they break.

**The bounding box.** A rounding only ever removes material, so it must
not grow the part's box, and a fillet node has no box of its own. Both
hold today — but *incidentally*: `feature_bbox_si` returns `None` for any
kind it does not recognise, and `fillet` is simply not one of the kinds
it recognises. Right answer, no decision behind it. That is exactly the
state a test converts into a guarantee, because the obvious future edit —
teaching it about roundings by returning the host's box — would be wrong
in the one direction that matters, and `bbox_si` is what frames the
viewport camera and sizes a drawing sheet.

**The geometry hash.** This one is not cosmetic. `part_geometry_hash`
backs the collaboration pin: `Assembly._verify_geometry_pin` raises when
a remote part's evaluated geometry stops matching what was recorded, and
the whole value of that check is that the hash moves when the shape does.
If a rounding did not move it, a pinned assembly would silently accept a
part whose fillet had been resized, removed, or moved to another face —
the failure the pin exists to prevent, in the one shape it could not
report. So the assertions below are that the hash separates a plain part
from a rounded one, two radii, two faces, and a fillet from a chamfer.

The outline promised the hash "moves for free" because it is generic over
params. It does. This is the test that keeps that true.
"""

from __future__ import annotations

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


def box(kind=None, *, size=3.0 * mm, selector='Box.top'):
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='rounded', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    if kind == 'fillet':
        part.fillet(part.named_face(selector), radius=size, name='X')
    elif kind == 'chamfer':
        part.chamfer(part.named_face(selector), distance=size, name='X')
    return part


class TestARoundingDoesNotGrowTheBox:
    """A rounding only removes material. Both assertions hold today by
    accident rather than by decision — see the module docstring."""

    def test_a_rounding_node_has_no_box_of_its_own(self):
        part = box('fillet')
        assert part.feature_bbox_si(part._feature_index['X']) is None

    def test_the_part_box_is_unchanged_by_a_rounding(self):
        assert box('fillet').bbox_si() == box().bbox_si()
        assert box('chamfer').bbox_si() == box().bbox_si()

    def test_the_box_is_the_extrude_s_own(self):
        """Stated in metres rather than compared to itself, so a change
        that moved *both* sides together would still be caught."""
        low, high = box('fillet').bbox_si()
        assert low == pytest.approx((0.0, 0.0, 0.0))
        assert high == pytest.approx((0.0508, 0.0508, 0.0254))


class TestTheHashSeesTheRounding:
    """``part_geometry_hash`` backs the collaboration pin.

    ``Assembly._verify_geometry_pin`` raises when a remote part's
    evaluated geometry stops matching its recorded hash. A rounding the
    hash could not see would be a shape change the pin could not report.
    """

    def test_a_rounding_changes_the_hash(self):
        assert part_geometry_hash(box('fillet')) != part_geometry_hash(box())

    def test_two_radii_hash_differently(self):
        assert (part_geometry_hash(box('fillet', size=3.0 * mm))
                != part_geometry_hash(box('fillet', size=4.0 * mm)))

    def test_the_same_radius_on_another_face_hashes_differently(self):
        assert (part_geometry_hash(box('fillet', selector='Box.top'))
                != part_geometry_hash(box('fillet', selector='Box.bottom')))

    def test_a_fillet_and_a_chamfer_hash_differently(self):
        """The two remove different amounts of material from the same
        edges, so a hash that folded them together would let a chamfered
        part pass a fillet's pin."""
        assert (part_geometry_hash(box('fillet'))
                != part_geometry_hash(box('chamfer')))

    def test_the_hash_is_stable_for_one_shape(self):
        """The other half. A hash that changed run to run would make the
        pin fire on every pull and teach everyone to pass --rerecord."""
        assert part_geometry_hash(box('fillet')) == \
            part_geometry_hash(box('fillet'))
