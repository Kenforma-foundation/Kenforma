"""Mirror Entities writer: one call, one import, refusals, kernel coords."""
from __future__ import annotations
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus, redundant_constraints
from kenforma.ui.context_menu import (
    TIP_SKETCH_MIRROR, TIP_SKETCH_MIRROR_EMPTY, sketch_entity_entries,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_click import selection_key
from kenforma.ui.sketch_constraint import (
    KIND_HORIZONTAL, OverlayCircle, OverlayLine, OverlayPoint,
    apply_constraint, hit_entity, overlay_entities,
)
from kenforma.ui.sketch_delete import delete_entities
from kenforma.ui.sketch_entity_feedback import menu_label_snapshot
from kenforma.ui.sketch_mirror import (
    ACTION_TEXT, MSG_EMPTY, MSG_MIRROR_GONE_ONE, MSG_ON_AXIS,
    commit_mirror, mirror_targets,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import execute_kenforma_source
HALF = (
    "from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
    "part = Part(name='plate')\n\n@part.sketch(part.XY_plane)\n"
    "def profile(sk):\n"
    "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
    "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
    "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n"
    "    L1 = sk.line(A, B, name='L1')\n"
    "    L5 = sk.line(A, C, name='L5')\n"
    "    sk.construction(L5, name='CL')\n"
    "    return sk\n")
def _xy():
    return place_on_standard('xy')
def _named(source, name):
    found = overlay_entities(source, _xy())
    assert not isinstance(found, Refusal), found
    return next(i for i in found if isinstance(i, OverlayLine) and i.name == name)
def test_one_call_and_import_once():
    l1, cl = _named(HALF, 'L1'), _named(HALF, 'CL')
    got = commit_mirror(HALF, _xy(), (l1,), cl)
    assert not isinstance(got, Refusal), got
    assert got.text.count(
        'from kenforma.sketch.transform import mirror_entities') == 1
    assert 'mirror_entities(sk, [L1], L5)' in got.text
    again = commit_mirror(got.text, _xy(), (l1,), cl)
    assert not isinstance(again, Refusal), again
    assert again.text.count(
        'from kenforma.sketch.transform import mirror_entities') == 1
    assert again.text.count('mirror_entities(sk, [L1], L5)') == 2
def test_emitted_source_mirrors_coords():
    l1, cl = _named(HALF, 'L1'), _named(HALF, 'CL')
    ns = execute_kenforma_source(commit_mirror(HALF, _xy(), (l1,), cl).text)
    sk = ns['profile']()
    images = [ln for ln in sk._lines.values() if ln.name not in ('L1', 'L5')]
    xs = {round(ln.start.x, 12) for ln in images} | {
        round(ln.end.x, 12) for ln in images}
    assert -0.04 in xs and 0.0 in xs
    result = ConstraintSolver().solve(sk)
    assert result.converged and result.errors == []
    assert result.system_status is not ConstraintSystemStatus.OVERCONSTRAINED
    assert redundant_constraints(sk) == ()
def test_no_centerline_and_on_axis_leave_source():
    l1 = _named(HALF, 'L1')
    assert isinstance(mirror_targets((l1,), l1), Refusal)
    assert str(mirror_targets((l1,), l1)) == MSG_EMPTY
    assert isinstance(commit_mirror(HALF, _xy(), (l1,), l1), Refusal)
    assert HALF.count('mirror_entities') == 0
    assert isinstance(commit_mirror(HALF, _xy(), (_named(HALF, 'CL'),),
                                    _named(HALF, 'CL')), Refusal)
    assert 'mirror_entities' not in HALF
def test_row_label_and_tip_pins():
    assert TIP_SKETCH_MIRROR_EMPTY is MSG_EMPTY == (
        'Select the entities and one construction centerline to mirror about.')
    assert MSG_ON_AXIS == 'Those entities already lie on the mirror axis.'
    assert TIP_SKETCH_MIRROR == (
        'Mirror the selected entities about the construction centerline.')
    assert ACTION_TEXT == '&Mirror Entities'
    l1 = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.0))
    entries = sketch_entity_entries(entity=l1)
    labels = menu_label_snapshot(entries)
    assert 'Modify' in labels
    assert labels[1] == 'Move Entities'
    modify = next(e for e in entries if getattr(e, 'title', None) == 'Modify')
    assert [c.label for c in modify.entries][0:2] == [
        'Mirror Entities', 'Offset Entities']
    row = next(c for c in modify.entries if c.label == 'Mirror Entities')
    assert row.glyph == 'sketch_mirror'
    assert row.glyph != ''
    assert row.tooltip == TIP_SKETCH_MIRROR_EMPTY
    ready = sketch_entity_entries(
        entity=l1, selected=(l1, OverlayLine(
            'CL', 'A', 'C', (0.0, 0.0), (0.0, 0.02),
            construction_name='CL')))
    modify = next(e for e in ready if getattr(e, 'title', None) == 'Modify')
    enabled = next(c for c in modify.entries if c.label == 'Mirror Entities')
    assert enabled.enabled is True
    assert enabled.tooltip == TIP_SKETCH_MIRROR
    assert isinstance(mirror_targets((), None), Refusal)
    assert isinstance(mirror_targets((), l1), Refusal)
