"""
tests/test_insert_memo.py
=========================
Memoised part inserts, and B-rep reuse by geometry hash.

An assembly that inserts one file three times used to execute it three
times and, where those parts were evaluated, build three solids keyed
by ``id(part)``. The memo executes it once per assembly load. Each
insert still gets its own ``Part.independent_copy`` (marked so
B-rep reuse applies), so a later edit does not leak across
instances. ``rollback_to`` on one instance's
part leaves the others unchanged, including ``active_features``.
Evaluated solids are shared by ``part_geometry_hash`` plus the
rollback index and the sorted names of the suppressed features.
The hash already folds in an active rollback bar and
``suppressed|true``. The extra fields repeat that and stay as
harmless redundancy. Two instances at different rollback positions
do not share a solid.
``KENFORMA_INSERT_MEMO=0`` is the old path, and the parity test
compares the two.

Run with:
    pytest tests/test_insert_memo.py -v
    pytest tests/test_insert_memo.py -v -m occ
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.assembly.insert_memo import freeze_parameters
from kenforma.geometry.brep_cache import (
    BREP_CACHE_LIMIT,
    brep_reuse_key,
    builds,
    cache_size,
    clear,
    install,
    uninstall,
)
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'

ASSEMBLIES = (
    'angle_bracket.kenforma',
    'bolt_stack.kenforma',
    'engine_mount.kenforma',
    'rocker_arm.kenforma',
    'starfighter.kenforma',
    'transparency_demo.kenforma',
)

BLOCK = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units, material=Material.aluminum())
side = {side}

@part.sketch(part.XY_plane, name='Square')
def square(sk):
    sk.polyline([(0 * mm, 0 * mm), (side, 0 * mm),
                 (side, side), (0 * mm, side)], name='p')
    return sk

part.extrude(square, depth=side, name='Block')
"""

PARAM_BLOCK = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units, material=Material.aluminum())
side = parameters['side']

@part.sketch(part.XY_plane, name='Square')
def square(sk):
    sk.polyline([(0 * mm, 0 * mm), (side, 0 * mm),
                 (side, side), (0 * mm, side)], name='p')
    return sk

part.extrude(square, depth=side, name='Block')
"""

STACK = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='stack', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='Square')
def square(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
    return sk

part.extrude(square, depth=10 * mm, name='Base')

@part.sketch(part.XY_plane, name='BossSketch')
def boss(sk):
    sk.polyline([(2 * mm, 2 * mm), (6 * mm, 2 * mm),
                 (6 * mm, 6 * mm), (2 * mm, 6 * mm)], name='p')
    return sk

part.extrude(boss, depth=4 * mm, name='Boss')
"""

# Three 10×10 mm pads, all extruded as ``Rib``. Depths 5, 50 and 1 mm
# sit side by side, so the volumes add. Only sketch names are unique.
RIBS = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='ribs', units=units, material=Material.aluminum())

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

@part.sketch(part.XY_plane, name='Pad2')
def pad2(sk):
    sk.polyline([(40 * mm, 0 * mm), (50 * mm, 0 * mm),
                 (50 * mm, 10 * mm), (40 * mm, 10 * mm)], name='p')
    return sk

part.extrude(pad0, depth=5 * mm, name='Rib')
part.extrude(pad1, depth=50 * mm, name='Rib')
part.extrude(pad2, depth=1 * mm, name='Rib')
"""

# Sketch ``S1`` and the extrude of that sketch are both named ``S1``.
# Only sketch names have to be unique, so this part loads. The cube
# is 10×10×10 mm.
SAME_NAME = """
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material

units = UnitSystem('mm', 'degree')
part = Part(name='same', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='S1')
def profile(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='p')
    return sk

