"""
tests/test_insert_context.py
============================
Kernel: ``Assembly.insert(..., context=)``, host-face resolve, R1
placement copy, cycle / K3 / N3 / N4 / R2 refusals, memo key, K2
digest line.

Exact refusal sentences are asserted with ``==``. Refusals write
nothing (no new instance).

Run with:
    QT_QPA_PLATFORM=offscreen pytest tests/test_insert_context.py -v
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    ContextHandle,
    _unit_token,
    format_set_pose_source,
    host_solved_placement,
    pose_frame,
)
from kenforma.export.step import FeatureBuildError
from kenforma.geometry.brep_cache import brep_reuse_key
from kenforma.geometry.face import FaceStatus
from kenforma.geometry.face_frame import FaceFrame, named_face_frame
from kenforma.geometry.hashing import (
    GEOMETRY_HASH_VERSION,
    GeometryHashError,
    part_geometry_hash,
)
from kenforma.geometry.registry import FaceNotActiveError
from kenforma.geometry.sketch_frame import (
    sketch_frame_from_face,
    sketch_plane_frame,
)
from kenforma.part import Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch, meter, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'

HOUSING = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Housing', units=units, material=Material.aluminum())
ox = {ox}

@part.sketch(part.XY_plane, name='BossSketch')
def boss(sk):
    sk.polyline([(ox, 0 * mm), (ox + 40 * mm, 0 * mm),
                 (ox + 40 * mm, 40 * mm), (ox, 40 * mm)], name='r')
    return sk

part.extrude(boss, depth=10 * mm, name='Boss1')
"""

HOUSING_HOLE = HOUSING + """
@part.sketch(part.XY_plane, name='HoleSketch')
def hole(sk):
    c = sk.point(20 * mm, 20 * mm, name='C')
    sk.circle(c, 5 * mm, name='c')
    return sk

part.cut_extrude(hole, depth=10 * mm, name='Cut1')
"""

HOUSING_WITH_PAD = HOUSING + """
@part.sketch(part.XY_plane, name='PadSketch')
def pad(sk):
    sk.polyline([(50 * mm, 0 * mm), (90 * mm, 0 * mm),
                 (90 * mm, 40 * mm), (50 * mm, 40 * mm)], name='p')
    return sk

part.extrude(pad, depth=5 * mm, name='Pad1')
"""

RIBS = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Housing', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='Pad0')
def pad0(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
    return sk

@part.sketch(part.XY_plane, name='Pad1')
def pad1(sk):
    sk.polyline([(20 * mm, 0 * mm), (30 * mm, 0 * mm),
                 (30 * mm, 10 * mm), (20 * mm, 10 * mm)], name='p')
    return sk

part.extrude(pad0, depth=5 * mm, name='Rib')
part.extrude(pad1, depth=50 * mm, name='Rib')
"""

BLANK = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='cover', units=units, material=Material.aluminum())
"""

COVER = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='cover', units=units, material=Material.aluminum())

@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))
def Sketch1(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)], name='r')
    return sk

part.extrude(Sketch1, depth=2 * mm, name='Cover')
"""

PARAM_COVER = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='cover', units=units, material=Material.aluminum())
side = parameters['side']

@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))
def Sketch1(sk):
    sk.polyline([(0 * mm, 0 * mm), (side, 0 * mm),
                 (side, side), (0 * mm, side)], name='r')
    return sk

part.extrude(Sketch1, depth=2 * mm, name='Cover')
"""

CHILD_BOSS = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='cover', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='Own')
def own(sk):
    sk.polyline([(0 * mm, 0 * mm), (8 * mm, 0 * mm),
                 (8 * mm, 8 * mm), (0 * mm, 8 * mm)], name='r')
    return sk

part.extrude(own, depth=3 * mm, name='Boss1')

@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))
def Sketch1(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)], name='r')
    return sk

