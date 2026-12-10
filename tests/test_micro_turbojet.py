"""
tests/test_micro_turbojet.py
============================
The micro-turbojet teaching assembly under examples/micro_turbojet/.

What is worth testing is the claim the file makes: it rebuilds,
a parameter edit moves the geometry it is supposed to move, and
the solver takes a step. A no-drift check holds the shipped
example to the #3027 fixture copy. The notes pin is
``tests/test_micro_turbojet_docs.py``.

Interference and clash pins stay on the fixture
(``tests/fixtures/micro_turbojet/``). The offscreen UI open is
``tests/test_ui_micro_turbojet.py``.
"""

from __future__ import annotations

import filecmp
import shutil
from pathlib import Path

import pytest

from kenforma.geometry.face_frame import named_face_frame
from kenforma.runner import KenformaRunner
from kenforma.units import mm

from tests.clash_pins import TURBOJET_BLOBS
from tests.turbojet_fixture import TURBOJET_DIR


REPO = Path(__file__).parent.parent
EXAMPLES = REPO / 'examples' / 'micro_turbojet'
ASSEMBLY = EXAMPLES / 'micro_turbojet.kenforma'
INDEX = EXAMPLES / 'README.md'

N_PARTS = 21
N_INSTANCES = 30
N_MATES = 69

# Part files only. The assembly is micro_turbojet.kenforma and
# does not match this glob.
PART_FILES = sorted(
    p.name for p in EXAMPLES.glob('micro_turbojet_*.kenforma')
)

SHARED_NAMES = ('airfoils.py',) + tuple(sorted(TURBOJET_BLOBS))

SHAFT_ASSIGN = 'SHAFT_DIA = 8.0 * mm'
SHAFT_EDIT = 'SHAFT_DIA = 10.0 * mm'
CASING_ASSIGN = 'CASING_LENGTH = 62.0 * mm'
CASING_EDIT = 'CASING_LENGTH = 78.0 * mm'


def _run(path: Path):
    result = KenformaRunner().run(str(path))
    assert result.errors == [], result.errors
    assert result.warnings == [], result.warnings
    return result


def _file_solve(assembly):
    """A cold sparse solve.

    The runner's own solve starts on the named-face poses, which
    already satisfy every mate, so it can report ``n_iter`` 0.
    The cache key is the assembly name plus the instance names.
    Renaming misses that key. The 0.4 mm shift is the residual
    the cold solve has to remove. The tunnel stays put.
    """
    assembly.name = f'{assembly.name}_cold_{id(assembly)}'
    for inst in assembly.instances:
        if inst.name == 'bearing_tunnel':
            continue
        inst.translate(0.0 * mm, 0.0 * mm, 0.4 * mm)
    solve = assembly.solve(backend='sparse')
    assert solve.warm_start is False
    return solve


def _aliases(assembly):
    """alias → identifier, per instance. One face, one alias."""
    out = {}
    for inst in assembly.instances:
        aliases = dict(inst.part.aliases())
        assert len(aliases) == len(set(aliases.values())), (
            inst.name, aliases)
        out[inst.name] = aliases
    return out


def _mate_faces(assembly):
    """Every mate entity resolves, and the name is the one declared."""
    resolved = []
    for mate in assembly.mates:
        for entity in (mate.entity_a, mate.entity_b):
            if entity is None:
                continue
            name = entity.name
            assert name not in {
                'X', 'Y', 'Z', '+X', '-X', '+Y', '-Y', '+Z', '-Z',
            }, (mate.name, name)
            kind = type(entity).__name__
            if kind == 'FaceRef':
                entity.instance.face(name)
            elif kind == 'AxisRef':
                entity.instance.axis(name)
            else:
                raise AssertionError((mate.name, kind))
            resolved.append((mate.name, kind, name))
    return resolved


def _world_z(assembly, instance_name, face):
    inst = next(i for i in assembly.instances if i.name == instance_name)
    frame = named_face_frame(inst.part, face)
    assert frame is not None and frame.point is not None
    return float(inst.transform[2, 3] + frame.point[2])


def _journal_radius(assembly):
    inst = next(i for i in assembly.instances if i.name == 'rotor_shaft')
    frame = named_face_frame(inst.part, 'Journal_F')
    assert frame is not None and frame.radius is not None
    return float(frame.radius)


def _hub_bore_radius(assembly):
    inst = next(i for i in assembly.instances if i.name == 'compressor_wheel')
    frame = named_face_frame(inst.part, 'HubBore')
    assert frame is not None and frame.radius is not None
    return float(frame.radius)


