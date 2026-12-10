"""Deferred face-registry rebuild and copy-on-write undo snapshots.

The new path (lazy ``propagate_all`` during ``source_run``, shallow
feature-list snapshots) must match the old path (rebuild on every
register, deep-copied features) on every shipped example.

Castle is marked ``slow`` for the dual-path + full undo sweep; the
mid-script, alias, and small-part undo cases stay in the default
tier.
"""

from __future__ import annotations

import ast
import copy
import json
import logging
import pickle
from contextlib import nullcontext
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import FeatureNode, FrozenParamDict, FrozenParamList, Material, Part
from kenforma.part.active import force_full_registry_rebuild, source_run
from kenforma.part.feature_names import OccurrenceFeatureIndex
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, execute_kenforma_source, mm


REPO = Path(__file__).resolve().parents[1]
EXAMPLES = sorted((REPO / 'examples').rglob('*.kenforma'))
CASTLE = REPO / 'examples' / 'castle_dice_tower.kenforma'


def _face_rows(registry) -> tuple:
    if registry is None:
        return ()
    rows = []
    for face in registry.all_faces():
        status = getattr(face.status, 'name', str(face.status))
        rows.append((
            face.identifier,
            status,
            getattr(face, 'display_name', None),
            getattr(face, 'created_by', None),
        ))
    return tuple(sorted(rows))


def _registry_picture(part: Part) -> dict:
    """Identifier set, aliases, colours, published vs registration."""
    part._ensure_face_registry()
    published = part._face_registry
    registration = getattr(part, '_registration_registry', None)
    return {
        'published': _face_rows(published),
        'registration': _face_rows(registration),
        'aliases': tuple(sorted(published.aliases().items())),
        'colors': tuple(sorted(published.colors().items())),
        'inactive_aliases': tuple(sorted(
            (getattr(part, '_inactive_face_aliases', {}) or {}).items())),
        'named': tuple(sorted(f.identifier for f in part.named_faces())),
        'hash': part.geometry_hash,
        'tree': tuple(
            (node.name, node.kind, bool(node.suppressed))
            for node in part._features
        ),
    }


def _result_parts(result) -> list[tuple[str, Part]]:
    found = []
    if result.part is not None:
        found.append(('part', result.part))
    assembly = result.assembly
    if assembly is None:
        return found
    for instance in getattr(assembly, 'instances', ()) or ():
        part = getattr(instance, 'part', None)
        if part is None:
            continue
        name = getattr(instance, 'name', None) or getattr(part, 'name', 'inst')
        found.append((str(name), part))
    return found


def _run(path, *, eager: bool = False):
    runner = KenformaRunner()
    if eager:
        with force_full_registry_rebuild():
            return runner.run(str(path))
    return runner.run(str(path))


def _assert_same_result(left, right, *, label: str) -> None:
    assert left.success == right.success, label
    assert list(left.errors) == list(right.errors), label
    assert list(left.warnings) == list(right.warnings), label
    left_parts = _result_parts(left)
    right_parts = _result_parts(right)
    assert [name for name, _part in left_parts] == [
        name for name, _part in right_parts
    ], label
    for (lname, lpart), (_rname, rpart) in zip(left_parts, right_parts):
        assert _registry_picture(lpart) == _registry_picture(rpart), (
            f'{label}: {lname}'
        )


def _glsl(part: Part) -> str:
    from kenforma.ui.gl.compiler import GlslSdfCompiler
    return GlslSdfCompiler().compile(part)


def _fresh_from_live(part: Part) -> Part:
    """A new Part with the live feature list, rebuilt from scratch."""
    fresh = Part(
        name=part.name,
        units=part.units,
        material=part.material,
        registry=ColorRegistry(),
    )
    fresh._features = copy.deepcopy(part._features)
    fresh._feature_index = OccurrenceFeatureIndex(fresh._features)
    fresh._counters = dict(part._counters)
    fresh._rollback_index = getattr(part, '_rollback_index', None)
    fresh._datums = dict(getattr(part, '_datums', {}))
    fresh._datum_targets = dict(getattr(part, '_datum_targets', {}))
    fresh._tolerances = list(getattr(part, '_tolerances', []))
    fresh._dimensions = list(getattr(part, '_dimensions', []))
    if hasattr(part, '_z_stack'):
        fresh._z_stack = part._z_stack
    fresh._rebuild_face_registry()
    for alias, identifier in part.aliases().items():
        if identifier in fresh._face_registry:
            fresh.rename_face(identifier, alias)
    for identifier, rgb in part._face_registry.colors().items():
        if identifier in fresh._face_registry:
            fresh._face_registry.set_color(identifier, rgb)
    return fresh