def test_point_and_line_named_alike_select_separately():
    """#3171: kind-explicit ref; get_entity('L0') is the point, select the line."""
    src = (
        "from kenforma.units import mm\nfrom kenforma.part import Part\n\n"
        "part = Part(name='plate')\n\n@part.sketch(part.XY_plane)\n"
        "def profile(sk):\n"
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')\n"
        "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')\n"
        "    sk.point(10.0 * mm, 5.0 * mm, name='L0')\n"
        "    sk.line(A, B, name='L0')\n"
        "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n"
        "    L5 = sk.line(A, C, name='L5')\n"
        "    sk.construction(L5, name='CL')\n"
        "    return sk\n")
    found = overlay_entities(src, _xy())
    assert not isinstance(found, Refusal), found
    point = next(i for i in found if isinstance(i, OverlayPoint) and i.name == 'L0')
    line = next(i for i in found if isinstance(i, OverlayLine) and i.name == 'L0')
    axis = next(i for i in found if isinstance(i, OverlayLine) and i.name == 'CL')
    assert point.key == line.key == 'L0'
    assert selection_key(point) == ('OverlayPoint', 'L0')
    assert selection_key(line) == ('OverlayLine', 'L0')
    got = mirror_targets((line, axis), None)
    assert got == ((line,), axis)
    edit = commit_mirror(src, _xy(), (line,), axis)
    assert not isinstance(edit, Refusal), edit
    assert 'mirror_entities(sk, [' in edit.text
    call = next(
        row.strip() for row in edit.text.splitlines()
        if row.strip().startswith('mirror_entities('))
    assert "sk._lines['L0']" in call
    assert 'get_entity' not in call
    assert 'sk.point(' in edit.text and "name='L0'" in edit.text
    ns = execute_kenforma_source(edit.text)
    sk = ns['profile']()
    from kenforma.sketch._entities_geom import SketchLine, SketchPoint
    assert isinstance(sk.get_entity('L0'), SketchPoint)
    assert isinstance(sk._lines['L0'], SketchLine)
    xs = {
        round(ln.start.x, 12) for ln in sk._lines.values()
        if ln.name != 'L5'} | {
        round(ln.end.x, 12) for ln in sk._lines.values()
        if ln.name != 'L5'}
    assert -0.04 in xs
    mirrored_point = any(
        abs(float(pt.x) + 0.01) < 1e-9 and abs(float(pt.y) - 0.005) < 1e-9
        for pt in sk._points.values())
    assert mirrored_point is False


