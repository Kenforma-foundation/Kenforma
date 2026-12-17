"""OCC triangles for a loft the SDF path refuses.

Headless pins, the way ``test_step_import_s1_view.py`` works.
"""

from __future__ import annotations

import inspect
import math

import numpy as np
import pytest

from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.loft_fallback import (
    MESH_DRAWN_PREFIX,
    assemble_frag_sources,
    collect_loft_fallback_meshes,
    expand_fit_aabb,
    inject_write_frag_depth,
    loft_reaches_final,
    loft_rows,
    meshable_loft_names,
    meshed_loft_names,
    notice_after_fallback,
    sdf_match_mvp,
    sdf_perspective,
    _cut_failure_row,
)
from kenforma.ui.gl.loft_sdf import analyze
from kenforma.units import UnitSystem, degree, mm


def _part(name='loft_fallback'):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _box_part(name='box'):
    part = _part(name)

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(sk_, depth=5 * mm, name='Pad')
    return part


def guided_pipe_loft(name='Reducer'):
    """Single-guide circle loft. ``analyze`` refuses; OCC 8.0.1.2 builds."""
    part = _part('guided_pipe')

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=10 * mm, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='small')
    def small(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        a = sk.point(35 * mm, 0 * mm, name='a')
        b = sk.point(31 * mm, 20 * mm, name='b')
        sk.line(a, b, name='g')
        return sk

    rail()
    part.loft(large, small, guides='rail', name=name)
    return part


def sdf_twin_pipe():
    """Same stations as ``guided_pipe_loft``, no guides — SDF frustum."""
    part = _part('sdf_twin')

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=10 * mm, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='small')
    def small(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    part.loft(large, small, name='Twin')
    return part


def hub_in_front_of_guided_loft(*, hub=True, loft=True, hub_radius_mm=30.0):
    """XY-circle hub at the origin; a guided loft further along +Y.

    Front (azimuth 0) looks from −Y, so the hub hides the loft.
    The hub is an XY circle (offset so its Z span covers the blade).
    An XZ circle is refused (``circle extrudes on XY only``).
    The rail sits on the section wire, not 6 mm off at the centre.
    ``hub_radius_mm=40`` reaches the blade root (attached).
    """
    part = _part('hub_loft')
    if hub:
        hub_plane = part.offset_plane(part.XY_plane, offset=-8 * mm)

        @part.sketch(hub_plane, name='hub_sk')
        def hub_sk(sk):
            c = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(c, radius=hub_radius_mm * mm, name='disk')
            return sk

        part.extrude(hub_sk, depth=20 * mm, name='Hub')
    if loft:
        y0 = part.offset_plane(part.XZ_plane, offset=40 * mm)
        y1 = part.offset_plane(part.XZ_plane, offset=55 * mm)

        @part.sketch(y0, name='root')
        def root(sk):
            c = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(c, radius=6 * mm, name='outer')
            return sk

        @part.sketch(y1, name='tip')
        def tip(sk):
            c = sk.point(0 * mm, 0 * mm, name='O')
            sk.circle(c, radius=4 * mm, name='outer')
            return sk

        @part.sketch(part.XY_plane, name='rail')
        def rail(sk):
            a = sk.point(6 * mm, 40 * mm, name='a')
            b = sk.point(4 * mm, 55 * mm, name='b')
            sk.line(a, b, name='g')
            return sk

        rail()
        part.loft(root, tip, guides='rail', name='Blade')
    return part


def hub_patterned_guided_blades(*, bore=False, count=4, hub_radius_mm=30.0):
    """Hub plus a circular pattern of the refused guided blade.

    A later bore through the hub is the #3352 repro: at 039f493b the
    fallback meshed ``_cut_seed`` at identity only, so one copy remained.
    """
    part = hub_in_front_of_guided_loft(hub_radius_mm=hub_radius_mm)
    part.pattern_circular(
        part.get_feature('Blade'), axis=part.axis.Z, count=count,
        name='Copies')
    if not bore:
        return part

    @part.sketch(part.XY_plane, name='bore_sk')
    def bore_sk(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=8 * mm, name='h')
        return sk

    part.cut_extrude(bore_sk, depth=20 * mm, direction='+Z', name='Bore')
    return part


def attached_hub_patterned_guided_blades(*, bore=False, count=4):
    """#3367: hub radius reaches the blade roots (r=40 mm, root at y=40)."""
    return hub_patterned_guided_blades(
        bore=bore, count=count, hub_radius_mm=40.0)


def off_axis_hole_one_guided_blade(*, count=4):
    """Off-axis hole through the +Y seed blade only, not the other copies."""
    part = attached_hub_patterned_guided_blades(bore=False, count=count)

    @part.sketch(part.XY_plane, name='hole_sk')
    def hole_sk(sk):
        c = sk.point(0 * mm, 47 * mm, name='H')
        sk.circle(c, radius=1.5 * mm, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=20 * mm, direction='+Z', name='Hole')
    return part


def patterned_guided_blades_with_refused_sink(*, count=4):
    """Patterned guided loft plus a countersink ``symmetric=True`` cut.

    The kernel refuses that cut (one-sided cone). On eaa9f06a the
    fallback skipped the missing tool and drew every copy uncut.
    """
    part = attached_hub_patterned_guided_blades(bore=False, count=count)

    @part.sketch(part.XY_plane, name='sink_sk')
    def sink_sk(sk):
        c = sk.point(0 * mm, 47 * mm, name='H')
        sk.circle(c, radius=1.5 * mm, name='h')
        return sk

    cut = part.cut_extrude(
        sink_sk, depth=5 * mm, symmetric=True, name='Sink')
    cut.params['hole_role'] = 'countersink'
    return part


def patterned_guided_blades_with_cut_revolve(*, count=4):
    """KR-A B1: hollow revolve (kind ``revolve``) through every blade."""
    part = attached_hub_patterned_guided_blades(bore=False, count=count)

    @part.sketch(part.XZ_plane, name='groove_sk')
    def groove(sk):
        c = sk.point(47 * mm, 0 * mm, name='C')
        sk.circle(c, radius=2 * mm, name='tube')
        return sk

    part.cut_revolve(
        groove, axis=part.axis.Z, angle=360 * degree, name='Groove')
    return part


def patterned_guided_blades_with_cut_sweep(*, count=4):
    """KR-A B1: hollow sweep (kind ``sweep``) through the +Y blade."""
    part = attached_hub_patterned_guided_blades(bore=False, count=count)

    @part.sketch(part.XY_plane, name='slot0')
    def slot0(sk):
        c = sk.point(0 * mm, 47 * mm, name='C')
        sk.circle(c, radius=1.5 * mm, name='h')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='slot1')
    def slot1(sk):
        c = sk.point(0 * mm, 47 * mm, name='C')
        sk.circle(c, radius=1.5 * mm, name='h')
        return sk

    part.cut_sweep(slot0, slot1, length=20 * mm, name='Slot')
    return part


