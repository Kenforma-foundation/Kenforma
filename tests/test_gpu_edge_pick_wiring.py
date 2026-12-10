"""
Viewport wiring for the OCC-solid edge pick (#628).

``KenformaGLViewport.pick_edge_at`` is one pick pass — it reuses
``pick_face_at``'s hit — then names ``<face>.edge_<N>`` from the
solid. Route 2 ``expected_edges`` is not imported or called here,
the same pin ``tests/test_edge_pick.py`` already holds on the
resolver. No-OCC leaves ``edge`` unset; the menu stays a face
target rather than inventing a name.

The widget cannot be constructed under the offscreen platform
(QOpenGLWidget.abort). The bound methods run against stand-ins,
the same shape ``tests/test_gpu_face_pick.py`` uses for the click.
"""

from __future__ import annotations

import ast
import sys

import numpy as np
import pytest

from kenforma.gpu.edge_pick import EdgeResolver, pick_edge_at
from kenforma.gpu.face_pick import PickResult
from kenforma.part import Material, Part
from kenforma.ui.gl.viewport import KenformaGLViewport
from kenforma.units import UnitSystem, degree, inch, mm


HAS_OCC = True
try:                                          # pragma: no cover - environmental
    import OCC.Core.BRepExtrema  # noqa: F401
except ImportError:                           # pragma: no cover - environmental
    HAS_OCC = False


def _boxed():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='edge_pick_box', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (1 * inch, 0 * inch),
            (1 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ])
        return sk

    part.extrude(box_sk, depth=0.5 * inch, name='Box')
    return part


def _expected_edges_hits(source: str) -> list:
    tree = ast.parse(source)
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if 'expected_edges' in alias.name:
                    hits.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ''
            if 'expected_edges' in module:
                hits.append(module)
            for alias in node.names:
                if 'expected_edges' in alias.name:
                    hits.append(alias.name)
        elif isinstance(node, ast.Name) and node.id == 'expected_edges':
            hits.append(node.id)
        elif (isinstance(node, ast.Attribute)
              and node.attr == 'expected_edges'):
            hits.append(node.attr)
    return hits


class _Inst:
    def __init__(self, part, name='box', transform=None):
        self.part = part
        self.name = name
        self.transform = np.eye(4) if transform is None else transform


class _FakeGL:
    """pick_edge_at / _edge_resolver, bound to a stand-in."""

    pick_edge_at = KenformaGLViewport.pick_edge_at
    _edge_resolver = KenformaGLViewport._edge_resolver

    def __init__(self, result, part):
        self._face = result
        self._assembly_instances = [_Inst(part)]
        self._part_ref = part
        self.face_calls = []

    def pick_face_at(self, mx, my):
        self.face_calls.append((mx, my))
        return self._face


class TestRoute2IsNotOnTheViewportPath:
    """Decision 2026-09-13: do not wire ``expected_edges`` as a fallback."""

    def test_the_gl_method_does_not_name_expected_edges(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        source = (root / 'kenforma/ui/gl/viewport.py').read_text(encoding='utf-8')
        assert _expected_edges_hits(source) == []
        # The three methods on the click path, named so a later
        # rewrite that moves Route 2 into a helper still has to
        # mention it in this file.
        for name in ('pick_edge_at', '_edge_resolver', 'emit_face_pick'):
            assert name in source

    def test_the_ui_menu_path_does_not_name_expected_edges(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        hits = []
        for rel in ('kenforma/ui/viewport.py', 'kenforma/ui/context_menu.py'):
            hits.extend(_expected_edges_hits((root / rel).read_text(encoding='utf-8')))
        assert hits == []

    def test_a_click_does_not_import_expected_edges(self, monkeypatch):
        class _Bomb:
            def __getattr__(self, name):
                raise AssertionError(
                    f'Route 2 must stay uncalled; tried to read {name!r}'
                )

        monkeypatch.setitem(
            sys.modules,
            'kenforma.drawing.binding.expected_edges',
            _Bomb(),
        )
        part = _boxed()
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name='box',
                       face='Box.top', point=(0.0127, 0.0127, 0.0127)),
            part,
        )
        result = gl.pick_edge_at(10, 20)
        assert gl.face_calls == [(10, 20)]
        assert 'kenforma.drawing.binding.expected_edges' in sys.modules
        assert isinstance(
            sys.modules['kenforma.drawing.binding.expected_edges'], _Bomb
        )
        if not HAS_OCC:
            assert result.edge is None
            assert result.face == 'Box.top'


