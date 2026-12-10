"""OCC pins for Part.cosmetic_thread orientation (API brief B9).

The kernel path uses ``_cylinder_convex_sign`` when pythonocc is
present (+1 pin / outward, −1 hole / inward, including
``TopAbs_REVERSED``) and the sibling-radius prediction otherwise.
These cases require the solid so both answers can be compared.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for solid checks')

from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.step_import import _cylinder_convex_sign
from kenforma.units import mm

from tests.test_cosmetic_thread import (
    _boss,
    _pin_by_cut,
    _plate_with_bore,
    _plate_with_sketch_hole,
    _plate_with_two_holes,
    _tube,
)


def _predicted(part, identifier):
    face = part.named_face(identifier)
    node = part.get_feature(face.created_by)
    frame = named_face_frame(part, identifier)
    return part._cosmetic_thread_predicted_internal(face, node, frame)


def _occ(part, identifier):
    face = part.named_face(identifier)
    return part._cosmetic_thread_occ_internal(face)


def test_cosmetic_thread_occ_agrees_with_predicted_on_boss():
    part = _boss()
    assert _occ(part, 'Boss1.lateral') is False
    assert _predicted(part, 'Boss1.lateral') is False
    node = part.cosmetic_thread('Boss1.side', spec='M6x1')
    assert node.params['thread_internal'] is False


def test_cosmetic_thread_occ_agrees_with_predicted_on_bore():
    part = _plate_with_bore()
    assert _occ(part, 'Bore.wall') is True
    assert _predicted(part, 'Bore.wall') is True
    node = part.cosmetic_thread('Bore.wall', spec='M6x1')
    assert node.params['thread_internal'] is True


def test_cosmetic_thread_occ_agrees_with_predicted_on_tube():
    part = _tube()
    assert _occ(part, 'Tube.lateral_inner') is True
    assert _predicted(part, 'Tube.lateral_inner') is True
    assert _occ(part, 'Tube.lateral_outer') is False
    assert _predicted(part, 'Tube.lateral_outer') is False


def test_cosmetic_thread_occ_agrees_with_predicted_on_cut_pin():
    part = _pin_by_cut()
    assert _occ(part, 'Trench.wall_inner') is False
    assert _predicted(part, 'Trench.wall_inner') is False
    assert _occ(part, 'Trench.wall_outer') is True
    assert _predicted(part, 'Trench.wall_outer') is True


def test_cosmetic_thread_occ_reversed_face_keeps_pin_sign():
    """A pin stored as TopAbs_REVERSED still reports +1.

    Boss1.lateral is already REVERSED with inward geometric D1.
    ``_cylinder_convex_sign`` orients that D1 by the face flag, so
    the live face stays a pin. ``face.Reversed()`` complements the
    flag and therefore flips the sign; asserting it stays +1 would
    require ignoring orientation, which mis-classifies this boss
    (and STEP pin/hole twins) as a hole.
    """
    from OCC.Core.TopAbs import TopAbs_REVERSED

    part = _boss()
    occ = part.named_face('Boss1.lateral').occ_face()
    assert occ is not None
    assert occ.Orientation() == TopAbs_REVERSED
    assert _cylinder_convex_sign(occ) > 0.0
    assert _cylinder_convex_sign(occ.Reversed()) < 0.0


def test_cosmetic_thread_occ_agrees_with_predicted_on_sketch_hole():
    part = _plate_with_sketch_hole()
    assert _occ(part, 'Plate.inner_lateral_0') is True
    assert _predicted(part, 'Plate.inner_lateral_0') is True
    node = part.cosmetic_thread('Plate.inner_lateral_0', spec='M6x1')
    assert node.params['thread_internal'] is True


def test_cosmetic_thread_occ_agrees_with_predicted_on_two_holes():
    part = _plate_with_two_holes()
    assert _occ(part, 'Plate.inner_lateral_0') is True
    assert _predicted(part, 'Plate.inner_lateral_0') is True
    assert _occ(part, 'Plate.inner_lateral_1') is True
    assert _predicted(part, 'Plate.inner_lateral_1') is True


def test_cosmetic_thread_occ_refuses_depth_longer_than_face():
    """OCC V-span is millimetres; the face length is metres (≈ 0.010)."""
    part = _boss(depth_mm=10.0)
    face = part.named_face('Boss1.lateral')
    node = part.get_feature('Boss1')
    assert face.occ_face() is not None
    length = part._cosmetic_face_length_si(face, node)
    assert length == pytest.approx(0.010, abs=1e-6)
    with pytest.raises(ValueError) as caught:
        part.cosmetic_thread('Boss1.side', spec='M6x1', depth=20.0 * mm)
    assert str(caught.value) == (
        "cosmetic_thread depth is longer than Boss1.side."
    )
