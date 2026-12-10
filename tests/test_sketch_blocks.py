"""A7 sketch blocks — insert, rigid DOF, edit, save/load, refusals.

Plain tier. OCC extrude lives in ``test_sketch_blocks_occ.py``.
"""

from __future__ import annotations

import copy
import json
import math
import pickle
import re
from pathlib import Path

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.runner import KenformaRunner
from kenforma.sketch import (
    MSG_DUPLICATE,
    MSG_EMPTY,
    MSG_NAME,
    MSG_SCALE,
    MSG_UNKNOWN,
    SKETCH_BLOCK_FORMAT,
    BlockError,
    Sketch,
    SketchArc,
    SketchBlock,
    SketchBlockInstance,
    SketchCircle,
    SketchLine,
    SketchPoint,
)
from kenforma.sketch._blocks import MSG_COINCIDENT, MSG_KIND, MSG_PAIRS
from kenforma.sketch._entities_curve import SketchEllipse, SketchPolyline
from kenforma.solver import ConstraintSolver
from kenforma.units import UnitSystem, degree, mm
from tests.test_geometry_hash import EXAMPLE_HASHES


FIXTURE = Path(__file__).parent / 'fixtures' / 'sketch_blocks' / 'pre_block.json'


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _square(sk, origin=(0.0, 0.0), name='S'):
    ox, oy = origin
    a = sk.point((ox + 0.0) * mm, (oy + 0.0) * mm, name=f'{name}A')
    b = sk.point((ox + 10.0) * mm, (oy + 0.0) * mm, name=f'{name}B')
    c = sk.point((ox + 10.0) * mm, (oy + 10.0) * mm, name=f'{name}C')
    d = sk.point((ox + 0.0) * mm, (oy + 10.0) * mm, name=f'{name}D')
    lines = [
        sk.line(a, b, name=f'{name}AB'),
        sk.line(b, c, name=f'{name}BC'),
        sk.line(c, d, name=f'{name}CD'),
        sk.line(d, a, name=f'{name}DA'),
    ]
    return [a, b, c, d, *lines]


def _apply_solve(sk, result):
    for name, (x, y) in result.positions.items():
        if name in ('origin', 'sk.origin'):
            continue
        pt = sk._points.get(name)
        if isinstance(pt, SketchPoint):
            pt._x_si = x
            pt._y_si = y


