"""Tests for kenforma.geometry.tnp_split_merge_lineage."""

from __future__ import annotations

import pytest

from kenforma.geometry.tnp_split_merge_lineage import TnpLineageDag


def test_split_merge_and_delete_provenance_queries() -> None:
    dag = TnpLineageDag()
    dag.record_create("Pad", ("Pad.top", "Pad.bottom", "Pad.side_0"))
    dag.record_create("Boss", ("Boss.top",))

    # 1-to-N split of Pad.top by a slot cut
    dag.record_split("SlotCut", "Pad.top", ("Pad.top#left", "Pad.top#right"))
    assert dag.get_node("Pad.top").status == "SPLIT"
    assert dag.active_descendants("Pad.top") == ("Pad.top#left", "Pad.top#right")

    # N-to-1 coplanar merge of Pad.top#right and Boss.top
    dag.record_merge("UnifyTop", ("Pad.top#right", "Boss.top"), "Merged.top")
    assert dag.get_node("Pad.top#right").status == "MERGED"
    assert dag.active_descendants("Pad.top") == ("Merged.top", "Pad.top#left")
    assert dag.root_ancestors("Merged.top") == ("Boss.top", "Pad.top")
    assert dag.provenance_path("Pad.top", "Merged.top") == (
        "Pad.top",
        "Pad.top#right",
        "Merged.top",
    )

    # Delete Pad.top#left
    dag.record_delete("Trim", ("Pad.top#left",))
    assert dag.active_descendants("Pad.top") == ("Merged.top",)
    assert len(dag.sha256_digest()) == 64


def test_cycle_and_invalid_arity_rejection() -> None:
    dag = TnpLineageDag()
    dag.record_create("Base", ("F1", "F2"))
    dag.record_split("Split1", "F1", ("F1a", "F1b"))

    with pytest.raises(ValueError, match="Cycle"):
        dag.record_merge("BadMerge", ("F1a", "F2"), "F1")

    with pytest.raises(ValueError, match="at least 2"):
        dag.record_split("BadSplit", "F2", ("F2_only",))