part.extrude(profile, depth=10 * mm, name='S1')
"""


def _units():
    return UnitSystem(length=mm, angle=degree)


def _write(tmp_path: Path, name: str, source: str) -> Path:
    path = tmp_path / name
    path.write_text(source, encoding='utf-8')
    return path


def _count_runs(monkeypatch):
    calls = []
    real = KenformaRunner._run_body

    def wrapped(self, file_path, **kwargs):
        calls.append(Path(str(file_path)).name)
        return real(self, file_path, **kwargs)

    monkeypatch.setattr(KenformaRunner, '_run_body', wrapped)
    return calls


def _assembly(tmp_path: Path) -> Assembly:
    return Assembly(name='memo', units=_units(), base_path=tmp_path)


# ── Key rules that do not need a solid ───────────────────────────────────────


class TestMemoKey:

    def test_omitted_parameters_do_not_share_with_an_empty_mapping(self):
        assert freeze_parameters(None) != freeze_parameters({})

    def test_equal_parameter_mappings_share_a_key(self):
        assert freeze_parameters({'side': 10 * mm}) == freeze_parameters(
            {'side': 10 * mm})

    def test_different_parameter_values_do_not_share_a_key(self):
        assert freeze_parameters({'side': 10 * mm}) != freeze_parameters(
            {'side': 20 * mm})

    def test_true_and_one_do_not_share_a_key(self):
        """``True == 1`` in Python. The memo must not treat them as one entry."""
        assert freeze_parameters(True) != freeze_parameters(1)
        assert freeze_parameters({'flag': True}) != freeze_parameters(
            {'flag': 1})
        assert freeze_parameters(False) != freeze_parameters(0)

    def test_the_reuse_key_appends_rollback_and_sorted_suppressed_names(self):
        """On top of the geometry hash.

        The hash already carries the bar and ``suppressed|true``.
        The suffix repeats them. The names are sorted so feature
        order is not a second key. A failure while reading either
        field is uncacheable.
        """
        class _Feature:
            def __init__(self, name, suppressed=False):
                self.name = name
                self.kind = 'extrude'
                self.suppressed = suppressed
                self.params = {}

        class _Keyed:
            _rollback_index = 1
            _features = (
                _Feature('Zed', True),
                _Feature('Alpha', True),
                _Feature('Mid', False),
            )

        key = brep_reuse_key(_Keyed())
        assert key is not None
        assert key.startswith('sha256:')
        assert key.endswith('|rollback=1|suppressed=Alpha,Zed|ghv=1')

        class _Unreadable:
            @property
            def rollback_index(self):
                raise RuntimeError('no bar')

        assert brep_reuse_key(_Unreadable()) is None

    def test_skipped_dependents_are_appended_to_the_reuse_key(self):
        """A pattern of a suppressed pattern is not in the solid.

        ``active_feature_nodes`` leaves it out.
        ``skipped_dependents`` names it. The key is the geometry
        hash plus the rollback index and the sorted suppressed
        names, with those skipped names appended. No skipped copies
        leaves the key in the form above.
        """

        class Node:
            def __init__(self, name, kind, suppressed=False, params=None):
                self.name = name
                self.kind = kind
                self.suppressed = suppressed
                self.params = {} if params is None else params

        class _Part:
            _rollback_index = None
            _features = (
                Node('Plate', 'extrude'),
                Node('Cut1', 'cut_extrude'),
                Node('Row', 'pattern_linear', suppressed=True,
                     params={'feature': 'Cut1'}),
                Node('Bolt', 'pattern_linear', params={'feature': 'Row'}),
                Node('Mir', 'mirror', params={'feature': 'Bolt'}),
            )

        key = brep_reuse_key(_Part())
        assert key is not None
        assert key.startswith('sha256:')
        assert key.endswith(
            '|rollback=None|suppressed=Row|skipped=Bolt,Mir|ghv=1'
        )

    def test_a_geometry_hash_version_bump_changes_the_key(self, monkeypatch):
        """The key ends with ``|ghv=`` so a bump cannot reuse a solid.

        The digest header names the version too. Both move.
        """
        import kenforma.geometry.hashing as hashing

        class _Keyed:
            _rollback_index = None
            _features = ()

        before = brep_reuse_key(_Keyed())
        assert before.endswith('|ghv=1')
        monkeypatch.setattr(hashing, 'GEOMETRY_HASH_VERSION', 2)
        after = brep_reuse_key(_Keyed())
        assert after.endswith('|ghv=2')
        assert after != before

    def test_repeated_feature_names_are_uncacheable(self):
        """Two features named Rib cannot share a memo entry.

        Face identifiers collide, and the suppressed-name list is
        keyed by name. Unique names still produce a key.
        """

        class _Feature:
            def __init__(self, name):
                self.name = name
                self.suppressed = False
                self.kind = 'extrude'
                self.params = {}
                self.children = ()

        class _Part:
            _rollback_index = None
            _features = (_Feature('Rib'), _Feature('Rib'))

        assert brep_reuse_key(_Part()) is None

        class _Unique(_Part):
            _features = (_Feature('Rib'), _Feature('Web'))

        assert brep_reuse_key(_Unique()) is not None

    def test_a_repeated_name_on_a_nested_child_is_uncacheable(self):
        """A duplicate hung on ``children`` is outside ``_features``.

        The geometry hash walks the flat list only. The reuse key
        also walks nested children, so this part is uncacheable.
        The flat list itself does not repeat.
        """

        class _Feature:
            def __init__(self, name, children=()):
                self.name = name
                self.suppressed = False
                self.kind = 'extrude'
                self.params = {}
                self.children = list(children)

        hidden = _Feature('Body')
        body = _Feature('Body', children=[hidden])

        class _Part:
            _rollback_index = None
            _features = (body,)

        assert [node.name for node in _Part._features].count('Body') == 1
        assert hidden not in _Part._features
        assert brep_reuse_key(_Part()) is None

    def test_a_sketch_and_a_feature_sharing_a_name_are_uncacheable(self):
        """Sketch names must be unique. A feature may reuse one.

        ``geometry_hash_components`` stores both under that one name,
        so the key refuses the part instead of keeping the last write.
        """

        class _Feature:
            def __init__(self, name, kind):
                self.name = name
                self.kind = kind
                self.suppressed = False
                self.children = ()

        class _Part:
            _rollback_index = None
            _features = (
                _Feature('S1', 'sketch'),
                _Feature('S1', 'extrude'),
            )

        assert brep_reuse_key(_Part()) is None

    def test_rollback_and_suppress_change_the_hash_and_miss_the_memo(self):
        """Hash v2 folds the bar in. The key still appends it.

        ``part_geometry_hash`` writes ``rollback|<index>`` while the
        bar is down, and ``suppressed|true`` on a suppressed feature.
        Either change misses a memo entry. The key still appends
        ``|rollback=`` and ``|suppressed=``. Those fields repeat the
        hash. This test does not bump ``GEOMETRY_HASH_VERSION``.
        """
        from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION

        assert GEOMETRY_HASH_VERSION == 1
        part = KenformaRunner().run(str(EXAMPLES / 'bolt.kenforma')).part
        original_hash = part_geometry_hash(part)
        original_key = brep_reuse_key(part)
        part.rollback_to('ShankBody')
        assert part.rollback_index is not None
        rolled_hash = part_geometry_hash(part)
        assert rolled_hash != original_hash
        assert brep_reuse_key(part) != original_key
        assert original_hash not in brep_reuse_key(part)
        assert f'|rollback={part.rollback_index!r}|' in brep_reuse_key(part)
        part.clear_rollback()
        assert part_geometry_hash(part) == original_hash
        assert brep_reuse_key(part) == original_key
        part.suppress(part.get_feature('HeadBody'))
        assert part_geometry_hash(part) != original_hash
        assert brep_reuse_key(part) != original_key
        assert original_hash not in brep_reuse_key(part)
        assert '|suppressed=HeadBody' in brep_reuse_key(part)

    def test_a_changed_step_file_changes_the_reuse_key(self, tmp_path):
        """The key is the file on disk, not the hash stored when the part ran."""
        step = tmp_path / 'box.step'
        step.write_bytes(b'cube-10')
        part_file = tmp_path / 'p.kenforma'
        part_file.write_text('part = None\n', encoding='utf-8')

        class _Import:
            name = 'Imp'
            kind = 'import_step'
            suppressed = False
            params = {'path': str(step), 'content_hash': 'sha256:stale'}

        class _Part:
            _features = (_Import(),)
            _rollback_index = None
            _source_path = str(part_file)

        before = brep_reuse_key(_Part())
        assert 'cube-10' not in (before or '')
        assert before is not None and '|step=Imp=' in before
        # Same length, and the old mtime put back. A process-wide
        # cache keyed on path, mtime and size would keep the old hash.
        import os
        stamp = step.stat().st_mtime_ns
        step.write_bytes(b'cube-20')
        os.utime(step, ns=(stamp, stamp))
        assert step.stat().st_size == len(b'cube-10')
        assert step.stat().st_mtime_ns == stamp
        after = brep_reuse_key(_Part())
        assert after != before
        assert _Import.params['content_hash'] == 'sha256:stale'
        step.unlink()
        assert brep_reuse_key(_Part()) is None

    def test_an_imported_step_digest_is_computed_once(
            self, tmp_path, monkeypatch):
        """Many instances of one STEP file hash that file once."""
        import kenforma.geometry.brep_cache as brep_cache
        import kenforma.geometry.step_import as step_import

        step = tmp_path / 'box.step'
        step.write_bytes(b'cube-10')
        part_file = tmp_path / 'p.kenforma'
        part_file.write_text('part = None\n', encoding='utf-8')

        class _Import:
            name = 'Imp'
            kind = 'import_step'
            suppressed = False
            params = {'path': str(step)}

        class _Part:
            _features = (_Import(),)
            _rollback_index = None
            _source_path = str(part_file)

        calls = {'n': 0}
        real = step_import.hash_step_file

        def counted(path):
            calls['n'] += 1
            return real(path)

        monkeypatch.setattr(step_import, 'hash_step_file', counted)
        from kenforma.assembly.insert_memo import run_memo_scope
        clear()
        # One run hashes the file once. The next run reads it again.
        with run_memo_scope():
            first = brep_reuse_key(_Part())
            second = brep_reuse_key(_Part())
        assert first is not None and first == second
        assert calls['n'] == 1
        with run_memo_scope():
            again = brep_reuse_key(_Part())
        assert again == first
        assert calls['n'] == 2

    def test_a_nested_scope_keeps_the_outer_digest_and_an_exception_resets_it(
            self, tmp_path, monkeypatch):
        """A nested run shares the outer digest dict.

        An exception inside the nested run leaves that dict in place.
        An exception in the outer run resets it, and the next call
        reads the file again.
        """
        import kenforma.geometry.step_import as step_import
        from kenforma.assembly.insert_memo import (
            current_step_digests, run_memo_scope,
        )

        step = tmp_path / 'box.step'
        step.write_bytes(b'cube-10')
        part_file = tmp_path / 'p.kenforma'
        part_file.write_text('part = None\n', encoding='utf-8')

        class _Import:
            name = 'Imp'
            kind = 'import_step'
            suppressed = False
            params = {'path': str(step)}

        class _Part:
            _features = (_Import(),)
            _rollback_index = None
            _source_path = str(part_file)

        calls = {'n': 0}
        real = step_import.hash_step_file

        def counted(path):
            calls['n'] += 1
            return real(path)

        monkeypatch.setattr(step_import, 'hash_step_file', counted)
        clear()
        with run_memo_scope() as outer_memo:
            outer_digests = current_step_digests()
            assert outer_digests is not None
            assert brep_reuse_key(_Part()) is not None
            assert calls['n'] == 1
            with run_memo_scope() as nested_memo:
                assert nested_memo is outer_memo
                assert current_step_digests() is outer_digests
                assert brep_reuse_key(_Part()) is not None
                assert calls['n'] == 1
            try:
                with run_memo_scope():
                    assert current_step_digests() is outer_digests
                    raise RuntimeError('nested')
            except RuntimeError:
                pass
            assert current_step_digests() is outer_digests
            assert brep_reuse_key(_Part()) is not None
            assert calls['n'] == 1
        assert current_step_digests() is None
        try:
            with run_memo_scope():
                assert brep_reuse_key(_Part()) is not None
                assert calls['n'] == 2
                raise RuntimeError('outer')
        except RuntimeError:
            pass
        assert current_step_digests() is None
        assert brep_reuse_key(_Part()) is not None
        assert calls['n'] == 3

    def test_install_leaves_the_evaluator_alone_when_the_memo_is_off(
            self, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        uninstall()
        monkeypatch.setenv('KENFORMA_INSERT_MEMO', '0')
        install()
        assert getattr(
            FeatureEvaluator.evaluate, '_kenforma_brep_reuse', False,
        ) is False
        monkeypatch.setenv('KENFORMA_INSERT_MEMO', '1')
        install()
        assert getattr(
            FeatureEvaluator.evaluate, '_kenforma_brep_reuse', False,
        ) is True

    def test_the_lock_holds_get_and_move_together(self):
        """``move_to_end`` raises if the key was evicted after ``get``.

        That pair is what the lock holds. A hammer of lookup and
        remember under the lock does not raise ``KeyError``. The
        hammer itself is not a proof that the lock is required.
        """
        import threading
        from collections import OrderedDict

        import kenforma.geometry.brep_cache as brep_cache

        bare = OrderedDict([('a', 1), ('b', 2)])
        assert bare.get('a') == 1
        del bare['a']
        with pytest.raises(KeyError):
            bare.move_to_end('a')

        brep_cache.clear()
        previous = brep_cache.BREP_CACHE_LIMIT
        brep_cache.BREP_CACHE_LIMIT = 2
        errors = []

        def worker(index):
            try:
                for n in range(80):
                    brep_cache._remember((index, n), (n, [], [], []))
                    brep_cache._lookup((index, n % 4))
                    brep_cache._lookup((0, 0))
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=worker, args=(index,))
            for index in range(8)
        ]
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        finally:
            brep_cache.BREP_CACHE_LIMIT = previous
            brep_cache.clear()
        assert errors == []


# ── One execution per geometry, diagnostics at every insert ──────────────────


class TestInsertExecutesOnce:

    def test_three_inserts_of_one_file_execute_it_once(self, tmp_path, monkeypatch):
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='10.0 * mm'))
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        instances = [
            asm.insert('block.kenforma', name=f'b{i}') for i in range(3)
        ]
        assert calls.count('block.kenforma') == 1
        assert [inst.part is not None for inst in instances] == [True, True, True]
        assert instances[0].part is not instances[1].part
        assert instances[1].part is not instances[2].part
        assert part_geometry_hash(instances[0].part) == part_geometry_hash(
            instances[1].part) == part_geometry_hash(instances[2].part)

    def test_every_memoised_insert_is_marked_to_share_brep(self, tmp_path):
        """Every memoised insert, including the first, shares B-rep.

        ``independent_copy`` / ``_prepare_independent_copy`` set
        ``_kenforma_share_brep``. Without the mark, instance 1 rebuilds
        its solid on every evaluate. Undo-group state matches a copy.
        """
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='10.0 * mm'))
        asm = _assembly(tmp_path)
        instances = [
            asm.insert('block.kenforma', name=f'b{i}') for i in range(3)
        ]
        for inst in instances:
            part = inst.part
            assert getattr(part, '_kenforma_share_brep', False) is True
            assert part._undo_group_depth == 0
            assert part._undo_group_label is None
            assert part._undo_group_dirty is False
            assert part._undo_group_tokens == []
            assert part._undo_group_savepoints == []

    def test_a_later_insert_still_copies_the_unmutated_prototype(
            self, tmp_path, monkeypatch):
        """The rule: an edit after insert stays on that instance's Part.

        The memo keeps a prototype and returns ``independent_copy``.
        Suppressing the first insert does not suppress the second, and
        a third insert taken after that edit is still the original
        geometry. Pattern copies are a different rule — they share the
        seed Part on purpose — and are not what this memo returns.
        """
        path = _write(tmp_path, 'block.kenforma', BLOCK.format(side='11.0 * mm'))
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        first = asm.insert(path.name, name='first')
        second = asm.insert(path.name, name='second')
        first.part.suppress(first.part.get_feature('Block'))
        third = asm.insert(path.name, name='third')
        assert calls.count('block.kenforma') == 1
        assert first.part.get_feature('Block').suppressed is True
        assert second.part.get_feature('Block').suppressed is False
        assert third.part.get_feature('Block').suppressed is False
        assert part_geometry_hash(first.part) != part_geometry_hash(second.part)
        assert part_geometry_hash(second.part) == part_geometry_hash(third.part)

    def test_rollback_on_one_instance_leaves_the_others_unchanged(
            self, tmp_path, monkeypatch):
        """A UI rollback calls ``Part.rollback_to`` on that instance's Part.

        The memo hands out a separate ``independent_copy`` per insert, so
        the bar does not leak into another instance or into a later
        insert that shares the memo entry. Geometry (the hash and the
        feature flags) and ``active_features`` of the others stay put.
        """
        _write(tmp_path, 'stack.kenforma', STACK)
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        first = asm.insert('stack.kenforma', name='first')
        second = asm.insert('stack.kenforma', name='second')

        def geometry(part):
            return (
                part_geometry_hash(part),
                tuple((f.name, bool(f.suppressed)) for f in part._features),
            )

        def live(part):
            return tuple(f.name for f in part.active_features)

        untouched_geometry = geometry(second.part)
        untouched_live = live(second.part)
        assert first.part is not second.part
        assert live(first.part) == untouched_live
        assert 'Boss' in untouched_live

        first.part.rollback_to('Base')
        assert first.part.rollback_index is not None
        assert 'Boss' not in live(first.part)
        assert 'Base' in live(first.part)
        assert second.part.rollback_index is None
        assert geometry(second.part) == untouched_geometry
        assert live(second.part) == untouched_live

        third = asm.insert('stack.kenforma', name='third')
        assert calls.count('stack.kenforma') == 1
        assert third.part is not first.part
        assert third.part.rollback_index is None
        assert geometry(third.part) == untouched_geometry
        assert live(third.part) == untouched_live

    def test_different_parameters_execute_separately(self, tmp_path, monkeypatch):
        _write(tmp_path, 'block.kenforma', PARAM_BLOCK)
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        small = asm.insert('block.kenforma', name='small',
                           parameters={'side': 8 * mm})
        large = asm.insert('block.kenforma', name='large',
                           parameters={'side': 14 * mm})
        again = asm.insert('block.kenforma', name='small_again',
                           parameters={'side': 8 * mm})
        assert calls.count('block.kenforma') == 2
        assert part_geometry_hash(small.part) != part_geometry_hash(large.part)
        assert part_geometry_hash(small.part) == part_geometry_hash(again.part)
        assert small.part is not again.part

    def test_true_and_one_execute_separately(self, tmp_path, monkeypatch):
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='10.0 * mm'))
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        asm.insert('block.kenforma', name='yes', parameters={'flag': True})
        asm.insert('block.kenforma', name='one', parameters={'flag': 1})
        asm.insert('block.kenforma', name='yes_again', parameters={'flag': True})
        assert calls.count('block.kenforma') == 2

    def test_two_assembly_loads_do_not_share_a_memo(self, tmp_path, monkeypatch):
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='12.0 * mm'))
        calls = _count_runs(monkeypatch)
        first = _assembly(tmp_path)
        first.insert('block.kenforma', name='a')
        first.insert('block.kenforma', name='b')
        second = _assembly(tmp_path)
        second.insert('block.kenforma', name='c')
        assert calls.count('block.kenforma') == 2

    def test_one_runner_run_shares_the_memo_across_assemblies(
            self, tmp_path, monkeypatch):
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='13.0 * mm'))
        assembly = _write(tmp_path, 'both.kenforma', """
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='both', units=units, base_path=__file__)
assembly.insert('block.kenforma', name='a')
assembly.insert('block.kenforma', name='b')
other = Assembly(name='other', units=units, base_path=__file__)
other.insert('block.kenforma', name='c')
""")
        calls = _count_runs(monkeypatch)
        result = KenformaRunner().run(str(assembly))
        assert result.success, result.errors
        assert calls.count('block.kenforma') == 1
        parts = [inst.part for inst in result.assembly.instances]
        assert len(parts) == 2
        assert parts[0] is not parts[1]
        assert part_geometry_hash(parts[0]) == part_geometry_hash(parts[1])

    def test_warnings_and_errors_are_reported_at_every_insert(
            self, tmp_path, monkeypatch):
        _write(tmp_path, 'empty.kenforma', 'x = 1\n')
        _write(tmp_path, 'bad.kenforma', "raise RuntimeError('nope')\n")
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        asm.insert('empty.kenforma', name='e1')
        asm.insert('empty.kenforma', name='e2')
        asm.insert('bad.kenforma', name='b1')
        asm.insert('bad.kenforma', name='b2')
        assert calls.count('empty.kenforma') == 1
        assert calls.count('bad.kenforma') == 1
        assert asm.warnings == [
            'empty.kenforma: No Part or Assembly found in namespace. '
            "Add 'part = Part()' or 'assembly = Assembly()' to your .kenforma file.",
            'empty.kenforma: No Part or Assembly found in namespace. '
            "Add 'part = Part()' or 'assembly = Assembly()' to your .kenforma file.",
        ]
        assert asm.errors == [
            'bad.kenforma: Execution error: nope',
            'bad.kenforma: Execution error: nope',
        ]

    def test_the_env_switch_executes_every_insert(self, tmp_path, monkeypatch):
        monkeypatch.setenv('KENFORMA_INSERT_MEMO', '0')
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='9.0 * mm'))
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        for i in range(3):
            asm.insert('block.kenforma', name=f'b{i}')
        assert calls.count('block.kenforma') == 3


# ── Solids: one build, placement stays off the shared shape ──────────────────


@pytest.mark.occ
class TestBrepReuse:

    def setup_method(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    def test_three_inserts_evaluate_one_solid(self, tmp_path, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        _write(tmp_path, 'block.kenforma', BLOCK.format(side='15.0 * mm'))
        calls = _count_runs(monkeypatch)
        asm = _assembly(tmp_path)
        instances = [asm.insert('block.kenforma', name=f'b{i}') for i in range(3)]
        clear()
        solids = []
        for inst in instances:
            _compound, shapes = FeatureEvaluator(inst.part).evaluate()
            solids.append(shapes[0])
        assert calls.count('block.kenforma') == 1
        assert builds() == 1
        assert solids[0] is solids[1] is solids[2]

    def test_the_env_switch_evaluates_every_instance(self, tmp_path, monkeypatch):
        from kenforma.export.step import FeatureEvaluator

        # ``install`` does not patch while the memo is off, so a worker
        # that already patched is uninstalled first. The counter lives
        # on that wrapper and stays at zero. Each insert still builds.
        uninstall()
        monkeypatch.setenv('KENFORMA_INSERT_MEMO', '0')
        _write(tmp_path, 'block.kenforma', BLOCK.format(side='16.0 * mm'))
        asm = _assembly(tmp_path)
        instances = [asm.insert('block.kenforma', name=f'b{i}') for i in range(3)]
        clear()
        solids = [
            FeatureEvaluator(inst.part).evaluate()[1][0] for inst in instances
        ]
        assert builds() == 0
        assert solids[0] is not solids[1]
        assert solids[1] is not solids[2]

    def test_placement_is_not_baked_into_the_shared_solid(self, tmp_path):
        from kenforma.assembly.clash import _bnd, _placed_solid
        from kenforma.export.step import FeatureEvaluator

        _write(tmp_path, 'block.kenforma', BLOCK.format(side='17.0 * mm'))
        asm = _assembly(tmp_path)
        home = asm.insert('block.kenforma', name='home')
        moved = asm.insert('block.kenforma', name='moved')
        moved.translate(30 * mm, 0 * mm, 0 * mm)
        clear()
        shared = FeatureEvaluator(home.part).evaluate()[1][0]
        before = _bnd(shared)
        placed = _placed_solid(moved, {})
        assert _bnd(shared) == before
        assert _bnd(placed) != before
        assert FeatureEvaluator(moved.part).evaluate()[1][0] is shared

    def _evaluated(self, part):
        from kenforma.export.step import FeatureEvaluator
        return FeatureEvaluator(part).evaluate()[1][0]

    def _shape_volume(self, shape) -> float:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return float(props.Mass())

    def _rib_extrudes(self, part):
        return [
            feature for feature in part._features
            if feature.kind == 'extrude' and feature.name == 'Rib'
        ]

    def _two_ribs(self, tmp_path):
        """Two inserts. ``a`` suppresses Rib #0, ``b`` suppresses Rib #1."""
        _write(tmp_path, 'ribs.kenforma', RIBS)
        asm = _assembly(tmp_path)
        first = asm.insert('ribs.kenforma', name='a')
        second = asm.insert('ribs.kenforma', name='b')
        first.part.suppress(self._rib_extrudes(first.part)[0])
        second.part.suppress(self._rib_extrudes(second.part)[1])
        return first, second

    def test_unique_feature_names_still_hit_the_memo(self, tmp_path):
        """A part whose feature names are unique still stores one solid."""
        from kenforma.export.step import FeatureEvaluator

        _write(tmp_path, 'block.kenforma', BLOCK.format(side='14.0 * mm'))
        asm = _assembly(tmp_path)
        instances = [asm.insert('block.kenforma', name=f'b{i}') for i in range(2)]
        clear()
        solids = [
            FeatureEvaluator(inst.part).evaluate()[1][0] for inst in instances
        ]
        assert builds() == 1
        assert cache_size() == 1
        assert solids[0] is solids[1]

    def test_repeated_rib_names_evaluate_separate_volumes(self, tmp_path):
        """Suppressing a different Rib must not reuse the other solid.

        Rib #0 is 5 mm, Rib #1 is 50 mm, Rib #2 is 1 mm, each on a
        10×10 mm pad. Instance a drops Rib #0 (5100 mm³). Instance b
        drops Rib #1 (600 mm³). The name-keyed hash would serve 5100
        for both. A repeated name is uncacheable, so nothing is stored.
        """
        first, second = self._two_ribs(tmp_path)
        assert brep_reuse_key(first.part) is None
        assert brep_reuse_key(second.part) is None
        clear()
        volume_a = self._volume(first.part)
        volume_b = self._volume(second.part)
        assert volume_a == pytest.approx(5100.0, rel=1e-6)
        assert volume_b == pytest.approx(600.0, rel=1e-6)
        assert builds() == 2
        assert cache_size() == 0

    def test_repeated_rib_names_do_not_share_a_clash_solid(self, tmp_path):
        """Clash placement evaluates each repeated-name part on its own.

        ``brep_reuse_key`` is ``None``, so ``local_solids`` is keyed
        by ``('id', id(part))`` rather than ``('hash', ...)``.
        """
        from kenforma.assembly.clash import _placed_solid

        first, second = self._two_ribs(tmp_path)
        clear()
        local_solids = {}
        placed_a = _placed_solid(first, local_solids)
        placed_b = _placed_solid(second, local_solids)
        assert self._shape_volume(placed_a) == pytest.approx(5100.0, rel=1e-6)
        assert self._shape_volume(placed_b) == pytest.approx(600.0, rel=1e-6)
        assert list(local_solids) == [
            ('id', id(first.part)),
            ('id', id(second.part)),
        ]
        assert cache_size() == 0

    def _volume_with_memo(self, part, monkeypatch, enabled: bool) -> float:
        monkeypatch.setenv('KENFORMA_INSERT_MEMO', '1' if enabled else '0')
        clear()
        return self._volume(part)

    def test_a_nested_child_repeated_name_keeps_the_solid(
            self, tmp_path, monkeypatch):
        """A repeated name outside ``_features`` is uncacheable.

        The insert is a 10 mm cube. A second ``FeatureNode`` named
        ``Block`` is appended to that extrude's children and is not
        in ``_features``. The key is ``None``. The cube stays
        1000 mm³ with the memo on and with it off, and nothing is stored.
        """
        from kenforma.part import FeatureNode

        _write(tmp_path, 'body.kenforma', BLOCK.format(side='10.0 * mm'))
        part = _assembly(tmp_path).insert('body.kenforma', name='body').part
        flat = [feature.name for feature in part._features]
        assert flat.count('Block') == 1
        hidden = FeatureNode(name='Block', kind='extrude', params={})
        part.get_feature('Block').children.append(hidden)
        assert hidden not in part._features
        assert brep_reuse_key(part) is None
        assert self._volume_with_memo(part, monkeypatch, True) == pytest.approx(
            1000.0, rel=1e-6)
        assert cache_size() == 0
        assert self._volume_with_memo(part, monkeypatch, False) == pytest.approx(
            1000.0, rel=1e-6)
        assert cache_size() == 0

    def test_a_sketch_and_feature_sharing_a_name_keeps_the_solid(
            self, tmp_path, monkeypatch):
        """Sketch ``S1`` and extrude ``S1`` do not share a memo entry.

        The part loads, because only sketch names have to be unique.
        The key is ``None``. The 10 mm cube is 1000 mm³ with the memo
        on and with it off.
        """
        _write(tmp_path, 'same.kenforma', SAME_NAME)
        part = _assembly(tmp_path).insert('same.kenforma', name='same').part
        kinds = [(feature.kind, feature.name) for feature in part._features]
        assert ('sketch', 'S1') in kinds
        assert ('extrude', 'S1') in kinds
        assert brep_reuse_key(part) is None
        assert self._volume_with_memo(part, monkeypatch, True) == pytest.approx(
            1000.0, rel=1e-6)
        assert cache_size() == 0
        assert self._volume_with_memo(part, monkeypatch, False) == pytest.approx(
            1000.0, rel=1e-6)
        assert cache_size() == 0

    def test_different_rollback_positions_do_not_share_a_brep(
            self, tmp_path):
        _write(tmp_path, 'stack.kenforma', STACK)
        asm = _assembly(tmp_path)
        full = asm.insert('stack.kenforma', name='full')
        rolled = asm.insert('stack.kenforma', name='rolled')
        rolled.part.rollback_to('Base')
        assert part_geometry_hash(full.part) != part_geometry_hash(rolled.part)
        assert brep_reuse_key(full.part) != brep_reuse_key(rolled.part)
        clear()
        full_solid = self._evaluated(full.part)
        rolled_solid = self._evaluated(rolled.part)
        assert builds() == 2
        assert full_solid is not rolled_solid
        assert self._evaluated(full.part) is full_solid
        assert builds() == 2

    def test_suppressing_one_instance_does_not_reuse_the_other_shape(
            self, tmp_path):
        _write(tmp_path, 'stack.kenforma', STACK)
        asm = _assembly(tmp_path)
        plain = asm.insert('stack.kenforma', name='plain')
        cut = asm.insert('stack.kenforma', name='cut')
        cut.part.suppress(cut.part.get_feature('Boss'))
        assert part_geometry_hash(plain.part) != part_geometry_hash(cut.part)
        assert brep_reuse_key(plain.part) != brep_reuse_key(cut.part)
        assert '|suppressed=Boss' in brep_reuse_key(cut.part)
        clear()
        plain_solid = self._evaluated(plain.part)
        cut_solid = self._evaluated(cut.part)
        assert builds() == 2
        assert plain_solid is not cut_solid
        assert self._evaluated(plain.part) is plain_solid
        assert builds() == 2

    def _volume(self, part) -> float:
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        solid = self._evaluated(part)
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        return float(props.Mass())

    def _active_only_volume(self, part) -> float:
        """Volume of a part that contains only ``part``'s active features.

        No rollback bar and nothing suppressed, and not in the share
        cache, so this is a fresh build of that active set.
        """
        from kenforma.part.active import active_feature_nodes

        clone = part.independent_copy()
        clone._kenforma_share_brep = False
        names = [node.name for node in active_feature_nodes(part)]
        clone._features = [f for f in clone._features if f.name in names]
        clone._rollback_index = None
        for feature in clone._features:
            feature.suppressed = False
        clone._feature_index = {f.name: f for f in clone._features}
        return self._volume(clone)

    def test_suppression_and_rollback_change_the_evaluated_solid(self):
        """The evaluator builds the active features only.

        Rolled and suppressed volumes differ from the full bolt and
        match a build of just those active features. Each state is its
        own cache entry. Restoring the state hits the first entry.
        """
        part = KenformaRunner().run(str(EXAMPLES / 'bolt.kenforma')).part
        part = part.independent_copy()
        clear()
        install()

        full_key = brep_reuse_key(part)
        full = self._volume(part)
        assert builds() == 1
        assert full == pytest.approx(self._active_only_volume(part))

        part.rollback_to('ShankBody')
        rolled_key = brep_reuse_key(part)
        before = builds()
        rolled = self._volume(part)
        assert rolled_key != full_key
        assert rolled != pytest.approx(full)
        assert builds() == before + 1
        assert rolled == pytest.approx(self._active_only_volume(part))

        part.clear_rollback()
        assert brep_reuse_key(part) == full_key
        before = builds()
        assert self._volume(part) == pytest.approx(full)
        assert builds() == before

        part.suppress(part.get_feature('HeadBody'))
        suppressed_key = brep_reuse_key(part)
        before = builds()
        suppressed = self._volume(part)
        assert suppressed_key != full_key
        assert suppressed != pytest.approx(full)
        assert builds() == before + 1
        assert suppressed == pytest.approx(self._active_only_volume(part))

        part.unsuppress(part.get_feature('HeadBody'))
        assert brep_reuse_key(part) == full_key
        before = builds()
        assert self._volume(part) == pytest.approx(full)
        assert builds() == before

    def test_a_cache_hit_replays_the_skip_warning(self, tmp_path):
        """A pattern of a suppressed pattern is left out of the solid.

        The evaluator records one skip warning with the solid. The next
        evaluate is a cache hit and still carries that warning.
        """
        from kenforma.export.step import FeatureEvaluator

        _write(tmp_path, 'stack.kenforma', STACK)
        part = KenformaRunner().run(str(tmp_path / 'stack.kenforma')).part
        row = part.pattern_linear(
            part.get_feature('Boss'), direction='+X',
            spacing=20 * mm, count=2, name='Row')
        part.pattern_linear(
            row, direction='+Y', spacing=20 * mm, count=2, name='Grid')
        part.suppress(row)
        part = part.independent_copy()
        assert '|skipped=Grid' in brep_reuse_key(part)
        clear()
        install()

        first = FeatureEvaluator(part)
        first.evaluate()
        assert builds() == 1
        skipped = [
            warning for warning in first.warnings
            if "Feature 'Grid'" in warning and 'skipped' in warning
        ]
        assert len(skipped) == 1

        second = FeatureEvaluator(part)
        second.evaluate()
        assert builds() == 1
        assert list(second.warnings) == list(first.warnings)

    def test_a_reused_evaluator_miss_then_hit_replays_one_skip_warning(
            self, tmp_path):
        """A second miss on one evaluator must not cache two warnings.

        ``evaluate`` appends. After a hit, ``clear()``, and another
        miss, the evaluator's own list holds both calls. The cache
        stores only the warnings that call appended, so the following
        hit replays one skip warning.
        """
        from kenforma.export.step import FeatureEvaluator

        _write(tmp_path, 'stack.kenforma', STACK)
        part = KenformaRunner().run(str(tmp_path / 'stack.kenforma')).part
        row = part.pattern_linear(
            part.get_feature('Boss'), direction='+X',
            spacing=20 * mm, count=2, name='Row')
        part.pattern_linear(
            row, direction='+Y', spacing=20 * mm, count=2, name='Grid')
        part.suppress(row)
        part = part.independent_copy()
        clear()
        install()

        def skip_warnings(evaluator):
            return [
                warning for warning in evaluator.warnings
                if "Feature 'Grid'" in warning and 'skipped' in warning
            ]

        reused = FeatureEvaluator(part)
        reused.evaluate()
        assert builds() == 1
        assert len(skip_warnings(reused)) == 1
        reused.evaluate()
        assert builds() == 1
        assert len(skip_warnings(reused)) == 1

        clear()
        reused.evaluate()
        assert builds() == 1
        reused.evaluate()
        assert builds() == 1
        assert len(skip_warnings(reused)) == 1

    def test_a_geometry_hash_version_bump_misses_the_cache(
            self, tmp_path, monkeypatch):
        """A version bump changes ``|ghv=`` and misses the cached solid."""
        import kenforma.geometry.hashing as hashing

        _write(tmp_path, 'block.kenforma', BLOCK.format(side='12.0 * mm'))
        part = KenformaRunner().run(str(tmp_path / 'block.kenforma')).part
        part = part.independent_copy()
        clear()
        install()
        assert brep_reuse_key(part).endswith('|ghv=1')
        self._evaluated(part)
        assert builds() == 1
        monkeypatch.setattr(hashing, 'GEOMETRY_HASH_VERSION', 2)
        assert brep_reuse_key(part).endswith('|ghv=2')
        self._evaluated(part)
        assert builds() == 2
        self._evaluated(part)
        assert builds() == 2

    def test_overwriting_an_imported_step_cube_is_not_a_cache_hit(
            self, tmp_path):
        """A 10 mm cube overwritten with a 20 mm cube is 8000 mm³, not 1000."""
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        step = tmp_path / 'box.step'

        def write_cube(side: float) -> None:
            writer = STEPControl_Writer()
            writer.Transfer(
                BRepPrimAPI_MakeBox(side, side, side).Shape(),
                STEPControl_AsIs,
            )
            assert writer.Write(str(step)) == 1

        write_cube(10.0)
        source = (
            "from kenforma.units import UnitSystem, mm, degree\n"
            "from kenforma.part import Part, Material\n"
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='imp', units=units, material=Material.aluminum())\n"
            f"part.import_step({str(step)!r}, name='Imp')\n"
        )
        _write(tmp_path, 'imp.kenforma', source)
        asm = _assembly(tmp_path)
        first = asm.insert('imp.kenforma', name='p1')
        second = asm.insert('imp.kenforma', name='p2')
        clear()
        small = self._volume(first.part)
        assert small == pytest.approx(1000.0, rel=1e-6)
        write_cube(20.0)
        large = self._volume(second.part)
        assert large == pytest.approx(8000.0, rel=1e-6)
        assert large != pytest.approx(small)

    def test_a_same_size_step_rewrite_with_the_old_mtime_is_not_a_cache_hit(
            self, tmp_path, monkeypatch):
        """A 10 mm cube replaced by a 20 mm cube, same length, old mtime.

        ``_write_cube`` makes both STEP writes the same number of bytes
        (15,416 on conda-forge OCC), whatever else the worker wrote
        first. ``os.utime`` puts the previous mtime back, which is what
        ``cp -p``, ``rsync -t``, and a reproducible archive do. So size
        and mtime both match and only the bytes differ. The second
        insert must build the new cube, the same 8000 mm³ a fresh build
        returns with the memo off, not the cached 1000 mm³ cube.
        """
        import os

        step = tmp_path / 'box.step'
        self._write_cube(step, 10.0)
        source = (
            "from kenforma.units import UnitSystem, mm, degree\n"
            "from kenforma.part import Part, Material\n"
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='imp', units=units, material=Material.aluminum())\n"
            f"part.import_step({str(step)!r}, name='Imp')\n"
        )
        _write(tmp_path, 'imp.kenforma', source)
        asm = _assembly(tmp_path)
        first = asm.insert('imp.kenforma', name='p1')
        second = asm.insert('imp.kenforma', name='p2')
        clear()
        small = self._volume(first.part)
        assert small == pytest.approx(1000.0, rel=1e-6)
        stamp = step.stat().st_mtime_ns
        before = step.read_bytes()
        self._write_cube(step, 20.0)
        os.utime(step, ns=(stamp, stamp))
        assert step.stat().st_size == len(before)
        assert step.stat().st_mtime_ns == stamp
        assert step.read_bytes() != before
        large = self._volume(second.part)
        fresh = self._volume_with_memo(second.part, monkeypatch, False)
        assert fresh == pytest.approx(8000.0, rel=1e-6)
        assert large == pytest.approx(fresh)

    def test_the_cache_drops_the_least_recently_used(self, tmp_path, monkeypatch):
        import kenforma.geometry.brep_cache as brep_cache

        monkeypatch.setattr(brep_cache, 'BREP_CACHE_LIMIT', 2)
        _write(tmp_path, 'block.kenforma', PARAM_BLOCK)
        asm = _assembly(tmp_path)
        parts = [
            asm.insert(
                'block.kenforma', name=f'b{side}',
                parameters={'side': side * mm},
            ).part
            for side in (8, 10, 12)
        ]
        clear()
        for part in parts:
            self._evaluated(part)
        assert cache_size() == 2
        assert builds() == 3
        self._evaluated(parts[0])
        assert builds() == 4
        self._evaluated(parts[2])
        assert builds() == 4
        assert BREP_CACHE_LIMIT < 40

    def test_meshing_and_sectioning_do_not_mutate_the_cached_solid(
            self, tmp_path):
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.TopoDS import topods

        import kenforma.geometry.brep_cache as brep_cache
        from kenforma.drawing.view._detail_clip import clip_compound_to_cylinder
        from kenforma.drawing.view._section_cut import clip_compound_to_half_space
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.step_tessellate import (
            _tessellate_evaluated_imports,
            tessellate_imported_bodies,
        )

        def triangulated(shape) -> bool:
            explorer = TopExp_Explorer(shape, TopAbs_FACE)
            while explorer.More():
                face = topods.Face(explorer.Current())
                explorer.Next()
                tri = BRep_Tool.Triangulation(face, TopLoc_Location())
                if tri is None:
                    continue
                is_null = getattr(tri, 'IsNull', None)
                if is_null is None or not is_null():
                    return True
            return False

        _write(tmp_path, 'block.kenforma', BLOCK.format(side='18.0 * mm'))
        asm = _assembly(tmp_path)
        home = asm.insert('block.kenforma', name='home')
        other = asm.insert('block.kenforma', name='other')
        clear()
        shared = self._evaluated(home.part)
        assert self._evaluated(other.part) is shared
        assert triangulated(shared) is False
        before = self._volume(home.part)
        copies = {'n': 0}
        real_copy = brep_cache.copy_solid

        def counted_copy(shape):
            copies['n'] += 1
            return real_copy(shape)

        brep_cache.copy_solid = counted_copy
        try:
            clip_compound_to_half_space(
                shared, (9.0, 0.0, 0.0), (1.0, 0.0, 0.0))
            after_section = copies['n']
            assert after_section >= 1
            clip_compound_to_cylinder(
                shared, (9.0, 9.0, 9.0), (0.0, 0.0, 1.0), 4.0,
            )
            assert copies['n'] > after_section
        finally:
            brep_cache.copy_solid = real_copy
        assert self._volume(home.part) == pytest.approx(before)
        assert triangulated(shared) is False
        assert self._evaluated(other.part) is shared

        step = tmp_path / 'box.step'
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape(),
            STEPControl_AsIs,
        )
        assert writer.Write(str(step)) == 1
        _write(tmp_path, 'imp.kenforma', (
            "from kenforma.units import UnitSystem, mm, degree\n"
            "from kenforma.part import Part, Material\n"
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='imp', units=units, "
            "material=Material.aluminum())\n"
            f"part.import_step({str(step)!r}, name='Imp')\n"
        ))
        imported = asm.insert('imp.kenforma', name='imp').part
        clear()
        evaluator = FeatureEvaluator(imported)
        evaluator.evaluate()
        cached_import = evaluator._imported_shapes[0]
        assert triangulated(cached_import) is False
        copies = {'n': 0}
        real_copy = brep_cache.copy_solid

        def counted_copy(shape):
            copies['n'] += 1
            return real_copy(shape)

        # The raw STEP path meshes the file, not the cached solid.
        brep_cache.copy_solid = counted_copy
        try:
            raw = tessellate_imported_bodies(imported)
            assert raw.n_triangles > 0
            assert copies['n'] == 0
            assert triangulated(cached_import) is False
            live = _tessellate_evaluated_imports(imported, deflection_mm=0.5)
            assert live.n_triangles > 0
            assert copies['n'] >= 1
            assert triangulated(cached_import) is False
        finally:
            brep_cache.copy_solid = real_copy

    # OCC names the product 'Open CASCADE STEP translator 8.0 <n>', twice,
    # where <n> counts every STEP write in the process so far. When <n>
    # gains a digit (9 -> 10, 99 -> 100) the next file is 2 bytes longer,
    # so on an xdist worker the size depended on how many STEP files the
    # tests before this one had written (`assert 15418 == 15416`, flake
    # register §1). Pinning <n> keeps the cube's bytes a function of the
    # cube alone.
    _STEP_PRODUCT_COUNTER = re.compile(
        rb"'(Open CASCADE STEP translator [^' ]+) [0-9]+'")

    def _write_cube(self, step, side: float) -> None:
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

        writer = STEPControl_Writer()
        writer.Transfer(
            BRepPrimAPI_MakeBox(side, side, side).Shape(),
            STEPControl_AsIs,
        )
        assert writer.Write(str(step)) == 1
        pinned, count = self._STEP_PRODUCT_COUNTER.subn(
            rb"'\1 1'", step.read_bytes())
        assert count == 2, 'the STEP product name no longer has a counter'
        step.write_bytes(pinned)

    def _importing_part(self, tmp_path, step):
        _write(tmp_path, 'imp.kenforma', (
            "from kenforma.units import UnitSystem, mm, degree\n"
            "from kenforma.part import Part, Material\n"
            "units = UnitSystem('mm', 'degree')\n"
            "part = Part(name='imp', units=units, "
            "material=Material.aluminum())\n"
            f"part.import_step({str(step)!r}, name='Imp')\n"
        ))
        return _assembly(tmp_path).insert('imp.kenforma', name='imp').part

    def test_a_reused_evaluator_does_not_keep_the_previous_import(
            self, tmp_path):
        """One evaluator, two misses: the second import list has one shape.

        A hit replaces ``_imported_shapes``. The miss that follows
        must start empty. Appending onto the hit's list would store
        both shapes.
        """
        from kenforma.export.step import FeatureEvaluator

        step = tmp_path / 'box.step'
        self._write_cube(step, 10.0)
        part = self._importing_part(tmp_path, step)
        clear()
        install()
        reused = FeatureEvaluator(part)
        reused.evaluate()
        assert len(reused._imported_shapes) == 1
        reused.evaluate()
        assert builds() == 1
        assert len(reused._imported_shapes) == 1
        clear()
        reused.evaluate()
        assert builds() == 1
        assert len(reused._imported_shapes) == 1
        other = FeatureEvaluator(part)
        other.evaluate()
        assert builds() == 1
        assert len(other._imported_shapes) == 1

    def test_a_step_rewritten_mid_run_is_not_served_after_the_old_bytes_return(
            self, tmp_path):
        """A mid-run rewrite is built, and not stored under the old digest.

        The run hashed the 10 mm cube first. The file then becomes a
        20 mm cube, so this build is 8000 mm³ and the entry is not
        kept. Restoring the old bytes and starting a new run returns
        1000 mm³.
        """
        import os

        from kenforma.assembly.insert_memo import run_memo_scope

        step = tmp_path / 'box.step'
        self._write_cube(step, 10.0)
        original = step.read_bytes()
        stamp = step.stat().st_mtime_ns
        part = self._importing_part(tmp_path, step)
        clear()
        with run_memo_scope():
            assert brep_reuse_key(part) is not None
            self._write_cube(step, 20.0)
            mid = self._volume(part)
            assert mid == pytest.approx(8000.0, rel=1e-6)
            assert cache_size() == 0
        step.write_bytes(original)
        os.utime(step, ns=(stamp, stamp))
        assembly = _write(tmp_path, 'asm.kenforma', """
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='asm', units=units, base_path=__file__)
assembly.insert('imp.kenforma', name='imp')
""")
        result = KenformaRunner().run(str(assembly))
        assert result.success, result.errors
        restored = self._volume(result.assembly.instances[0].part)
        assert restored == pytest.approx(1000.0, rel=1e-6)

    def test_two_runner_runs_reread_a_rewritten_step(
            self, tmp_path, monkeypatch):
        """Two ``KenformaRunner.run`` calls, with the rewrite between them.

        Each run evaluates while its scope is still open. The second
        run reads the new cube. Same length, old mtime restored.
        """
        import os

        step = tmp_path / 'box.step'
        self._write_cube(step, 10.0)
        self._importing_part(tmp_path, step)
        assembly = _write(tmp_path, 'asm.kenforma', """
from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('mm', 'degree')
assembly = Assembly(name='asm', units=units, base_path=__file__)
assembly.insert('imp.kenforma', name='imp')
""")
        volumes = []
        real = KenformaRunner._run_body

        def wrapped(runner, file_path, **kwargs):
            result = real(runner, file_path, **kwargs)
            loaded = result.assembly
            if loaded is not None and list(loaded.instances):
                volumes.append(self._volume(loaded.instances[0].part))
            return result

        monkeypatch.setattr(KenformaRunner, '_run_body', wrapped)
        clear()
        first = KenformaRunner().run(str(assembly))
        assert first.success, first.errors
        stamp = step.stat().st_mtime_ns
        before = step.read_bytes()
        self._write_cube(step, 20.0)
        os.utime(step, ns=(stamp, stamp))
        assert step.stat().st_size == len(before)
        assert step.stat().st_mtime_ns == stamp
        assert step.read_bytes() != before
        second = KenformaRunner().run(str(assembly))
        assert second.success, second.errors
        assert len(volumes) == 2
        assert volumes[0] == pytest.approx(1000.0, rel=1e-6)
        assert volumes[1] == pytest.approx(8000.0, rel=1e-6)

    def test_uninstall_restores_the_original_evaluator(self):
        from kenforma.export.step import FeatureEvaluator

        install()
        wrapped = FeatureEvaluator.evaluate
        assert getattr(wrapped, '_kenforma_brep_reuse', False) is True
        uninstall()
        assert FeatureEvaluator.evaluate is not wrapped
        assert getattr(FeatureEvaluator.evaluate, '_kenforma_brep_reuse', False) is False
        install()
        assert getattr(FeatureEvaluator.evaluate, '_kenforma_brep_reuse', False) is True