class TestInsert:
    def test_block_and_insert(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        assert isinstance(blk, SketchBlock)
        assert blk.name == 'B'
        inst = sk.insert_block(blk, at=(20 * mm, 0 * mm), angle=0, scale=1)
        assert isinstance(inst, SketchBlockInstance)
        points = [e for e in inst.entities if isinstance(e, SketchPoint)]
        assert len(points) == 4
        xs = sorted(p.x for p in points)
        assert xs[0] == pytest.approx(0.020)
        assert xs[-1] == pytest.approx(0.030)
        lines = [e for e in inst.entities if isinstance(e, SketchLine)]
        assert len(lines) == 4
        for line in lines:
            assert sk.get_entity(line.name) is line

    def test_insert_by_name(self):
        sk = _sketch()
        ents = _square(sk)
        sk.block(ents, name='Tab', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block('Tab', at=(5 * mm, 4 * mm), angle=90 * degree)
        points = [e for e in inst.entities if isinstance(e, SketchPoint)]
        # (0,0) → (5,4) mm; (10,0) → (5,14) mm after +90°.
        placed = {(round(p.x, 9), round(p.y, 9)) for p in points}
        assert (0.005, 0.004) in placed
        assert (0.005, 0.014) in placed

    def test_scale_is_applied(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(blk, at=(0 * mm, 0 * mm), scale=2)
        points = [e for e in inst.entities if isinstance(e, SketchPoint)]
        xs = sorted(p.x for p in points)
        assert xs[-1] == pytest.approx(0.020)

    def test_instance_entities_accept_constraints(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(blk, at=(20 * mm, 0 * mm))
        point = next(e for e in inst.entities if isinstance(e, SketchPoint))
        before = sk.n_constraints
        sk.constrain(sk.fixed_point(point))
        assert sk.n_constraints == before + 1
        assert sk.get_entity(point.name) is point


class TestRigidDof:
    def test_insert_adds_three_dof(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        before = sk.degrees_of_freedom()
        sk.insert_block(blk, at=(20 * mm, 0 * mm), angle=0, scale=1)
        assert sk.degrees_of_freedom() == before + 3

    def test_second_instance_adds_three_more(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        sk.insert_block(blk, at=(20 * mm, 0 * mm))
        mid = sk.degrees_of_freedom()
        sk.insert_block(blk, at=(40 * mm, 0 * mm), angle=15)
        assert sk.degrees_of_freedom() == mid + 3


class TestEditDefinition:
    def test_edit_definition_updates_instances(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(blk, at=(20 * mm, 5 * mm), angle=0, scale=1)
        src = next(e for e in blk.entities if getattr(e, 'name', '') == 'SA')
        before = [
            (e.x, e.y)
            for e in inst.entities
            if isinstance(e, SketchPoint)
        ]
        src._x_si += 0.003
        blk.sync()
        after = [
            (e.x, e.y)
            for e in inst.entities
            if isinstance(e, SketchPoint)
        ]
        moved = [
            (ax - bx, ay - by)
            for (bx, by), (ax, ay) in zip(before, after)
        ]
        assert any(abs(dx) > 1e-9 or abs(dy) > 1e-9 for dx, dy in moved)
        assert any(abs(dx - 0.003) < 1e-12 and abs(dy) < 1e-12 for dx, dy in moved)


class TestKeepSolvedPose:
    def test_entities_read_keeps_solved_pose(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(blk, at=(20 * mm, 0 * mm), angle=0, scale=1)
        corner = next(
            e for e in inst.entities
            if isinstance(e, SketchPoint)
            and abs(e.x - 0.020) < 1e-12
            and abs(e.y) < 1e-12
        )
        target = sk.point(50 * mm, 15 * mm, name='Target')
        sk.constrain(sk.fixed_point(target), sk.coincident(corner, target))
        result = ConstraintSolver().solve(sk)
        assert result.converged
        _apply_solve(sk, result)
        before_read = [
            (e.name, e.x, e.y)
            for e in inst._entities
            if isinstance(e, SketchPoint)
        ]
        kept = [e for e in inst.entities if isinstance(e, SketchPoint)]
        after_read = [(e.name, e.x, e.y) for e in kept]
        assert after_read == before_read
        moved = next(e for e in kept if e.name == corner.name)
        assert moved.x == pytest.approx(0.050, abs=1e-8)
        assert moved.y == pytest.approx(0.015, abs=1e-8)
        assert not (
            abs(moved.x - 0.020) < 1e-9 and abs(moved.y) < 1e-9
        )


class TestRefusals:
    def test_empty_block(self):
        sk = _sketch()
        with pytest.raises(BlockError, match=re.escape(MSG_EMPTY)):
            sk.block([], name='B', insertion=(0 * mm, 0 * mm))

    def test_missing_name(self):
        sk = _sketch()
        ents = _square(sk)
        with pytest.raises(BlockError, match=re.escape(MSG_NAME)):
            sk.block(ents, name='', insertion=(0 * mm, 0 * mm))
        with pytest.raises(BlockError, match=re.escape(MSG_NAME)):
            sk.block(ents, name=None, insertion=(0 * mm, 0 * mm))

    def test_duplicate_name(self):
        sk = _sketch()
        ents = _square(sk)
        sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        with pytest.raises(
            BlockError, match=re.escape(MSG_DUPLICATE.format(name='B')),
        ):
            sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))

    def test_scale_not_positive(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        with pytest.raises(BlockError, match=re.escape(MSG_SCALE)):
            sk.insert_block(blk, at=(0 * mm, 0 * mm), scale=0)
        with pytest.raises(BlockError, match=re.escape(MSG_SCALE)):
            sk.insert_block(blk, at=(0 * mm, 0 * mm), scale=-1)

    def test_unknown_block(self):
        sk = _sketch()
        with pytest.raises(
            BlockError, match=re.escape(MSG_UNKNOWN.format(name='Missing')),
        ):
            sk.insert_block('Missing', at=(0 * mm, 0 * mm))
        other = _sketch()
        ents = _square(other)
        blk = other.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        with pytest.raises(
            BlockError, match=re.escape(MSG_UNKNOWN.format(name='B')),
        ):
            sk.insert_block(blk, at=(0 * mm, 0 * mm))

    def test_coincident_points_refused(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(0 * mm, 0 * mm, name='B')
        with pytest.raises(BlockError, match=re.escape(MSG_COINCIDENT)):
            sk.block([a, b], name='Same', insertion=(0 * mm, 0 * mm))

    def test_single_point_block_has_two_dof(self):
        sk = _sketch()
        p = sk.point(0 * mm, 0 * mm, name='P')
        blk = sk.block([p], name='B', insertion=(0 * mm, 0 * mm))
        before = sk.degrees_of_freedom()
        inst = sk.insert_block(blk, at=(10 * mm, 4 * mm))
        assert sk.degrees_of_freedom() == before + 2
        point = next(e for e in inst.entities if isinstance(e, SketchPoint))
        assert point.x == pytest.approx(0.010)
        assert point.y == pytest.approx(0.004)

    def test_pair_count_mismatch(self):
        from kenforma.sketch._blocks import restore_blocks

        sk = _sketch()
        ents = _square(sk)
        sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        payload = {
            'blocks': [{
                'name': 'B',
                'insertion_si': [0.0, 0.0],
                'entities': [e.name for e in ents],
            }],
            'block_instances': [{
                'block': 'B',
                'at_si': [0.0, 0.0],
                'angle_rad': 0.0,
                'scale': 1.0,
                'entities': [ents[0].name],
            }],
        }
        with pytest.raises(BlockError, match=re.escape(MSG_PAIRS.format(
            got=1, need=len(ents),
        ))):
            restore_blocks(sk, payload)


class TestRigidKinds:
    def test_rotated_arc_block(self):
        sk = _sketch()
        center = sk.point(0 * mm, 0 * mm, name='C')
        arc = sk.arc(center, 10 * mm, 0 * degree, 90 * degree, name='A')
        blk = sk.block([center, arc], name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(
            blk, at=(20 * mm, 0 * mm), angle=90 * degree, scale=1,
        )
        copied = next(e for e in inst.entities if isinstance(e, SketchArc))
        assert copied.ends_authored is True
        assert copied.radius == pytest.approx(0.010)
        assert copied.center.x == pytest.approx(0.020)
        assert copied.center.y == pytest.approx(0.000)
        assert copied.start.x == pytest.approx(0.020)
        assert copied.start.y == pytest.approx(0.010)
        assert copied.end.x == pytest.approx(0.010)
        assert copied.end.y == pytest.approx(0.000)
        assert copied.sweep_angle == pytest.approx(arc.sweep_angle, abs=1e-9)

    def test_ellipse_is_refused(self):
        sk = _sketch()
        center = sk.point(0 * mm, 0 * mm, name='C')
        ellipse = sk.ellipse(center, 10 * mm, 5 * mm, 0.0, name='E')
        with pytest.raises(BlockError, match=re.escape(MSG_KIND)):
            sk.block([center, ellipse], name='B', insertion=(0 * mm, 0 * mm))

    def test_polyline_is_refused(self):
        sk = _sketch()
        poly = sk.polyline(
            [
                (0 * mm, 0 * mm),
                (10 * mm, 0 * mm),
                (10 * mm, 6 * mm),
                (0 * mm, 6 * mm),
            ],
            name='PL',
            closed=True,
        )
        with pytest.raises(BlockError, match=re.escape(MSG_KIND)):
            sk.block([poly], name='B', insertion=(0 * mm, 0 * mm))

    def test_solve_moves_supported_types(self):
        sk = _sketch()
        center = sk.point(0 * mm, 0 * mm, name='C')
        tip = sk.point(10 * mm, 0 * mm, name='T')
        circle = sk.circle(center, 10 * mm, name='Circ')
        arc = sk.arc(center, 10 * mm, 0 * degree, 90 * degree, name='A')
        line = sk.line(center, tip, name='CT')
        blk = sk.block(
            [center, tip, circle, arc, line],
            name='B',
            insertion=(0 * mm, 0 * mm),
        )
        inst = sk.insert_block(blk, at=(20 * mm, 0 * mm), angle=0, scale=1)
        pts = [e for e in inst.entities if isinstance(e, SketchPoint)]
        inst_c = next(p for p in pts if abs(p.x - 0.020) < 1e-9 and abs(p.y) < 1e-9)
        inst_t = next(p for p in pts if abs(p.x - 0.030) < 1e-9 and abs(p.y) < 1e-9)
        dest_c = sk.point(50 * mm, 15 * mm, name='DestC')
        dest_t = sk.point(50 * mm, 25 * mm, name='DestT')
        sk.constrain(
            sk.fixed_point(dest_c),
            sk.fixed_point(dest_t),
            sk.coincident(inst_c, dest_c),
            sk.coincident(inst_t, dest_t),
        )
        result = ConstraintSolver().solve(sk)
        assert result.converged
        _apply_solve(sk, result)
        copied_circle = next(
            e for e in inst.entities if isinstance(e, SketchCircle)
        )
        copied_arc = next(e for e in inst.entities if isinstance(e, SketchArc))
        copied_line = next(e for e in inst.entities if isinstance(e, SketchLine))
        assert copied_circle.center.x == pytest.approx(0.050, abs=1e-7)
        assert copied_circle.center.y == pytest.approx(0.015, abs=1e-7)
        assert copied_circle.radius == pytest.approx(0.010, abs=1e-9)
        assert copied_arc.center.x == pytest.approx(0.050, abs=1e-7)
        assert copied_arc.center.y == pytest.approx(0.015, abs=1e-7)
        assert copied_arc.start.x == pytest.approx(0.050, abs=1e-7)
        assert copied_arc.start.y == pytest.approx(0.025, abs=1e-7)
        assert copied_arc.end.x == pytest.approx(0.040, abs=1e-7)
        assert copied_arc.end.y == pytest.approx(0.015, abs=1e-7)
        assert copied_arc.radius == pytest.approx(0.010, abs=1e-9)
        assert copied_line.start.x == pytest.approx(0.050, abs=1e-7)
        assert copied_line.end.y == pytest.approx(0.025, abs=1e-7)
        assert inst_c.x == pytest.approx(0.050, abs=1e-7)
        assert inst_t.y == pytest.approx(0.025, abs=1e-7)

    def test_mirror_flip_is_blocked(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(4 * mm, 6 * mm, name='C')
        blk = sk.block([a, b, c], name='B', insertion=(0 * mm, 0 * mm))
        inst = sk.insert_block(blk, at=(20 * mm, 0 * mm))
        pts = [e for e in inst.entities if isinstance(e, SketchPoint)]
        p0 = next(p for p in pts if abs(p.x - 0.020) < 1e-9 and abs(p.y) < 1e-9)
        p1 = next(p for p in pts if abs(p.x - 0.030) < 1e-9 and abs(p.y) < 1e-9)
        p2 = next(p for p in pts if abs(p.y - 0.006) < 1e-9)
        assert p2.x == pytest.approx(0.024)
        sk.constrain(sk.fixed_point(p0), sk.fixed_point(p1))
        p2._y_si = -p2.y
        result = ConstraintSolver().solve(sk)
        assert result.converged
        _apply_solve(sk, result)
        after = [e for e in inst.entities if isinstance(e, SketchPoint)]
        flipped = next(e for e in after if e.name == p2.name)
        assert flipped.y == pytest.approx(0.006, abs=1e-7)
        assert flipped.x == pytest.approx(0.024, abs=1e-7)

    def test_collinear_first_points_dof(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(20 * mm, 0 * mm, name='C')
        blk = sk.block([a, b, c], name='Col', insertion=(0 * mm, 0 * mm))
        before = sk.degrees_of_freedom()
        inst = sk.insert_block(blk, at=(5 * mm, 8 * mm))
        assert sk.degrees_of_freedom() == before + 3
        pts = [e for e in inst.entities if isinstance(e, SketchPoint)]
        pts = sorted(pts, key=lambda p: p.x)
        p0, p1, p2 = pts
        sk.constrain(sk.fixed_point(p0), sk.fixed_point(p1))
        p2._y_si = 0.004
        result = ConstraintSolver().solve(sk)
        assert result.converged
        _apply_solve(sk, result)
        snapped = next(
            e for e in inst.entities
            if isinstance(e, SketchPoint) and e.name == p2.name
        )
        assert snapped.y == pytest.approx(0.008, abs=1e-7)
        assert snapped.x == pytest.approx(0.025, abs=1e-7)


class TestSaveLoad:
    def test_old_dump_loads_without_blocks(self):
        payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
        assert 'block_format' not in payload
        loaded = Sketch.from_dict(payload, units=UnitSystem('mm', 'degree'))
        assert loaded.name == 'pre_block'
        assert loaded.get_entity('A') is not None
        assert loaded.get_entity('AB') is not None
        assert loaded._blocks == {}
        assert loaded.to_dict()['entities'] == payload['entities']
        assert 'block_format' not in loaded.to_dict()

    def test_newer_block_format_is_refused(self):
        payload = json.loads(FIXTURE.read_text(encoding='utf-8'))
        payload['block_format'] = SKETCH_BLOCK_FORMAT + 1
        with pytest.raises(BlockError, match='block_format'):
            Sketch.from_dict(payload)

    def test_round_trip_keeps_definition_and_instance(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        sk.insert_block(blk, at=(12 * mm, 3 * mm), angle=30, scale=1)
        dumped = sk.to_dict()
        assert dumped['block_format'] == SKETCH_BLOCK_FORMAT
        assert dumped['blocks'][0]['name'] == 'B'
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert 'B' in loaded._blocks
        assert len(loaded._block_instances) == 1
        inst = loaded._block_instances[0]
        points = [e for e in inst.entities if isinstance(e, SketchPoint)]
        assert len(points) == 4

    def test_round_trip_arc_circle_rotation(self):
        sk = _sketch()
        center = sk.point(0 * mm, 0 * mm, name='C')
        circle = sk.circle(center, 5 * mm, name='Circ')
        arc = sk.arc(center, 8 * mm, 0 * degree, 90 * degree, name='A')
        blk = sk.block(
            [center, circle, arc], name='B', insertion=(0 * mm, 0 * mm),
        )
        inst = sk.insert_block(
            blk, at=(12 * mm, 4 * mm), angle=30 * degree, scale=1,
        )
        dumped = sk.to_dict()
        loaded = Sketch.from_dict(dumped, units=UnitSystem('mm', 'degree'))
        assert 'B' in loaded._blocks
        assert len(loaded._block_instances) == 1
        restored = loaded._block_instances[0]
        arcs = [e for e in restored.entities if isinstance(e, SketchArc)]
        circles = [e for e in restored.entities if isinstance(e, SketchCircle)]
        assert len(arcs) == 1
        assert len(circles) == 1
        assert arcs[0].ends_authored is True
        assert circles[0].radius == pytest.approx(0.005)
        src_arc = next(e for e in inst.entities if isinstance(e, SketchArc))
        assert arcs[0].center.x == pytest.approx(src_arc.center.x)
        assert arcs[0].center.y == pytest.approx(src_arc.center.y)
        assert arcs[0].start.x == pytest.approx(src_arc.start.x)
        assert arcs[0].start.y == pytest.approx(src_arc.start.y)
        assert restored.angle_rad == pytest.approx(math.radians(30))

    def test_pickle_and_deepcopy(self):
        sk = _sketch()
        ents = _square(sk)
        blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
        sk.insert_block(blk, at=(8 * mm, 0 * mm))
        cloned = pickle.loads(pickle.dumps(sk))
        assert 'B' in cloned._blocks
        assert len(cloned._block_instances) == 1
        deep = copy.deepcopy(sk)
        assert deep._blocks['B'].name == 'B'

    def test_source_round_trip_keeps_hash(self):
        source = """\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
part = Part(name='tabs', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum())
@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 0 * mm)
    c = sk.point(10 * mm, 10 * mm)
    d = sk.point(0 * mm, 10 * mm)
    ents = [a, b, c, d, sk.line(a, b), sk.line(b, c),
            sk.line(c, d), sk.line(d, a)]
    blk = sk.block(ents, name='B', insertion=(0 * mm, 0 * mm))
    sk.insert_block(blk, at=(20 * mm, 0 * mm), angle=0, scale=1)
    return sk
part.extrude(profile, depth=3 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(source, file_path='tabs.kenforma')
        second = KenformaRunner().run_source(source, file_path='tabs.kenforma')
        assert first.part is not None and second.part is not None
        assert first.part.geometry_hash == second.part.geometry_hash
        sk = first.part.features[0].params['sketch']
        assert 'B' in sk._blocks
        loaded = pickle.loads(pickle.dumps(sk))
        assert loaded._block_instances


class TestExistingHashesUnchanged:
    @pytest.mark.parametrize('name', (
        'first_hour', 'filleted_block', 'cut_plate', 'open_box',
    ))
    def test_shipped_example_hash(self, name):
        result = KenformaRunner().run(f'examples/{name}.kenforma')
        assert result.part is not None, result.errors
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES[name]


class TestToDictWithoutBlocks:
    def test_no_block_keys_on_plain_sketch(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(4 * mm, 0 * mm, name='B')
        sk.line(a, b, name='AB')
        dumped = sk.to_dict()
        assert 'block_format' not in dumped
        assert 'blocks' not in dumped
        assert 'block_instances' not in dumped