def test_mirror_after_fillet_executes():
    """Kernel N1: fillet a corner, then Mirror Entities, and the Run succeeds."""
    from kenforma.runner import KenformaRunner
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from tests.test_ui_sketch_corner import HV, _named

    source = HV.replace(
        '    return sk',
        "    sk.construction(L4, name='CL')\n    return sk")
    l1, l2 = _named(OverlayLine, 'L1', source), _named(OverlayLine, 'L2', source)
    fillet = commit_corner(
        source, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    l3 = _named(OverlayLine, 'L3', fillet.text)
    axis = _named(OverlayLine, 'CL', fillet.text)
    got = commit_mirror(fillet.text, _xy(), (l3,), axis)
    assert not isinstance(got, Refusal), got
    assert 'mirror_entities(sk, [L3], L4)' in got.text
    live = execute_kenforma_source(got.text)['profile']()
    assert 'L5' in live._lines and 'L0' in live._lines
    assert len(live._lines) == len(set(live._lines))
    result = KenformaRunner().run_source(got.text)
    assert result.success and not result.errors


def test_overlay_treats_mirrored_copies_as_first_class():
    l1, cl = _named(HALF, 'L1'), _named(HALF, 'CL')
    got = commit_mirror(HALF, _xy(), (l1,), cl)
    assert not isinstance(got, Refusal), got
    found = overlay_entities(got.text, _xy())
    assert not isinstance(found, Refusal), found
    copy = next(
        i for i in found
        if isinstance(i, OverlayLine)
        and i.name not in {'L1', 'L5', 'CL'}
        and i.start_uv and i.end_uv
        and min(i.start_uv[0], i.end_uv[0]) < -1e-6)
    assert copy.kernel_name == copy.name
    assert selection_key(copy) == ('OverlayLine', copy.name)
    assert selection_key(copy) != copy.name
    mid = (
        0.5 * (copy.start_uv[0] + copy.end_uv[0]),
        0.5 * (copy.start_uv[1] + copy.end_uv[1]),
    )
    hit = hit_entity(mid, found)
    assert selection_key(hit) == selection_key(copy)
    entries = sketch_entity_entries(entity=copy, selected=(copy,))
    modify = next(e for e in entries if getattr(e, 'title', None) == 'Modify')
    assert [c.label for c in modify.entries][0:2] == [
        'Mirror Entities', 'Offset Entities']
    deleted = delete_entities(got.text, _xy(), (copy,))
    assert not isinstance(deleted, Refusal), deleted
    assert not any(
        row.strip().startswith('mirror_entities(')
        for row in deleted.text.splitlines())
    assert deleted.summary == 'Deleted the mirror (1 copy).'
    assert MSG_MIRROR_GONE_ONE == 'Deleted the mirror (1 copy).'
    leftover_kns = [
        i.kernel_name for i in found
        if i.kernel_name and i.name not in {'A', 'B', 'C', 'L1', 'L5', 'CL'}]
    assert leftover_kns
    assert len(leftover_kns) == len(set(leftover_kns))
    for kn in leftover_kns:
        assert sum(1 for i in found if i.kernel_name == kn) == 1


def test_mirror_row_only_for_line_arc_circle_point():
    """#3133 kind guard: Mirror is hidden for spline/ellipse ('entity')."""
    from kenforma.ui.context_menu import KEY_SKETCH_MIRROR
    from kenforma.ui.sketch_dimension_infer import OverlayRejected

    spline = OverlayRejected('S1', 'spline')
    entries = sketch_entity_entries(entity=spline)
    modify = next(
        (item for item in entries if getattr(item, 'title', None) == 'Modify'),
        None)
    labels = [child.label for child in getattr(modify, 'entries', ())]
    assert 'Mirror Entities' not in labels
    assert KEY_SKETCH_MIRROR not in {
        child.key for child in getattr(modify, 'entries', ())}
    for entity in (
            OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.04, 0.0)),
            OverlayPoint('A', (0.0, 0.0)),
            OverlayCircle('C1', 'O', 0.01, (0.0, 0.0), kind='circle'),
            OverlayCircle(
                'A1', 'O', 0.01, (0.0, 0.0), kind='arc',
                start_angle=0.0, sweep_angle=1.0),
    ):
        entries = sketch_entity_entries(entity=entity)
        modify = next(
            item for item in entries if getattr(item, 'title', None) == 'Modify')
        assert any(child.label == 'Mirror Entities' for child in modify.entries)