def _banner_lists(rewritten):
    drawn = [name for name, _kind, reason in rewritten
             if reason.startswith(MESH_DRAWN_PREFIX)]
    not_drawn = [name for name, _kind, reason in rewritten
                 if not reason.startswith(MESH_DRAWN_PREFIX)]
    return drawn, not_drawn


def _notice_line(name, kind, reason):
    if reason.startswith(MESH_DRAWN_PREFIX):
        return f'{name} ({kind}): {reason}'
    return f'Not drawn: {name} ({kind}): {reason}'


def sdf_twin_blade():
    """Blade sections without guides — SDF twin of the hub-row loft."""
    part = _part('hub_loft')
    y0 = part.offset_plane(part.XZ_plane, offset=40 * mm)
    y1 = part.offset_plane(part.XZ_plane, offset=55 * mm)

    @part.sketch(y0, name='root')
    def root(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    @part.sketch(y1, name='tip')
    def tip(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=4 * mm, name='outer')
        return sk

    part.loft(root, tip, name='Blade')
    return part


def sdf_twin_hub_loft():
    """Hub + the blade sections without guides (SDF twin)."""
    part = _part('hub_loft')

    @part.sketch(part.XZ_plane, name='hub_sk')
    def hub_sk(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=30 * mm, name='disk')
        return sk

    part.extrude(hub_sk, depth=8 * mm, name='Hub')
    y0 = part.offset_plane(part.XZ_plane, offset=40 * mm)
    y1 = part.offset_plane(part.XZ_plane, offset=55 * mm)

    @part.sketch(y0, name='root')
    def root(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    @part.sketch(y1, name='tip')
    def tip(sk):
        c = sk.point(0 * mm, 0 * mm, name='O')
        sk.circle(c, radius=4 * mm, name='outer')
        return sk

    part.loft(root, tip, name='Blade')
    return part


def cut_guided_pipe():
    part = guided_pipe_loft()

    @part.sketch(part.XY_plane, name='bore_sk')
    def bore(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=3 * mm, name='h')
        return sk

    part.cut_extrude(bore, depth=20 * mm, direction='+Z', name='Bore')
    return part


def _block_and_reducer(part):
    @part.sketch(part.XY_plane, name='blk')
    def blk(sk):
        sk.polyline([
            (0 * mm, -20 * mm), (50 * mm, -20 * mm),
            (50 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    block = part.extrude(blk, depth=25 * mm, name='Block')

    @part.sketch(part.XY_plane, name='large')
    def large(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=10 * mm, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='small')
    def small(sk):
        c = sk.point(25 * mm, 0 * mm, name='O')
        sk.circle(c, radius=6 * mm, name='outer')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        a = sk.point(35 * mm, 0 * mm, name='a')
        b = sk.point(31 * mm, 20 * mm, name='b')
        sk.line(a, b, name='g')
        return sk

    rail()
    reducer = part.loft(large, small, guides='rail', name='Reducer')
    return block, reducer


def block_only():
    part = _part('block_only')

    @part.sketch(part.XY_plane, name='blk')
    def blk(sk):
        sk.polyline([
            (0 * mm, -20 * mm), (50 * mm, -20 * mm),
            (50 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(blk, depth=25 * mm, name='Block')
    return part


def difference_block_reducer():
    part = _part('diff_case')
    block, reducer = _block_and_reducer(part)
    part.difference(block, reducer, name='Pocket')
    return part


def intersection_block_reducer():
    part = _part('inter_case')
    block, reducer = _block_and_reducer(part)
    part.intersection(block, reducer, name='Keep')
    return part


def guided_pipe_pattern(count=4, skip=None, name='Reducer'):
    part = guided_pipe_loft(name)
    part.pattern_circular(
        part.get_feature(name), axis=part.axis.Z, count=count,
        skip=skip, name='Copies')
    return part


def _bbox_center(bbox):
    lo, hi = bbox
    return tuple(0.5 * (a + b) for a, b in zip(lo, hi))


def _mesh_quarter(mesh):
    center = np.array(_bbox_center(mesh.bbox_si))
    ang = math.atan2(center[1], center[0]) % (2 * math.pi)
    return int(round(ang / (0.5 * math.pi))) % 4


def _bbox_span_mm(a, b):
    return max(abs(x - y) for x, y in zip(a, b)) * 1000.0


def _inject_103dea9e(src: str) -> str:
    """The 103dea9e inject: define only when src starts with ``#version``."""
    from kenforma.ui.gl.loft_fallback import _FRAG_DEPTH_BLOCK, _MARCH_COUNTED
    if 'WRITE_FRAG_DEPTH' in src:
        return src
    if _MARCH_COUNTED not in src:
        return src
    if src.startswith('#version'):
        nl = src.find('\n')
        if nl >= 0:
            src = src[:nl + 1] + '#define WRITE_FRAG_DEPTH 1\n' + src[nl + 1:]
    return src.replace(_MARCH_COUNTED, _MARCH_COUNTED + _FRAG_DEPTH_BLOCK, 1)


def _dummy_mesh(name='Reducer'):
    from kenforma.geometry.step_tessellate import TessellationMesh
    return TessellationMesh(
        feature_name=name,
        positions=[(0.0, 0.0, 0.0), (0.01, 0.0, 0.0), (0.0, 0.01, 0.0)],
        indices=[(0, 1, 2)], normals=[(0.0, 0.0, 1.0)],
        bbox_si=((0.0, 0.0, 0.0), (0.01, 0.01, 0.0)),
    )


class TestFallbackWithoutOcc:
    def test_no_loft_row_is_empty_and_does_not_need_occ(self):
        part = _box_part()
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert loft_rows(compiler.last_undrawn) == []
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        assert GlslSdfCompiler().compile(part) == glsl

    def test_no_loft_row_does_not_evaluate(self, monkeypatch):
        calls = []

        class Boom:
            def __init__(self, *a, **k):
                calls.append('init')

            def evaluate(self):
                calls.append('eval')

        monkeypatch.setattr('kenforma.export.step.FeatureEvaluator', Boom)
        collect_loft_fallback_meshes(_box_part(), [])
        assert calls == []

    def test_inject_follows_the_version_line_on_real_template(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE
        from kenforma.ui.gl.viewport import KenformaGLViewport

        assert _FRAG_TEMPLATE.startswith('\n#version')
        dummy = ImportedMeshSet(meshes=[_dummy_mesh()])
        sdf = GlslSdfCompiler().compile(_box_part())
        idle, clip, _orbit = assemble_frag_sources(sdf, meshes=dummy)
        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._loft_fallback_meshes = dummy
        through = KenformaGLViewport._fallback_frag(view, clip)
        for src in (idle, clip, through):
            lines = src.split('\n')
            version = next(
                i for i, line in enumerate(lines)
                if line.lstrip().startswith('#version'))
            assert lines[version + 1] == '#define WRITE_FRAG_DEPTH 1'
            assert 'gl_FragDepth' in src

    def test_inject_is_opt_in(self):
        src = (
            '\n#version 330 core\n'
            'void main() {\n'
            '    float t = march_counted(ro, rd, primary_steps);\n'
            '    fragColor = vec4(1.0);\n'
            '}\n'
        )
        injected = inject_write_frag_depth(src)
        assert injected != src
        lines = injected.split('\n')
        version = next(i for i, line in enumerate(lines) if line.startswith('#version'))
        assert lines[version + 1] == '#define WRITE_FRAG_DEPTH 1'
        assert 'gl_FragDepth' in injected
        assert inject_write_frag_depth(injected) == injected

    def test_product_cut_is_not_a_fallback_notice(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet

        meshes = ImportedMeshSet(meshes=[_dummy_mesh('Bore')])
        meshes.product_names = {'Bore'}
        rewritten = notice_after_fallback([
            ('Bore', 'loft', 'sections are not one profile'),
        ], meshes)
        assert rewritten == []
        assert 'Bore' not in getattr(meshes, 'notice_names', set())

    def test_refused_cut_notice_names_the_cut(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        meshes = ImportedMeshSet()
        meshes.refuse_notices = {
            'Bore': 'Cut Loft Bore refused: cut_loft does not intersect the body',
        }
        rewritten = notice_after_fallback([
            ('Bore', 'loft', 'sections are not one profile'),
        ], meshes)
        assert rewritten == [(
            'Bore', 'loft',
            'Cut Loft Bore refused: cut_loft does not intersect the body')]
        assert _undrawn_notice_text(rewritten) == (
            'Cut Loft Bore refused: cut_loft does not intersect the body')

    def test_notice_rewrites_only_meshed_lofts(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        mesh = _dummy_mesh()
        rewritten = notice_after_fallback([
            ('Reducer', 'loft', 'guides are present'),
            ('Twist', 'loft', 'a span polygon is not simple'),
            ('Copies', 'pattern_circular', 'seed Reducer is not drawn'),
            ('Flip', 'mirror', 'seed Reducer is not drawn'),
        ], ImportedMeshSet(meshes=[mesh]))
        by_name = {item[0]: item for item in rewritten}
        assert by_name['Reducer'][2].startswith(MESH_DRAWN_PREFIX)
        assert by_name['Twist'][2] == 'a span polygon is not simple'
        assert not by_name['Copies'][2].startswith(MESH_DRAWN_PREFIX)
        assert not by_name['Flip'][2].startswith(MESH_DRAWN_PREFIX)
        assert meshed_loft_names(ImportedMeshSet(meshes=[mesh])) == {'Reducer'}

    def test_failed_per_copy_cut_notice_names_the_placement(self):
        """#3380: a failed placement stays Not drawn and is named."""
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        meshes = ImportedMeshSet(meshes=[_dummy_mesh('Blade')])
        meshes.notice_names = {'Blade', 'Copies'}
        meshes.cut_failures = [('Blade', 2)]
        rewritten = notice_after_fallback([
            ('Blade', 'loft', 'guides are present'),
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'].startswith(MESH_DRAWN_PREFIX)
        assert by_name['Blade.instance_2'] == (
            'per-copy cut failed at placement 2')
        text = _undrawn_notice_text(rewritten)
        assert (
            'Not drawn: Blade.instance_2 (loft): '
            'per-copy cut failed at placement 2') in text

    def test_failed_later_cut_tool_notice_names_the_cut(self):
        """#3372 S5: a refused later cut is named; copies are not silent."""
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        meshes = ImportedMeshSet()
        meshes.cut_tool_failures = [('Blade', 'Sink')]
        rewritten = notice_after_fallback([
            ('Blade', 'loft', 'guides are present'),
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'] == 'later cut Sink failed'
        assert _undrawn_notice_text(rewritten) == (
            'Not drawn: Blade (loft): later cut Sink failed\n'
            'Not drawn: Copies (pattern_circular): seed Blade is not drawn')
        assert list(meshes.meshes) == []

    def test_placement_0_failure_is_not_also_listed_as_drawn(self):
        """#3372 S6: placement 0 appears in exactly one banner list."""
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        assert _cut_failure_row('Blade', 0) == (
            'Blade.instance_0', 'loft', 'per-copy cut failed at placement 0')
        meshes = ImportedMeshSet(meshes=[
            _dummy_mesh('Blade.instance_1'),
            _dummy_mesh('Blade.instance_2'),
            _dummy_mesh('Blade.instance_3'),
        ])
        meshes.notice_names = {'Blade', 'Copies'}
        meshes.cut_failures = [('Blade', 0)]
        rewritten = notice_after_fallback([
            ('Blade', 'loft', 'guides are present'),
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        drawn, not_drawn = _banner_lists(rewritten)
        assert set(drawn).isdisjoint(set(not_drawn))
        assert by_name['Blade'] == f'{MESH_DRAWN_PREFIX} (guides are present)'
        assert by_name['Blade.instance_0'] == (
            'per-copy cut failed at placement 0')
        assert [n for n in not_drawn if n.endswith('.instance_0')] == [
            'Blade.instance_0']
        assert 'Blade' not in not_drawn
        assert 'Blade.instance_0' not in drawn
        line = (
            'Not drawn: Blade.instance_0 (loft): '
            'per-copy cut failed at placement 0')
        assert _notice_line(
            'Blade.instance_0', 'loft', by_name['Blade.instance_0']) == line
        assert line in _undrawn_notice_text(rewritten).split('\n')

    def test_suppressed_later_cut_is_not_a_tool_failure(self):
        """QA2 B1: an inactive later cut is not treated as a missing tool."""
        from kenforma.ui.gl import loft_fallback as lf

        part = patterned_guided_blades_with_refused_sink()
        part.suppress('Sink')
        assert [node.name for node in lf._iter_later_cut_nodes(
            part, 'Blade')] == []

        class Missing:
            def _lookup_seed(self, name, node=None):
                return None

        assert lf._later_cut_tool_failures(Missing(), part, 'Blade') == []

    def test_later_cut_failure_notice_without_undrawn_loft_row(self):
        """QA2 B2: S5 notice is appended when the loft is absent from undrawn."""
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        meshes = ImportedMeshSet()
        meshes.cut_tool_failures = [('Blade', 'Sink')]
        rewritten = notice_after_fallback([
            ('Copies', 'pattern_circular', 'seed Blade is not drawn'),
        ], meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'] == 'later cut Sink failed'
        line = 'Not drawn: Blade (loft): later cut Sink failed'
        assert _notice_line('Blade', 'loft', by_name['Blade']) == line
        assert line in _undrawn_notice_text(rewritten).split('\n')

    def test_without_occ_refused_loft_stays_not_drawn(self):
        from kenforma.geometry.step_import import occ_available
        if occ_available():
            pytest.skip('OCC is installed')
        part = guided_pipe_loft()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        assert any(item[0] == 'Reducer' for item in rewritten)
        assert all(
            not item[2].startswith(MESH_DRAWN_PREFIX) for item in rewritten)

    def test_sdf_match_mvp_matches_world_projector(self):
        from kenforma.gpu.projection import WorldProjector
        from kenforma.ui.gl.camera import OrbitCamera, screen_up

        cam = OrbitCamera()
        cam.azimuth = 0.0
        cam.elevation = 20.0
        cam.distance = 0.25
        cam.target = np.array([0.025, 0.0, 0.01], dtype=np.float64)
        width, height = 640, 480
        mvp = sdf_match_mvp(cam, width, height)
        eye = np.asarray(cam.position(), dtype=np.float64)
        projector = WorldProjector(
            width, height, eye, cam.target, cam.fov, screen_up(cam))
        point = np.array([0.025, 0.0, 0.01], dtype=np.float64)
        qt = projector.project(point)
        assert qt is not None
        clip = mvp @ np.append(point, 1.0)
        ndc = clip[:3] / clip[3]
        gl_x = (float(ndc[0]) * 0.5 + 0.5) * width
        gl_y = (float(ndc[1]) * 0.5 + 0.5) * height
        assert abs((gl_x - 0.5) - qt[0]) < 1.0
        assert abs((height - gl_y - 0.5) - qt[1]) < 1.0
        fov = float(cam.fov)
        aspect = width / height
        near = max(0.001, float(cam.distance) * 0.05)
        far = max(near + 1.0, float(cam.distance) * 20.0)
        proj = sdf_perspective(fov, aspect, near, far)
        expected = 2.0 / math.tan(math.radians(fov) * 0.5)
        assert abs(proj[1, 1] - expected) < 1e-9

    def test_compile_program_non_fallback_matches_main(self):
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import (
            _FRAG_TEMPLATE, apply_frag_template, instrument_leaf_passes,
            instrument_transparent_fraction, specialize_unclipped_frag,
        )
        from kenforma.ui.gl.viewport import KenformaGLViewport
        from tests.test_gl_compiler_loft_polyline import (
            blade_row_part, hub_only_part,
        )

        stub = '\nint sdf_instance_id(vec3 p) { return 0; }\n'

        def main_idle(sdf):
            frag = apply_frag_template(_FRAG_TEMPLATE, {
                'SDF_SCENE': sdf,
                'SDF_INSTANCE_ID_STUB': stub,
                'BRICK_FETCH': BRICK_FETCH_GLSL,
                'FACE_HIGHLIGHT': face_highlight_glsl(),
                'MATERIAL_FETCH': material_fetch_glsl(n_instances=0),
            })
            frag = instrument_leaf_passes(frag, False)
            frag = instrument_transparent_fraction(frag, False)
            return specialize_unclipped_frag(frag)

        parts = (_box_part(), blade_row_part(pattern=False), hub_only_part())
        for part in parts:
            sdf = GlslSdfCompiler().compile(part)
            view = KenformaGLViewport.__new__(KenformaGLViewport)
            view.isValid = lambda: True
            view.makeCurrent = lambda: None
            view.doneCurrent = lambda: None
            view._sdf_glsl = sdf
            view._sdf_glsl_orbit = None
            view._assembly_materials = []
            view._loft_fallback_meshes = None
            view._leaf_pass_debug = False
            view._transparent_fraction_debug = False
            view._shader_builds = 0
            view._release_clip_programs = lambda: None
            captured = []

            def compile_program(_vert, frag):
                captured.append(frag)
                return 1, None

            view._compile_program = compile_program
            KenformaGLViewport._rebuild_shader(view)
            assert captured, part.name
            assert captured[0] == main_idle(sdf)
            assert 'WRITE_FRAG_DEPTH' not in captured[0]

    def test_n_paints_pack_once(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.imported_mesh import (
            ImportedMeshDrawer, pack_call_count, reset_pack_calls,
        )

        reset_pack_calls()
        drawer = ImportedMeshDrawer()
        meshes = ImportedMeshSet(meshes=[_dummy_mesh()])
        for _ in range(5):
            drawer.ensure_packed(meshes)
        assert drawer.pack_count == 1
        assert pack_call_count() == 1

    def test_fallback_stays_out_of_the_id_buffer(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.ui.gl.viewport import KenformaGLViewport

        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._pick_mode = True
        view._loft_fallback_meshes = ImportedMeshSet(meshes=[_dummy_mesh()])
        for name in KenformaGLViewport.READBACK_SCALE_FLAGS:
            setattr(view, name, False)
        view._pick_mode = True
        assert KenformaGLViewport._id_or_debug_pass(view)

        class Boom:
            def draw(self, *a, **k):
                raise AssertionError('fallback drew into the ID buffer')

        view._loft_fallback_drawer = Boom()
        KenformaGLViewport._draw_loft_fallback_meshes(view)

    def test_overlay_order_and_depth_and_clip_pins(self):
        from kenforma.ui.gl.imported_mesh import ImportedMeshDrawer, _FRAG_SRC
        from kenforma.ui.gl.viewport import KenformaGLViewport

        paint = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert paint.find('_draw_loft_fallback_meshes') < paint.find(
            '_draw_imported_meshes')
        assert 'GL_LEQUAL' in paint
        assert 'GL_LEQUAL' in inspect.getsource(ImportedMeshDrawer.draw)
        assert 'uClipPlane' in _FRAG_SRC
        assert 'clip_plane' in inspect.getsource(
            KenformaGLViewport._draw_loft_fallback_meshes)
        assert 'GL_DEPTH_ATTACHMENT' in inspect.getsource(
            KenformaGLViewport._alloc_scale_target)
        assert 'GL_DEPTH_COMPONENT24' in inspect.getsource(
            KenformaGLViewport._alloc_scale_target)

    def test_fit_includes_the_mesh_bbox(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        box = ((0.0, 0.0, 0.0), (0.01, 0.01, 0.01))
        mesh = _dummy_mesh()
        mesh.bbox_si = ((0.10, -0.02, 0.0), (0.20, 0.02, 0.03))
        out = expand_fit_aabb(box, ImportedMeshSet(meshes=[mesh]))
        assert out[0][0] == 0.0
        assert out[1][0] == 0.20
        assert out[0][1] == -0.02

    def test_no_occ_skips_evaluate_on_a_cut_loft(self, monkeypatch):
        monkeypatch.setattr(
            'kenforma.geometry.step_import.occ_available', lambda: False)
        part = cut_guided_pipe()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert loft_rows(compiler.last_undrawn)
        calls = []

        class Boom:
            def __init__(self, *a, **k):
                calls.append('init')

            def evaluate(self):
                calls.append('eval')

        monkeypatch.setattr('kenforma.export.step.FeatureEvaluator', Boom)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        assert calls == []

    def test_rebuilt_notice_and_hub_pins_fail_on_103dea9e(self):
        """103dea9e inject never defines WRITE_FRAG_DEPTH on the real template.

        ``test_viewport_notice_is_visible`` and
        ``test_hub_hides_a_refused_loft_behind_it`` both require that
        define after load. Without it the mesh loses the depth test,
        loft pixels stay the grid, and those rebuilt tests fail.
        """
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.gpu.brick_shader import BRICK_FETCH_GLSL
        from kenforma.gpu.face_highlight import face_highlight_glsl
        from kenforma.gpu.material_texture import material_fetch_glsl
        from kenforma.ui.gl.shaders import _FRAG_TEMPLATE, apply_frag_template
        from kenforma.ui.gl.viewport import KenformaGLViewport

        sdf = GlslSdfCompiler().compile(_box_part())
        src = apply_frag_template(_FRAG_TEMPLATE, {
            'SDF_SCENE': sdf,
            'SDF_INSTANCE_ID_STUB': '\nint sdf_instance_id(vec3 p) { return 0; }\n',
            'BRICK_FETCH': BRICK_FETCH_GLSL,
            'FACE_HIGHLIGHT': face_highlight_glsl(),
            'MATERIAL_FETCH': material_fetch_glsl(n_instances=0),
        })
        assert src.startswith('\n#version')
        old = _inject_103dea9e(src)
        assert '#define WRITE_FRAG_DEPTH 1' not in old
        dummy = ImportedMeshSet(meshes=[_dummy_mesh()])
        view = KenformaGLViewport.__new__(KenformaGLViewport)
        view._loft_fallback_meshes = dummy
        new = KenformaGLViewport._fallback_frag(view, src)
        assert '#define WRITE_FRAG_DEPTH 1' in new
        # The rebuilt notice and hub tests assert this define. The
        # 103dea9e inject is the mutant that makes both fail.
        assert old != new


@pytest.mark.occ
class TestRefusedLoftDrawsAsOccMesh:
    @pytest.fixture(autouse=True)
    def _occ(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core 8.0.1.2 required')

    def test_guided_pipe_analyze_refuses_and_mesh_matches_brep(self):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import copy_solid
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = guided_pipe_loft()
        node = part.get_feature('Reducer')
        reason = analyze(part, node)
        assert isinstance(reason, str)
        assert reason == 'guides are present'

        evaluator = FeatureEvaluator(part, posed=False)
        evaluator.evaluate(use_cache=False)
        seed = evaluator._lookup_seed('Reducer')
        assert seed is not None
        from kenforma.geometry.step_tessellate import tessellate_shape
        brep_mesh = tessellate_shape(copy_solid(seed[0]))

        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert any(item[0] == 'Reducer' for item in compiler.last_undrawn)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.n_triangles > 0
        assert _bbox_span_mm(meshes.meshes[0].bbox_si[0], brep_mesh.bbox_si[0]) < 0.2
        assert _bbox_span_mm(meshes.meshes[0].bbox_si[1], brep_mesh.bbox_si[1]) < 0.2
        xs, ys, zs = zip(*meshes.meshes[0].positions)
        pos_lo, pos_hi = (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))
        assert _bbox_span_mm(pos_lo, (0.015, -0.010, 0.0)) < 0.2
        assert _bbox_span_mm(pos_hi, (0.035, 0.010, 0.020)) < 0.2

        notice = _undrawn_notice_text(
            notice_after_fallback(compiler.last_undrawn, meshes))
        assert 'Not drawn' not in notice
        assert 'Reducer' in notice
        assert 'guides' in notice
        assert MESH_DRAWN_PREFIX in notice

    def test_pattern_circular_copies_the_seed_triangles(self):
        seed_part = guided_pipe_loft()
        compiler = GlslSdfCompiler()
        compiler.compile(seed_part)
        seed_meshes = collect_loft_fallback_meshes(
            seed_part, compiler.last_undrawn)
        seed_tris = seed_meshes.n_triangles
        assert seed_tris > 0

        part = guided_pipe_pattern(count=4)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.n_triangles == seed_tris * 4
        assert len(meshes.meshes) == 4

        seed_center = np.array(_bbox_center(seed_meshes.meshes[0].bbox_si))
        quarters = set()
        for mesh in meshes.meshes:
            center = np.array(_bbox_center(mesh.bbox_si))
            assert max(abs(float(v)) for v in center) < 1.0
            ang = math.atan2(center[1], center[0]) % (2 * math.pi)
            quarters.add(int(round(ang / (0.5 * math.pi))) % 4)
        assert quarters == {0, 1, 2, 3}, (quarters, seed_center)
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item for item in rewritten}
        assert by_name['Copies'][2].startswith(MESH_DRAWN_PREFIX)

    def test_posed_pattern_copy_matches_kernel_placement(self):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.ui.gl.loft_fallback import _gp_trsf_to_si, _world_matrix

        seed_part = guided_pipe_loft()
        compiler = GlslSdfCompiler()
        compiler.compile(seed_part)
        seed = collect_loft_fallback_meshes(seed_part, compiler.last_undrawn)
        seed_center = np.array(_bbox_center(seed.meshes[0].bbox_si))

        part = guided_pipe_pattern(count=4)
        part.set_pose(10 * mm, 0 * mm, 5 * mm)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        evaluator = FeatureEvaluator(part, posed=False)
        evaluator.evaluate()
        _shape, _add, placements = evaluator._flatten_pattern(
            part.get_feature('Copies'))
        expected = []
        for trsf in placements:
            T = _world_matrix(part, _gp_trsf_to_si(trsf))
            hom = T @ np.append(seed_center, 1.0)
            expected.append(hom[:3])
        got = [np.array(_bbox_center(mesh.bbox_si)) for mesh in meshes.meshes]
        assert len(got) == len(expected)
        for center in got:
            dist = min(np.linalg.norm(center - exp) for exp in expected)
            assert dist * 1000.0 < 0.01, dist * 1000.0

    def test_mirror_copies_match_the_notice(self):
        part = guided_pipe_loft()
        part.mirror(part.get_feature('Reducer'), plane=part.YZ_plane, name='Flip')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 2
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Reducer'].startswith(MESH_DRAWN_PREFIX)
        assert by_name['Flip'].startswith(MESH_DRAWN_PREFIX)

    def test_pattern_of_pattern_dedupes_and_labels(self):
        part = guided_pipe_loft()
        part.pattern_circular(
            part.get_feature('Reducer'), axis=part.axis.Z, count=4, name='Ring')
        part.pattern_circular(
            part.get_feature('Ring'), axis=part.axis.Z, count=3, name='Rows')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 12
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Ring'].startswith(MESH_DRAWN_PREFIX)
        assert by_name['Rows'].startswith(MESH_DRAWN_PREFIX)

    def test_pattern_of_pattern_fallback_does_not_evaluate(self, monkeypatch):
        """Fold: unedited loft fallback does not fuse the 12 copies."""
        calls = []

        def boom_eval(self):
            calls.append('eval')
            raise AssertionError('evaluate must not run')

        def boom_fuse(self, *args, **kwargs):
            calls.append('fuse')
            raise AssertionError('_fuse_many must not run')

        monkeypatch.setattr(
            'kenforma.export.step.FeatureEvaluator.evaluate', boom_eval)
        monkeypatch.setattr(
            'kenforma.export.step.FeatureEvaluator._fuse_many', boom_fuse)
        part = guided_pipe_loft()
        part.pattern_circular(
            part.get_feature('Reducer'), axis=part.axis.Z, count=4, name='Ring')
        part.pattern_circular(
            part.get_feature('Ring'), axis=part.axis.Z, count=3, name='Rows')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert calls == []
        assert len(meshes.meshes) == 12

    @pytest.mark.timing
    def test_pattern_of_pattern_fallback_stays_under_budget(self):
        """QA2 M6: always-evaluate was 366 s; seed-only is a few seconds."""
        import time

        part = guided_pipe_loft()
        part.pattern_circular(
            part.get_feature('Reducer'), axis=part.axis.Z, count=4, name='Ring')
        part.pattern_circular(
            part.get_feature('Ring'), axis=part.axis.Z, count=3, name='Rows')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        started = time.perf_counter()
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        elapsed = time.perf_counter() - started
        assert elapsed < 30.0, elapsed
        assert len(meshes.meshes) == 12

    def test_cut_and_booleans_mesh_the_result(self):
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import copy_solid
        from kenforma.geometry.step_tessellate import tessellate_shape
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        pipe = guided_pipe_loft()
        compiler = GlslSdfCompiler()
        compiler.compile(pipe)
        uncut = collect_loft_fallback_meshes(pipe, compiler.last_undrawn)
        assert uncut.n_triangles > 0

        cut = cut_guided_pipe()
        compiler = GlslSdfCompiler()
        compiler.compile(cut)
        cut_meshes = collect_loft_fallback_meshes(cut, compiler.last_undrawn)
        assert cut_meshes.n_triangles > 0
        ev = FeatureEvaluator(cut, posed=False)
        _c, shapes = ev.evaluate(use_cache=False)
        final = tessellate_shape(copy_solid(shapes[0]))
        assert _bbox_span_mm(
            cut_meshes.meshes[0].bbox_si[0], final.bbox_si[0]) < 0.2
        assert _bbox_span_mm(
            cut_meshes.meshes[0].bbox_si[1], final.bbox_si[1]) < 0.2
        seed_mesh = tessellate_shape(copy_solid(ev._lookup_seed('Reducer')[0]))
        assert ev._solid_volume(shapes[0]) < ev._solid_volume(
            ev._lookup_seed('Reducer')[0])
        assert cut_meshes.n_triangles == final.n_triangles
        assert cut_meshes.n_triangles != seed_mesh.n_triangles
        notice = _undrawn_notice_text(
            notice_after_fallback(compiler.last_undrawn, cut_meshes))
        assert 'Not drawn' not in notice
        assert MESH_DRAWN_PREFIX in notice

        diff = difference_block_reducer()
        compiler = GlslSdfCompiler()
        compiler.compile(diff)
        diff_meshes = collect_loft_fallback_meshes(diff, compiler.last_undrawn)
        assert diff_meshes.n_triangles > 0
        ev = FeatureEvaluator(diff, posed=False)
        ev.evaluate(use_cache=False)
        pocket = tessellate_shape(copy_solid(ev._lookup_seed('Pocket')[0]))
        reducer = tessellate_shape(copy_solid(ev._lookup_seed('Reducer')[0]))
        block = tessellate_shape(copy_solid(ev._lookup_seed('Block')[0]))
        assert _bbox_span_mm(
            diff_meshes.meshes[0].bbox_si[0], pocket.bbox_si[0]) < 0.2
        assert _bbox_span_mm(
            diff_meshes.meshes[0].bbox_si[1], pocket.bbox_si[1]) < 0.2
        assert _bbox_span_mm(
            diff_meshes.meshes[0].bbox_si[0], reducer.bbox_si[0]) > 5.0
        assert diff_meshes.n_triangles == pocket.n_triangles
        assert diff_meshes.n_triangles != block.n_triangles
        assert ev._solid_volume(ev._lookup_seed('Pocket')[0]) < ev._solid_volume(
            ev._lookup_seed('Block')[0])
        assert getattr(diff_meshes, 'replace_sdf', False)
        assert notice_after_fallback(
            compiler.last_undrawn, diff_meshes)[0][2].startswith(
            MESH_DRAWN_PREFIX)

        inter = intersection_block_reducer()
        compiler = GlslSdfCompiler()
        compiler.compile(inter)
        inter_meshes = collect_loft_fallback_meshes(
            inter, compiler.last_undrawn)
        assert inter_meshes.n_triangles > 0
        ev = FeatureEvaluator(inter, posed=False)
        ev.evaluate(use_cache=False)
        keep = tessellate_shape(copy_solid(ev._lookup_seed('Keep')[0]))
        block = tessellate_shape(copy_solid(ev._lookup_seed('Block')[0]))
        assert _bbox_span_mm(
            inter_meshes.meshes[0].bbox_si[0], keep.bbox_si[0]) < 0.2
        assert _bbox_span_mm(
            inter_meshes.meshes[0].bbox_si[1], keep.bbox_si[1]) < 0.2
        span_keep = max(
            abs(a - b) for a, b in zip(keep.bbox_si[1], keep.bbox_si[0]))
        span_block = max(
            abs(a - b) for a, b in zip(block.bbox_si[1], block.bbox_si[0]))
        assert span_keep < span_block
        assert getattr(inter_meshes, 'replace_sdf', False)
        # 103dea9e meshed the Reducer seed and left Block in the SDF.
        # replace_sdf is what makes the viewport draw only the overlap.
        keep_vol = ev._solid_volume(ev._lookup_seed('Keep')[0])
        block_vol = ev._solid_volume(ev._lookup_seed('Block')[0])
        assert keep_vol < block_vol
        from kenforma.ui.gl.loft_fallback import empty_sdf_glsl
        from kenforma.ui.gl.viewport import KenformaGLViewport
        load = inspect.getsource(KenformaGLViewport.load_part)
        assert 'empty_sdf_glsl' in load
        assert 'replace_sdf' in load
        assert '1e9' in empty_sdf_glsl()

    def _assert_four_blade_copies(self, meshes):
        assert len(meshes.meshes) == 4
        quarters = set()
        for mesh in meshes.meshes:
            center = np.array(_bbox_center(mesh.bbox_si))
            ang = math.atan2(center[1], center[0]) % (2 * math.pi)
            quarters.add(int(round(ang / (0.5 * math.pi))) % 4)
        assert quarters == {0, 1, 2, 3}, quarters

    def test_patterned_refused_loft_without_bore_keeps_four_copies(self):
        part = hub_patterned_guided_blades(bore=False)
        assert loft_reaches_final(part, 'Blade')
        reason = analyze(part, part.get_feature('Blade'))
        assert isinstance(reason, str)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert any(item[0] == 'Blade' for item in compiler.last_undrawn)
        assert all(item[0] != 'Hub' for item in compiler.last_undrawn)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        self._assert_four_blade_copies(meshes)
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Copies'].startswith(MESH_DRAWN_PREFIX)

    def test_patterned_refused_loft_with_later_bore_keeps_four_copies(self):
        """#3352: a later hub bore must not drop the three patterned copies.

        Fails at 039f493b (one identity mesh) and passes once the cut
        seed is placed at every pattern copy.
        """
        part = hub_patterned_guided_blades(bore=True)
        assert not loft_reaches_final(part, 'Blade')
        reason = analyze(part, part.get_feature('Blade'))
        assert isinstance(reason, str)
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        assert any(item[0] == 'Blade' for item in compiler.last_undrawn)
        assert all(item[0] != 'Hub' for item in compiler.last_undrawn)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        self._assert_four_blade_copies(meshes)
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Copies'].startswith(MESH_DRAWN_PREFIX)

    def test_off_axis_hole_does_not_stamp_every_pattern_copy(self, monkeypatch):
        """#3367 GPU C1: an off-axis hole is on the +Y copy only.

        Fails on cb2e1a6c: ``_cut_seed`` at identity is stamped at
        every placement. Fails if later cut tools are dropped (QA2
        M7): +Y then matches the uncut ``tools=[]`` reference.
        """
        from kenforma.ui.gl import loft_fallback as lf

        part = off_axis_hole_one_guided_blade()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        monkeypatch.setattr(lf, '_later_cut_tools', lambda *a, **k: [])
        uncut = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 4
        assert len(uncut.meshes) == 4
        cut_by_q = {_mesh_quarter(mesh): mesh for mesh in meshes.meshes}
        uncut_by_q = {
            _mesh_quarter(mesh): mesh.n_triangles for mesh in uncut.meshes}
        assert set(cut_by_q) == {0, 1, 2, 3}
        assert cut_by_q[1].n_triangles != uncut_by_q[1]
        for quarter in (0, 2, 3):
            assert cut_by_q[quarter].n_triangles == uncut_by_q[quarter]
        center = np.array(_bbox_center(cut_by_q[1].bbox_si))
        assert center[1] > abs(center[0])

    def test_failed_per_copy_cut_omits_copy_and_names_placement(
            self, monkeypatch):
        """#3380: a raising cut is Not drawn, never an uncut mesh."""
        from kenforma.ui.gl import loft_fallback as lf
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = off_axis_hole_one_guided_blade()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        orig = lf._cut_placed_copies

        def wrapped(evaluator, seed, part_, loft_name):
            real = evaluator._cut
            seen = {'n': 0}

            def boom(current, tool):
                seen['n'] += 1
                if seen['n'] == 1:
                    raise RuntimeError('cut probe')
                return real(current, tool)

            evaluator._cut = boom
            return orig(evaluator, seed, part_, loft_name)

        monkeypatch.setattr(lf, '_cut_placed_copies', wrapped)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 3
        for mesh in meshes.meshes:
            center = np.array(_bbox_center(mesh.bbox_si))
            assert not (center[1] > abs(center[0])), center
        assert ('Blade', 0) in list(meshes.cut_failures)
        text = _undrawn_notice_text(
            notice_after_fallback(compiler.last_undrawn, meshes))
        assert 'Not drawn' in text
        assert 'placement 0' in text

    def test_failed_later_cut_tool_names_the_cut_and_does_not_draw_uncut(self):
        """#3372 S5: refused later cut is named; no copy is silently uncut."""
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = patterned_guided_blades_with_refused_sink()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert list(meshes.meshes) == []
        assert ('Blade', 'Sink') in list(meshes.cut_tool_failures)
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        assert by_name['Blade'] == 'later cut Sink failed'
        line = 'Not drawn: Blade (loft): later cut Sink failed'
        assert _notice_line('Blade', 'loft', by_name['Blade']) == line
        assert line in _undrawn_notice_text(rewritten).split('\n')

    def test_failed_placement_0_banner_lists_are_disjoint(self, monkeypatch):
        """#3372 S6: placement 0 is in exactly one banner list."""
        from kenforma.ui.gl import loft_fallback as lf
        from kenforma.ui.gl.viewport import _undrawn_notice_text

        part = off_axis_hole_one_guided_blade()
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        orig = lf._cut_placed_copies

        def wrapped(evaluator, seed, part_, loft_name):
            real = evaluator._cut
            seen = {'n': 0}

            def boom(current, tool):
                seen['n'] += 1
                if seen['n'] == 1:
                    raise RuntimeError('cut probe')
                return real(current, tool)

            evaluator._cut = boom
            return orig(evaluator, seed, part_, loft_name)

        monkeypatch.setattr(lf, '_cut_placed_copies', wrapped)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        rewritten = notice_after_fallback(compiler.last_undrawn, meshes)
        by_name = {item[0]: item[2] for item in rewritten}
        drawn, not_drawn = _banner_lists(rewritten)
        assert set(drawn).isdisjoint(set(not_drawn))
        assert by_name['Blade'] == (
            f'{MESH_DRAWN_PREFIX} (guides are present)')
        assert by_name['Blade.instance_0'] == (
            'per-copy cut failed at placement 0')
        assert [n for n in not_drawn if n.endswith('.instance_0')] == [
            'Blade.instance_0']
        assert 'Blade' not in not_drawn
        line = (
            'Not drawn: Blade.instance_0 (loft): '
            'per-copy cut failed at placement 0')
        assert _notice_line(
            'Blade.instance_0', 'loft', by_name['Blade.instance_0']) == line
        assert line in _undrawn_notice_text(rewritten).split('\n')

    def test_cut_revolve_groove_cuts_patterned_blades(self, monkeypatch):
        """#3387 KR-A B1: hollow revolve is applied, not silently uncut."""
        from kenforma.ui.gl import loft_fallback as lf

        part = patterned_guided_blades_with_cut_revolve()
        groove = part.get_feature('Groove')
        assert groove.kind == 'revolve'
        assert groove.params.get('hollow') is True
        assert not loft_reaches_final(part, 'Blade')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        monkeypatch.setattr(lf, '_later_cut_tools', lambda *a, **k: [])
        uncut = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 4
        assert len(uncut.meshes) == 4
        assert list(meshes.cut_tool_failures) == []
        assert meshes.n_triangles != uncut.n_triangles

    def test_cut_sweep_slot_cuts_one_patterned_blade(self, monkeypatch):
        """#3387 KR-A B1: hollow sweep is applied, not silently uncut."""
        from kenforma.ui.gl import loft_fallback as lf

        part = patterned_guided_blades_with_cut_sweep()
        slot = part.get_feature('Slot')
        assert slot.kind == 'sweep'
        assert slot.params.get('hollow') is True
        assert not loft_reaches_final(part, 'Blade')
        compiler = GlslSdfCompiler()
        compiler.compile(part)
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        monkeypatch.setattr(lf, '_later_cut_tools', lambda *a, **k: [])
        uncut = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert len(meshes.meshes) == 4
        assert len(uncut.meshes) == 4
        assert list(meshes.cut_tool_failures) == []
        cut_by_q = {_mesh_quarter(mesh): mesh for mesh in meshes.meshes}
        uncut_by_q = {
            _mesh_quarter(mesh): mesh.n_triangles for mesh in uncut.meshes}
        assert set(cut_by_q) == {0, 1, 2, 3}
        assert cut_by_q[1].n_triangles != uncut_by_q[1]
        for quarter in (0, 2, 3):
            assert cut_by_q[quarter].n_triangles == uncut_by_q[quarter]

    def test_accepted_yz_blade_keeps_empty_fallback(self):
        from tests.test_gl_compiler_loft_polyline import blade_row_part

        part = blade_row_part(pattern=False)
        compiler = GlslSdfCompiler()
        glsl = compiler.compile(part)
        assert loft_rows(compiler.last_undrawn) == []
        meshes = collect_loft_fallback_meshes(part, compiler.last_undrawn)
        assert meshes.is_empty()
        assert 'WRITE_FRAG_DEPTH' not in glsl