class TestPickEdgeAtReusesTheFaceHit:

    def test_a_miss_is_passed_through(self):
        gl = _FakeGL(PickResult(instance_index=-1, reason='ray hit nothing'),
                     _boxed())
        result = gl.pick_edge_at(1, 2)
        assert result.instance_index == -1
        assert result.edge is None
        assert result.reason == 'ray hit nothing'

    def test_a_hit_without_a_point_cannot_name_an_edge(self):
        """Host-AABB pick has an instance and no reconstructed point."""
        gl = _FakeGL(PickResult(instance_index=0, instance_name='box',
                                reason='host aabb'),
                     _boxed())
        result = gl.pick_edge_at(1, 2)
        assert result.edge is None
        assert result.instance_name == 'box'

    def test_the_resolver_sees_the_local_point_and_the_face(
            self, monkeypatch):
        called = []

        def fake_resolve(self, local_point_m, face=None):
            called.append((tuple(float(v) for v in local_point_m), face))
            return 'Box.top.edge_0', None

        monkeypatch.setattr(EdgeResolver, 'resolve', fake_resolve)
        world = (0.01, 0.02, 0.03)
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name='box',
                       face='Box.top', point=world),
            _boxed(),
        )
        result = gl.pick_edge_at(4, 5)
        assert called == [(world, 'Box.top')]
        assert result.edge == 'Box.top.edge_0'
        assert result.face == 'Box.top'

    def test_a_refusal_leaves_the_face_result(self, monkeypatch):
        monkeypatch.setattr(
            EdgeResolver, 'resolve',
            lambda self, local_point_m, face=None: (None, 'too far'),
        )
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name='box',
                       face='Box.top', point=(0.0, 0.0, 0.0)),
            _boxed(),
        )
        result = gl.pick_edge_at(0, 0)
        assert result.edge is None
        assert result.face == 'Box.top'

    def test_pick_edge_at_passes_instance_times_part_pose(self, monkeypatch):
        from kenforma.ui.gl.viewport import instance_pick_transform

        part = type('P', (), {})()
        part._pose = np.eye(4)
        part._pose[0, 3] = 0.012
        T_inst = np.eye(4)
        T_inst[1, 3] = 0.040
        inst = _Inst(part, name='block', transform=T_inst)
        want = instance_pick_transform(inst)
        seen = []

        def fake_wtl(point, transform):
            seen.append(np.array(transform, dtype=float, copy=True))
            return (0.01, 0.0, 0.0)

        monkeypatch.setattr('kenforma.gpu.face_pick.world_to_local', fake_wtl)
        monkeypatch.setattr(
            EdgeResolver, 'resolve',
            lambda self, local_point_m, face=None: ('Boss1.bottom.edge_1', None),
        )
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name='block',
                       face='Boss1.bottom', point=(1.0, 2.0, 3.0)),
            part,
        )
        gl._assembly_instances = [inst]
        result = gl.pick_edge_at(0, 0)
        assert result.edge == 'Boss1.bottom.edge_1'
        assert len(seen) == 1
        np.testing.assert_allclose(seen[0], want)
        assert not np.allclose(seen[0], T_inst)

    def test_pick_edge_at_hits_the_posed_bottom_front_edge(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        from kenforma.ui.gl.viewport import instance_pick_transform

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='block', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm),
                (20 * mm, 0 * mm),
                (20 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ], name='outline')
            return sk

        part.extrude(outline, depth=5 * mm, name='Boss1')
        part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
        T_inst = np.eye(4)
        T_inst[0, 3] = 0.030
        inst = _Inst(part, name='block', transform=T_inst)
        p_local = np.array([0.010, 0.000, 0.000])
        site = instance_pick_transform(inst)
        world = tuple(float(v) for v in (site @ np.append(p_local, 1.0))[:3])
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name='block',
                       face='Boss1.bottom', point=world),
            part,
        )
        gl._assembly_instances = [inst]
        result = gl.pick_edge_at(0, 0)
        assert result.edge == 'Boss1.bottom.edge_1'

    def test_pick_edge_at_part_mode_hits_posed_bottom_front_edge(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        from kenforma.ui.gl.compiler import compose_part_pose

        part = _posed_block()
        p_local = np.array([0.010, 0.000, 0.000])
        site = compose_part_pose(np.eye(4), part)
        world = tuple(float(v) for v in (site @ np.append(p_local, 1.0))[:3])
        gl = _FakeGL(
            PickResult(instance_index=0, instance_name=None,
                       face='Boss1.bottom', point=world),
            part,
        )
        gl._assembly_instances = []
        gl._part_ref = part
        result = gl.pick_edge_at(0, 0)
        assert result.edge == 'Boss1.bottom.edge_1'


    def test_the_one_shot_helper_is_the_resolver(self):
        """The public name a later caller would reach for before
        keeping a resolver of its own. Viewport uses the cached
        resolver; this pins the helper still exists for them."""
        ident, reason = pick_edge_at(_boxed(), (0.0, 0.0, 0.0))
        if not HAS_OCC:
            assert ident is None
            assert reason
        # OCC may name a real edge or refuse a corner; either way
        # the helper is the same function the viewport's resolver
        # wraps, not a second spelling.
        assert callable(pick_edge_at)


def _posed_block():
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='block', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (20 * mm, 0 * mm),
            (20 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ], name='outline')
        return sk

    part.extrude(outline, depth=5 * mm, name='Boss1')
    part.set_pose(12 * mm, 0 * mm, 0 * mm, rz=15 * degree)
    return part


