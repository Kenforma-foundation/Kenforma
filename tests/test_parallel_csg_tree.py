"""Tests for Balanced O(log N) Parallel Binary Reduction CSG Tree."""

from __future__ import annotations

import pytest

from kenforma.geometry.parallel_csg_tree import (
    balanced_cut_many,
    occ_balanced_cut,
    occ_balanced_union,
    reduce_balanced_tree,
)


def test_balanced_tree_preserves_deterministic_left_to_right_order() -> None:
    def _concat(a: str, b: str) -> str:
        return f"({a}+{b})"

    items = [f"S{i}" for i in range(8)]
    res = reduce_balanced_tree(items, _concat, max_workers=4)
    assert res.depth == 3
    assert res.total_ops == 7
    assert res.value == "(((S0+S1)+(S2+S3))+((S4+S5)+(S6+S7)))"

    # Odd count (5 items) -> depth 3, 4 ops
    res_odd = reduce_balanced_tree(["A", "B", "C", "D", "E"], _concat, max_workers=2)
    assert res_odd.total_ops == 4
    assert res_odd.value == "(((A+B)+(C+D))+E)"


def test_balanced_cut_many_generic() -> None:
    def _u(a: set[int], b: set[int]) -> set[int]:
        return a | b

    def _c(a: set[int], b: set[int]) -> set[int]:
        return a - b

    res = balanced_cut_many({1, 2, 3, 4, 5}, [{1}, {2}, {5}], _u, _c, max_workers=2)
    assert res.value == {3, 4}
    assert res.total_ops == 3  # 2 unions + 1 cut


@pytest.mark.occ
def test_occ_balanced_union_and_cut_valid_solids() -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    # Union 4 overlapping boxes along X
    boxes = [BRepPrimAPI_MakeBox(gp_Pnt(i * 10.0, 0.0, 0.0), 12.0, 20.0, 10.0).Shape() for i in range(4)]
    u_res = occ_balanced_union(boxes, max_workers=2)
    assert u_res.depth == 2
    assert BRepCheck_Analyzer(u_res.value).IsValid() is True

    # Cut 4 holes out of the fused bar
    holes = [
        BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(5.0 + i * 10.0, 10.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 2.5, 14.0).Shape()
        for i in range(4)
    ]
    c_res = occ_balanced_cut(u_res.value, holes, max_workers=2)
    assert BRepCheck_Analyzer(c_res.value).IsValid() is True

    vp = GProp_GProps()
    brepgprop.VolumeProperties(c_res.value, vp)
    assert vp.Mass() > 0.0