def _box_source() -> str:
    return """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
size = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (size, zero), (size, size), (zero, size)],
        name='sq',
    )
    return sk

part.extrude(outline, depth=size, name='Box')
part.rename_face('Box.top', 'lid')
assert part.named_face('lid').identifier == 'Box.top'
part.fillet(part.named_face('lid'), radius=1.0 * mm, name='TopRound')
"""


@pytest.mark.parametrize(
    'path',
    [p for p in EXAMPLES if p != CASTLE],
    ids=lambda p: str(p.relative_to(REPO / 'examples')),
)
def test_example_deferred_matches_eager_rebuild(path):
    deferred = _run(path, eager=False)
    eager = _run(path, eager=True)
    if not deferred.success and not eager.success:
        pytest.skip(f'{path.name} does not build: {deferred.errors}')
    _assert_same_result(deferred, eager, label=path.name)


@pytest.mark.slow
def test_castle_deferred_matches_eager_rebuild():
    deferred = _run(CASTLE, eager=False)
    eager = _run(CASTLE, eager=True)
    assert deferred.success and eager.success
    _assert_same_result(deferred, eager, label='castle')
    assert deferred.part is not None
    assert _glsl(deferred.part) == _glsl(eager.part)


def test_mid_script_named_face_fillet_and_alias():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    assert part.named_face('lid').identifier == 'Box.top'
    assert part.get_feature('TopRound') is not None
    assert 'Box.top' in {f.identifier for f in part.named_faces()}
    with force_full_registry_rebuild():
        eager = execute_kenforma_source(_box_source(), filename='<box>')
    assert _registry_picture(part) == _registry_picture(eager['part'])


def test_alias_survives_suppress_unsuppress():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    fillet = part.get_feature('TopRound')
    part.suppress(fillet)
    assert part.aliases()['lid'] == 'Box.top'
    assert part.named_face('lid').identifier == 'Box.top'
    part.unsuppress(fillet)
    assert part.aliases()['lid'] == 'Box.top'
    assert part.has_named_face('lid')


def test_force_full_registry_rebuild_is_per_register(monkeypatch):
    calls = {'n': 0}
    real = Part._rebuild_face_registry

    def counting(self):
        calls['n'] += 1
        return real(self)

    monkeypatch.setattr(Part, '_rebuild_face_registry', counting)
    with force_full_registry_rebuild():
        execute_kenforma_source(_box_source(), filename='<box>')
    eager_calls = calls['n']
    calls['n'] = 0
    execute_kenforma_source(_box_source(), filename='<box>')
    assert eager_calls >= 2
    assert calls['n'] < eager_calls


def test_snapshot_does_not_deepcopy_the_feature_list():
    part = Part(
        name='snap',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 10.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(zero, zero), (size, zero), (size, size), (zero, size)],
        )
        return sk

    part.extrude(outline, depth=size, name='Box')
    snap = part._snapshot_state()
    assert snap['features'] is not part._features
    assert snap['features'][0] is part._features[0]
    snap['features'].append('marker')
    assert 'marker' not in part._features


def test_undo_redo_prefix_matches_fresh_rebuild():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    start = _registry_picture(part)
    n = part.n_features
    assert part.undo() is True
    prefix = _registry_picture(part)
    assert prefix == _registry_picture(_fresh_from_live(part))
    assert part.n_features == n - 1
    assert part.redo() is True
    assert _registry_picture(part) == start
    for _ in range(n):
        assert part.undo() is True
    empty = _registry_picture(part)
    assert empty == _registry_picture(_fresh_from_live(part))
    assert part.n_features == 0


@pytest.mark.slow
def test_castle_undo_redo_prefixes_match_fresh_build(monkeypatch):
    monkeypatch.setattr(Part, '_UNDO_MAX_DEPTH', 400)
    result = KenformaRunner().run(str(CASTLE))
    assert result.success and result.part is not None
    part = result.part
    n = part.n_features
    assert n == 352

    def _check(undone: int) -> None:
        picture = _registry_picture(part)
        fresh = _fresh_from_live(part)
        assert picture == _registry_picture(fresh)
        assert part.n_features == n - undone

    assert part.undo() is True
    _check(1)
    assert part.redo() is True
    for _ in range(10):
        assert part.undo() is True
    _check(10)
    for _ in range(n - 10):
        assert part.undo() is True
    _check(n)
    for _ in range(n):
        assert part.redo() is True
    assert part.n_features == n
    assert _registry_picture(part) == _registry_picture(_fresh_from_live(part))