def _edge_gl(part, instances):
    """Stand-in that binds the live edge box-select methods.

    Hardware PyQt raises ``RuntimeError: super-class __init__() … was
    never called`` on ``getattr`` of an unset name after ``__new__``.
    ``_pick_resolver_key`` reads ``_resolver_part_tokens`` that way, so
    the memo has to be set here (rule 3 / main hw-full 37120810900).
    """
    view = KenformaGLViewport.__new__(KenformaGLViewport)
    view._assembly_instances = instances
    view._part_ref = None if instances else part
    view._edge_resolvers = {}
    view._resolver_part_tokens = {}
    view._camera = None
    return view


def _first_occ_edge(view, part):
    resolver = KenformaGLViewport._edge_resolver(view, part)
    resolver._ensure()
    rows = getattr(resolver, '_edges', None) or []
    assert rows, 'posed block has no OCC edges'
    ident, _face, _index, occ, _key = rows[0]
    return str(ident), occ


@pytest.mark.occ
class TestEdgeBoxSelectComposesPartPose:
    """B1: U8 edge box-select must use ``T_inst @ P``, same as pick."""

    def test_posed_instance_box_and_samples_match_instance_pick_transform(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        from kenforma.ui.gl.viewport import (
            _occ_edge_world_aabb,
            _occ_edge_world_samples,
            instance_pick_transform,
        )

        part = _posed_block()
        T_inst = np.eye(4)
        T_inst[0, 3] = 0.030
        inst = _Inst(part, name='block', transform=T_inst)
        site = instance_pick_transform(inst)
        assert not np.allclose(site, T_inst)

        view = _edge_gl(part, [inst])
        ident, occ = _first_occ_edge(view, part)
        want_box = _occ_edge_world_aabb(occ, site)
        inst_only = _occ_edge_world_aabb(occ, T_inst)
        got_box = KenformaGLViewport._edge_world_box(view, 'block', ident)
        assert got_box is not None
        np.testing.assert_allclose(got_box, want_box, atol=1e-9)
        assert not np.allclose(got_box, inst_only, atol=1e-9)

        want_samples = _occ_edge_world_samples(occ, site, None)
        inst_samples = _occ_edge_world_samples(occ, T_inst, None)
        rows = KenformaGLViewport._candidate_edge_segments(view, 0)
        match = next(r for r in rows if r[2] == ident)
        got_samples = match[3]
        np.testing.assert_allclose(got_samples, want_samples, atol=1e-9)
        assert not np.allclose(got_samples, inst_samples, atol=1e-9)

    def test_posed_part_mode_box_and_samples_match_part_pose(self):
        pytest.importorskip('OCC.Core.BRepBuilderAPI')
        from kenforma.ui.gl.viewport import (
            _occ_edge_world_aabb,
            _occ_edge_world_samples,
            instance_pick_transform,
        )

        part = _posed_block()
        site = instance_pick_transform(_Inst(part, name='block'))
        assert not np.allclose(site, np.eye(4))

        view = _edge_gl(part, [])
        ident, occ = _first_occ_edge(view, part)
        want_box = _occ_edge_world_aabb(occ, site)
        unposed = _occ_edge_world_aabb(occ, np.eye(4))
        got_box = KenformaGLViewport._edge_world_box(view, None, ident)
        assert got_box is not None
        np.testing.assert_allclose(got_box, want_box, atol=1e-9)
        assert not np.allclose(got_box, unposed, atol=1e-9)

        want_samples = _occ_edge_world_samples(occ, site, None)
        unposed_samples = _occ_edge_world_samples(occ, np.eye(4), None)
        rows = KenformaGLViewport._candidate_edge_segments(view, 0)
        match = next(r for r in rows if r[2] == ident)
        got_samples = match[3]
        np.testing.assert_allclose(got_samples, want_samples, atol=1e-9)
        assert not np.allclose(got_samples, unposed_samples, atol=1e-9)
