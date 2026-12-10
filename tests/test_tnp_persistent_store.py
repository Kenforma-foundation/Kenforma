"""Tests for kenforma.geometry.tnp_persistent_store."""

from __future__ import annotations

import json
import pytest

from kenforma.geometry.tnp_persistent_store import (
    TnpEdgeRecord,
    TnpFaceRecord,
    TnpVertexRecord,
    build_tnp_store,
    diff_tnp_stores,
    dumps_tnp_store,
    loads_tnp_store,
)


def test_tnp_store_roundtrip_tamper_check_and_diff() -> None:
    doc1 = build_tnp_store(
        "Bracket",
        revision="A",
        faces=[TnpFaceRecord("Pad.top", "Pad"), TnpFaceRecord("Pad.bottom", "Pad")],
        edges=[TnpEdgeRecord("E1", "Pad.top", "Pad.side_0", length_mm=40.0)],
        vertices=[TnpVertexRecord("V1", ("Pad.top", "Pad.side_0", "Pad.side_1"))],
    )
    restored = loads_tnp_store(dumps_tnp_store(doc1), verify_hash=True)
    assert restored == doc1
    assert restored.migrated_from is None

    tampered = json.loads(dumps_tnp_store(doc1))
    tampered["revision"] = "Z"
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        loads_tnp_store(json.dumps(tampered), verify_hash=True)

    doc2 = build_tnp_store(
        "Bracket",
        revision="B",
        faces=[TnpFaceRecord("Pad.top", "Pad"), TnpFaceRecord("Fillet.blend_0", "Fillet")],
        edges=[TnpEdgeRecord("E1", "Pad.top", "Pad.side_0", length_mm=40.0)],
    )
    delta = diff_tnp_stores(doc1, doc2)
    assert delta["identical"] is False
    assert delta["added_faces"] == ["Fillet.blend_0"]
    assert delta["removed_faces"] == ["Pad.bottom"]


def test_tnp_store_migrates_v1_schema_cleanly() -> None:
    v1_json = json.dumps(
        {
            "schema_version": "1.0",
            "part_name": "LegacyFlange",
            "faces": ["Base.top", "Base.bottom"],
        }
    )
    migrated = loads_tnp_store(v1_json)
    assert migrated.schema_version == "2.0"
    assert migrated.migrated_from == "1.0"
    assert [f.face_id for f in migrated.faces] == ["Base.bottom", "Base.top"]
    assert len(migrated.sha256) == 64