# ── Poses, scene inputs, clashes: memo on matches memo off ───────────────────


def _load(name: str, enabled: str):
    import os
    previous = os.environ.get('KENFORMA_INSERT_MEMO')
    os.environ['KENFORMA_INSERT_MEMO'] = enabled
    try:
        result = KenformaRunner().run(str(EXAMPLES / name))
    finally:
        if previous is None:
            os.environ.pop('KENFORMA_INSERT_MEMO', None)
        else:
            os.environ['KENFORMA_INSERT_MEMO'] = previous
    assert result.success, (name, result.errors, result.warnings)
    return result.assembly


# Two unmemoised rocker-arm solves already disagree by ~2e-7 m.
# A micron is above that noise and below a part that landed in the
# wrong place.
_POSE_ATOL_M = 1e-6


def _poses(assembly) -> list:
    rows = []
    for inst in assembly.instances:
        transform = np.asarray(inst.transform, dtype=float)
        rows.append((inst.name, transform))
    return rows


def _poses_match(left, right) -> bool:
    if [name for name, _ in left] != [name for name, _ in right]:
        return False
    return all(
        np.allclose(a, b, atol=_POSE_ATOL_M, rtol=0.0)
        for (_na, a), (_nb, b) in zip(left, right)
    )


def _scene_inputs(assembly) -> tuple:
    """What the viewport compiler consumes, and the scene it emits.

    Poses are compared separately. Here: the compiled GLSL (one body
    per distinct part text), the shape index on each transform row,
    and that row's rotation and translation.
    """
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    compiler = GlslSdfCompiler()
    glsl = compiler.compile_assembly(assembly)
    rows = []
    for row in compiler.last_instance_transforms or []:
        if row is None:
            rows.append(None)
            continue
        rotation, translation, shape_index = row
        rows.append((
            np.asarray(rotation, dtype=float),
            np.asarray(translation, dtype=float),
            int(shape_index),
        ))
    hashes = tuple(
        None if inst.part is None else part_geometry_hash(inst.part)
        for inst in assembly.instances
    )
    return glsl, rows, hashes