part.extrude(Sketch1, depth=2 * mm, name='Cover')
"""

N4_RIB = (
    'Rib names more than one feature on housing_1. It rebinds if another '
    'Rib is added before it. Bind a named face, not a repeated name.'
)


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return path


def _assembly(tmp_path: Path) -> Assembly:
    return Assembly(name='topdown', units=_units(), base_path=tmp_path)


def _housing(tmp_path: Path, ox='0 * mm', hole=False) -> Assembly:
    src = HOUSING_HOLE if hole else HOUSING
    _write(tmp_path, 'housing.kenforma', src.format(ox=ox))
    _write(tmp_path, 'cover.kenforma', COVER)
    _write(tmp_path, 'blank.kenforma', BLANK)
    asm = _assembly(tmp_path)
    asm.insert('housing.kenforma', name='housing_1')
    return asm


def _count_runs(monkeypatch):
    calls = []
    real = KenformaRunner._run_body

    def wrapped(self, file_path, **kwargs):
        calls.append(Path(str(file_path)).name)
        return real(self, file_path, **kwargs)

    monkeypatch.setattr(KenformaRunner, '_run_body', wrapped)
    return calls


def _world_axes(transform, origin, normal, x_axis):
    R = np.asarray(transform, float)[:3, :3]
    t = np.asarray(transform, float)[:3, 3]
    return (
        R @ np.asarray(origin, float) + t,
        R @ np.asarray(normal, float),
        R @ np.asarray(x_axis, float),
    )


def _part_set_pose_on_main() -> bool:
    return hasattr(Part, 'set_pose')


def _mark_solved(asm: Assembly) -> None:
    asm.solve()


# ── context= injects handles ─────────────────────────────────────────────────


class TestContextInjectsHandles:

    def test_insert_injects_a_context_handle(self, tmp_path):
        asm = _housing(tmp_path)
        cover = asm.insert(
            'cover.kenforma',
            name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert cover.part is not None
        sketch = next(n for n in cover.part._features if n.kind == 'sketch')
        plane = sketch.params['plane_obj']
        assert plane.source_kind == 'host'
        assert plane.source_instance == 'housing_1'
        assert plane.source_id == 'Boss1.top'
        assert plane.source_face is None
        assert sketch.source_kind == 'host'

    def test_plane_from_face_requires_name(self, tmp_path):
        asm = _housing(tmp_path)
        handle = ContextHandle(
            'housing_1', 'Boss1.top', 'face',
            host=asm._instances[0].part,
            host_part_name='Housing',
        )
        child = Part(name='cover', units=_units())
        with pytest.raises(ValueError, match='name='):
            child.plane_from_face(handle)

    def test_pose_frame_is_identity_while_part_set_pose_is_absent(self, tmp_path):
        if _part_set_pose_on_main():
            pytest.skip('Part.set_pose is on main; identity map does not apply')
        asm = _housing(tmp_path)
        host = asm._instances[0].part
        frame = named_face_frame(host, 'Boss1.top')
        assert pose_frame(host, frame) is frame


# ── memo key ─────────────────────────────────────────────────────────────────


class TestMemoKey:

    def test_host_sha256_change_misses(self, tmp_path, monkeypatch):
        calls = _count_runs(monkeypatch)
        asm = _housing(tmp_path)
        asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='4 * mm'))
        other = _assembly(tmp_path)
        other.insert('housing.kenforma', name='housing_1')
        other.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert calls.count('cover.kenforma') == 2

    def test_host_parameters_change_misses(self, tmp_path, monkeypatch):
        _write(tmp_path, 'housing.kenforma', """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Housing', units=units, material=Material.aluminum())
side = parameters['side']

@part.sketch(part.XY_plane, name='BossSketch')
def boss(sk):
    sk.polyline([(0 * mm, 0 * mm), (side, 0 * mm),
                 (side, side), (0 * mm, side)], name='r')
    return sk