def _copy_tree(tmp_path: Path) -> None:
    for name in PART_FILES:
        shutil.copy(EXAMPLES / name, tmp_path / name)
    shutil.copy(ASSEMBLY, tmp_path / ASSEMBLY.name)
    shutil.copy(EXAMPLES / 'airfoils.py', tmp_path / 'airfoils.py')


def _replace_assignments(tmp_path: Path, old: str, new: str) -> int:
    found = 0
    for path in tmp_path.glob('*.kenforma'):
        text = path.read_text(encoding='utf-8')
        count = text.count(old)
        if count:
            path.write_text(text.replace(old, new), encoding='utf-8')
            found += count
    return found


def _renamed(tmp_path: Path):
    asm = (tmp_path / ASSEMBLY.name).read_text(encoding='utf-8')
    # A fixed name would share the solver's warm-start cache with
    # every other edit in this process, and a cached pose from a
    # different parameter set is not this model's solution.
    unique = f"micro_turbojet_{tmp_path.name}"
    asm = asm.replace("name='micro_turbojet'", f"name='{unique}'")
    (tmp_path / ASSEMBLY.name).write_text(asm, encoding='utf-8')
    return _run(tmp_path / ASSEMBLY.name)


def _assert_solved_and_named(grown, baseline):
    solve = _file_solve(grown.assembly)
    assert solve.converged
    assert solve.n_iter >= 1
    assert max(abs(v) for v in solve.residuals.values()) < 1e-8
    runner = grown.assembly_solve_result
    assert runner is not None and runner.converged
    assert grown.assembly.n_mates == baseline.assembly.n_mates
    assert _aliases(grown.assembly) == _aliases(baseline.assembly)
    assert _mate_faces(grown.assembly) == _mate_faces(baseline.assembly)


class TestTheExampleMatchesTheFixture:
    """Single source of truth: example bytes == fixture bytes.

    #3027's clash blob pins, volume/mass pins, and
    ``FIXTURE_ROW_MAX_RATIO`` timed fixture all read
    ``tests/fixtures/micro_turbojet/``. Issue #3069 is moving that
    gate. The app opens ``examples/micro_turbojet/``. A second copy
    is the only way to leave that timed path untouched; this test
    fails if anyone edits one tree without the other.
    """

    def test_the_shared_files_are_byte_identical(self):
        missing = []
        drifted = []
        for name in SHARED_NAMES:
            example = EXAMPLES / name
            fixture = TURBOJET_DIR / name
            if not example.is_file() or not fixture.is_file():
                missing.append(name)
                continue
            if not filecmp.cmp(example, fixture, shallow=False):
                drifted.append(name)
        assert not missing, missing
        assert not drifted, drifted

    def test_there_is_no_flat_top_level_copy(self):
        """Layout is the folder, not examples/micro_turbojet.kenforma."""
        assert not (REPO / 'examples' / 'micro_turbojet.kenforma').exists()
        assert ASSEMBLY.is_file()
        assert INDEX.is_file()


class TestItRebuildsClean:

    def test_twenty_one_parts_thirty_instances_sixty_nine_mates(self):
        assert len(PART_FILES) == N_PARTS
        assert 'micro_turbojet_clamp_front.kenforma' not in PART_FILES
        assert 'micro_turbojet_sleeve_front.kenforma' in PART_FILES
        result = _run(ASSEMBLY)
        assembly = result.assembly
        assert assembly is not None
        assert assembly.n_instances == N_INSTANCES
        assert assembly.n_mates == N_MATES
        solve = _file_solve(assembly)
        assert solve.converged
        assert solve.n_iter >= 1
        assert solve.gradient_backend == 'sparse-lm'
        assert max(abs(v) for v in solve.residuals.values()) < 1e-8
        runner = result.assembly_solve_result
        assert runner is not None and runner.converged

    def test_every_mate_names_a_face_that_resolves(self):
        assembly = _run(ASSEMBLY).assembly
        named = _mate_faces(assembly)
        assert len(named) == 2 * N_MATES
        assert all(name for _, _, name in named)