def test_filleted_block_sdf_matches_eager():
    path = REPO / 'examples' / 'filleted_block.kenforma'
    deferred = _run(path, eager=False)
    eager = _run(path, eager=True)
    assert deferred.part is not None and eager.part is not None
    assert _glsl(deferred.part) == _glsl(eager.part)


def test_source_run_flush_leaves_registry_current():
    part = Part(
        name='flush',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 8.0 * mm
    zero = 0.0 * mm
    with source_run():
        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(zero, zero), (size, zero), (size, size), (zero, size)],
            )
            return sk

        part.extrude(outline, depth=size, name='Pad')
        assert part._face_registry_dirty is True
    assert part._face_registry_dirty is False
    assert any(f.identifier == 'Pad.top' for f in part.named_faces())


def _raising_box_source() -> str:
    return _box_source() + "\nraise RuntimeError('mid-file')\n"


def _exec_keep_part(source: str, *, eager: bool = False):
    """Exec a file that may raise and keep the Part from the namespace."""
    code = compile(ast.parse(source, filename='<keep>'), '<keep>', 'exec')
    namespace = {
        'ColorRegistry': ColorRegistry,
        'Material': Material,
        'Part': Part,
        'UnitSystem': UnitSystem,
        'mm': mm,
    }
    force = force_full_registry_rebuild() if eager else nullcontext()
    try:
        with force, source_run():
            exec(code, namespace)
    except Exception:
        pass
    return namespace.get('part')


def test_raising_run_is_not_dirty_before_ensuring_read():
    deferred = _exec_keep_part(_raising_box_source(), eager=False)
    assert deferred is not None
    assert deferred._face_registry_dirty is False


def test_raising_run_matches_eager_for_drawn_faces_and_glsl():
    deferred = _exec_keep_part(_raising_box_source(), eager=False)
    eager = _exec_keep_part(_raising_box_source(), eager=True)
    assert deferred is not None and eager is not None
    assert deferred._face_registry_dirty is False
    from kenforma.ui.box_select import face_is_drawn

    named_d = tuple(sorted(f.identifier for f in deferred.named_faces()))
    named_e = tuple(sorted(f.identifier for f in eager.named_faces()))
    assert named_d == named_e
    assert named_d
    for identifier in named_d:
        assert face_is_drawn(deferred, identifier) is face_is_drawn(
            eager, identifier)
    assert _glsl(deferred) == _glsl(eager)


def _pattern_source() -> str:
    return """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='row',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
size = 8.0 * mm
zero = 0.0 * mm
pitch = 12.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (size, zero), (size, size), (zero, size)],
        name='sq',
    )
    return sk

boss = part.extrude(outline, depth=size, name='Boss')
part.pattern_linear(boss, direction='+X', count=3, spacing=pitch, name='Row')
inst = part.pattern('Row').instance(1)
assert inst.face('top').identifier == 'Row.instance_1.Boss.top'
assert any(f.identifier == 'Row.instance_1.Boss.top' for f in inst.faces())
"""


def test_pattern_instance_face_and_faces_mid_script():
    ns = execute_kenforma_source(_pattern_source(), filename='<row>')
    part = ns['part']
    inst = part.pattern('Row').instance(1)
    assert inst.face('top').identifier == 'Row.instance_1.Boss.top'
    assert any(
        f.identifier == 'Row.instance_1.Boss.top' for f in inst.faces())
    with force_full_registry_rebuild():
        eager = execute_kenforma_source(_pattern_source(), filename='<row>')
    assert _registry_picture(part) == _registry_picture(eager['part'])
    eager_inst = eager['part'].pattern('Row').instance(1)
    assert (
        tuple(sorted(f.identifier for f in inst.faces()))
        == tuple(sorted(f.identifier for f in eager_inst.faces()))
    )


