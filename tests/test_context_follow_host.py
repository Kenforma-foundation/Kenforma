"""
tests/test_context_follow_host.py
================================
A child inserted with ``context=`` follows the host's solved instance
transform. The child's instance transform is the single owner of
placement; host moves update it after every solve.

``write_new_part`` / the snapshot writer is not on this main (#2974).
Item 6's UI test is omitted.

Run with:
    pytest tests/test_context_follow_host.py -q
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    Assembly,
    apply_host_follow,
    pose_frame,
)
from kenforma.geometry.assembly_hashing import assembly_geometry_hash
from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, part_geometry_hash
from kenforma.geometry.sketch_frame import sketch_frame_from_face
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


HOUSING = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Housing', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='BossSketch')
def boss(sk):
    sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                 (40 * mm, 40 * mm), (0 * mm, 40 * mm)], name='r')
    return sk

part.extrude(boss, depth={depth} * mm, name='Boss1')
part.set_pose(0 * mm, 0 * mm, 2 * mm)
"""

BASE = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='Base', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='PadSketch')
def pad(sk):
    sk.polyline([(0 * mm, 0 * mm), (80 * mm, 0 * mm),
                 (80 * mm, 80 * mm), (0 * mm, 80 * mm)], name='r')
    return sk

part.extrude(pad, depth=5 * mm, name='Pad')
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

MISSING_HOST = (
    'cover_1 cannot bind housing_1: housing_1 is not inserted '
    'above cover_1. The host insert must precede the child.'
)
FOLLOWER_MATE = (
    'cover_1 follows housing_1. A mate cannot constrain a follower. '
    'Use an explicit set_pose to place cover_1 independently.'
)
AUTH_POSE = (1.0, 2.0, 3.0, 0.0)


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return path


def _write_parts(tmp_path: Path, *, depth: float = 10.0) -> None:
    _write(tmp_path, 'housing.kenforma', HOUSING.format(depth=depth))
    _write(tmp_path, 'cover.kenforma', COVER)
    _write(tmp_path, 'mid.kenforma', COVER)
    _write(tmp_path, 'grand.kenforma', COVER)
    _write(tmp_path, 'base.kenforma', BASE)


def _pose_line(name, pose, comment=None):
    tx, ty, tz, rz = pose
    line = (
        f'{name}.set_pose({tx} * mm, {ty} * mm, {tz} * mm, '
        f'0 * degree, 0 * degree, {rz} * degree)'
    )
    if comment:
        line += f'  {comment}'
    return line


def _asm_source(
        *,
        host_tx=30.0,
        host_ty=0.0,
        host_tz=0.0,
        host_rz=15.0,
        child_pose=None,
        snapshot=False,
        snapshot_comment=None,
        include_host=True,
        chain=False,
        extra=(),
        ):
    lines = [
        'from kenforma.units import UnitSystem, mm, degree',
        'from kenforma.assembly import Assembly',
        '',
        "units = UnitSystem('mm', 'degree')",
        "assembly = Assembly(name='topdown', units=units)",
    ]
    if include_host:
        lines.append(
            "housing_1 = assembly.insert('housing.kenforma', name='housing_1')")
        lines.append(
            f'housing_1.set_pose({host_tx} * mm, {host_ty} * mm, '
            f'{host_tz} * mm, 0 * degree, 0 * degree, {host_rz} * degree)'
        )
    lines.extend([
        'cover_1 = assembly.insert(',
        "    'cover.kenforma', name='cover_1',",
        "    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},",
        ')',
    ])
    if child_pose is not None:
        comment = snapshot_comment
        if comment is None and snapshot:
            comment = '# kenforma: host-snapshot housing_1'
        lines.append(_pose_line('cover_1', child_pose, comment))
    if chain:
        lines.extend([
            'mid_1 = assembly.insert(',
            "    'mid.kenforma', name='mid_1',",
            "    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},",
            ')',
            'grand_1 = assembly.insert(',
            "    'grand.kenforma', name='grand_1',",
            "    context={'sketch_plane': ('mid_1', 'Cover.top', 'face')},",
            ')',
        ])
    lines.extend(extra)
    return '\n'.join(lines) + '\n'


def _run(tmp_path: Path, source: str):
    _write(tmp_path, 'topdown.kenforma', source)
    result = KenformaRunner().run(str(tmp_path / 'topdown.kenforma'))
    assert result.success, result.errors or result.exception
    assert result.assembly is not None
    return result.assembly


