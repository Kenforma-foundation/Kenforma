"""Tests for Unified Two-Layer TNP Graph (BRepTools_History + geometric-signature fallback)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.tnp_unified_graph import (
    FaceGeomSignature,
    UnifiedTNPGraph,
    extract_occ_face_signature,
)


def test_tnp_two_layer_lineage_and_drawing_binding_resolution() -> None:
    g = UnifiedTNPGraph()
    top_sig = FaceGeomSignature(1600.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0), "plane")
    side_sig = FaceGeomSignature(400.0, (40.0, 20.0, 5.0), (1.0, 0.0, 0.0), "plane")
    g.register_face("Pad", "top", signature=top_sig)
    g.register_face("Pad", "side_0", signature=side_sig)

    g.bind_drawing_ref("Pad.top", "DRW-1", "DIM_HEIGHT")
    g.bind_drawing_ref("Pad.side_0", "DRW-1", "DIM_WIDTH")

    # Pocket splits Pad.top into 2 faces via Layer-1 history; Pad.side_0 is deleted and rebuilt
    g.record_history_step(
        "Pocket",
        modified_map={
            "Pad.top": [
                ("top_left", FaceGeomSignature(700.0, (10.0, 20.0, 10.0), (0.0, 0.0, 1.0), "plane")),
                ("top_right", FaceGeomSignature(700.0, (30.0, 20.0, 10.0), (0.0, 0.0, 1.0), "plane")),
            ]
        },
        generated_list=[
            ("rebuilt_side", FaceGeomSignature(402.0, (40.1, 20.0, 5.0), (1.0, 0.0, 0.0), "plane")),
        ],
        deleted_ids=["Pad.side_0"],
    )

    resolved = {r.annotation_id: r for r in g.resolve_drawing_bindings("DRW-1")}
    assert resolved["DIM_HEIGHT"].resolution_layer == "history_descendant"
    assert set(resolved["DIM_HEIGHT"].active_face_ids) == {"Pocket.top_left", "Pocket.top_right"}
    assert resolved["DIM_WIDTH"].resolution_layer == "signature_fallback"
    assert resolved["DIM_WIDTH"].active_face_ids == ("Pocket.rebuilt_side",)
    assert '"active_count": 3' in json.dumps(g.to_dict())

    code = (
        "import sys; import kenforma.geometry.tnp_unified_graph as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'UnifiedTNPGraph')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_extract_occ_face_signature_on_box() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(20.0, 30.0, 10.0).Shape()
    exp = TopExp_Explorer(box, TopAbs_FACE)
    sigs = []
    while exp.More():
        sigs.append(extract_occ_face_signature(topods.Face(exp.Current())))
        exp.Next()
    assert len(sigs) == 6
    assert all(s.surface_type == "plane" and s.area_mm2 > 0.0 for s in sigs)