def test_suppress_undo_restores_flag_rebuild_then_redo():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    fillet = part.get_feature('TopRound')
    assert fillet is not None
    assert fillet.suppressed is False
    part.suppress(fillet)
    assert part.get_feature('TopRound').suppressed is True
    assert part.undo() is True
    restored = part.get_feature('TopRound')
    assert restored is not None
    assert restored.suppressed is False
    part._rebuild_face_registry()
    assert part.redo() is True
    assert part.get_feature('TopRound').suppressed is True


def test_params_edit_and_reassignment_on_historical_node_then_undo():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    original = box.params['depth_si']
    box.params['depth_si'] = original + 0.01
    box.params = dict(box.params)
    box.params['depth_si'] = original + 0.02
    assert box.params['depth_si'] == original + 0.02
    assert part.undo() is True
    restored = part.get_feature('Box')
    assert restored is not None
    assert restored.params['depth_si'] == original


def test_undo_group_param_edit_commits_exactly_one_entry():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    original = box.params['depth_si']
    before = len(part._undo_stack)
    with part.undo_group('tweak'):
        box.params['depth_si'] = original + 0.01
    assert len(part._undo_stack) == before + 1
    assert part.undo_history[-1] == 'tweak'
    assert part.undo() is True
    assert part.get_feature('Box').params['depth_si'] == original


def test_face_registry_token_increases_between_defer_and_read():
    part = Part(
        name='token',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    size = 8.0 * mm
    zero = 0.0 * mm
    with source_run():
        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(zero, zero), (size, zero), (size, size), (zero, size)],
            )
            return sk

        part.extrude(outline, depth=size, name='Pad')
        assert part._face_registry_dirty is True
        before = part._face_registry_token
        after = part.face_registry_token
        assert after > before
        assert part._face_registry_dirty is False
        assert any(f.identifier == 'Pad.top' for f in part.named_faces())


