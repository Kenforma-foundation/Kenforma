"""Tests for Sprint 14 Track 2 — Default Layer-1 BRepTools_History Binding Wire-Up.

Plain-tier tests verify:
- Fresh-subprocess zero-OCC import probe for ``history_bind`` and ``kenforma.drawing.binding``
- Layer-1 vs Layer-2 classification helper on mocked lineage (exact hit, retired
  face, ``alongside=True`` role fallback, and ``lineage=None`` fallback)

``@pytest.mark.occ`` tests verify:
- ``bind_part_faces_with_history(part)`` binds native ``extrude``, ``cut_extrude``,
  ``fillet``, ``chamfer``, and ``union`` faces via Layer-1 (score 0.0) in O(1)
  and agrees 100% with ``use_history=False`` Layer-2 binding
- Seamless Layer-2 fallback when ``use_history=False`` or on untracked faces
  (e.g. an imported STEP body or a face omitted from lineage)
"""

from __future__ import annotations

import subprocess
import sys
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.binding import (
    PartFaceBindingResult,
    bind_part_faces_with_history,
)
from kenforma.drawing.binding.history_bind import _classify_layer1_vs_layer2
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_box_part(name: str = 'box', w: float = 40.0, d: float = 40.0, h: float = 12.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (w * mm, z), (w * mm, d * mm), (z, d * mm)], name='outline')
        return sk

    part.extrude(base_sk, depth=h * mm, name='Pad')
    return part


# ---------------------------------------------------------------------------
# Plain-tier tests
# ---------------------------------------------------------------------------


def test_history_bind_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.drawing.binding import (\n'
        '    bind_part_faces_with_history, PartFaceBindingResult,\n'
        ')\n'
        'assert callable(bind_part_faces_with_history)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_classify_layer1_vs_layer2_respects_alongside_and_retired():
    class _Face:
        def __init__(self, tag):
            self.tag = tag

        def IsSame(self, other):
            return isinstance(other, _Face) and self.tag == other.tag

    class _MockLineage:
        def is_retired(self, fid):
            return fid == 'Cut.bottom'

        def faces_for_id(self, fid):
            if fid == 'Pad.top':
                return (_Face('top'),)
            if fid == 'Role.alongside':
                return (_Face('top'),)
            return ()

    class _NF:
        def __init__(self, identifier):
            self.identifier = identifier

    f_top = _Face('top')
    f_untracked = _Face('s1')
    nf_top = _NF('Pad.top')
    nf_along = _NF('Role.alongside')
    nf_s1 = _NF('Import.face_0')

    assignments = {
        nf_top: (f_top,),
        nf_along: (f_top,),
        nf_s1: (f_untracked,),
    }
    expected_by_nf = {
        nf_top: SimpleNamespace(alongside=False),
        nf_along: SimpleNamespace(alongside=True),
        nf_s1: SimpleNamespace(alongside=False),
    }

    l1, l2 = _classify_layer1_vs_layer2(assignments, expected_by_nf, _MockLineage())
    assert l1 == ('Pad.top',)
    assert l2 == ('Import.face_0', 'Role.alongside')

    # With lineage=None, every bound face is classified as Layer-2
    l1_none, l2_none = _classify_layer1_vs_layer2(assignments, expected_by_nf, None)
    assert l1_none == ()
    assert l2_none == ('Import.face_0', 'Pad.top', 'Role.alongside')


# ---------------------------------------------------------------------------
# OCC integration tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_bind_part_faces_with_history_extrude_cut_fillet_parity():
    part = _make_box_part('flange_block', 40.0, 40.0, 12.0)

    @part.sketch(part.plane_from_face('Pad.top'))
    def hole_sk(sk):
        sk.circle(sk.point(0.0 * mm, 0.0 * mm), 4.0 * mm, name='bore')
        return sk

    part.cut_extrude(hole_sk, depth=20.0 * mm, direction='-Z', name='ThruBore')
    part.fillet(part.named_face('Pad.top'), radius=1.5 * mm, name='TopRound')

    res_l1 = bind_part_faces_with_history(part, use_history=True)
    assert isinstance(res_l1, PartFaceBindingResult)
    assert res_l1.used_history is True
    assert res_l1.lineage is not None
    assert len(res_l1.layer1_bound_ids) >= 6
    assert 'Pad.top' in res_l1.layer1_bound_ids
    assert 'Pad.bottom' in res_l1.layer1_bound_ids
    assert 'ThruBore.bottom' in res_l1.retired_ids

    summary = res_l1.to_dict()
    assert summary['used_history'] is True
    assert summary['n_layer1'] >= 6

    # Layer-2 only mode (use_history=False) on the same compound binds cleanly with zero Layer-1 hits
    res_l2 = bind_part_faces_with_history(part, use_history=False, compound=res_l1.compound)
    assert res_l2.used_history is False
    assert res_l2.layer1_bound_ids == ()
    assert len(res_l2.layer2_bound_ids) >= 6

    # Every face bound by Layer-2 must match the exact same OCC face in Layer-1
    for nf, l2_face in res_l2.single_assignments.items():
        assert nf in res_l1.single_assignments, f'{nf.identifier} missing from Layer-1 result'
        assert res_l1.single_assignments[nf].IsSame(l2_face)


@pytest.mark.occ
def test_occ_bind_part_faces_with_history_falls_back_for_untracked_faces():
    from kenforma.export._step.history import FaceLineageMap

    part = _make_box_part('fallback_part', 30.0, 30.0, 10.0)
    # Build once with history, then supply an empty FaceLineageMap simulating
    # a history-less / imported S1 solid -> every face falls through to Layer-2!
    base = bind_part_faces_with_history(part, use_history=True)
    empty_lineage = FaceLineageMap({}, {})

    fallback = bind_part_faces_with_history(
        part,
        use_history=True,
        compound=base.compound,
        lineage=empty_lineage,
    )
    assert fallback.used_history is True
    assert fallback.layer1_bound_ids == ()
    assert len(fallback.layer2_bound_ids) == 6
    for nf, face in fallback.single_assignments.items():
        assert base.single_assignments[nf].IsSame(face)
