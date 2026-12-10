"""#3189 / #3196 / #3284 — Exit after a solid appears while sitting: keep orientation, refit.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step runs these pins on a PR. The GL widget is a QWidget host
with a real OrbitCamera and ``fit_scene``; this file does not
construct KenformaGLViewport.

New → sit XY → a Run that produces a solid → Exit restores the
entry snapshot's azimuth and elevation and frames the new solid
so its bbox projects inside the viewport. Sitting on an
already-fitted document still restores the exact snapshot pose.
keep_camera for a same-document Run is unchanged.

#3196 adds the assembly latch: sit on a component plane, a Run
that shows a new component solid, Exit refits when ``scene_bounds``
is a non-empty finite box. Invalid bounds stay restore-only.
GPU N1: Auto Normal To off with an unmoved eye still refits.

#3284: Exit at 692×818 (editor open) must use the widget aspect
so the pad is framed L/R, not only centred.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QSettings  # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.ui.box_select import project_aabb, project_point  # noqa: E402
from kenforma.ui.gl.camera import OrbitCamera  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.safe_camera import read_pose, write_pose  # noqa: E402
from kenforma.ui.sketch_normal_to import looks_along_plus_normal  # noqa: E402
from kenforma.ui.viewport import _part_has_fittable_solid  # noqa: E402

pytestmark = pytest.mark.display

#: Offset far enough from the empty-document target that restoring
#: the New iso leaves the pad off-screen until Exit refits.
_OFFSET_SOLID = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    side = 40.0 * mm
    ox = 400.0 * mm
    zero = 0.0 * mm
    sk.polyline(
        [(ox, zero), (ox + side, zero), (ox + side, side), (ox, side)],
        name='outline',
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""

_ASSEMBLY_WITH_PLATE = """\
# Classification: UNCONTROLLED
from kenforma.units import UnitSystem, mm
from kenforma.assembly import Assembly