def test_source_run_flush_preserves_original_exception(monkeypatch):
    def boom(_self):
        raise RuntimeError('flush failed')

    monkeypatch.setattr(Part, '_ensure_face_registry', boom)
    part = Part(
        name='boom',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    with pytest.raises(ValueError, match='mid-file'):
        with source_run():
            part._mark_face_registry_dirty()
            raise ValueError('mid-file')


def test_flush_keeps_first_exception_and_second_part_ends_not_dirty(
        monkeypatch, caplog):
    first = Part(
        name='first',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    second = Part(
        name='second',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    third = Part(
        name='third',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    real = Part._ensure_face_registry

    def patched(self):
        if self is first:
            raise RuntimeError('first ensure failed')
        if self is third:
            raise RuntimeError('third ensure failed')
        return real(self)

    monkeypatch.setattr(Part, '_ensure_face_registry', patched)
    with caplog.at_level(logging.WARNING, logger='kenforma.part'):
        with pytest.raises(RuntimeError, match='first ensure failed'):
            with source_run():
                first._mark_face_registry_dirty()
                second._mark_face_registry_dirty()
                third._mark_face_registry_dirty()
    assert second._face_registry_dirty is False
    assert 'third ensure failed' in caplog.text


def test_children_mutation_either_raises_or_preserves_earlier_snapshots():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    assert any(
        node is box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    ghost = FeatureNode('ghost', 'extrude', {})
    box.children.append(ghost)
    assert ghost in list(box.children)
    assert all(
        node is not box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    for snap in part._undo_stack:
        for node in snap.get('features') or ():
            kids = list(getattr(node, 'children', None) or ())
            assert ghost not in kids
            assert all(getattr(kid, 'name', None) != 'ghost' for kid in kids)
    assert part.undo() is True
    assert _registry_picture(part) == _registry_picture(_fresh_from_live(part))


def test_nested_params_mutation_either_raises_or_undo_restores():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    box.params['pts'] = [(0, 0), (1, 1)]
    box.params['opts'] = {'k': 1}
    part._push_undo()
    original_pts = [(0, 0), (1, 1)]
    original_opts = {'k': 1}
    try:
        box.params['pts'].append((2, 2))
    except (TypeError, AttributeError):
        pass
    try:
        box.params['opts']['k'] = 99
    except (TypeError, AttributeError):
        pass
    assert part.undo() is True
    restored = part.get_feature('Box')
    assert restored is not None
    assert list(restored.params['pts']) == original_pts
    assert dict(restored.params['opts']) == original_opts


def test_same_object_reassign_copy_on_writes():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    assert any(
        node is box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    box.visible = box.visible
    assert all(
        node is not box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    box = part.get_feature('Box')
    assert box is not None
    part._push_undo()
    assert any(
        node is box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    box.params = box.params
    assert all(
        node is not box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )


def test_children_iadd_via_local_then_field_write_still_detaches():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    ghost = FeatureNode('ghost', 'extrude', {})
    kids = box.children
    kids += [ghost]
    assert ghost in list(box.children)
    part._push_undo()
    assert any(
        node is box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )
    box.visible = box.visible
    assert all(
        node is not box
        for snap in part._undo_stack
        for node in (snap.get('features') or ())
    )


def test_frozen_nested_params_copy_pickle_json_and_hash():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    box.params['pts'] = [(0, 0), (1, 1)]
    box.params['opts'] = {'k': 1, 'inner': [1, 2]}
    pts = box.params['pts']
    opts = box.params['opts']
    assert isinstance(pts, list)
    assert isinstance(opts, dict)
    assert isinstance(pts, FrozenParamList)
    assert isinstance(opts, FrozenParamDict)
    assert isinstance(opts['inner'], FrozenParamList)

    pts_deep = copy.deepcopy(pts)
    opts_deep = copy.deepcopy(opts)
    assert type(pts_deep) is list
    assert type(opts_deep) is dict
    assert pts_deep == [(0, 0), (1, 1)]
    assert opts_deep == {'k': 1, 'inner': [1, 2]}

    pts_copy = copy.copy(pts)
    opts_copy = copy.copy(opts)
    assert type(pts_copy) is list
    assert type(opts_copy) is dict

    pts_pickled = pickle.loads(pickle.dumps(pts))
    opts_pickled = pickle.loads(pickle.dumps(opts))
    assert type(pts_pickled) is list
    assert type(opts_pickled) is dict
    assert pts_pickled == [(0, 0), (1, 1)]
    assert opts_pickled == {'k': 1, 'inner': [1, 2]}

    assert json.dumps(pts) == json.dumps([(0, 0), (1, 1)])
    assert json.loads(json.dumps(opts)) == {'k': 1, 'inner': [1, 2]}

    assert part.geometry_hash.startswith('sha256:')


def test_frozen_nested_params_undo_group_and_restore():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    box.params['pts'] = [(0, 0), (1, 1)]
    box.params['opts'] = {'k': 1}
    with part.undo_group('nested-params'):
        box.params['pts'] = [(9, 9)]
        box.params['opts'] = {'k': 2}
    assert list(box.params['pts']) == [(9, 9)]
    assert dict(box.params['opts']) == {'k': 2}
    assert part.undo() is True
    restored = part.get_feature('Box')
    assert restored is not None
    assert list(restored.params['pts']) == [(0, 0), (1, 1)]
    assert dict(restored.params['opts']) == {'k': 1}


def test_params_ior_copy_on_writes_and_undo_restores():
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    original_depth = box.params['depth_si']
    part._push_undo()
    box.params |= {'k': [1], 'depth_si': original_depth + 0.01}
    assert box.params['depth_si'] == original_depth + 0.01
    assert list(box.params['k']) == [1]
    assert isinstance(box.params['k'], FrozenParamList)
    with pytest.raises(TypeError):
        box.params['k'].append(2)
    assert part.undo() is True
    restored = part.get_feature('Box')
    assert restored is not None
    assert restored.params['depth_si'] == original_depth
    assert 'k' not in restored.params


def test_freeze_flag_off_stores_plain_mutable_values(monkeypatch):
    import kenforma.part as part_mod
    monkeypatch.delenv('KENFORMA_FREEZE_PARAMS', raising=False)
    monkeypatch.setattr(part_mod, '_FREEZE_PARAMS', False)
    ns = execute_kenforma_source(_box_source(), filename='<box>')
    part = ns['part']
    box = part.get_feature('Box')
    assert box is not None
    box.params['pts'] = [(0, 0), (1, 1)]
    box.params['opts'] = {'k': 1}
    pts = box.params['pts']
    opts = box.params['opts']
    assert type(pts) is list
    assert type(opts) is dict
    assert not isinstance(pts, FrozenParamList)
    assert not isinstance(opts, FrozenParamDict)
    pts.append((2, 2))
    opts['k'] = 99
    assert pts == [(0, 0), (1, 1), (2, 2)]
    assert opts == {'k': 99}
