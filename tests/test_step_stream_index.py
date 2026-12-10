"""Tests for Streaming STEP AP214/AP242 Entity Indexer."""

from __future__ import annotations

from pathlib import Path
import pytest

from kenforma.export.step_stream_index import index_step_stream


_SAMPLE_STEP = """ISO-10303-21;
HEADER;
FILE_DESCRIPTION(('Kenforma Assembly'),'2;1');
FILE_NAME('asm.step','2026-12-09',('Eng'),('Kenforma'),'','','');
FILE_SCHEMA(('AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF'));
ENDSEC;
DATA;
#10 = PRODUCT('ASM-001','MainActuator','Top Assembly',(#5));
#20 = PRODUCT('PRT-002','Housing','Machined Housing',(#5));
#30 = NEXT_ASSEMBLY_USAGE_OCCURRENCE('NAUO-1','HousingInst','Mounted',#10,#20,$);
#40 = MANIFOLD_SOLID_BREP('HousingSolid',#41);
#41 = CLOSED_SHELL('',(#42,#43));
#42 = ADVANCED_FACE('Top',(#44),#45,.T.);
#43 = ADVANCED_FACE('Bottom',(#46),#47,.F.);
ENDSEC;
END-ISO-10303-21;
"""


def test_step_stream_indexer_extracts_product_tree_and_random_access_seek(tmp_path: Path) -> None:
    p = tmp_path / "sample_ap242.step"
    p.write_text(_SAMPLE_STEP, encoding="utf-8")

    idx = index_step_stream(p)
    assert idx.schema_name == "AP242_MANAGED_MODEL_BASED_3D_ENGINEERING_MIM_LF"
    assert idx.total_entities == 7
    assert len(idx.products) == 2
    assert idx.products[0].product_id == "ASM-001"
    assert idx.products[1].name == "Housing"
    assert len(idx.assembly_links) == 1
    assert idx.assembly_links[0].relating_id == 10
    assert idx.assembly_links[0].related_id == 20
    assert idx.entities_of_type("ADVANCED_FACE") == (42, 43)

    # O(1) random-access seek read
    raw40 = idx.read_entity_raw(40)
    assert raw40.startswith("#40 = MANIFOLD_SOLID_BREP")

    summary = idx.summary_dict()
    assert summary["solid_count"] == 1
    assert summary["face_count"] == 2

    with pytest.raises(KeyError, match="#999"):
        idx.read_entity_raw(999)
