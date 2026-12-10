"""Regression tests for STEP import issues #4803, #4804, and #4810.

- #4804: Imported STEP planar face frame point uses face centroid (not gp_Pln.Location()).
- #4803: Face aliases on imported STEP faces store a geometric signature and re-bind
  or emit FaceAliasMismatchWarning when STEP regeneration shifts sort-order IDs.
- #4810: Progress reporting (progress_callback), fast_import path, and content-hash
  compound caching for large multi-solid vendor STEP imports.
"""

from __future__ import annotations

import re
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.face import FaceStatus, NamedFace
from kenforma.geometry.registry import (
    FaceAliasMismatchWarning,
    FaceGeometricSignature,
    FaceRegistry,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


# ---------------------------------------------------------------------------
# Plain-tier (zero-OCC) tests
# ---------------------------------------------------------------------------


def test_zero_occ_qt_opengl_import_probe():
    """Importing registry, step_import, and part must pull zero OCC/PyQt6/OpenGL."""
    code = (
        'import sys, kenforma.geometry.registry, kenforma.geometry.step_import, kenforma.part; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_face_geometric_signature_matching_and_rebind_plain():
    """FaceRegistry re-binds aliases on renumber and warns on unresolved mismatch (#4803)."""
    sig_flange = FaceGeometricSignature(
        kind='plane', area_mm2=1200.0, centroid_mm=(20.0, 15.0, 20.0), normal=(0.0, 0.0, 1.0),
    )
    sig_other = FaceGeometricSignature(
        kind='plane', area_mm2=6400.0, centroid_mm=(140.0, 40.0, 10.0), normal=(0.0, 0.0, 1.0),
    )
    assert FaceGeometricSignature.from_dict(sig_flange.to_dict()) == sig_flange
    assert sig_flange.matches(sig_flange) is True
    assert sig_flange.matches(sig_other) is False
    # Opposite plane normal must not match
    sig_flipped = FaceGeometricSignature(
        kind='plane', area_mm2=1200.0, centroid_mm=(20.0, 15.0, 20.0), normal=(0.0, 0.0, -1.0),
    )
    assert sig_flange.matches(sig_flipped) is False

    reg = FaceRegistry()
    reg.add(NamedFace('Import1.plane_0', FaceStatus.ACTIVE, created_by='Import1'))
    reg.add(NamedFace('Import1.plane_3', FaceStatus.ACTIVE, created_by='Import1'))
    reg.set_alias('Import1.plane_0', 'flange', signature=sig_flange)
    assert reg.alias_signature('flange') == sig_flange

    # Simulate STEP renumbering: plane_0 is now the big face, plane_3 is the original flange
    rebound = reg.rebind_aliases({
        'Import1.plane_0': sig_other,
        'Import1.plane_3': sig_flange,
    })
    assert rebound == {'flange': 'Import1.plane_3'}
    assert reg.by_alias('flange').identifier == 'Import1.plane_3'

    # Unmatched signature emits FaceAliasMismatchWarning
    with pytest.warns(FaceAliasMismatchWarning, match="flange"):
        reg.rebind_aliases({
            'Import1.plane_0': sig_other,
            'Import1.plane_3': sig_other,
        })


# ---------------------------------------------------------------------------
# OCC integration tests
# ---------------------------------------------------------------------------


def _write_occ_step(shape, path) -> None:
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    writer.Transfer(shape, STEPControl_AsIs)
    assert int(writer.Write(str(path))) == int(IFSelect_RetDone)


def _new_part(name: str = 'step_test') -> Part:
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


@pytest.mark.occ
def test_4804_imported_plane_frame_uses_face_centroid_not_far_plane_origin(tmp_path):
    """Imported STEP plane whose gp_Pln.Location() is at (1500, 45, 20) reports centroid (20, 15, 20) (#4804)."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.step_import import clear_import_face_cache

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(40.0, 30.0, 20.0)).Shape()
    step_path = tmp_path / 'offset_plane_origin.step'
    _write_occ_step(box, step_path)

    # Shift the STEP AXIS2_PLACEMENT_3D origin of the z=20 PLANE far outside the 40x30x20 box
    text = step_path.read_text(encoding='utf-8')
    # Find PLANE(..., #axis_id) -> AXIS2_PLACEMENT_3D(..., #pt_id, #dir_id, ...) -> CARTESIAN_POINT at Z=20
    patched = False
    for m in re.finditer(r'PLANE\([^#]*#(\d+)\)', text):
        ax_id = m.group(1)
        ax_m = re.search(rf'#{ax_id}\s*=\s*AXIS2_PLACEMENT_3D\([^#]*#(\d+)', text)
        if not ax_m:
            continue
        pt_id = ax_m.group(1)
        pt_m = re.search(
            rf'(#{pt_id}\s*=\s*CARTESIAN_POINT\([^,]*,\s*\()([^)]+)(\)\s*\)\s*;)',
            text,
        )
        if not pt_m:
            continue
        coords = [float(v.strip()) for v in pt_m.group(2).split(',')]
        if abs(coords[2] - 20.0) < 1e-6:
            # Same z=20 plane, but plane origin far away at (1500, 45, 20) mm!
            replacement = f'{pt_m.group(1)}1500.,45.,20.{pt_m.group(3)}'
            text = text[:pt_m.start()] + replacement + text[pt_m.end():]
            patched = True
            break
    assert patched, 'Could not locate z=20 PLANE origin in exported STEP'
    step_path.write_text(text, encoding='utf-8')
    clear_import_face_cache()

    part = _new_part('offset_plane')
    part.import_step(step_path, name='Imp')
    top_frames = []
    for f in part.named_faces():
        fr = named_face_frame(part, f.identifier)
        if fr is not None and fr.kind == 'plane' and fr.normal[2] > 0.99:
            top_frames.append(fr)
    assert len(top_frames) == 1
    pt_mm = tuple(v * 1000.0 for v in top_frames[0].point)
    # Must be the face centroid (20, 15, 20) mm — NOT (1500, 45, 20) mm!
    assert pt_mm == pytest.approx((20.0, 15.0, 20.0), abs=1e-2)


@pytest.mark.occ
def test_4803_imported_step_alias_auto_signature_and_rebind_on_renumber(tmp_path):
    """rename_face records geometric signature and re-binds cleanly after STEP renumbering (#4803)."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt
    from kenforma.geometry.face_frame import named_face_frame
    from kenforma.geometry.step_import import clear_import_face_cache

    box1 = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(40.0, 30.0, 20.0)).Shape()
    step_v1 = tmp_path / 'part_v1.step'
    _write_occ_step(box1, step_v1)

    clear_import_face_cache()
    p1 = _new_part('v1')
    p1.import_step(step_v1, name='Imp')
    top_id_v1 = next(
        f.identifier for f in p1.named_faces()
        if (fr := named_face_frame(p1, f.identifier)) is not None
        and fr.kind == 'plane' and fr.normal[2] > 0.99
    )
    p1.rename_face(top_id_v1, 'flange')
    saved_sig = p1._face_registry.alias_signature('flange')
    assert saved_sig is not None
    assert saved_sig.kind == 'plane'
    assert saved_sig.area_mm2 == pytest.approx(1200.0, rel=1e-3)
    assert saved_sig.centroid_mm == pytest.approx((20.0, 15.0, 20.0), abs=1e-2)

    # Regenerate STEP v2 with a larger second box so sort-order plane_N indices shift!
    box2 = BRepPrimAPI_MakeBox(gp_Pnt(100.0, 0.0, 0.0), gp_Pnt(180.0, 80.0, 10.0)).Shape()
    comp = TopoDS_Compound()
    b = BRep_Builder()
    b.MakeCompound(comp)
    b.Add(comp, box1)
    b.Add(comp, box2)
    step_v2 = tmp_path / 'part_v2.step'
    _write_occ_step(comp, step_v2)

    clear_import_face_cache()
    p2 = _new_part('v2')
    p2.import_step(step_v2, name='Imp')
    # Replay the old sort-order ID with the saved signature -> must re-bind to the true flange!
    p2.rename_face(top_id_v1, 'flange', signature=saved_sig)
    flange_frame = named_face_frame(p2, 'flange')
    assert flange_frame is not None
    assert tuple(v * 1000.0 for v in flange_frame.point) == pytest.approx((20.0, 15.0, 20.0), abs=1e-2)

    # Missing signature target emits FaceAliasMismatchWarning
    bogus_sig = FaceGeometricSignature(
        kind='plane', area_mm2=99999.0, centroid_mm=(-500.0, -500.0, -500.0), normal=(0.0, 0.0, 1.0),
    )
    with pytest.warns(FaceAliasMismatchWarning, match='missing_face'):
        p2.rename_face(top_id_v1, 'missing_face', signature=bogus_sig)


@pytest.mark.occ
def test_4810_large_step_fast_import_and_progress_callback(tmp_path):
    """Multi-solid STEP import emits progress stages and supports fast_import + caching (#4810)."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Pnt
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.geometry.step_import import clear_import_face_cache

    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for idx in range(20):
        x0 = float(idx * 15)
        builder.Add(comp, BRepPrimAPI_MakeBox(gp_Pnt(x0, 0.0, 0.0), gp_Pnt(x0 + 10.0, 10.0, 10.0)).Shape())

    step_path = tmp_path / 'vendor_20_solids.step'
    _write_occ_step(comp, step_path)
    clear_import_face_cache()

    events: list[tuple[str, int, int]] = []
    part = _new_part('vendor_fast')
    node = part.import_step(step_path, name='VendorAsm', fast_import=True, progress_callback=lambda s, c, t: events.append((s, c, t)))

    stages = [e[0] for e in events]
    assert 'read_file' in stages
    assert 'transfer_root' in stages
    assert stages[-1] == 'done'
    assert node.params.get('fast_import') is True
    # Fast import skips exhaustive per-face classification across thousands of faces
    assert len(part.named_faces()) == 0

    # FeatureEvaluator still builds the complete multi-solid compound cleanly
    ev = FeatureEvaluator(part)
    solid, _warnings = ev.evaluate()
    assert solid is not None and not solid.IsNull()
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    assert float(props.Mass()) == pytest.approx(20.0 * 1000.0, rel=1e-4)
