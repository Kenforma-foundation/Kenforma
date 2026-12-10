"""Tests for Layer-2 B-Rep topological validity & invariant harness.

Covers:
- Plain-tier unit tests (no pythonocc-core required): import guard,
  null-shape rejection, and mocked OCC backend checks for every invariant
  branch (BRepCheck, watertightness, 2-manifold incidence, Euler-Poincare,
  outward orientation / signed volume, surface area, and min_volume_mm3).
- Real OCC tests (``@pytest.mark.occ``): canonical valid solids (box,
  cylinder, sphere, filleted block, torus with genus 1, box with through-hole
  of genus 1, hollow cavity with 2 closed shells) and intentionally invalid
  shapes (open shell with free edges, open shell wrapped as solid, inverted
  solid, zero-volume degenerate compound/face).
"""

from __future__ import annotations

import math
import sys
from types import SimpleNamespace
from typing import Any

import pytest

import tests._brep_invariants as brep_inv
from tests._brep_invariants import (
    BRepInvariantReport,
    assert_valid_brep_solid,
    occ_available,
)


# ---------------------------------------------------------------------------
# Plain-tier fake OCC harness (zero dependency on pythonocc-core)
# ---------------------------------------------------------------------------


class _FakeShape:
    def __init__(
        self,
        *,
        is_null: bool = False,
        subshapes: dict[str, list[Any]] | None = None,
        volume: float = 1000.0,
        area: float = 600.0,
    ) -> None:
        self._is_null = is_null
        self.subshapes = subshapes or {}
        self.volume = volume
        self.area = area

    def IsNull(self) -> bool:
        return self._is_null


class _FakeEdge:
    def __init__(self, *, degenerated: bool = False, seam: bool = False) -> None:
        self.degenerated = degenerated
        self.seam = seam


class _FakeIndexedMap:
    def __init__(self) -> None:
        self._items: list[Any] = []

    def Add(self, item: Any) -> int:
        if item not in self._items:
            self._items.append(item)
        return self._items.index(item) + 1

    def Size(self) -> int:
        return len(self._items)

    def FindKey(self, index: int) -> Any:
        return self._items[index - 1]


class _FakeList:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def Size(self) -> int:
        return len(self._items)

    def First(self) -> Any:
        return self._items[0]


class _FakeIndexedDataMap:
    def __init__(self) -> None:
        self._keys: list[Any] = []
        self._vals: list[_FakeList] = []

    def set_entries(self, pairs: list[tuple[Any, list[Any]]]) -> None:
        self._keys = [k for k, _ in pairs]
        self._vals = [_FakeList(v) for _, v in pairs]

    def Size(self) -> int:
        return len(self._keys)

    def FindKey(self, index: int) -> Any:
        return self._keys[index - 1]

    def FindFromIndex(self, index: int) -> _FakeList:
        return self._vals[index - 1]


class _FakeExplorer:
    def __init__(self, shape: _FakeShape, shape_type: str) -> None:
        self._items = list(shape.subshapes.get(shape_type, []))
        self._idx = 0

    def More(self) -> bool:
        return self._idx < len(self._items)

    def Current(self) -> Any:
        return self._items[self._idx]

    def Next(self) -> None:
        self._idx += 1