def _inst(asm: Assembly, name: str):
    for inst in asm.instances:
        if inst.name == name:
            return inst
    raise KeyError(name)


def _world_axes(transform, origin, normal, x_axis):
    R = np.asarray(transform, float)[:3, :3]
    t = np.asarray(transform, float)[:3, 3]
    return (
        R @ np.asarray(origin, float) + t,
        R @ np.asarray(normal, float),
        R @ np.asarray(x_axis, float),
    )


def _child_plane(child):
    sketch = next(n for n in child.part._features if n.kind == 'sketch')
    return sketch.params['plane_obj'].frame


def _W(child):
    frame = _child_plane(child)
    return _world_axes(child.transform, frame.origin, frame.normal, frame.ax_x)


def _H(host, face='Boss1.top'):
    posed = pose_frame(host.part, named_face_frame(host.part, face))
    host_sk = sketch_frame_from_face(posed)
    assert host_sk is not None
    return _world_axes(
        host.transform, host_sk.origin, host_sk.normal, host_sk.ax_x,
    )


def _assert_WH(child, host, face='Boss1.top', abs_=1e-9):
    wo, wn, wx = _W(child)
    ho, hn, hx = _H(host, face=face)
    assert wo == pytest.approx(ho, abs=abs_)
    assert wn == pytest.approx(hn, abs=abs_)
    assert wx == pytest.approx(hx, abs=abs_)


def test_follows_host_move(tmp_path):
    _write_parts(tmp_path)
    asm = _run(tmp_path, _asm_source())
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)
    assert cover._initial_transform == pytest.approx(
        housing._initial_transform, abs=1e-12)
    plane_before = _child_plane(cover)
    before = (
        tuple(float(v) for v in plane_before.origin),
        tuple(float(v) for v in plane_before.normal),
        tuple(float(v) for v in plane_before.ax_x),
    )

    asm = _run(tmp_path, _asm_source(host_tx=50.0, host_ty=10.0, host_rz=40.0))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)
    assert cover._initial_transform == pytest.approx(
        housing._initial_transform, abs=1e-12)
    plane_after = _child_plane(cover)
    assert tuple(float(v) for v in plane_after.origin) == pytest.approx(
        before[0], abs=1e-12)
    assert tuple(float(v) for v in plane_after.normal) == pytest.approx(
        before[1], abs=1e-12)
    assert tuple(float(v) for v in plane_after.ax_x) == pytest.approx(
        before[2], abs=1e-12)


def test_follows_mated_host(tmp_path):
    _write_parts(tmp_path)
    asm = Assembly(name='mated_host', units=_units(), base_path=tmp_path)
    base = asm.insert('base.kenforma', name='base_1')
    asm.mate_fixed(base)
    housing = asm.insert('housing.kenforma', name='housing_1')
    gap = asm.mate_distance(
        base.face('+Z'), housing.face('-Z'),
        distance=5 * mm, name='gap',
    )
    cover = asm.insert(
        'cover.kenforma', name='cover_1',
        context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
    )
    assert cover._follows_host == 'housing_1'
    result = asm.solve()
    assert result.converged
    _assert_WH(cover, housing)
    gap.offset_si = 0.012
    result = asm.solve()
    assert result.converged
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def test_host_feature_edit(tmp_path):
    _write_parts(tmp_path, depth=10.0)
    asm = _run(tmp_path, _asm_source())
    _assert_WH(_inst(asm, 'cover_1'), _inst(asm, 'housing_1'))
    _write_parts(tmp_path, depth=20.0)
    asm = _run(tmp_path, _asm_source())
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def test_follow_chain(tmp_path):
    _write_parts(tmp_path)
    asm = _run(tmp_path, _asm_source(chain=True))
    housing = _inst(asm, 'housing_1')
    mid = _inst(asm, 'mid_1')
    grand = _inst(asm, 'grand_1')
    assert mid._follows_host == 'housing_1'
    assert grand._follows_host == 'mid_1'
    _assert_WH(mid, housing)
    _assert_WH(grand, mid, face='Cover.top')
    assert mid.transform == pytest.approx(housing.transform, abs=1e-12)
    assert grand.transform == pytest.approx(housing.transform, abs=1e-12)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, chain=True))
    housing = _inst(asm, 'housing_1')
    mid = _inst(asm, 'mid_1')
    grand = _inst(asm, 'grand_1')
    _assert_WH(mid, housing)
    _assert_WH(grand, mid, face='Cover.top')
    assert mid.transform == pytest.approx(housing.transform, abs=1e-12)
    assert grand.transform == pytest.approx(housing.transform, abs=1e-12)


