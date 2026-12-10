"""Opening view after ``load_part``.

Lead ruling 2026-09-27 (option a): a part first opens at
``home_angles()`` (Front-Right-Top, eye at (+1, −1, +1)) and then
fits. A re-run / F5 keeps the user's camera. A Z-long part used to
open at azimuth 90, elevation 20, and a Y-long part at azimuth 30,
elevation 10.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.ui.viewcube import _LABEL, facing_name, home_angles


class _Compiler:
    def reset_assembly_state(self):
        return None

    def compile(self, _part):
        return ''


class _Box:
    """A part stand-in. ``load_part`` reads the name and the box."""

    features = ()

    def __init__(self, size, name):
        self.name = name
        self._size = tuple(float(value) for value in size)

    def bbox_si(self):
        return (0.0, 0.0, 0.0), self._size


def _viewport():
    """No GL context. ``load_part`` still runs the framing it owns."""
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._camera = OrbitCamera()
    view._compiler = _Compiler()
    view._overlay = None
    view._rebuild_shader = lambda: None
    view.update = lambda: None
    return view


def _facing_text(azimuth, elevation):
    name = facing_name(azimuth, elevation)
    labels = '/'.join(_LABEL[part] for part in name.split('_'))
    return name, labels


@pytest.mark.parametrize(
    ('size', 'name', 'old_angles'),
    [
        ((0.02, 0.02, 0.20), 'z_long', (90.0, 20.0)),
        ((0.02, 0.20, 0.02), 'y_long', (30.0, 10.0)),
    ],
)
def test_load_part_opens_on_the_front_right_top_iso(size, name, old_angles):
    view = _viewport()
    view._camera.azimuth, view._camera.elevation = old_angles
    view._camera.target = np.array([4.0, -3.0, 2.0])
    view.load_part(_Box(size, name))

    home_azimuth, home_elevation = home_angles()
    assert view._camera.azimuth == pytest.approx(home_azimuth)
    assert view._camera.elevation == pytest.approx(home_elevation)

    facing, labels = _facing_text(
        view._camera.azimuth, view._camera.elevation)
    assert facing == 'front_top_right'
    assert labels == 'Front/Top/Right'
    assert labels != 'Left/Top'
    assert facing.count('_') == 2

    eye = np.asarray(view._camera.position(), dtype=float) - view._camera.target
    assert eye[0] > 0.0
    assert eye[1] < 0.0
    assert eye[2] > 0.0

    centre = np.asarray(size, dtype=float) / 2.0
    assert view._camera.target == pytest.approx(centre, abs=1e-9)


def test_run_keeps_the_camera_and_first_open_goes_to_the_iso():
    """First open (and New) go to the iso. A re-run / F5 does not.

    ``keep_camera=True`` is what Run passes after a solid has been
    framed. The user's orbit, target, and distance stay.
    """
    view = _viewport()
    first = _Box((0.02, 0.20, 0.02), 'first')
    view._camera.azimuth, view._camera.elevation = 90.0, 20.0
    assert view.load_part(first) is True

    home_azimuth, home_elevation = home_angles()
    assert view._camera.azimuth == pytest.approx(home_azimuth)
    assert view._camera.elevation == pytest.approx(home_elevation)
    facing, labels = _facing_text(
        view._camera.azimuth, view._camera.elevation)
    assert facing == 'front_top_right'
    assert labels == 'Front/Top/Right'

    view._camera.azimuth = 12.0
    view._camera.elevation = -8.0
    target = view._camera.target.copy()
    distance = float(view._camera.distance)

    assert view.load_part(
        _Box((0.04, 0.10, 0.08), 'rerun'), keep_camera=True) is False
    assert view._camera.azimuth == pytest.approx(12.0)
    assert view._camera.elevation == pytest.approx(-8.0)
    assert view._camera.target == pytest.approx(target, abs=1e-12)
    assert float(view._camera.distance) == pytest.approx(distance)


def test_load_part_skips_the_orbit_program_when_the_part_has_no_loft():
    view = _viewport()
    view.load_part(_Box((0.04, 0.04, 0.04), 'plain'))
    assert view._sdf_glsl_orbit is None
    assert view._loft_orbit_sagitta == 0.0