def _make_fake_occ(
    *,
    is_valid: bool = True,
    free_closed_edges: int = 0,
    free_open_edges: int = 0,
    shell_closed_status: int = 0,
    shell_orient_status: int = 0,
    edge_incidences: list[tuple[_FakeEdge, list[Any]]] | None = None,
) -> SimpleNamespace:
    class _FakeAnalyzer:
        def __init__(self, _shape: Any) -> None:
            pass

        def IsValid(self) -> bool:
            return is_valid

    class _FakeShellCheck:
        def __init__(self, _shell: Any) -> None:
            pass

        def Closed(self, _update: bool = False) -> int:
            return shell_closed_status

        def Orientation(self, _update: bool = False) -> int:
            return shell_orient_status

    class _FakeFreeBounds:
        def __init__(self, _shape: Any) -> None:
            pass

        def GetClosedWires(self) -> _FakeShape:
            return _FakeShape(
                subshapes={'EDGE': [_FakeEdge() for _ in range(free_closed_edges)]}
            )

        def GetOpenWires(self) -> _FakeShape:
            return _FakeShape(
                subshapes={'EDGE': [_FakeEdge() for _ in range(free_open_edges)]}
            )

    class _FakeGProps:
        def __init__(self) -> None:
            self._mass = 0.0

        def Mass(self) -> float:
            return self._mass

    class _FakeBRepGProp:
        @staticmethod
        def VolumeProperties(shape: _FakeShape, props: _FakeGProps) -> None:
            props._mass = shape.volume

        @staticmethod
        def SurfaceProperties(shape: _FakeShape, props: _FakeGProps) -> None:
            props._mass = shape.area

    class _FakeBRepTool:
        @staticmethod
        def Degenerated(edge: _FakeEdge) -> bool:
            return edge.degenerated

        @staticmethod
        def IsClosed(edge: _FakeEdge, _face: Any) -> bool:
            return edge.seam

    class _FakeTopExp:
        @staticmethod
        def MapShapesAndAncestors(
            shell: _FakeShape,
            _t1: str,
            _t2: str,
            ancestors: _FakeIndexedDataMap,
        ) -> None:
            if edge_incidences is not None:
                ancestors.set_entries(edge_incidences)
            else:
                edges = shell.subshapes.get('EDGE', [])
                ancestors.set_entries([(e, ['f0', 'f1']) for e in edges])

    class _FakeTopoDS:
        @staticmethod
        def Edge(x: Any) -> Any:
            return x

        @staticmethod
        def Face(x: Any) -> Any:
            return x

        @staticmethod
        def Shell(x: Any) -> Any:
            return x

    return SimpleNamespace(
        BRep_Tool=_FakeBRepTool,
        BRepCheck_Analyzer=_FakeAnalyzer,
        BRepCheck_NoError=0,
        BRepCheck_Shell=_FakeShellCheck,
        brepgprop=_FakeBRepGProp,
        GProp_GProps=_FakeGProps,
        ShapeAnalysis_FreeBounds=_FakeFreeBounds,
        TopAbs_EDGE='EDGE',
        TopAbs_FACE='FACE',
        TopAbs_SHELL='SHELL',
        TopAbs_SOLID='SOLID',
        TopAbs_VERTEX='VERTEX',
        TopAbs_WIRE='WIRE',
        TopExp_Explorer=_FakeExplorer,
        topexp=_FakeTopExp,
        topods=_FakeTopoDS,
        IndexedDataMap=_FakeIndexedDataMap,
        IndexedMap=_FakeIndexedMap,
    )


def _fake_cube_shape(
    *,
    v: int = 8,
    e: int = 12,
    f: int = 6,
    w: int = 6,
    volume: float = 1000.0,
    area: float = 600.0,
    include_solid: bool = True,
) -> _FakeShape:
    shell = _FakeShape(
        subshapes={
            'VERTEX': [object() for _ in range(v)],
            'EDGE': [_FakeEdge() for _ in range(e)],
            'FACE': [object() for _ in range(f)],
            'WIRE': [object() for _ in range(w)],
        }
    )
    solid = _FakeShape(volume=volume, area=area)
    return _FakeShape(
        subshapes={
            'SOLID': [solid] if include_solid else [],
            'SHELL': [shell],
        },
        volume=volume,
        area=area,
    )


# ---------------------------------------------------------------------------
# Plain-tier unit tests
# ---------------------------------------------------------------------------


def test_import_guard_without_occ(monkeypatch: pytest.MonkeyPatch) -> None:
    """Plain-tier collection and helper guard work when OCC is unavailable."""
    monkeypatch.setitem(sys.modules, 'OCC', None)
    monkeypatch.setitem(sys.modules, 'OCC.Core', None)
    monkeypatch.setitem(sys.modules, 'OCC.Core.BRepCheck', None)
    monkeypatch.setitem(sys.modules, 'OCC.Core.BRep', None)

    assert occ_available() is False
    with pytest.raises(RuntimeError, match='pythonocc-core'):
        assert_valid_brep_solid(_FakeShape())


def test_null_and_none_shapes_rejected() -> None:
    with pytest.raises(AssertionError, match='None or null'):
        assert_valid_brep_solid(None)
    with pytest.raises(AssertionError, match='None or null'):
        assert_valid_brep_solid(_FakeShape(is_null=True))


