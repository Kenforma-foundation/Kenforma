"""Kernel names are what Edit Feature and rename use.

A part's feature list is read, not predicted. With no part, the
fallback holds a name only once the kernel would have registered
it. These tests stay off Qt: the wiring is the ``MainWindow``
source, and the geometry import must not load ``kenforma.part``.
"""

from __future__ import annotations

import ast
import random
import subprocess
import sys
import warnings
from dataclasses import replace
from pathlib import Path

import pytest

from kenforma.ui.feature_edit import (
    ChamferEdit, ExtrudeEdit, FilletEdit, HoleEdit, MirrorEdit, SweepEdit,
    apply_edit, edit_from_source,
)
from kenforma.ui.feature_name import (
    classify_counter, features_in_use, hole_counter_prefix,
)
from kenforma.ui.feature_rename import (
    _analysis, _call_spec, _prefix_matching, _rename_targets,
    _source_call_groups, apply_rename,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import _parse

REPO = Path(__file__).resolve().parent.parent
MAINWINDOW = REPO / 'kenforma' / 'ui' / 'mainwindow.py'

_HEADER = """\
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm

part = Part(name='plate', units=UnitSystem(length=mm, angle=degree))

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (12 * mm, 0 * mm),
        (12 * mm, 8 * mm),
        (0 * mm, 8 * mm),
    ])
    return sk

sketch = profile()
"""

_HELPER = """\
def make_sketch(part, sketch_name):
    @part.sketch(part.XY_plane, name=sketch_name)
    def shape(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (6 * mm, 0 * mm),
            (6 * mm, 6 * mm),
            (0 * mm, 6 * mm),
        ])
        return sk
    return shape
"""

# Names that belong to some other counter. A call is never given
# the prefix of its own kind, so two extrudes cannot both be Boss1
# and Edit Feature's "more than once" refusal stays out of this mix.
_COLLISIONS = (
    'Fillet1', 'Fillet2', 'Chamfer1', 'Chamfer3',
    'Mir1', 'Boss1', 'Boss4', 'Boss2',
)
_OWN = {
    'extrude': 'Boss',
    'fillet': 'Fillet',
    'chamfer': 'Chamfer',
    'mirror': 'Mir',
}


def _run(source: str):
    namespace = {}
    exec(source, namespace)
    return namespace['part']


def _mm(si) -> float:
    return float(si) * 1000.0


def _owns(kind: str, name: str) -> bool:
    prefix = _OWN[kind]
    return name.startswith(prefix) and name[len(prefix):].isdigit()


def _sketch_block(name: str) -> str:
    return (
        "@part.sketch(part.XY_plane)\n"
        f"def {name}(sk):\n"
        "    sk.polyline([\n"
        "        (1 * mm, 1 * mm),\n"
        "        (9 * mm, 1 * mm),\n"
        "        (9 * mm, 7 * mm),\n"
        "        (1 * mm, 7 * mm),\n"
        "    ])\n"
        "    return sk\n"
    )


def _program(rng: random.Random, index: int, *, claimed: bool) -> str:
    """One module. ``claimed`` is false when a loop makes a feature."""
    sketch_name = rng.choice(_COLLISIONS)
    mode = rng.choice(('none', 'module', 'helper'))
    early = rng.choice((True, False))
    lines = [_HEADER]
    if mode == 'module':
        lines.append(_sketch_block(sketch_name))
    elif mode == 'helper':
        lines.append(_HELPER)
    if mode == 'module' and early:
        lines.append(f'{sketch_name}()\n')
    if mode == 'helper' and early:
        lines.append(f'made = make_sketch(part, {sketch_name!r})()\n')

    used = set()
    # Selectors are ``{host}.top``. A second feature must not reuse
    # that name, or renaming it rewrites the host's face selector.
    banned = {sketch_name}
    depth = 2.0 + (index % 7) * 0.1
    radius = 0.11
    distance = 0.13

    def explicit(kind: str) -> str:
        choices = [
            n for n in _COLLISIONS
            if not _owns(kind, n) and n not in banned
        ]
        rng.shuffle(choices)
        for name in choices:
            if (kind, name) not in used:
                used.add((kind, name))
                return name
        name = f'Tag{index}'
        used.add((kind, name))
        return name

    host_name = None
    if rng.random() < 0.75:
        host_name = rng.choice(('P', explicit('extrude')))
    depth += 0.17
    if host_name:
        banned.add(host_name)
        lines.append(
            f"part.extrude(sketch, depth={depth:.2f} * mm, "
            f"name={host_name!r})\n")
    else:
        lines.append(f'part.extrude(sketch, depth={depth:.2f} * mm)\n')

    ops = ['fillet', 'chamfer', 'extrude', 'mirror']
    rng.shuffle(ops)
    for kind in ops[: rng.randint(1, 3)]:
        if kind == 'fillet' and host_name:
            radius += 0.03
            if rng.random() < 0.5:
                lines.append(
                    f"part.fillet('{host_name}.top', "
                    f"radius={radius:.2f} * mm)\n")
            else:
                named = explicit('fillet')
                lines.append(
                    f"part.fillet('{host_name}.top', "
                    f"radius={radius:.2f} * mm, name={named!r})\n")
        elif kind == 'chamfer' and host_name:
            distance += 0.04
            if rng.random() < 0.5:
                lines.append(
                    f"part.chamfer('{host_name}.bottom', "
                    f"distance={distance:.2f} * mm)\n")
            else:
                named = explicit('chamfer')
                lines.append(
                    f"part.chamfer('{host_name}.bottom', "
                    f"distance={distance:.2f} * mm, name={named!r})\n")
        elif kind == 'extrude':
            depth += 0.19
            # Before or after the bare calls already written: this
            # name is another counter's auto-name.
            if rng.random() < 0.5:
                named = explicit('extrude')
                lines.append(
                    f"part.extrude(sketch, depth={depth:.2f} * mm, "
                    f"name={named!r})\n")
            else:
                lines.append(
                    f'part.extrude(sketch, depth={depth:.2f} * mm)\n')
        elif kind == 'mirror':
            lines.append(
                'part.mirror(part.features[-1], plane=part.YZ_plane)\n')

    # Two bare fillets on the host. Renaming Fillet1 pins Fillet2
    # and leaves every other counter's line byte-identical.
    if host_name and rng.random() < 0.45:
        radius += 0.02
        lines.append(
            f"part.fillet('{host_name}.top', radius={radius:.2f} * mm)\n")
        radius += 0.02
        lines.append(
            f"part.fillet('{host_name}.bottom', "
            f"radius={radius:.2f} * mm)\n")

    if mode == 'module' and not early:
        depth += 0.23
        lines.append(
            f'part.extrude({sketch_name}, depth={depth:.2f} * mm)\n')
    if mode == 'helper' and not early:
        lines.append(f'made = make_sketch(part, {sketch_name!r})()\n')
        depth += 0.23
        lines.append(f'part.extrude(made, depth={depth:.2f} * mm)\n')
    if not claimed:
        # The loop is not simulated. With no part every rename
        # refuses. With a part, only this counter's extra row does.
        lines.append('for _step in (0,):\n')
        lines.append(
            '    part.extrude(sketch, depth=1.00 * mm, name="Loop")\n')
    return ''.join(lines)


def _duplicates(part) -> set:
    counts = {}
    for feature in part.features:
        counts[feature.name] = counts.get(feature.name, 0) + 1
    return {name for name, count in counts.items() if count > 1}


def _edit_matches(edit, feature) -> bool:
    """The dialog record is the kernel node's selector and sizes."""
    params = feature.params or {}
    if isinstance(edit, ExtrudeEdit) and feature.kind == 'extrude':
        return edit.depth == pytest.approx(_mm(params['depth_si']))
    if isinstance(edit, FilletEdit) and feature.kind == 'fillet':
        return (
            edit.selector == (params['selector'],)
            and edit.radius == pytest.approx(_mm(params['radius_si'])))
    if isinstance(edit, ChamferEdit) and feature.kind == 'chamfer':
        return (
            edit.selector == (params['selector'],)
            and edit.distance == pytest.approx(_mm(params['distance_si'])))
    if isinstance(edit, MirrorEdit) and feature.kind == 'mirror':
        plane = str(params.get('plane') or '')
        return 'YZ' in plane and 'YZ' in (edit.plane or '')
    return False


def _check_program(source: str, *, live_names) -> None:
    part = _run(source)
    tree = _parse(source)
    targets = _rename_targets(tree, live_names(part))
    assert not isinstance(targets, Refusal), source
    visible = [
        feature for feature in part.features
        if classify_counter(feature) is not None]
    assert [item.name for item in targets] == [
        feature.name for feature in visible], source
    before = _duplicates(part)
    rows = list(visible)
    live = live_names(part)
    typed = any(
        isinstance(item, tuple) and len(item) > 1 and item[1]
        for item in live)
    first = next(
        (i for i, item in enumerate(rows) if item.kind != 'sketch'), None)
    for index, feature in enumerate(rows):
        if feature.kind == 'sketch':
            continue
        occurrence = [item.name for item in rows[:index]].count(feature.name)
        opened = edit_from_source(
            source, feature.name, feature, live=live)
        assert _edit_matches(opened, feature), (
            feature.name, feature.kind, source)
        if typed and index == first:
            _apply_opened(source, opened, feature, live)
        got = apply_rename(
            source, feature.name, 'Zed',
            occurrence=occurrence, taken_names=live)
        assert not isinstance(got, Refusal), (feature.name, got, source)
        _assert_other_counters_unchanged(
            source, got.text, feature.name, targets[index].call)
        after = _run(got.text)
        names = [
            item.name for item in after.features
            if classify_counter(item) is not None]
        assert names[index] == 'Zed', (names, source)
        for at, (old, new) in enumerate(zip(
                [item.name for item in rows], names)):
            if at != index:
                assert old == new, (feature.name, names, source)
        assert 'Zed' not in _duplicates(after), source
        assert _duplicates(after) <= before, source


def _assert_other_counters_unchanged(source, edited, old, call) -> None:
    """Lines the rename should not touch are byte-identical.

    Reverting ``Zed`` back to ``old`` drops selector rewrites
    (``Boss1.top`` → ``Zed.top``). What remains is the renamed call
    and later bare calls on the one counter ``old`` pins. A chamfer
    named ``Fillet1`` may pin fillets; it may not pin chamfers.
    """
    reverted = [line.replace('Zed', old) for line in edited.splitlines()]
    original = source.splitlines()
    assert len(reverted) == len(original), (old, len(reverted), len(original))
    tree = _parse(source)
    groups, _loose = _source_call_groups(tree)
    pin = _prefix_matching(old, groups)
    if pin is None and call is not None and _call_spec(call) is False:
        for prefix, grouped in groups.items():
            if any(other is call for other in grouped):
                pin = prefix
                break
    own = set()
    if call is not None:
        end = getattr(call, 'end_lineno', None) or call.lineno
        own = set(range(call.lineno, end + 1))
    spans = {}
    for prefix, calls in groups.items():
        for other in calls:
            end = other.end_lineno or other.lineno
            for lineno in range(other.lineno, end + 1):
                spans[lineno] = prefix
    for lineno, (before, after) in enumerate(
            zip(original, reverted), start=1):
        if before == after:
            continue
        if lineno in own:
            continue
        assert pin is not None and spans.get(lineno) == pin, (
            old, pin, lineno, spans.get(lineno), before, after)


def _boss_rename_changes_two_lines_and_a_later_fillet_is_unique() -> None:
    """Renaming Boss1 changes that line and the Boss2 pin. Nothing else.

    Three bare fillets and three bare chamfers sit between the two
    extrudes. Pinning every counter would change 8 lines, not 2.
    A bare fillet added after that rename does not reuse Fillet1.
    """
    source = _HEADER + """\
part.extrude(sketch, depth=2.00 * mm, name='P')
part.extrude(sketch, depth=2.17 * mm)
part.fillet('P.top', radius=0.20 * mm)
part.chamfer('P.bottom', distance=0.20 * mm)
part.fillet('P.top', radius=0.23 * mm)
part.chamfer('P.bottom', distance=0.24 * mm)
part.fillet('P.top', radius=0.26 * mm)
part.chamfer('P.bottom', distance=0.28 * mm)
part.extrude(sketch, depth=2.36 * mm)
"""
    part = _run(source)
    live = features_in_use(part)
    got = apply_rename(source, 'Boss1', 'Zed', taken_names=live)
    assert not isinstance(got, Refusal), got
    before = source.splitlines()
    after = got.text.splitlines()
    assert len(after) == len(before)
    changed = [
        (index, left, right)
        for index, (left, right) in enumerate(zip(before, after), start=1)
        if left != right
    ]
    assert len(changed) == 2, changed
    for _index, left, _right in changed:
        assert 'fillet' not in left and 'chamfer' not in left, left
    extended = got.text
    if not extended.endswith('\n'):
        extended += '\n'
    # Near the top, before the fillets the rename must not have pinned.
    lines = extended.splitlines(keepends=True)
    inserted = False
    rebuilt = []
    for line in lines:
        rebuilt.append(line)
        if (not inserted) and "name='Zed'" in line and 'extrude' in line:
            rebuilt.append("part.fillet('Zed.top', radius=0.2 * mm)\n")
            inserted = True
    assert inserted
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always')
        _run(''.join(rebuilt))
    text = ' '.join(str(item.message) for item in caught)
    assert 'already exists' not in text, text


def _bump(edit):
    """One dialog field moved by 0.25 mm, or a different hole size."""
    if isinstance(edit, FilletEdit) and edit.radius is not None:
        return replace(edit, radius=edit.radius + 0.25)
    if isinstance(edit, ChamferEdit) and edit.distance is not None:
        return replace(edit, distance=edit.distance + 0.25)
    if isinstance(edit, ExtrudeEdit) and edit.depth is not None:
        return replace(edit, depth=edit.depth + 0.25)
    if isinstance(edit, SweepEdit) and edit.length is not None:
        return replace(edit, length=edit.length + 0.25)
    if isinstance(edit, HoleEdit) and edit.size:
        size = 'M4' if edit.size != 'M4' else 'M5'
        return replace(edit, size=size)
    return None


def _apply_opened(source: str, opened, feature, live) -> None:
    """Apply writes the opened call, and only that node's size moves."""
    bumped = _bump(opened)
    if bumped is None:
        return
    got = apply_edit(source, bumped, live=live)
    assert not isinstance(got, Refusal), (feature.name, got, source)
    after = _run(got.text)
    node = next(item for item in after.features if item.name == feature.name)
    before = feature.params or {}
    params = node.params or {}
    if isinstance(bumped, FilletEdit):
        assert params['radius_si'] == pytest.approx(before['radius_si'] + 0.00025)
    elif isinstance(bumped, ChamferEdit):
        assert params['distance_si'] == pytest.approx(
            before['distance_si'] + 0.00025)
    elif isinstance(bumped, ExtrudeEdit):
        assert params['depth_si'] == pytest.approx(before['depth_si'] + 0.00025)
    elif isinstance(bumped, SweepEdit):
        assert params['length_si'] == pytest.approx(before['length_si'] + 0.00025)
    elif isinstance(bumped, HoleEdit):
        assert params.get('hole_size') == bumped.size


def test_live_names_match_the_kernel_for_a_seeded_mix():
    """Two hundred programs. Edit, rename, and the rows are the kernel.

    The same checks run with no part on the programs the fallback
    claims. A loop is not one of those: with no part the message is
    exactly ``Run the file first.`` With a part, that row cannot be
    told apart and a module-scope row still renames.
    """
    rng = random.Random(2608)
    claimed = [_program(rng, index, claimed=True) for index in range(200)]
    refused = [_program(rng, 1000 + index, claimed=False) for index in range(12)]
    assert len(claimed) >= 200
    for source in claimed:
        assert _analysis(_parse(source)).claimed, source
        _check_program(source, live_names=features_in_use)
        _check_program(source, live_names=lambda _part: ())
    hint = None
    saw_tell = saw_ok = False
    for source in refused:
        assert not _analysis(_parse(source)).claimed, source
        part = _run(source)
        for feature in part.features:
            if feature.kind == 'sketch':
                continue
            got = apply_rename(
                source, feature.name, 'Zed', taken_names=())
            assert isinstance(got, Refusal), source
            assert got.message == 'Run the file first.', got.message
            hint = got.fix
        live = features_in_use(part)
        for name, kind, _counter in live:
            if kind == 'sketch':
                continue
            got = apply_rename(
                source, name, 'Zed', taken_names=live)
            if isinstance(got, Refusal):
                assert got.message == (
                    f"Kenforma can't tell which call makes {name}"), got
                assert got.message != 'Run the file first.'
                saw_tell = True
            else:
                saw_ok = True
    assert hint == (
        'The feature tree and this file do not name the same calls. '
        'Run the file, then rename or edit.')
    assert saw_tell and saw_ok
    _boss_rename_changes_two_lines_and_a_later_fillet_is_unique()


def _function(tree: ast.AST, name: str) -> ast.FunctionDef:
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError(name)


def _called(node: ast.AST) -> str:
    func = node.func if isinstance(node, ast.Call) else None
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ''


def _features_in_use_name(fn: ast.FunctionDef) -> str:
    """The local live-name list is stored in, when it reads the part."""
    found = ''
    for node in ast.walk(fn):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        if not isinstance(node.targets[0], ast.Name):
            continue
        if _called(node.value) not in (
                'features_in_use', 'rename_taken_names'):
            continue
        assert 'last_part' in ast.dump(node.value)
        found = node.targets[0].id
    assert found
    return found


def test_mainwindow_rename_and_edit_pass_the_part():
    """``_rename_feature`` and ``_edit_feature`` hand the part across.

    Importing ``MainWindow`` needs PyQt6, which the plain tier does
    not have. The source is enough: reverting the ``taken_names`` /
    ``live`` argument fails here.
    """
    tree = ast.parse(MAINWINDOW.read_text(encoding='utf-8'))
    rename = _function(tree, '_rename_feature')
    live = _features_in_use_name(rename)
    saw = False
    for node in ast.walk(rename):
        if _called(node) != 'apply_rename':
            continue
        keywords = {item.arg: item.value for item in node.keywords}
        assert isinstance(keywords.get('taken_names'), ast.Name)
        assert keywords['taken_names'].id == live
        saw = True
    assert saw

    edit = _function(tree, '_edit_feature')
    live = _features_in_use_name(edit)
    saw_edit = saw_apply = False
    for node in ast.walk(edit):
        name = _called(node)
        if name not in ('edit_from_source', 'apply_edit'):
            continue
        keywords = {item.arg: item.value for item in node.keywords}
        assert isinstance(keywords.get('live'), ast.Name), name
        assert keywords['live'].id == live, name
        if name == 'edit_from_source':
            saw_edit = True
        else:
            saw_apply = True
    assert saw_edit and saw_apply


def test_importing_geometry_does_not_import_part():
    """``import kenforma.geometry`` must not load ``kenforma.part``."""
    code = (
        'import sys\n'
        'import kenforma.geometry\n'
        'loaded = [name for name in sys.modules if name == "kenforma.part" '
        'or name.startswith("kenforma.part.")]\n'
        'raise SystemExit("loaded " + " ".join(loaded) if loaded else 0)\n'
    )
    ran = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, ran.stdout + ran.stderr


_PLATE = """\
from kenforma.part import Part
from kenforma.units import UnitSystem, mm

part = Part(name='plate', units=UnitSystem('mm', 'degree'))

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (20 * mm, 0 * mm),
        (20 * mm, 12 * mm),
        (0 * mm, 12 * mm),
    ])
    return sk

sketch = profile()
part.extrude(sketch, depth=8 * mm, name='Slab')
top = part.offset_plane(part.XY_plane, offset=8 * mm)
"""

_CANNOT = "Kenforma can't tell which call makes {name}"


def test_holes_thread_and_cut_sweep_match_per_counter():
    """Bare holes are Hole_M31, not Hole_M8. A named bore is one keyword."""
    source = _PLATE + """\
part.hole(plane=top, kind='simple', size='M3', through=True)
part.hole(plane=top, kind='counterbore', size='M3', through=True)
part.hole(plane=top, kind='countersink', size='M3', through=True)
part.hole(plane=top, kind='tapped', size='M3', through=True)
part.thread_hole(plane=top, spec='M8x1.25', depth=6 * mm)

@part.sketch(part.XY_plane, name='bore_start')
def bore_start(sk):
    centre = sk.point(0 * mm, 0 * mm, name='O')
    sk.circle(centre, radius=3 * mm, name='c')
    return sk

@part.sketch(part.XY_plane, name='bore_end')
def bore_end(sk):
    centre = sk.point(0 * mm, 0 * mm, name='O')
    sk.circle(centre, radius=2 * mm, name='c')
    return sk

start = bore_start()
end = bore_end()
part.cut_sweep(start, end, length=6 * mm)
part.cut_sweep(start, end, length=5 * mm, name='Bore')
"""
    part = _run(source)
    live = features_in_use(part)
    names = [name for name, _kind, _counter in live]
    assert 'Hole_M31' in names
    assert 'CBore_M31' in names
    assert 'CSink_M31' in names
    assert 'Tap_M31' in names
    assert 'Tap_M81' in names
    assert 'CutSweep1' in names
    assert 'Bore' in names
    assert 'Hole_M8' not in names
    for name, _kind, _counter in live:
        if _kind == 'sketch':
            continue
        got = apply_rename(source, name, 'Zed', taken_names=live)
        assert not isinstance(got, Refusal), (name, got)
        if name == 'Bore':
            assert got.text.count('name=') == source.count('name=')
            assert "name='Bore'" not in got.text
            assert "name='Zed'" in got.text
        feature = next(f for f in part.features if f.name == name)
        opened = edit_from_source(source, name, feature, live=live)
        assert not isinstance(opened, Refusal), (name, opened)
        # ``apply_edit`` writes ``kind=`` for a hole dialog. A direct
        # ``thread_hole`` call has no ``kind`` and must not gain one.
        if getattr(feature, 'method', '') != 'thread_hole':
            _apply_opened(source, opened, feature, live)


def test_an_arbitrarily_named_sketch_helper_is_not_make_sketch_only():
    """``mk`` is a sketch helper. The second chamfer is not pinned Chamfer2."""
    source = _PLATE + """\
def mk(nm):
    @part.sketch(part.XY_plane, name=nm)
    def shape(sk):
        sk.polyline([
            (1 * mm, 1 * mm),
            (6 * mm, 1 * mm),
            (6 * mm, 6 * mm),
            (1 * mm, 6 * mm),
        ])
        return sk
    return shape

part.chamfer('Slab.top', distance=0.3 * mm)
part.extrude(mk('Chamfer2')(), depth=2 * mm, name='Q')
part.chamfer('Slab.bottom', distance=0.3 * mm)
"""
    part = _run(source)
    live = features_in_use(part)
    chamfers = [name for name, kind, _c in live if kind == 'chamfer']
    assert chamfers == ['Chamfer1', 'Chamfer3'], live
    got = apply_rename(source, 'Chamfer1', 'Break', taken_names=())
    assert not isinstance(got, Refusal), got
    assert "name='Chamfer2'" not in got.text
    assert "name='Chamfer3'" in got.text


def test_a_loop_and_an_if_and_a_helper_refuse_only_their_counter():
    """No part says run the file. A part still renames the other counter."""
    loop = _PLATE + """\
for _step in (0,):
    part.extrude(sketch, depth=1 * mm, name='Loop')
part.fillet('Slab.top', radius=0.3 * mm, name='F')
"""
    iff = _PLATE + """\
if True:
    part.extrude(sketch, depth=2 * mm, name='W')
part.extrude(sketch, depth=3 * mm)
part.fillet('Boss1.top', radius=0.3 * mm)
"""
    helper = _PLATE + """\
def boss(depth):
    return part.extrude(sketch, depth=depth)
boss(2 * mm)
part.extrude(sketch, depth=3 * mm)
part.fillet('Slab.top', radius=0.3 * mm, name='F')
"""
    for source, blocked, free in (
            (loop, {'Loop'}, {'F', 'Slab'}),
            (iff, {'W'}, {'Boss1', 'Fillet1', 'Slab'}),
            (helper, {'Boss1', 'Boss2'}, {'F', 'Slab'}),
    ):
        assert not _analysis(_parse(source)).claimed, source
        part = _run(source)
        bare = apply_rename(source, 'Slab', 'Zed')
        assert isinstance(bare, Refusal)
        assert bare.message == 'Run the file first.'
        assert bare.fix == (
            'The feature tree and this file do not name the same calls. '
            'Run the file, then rename or edit.')
        live = features_in_use(part)
        for name, kind, _counter in live:
            if kind == 'sketch':
                continue
            got = apply_rename(source, name, 'Zed', taken_names=live)
            if name in blocked:
                assert isinstance(got, Refusal), name
                assert got.message == _CANNOT.format(name=name), got.message
            if name in free:
                assert not isinstance(got, Refusal), (name, got)
                opened = edit_from_source(
                    source, name,
                    next(f for f in part.features if f.name == name),
                    live=live)
                assert not isinstance(opened, Refusal), (name, opened)
                applied = apply_edit(source, opened, live=live)
                assert not isinstance(applied, Refusal), (name, applied)


def test_a_computed_name_stays_an_expression_when_the_file_is_claimed():
    source = "boss = part.extrude(profile, depth=8.0 * mm, name=label)\n"
    got = apply_rename(source, 'boss', 'Slot1')
    assert isinstance(got, Refusal)
    assert got.message.startswith('boss is named by an expression')
    assert got.message != 'Run the file first.'


def test_a_unique_library_literal_is_rewritten():
    """``name='Flange'`` rewrites. ``name='Boss1'`` and a bare call do not."""
    source = _PLATE + """\
part.flange(nps=4, pressure_class=150, name='Flange')
part.flange(nps=4, pressure_class=150, name='RTJFlange')
part.oring_groove(plane=top, spec='AS568-214', name='FaceGroove')
part.oring_groove(plane=top, spec='AS568-214', name='BoreGroove')
part.oring_groove(plane=top, spec='AS568-214', name='SealGroove1')
part.oring_groove(plane=top, spec='AS568-214', name='SealGroove2')
part.sae_port(plane=top, spec='SAE-08', name='InletPort')
part.flange(nps=4, pressure_class=150, name='Boss1')
part.flange(nps=2, pressure_class=150)
"""
    names = (
        'Flange', 'RTJFlange', 'FaceGroove', 'BoreGroove',
        'SealGroove1', 'SealGroove2', 'InletPort',
    )
    live = [
        ('profile', 'sketch', 'sketch'),
        ('Slab', 'extrude', 'Boss'),
    ]
    live.extend((name, 'revolve', '') for name in names)
    live.append(('Boss1', 'revolve', ''))
    live.append(('Flange_NPS2_C1501', 'revolve', ''))
    for name in names:
        got = apply_rename(source, name, 'Zed', taken_names=live)
        assert not isinstance(got, Refusal), (name, got)
        assert "name='Zed'" in got.text
        # Only that call's name= moves. No pin is written onto another line.
        changed = [
            (left, right)
            for left, right in zip(source.splitlines(), got.text.splitlines())
            if left != right
        ]
        assert len(changed) == 1, (name, changed)
        assert name in changed[0][0]
    blocked = apply_rename(source, 'Boss1', 'Zed', taken_names=live)
    assert isinstance(blocked, Refusal), blocked
    assert blocked.message == _CANNOT.format(name='Boss1')
    bare = apply_rename(
        source, 'Flange_NPS2_C1501', 'Zed', taken_names=live)
    assert isinstance(bare, Refusal), bare
    assert bare.message == _CANNOT.format(name='Flange_NPS2_C1501')


def test_a_non_literal_hole_size_or_kind_is_opaque():
    """A variable size or kind is not guessed as Hole_M8."""
    sized = _PLATE + """\
CHART = 'M8'
part.hole(plane=top, kind='simple', size=CHART, through=True, name='Clearance')
part.fillet('Slab.top', radius=0.3 * mm, name='F')
"""
    kinded = _PLATE + """\
kind = 'tapped'
part.hole(plane=top, kind=kind, size='M8', through=True, name='Tap')
"""
    positional = _PLATE + """\
size = 'M8'
part.hole(top, (10 * mm, 10 * mm), 'simple', size, through=True, name='P')
"""
    for source, blocked in (
            (sized, 'Clearance'), (kinded, 'Tap'), (positional, 'P')):
        # Claimed, so Edit Feature still finds the call. The rename
        # refuses instead of grouping it as Hole_M8.
        assert _analysis(_parse(source)).claimed, source
        bare = apply_rename(source, blocked, 'Zed')
        assert isinstance(bare, Refusal), source
        assert bare.message == 'Run the file first.', bare.message
        part = _run(source)
        live = features_in_use(part)
        got = apply_rename(source, blocked, 'Zed', taken_names=live)
        assert isinstance(got, Refusal), (blocked, got)
        assert got.message == _CANNOT.format(name=blocked), got.message
    part = _run(sized)
    live = features_in_use(part)
    ok = apply_rename(sized, 'F', 'Zed', taken_names=live)
    assert not isinstance(ok, Refusal), ok
    chart = _PLATE + """\
CHART = 'M8'
part.hole(plane=top, kind='simple', size=CHART, through=True)
"""
    assert not _analysis(_parse(chart)).claimed


def test_hole_kind_and_size_follow_the_kernel():
    """Whitespace and case match ``Part.hole``. The token is the kernel's."""
    assert hole_counter_prefix(' Tapped ', 'M8') == 'Tap_M8'
    assert hole_counter_prefix('tapped', 'M8x1.25') == 'Tap_M8'
    assert hole_counter_prefix('simple', '#10-24') == 'Hole_n10'
    assert hole_counter_prefix('simple', 'm8') == ''
    assert hole_counter_prefix('nope', 'M8') == ''
    source = _PLATE + """\
part.hole(plane=top, kind=' Tapped ', size='M8', through=True)
part.hole(plane=top, kind='tapped', size='M8x1.25', through=True)
"""
    part = _run(source)
    names = [name for name, _kind, _counter in features_in_use(part)]
    assert 'Tap_M81' in names
    assert 'Tap_M82' in names
    assert 'Tap_M8x1_25' not in names
    assert 'Hole_M8' not in names