def _leftover_line(found, *, exclude):
    return next(
        i for i in found
        if isinstance(i, OverlayLine)
        and i.name not in exclude
        and i.kernel_name
        and i.start_uv and i.end_uv
        and min(i.start_uv[0], i.end_uv[0]) < -1e-6)


def test_overlay_after_fillet_and_mirror_does_not_promote_fillet_arcs_as_mirror_copies():
    from kenforma.ui.sketch_corner import CornerPlan, commit_corner
    from kenforma.ui.sketch_mirror import mirror_delete_statements
    from tests.test_ui_sketch_corner import HV, _named

    source = HV.replace(
        '    return sk',
        "    sk.construction(L4, name='CL')\n    return sk")
    l1, l2 = _named(OverlayLine, 'L1', source), _named(OverlayLine, 'L2', source)
    fillet = commit_corner(
        source, _xy(), (l1, l2), CornerPlan(kind='fillet', distance_m=0.005))
    assert not isinstance(fillet, Refusal), fillet
    l3 = _named(OverlayLine, 'L3', fillet.text)
    axis = _named(OverlayLine, 'CL', fillet.text)
    got = commit_mirror(fillet.text, _xy(), (l3,), axis)
    assert not isinstance(got, Refusal), got
    found = overlay_entities(got.text, _xy())
    assert not isinstance(found, Refusal), found
    leftover_kns = [
        i.kernel_name for i in found
        if i.kernel_name and i.name not in {
            'A', 'B', 'C', 'D', 'L1', 'L2', 'L3', 'L4', 'CL'}]
    assert leftover_kns
    assert len(leftover_kns) == len(set(leftover_kns))
    for kn in leftover_kns:
        assert sum(1 for i in found if i.kernel_name == kn) == 1
    live = execute_kenforma_source(got.text)['profile']()
    fillet_arcs = list((getattr(live, '_arcs', {}) or {}).values())
    assert fillet_arcs
    before = got.text.count('mirror_entities')
    for arc in fillet_arcs:
        row = next(
            (i for i in found
             if isinstance(i, OverlayCircle)
             and (i.kernel_name == arc.name or i.name == arc.name)),
            None)
        if row is None:
            fake = OverlayCircle(
                name=arc.name, center_name='', radius=0.005,
                center_uv=(0.0, 0.0), kind='arc', kernel_name=arc.name)
            deleted = delete_entities(got.text, _xy(), (fake,))
            assert isinstance(deleted, Refusal)
            assert str(deleted) == (
                'That sketch entity is not in the file. '
                'Run again (F5), then delete it.')
            tree = __import__('ast').parse(got.text)
            func = next(
                n for n in tree.body if getattr(n, 'name', '') == 'profile')
            assert mirror_delete_statements(func, fake, got.text) == []
        else:
            deleted = delete_entities(got.text, _xy(), (row,))
            if isinstance(deleted, Refusal):
                assert str(deleted) == (
                    'That sketch entity is not in the file. '
                    'Run again (F5), then delete it.')
            else:
                assert 'mirror_entities(sk, [L3], L4)' in deleted.text
    assert got.text.count('mirror_entities') == before