def test_mock_valid_cube_passes(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: _make_fake_occ())
    report = assert_valid_brep_solid(_fake_cube_shape())

    assert isinstance(report, BRepInvariantReport)
    assert report.solids == 1
    assert report.shells == 1
    assert (report.vertices, report.edges, report.faces) == (8, 12, 6)
    assert report.rings == 0
    assert report.euler_characteristic == 2
    assert report.genus == 0
    assert report.volume_mm3 == pytest.approx(1000.0)
    assert report.surface_area_mm2 == pytest.approx(600.0)


def test_mock_seam_and_degenerated_edges_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seam = _FakeEdge(seam=True)
    pole = _FakeEdge(degenerated=True)
    shell = _FakeShape(
        subshapes={
            'VERTEX': [object(), object()],
            'EDGE': [seam, pole, _FakeEdge(degenerated=True)],
            'FACE': [object()],
            'WIRE': [object()],
        }
    )
    solid = _FakeShape(volume=500.0, area=300.0)
    shape = _FakeShape(
        subshapes={'SOLID': [solid], 'SHELL': [shell]},
        volume=500.0,
        area=300.0,
    )
    occ = _make_fake_occ(edge_incidences=[(seam, ['f0']), (pole, ['f0'])])
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: occ)

    report = assert_valid_brep_solid(shape)
    assert report.edges == 1
    assert report.euler_characteristic == 2
    assert report.genus == 0


def test_mock_rejects_invalid_brepcheck(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: _make_fake_occ(is_valid=False))
    with pytest.raises(AssertionError, match='BRepCheck_Analyzer'):
        assert_valid_brep_solid(_fake_cube_shape())


def test_mock_rejects_free_boundary_edges(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        brep_inv, '_load_occ', lambda: _make_fake_occ(free_closed_edges=4)
    )
    with pytest.raises(AssertionError, match='not watertight'):
        assert_valid_brep_solid(_fake_cube_shape())


def test_mock_rejects_non_manifold_edge(monkeypatch: pytest.MonkeyPatch) -> None:
    bad_edge = _FakeEdge()
    occ = _make_fake_occ(edge_incidences=[(bad_edge, ['f0', 'f1', 'f2'])])
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: occ)
    with pytest.raises(AssertionError, match='non-2-manifold'):
        assert_valid_brep_solid(_fake_cube_shape())


def test_mock_euler_check_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: _make_fake_occ())
    bad_euler = _fake_cube_shape(v=8, e=11, f=6, w=6)  # chi = 3 (odd)
    with pytest.raises(AssertionError, match='Euler-Poincare'):
        assert_valid_brep_solid(bad_euler, check_euler=True)

    report = assert_valid_brep_solid(bad_euler, check_euler=False)
    assert report.euler_characteristic == 3