def test_explicit_set_pose_opts_out(tmp_path):
    _write_parts(tmp_path)
    authored = AUTH_POSE
    asm = _run(tmp_path, _asm_source(child_pose=authored))
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    authored_T = np.array(cover.transform, dtype=float, copy=True)

    followed = _run(tmp_path, _asm_source(host_tx=50.0, host_ty=10.0, host_rz=40.0))
    assert _inst(followed, 'cover_1').transform == pytest.approx(
        _inst(followed, 'housing_1').transform, abs=1e-12)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, child_pose=authored))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    assert cover.transform == pytest.approx(authored_T, abs=1e-12)
    assert cover.transform != pytest.approx(housing.transform, abs=1e-6)


def test_snapshot_marker_still_follows(tmp_path):
    _write_parts(tmp_path)
    snap = (30.0, 0.0, 0.0, 15.0)
    asm = _run(tmp_path, _asm_source(child_pose=snap, snapshot=True))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0,
        child_pose=snap, snapshot=True))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def test_multiline_marked_set_pose_still_follows(tmp_path):
    _write_parts(tmp_path)
    extra = (
        'cover_1.set_pose(',
        '    30.0 * mm, 0.0 * mm, 0.0 * mm,',
        '    0 * degree, 0 * degree, 15.0 * degree,',
        ')  # kenforma: host-snapshot housing_1',
    )
    asm = _run(tmp_path, _asm_source(extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def _multiline_triple_quoted_marked_extra():
    # Last line continues a triple-quoted string. Last-line-only
    # tokenize on Python 3.12 raises TokenError and fails safe as
    # an opt-out; full-source tokenize still sees the marker.
    return (
        'cover_1.set_pose(',
        '    30.0 * mm, 0.0 * mm, 0.0 * mm,',
        '    0 * degree, 0 * degree, 15.0 * degree if True else """',
        '""")  # kenforma: host-snapshot housing_1',
    )


def test_multiline_triple_quoted_marked_set_pose_still_follows(tmp_path):
    _write_parts(tmp_path)
    extra = _multiline_triple_quoted_marked_extra()
    asm = _run(tmp_path, _asm_source(extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    _assert_WH(cover, housing)
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def test_multiline_unmarked_set_pose_does_not_follow(tmp_path):
    _write_parts(tmp_path)
    authored = AUTH_POSE
    extra = (
        'cover_1.set_pose(',
        f'    {authored[0]} * mm, {authored[1]} * mm, {authored[2]} * mm,',
        f'    0 * degree, 0 * degree, {authored[3]} * degree,',
        ')',
    )
    first = _run(tmp_path, _asm_source(extra=extra))
    cover = _inst(first, 'cover_1')
    assert cover._follows_host is None
    authored_T = np.array(cover.transform, dtype=float, copy=True)

    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    assert cover.transform == pytest.approx(authored_T, abs=1e-12)
    assert cover.transform != pytest.approx(housing.transform, abs=1e-6)


def test_multiline_middle_line_marker_is_not_a_snapshot(tmp_path):
    # Marker on a middle line of the Call, not end_lineno: not a snapshot.
    extra = (
        'cover_1.set_pose(',
        f'    {AUTH_POSE[0]} * mm, {AUTH_POSE[1]} * mm, {AUTH_POSE[2]} * mm,'
        '  # kenforma: host-snapshot housing_1',
        f'    0 * degree, 0 * degree, {AUTH_POSE[3]} * degree,',
        ')',
    )
    _assert_multiline_opts_out(tmp_path, extra)


def test_multiline_wrong_host_marker_is_not_a_snapshot(tmp_path):
    extra = (
        'cover_1.set_pose(',
        f'    {AUTH_POSE[0]} * mm, {AUTH_POSE[1]} * mm, {AUTH_POSE[2]} * mm,',
        f'    0 * degree, 0 * degree, {AUTH_POSE[3]} * degree,',
        ')  # kenforma: host-snapshot other_host',
    )
    _assert_multiline_opts_out(tmp_path, extra)


def _assert_multiline_opts_out(tmp_path, extra):
    _write_parts(tmp_path)
    first = _run(tmp_path, _asm_source(extra=extra))
    cover = _inst(first, 'cover_1')
    assert cover._follows_host is None
    authored_T = np.array(cover.transform, dtype=float, copy=True)
    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0, extra=extra))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    assert cover.transform == pytest.approx(authored_T, abs=1e-12)
    assert cover.transform != pytest.approx(housing.transform, abs=1e-6)


def test_source_has_snapshot_on_triple_quoted_last_line():
    from kenforma.assembly import _source_has_snapshot_on_call

    source = '\n'.join(_multiline_triple_quoted_marked_extra()) + '\n'
    # lineno is inside the Call (the last argument line).
    assert _source_has_snapshot_on_call(source, 3, 'housing_1')
    unmarked = '\n'.join((
        'cover_1.set_pose(',
        '    1.0 * mm, 2.0 * mm, 3.0 * mm,',
        '    0 * degree, 0 * degree, 0.0 * degree,',
        ')',
    )) + '\n'
    assert not _source_has_snapshot_on_call(unmarked, 3, 'housing_1')
    middle = '\n'.join((
        'cover_1.set_pose(',
        '    1.0 * mm, 2.0 * mm, 3.0 * mm,  # kenforma: host-snapshot housing_1',
        '    0 * degree, 0 * degree, 0.0 * degree,',
        ')',
    )) + '\n'
    assert not _source_has_snapshot_on_call(middle, 2, 'housing_1')
    wrong = '\n'.join((
        'cover_1.set_pose(',
        '    1.0 * mm, 2.0 * mm, 3.0 * mm,',
        '    0 * degree, 0 * degree, 0.0 * degree,',
        ')  # kenforma: host-snapshot other_host',
    )) + '\n'
    assert not _source_has_snapshot_on_call(wrong, 3, 'housing_1')


def test_mate_on_follower_refused(tmp_path):
    _write_parts(tmp_path)
    asm = _run(tmp_path, _asm_source())
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    before_h = np.array(housing.transform, dtype=float, copy=True)
    before_c = np.array(cover.transform, dtype=float, copy=True)
    n_mates = asm.n_mates
    asm.mate_coincident(housing.face('+Z'), cover.face('-Z'))
    assert asm.n_mates == n_mates + 1
    with pytest.raises(ValueError) as exc:
        asm.solve()
    assert str(exc.value) == FOLLOWER_MATE
    assert housing.transform == pytest.approx(before_h, abs=1e-12)
    assert cover.transform == pytest.approx(before_c, abs=1e-12)


def test_mate_on_follower_refused_via_runner(tmp_path):
    _write_parts(tmp_path)
    extra = (
        "assembly.mate_coincident(housing_1.face('+Z'), cover_1.face('-Z'))",
        'assembly.solve()',
    )
    _write(tmp_path, 'topdown.kenforma', _asm_source(extra=extra))
    result = KenformaRunner().run(str(tmp_path / 'topdown.kenforma'))
    assert not result.success
    joined = ' '.join(result.errors or [])
    assert FOLLOWER_MATE in joined


def test_mate_then_opt_out_solves(tmp_path):
    _write_parts(tmp_path)
    extra = (
        "assembly.mate_coincident(housing_1.face('+Z'), cover_1.face('-Z'))",
        _pose_line('cover_1', AUTH_POSE),
    )
    asm = _run(tmp_path, _asm_source(extra=extra))
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None


def test_host_delete(tmp_path):
    _write_parts(tmp_path)
    asm = _run(tmp_path, _asm_source())
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)
    last = np.array(cover.transform, dtype=float, copy=True)
    assert not np.allclose(last, np.eye(4))
    asm._instances[:] = [inst for inst in asm._instances if inst.name != 'housing_1']
    apply_host_follow(asm)
    assert cover.transform == pytest.approx(last, abs=1e-12)
    asm.solve()
    assert cover.transform == pytest.approx(last, abs=1e-12)

    with pytest.raises(ValueError) as exc:
        asm.insert(
            'cover.kenforma', name='cover_2',
            context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
        )
    assert str(exc.value) == (
        'cover_2 cannot bind housing_1: housing_1 is not inserted '
        'above cover_2. The host insert must precede the child.'
    )

    _write(tmp_path, 'topdown.kenforma', _asm_source(include_host=False))
    result = KenformaRunner().run(str(tmp_path / 'topdown.kenforma'))
    assert not result.success
    joined = ' '.join(result.errors or [])
    assert MISSING_HOST in joined
    assert 'KeyError' not in joined
    assert 'AttributeError' not in (result.exception or '')


def test_hashes_stable(tmp_path):
    _write_parts(tmp_path)
    asm = _run(tmp_path, _asm_source())
    cover = _inst(asm, 'cover_1')
    child_hash = part_geometry_hash(cover.part)
    version = GEOMETRY_HASH_VERSION
    assert version == 1
    before_asm = assembly_geometry_hash(asm)

    asm = _run(tmp_path, _asm_source(host_tx=50.0, host_ty=10.0, host_rz=40.0))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert GEOMETRY_HASH_VERSION == version
    assert GEOMETRY_HASH_VERSION == 1
    assert part_geometry_hash(cover.part) == child_hash
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)
    after_asm = assembly_geometry_hash(asm)
    assert after_asm != before_asm
    pinned = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0,
        child_pose=(50.0, 10.0, 0.0, 40.0),
    ))
    assert assembly_geometry_hash(pinned) == after_asm