def _scenes_match(left, right) -> bool:
    glsl_l, rows_l, hash_l = left
    glsl_r, rows_r, hash_r = right
    if glsl_l != glsl_r or hash_l != hash_r or len(rows_l) != len(rows_r):
        return False
    for a, b in zip(rows_l, rows_r):
        if a is None or b is None:
            if a is not b:
                return False
            continue
        if a[2] != b[2]:
            return False
        if not np.allclose(a[0], b[0], atol=_POSE_ATOL_M, rtol=0.0):
            return False
        if not np.allclose(a[1], b[1], atol=_POSE_ATOL_M, rtol=0.0):
            return False
    return True


class TestExampleParity:

    @pytest.mark.parametrize('name', ASSEMBLIES)
    def test_poses_and_viewport_scene_inputs_match(self, name):
        off = _load(name, '0')
        on = _load(name, '1')
        assert [inst.name for inst in on.instances] == [
            inst.name for inst in off.instances]
        assert _poses_match(_poses(on), _poses(off))
        assert _scenes_match(_scene_inputs(on), _scene_inputs(off))


@pytest.mark.occ
class TestClashParity:

    def setup_method(self):
        pytest.importorskip('OCC.Core', reason='pythonocc-core required')

    @pytest.mark.parametrize('name', ('starfighter.kenforma', 'bolt_stack.kenforma'))
    def test_clash_results_match_the_unmemoised_assembly(self, name):
        off = _load(name, '0')
        on = _load(name, '1')

        def pairs(assembly):
            return [
                (hit.a, hit.b, round(hit.distance_si, 9))
                for hit in assembly.clashes()
            ]

        assert pairs(on) == pairs(off)