def test_mock_rejects_inverted_or_small_volume_and_zero_area(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(brep_inv, '_load_occ', lambda: _make_fake_occ())
    with pytest.raises(AssertionError, match='volume'):
        assert_valid_brep_solid(_fake_cube_shape(volume=-100.0))
    with pytest.raises(AssertionError, match='volume'):
        assert_valid_brep_solid(_fake_cube_shape(volume=5.0), min_volume_mm3=10.0)
    with pytest.raises(AssertionError, match='surface area'):
        assert_valid_brep_solid(_fake_cube_shape(area=0.0))
    with pytest.raises(AssertionError, match='no solid'):
        assert_valid_brep_solid(_fake_cube_shape(include_solid=False))


# ---------------------------------------------------------------------------
# Real OpenCASCADE tests (@pytest.mark.occ)
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_valid_box() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    box = BRepPrimAPI_MakeBox(10.0, 20.0, 30.0).Shape()
    report = assert_valid_brep_solid(box, min_volume_mm3=5999.0)

    assert report.solids == 1
    assert report.shells == 1
    assert (report.vertices, report.edges, report.faces) == (8, 12, 6)
    assert report.genus == 0
    assert report.euler_characteristic == 2
    assert report.volume_mm3 == pytest.approx(6000.0, rel=1e-6)
    assert report.surface_area_mm2 == pytest.approx(2200.0, rel=1e-6)


@pytest.mark.occ
def test_occ_valid_cylinder() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    cyl = BRepPrimAPI_MakeCylinder(5.0, 10.0).Shape()
    report = assert_valid_brep_solid(cyl)

    assert report.solids == 1
    assert report.shells == 1
    assert report.genus == 0
    assert report.euler_characteristic == 2
    assert report.volume_mm3 == pytest.approx(math.pi * 25.0 * 10.0, rel=1e-5)


@pytest.mark.occ
def test_occ_valid_sphere() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere

    sphere = BRepPrimAPI_MakeSphere(10.0).Shape()
    report = assert_valid_brep_solid(sphere)

    assert report.solids == 1
    assert report.shells == 1
    assert report.genus == 0
    assert report.euler_characteristic == 2
    assert report.volume_mm3 == pytest.approx(4.0 / 3.0 * math.pi * 1000.0, rel=1e-5)


@pytest.mark.occ
def test_occ_valid_filleted_block() -> None:
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(40.0, 40.0, 40.0).Shape()
    fillet = BRepFilletAPI_MakeFillet(box)
    exp = TopExp_Explorer(box, TopAbs_EDGE)
    while exp.More():
        fillet.Add(3.0, topods.Edge(exp.Current()))
        exp.Next()
    fillet.Build()
    assert fillet.IsDone()

    report = assert_valid_brep_solid(fillet.Shape())
    assert report.solids == 1
    assert report.shells == 1
    assert report.genus == 0
    assert 0.0 < report.volume_mm3 < 40.0**3


@pytest.mark.occ
def test_occ_valid_torus_genus_1() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeTorus

    torus = BRepPrimAPI_MakeTorus(20.0, 5.0).Shape()
    report = assert_valid_brep_solid(torus)

    assert report.solids == 1
    assert report.shells == 1
    assert report.genus == 1
    assert report.euler_characteristic == 0
    assert report.volume_mm3 == pytest.approx(
        2.0 * (math.pi**2) * 20.0 * (5.0**2), rel=1e-5
    )


@pytest.mark.occ
def test_occ_valid_hollow_shell_cavity() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(20.0, 20.0, 20.0)).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(5.0, 5.0, 5.0), gp_Pnt(15.0, 15.0, 15.0)).Shape()
    hollow = BRepAlgoAPI_Cut(outer, inner).Shape()

    report = assert_valid_brep_solid(hollow)
    assert report.solids == 1
    assert report.shells == 2
    assert report.genus == 0
    assert report.euler_characteristic == 4
    assert report.volume_mm3 == pytest.approx(20.0**3 - 10.0**3, rel=1e-5)


@pytest.mark.occ
def test_occ_valid_box_with_through_hole_genus_1() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(20.0, 20.0, 10.0)).Shape()
    hole = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(10.0, 10.0, -5.0), gp_Dir(0.0, 0.0, 1.0)), 3.0, 20.0
    ).Shape()
    holed = BRepAlgoAPI_Cut(box, hole).Shape()

    report = assert_valid_brep_solid(holed)
    assert report.solids == 1
    assert report.shells == 1
    assert report.rings == 2
    assert report.genus == 1
    assert report.euler_characteristic == 0
    assert report.volume_mm3 == pytest.approx(
        20.0 * 20.0 * 10.0 - math.pi * 9.0 * 10.0, rel=1e-5
    )


@pytest.mark.occ
def test_occ_invalid_open_shell_with_free_edges() -> None:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    sew = BRepBuilderAPI_Sewing()
    exp = TopExp_Explorer(box, TopAbs_FACE)
    count = 0
    while exp.More():
        if count < 5:
            sew.Add(exp.Current())
        count += 1
        exp.Next()
    sew.Perform()
    open_shell = sew.SewedShape()

    with pytest.raises(AssertionError, match='not watertight'):
        assert_valid_brep_solid(open_shell)


@pytest.mark.occ
def test_occ_invalid_inverted_solid() -> None:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    inverted = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape().Reversed()
    with pytest.raises(AssertionError, match='volume'):
        assert_valid_brep_solid(inverted)


@pytest.mark.occ
def test_occ_invalid_zero_volume_degenerate_shape() -> None:
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCC.Core.TopoDS import TopoDS_Compound

    empty = TopoDS_Compound()
    BRep_Builder().MakeCompound(empty)
    with pytest.raises(AssertionError, match='no solid'):
        assert_valid_brep_solid(empty)

    single_face = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        0.0,
        10.0,
        0.0,
        10.0,
    ).Shape()
    with pytest.raises(AssertionError, match='not watertight'):
        assert_valid_brep_solid(single_face)