def test_delete_of_a_mirrored_copy_from_the_first_of_two_mirror_calls_removes_only_that_call():
    two = HALF.replace(
        "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n",
        "    C = sk.point(0.0 * mm, 20.0 * mm, name='C')\n"
        "    D = sk.point(40.0 * mm, 20.0 * mm, name='D')\n")
    two = two.replace(
        "    L1 = sk.line(A, B, name='L1')\n",
        "    L1 = sk.line(A, B, name='L1')\n"
        "    L2 = sk.line(B, D, name='L2')\n")
    found = overlay_entities(two, _xy())
    assert not isinstance(found, Refusal), found
    l1 = next(i for i in found if isinstance(i, OverlayLine) and i.name == 'L1')
    l2 = next(i for i in found if isinstance(i, OverlayLine) and i.name == 'L2')
    cl = next(i for i in found if isinstance(i, OverlayLine) and i.name == 'CL')
    first = commit_mirror(two, _xy(), (l1,), cl)
    assert not isinstance(first, Refusal), first
    again = overlay_entities(first.text, _xy())
    assert not isinstance(again, Refusal), again
    l2 = next(i for i in again if isinstance(i, OverlayLine) and i.name == 'L2')
    cl = next(i for i in again if isinstance(i, OverlayLine) and i.name == 'CL')
    both = commit_mirror(first.text, _xy(), (l2,), cl)
    assert not isinstance(both, Refusal), both
    calls = [
        row.strip() for row in both.text.splitlines()
        if row.strip().startswith('mirror_entities(')]
    assert calls == [
        'mirror_entities(sk, [L1], L5)',
        'mirror_entities(sk, [L2], L5)',
    ]
    first_lineno = next(
        i for i, row in enumerate(both.text.splitlines(), 1)
        if row.strip() == 'mirror_entities(sk, [L1], L5)')
    found = overlay_entities(both.text, _xy())
    assert not isinstance(found, Refusal), found
    copy = next(
        i for i in found
        if isinstance(i, OverlayLine)
        and i.kernel_name
        and i.lineno == first_lineno
        and i.name not in {'L1', 'L2', 'L5', 'CL'})
    other = next(
        i for i in found
        if isinstance(i, OverlayLine)
        and i.kernel_name
        and i.lineno != first_lineno
        and i.name not in {'L1', 'L2', 'L5', 'CL'})
    assert other.lineno != copy.lineno
    deleted = delete_entities(both.text, _xy(), (copy,))
    assert not isinstance(deleted, Refusal), deleted
    left = [
        row.strip() for row in deleted.text.splitlines()
        if row.strip().startswith('mirror_entities(')]
    assert left == ['mirror_entities(sk, [L2], L5)']
    rest = overlay_entities(deleted.text, _xy())
    assert not isinstance(rest, Refusal), rest
    second = _leftover_line(rest, exclude={'L1', 'L2', 'L5', 'CL'})
    assert second.kernel_name
    remain_lineno = next(
        i for i, row in enumerate(deleted.text.splitlines(), 1)
        if row.strip() == 'mirror_entities(sk, [L2], L5)')
    assert second.lineno == remain_lineno


def test_horizontal_on_a_mirrored_copy_writes_kind_qualified_and_runs():
    from kenforma.runner import KenformaRunner

    l1, cl = _named(HALF, 'L1'), _named(HALF, 'CL')
    got = commit_mirror(HALF, _xy(), (l1,), cl)
    assert not isinstance(got, Refusal), got
    found = overlay_entities(got.text, _xy())
    assert not isinstance(found, Refusal), found
    copy = _leftover_line(found, exclude={'L1', 'L5', 'CL'})
    written = apply_constraint(got.text, _xy(), KIND_HORIZONTAL, (copy,))
    assert not isinstance(written, Refusal), written
    assert f"sk.constrain(sk.horizontal(sk._lines[{copy.kernel_name!r}]))" in written.text
    result = KenformaRunner().run_source(written.text)
    assert result.errors == []


def test_delete_of_a_mirrored_copy_says_the_mirror_was_removed():
    l1, cl = _named(HALF, 'L1'), _named(HALF, 'CL')
    got = commit_mirror(HALF, _xy(), (l1,), cl)
    assert not isinstance(got, Refusal), got
    found = overlay_entities(got.text, _xy())
    assert not isinstance(found, Refusal), found
    copy = _leftover_line(found, exclude={'L1', 'L5', 'CL'})
    deleted = delete_entities(got.text, _xy(), (copy,))
    assert not isinstance(deleted, Refusal), deleted
    assert deleted.summary == 'Deleted the mirror (1 copy).'