part.extrude(boss, depth=10 * mm, name='Boss1')
""")
        _write(tmp_path, 'cover.kenforma', COVER)
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1',
                   parameters={'side': 40 * mm})
        asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        asm.insert('housing.kenforma', name='housing_2',
                   parameters={'side': 50 * mm})
        asm.insert(
            'cover.kenforma', name='cover_2',
            context={'sketch_plane': ('housing_2', 'Boss1.top', 'face')},
        )
        assert calls.count('cover.kenforma') == 2

    def test_chained_host_change_misses(self, tmp_path, monkeypatch):
        calls = _count_runs(monkeypatch)
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'cover.kenforma', COVER)
        _write(tmp_path, 'gasket.kenforma', COVER)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        asm.insert(
            'gasket.kenforma', name='gasket_1',
            context={'sketch_plane': ('cover_1', 'Cover.top', 'face')},
        )
        first = calls.count('gasket.kenforma')
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='6 * mm'))
        other = _assembly(tmp_path)
        other.insert('housing.kenforma', name='housing_1')
        other.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        other.insert(
            'gasket.kenforma', name='gasket_1',
            context={'sketch_plane': ('cover_1', 'Cover.top', 'face')},
        )
        assert calls.count('gasket.kenforma') == first + 1

    def test_same_instance_name_in_a_second_assembly_is_a_different_host(
            self, tmp_path, monkeypatch):
        calls = _count_runs(monkeypatch)
        a = tmp_path / 'a'
        b = tmp_path / 'b'
        a.mkdir()
        b.mkdir()
        _write(a, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(b, 'housing.kenforma', HOUSING.format(ox='8 * mm'))
        _write(a, 'cover.kenforma', COVER)
        _write(b, 'cover.kenforma', COVER)
        asm_a = _assembly(a)
        asm_a.insert('housing.kenforma', name='housing_1')
        asm_a.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        asm_b = _assembly(b)
        asm_b.insert('housing.kenforma', name='housing_1')
        asm_b.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert calls.count('cover.kenforma') == 2

    def test_unrelated_instance_change_hits(self, tmp_path, monkeypatch):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'cover.kenforma', COVER)
        _write(tmp_path, 'blank.kenforma', BLANK)
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        asm.insert('blank.kenforma', name='spacer_1')
        asm.insert(
            'cover.kenforma', name='cover_2',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert calls.count('cover.kenforma') == 1


# ── broken references ────────────────────────────────────────────────────────


class TestBrokenReferences:

    def test_missing_name_raises_instance_part_face(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.missing', 'face')},
            )
        assert str(exc.value) == "housing_1 (Housing) has no face Boss1.missing."
        assert asm.n_instances == 1

    def test_cylinder_refused_with_instance_and_part_prefix(self, tmp_path):
        asm = _housing(tmp_path, hole=True)
        with pytest.raises(FeatureBuildError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Cut1.wall', 'face')},
            )
        assert str(exc.value) == (
            'housing_1 (Housing): Cut1.wall is a cylinder, not a plane. '
            'A sketch has to sit on a planar face — a cylinder has an '
            'axis, not a plane.'
        )
        assert asm.n_instances == 1


# ── standalone / hidden ──────────────────────────────────────────────────────


class TestStandaloneAndHidden:

    def test_standalone_refusal(self, tmp_path):
        _write(tmp_path, 'cover.kenforma', COVER)
        result = KenformaRunner().run(str(tmp_path / 'cover.kenforma'))
        assert result.errors == [
            'This part was authored in an assembly. '
            'Open the assembly to rebuild it.'
        ]
        assert not result.exception
        assert 'Traceback' not in (result.exception or '')
        assert 'NameError' not in (result.exception or '')
        assert not any(
            e.startswith('Execution error:') for e in result.errors
        )

    def test_hidden_host_still_resolves(self, tmp_path):
        asm = _housing(tmp_path)
        asm._instances[0]._hidden = True
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert cover.part is not None

    def test_transparent_host_still_resolves(self, tmp_path):
        asm = _housing(tmp_path)
        asm._instances[0]._transparency = 0.25
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert cover.part is not None


# ── cycle rule ───────────────────────────────────────────────────────────────


class TestCycleRule:

    def test_host_not_yet_in_instances(self, tmp_path):
        _write(tmp_path, 'cover.kenforma', BLANK)
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        asm = _assembly(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'cover.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
            )
        assert str(exc.value) == (
            'cover_1 cannot bind housing_1: housing_1 is not inserted '
            'above cover_1. The host insert must precede the child.'
        )
        assert asm.n_instances == 0

    def test_self_bind(self, tmp_path):
        _write(tmp_path, 'cover.kenforma', BLANK)
        asm = _assembly(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'cover.kenforma', name='cover_1',
                context={'sketch_plane': ('cover_1', 'Boss1.top', 'face')},
            )
        assert str(exc.value) == (
            'cover_1 cannot bind itself. '
            'The host insert must precede the child.'
        )
        assert asm.n_instances == 0

    def test_self_bind_is_checked_before_not_inserted_above(self, tmp_path):
        _write(tmp_path, 'cover.kenforma', BLANK)
        asm = _assembly(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'cover.kenforma', name='cover_1',
                context={'sketch_plane': ('cover_1', 'Boss1.top', 'face')},
            )
        assert 'cannot bind itself' in str(exc.value)
        assert 'not inserted above' not in str(exc.value)


# ── K3 / N3 / N4 / L1 ────────────────────────────────────────────────────────


class TestUnstableNames:

    def test_canonical_plus_z(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', '+Z', 'face')},
            )
        assert str(exc.value) == (
            '+Z is the bounding-box face. Bind a named face '
            '(Boss1.top), not a canonical direction.'
        )
        assert asm.n_instances == 1

    def test_occ_n(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.occ_2', 'face')},
            )
        assert str(exc.value) == (
            'Boss1.occ_2 is an occurrence index. It renumbers when the '
            'host changes. Bind a named face, not occ_N.'
        )
        assert asm.n_instances == 1

    def test_any_edge(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={
                    'sketch_plane': ('housing_1', 'Boss1.top.edge_0', 'face'),
                },
            )
        assert str(exc.value) == (
            'Edges cannot be bound yet: every edge id is a list index.'
        )
        assert asm.n_instances == 1

    def test_axis_kind_has_its_own_sentence(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Z', 'axis')},
            )
        assert str(exc.value) == (
            'axis cannot be bound yet: bind a named face or a datum plane.'
        )
        assert asm.n_instances == 1

    def test_two_rib_features_refuse_the_stem(self, tmp_path):
        _write(tmp_path, 'housing.kenforma', RIBS)
        _write(tmp_path, 'blank.kenforma', BLANK)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Rib', 'face')},
            )
        assert str(exc.value) == N4_RIB
        assert asm.n_instances == 1

    def test_boss1_side_n_is_allowed(self, tmp_path):
        asm = _housing(tmp_path)
        before = asm.n_instances
        try:
            asm.insert(
                'cover.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.side_0', 'face')},
            )
        except (KeyError, ValueError, FeatureBuildError) as exc:
            text = str(exc)
            assert 'Edges cannot be bound yet' not in text
            assert 'occurrence index' not in text
            assert 'repeated name' not in text
            assert 'bounding-box face' not in text
        else:
            assert asm.n_instances == before + 1


# ── parameters beside context ────────────────────────────────────────────────


class TestParametersBesideContext:

    def test_parameters_still_work_beside_context(self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'cover.kenforma', PARAM_COVER)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            parameters={'side': 16 * mm},
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert cover.part is not None
        sketch = next(n for n in cover.part._features if n.kind == 'sketch')
        assert sketch.source_kind == 'host'


# ── K2 hash / cache ──────────────────────────────────────────────────────────


class TestHashAndCache:

    def test_sideways_host_move_changes_child_hash_and_misses_reuse(
            self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'cover.kenforma', COVER)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        first = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        hash_a = part_geometry_hash(first.part)
        key_a = brep_reuse_key(first.part)

        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='5 * mm'))
        other = _assembly(tmp_path)
        other.insert('housing.kenforma', name='housing_1')
        second = other.insert(
            'cover.kenforma', name='cover_2',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        hash_b = part_geometry_hash(second.part)
        key_b = brep_reuse_key(second.part)
        assert hash_a != hash_b
        assert key_a != key_b

    def test_two_children_on_different_host_frames_do_not_share_a_cache_entry(
            self, tmp_path):
        _write(tmp_path, 'left.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'right.kenforma', HOUSING.format(ox='7 * mm'))
        _write(tmp_path, 'cover.kenforma', COVER)
        asm = _assembly(tmp_path)
        asm.insert('left.kenforma', name='housing_1')
        asm.insert('right.kenforma', name='base_1')
        a = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        b = asm.insert(
            'cover.kenforma', name='cover_2',
            context={'sketch_plane': ('base_1', 'Boss1.top', 'face')},
        )
        assert part_geometry_hash(a.part) != part_geometry_hash(b.part)
        assert brep_reuse_key(a.part) != brep_reuse_key(b.part)

    def test_host_geometry_hash_error_makes_child_uncacheable(
            self, tmp_path, monkeypatch):
        asm = _housing(tmp_path)
        host = asm._instances[0].part
        real = part_geometry_hash

        def wrapped(part):
            if part is host or getattr(part, 'name', None) == 'Housing':
                raise GeometryHashError('host is broken')
            return real(part)

        monkeypatch.setattr(
            'kenforma.geometry.hashing.part_geometry_hash', wrapped,
        )
        monkeypatch.setattr(
            'kenforma.assembly.part_geometry_hash', wrapped, raising=False,
        )
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert cover.part is not None
        assert getattr(cover.part, '_host_geometry_uncacheable', False)
        assert brep_reuse_key(cover.part) is None

    def test_example_hashes_parity(self):
        from tests.test_geometry_hash import EXAMPLE_HASHES

        assert GEOMETRY_HASH_VERSION == 1
        assert len(EXAMPLE_HASHES) == 69  # + variable_radius_fillet (G3/G8)
        bracket = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        assert part_geometry_hash(bracket) == EXAMPLE_HASHES['bracket']

    def test_a_part_with_no_host_context_hashes_as_today(self, tmp_path):
        from tests.test_geometry_hash import EXAMPLE_HASHES

        _write(tmp_path, 'blank.kenforma', BLANK)
        asm = _assembly(tmp_path)
        inst = asm.insert('blank.kenforma', name='cover_1')
        # No host source kind: ordinary hash path. Version pin holds.
        assert GEOMETRY_HASH_VERSION == 1
        assert part_geometry_hash(inst.part).startswith('sha256:')
        assert len(EXAMPLE_HASHES) == 69  # + variable_radius_fillet (G3/G8)


# ── K4 source kind ───────────────────────────────────────────────────────────


class TestSourceKind:

    def test_suppressing_the_childs_own_boss1_does_not_skip_the_host_sketch(
            self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'cover.kenforma', CHILD_BOSS)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        cover.part.suppress('Boss1')
        names = [n.name for n in cover.part.active_features]
        assert 'Sketch1' in names
        assert 'Cover' in names


# ── R1 placement ─────────────────────────────────────────────────────────────


class TestPlacementCopy:

    def test_non_round_host_pose_world_frame_and_repr_float(self, tmp_path):
        asm = _housing(tmp_path)
        housing = asm._instances[0]
        housing.set_pose(
            0.0123456789 * 1000 * mm, 0.003 * 1000 * mm, 0.004 * 1000 * mm,
            11.1 * degree, 22.2 * degree, 37.123456789 * degree,
        )
        _mark_solved(asm)
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        copied = host_solved_placement(asm, 'housing_1')
        src = format_set_pose_source('cover_1', copied, asm._units)
        assert src is not None
        assert '12.3456789' in src
        assert '37.123456789' in src
        assert '* degree' in src
        assert '12.3457 *' not in src
        assert '37.1235 *' not in src
        exec(src, {'cover_1': cover, 'mm': mm, 'degree': degree})
        assert cover.transform == pytest.approx(copied, abs=1e-9)

        sketch = next(n for n in cover.part._features if n.kind == 'sketch')
        frame = sketch.params['plane_obj'].frame
        host_sk = sketch_frame_from_face(
            pose_frame(housing.part, named_face_frame(housing.part, 'Boss1.top')),
        )
        co, cn, cx = _world_axes(
            cover.transform, frame.origin, frame.normal, frame.ax_x,
        )
        ho, hn, hx = _world_axes(
            housing.transform, host_sk.origin, host_sk.normal, host_sk.ax_x,
        )
        assert co == pytest.approx(ho, abs=1e-9)
        assert cn == pytest.approx(hn, abs=1e-9)
        assert cx == pytest.approx(hx, abs=1e-9)

        before = np.array(cover.transform, dtype=np.float64, copy=True)
        src_before = src
        housing.set_pose(
            20 * mm, 0.0 * mm, 0.0 * mm,
            0.0 * degree, 0.0 * degree, 10 * degree,
        )
        assert src == src_before
        assert cover.transform == pytest.approx(before, abs=1e-12)

    def test_identity_host_omits_set_pose(self, tmp_path):
        asm = _housing(tmp_path)
        _mark_solved(asm)
        T = host_solved_placement(asm, 'housing_1')
        assert format_set_pose_source('cover_1', T, asm._units) is None

    def test_second_host_refuses(self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'base.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'blank.kenforma', BLANK)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        asm.insert('base.kenforma', name='base_1')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={
                    'sketch_plane': ('housing_1', 'Boss1.top', 'face'),
                    'other': ('base_1', 'Boss1.top', 'face'),
                },
            )
        assert str(exc.value) == (
            'cover_1 binds housing_1 and base_1. Bind one host per new part.'
        )
        assert asm.n_instances == 2

    def test_dirty_buffer_refuses(self, tmp_path):
        asm = _housing(tmp_path)
        _mark_solved(asm)
        with pytest.raises(ValueError) as exc:
            host_solved_placement(asm, 'housing_1', dirty=True)
        assert str(exc.value) == (
            'Run the assembly first, then insert a new part on housing_1.'
        )

    def test_never_run_refuses_as_dirty(self, tmp_path):
        asm = _housing(tmp_path)
        with pytest.raises(ValueError) as exc:
            host_solved_placement(asm, 'housing_1')
        assert str(exc.value) == (
            'Run the assembly first, then insert a new part on housing_1.'
        )

    def test_unsolved_host_refuses(self, tmp_path):
        asm = _housing(tmp_path)
        _mark_solved(asm)

        class _Failed:
            converged = False
            cancelled = False

        asm._last_solve = _Failed()
        with pytest.raises(ValueError) as exc:
            host_solved_placement(asm, 'housing_1')
        assert str(exc.value) == (
            'housing_1 is not solved (the mate solver did not converge). '
            'Fix the mates, then insert a new part on it.'
        )

    def test_solver_error_refuses_unsolved_not_dirty(self, tmp_path, monkeypatch):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'topdown.kenforma', """
