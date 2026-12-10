"""Tests for Two-Layer TNP drawing-edge/face projection binder v2."""

from __future__ import annotations

import json

from kenforma.drawing.binding.tnp_binding_v2 import (
    ProjectedEntity2D,
    TNPDrawingBinderV2,
    make_deterministic_entity_id,
)
from kenforma.geometry.tnp_unified_graph import FaceGeomSignature, UnifiedTNPGraph


def test_tnp_drawing_binder_rebinds_via_history_and_proximity() -> None:
    g = UnifiedTNPGraph()
    g.register_face("Pad", "top", signature=FaceGeomSignature(1000.0, (20.0, 20.0, 10.0), (0.0, 0.0, 1.0)))
    g.register_face("Pad", "side_0", signature=FaceGeomSignature(400.0, (40.0, 20.0, 5.0), (1.0, 0.0, 0.0)))

    e_top = ProjectedEntity2D(
        make_deterministic_entity_id("Front", "Pad.top", "edge", 0),
        "Front",
        "Pad.top",
        "edge",
        (0.0, 10.0),
        (40.0, 10.0),
    )
    e_side = ProjectedEntity2D(
        make_deterministic_entity_id("Front", "Pad.side_0", "edge", 0),
        "Front",
        "Pad.side_0",
        "edge",
        (40.0, 0.0),
        (40.0, 10.0),
    )

    binder = TNPDrawingBinderV2("DRW-S114")
    binder.register_projected_entities([e_top, e_side])
    binder.bind_dimension("DIM_TOP", "Front", [e_top.entity_id], 40.0)
    binder.bind_dimension("DIM_SIDE", "Front", [e_side.entity_id], 10.0)

    # Rebuild: Pocket splits Pad.top via Layer-1 history; Pad.side_0 replaced by rebuilt face
    g.record_history_step(
        "Pocket",
        modified_map={"Pad.top": [("top_L", None), ("top_R", None)]},
        generated_list=[("rebuilt_side", None)],
        deleted_ids=["Pad.side_0"],
    )

    new_entities = [
        ProjectedEntity2D(
            make_deterministic_entity_id("Front", "Pocket.top_L", "edge", 0),
            "Front",
            "Pocket.top_L",
            "edge",
            (0.0, 10.0),
            (18.0, 10.0),
        ),
        ProjectedEntity2D(
            make_deterministic_entity_id("Front", "Pocket.rebuilt_side", "edge", 0),
            "Front",
            "Pocket.rebuilt_side",
            "edge",
            (40.2, 0.0),
            (40.2, 10.0),
        ),
    ]

    rep = binder.rebind_after_rebuild(g, new_entities)
    assert rep.all_attached is True
    assert rep.rebound_history == 1
    assert rep.rebound_proximity == 1
    assert rep.dangling == 0
    assert len(rep.manifest_sha256) == 64
    assert '"all_attached": true' in json.dumps(rep.to_dict())
