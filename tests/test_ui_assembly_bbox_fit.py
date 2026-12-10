"""
tests/test_ui_assembly_bbox_fit.py
==================================
Section planes use the whole assembly's AABB. Fit stays on fit_scene.

Issue #3024 / review 5402921942 / QA2 5973907899: ``_part_bbox``
unions each drawn instance through ``instance_world_transform``
(part pose included) and reads ``_viewport._assembly``, which
File → New and Close clear. Featureless instances are skipped.
Fit with nothing selected still calls ``fit_scene``.

Pins: UI P1/P2/B1-B3 and QA2 A1-A3.

Unmarked so hardware quick's pure-Python tier collects it
(``QT_QPA_PLATFORM=offscreen``). The GL widget is stubbed; this file
does not construct ``KenformaGLViewport``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem, degree, mm
from kenforma.ui.section_plane import bbox_centre, plane_for_key

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QSettings                            # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.new_document import blank_part               # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402


BLOCK = '''\
# Classification: UNCONTROLLED

from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
zero = 0.0 * mm
side = 20.0 * mm
part = Part(
    name='block',
    units=units,
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=side, name='Block')
'''

# 40 × 20 × 8 mm slab. rotate_z(90°) swaps the in-plane extents so a
# translate-only min/max of the unposed box would stay 40 × 20 × 8.
SLAB = '''\
# Classification: UNCONTROLLED

from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
zero = 0.0 * mm
width = 40.0 * mm
height = 20.0 * mm
part = Part(
    name='slab',
    units=units,
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (width, zero), (width, height), (zero, height)],
        name='outline',
    )
    return sk

part.extrude(outline, depth=8.0 * mm, name='Slab')
'''

EMPTY = '''\
# Classification: UNCONTROLLED

from kenforma.units import UnitSystem
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='empty',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
'''

# 20 mm cubes at x = +200 mm and x = +260 mm. Metres.
# Centre is (0.2+0.28)/2 in IEEE.
UNION_LO = (0.2, 0.0, 0.0)
UNION_HI = (0.28, 0.02, 0.02)
UNION_CENTRE = (0.24000000000000002, 0.01, 0.01)

# 40 × 20 × 8 mm slab at the origin, rotate_z(90°): (x, y) → (−y, x).
# hi.x is cos(90°)*0.04, not a clean 0.0. Translate-only min/max of
# the unposed box would be ((0, 0, 0), (0.04, 0.02, 0.008)).
SLAB_ROTATED_LO = (-0.02, 0.0, 0.0)
SLAB_ROTATED_HI = (2.4492935982947064e-18, 0.04, 0.008)

# 20 mm cube at x = +200 mm. A featureless instance at x = +1000 mm
# must not drag the union out to that origin point.
SKIP_LO = (0.2, 0.0, 0.0)
SKIP_HI = (0.22, 0.02, 0.02)

# 20 mm cube with Part.set_pose(+100 mm, 0, 0). Drawn box.
POSED_LO = (0.1, 0.0, 0.0)
POSED_HI = (0.12000000000000001, 0.02, 0.02)
POSED_CENTRE = (0.11000000000000001, 0.01, 0.01)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'settings.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))

    with without_gl():
        host = KenformaMainWindow()
    yield host
    closing(host, destroy=True)


def _write_parts(directory: Path) -> None:
    (directory / 'block.kenforma').write_text(BLOCK, encoding='utf-8')
    (directory / 'empty.kenforma').write_text(EMPTY, encoding='utf-8')


def _off_origin_assembly(directory: Path) -> Assembly:
    _write_parts(directory)
    asm = Assembly(
        name='off_origin',
        units=UnitSystem('mm', 'degree'),
        base_path=directory,
    )
    left = asm.insert('block.kenforma', name='left')
    left.translate(200.0 * mm, 0.0 * mm, 0.0 * mm)
    right = asm.insert('block.kenforma', name='right')
    right.translate(260.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


def _rotated_slab_assembly(directory: Path) -> Assembly:
    (directory / 'slab.kenforma').write_text(SLAB, encoding='utf-8')
    asm = Assembly(
        name='rotated_slab',
        units=UnitSystem('mm', 'degree'),
        base_path=directory,
    )
    rotated = asm.insert('slab.kenforma', name='rotated')
    rotated.rotate_z(90.0 * degree)
    return asm


def _block_and_featureless_assembly(directory: Path) -> Assembly:
    _write_parts(directory)
    asm = Assembly(
        name='block_empty',
        units=UnitSystem('mm', 'degree'),
        base_path=directory,
    )
    block = asm.insert('block.kenforma', name='block')
    block.translate(200.0 * mm, 0.0 * mm, 0.0 * mm)
    empty = asm.insert('empty.kenforma', name='empty')
    empty.translate(1000.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


def _posed_assembly(directory: Path) -> Assembly:
    _write_parts(directory)
    asm = Assembly(
        name='posed_inst',
        units=UnitSystem('mm', 'degree'),
        base_path=directory,
    )
    inst = asm.insert('block.kenforma', name='posed')
    inst.part.set_pose(100.0 * mm, 0.0 * mm, 0.0 * mm)
    return asm


def _posed_part(directory: Path):
    return _posed_assembly(directory).instances[0].part


def _load_block(directory: Path):
    return _off_origin_assembly(directory).instances[0].part


def _show_assembly(window, assembly) -> None:
    window._viewport._assembly = assembly
    window._mate_result = SimpleNamespace(assembly=assembly)


def _install_gl(window):
    """Records fit_scene vs fit_bounds. Fit with no selection uses scene."""

    class _Cam:
        def __init__(self):
            self.target = [0.0, 0.0, 0.0]
            self.distance = 0.35
            self.azimuth = 30.0
            self.elevation = 25.0

    class _GL:
        def __init__(self):
            self._camera = _Cam()
            self.last_bounds = None
            self.scene_fits = 0

        def fit_bounds(self, lo, hi):
            self.last_bounds = (tuple(lo), tuple(hi))
            self._camera.target = [
                (float(lo[0]) + float(hi[0])) / 2.0,
                (float(lo[1]) + float(hi[1])) / 2.0,
                (float(lo[2]) + float(hi[2])) / 2.0,
            ]
            return True

        def fit_scene(self):
            self.scene_fits += 1
            return True

        def update(self):
            pass

    gl = _GL()
    window._viewport._gl_widget = gl
    return gl


class TestAssemblyBbox:

    def test_part_bbox_covers_both_off_origin_instances(
            self, window, tmp_path):
        leftover = blank_part()
        assert leftover.bbox_si() == ((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        window._last_part = leftover
        _show_assembly(window, _off_origin_assembly(tmp_path))
        assert window._part_bbox() == (UNION_LO, UNION_HI)

    def test_new_document_drops_the_stale_assembly_box(
            self, window, tmp_path):
        """B1 / QA2 A1: File → New must not keep the last assembly's box."""
        old = _off_origin_assembly(tmp_path)
        _show_assembly(window, old)
        assert window._part_bbox() == (UNION_LO, UNION_HI)
        window._dirty = False
        window.new_document()
        blank = blank_part().bbox_si()
        got = window._part_bbox()
        assert got is None or got == blank
        assert got != (UNION_LO, UNION_HI)
        gl = _install_gl(window)
        window._selected_feature_name = ''
        window._fit_to_view()
        assert gl.last_bounds != (UNION_LO, UNION_HI)
        assert tuple(gl._camera.target) != UNION_CENTRE
        assert gl.scene_fits == 1

    def test_fit_with_nothing_selected_uses_fit_scene(
            self, window, tmp_path):
        _show_assembly(window, _off_origin_assembly(tmp_path))
        window._selected_feature_name = ''
        gl = _install_gl(window)
        window._fit_to_view()
        assert gl.scene_fits == 1
        assert gl.last_bounds is None

    @pytest.mark.parametrize('key, offset', [
        ('xy', 0.01),
        ('xz', 0.01),
        ('yz', 0.24000000000000002),
    ])
    def test_standard_planes_cut_through_the_bbox_centre(
            self, window, tmp_path, key, offset):
        window._last_part = blank_part()
        _show_assembly(window, _off_origin_assembly(tmp_path))
        box = window._part_bbox()
        assert box == (UNION_LO, UNION_HI)
        assert bbox_centre(box) == UNION_CENTRE
        plane = plane_for_key(key, box)
        assert plane is not None
        assert plane.offset_m == offset

    def test_rotated_non_cube_instance_has_literal_bounds(
            self, window, tmp_path):
        """B2 / QA2 A3: rotate_z(90°) of a 40×20×8 mm slab, not a cube."""
        _show_assembly(window, _rotated_slab_assembly(tmp_path))
        assert window._part_bbox() == (SLAB_ROTATED_LO, SLAB_ROTATED_HI)

    def test_featureless_instance_is_skipped_from_the_union(
            self, window, tmp_path):
        """QA2 A2: a featureless instance must not drag the union."""
        _show_assembly(window, _block_and_featureless_assembly(tmp_path))
        assert window._part_bbox() == (SKIP_LO, SKIP_HI)

    def test_posed_assembly_instance_uses_world_transform(
            self, window, tmp_path):
        """QA2 A2: instance_world_transform includes Part.set_pose."""
        leftover = blank_part()
        window._last_part = leftover
        _show_assembly(window, _posed_assembly(tmp_path))
        assert window._part_bbox() == (POSED_LO, POSED_HI)

    def test_posed_part_section_centre_matches_drawn_placement(
            self, window, tmp_path):
        """B3: Part.set_pose is the drawn placement for section planes."""
        part = _posed_part(tmp_path)
        window._last_part = part
        window._viewport._assembly = None
        window._mate_result = SimpleNamespace(assembly=None)
        box = window._part_bbox()
        assert box == (POSED_LO, POSED_HI)
        assert box == part.bbox_si()
        assert bbox_centre(box) == POSED_CENTRE
        assert plane_for_key('yz', box).offset_m == POSED_CENTRE[0]
        assert plane_for_key('xy', box).offset_m == POSED_CENTRE[2]
        assert plane_for_key('xz', box).offset_m == POSED_CENTRE[1]

    def test_a_single_part_run_is_unchanged(self, window, tmp_path):
        part = _load_block(tmp_path)
        window._last_part = part
        window._mate_result = SimpleNamespace(assembly=None)
        window._viewport._assembly = None
        assert window._part_bbox() == part.bbox_si()

    def test_an_empty_assembly_keeps_todays_fallback(self, window, tmp_path):
        leftover = blank_part()
        window._last_part = leftover
        window._viewport._assembly = SimpleNamespace(instances=())
        window._mate_result = SimpleNamespace(
            assembly=SimpleNamespace(instances=()))
        assert window._part_bbox() == leftover.bbox_si()
        window._last_part = None
        assert window._part_bbox() is None