def _run_with_solver_error(tmp_path, monkeypatch, source):
    def _boom(*_args, **_kwargs):
        raise np.linalg.LinAlgError('singular Jacobian')

    monkeypatch.setattr('kenforma.runner.solve_assembly', _boom)
    _write(tmp_path, 'topdown.kenforma', source)
    result = KenformaRunner().run(str(tmp_path / 'topdown.kenforma'))
    assert result.assembly is not None
    return result.assembly


def test_follow_on_solver_error(tmp_path, monkeypatch):
    _write_parts(tmp_path)
    asm = _run_with_solver_error(tmp_path, monkeypatch, _asm_source())
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    assert not np.allclose(housing.transform, np.eye(4))
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def test_follow_on_solver_error_with_marker(tmp_path, monkeypatch):
    _write_parts(tmp_path)
    snap = (30.0, 0.0, 0.0, 15.0)
    asm = _run_with_solver_error(
        tmp_path, monkeypatch, _asm_source(child_pose=snap, snapshot=True))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host == 'housing_1'
    assert cover.transform == pytest.approx(housing.transform, abs=1e-12)


def _assert_marker_opts_out(tmp_path, comment):
    _write_parts(tmp_path)
    authored = AUTH_POSE
    first = _run(tmp_path, _asm_source(
        child_pose=authored, snapshot_comment=comment))
    cover = _inst(first, 'cover_1')
    assert cover._follows_host is None
    authored_T = np.array(cover.transform, dtype=float, copy=True)
    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0,
        child_pose=authored, snapshot_comment=comment))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    assert cover.transform == pytest.approx(authored_T, abs=1e-12)
    assert cover.transform != pytest.approx(housing.transform, abs=1e-6)


