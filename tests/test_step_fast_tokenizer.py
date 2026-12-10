"""Tests for Zero-Copy Memoryview STEP Tokenizer & Entity-Graph Builder."""

from __future__ import annotations

import pytest

from kenforma.export.step_fast_tokenizer import build_step_entity_graph


_STEP_BYTES = (
    b"ISO-10303-21;\n"
    b"HEADER;\n"
    b"FILE_SCHEMA(('AP242'));\n"
    b"ENDSEC;\n"
    b"DATA;\n"
    b"#1 = MANIFOLD_SOLID_BREP('Body',#2);\n"
    b"#2 = CLOSED_SHELL('',(#3,#4));\n"
    b"#3 = ADVANCED_FACE('Top',(#5),#6,.T.);\n"
    b"#4 = ADVANCED_FACE('Bot',(#7),#8,.F.);\n"
    b"#5 = FACE_OUTER_BOUND('',#9,.T.);\n"
    b"#100 = CARTESIAN_POINT('Orphan',(0.0,0.0,0.0));\n"
    b"ENDSEC;\n"
    b"END-ISO-10303-21;\n"
)


def test_zero_copy_step_tokenizer_and_subgraph_extraction() -> None:
    graph = build_step_entity_graph(_STEP_BYTES)
    assert len(graph.entities) == 6
    assert graph.type_counts["ADVANCED_FACE"] == 2
    assert graph.ids_by_type("MANIFOLD_SOLID_BREP") == (1,)

    # Zero-copy memoryview slice matches exact entity bytes
    mv1 = graph.slice_entity_view(1)
    assert isinstance(mv1, memoryview)
    assert bytes(mv1) == b"#1 = MANIFOLD_SOLID_BREP('Body',#2);"

    # Subgraph rooted at #1 reaches {1, 2, 3, 4, 5} and excludes orphan #100
    sub = graph.extract_reachable_subgraph(1)
    assert set(sub) == {1, 2, 3, 4, 5}
    assert 100 not in sub
    assert graph.reverse_refs[2] == (1,)


def test_invalid_step_buffer_raises() -> None:
    with pytest.raises(ValueError, match="DATA;"):
        build_step_entity_graph(b"NOT A STEP FILE")