from kenforma.units import UnitSystem, mm, degree
from kenforma.assembly import Assembly

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='topdown', units=units)
assembly.insert('housing.kenforma', name='housing_1')
""")

        def _boom(*_args, **_kwargs):
            raise np.linalg.LinAlgError('singular Jacobian')

        monkeypatch.setattr('kenforma.runner.solve_assembly', _boom)
        result = KenformaRunner().run(str(tmp_path / 'topdown.kenforma'))
        assert result.assembly is not None
        assert result.assembly._last_solve_error is True
        assert result.assembly._last_solve is None
        with pytest.raises(ValueError) as exc:
            host_solved_placement(result.assembly, 'housing_1')
        assert str(exc.value) == (
            'housing_1 is not solved (the mate solver did not converge). '
            'Fix the mates, then insert a new part on it.'
        )
        never_dir = tmp_path / 'never'
        never_dir.mkdir()
        never_run = _housing(never_dir)
        with pytest.raises(ValueError) as dirty_exc:
            host_solved_placement(never_run, 'housing_1')
        assert str(dirty_exc.value) == (
            'Run the assembly first, then insert a new part on housing_1.'
        )

    def test_emitted_set_pose_execs_in_inch_and_metre(self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING.format(ox='0 * mm'))
        _write(tmp_path, 'blank.kenforma', BLANK)
        cases = (
            (UnitSystem('inch', 'degree'), inch, 'inch'),
            (UnitSystem('meter', 'degree'), meter, 'meter'),
        )
        for units, length, token in cases:
            asm = Assembly(name='topdown', units=units, base_path=tmp_path)
            housing = asm.insert('housing.kenforma', name='housing_1')
            housing.set_pose(
                0.5 * length, 0.1 * length, 0.2 * length,
                10.0 * degree, 20.0 * degree, 30.0 * degree,
            )
            _mark_solved(asm)
            copied = host_solved_placement(asm, 'housing_1')
            src = format_set_pose_source('probe_1', copied, asm._units)
            assert src is not None
            assert f'* {token}' in src
            assert not re.search(r'\* in\b', src)
            assert not re.search(r'\* m\b', src)
            probe = asm.insert('blank.kenforma', name=f'probe_{token}')
            exec(
                src,
                {
                    'probe_1': probe,
                    'inch': inch,
                    'meter': meter,
                    'degree': degree,
                },
            )
            assert probe.transform == pytest.approx(copied, abs=1e-9)

    def test_unit_token_refuses_non_export(self):
        class _Fake:
            name = 'furlong'

            def __str__(self):
                return 'furlong'

        with pytest.raises(ValueError, match='not a kenforma.units export'):
            _unit_token(_Fake())

    def test_insert_has_no_pose_keyword(self):
        import inspect
        assert 'pose' not in inspect.signature(Assembly.insert).parameters
        assert 'context' in inspect.signature(Assembly.insert).parameters

    @pytest.mark.parametrize(
        'rx_deg, ry_deg, rz_deg',
        (
            (0.0, 89.999999, 0.0),
            (0.0, 90.0, 0.0),
            (-170.0, 89.9999997, 170.0),
            (-170.0, -89.9999997, 170.0),
        ),
    )
    def test_near_gimbal_ry_reproduces_pose(
            self, tmp_path, rx_deg, ry_deg, rz_deg):
        asm = _housing(tmp_path)
        housing = asm._instances[0]
        housing.set_pose(
            1.5 * mm, -2.25 * mm, 3.125 * mm,
            rx_deg * degree, ry_deg * degree, rz_deg * degree,
        )
        _mark_solved(asm)
        copied = host_solved_placement(asm, 'housing_1')
        src = format_set_pose_source('cover_1', copied, asm._units)
        assert src is not None
        cover = asm.insert('blank.kenforma', name='cover_1')
        exec(src, {'cover_1': cover, 'mm': mm, 'degree': degree})
        # Angles are not unique near gimbal lock; compare matrices.
        assert cover.transform[:3, :3] == pytest.approx(
            copied[:3, :3], abs=1e-9)
        assert cover.transform[:3, 3] == pytest.approx(
            copied[:3, 3], abs=1e-9)


# ── R2 suppressed / rolled-back ──────────────────────────────────────────────


class TestSuppressedAndRolledBack:

    def test_suppressed_boss1(self, tmp_path):
        asm = _housing(tmp_path)
        asm._instances[0].part.suppress('Boss1')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
            )
        assert str(exc.value) == (
            "housing_1 (Housing): Face 'Boss1.top' is not on the solid; "
            "feature 'Boss1' is suppressed."
        )
        assert asm.n_instances == 1

    def test_rolled_back_before_boss1(self, tmp_path):
        asm = _housing(tmp_path)
        asm._instances[0].part.rollback_to('BossSketch')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
            )
        assert str(exc.value) == (
            "housing_1 (Housing): Face 'Boss1.top' is not on the solid; "
            "feature 'Boss1' is past the rollback bar."
        )
        assert asm.n_instances == 1

    def test_aliased_lid_rolled_back_before_boss1(self, tmp_path):
        asm = _housing(tmp_path)
        host = asm._instances[0].part
        host.rename_face('Boss1.top', 'lid')
        host.rollback_to('BossSketch')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'lid', 'face')},
            )
        assert str(exc.value) == (
            "housing_1 (Housing): Face 'lid' is not on the solid; "
            "feature 'Boss1' is past the rollback bar."
        )
        assert asm.n_instances == 1

    def test_aliased_lid_suppressed_boss1(self, tmp_path):
        asm = _housing(tmp_path)
        host = asm._instances[0].part
        host.rename_face('Boss1.top', 'lid')
        host.suppress('Boss1')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'lid', 'face')},
            )
        assert str(exc.value) == (
            "housing_1 (Housing): Face 'lid' is not on the solid; "
            "feature 'Boss1' is suppressed."
        )
        assert asm.n_instances == 1

    def test_aliased_lid_survives_two_suppress_rebuilds(self, tmp_path):
        _write(tmp_path, 'housing.kenforma', HOUSING_WITH_PAD.format(ox='0 * mm'))
        _write(tmp_path, 'blank.kenforma', BLANK)
        asm = _assembly(tmp_path)
        asm.insert('housing.kenforma', name='housing_1')
        host = asm._instances[0].part
        host.rename_face('Boss1.top', 'lid')
        host.suppress('Boss1')
        host.suppress('Pad1')
        with pytest.raises(ValueError) as exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'lid', 'face')},
            )
        assert str(exc.value) == (
            "housing_1 (Housing): Face 'lid' is not on the solid; "
            "feature 'Boss1' is suppressed."
        )
        assert asm.n_instances == 1

    def test_removed_face_keeps_face_not_active_prefix(self, tmp_path):
        asm = _housing(tmp_path)
        host = asm._instances[0].part
        # Fixture Boss1 is extruded 10 mm from XY, so the top sits at
        # z = 10 mm. A 50 x 50 mm tool from z = 5 mm to 15 mm covers
        # that cap; no height adaptation.
        boss1 = host.get_feature('Boss1')
        tool_plane = host.offset_plane(
            host.XY_plane, offset=5 * mm, name='ToolPlane')

        @host.sketch(tool_plane, name='ToolSketch')
        def tool_profile(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (50 * mm, 0 * mm),
                 (50 * mm, 50 * mm), (0 * mm, 50 * mm)],
                name='tool_outline',
            )
            return sk

        tool = host.extrude(tool_profile, depth=10 * mm, name='Tool')
        host.difference(boss1, tool, name='Cut1')
        face = host._face_registry.find('Boss1.top')
        assert face is not None
        assert face.status == FaceStatus.REMOVED
        removed = (
            "housing_1 (Housing): Face 'Boss1.top' is not ACTIVE; "
            "was REMOVED by feature 'Cut1'."
        )
        handle = ContextHandle(
            'housing_1', 'Boss1.top', 'face',
            host=host, host_part_name='Housing',
        )
        child = Part(name='cover', units=_units())
        with pytest.raises(FaceNotActiveError) as exc:
            child.plane_from_face(handle, name='sketch_plane')
        assert str(exc.value) == removed
        assert asm.n_instances == 1
        with pytest.raises(FaceNotActiveError) as insert_exc:
            asm.insert(
                'blank.kenforma', name='cover_1',
                context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
            )
        assert str(insert_exc.value) == removed
        assert asm.n_instances == 1


# ── posed host (F2: both #2771 and #2772) ────────────────────────────────────


class TestPosedHostGated:

    def test_child_world_sketch_plane_equals_posed_host_face(self, tmp_path):
        asm = _housing(tmp_path)
        housing = asm._instances[0]
        housing.part.set_pose(5 * mm, 0 * mm, 0 * mm, 0 * degree, 0 * degree,
                              15 * degree)
        _mark_solved(asm)
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        copied = host_solved_placement(asm, 'housing_1')
        tx, ty, tz = (float(v) for v in copied[:3, 3])
        cover.set_pose(
            tx * 1000 * mm, ty * 1000 * mm, tz * 1000 * mm,
            0 * degree, 0 * degree, 0 * degree,
        )
        sketch = next(n for n in cover.part._features if n.kind == 'sketch')
        frame = sketch.params['plane_obj'].frame
        # Independent T_pose: 5 mm + 15° about Z. Not through pose_frame.
        T_pose = np.eye(4)
        ang = np.deg2rad(15.0)
        c, s = np.cos(ang), np.sin(ang)
        T_pose[:3, :3] = np.array(
            [[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]], dtype=float,
        )
        T_pose[0, 3] = 0.005
        unposed = named_face_frame(housing.part, 'Boss1.top')
        posed_point = (
            T_pose[:3, :3] @ np.asarray(unposed.point, float) + T_pose[:3, 3]
        )
        posed_normal = T_pose[:3, :3] @ np.asarray(unposed.normal, float)
        expected = sketch_frame_from_face(FaceFrame(
            kind='plane',
            point=tuple(float(v) for v in posed_point),
            normal=tuple(float(v) for v in posed_normal),
        ))
        assert expected is not None
        co, cn, cx = _world_axes(
            cover.transform, frame.origin, frame.normal, frame.ax_x,
        )
        ho, hn, hx = _world_axes(
            housing.transform, expected.origin, expected.normal, expected.ax_x,
        )
        assert co == pytest.approx(ho, abs=1e-9)
        assert cn == pytest.approx(hn, abs=1e-9)
        assert cx == pytest.approx(hx, abs=1e-9)

    def test_host_part_set_pose_moves_child_hash(self, tmp_path):
        asm = _housing(tmp_path)
        housing = asm._instances[0]
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        before_child = part_geometry_hash(cover.part)
        before_host = part_geometry_hash(housing.part)
        housing.part.set_pose(3 * mm, 0 * mm, 0 * mm, 0 * degree, 0 * degree,
                              10 * degree)
        rebuilt = _assembly(tmp_path)
        rebuilt.insert('housing.kenforma', name='housing_1')
        rebuilt._instances[0].part.set_pose(
            3 * mm, 0 * mm, 0 * mm, 0 * degree, 0 * degree, 10 * degree,
        )
        again = rebuilt.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
        assert part_geometry_hash(again.part) != before_child
        assert part_geometry_hash(housing.part) == before_host
        assert brep_reuse_key(again.part) != brep_reuse_key(cover.part)

    def test_posed_host_datum_plane_insert(self, tmp_path):
        """N-1: datum plane on a posed host; ``pose_frame`` accepts
        ``SketchPlaneFrame`` (full pose on origin, rotation on axes).
        """
        asm = _housing(tmp_path)
        housing = asm._instances[0]
        housing.part.set_pose(5 * mm, 0 * mm, 2 * mm,
                              20 * degree, 0 * degree, 15 * degree)
        _mark_solved(asm)
        cover = asm.insert(
            'cover.kenforma', name='cover_1',
            context={'sketch_plane': ('housing_1', 'XY_plane', 'plane')},
        )
        copied = host_solved_placement(asm, 'housing_1')
        tx, ty, tz = (float(v) for v in copied[:3, 3])
        cover.set_pose(
            tx * 1000 * mm, ty * 1000 * mm, tz * 1000 * mm,
            0 * degree, 0 * degree, 0 * degree,
        )
        sketch = next(n for n in cover.part._features if n.kind == 'sketch')
        frame = sketch.params['plane_obj'].frame
        # Independent T_pose: 5 mm + 2 mm Z, Rx=20°, Rz=15°. Not through
        # pose_frame. Rx tilts the XY normal; Rz rotates the origin.
        rx, rz = np.deg2rad(20.0), np.deg2rad(15.0)
        cx, sx = np.cos(rx), np.sin(rx)
        cz, sz = np.cos(rz), np.sin(rz)
        Rx = np.array([[1.0, 0.0, 0.0],
                       [0.0, cx, -sx],
                       [0.0, sx, cx]], dtype=float)
        Rz = np.array([[cz, -sz, 0.0],
                       [sz, cz, 0.0],
                       [0.0, 0.0, 1.0]], dtype=float)
        T_pose = np.eye(4)
        T_pose[:3, :3] = Rx @ Rz
        T_pose[0, 3] = 0.005
        T_pose[2, 3] = 0.002
        unposed = sketch_plane_frame(housing.part.XY_plane)
        posed_origin = (
            T_pose[:3, :3] @ np.asarray(unposed.origin, float) + T_pose[:3, 3]
        )
        posed_normal = T_pose[:3, :3] @ np.asarray(unposed.normal, float)
        posed_ax_x = T_pose[:3, :3] @ np.asarray(unposed.ax_x, float)
        posed_ax_y = T_pose[:3, :3] @ np.asarray(unposed.ax_y, float)
        assert not np.allclose(posed_normal, unposed.normal)
        assert not np.allclose(posed_origin, unposed.origin)
        co, cn, cx = _world_axes(
            cover.transform, frame.origin, frame.normal, frame.ax_x,
        )
        ho, hn, hx = _world_axes(
            housing.transform, posed_origin, posed_normal, posed_ax_x,
        )
        cy = (np.asarray(cover.transform, float)[:3, :3]
              @ np.asarray(frame.ax_y, float))
        hy = (np.asarray(housing.transform, float)[:3, :3]
              @ np.asarray(posed_ax_y, float))
        assert co == pytest.approx(ho, abs=1e-9)
        assert cn == pytest.approx(hn, abs=1e-9)
        assert cx == pytest.approx(hx, abs=1e-9)
        assert cy == pytest.approx(hy, abs=1e-9)