def test_snapshot_wrong_host_opts_out(tmp_path):
    _assert_marker_opts_out(tmp_path, '# kenforma: host-snapshot other_host')


def test_snapshot_missing_host_opts_out(tmp_path):
    _assert_marker_opts_out(tmp_path, '# kenforma: host-snapshot')


def test_snapshot_lookalike_opts_out(tmp_path):
    _assert_marker_opts_out(tmp_path, '# kenforma: host-snapshot-x housing_1')


def _aliased_extra(authored):
    # Assignment, then another instance's marked set_pose, then the
    # aliased call. The ±12-line scan false-matches that marked line;
    # the ast Call span + last-line tokenize must not.
    return (
        'other_1 = assembly.insert(',
        "    'cover.kenforma', name='other_1',",
        "    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},",
        ')',
        'p = cover_1.set_pose',
        _pose_line(
            'other_1', (30.0, 0.0, 0.0, 15.0),
            '# kenforma: host-snapshot housing_1',
        ),
        f'p({authored[0]} * mm, {authored[1]} * mm, {authored[2]} * mm, '
        f'0 * degree, 0 * degree, {authored[3]} * degree)',
    )


def test_aliased_set_pose_does_not_false_match(tmp_path):
    _write_parts(tmp_path)
    authored = AUTH_POSE
    first = _run(tmp_path, _asm_source(extra=_aliased_extra(authored)))
    cover = _inst(first, 'cover_1')
    assert cover._follows_host is None
    authored_T = np.array(cover.transform, dtype=float, copy=True)
    asm = _run(tmp_path, _asm_source(
        host_tx=50.0, host_ty=10.0, host_rz=40.0,
        extra=_aliased_extra(authored)))
    housing = _inst(asm, 'housing_1')
    cover = _inst(asm, 'cover_1')
    assert cover._follows_host is None
    assert cover.transform == pytest.approx(authored_T, abs=1e-12)
    assert cover.transform != pytest.approx(housing.transform, abs=1e-6)