assembly = Assembly(
    name='pad_stack',
    units=UnitSystem('mm', 'degree'),
)
plate = assembly.insert('plate.kenforma', name='plate')
"""

_VIEW_W = 800
_VIEW_H = 600
#: QA1 laptop proof, editor open (#3284 / #2920 item e).
_NARROW_W = 692
_NARROW_H = 818


def _union_instance_bboxes(assembly):
    lo = hi = None
    for inst in getattr(assembly, 'instances', ()) or ():
        part = getattr(inst, 'part', None)
        if part is None or not _part_has_fittable_solid(part):
            continue
        plo, phi = part.bbox_si()
        plo = [float(v) for v in plo]
        phi = [float(v) for v in phi]
        if lo is None:
            lo, hi = plo, phi
            continue
        lo = [min(a, b) for a, b in zip(lo, plo)]
        hi = [max(a, b) for a, b in zip(hi, phi)]
    if lo is None:
        return None
    return tuple(lo), tuple(hi)


class _FitGL(QWidget):
    """Forwards keep_camera; fit_scene frames part or assembly bbox."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(_VIEW_W, _VIEW_H)
        self._camera = OrbitCamera()
        self._part = None
        self._assembly = None
        self.keep_flags = []
        self.fit_calls = 0
        self.bounds_override = False
        self._override_bounds = None

    def load_part(self, part, *, keep_camera: bool = False):
        self._part = part
        self._assembly = None
        self.keep_flags.append(bool(keep_camera))
        if keep_camera:
            return False
        if _part_has_fittable_solid(part):
            return self.fit_scene()
        self._camera.frame_empty_document()
        return False

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        self._assembly = assembly
        self._part = None
        self.keep_flags.append(bool(keep_camera))
        if keep_camera:
            return False
        if self.scene_bounds() is not None:
            return self.fit_scene()
        self._camera.frame_empty_document()
        return False

    def scene_bounds(self):
        if self.bounds_override:
            return self._override_bounds
        if self._assembly is not None:
            return _union_instance_bboxes(self._assembly)
        part = self._part
        if part is None or not _part_has_fittable_solid(part):
            return None
        return part.bbox_si()

    def fit_scene(self):
        self.fit_calls += 1
        bounds = self.scene_bounds()
        if bounds is None:
            return False
        lo, hi = bounds
        self._camera.fit(lo, hi, margin=2.2, min_span=0.005)
        return True


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    settings_file = tmp_path / 'kenforma.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    with without_gl():
        w = KenformaMainWindow()
    gl = _FitGL()
    w._viewport._gl_widget = gl
    w._viewport._get_or_create_gl = lambda: gl
    w._run_timer.stop()
    recovery = getattr(w, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()
    yield w
    closing(w, destroy=True)


def _gl(window):
    return window._viewport._gl_widget


def _new(window):
    window._dirty = False
    window.new_document()
    window._run_timer.stop()
    recovery = getattr(window, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()


def _sit_xy(window):
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    placed = window._viewport.sketch_plane
    assert placed is not None
    return placed


def _run_solid(window):
    window._editor.setText(_OFFSET_SOLID)
    window._run_timer.stop()
    window._run()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success and result.part is not None
    return result.part


def _aabb_projects_inside(gl, lo, hi) -> bool:
    """True when the solid is on screen: centre inside, AABB intersects.

    ``fit_scene`` (margin 2.2, 45° fov) can leave an iso AABB's corners
    a few pixels past the widget. The empty-document snapshot leaves
    this offset pad entirely off-screen. GPU reviews the camera math.
    """
    cam = gl._camera
    width = float(gl.width())
    height = float(gl.height())
    centre = (
        0.5 * (lo[0] + hi[0]),
        0.5 * (lo[1] + hi[1]),
        0.5 * (lo[2] + hi[2]),
    )
    mid = project_point(
        centre, cam.position(), cam.target, float(cam.fov), width, height)
    if mid is None:
        return False
    if not (0.0 <= mid[0] <= width and 0.0 <= mid[1] <= height):
        return False
    box = project_aabb(
        lo, hi, cam.position(), cam.target, float(cam.fov), width, height)
    if box is None:
        return False
    x0, y0, x1, y1 = box
    return x1 >= 0.0 and x0 <= width and y1 >= 0.0 and y0 <= height


def _bbox_projects_inside(gl, part) -> bool:
    return _aabb_projects_inside(gl, *part.bbox_si())


def _aabb_fully_framed(gl, lo, hi, *, slop=1.5) -> bool:
    """True when the AABB projects inside the widget, not merely overlaps.

    ``fit_scene`` (span × 2.2) at 692×818 spills hundreds of pixels
    L/R. One Qt pixel of slop covers ``project_point``'s
    ``height - 1`` flip.
    """
    cam = gl._camera
    width = float(gl.width())
    height = float(gl.height())
    box = project_aabb(
        lo, hi, cam.position(), cam.target, float(cam.fov), width, height,
        up=cam.derived_up())
    if box is None:
        return False
    x0, y0, x1, y1 = box
    return (x0 >= -slop and x1 <= width + slop
            and y0 >= -slop and y1 <= height + slop)


def _bbox_fully_framed(gl, part) -> bool:
    return _aabb_fully_framed(gl, *part.bbox_si())


def _assembly_fully_framed(gl, assembly) -> bool:
    bounds = _union_instance_bboxes(assembly)
    assert bounds is not None
    return _aabb_fully_framed(gl, *bounds)


def _assembly_projects_inside(gl, assembly) -> bool:
    bounds = _union_instance_bboxes(assembly)
    assert bounds is not None
    return _aabb_projects_inside(gl, *bounds)


def _sit_component_plane(window):
    """Sit XY the way Insert new part… does on an assembly datum.

    ``_sketch_on_standard`` refuses assemblies (NOT_A_PART). This is
    the ``_place_new_part_sketch`` plane path.
    """
    from kenforma.ui.sketch_on_plane import SketchOnPlane, place_on_standard

    placed = place_on_standard('xy')
    assert not hasattr(placed, 'message')
    sitting = SketchOnPlane(
        identifier=placed.identifier,
        frame=placed.frame,
        kind=placed.kind,
        instance_name='plate',
        context_slot='sketch_plane',
    )
    mode = getattr(window, '_sketch_on_plane', None)
    if mode is not None:
        mode.accept(sitting)
    window._apply_sketch_plane(sitting)
    window._finish_sketch_entry_camera()
    assert window._viewport.sketch_plane is not None
    return window._viewport.sketch_plane


def _run_assembly(window, tmp_path):
    folder = tmp_path / 'pad_stack'
    folder.mkdir(exist_ok=True)
    (folder / 'plate.kenforma').write_text(_OFFSET_SOLID, encoding='utf-8')
    asm = folder / 'stack.kenforma'
    asm.write_text(_ASSEMBLY_WITH_PLATE, encoding='utf-8')
    window._file_path = asm
    window._editor.setText(_ASSEMBLY_WITH_PLATE)
    window._run_timer.stop()
    window._run_now()
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    assert result.assembly is not None
    assert result.assembly.n_instances == 1
    return result.assembly


def test_exit_after_solid_while_sitting_keeps_orientation_and_fits(window):
    """#3189: New → sit XY → solid Run → Exit refits the new solid."""
    _new(window)
    entry = read_pose(_gl(window)._camera)
    assert entry is not None
    placed = _sit_xy(window)
    assert looks_along_plus_normal(
        _gl(window)._camera, placed.frame, atol=1e-6)
    assert window._viewport.document_camera_fitted is False
    assert window._sketch_entry_session.fitted_at_entry is False

    part = _run_solid(window)
    assert window._viewport.sketch_plane is not None
    assert window._viewport.document_camera_fitted is True
    assert _gl(window).keep_flags[-1] is True
    assert looks_along_plus_normal(
        _gl(window)._camera, window._viewport.sketch_plane.frame, atol=1e-6)

    saved = read_pose(_gl(window)._camera)
    assert write_pose(_gl(window)._camera, entry)
    assert _bbox_projects_inside(_gl(window), part) is False
    assert write_pose(_gl(window)._camera, saved)

    fits_before = _gl(window).fit_calls
    window._exit_sketch()
    assert window._viewport.sketch_plane is None
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == pytest.approx(entry.azimuth)
    assert after.elevation == pytest.approx(entry.elevation)
    assert _gl(window).fit_calls == fits_before + 1
    assert _bbox_projects_inside(_gl(window), part) is True
    home = window._viewport.home_pose
    assert home is not None
    assert home.azimuth == pytest.approx(after.azimuth)
    assert home.elevation == pytest.approx(after.elevation)
    assert home.distance == pytest.approx(after.distance)

    window._run()
    kept = read_pose(_gl(window)._camera)
    assert _gl(window).keep_flags[-1] is True
    assert kept is not None
    assert kept.azimuth == after.azimuth
    assert kept.elevation == after.elevation
    assert kept.distance == after.distance
    assert tuple(kept.target) == tuple(after.target)


def test_exit_on_already_fitted_document_keeps_exact_pose(window):
    """#3189: sit on a fitted document — Exit restores the snapshot exactly."""
    _new(window)
    part = _run_solid(window)
    assert window._viewport.sketch_plane is None
    assert window._viewport.document_camera_fitted is True
    assert _bbox_projects_inside(_gl(window), part) is True
    entry = read_pose(_gl(window)._camera)
    assert entry is not None

    placed = _sit_xy(window)
    assert looks_along_plus_normal(
        _gl(window)._camera, placed.frame, atol=1e-6)
    assert window._sketch_entry_session.fitted_at_entry is True
    fits_before = _gl(window).fit_calls

    window._exit_sketch()
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == entry.azimuth
    assert after.elevation == entry.elevation
    assert after.distance == entry.distance
    assert tuple(after.target) == tuple(entry.target)
    assert _gl(window).fit_calls == fits_before
    assert _bbox_projects_inside(_gl(window), part) is True


def test_exit_after_assembly_component_while_sitting_refits(window, tmp_path):
    """#3196 / #3188 N6: sit → new component solid → Exit refits."""
    _new(window)
    entry = read_pose(_gl(window)._camera)
    assert entry is not None
    placed = _sit_xy(window)
    assert looks_along_plus_normal(
        _gl(window)._camera, placed.frame, atol=1e-6)
    assert window._viewport.document_camera_fitted is False
    assert window._sketch_entry_session.fitted_at_entry is False

    assembly = _run_assembly(window, tmp_path)
    assert window._viewport.sketch_plane is not None
    assert window._viewport.document_camera_fitted is True
    assert _gl(window).keep_flags[-1] is True
    assert looks_along_plus_normal(
        _gl(window)._camera, window._viewport.sketch_plane.frame, atol=1e-6)

    saved = read_pose(_gl(window)._camera)
    assert write_pose(_gl(window)._camera, entry)
    assert _assembly_projects_inside(_gl(window), assembly) is False
    assert write_pose(_gl(window)._camera, saved)

    fits_before = _gl(window).fit_calls
    window._exit_sketch()
    assert window._viewport.sketch_plane is None
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == pytest.approx(entry.azimuth)
    assert after.elevation == pytest.approx(entry.elevation)
    assert _gl(window).fit_calls == fits_before + 1
    assert _assembly_projects_inside(_gl(window), assembly) is True
    home = window._viewport.home_pose
    assert home is not None
    assert home.azimuth == pytest.approx(after.azimuth)
    assert home.elevation == pytest.approx(after.elevation)
    assert home.distance == pytest.approx(after.distance)

    window._run_now()
    kept = read_pose(_gl(window)._camera)
    assert _gl(window).keep_flags[-1] is True
    assert kept is not None
    assert kept.azimuth == after.azimuth
    assert kept.elevation == after.elevation
    assert kept.distance == after.distance
    assert tuple(kept.target) == tuple(after.target)


def test_exit_on_already_fitted_assembly_keeps_exact_pose(window, tmp_path):
    """#3196: sit on a fitted assembly component plane — Exit is exact."""
    _new(window)
    assembly = _run_assembly(window, tmp_path)
    assert window._viewport.sketch_plane is None
    assert window._viewport.document_camera_fitted is True
    assert _assembly_projects_inside(_gl(window), assembly) is True
    entry = read_pose(_gl(window)._camera)
    assert entry is not None

    placed = _sit_component_plane(window)
    assert looks_along_plus_normal(
        _gl(window)._camera, placed.frame, atol=1e-6)
    assert window._sketch_entry_session.fitted_at_entry is True
    fits_before = _gl(window).fit_calls

    window._exit_sketch()
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == entry.azimuth
    assert after.elevation == entry.elevation
    assert after.distance == entry.distance
    assert tuple(after.target) == tuple(entry.target)
    assert _gl(window).fit_calls == fits_before
    assert _assembly_projects_inside(_gl(window), assembly) is True


def test_exit_skips_assembly_refit_when_scene_bounds_invalid(window, tmp_path):
    """#3196: invalid assembly scene_bounds stay restore-only."""
    _new(window)
    entry = read_pose(_gl(window)._camera)
    assert entry is not None
    _sit_xy(window)
    _run_assembly(window, tmp_path)
    assert window._viewport.document_camera_fitted is True
    _gl(window).bounds_override = True
    _gl(window)._override_bounds = None
    fits_before = _gl(window).fit_calls

    window._exit_sketch()
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == entry.azimuth
    assert after.elevation == entry.elevation
    assert after.distance == entry.distance
    assert tuple(after.target) == tuple(entry.target)
    assert _gl(window).fit_calls == fits_before


def test_exit_refits_when_auto_normal_to_off_and_unmoved(window):
    """#3196 / GPU N1: Auto off, unmoved eye — Exit still refits."""
    window._toggle_auto_normal_to(False)
    _new(window)
    entry = read_pose(_gl(window)._camera)
    assert entry is not None
    _sit_xy(window)
    assert window._sketch_entry_session.moved_camera is False
    assert window._sketch_entry_session.fitted_at_entry is False
    live = read_pose(_gl(window)._camera)
    assert live is not None
    assert live.azimuth == pytest.approx(entry.azimuth)
    assert live.elevation == pytest.approx(entry.elevation)

    part = _run_solid(window)
    assert window._viewport.document_camera_fitted is True
    saved = read_pose(_gl(window)._camera)
    assert write_pose(_gl(window)._camera, entry)
    assert _bbox_projects_inside(_gl(window), part) is False
    assert write_pose(_gl(window)._camera, saved)

    fits_before = _gl(window).fit_calls
    window._exit_sketch()
    after = read_pose(_gl(window)._camera)
    assert after is not None
    assert after.azimuth == pytest.approx(entry.azimuth)
    assert after.elevation == pytest.approx(entry.elevation)
    assert _gl(window).fit_calls == fits_before + 1
    assert _bbox_projects_inside(_gl(window), part) is True
    home = window._viewport.home_pose
    assert home is not None
    assert home.distance == pytest.approx(after.distance)


def test_exit_refit_frames_narrow_viewport_aspect(window):
    """#3284: 692×818 with the editor open — Exit frames L/R and T/B.

    On main ``65df6d99`` the span×2.2 fit centres the pad but the
    AABB spills past both sides. Fails there; the post-editor
    widget size must back the camera off.
    """
    gl = _FitGL()
    gl.setFixedSize(_NARROW_W, _NARROW_H)
    window._viewport._gl_widget = gl
    window._viewport._get_or_create_gl = lambda: gl
    _new(window)
    entry = read_pose(gl._camera)
    assert entry is not None
    _sit_xy(window)
    part = _run_solid(window)
    lo, hi = part.bbox_si()
    saved = read_pose(gl._camera)
    assert write_pose(gl._camera, entry)
    gl._camera.fit(lo, hi, margin=2.2, min_span=0.005)
    assert _bbox_fully_framed(gl, part) is False
    assert write_pose(gl._camera, saved)

    fits_before = gl.fit_calls
    window._exit_sketch()
    after = read_pose(gl._camera)
    assert after is not None
    assert after.azimuth == pytest.approx(entry.azimuth)
    assert after.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == fits_before + 1
    assert after.distance > 0.04 * 2.2
    assert _bbox_fully_framed(gl, part) is True
    home = window._viewport.home_pose
    assert home is not None
    assert home.distance == pytest.approx(after.distance)


def test_exit_refit_frames_narrow_assembly_viewport(window, tmp_path):
    """#3284: the same tall-widget frame on an assembly Exit."""
    gl = _FitGL()
    gl.setFixedSize(_NARROW_W, _NARROW_H)
    window._viewport._gl_widget = gl
    window._viewport._get_or_create_gl = lambda: gl
    _new(window)
    entry = read_pose(gl._camera)
    assert entry is not None
    _sit_xy(window)
    assembly = _run_assembly(window, tmp_path)
    bounds = _union_instance_bboxes(assembly)
    assert bounds is not None
    saved = read_pose(gl._camera)
    assert write_pose(gl._camera, entry)
    gl._camera.fit(*bounds, margin=2.2, min_span=0.005)
    assert _assembly_fully_framed(gl, assembly) is False
    assert write_pose(gl._camera, saved)

    fits_before = gl.fit_calls
    window._exit_sketch()
    after = read_pose(gl._camera)
    assert after is not None
    assert after.azimuth == pytest.approx(entry.azimuth)
    assert after.elevation == pytest.approx(entry.elevation)
    assert gl.fit_calls == fits_before + 1
    assert _assembly_fully_framed(gl, assembly) is True
    home = window._viewport.home_pose
    assert home is not None
    assert home.distance == pytest.approx(after.distance)

