"""
tests/test_entry_plane_required_occ.py
======================================
The face-cutting standards helpers must be told which face to cut.

``thread_hole``, ``oring_groove`` and ``sae_port`` each used to default
``plane=`` to ``part.XY_plane``. All three remove material from the named
face *inward*, along that plane's negative normal, so on the ordinary
part — one extruded +Z from the XY plane — the default aimed the tool
away from the body and the feature removed nothing at all, silently.
examples/tapped_flange.kenforma shipped in that state for months.

The measurements below are the reason the default is gone: each helper
is driven against a real solid with the old default face and with the
right one, and the volume is checked either way. The pure-Python half of
the file (the TypeError and its message) is in
``tests/test_entry_plane_required.py``.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for solid checks')


from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator
from kenforma.part import Part, Material
from kenforma.units import UnitSystem, degree, inch


DISC_R    = 1.5 * inch
DISC_T    = 0.5 * inch


def _disc() -> Part:
    """A disc occupying z = 0 .. 0.5 in, built up from the XY plane."""
    part = Part(name='entry_plane_probe',
                units=UnitSystem('inch', 'degree'),
                material=Material.aluminum(),
                registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc_sk')
    def disc_sk(sk):
        sk.circle(sk.point(0 * inch, 0 * inch, name='O'), DISC_R, name='outer')
        return sk

    part.extrude(disc_sk, depth=DISC_T, name='Disc')
    return part


def _volume(part: Part) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    shape, _ = FeatureEvaluator(part).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _top_face(part: Part):
    return part.offset_plane(part.XY_plane, offset=DISC_T)


class TestTheOldDefaultRemovedNothing:
    """The XY plane really is the wrong face for this part.

    Each test names it explicitly — which is still legal, and correct for
    a part built downward — and shows that on a part built *upward* it
    takes nothing off. That is what the removed default did on every
    caller's behalf.
    """

    def test_thread_hole_on_the_bottom_face_is_a_no_op(self):
        part = _disc()
        before = _volume(part)
        part.thread_hole(plane=part.XY_plane, center=(0 * inch, 0 * inch),
                         spec='M6', depth=0.2 * inch, chamfer=False,
                         name='Tap')
        assert _volume(part) == pytest.approx(before, abs=1e-9)

    def test_oring_groove_on_the_bottom_face_is_a_no_op(self):
        part = _disc()
        before = _volume(part)
        part.oring_groove(plane=part.XY_plane, spec='AS568-214',
                          seal_type='static_axial', name='Groove')
        assert _volume(part) == pytest.approx(before, abs=1e-9)

    def test_sae_port_on_the_bottom_face_is_a_no_op(self):
        part = _disc()
        before = _volume(part)
        part.sae_port(plane=part.XY_plane, center=(0 * inch, 0 * inch),
                      spec='SAE-04', name='Port')
        assert _volume(part) == pytest.approx(before, abs=1e-9)


class TestTheRightFaceCuts:

    def test_thread_hole_on_the_top_face_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.thread_hole(plane=_top_face(part), center=(0 * inch, 0 * inch),
                         spec='M6', depth=0.2 * inch, chamfer=False,
                         name='Tap')
        assert _volume(part) < before

    def test_oring_groove_on_the_top_face_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.oring_groove(plane=_top_face(part), spec='AS568-214',
                          seal_type='static_axial', name='Groove')
        assert _volume(part) < before

    def test_sae_port_on_the_top_face_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.sae_port(plane=_top_face(part), center=(0 * inch, 0 * inch),
                      spec='SAE-04', name='Port')
        assert _volume(part) < before


class TestFlipAndDirectionEnterFromTheAwayFace:
    """The bottom face of this disc has its normal pointing *out*.

    Default travel is along that negative normal, so the tool misses
    the body (pinned above). ``direction='+Z'`` and
    ``offset_plane(..., flip=True)`` reverse the cut so it enters.
    These cases fail before the API exists and, after it, fail if the
    cut still goes the wrong way.
    """

    def test_thread_hole_direction_on_the_bottom_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.thread_hole(
            plane=part.XY_plane, center=(0 * inch, 0 * inch),
            spec='M6', depth=0.2 * inch, chamfer=False, direction='+Z',
            name='Tap')
        assert _volume(part) < before

    def test_thread_hole_flip_on_the_bottom_removes_material(self):
        part = _disc()
        before = _volume(part)
        bottom = part.offset_plane(part.XY_plane, offset=0 * inch, flip=True)
        part.thread_hole(
            plane=bottom, center=(0 * inch, 0 * inch),
            spec='M6', depth=0.2 * inch, chamfer=False, name='Tap')
        assert _volume(part) < before

    def test_hole_direction_on_the_bottom_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.hole(
            plane=part.XY_plane, center=(0 * inch, 0 * inch),
            kind='simple', size='M6', through=False, depth=0.2 * inch,
            direction='+Z', name='Clearance')
        assert _volume(part) < before

    def test_oring_groove_flip_on_the_bottom_removes_material(self):
        part = _disc()
        before = _volume(part)
        bottom = part.offset_plane(part.XY_plane, offset=0 * inch, flip=True)
        part.oring_groove(plane=bottom, spec='AS568-214',
                          seal_type='static_axial', name='Groove')
        assert _volume(part) < before

    def test_sae_port_direction_on_the_bottom_removes_material(self):
        part = _disc()
        before = _volume(part)
        part.sae_port(
            plane=part.XY_plane, center=(0 * inch, 0 * inch),
            spec='SAE-04', direction='+Z', name='Port')
        assert _volume(part) < before