class TestAParameterChangeMovesTheModel:

    def test_shaft_diameter_grows_the_journal(self, tmp_path):
        baseline = _run(ASSEMBLY)
        _copy_tree(tmp_path)
        assert _replace_assignments(tmp_path, SHAFT_ASSIGN, SHAFT_EDIT) == 8
        grown = _renamed(tmp_path)
        _assert_solved_and_named(grown, baseline)
        assert _journal_radius(grown.assembly) == pytest.approx(0.005)
        assert _journal_radius(baseline.assembly) == pytest.approx(0.004)
        # HubBore is SHAFT_DIA + 0.4 mm, so the radius is 5.2 mm
        # at SHAFT_DIA 10 and 4.2 mm at the baseline.
        assert _hub_bore_radius(grown.assembly) == pytest.approx(0.0052)
        assert _hub_bore_radius(baseline.assembly) == pytest.approx(0.0042)
        # The casing did not move, so neither did the hot end.
        assert _world_z(grown.assembly, 'nozzle_ring', 'CasingFlange') == pytest.approx(
            _world_z(baseline.assembly, 'nozzle_ring', 'CasingFlange'))

    def test_casing_length_shifts_the_hot_end_sixteen_millimetres(self, tmp_path):
        baseline = _run(ASSEMBLY)
        _copy_tree(tmp_path)
        assert _replace_assignments(tmp_path, CASING_ASSIGN, CASING_EDIT) == 2
        grown = _renamed(tmp_path)
        _assert_solved_and_named(grown, baseline)
        for name, face in (
            ('nozzle_ring', 'CasingFlange'),
            ('exhaust_cone', 'ConeFlange'),
            ('turbine_wheel', 'HubFront'),
        ):
            delta = _world_z(grown.assembly, name, face) - _world_z(
                baseline.assembly, name, face)
            assert delta == pytest.approx(0.016), (name, delta)
        assert _world_z(grown.assembly, 'outer_liner', 'LocatingTab') == pytest.approx(
            _world_z(baseline.assembly, 'outer_liner', 'LocatingTab'))
        assert _journal_radius(grown.assembly) == pytest.approx(0.004)

    def test_both_edits_together(self, tmp_path):
        baseline = _run(ASSEMBLY)
        _copy_tree(tmp_path)
        assert _replace_assignments(tmp_path, SHAFT_ASSIGN, SHAFT_EDIT) == 8
        assert _replace_assignments(tmp_path, CASING_ASSIGN, CASING_EDIT) == 2
        grown = _renamed(tmp_path)
        _assert_solved_and_named(grown, baseline)
        assert _journal_radius(grown.assembly) == pytest.approx(0.005)
        delta = _world_z(grown.assembly, 'turbine_wheel', 'HubFront') - _world_z(
            baseline.assembly, 'turbine_wheel', 'HubFront')
        assert delta == pytest.approx(0.016)
        assert _world_z(grown.assembly, 'outer_liner', 'LocatingTab') == pytest.approx(
            _world_z(baseline.assembly, 'outer_liner', 'LocatingTab'))


class TestTheTutorialSaysWhatTheModelDoes:

    def test_the_file_header_and_folder_index_agree(self):
        header = ASSEMBLY.read_text(encoding='utf-8').split('import math', 1)[0]
        index = INDEX.read_text(encoding='utf-8')
        for text in (header, index):
            assert 'not a flight engine' in text.lower()
            assert 'examples/micro_turbojet/micro_turbojet.kenforma' in text
        assert 'SHAFT_DIA' in header
        assert 'CASING_LENGTH' in header
        assert 'named face' in header.lower() or 'named faces' in header.lower()
        assert 'WHEEL_DIA' in header
        assert 'lofted' in header.lower()
        assert 'F5' in header or 'kenforma run' in header
        assert 'sixty-nine' in index.lower() or '69 mates' in index.lower()


class TestTheBoltCirclesMatch:

    def test_shared_circles_are_the_same_assignment(self):
        def assignment(filename, token):
            hits = [
                line.strip()
                for line in (EXAMPLES / filename).read_text(encoding='utf-8').splitlines()
                if line.startswith(token + ' =')
            ]
            assert len(hits) == 1, (filename, token, hits)
            return hits[0]

        assert assignment('micro_turbojet_tunnel.kenforma', 'BCD_IF04') == (
            assignment('micro_turbojet_diffuser.kenforma', 'BCD_IF04'))
        assert assignment('micro_turbojet_diffuser.kenforma', 'BCD_IF09') == (
            assignment('micro_turbojet_intake.kenforma', 'BCD_IF09'))
        circle = assignment('micro_turbojet_casing.kenforma', 'BCD_IF11')
        assert circle == assignment('micro_turbojet_exhaust.kenforma', 'BCD_IF11')
        assert circle == assignment('micro_turbojet_ngv.kenforma', 'BCD_IF11')
