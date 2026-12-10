"""
tests/test_sketch_unresolved_operand.py
=======================================
#3493 option 2: a missing name used only as a constrain / relation
operand becomes an unresolved placeholder. Dangling lists it, the
rest of the sketch still solves, and any other NameError raises
exactly as today.

The mutant pin removes the placeholder path. A survivor means the
issue case would NameError again and never reach ``sketch.constraints``.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry, EntityType
from kenforma.runner import KenformaRunner
from kenforma.sketch import Sketch, SketchPlane
from kenforma.sketch._unresolved import (
    RELATION_FACTORIES,
    UnresolvedOperand,
    dangling_operand_warning,
    invoke_sketch_function,
    is_unresolved_operand,
    placeholder_for_unresolved_name,
    relation_operand_only_names,
    unresolved_placeholders,
)
from kenforma.solver import ConstraintSolver, diagnose_sketch, entity_dof
from kenforma.ui.sketch_dangling import dangling_relations
from kenforma.ui.sketch_dof import DofSession
from kenforma.ui.sketch_relations import (
    KIND_DANGLING,
    filter_relations,
    list_relations,
)
from kenforma.ui.sketch_status import report_chip_text
from kenforma.units import UnitSystem, degree, mm


UNRESOLVED_PY = (
    Path(__file__).resolve().parent.parent
    / 'kenforma' / 'sketch' / '_unresolved.py'
)

PLACEHOLDER_PATH = '''    extras: dict = {}
    for name in relation_operand_only_names(func):
        if _name_already_resolves(func, name):
            continue
        extras[name] = placeholder_for_unresolved_name(name)
    return extras'''

PLACEHOLDER_PATH_REMOVED = '''    extras: dict = {}
    return extras'''

# Issue #3493: L3 = sk.line(...) was deleted; the parallel call stayed.
ISSUE_CASE = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 2.0 * mm, name='B')
    c = sk.point(0.0 * mm, 6.0 * mm, name='C')
    d = sk.point(8.0 * mm, 6.0 * mm, name='D')
    L1 = sk.line(a, b, name='L1')
    L2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(L1),
        sk.horizontal(L2),
        sk.length(L1) == 10.0 * mm,
        sk.parallel(L1, L3),
    )
    return sk

profile()
'''

NON_RELATION_LINE = '''\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    sk.line(a, missing_end, name='L1')
    return sk

profile()
'''


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _issue_sketch(result):
    wrapper = result.namespace.get('profile')
    sketch = getattr(wrapper, '_last_sketch', None)
    assert sketch is not None
    return sketch


def _load_unresolved_source(text: str, name: str):
    spec = importlib.util.spec_from_loader(name, loader=None)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(text, name, 'exec'), module.__dict__)  # noqa: S102
    return module


def test_issue_case_dangling_lists_it_and_other_relations_still_solve():
    """#3493: Dangling lists the leftover parallel; L1 still solves."""
    result = KenformaRunner().run_source(ISSUE_CASE)
    assert result.success, result.errors
    sketch = _issue_sketch(result)
    hits = dangling_relations(sketch)
    assert len(hits) == 1
    expr = hits[0]
    assert expr.kind == 'parallel'
    assert is_unresolved_operand(expr.rhs)
    assert isinstance(expr.rhs, UnresolvedOperand)
    assert expr.rhs.name == 'L3'
    assert expr.rhs.entity_type is EntityType.UNKNOWN
    assert expr.rhs not in sketch.entities
    assert dangling_operand_warning('L3') in result.warnings

    rows = list_relations(sketch)
    dangling = filter_relations(rows, status=KIND_DANGLING)
    assert len(dangling) == 1
    assert dangling[0].kind == 'parallel'
    assert dangling[0].status == 'Dangling'
    assert 'L3' in dangling[0].entity_names
    assert any(item.missing for item in dangling[0].entities)

    report = entity_dof(sketch)
    session = DofSession(clock=lambda: 0.0)
    session.bind_sketch(sketch)
    session.accept_report(report, session.generation)
    chip = session.chip_text()
    assert chip == report_chip_text(report, dangling=1)
    assert chip.startswith('Dangling')

    solved = ConstraintSolver().solve(sketch)
    assert solved.converged, (solved.status, solved.errors, solved.warnings)
    assert dangling_operand_warning('L3') in solved.warnings
    ax, ay = solved.positions['A']
    bx, by = solved.positions['B']
    assert ay == pytest.approx(0.0, abs=1e-9)
    assert by == pytest.approx(ay, abs=1e-9)
    length_m = ((bx - ax) ** 2 + (by - ay) ** 2) ** 0.5
    assert length_m == pytest.approx(0.010, abs=1e-6)


def test_non_relation_nameerror_still_raises():
    """A NameError outside a relation operand is still the interpreter's."""
    result = KenformaRunner().run_source(NON_RELATION_LINE)
    assert result.success is False
    assert result.errors == [
        "Execution error: name 'missing_end' is not defined",
    ]
    assert result.exception is not None
    assert 'NameError' in result.exception

    def nameerror_assignment(sk):
        missing_value  # noqa: F821
        return sk

    with pytest.raises(NameError) as raw:
        nameerror_assignment(None)
    with pytest.raises(NameError) as wrapped:
        invoke_sketch_function(nameerror_assignment, None)
    assert type(wrapped.value) is NameError
    assert str(wrapped.value) == str(raw.value)
    assert wrapped.value.name == raw.value.name == 'missing_value'


def test_removing_the_placeholder_path_fails():
    """Mutant: drop the injection loop and the issue case NameErrors."""
    text = UNRESOLVED_PY.read_text(encoding='utf-8')
    assert text.count(PLACEHOLDER_PATH) == 1, 'placeholder path anchor gone'
    mutant = _load_unresolved_source(
        text.replace(PLACEHOLDER_PATH, PLACEHOLDER_PATH_REMOVED, 1),
        name='unresolved_placeholder_mutant',
    )

    def issue_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        return sk

    live_sketch = _sketch()
    live = invoke_sketch_function(issue_body, live_sketch)
    assert any(is_unresolved_operand(getattr(expr, 'rhs', None))
               for expr in live.constraints)

    with pytest.raises(NameError, match="name 'L3' is not defined"):
        mutant.invoke_sketch_function(issue_body, _sketch())
    assert mutant.unresolved_placeholders(issue_body) == {}


def test_placeholder_is_only_for_relation_operands():
    def uses_line_and_parallel(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        sk.line(a, L3, name='L1')  # noqa: F821
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        return sk

    assert 'L3' not in relation_operand_only_names(uses_line_and_parallel)
    assert 'L3' not in unresolved_placeholders(uses_line_and_parallel)
    placeholder = placeholder_for_unresolved_name('L3')
    assert is_unresolved_operand(placeholder)
    assert placeholder.name == 'L3'
    assert placeholder.entity_type is EntityType.UNKNOWN


def _entities(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 6.0 * mm, name='C')
    d = sk.point(8.0 * mm, 6.0 * mm, name='D')
    e = sk.point(3.0 * mm, 4.0 * mm, name='E')
    f = sk.point(12.0 * mm, 9.0 * mm, name='F')
    L1 = sk.line(a, b, name='L1')
    L2 = sk.line(c, d, name='L2')
    L3 = sk.line(e, f, name='L3')
    o = sk.point(20.0 * mm, 0.0 * mm, name='O')
    circ = sk.circle(o, 3.0 * mm, name='C1')
    o2 = sk.point(20.0 * mm, 8.0 * mm, name='O2')
    circ2 = sk.circle(o2, 2.0 * mm, name='C2')
    return {
        'A': a, 'B': b, 'C': c, 'D': d, 'E': e, 'F': f,
        'L1': L1, 'L2': L2, 'L3': L3,
        'O': o, 'C1': circ, 'O2': o2, 'C2': circ2,
    }


def _dangling_expr(sk, kind, ents, gone):
    a, b = ents['A'], ents['B']
    L1, L2, L3 = ents['L1'], ents['L2'], ents['L3']
    C1 = ents['C1']
    makers = {
        'above': lambda: sk.above(a, gone),
        'angle': lambda: sk.angle(L2, gone) == (30 * degree),
        'centered': lambda: sk.centered(L1, gone),
        'coincident': lambda: sk.coincident(a, gone),
        'collinear': lambda: sk.collinear(L1, gone),
        'concentric': lambda: sk.concentric(C1, gone),
        'curvature': lambda: sk.curvature(gone, L1),
        'distance': lambda: sk.distance(a, gone) == (5.0 * mm),
        'equal': lambda: sk.equal(L1, gone),
        'equal_curve_length': lambda: sk.equal_curve_length(L1, gone),
        'equal_angle': lambda: sk.equal_angle(L1, L2, L3, gone),
        'equal_point_line_distance': lambda: sk.equal_point_line_distance(
            a, L1, gone, L2),
        'fixed_point': lambda: sk.fixed_point(gone),
        'horizontal': lambda: sk.horizontal(gone),
        'horizontally_symmetric': lambda: sk.horizontally_symmetric(a, gone),
        'inside': lambda: sk.inside(C1, gone),
        'left_of': lambda: sk.left_of(a, gone),
        'length': lambda: sk.length(gone) == (10.0 * mm),
        'path_length': lambda: sk.path_length([L1, gone]) == (10.0 * mm),
        'arc_length': lambda: sk.arc_length(gone) == (10.0 * mm),
        'length_difference': lambda: sk.length_difference(L1, gone, 2.0 * mm),
        'length_ratio': lambda: sk.length_ratio(L1, gone, 2.0),
        'merge': lambda: sk.merge(a, gone),
        'midpoint': lambda: sk.midpoint(gone, L1),
        'on_curve': lambda: sk.on_curve(gone, L1),
        'parallel': lambda: sk.parallel(L1, gone),
        'pierce': lambda: sk.pierce(gone, L1),
        'perpendicular': lambda: sk.perpendicular(L1, gone),
        'radius': lambda: sk.radius(gone) == (3.0 * mm),
        'symmetric': lambda: sk.symmetric(a, b, about=gone),
        'taller': lambda: sk.taller(L1, gone),
        'tangent': lambda: sk.tangent(L1, gone),
        'vertical': lambda: sk.vertical(gone),
        'vertically_symmetric': lambda: sk.vertically_symmetric(a, gone),
    }
    assert set(makers) == RELATION_FACTORIES
    return makers[kind]()


def _positions_match(left, right) -> None:
    assert set(left) == set(right)
    for name in left:
        assert left[name] == pytest.approx(right[name], abs=1e-9), name


@pytest.mark.parametrize('kind', sorted(RELATION_FACTORIES))
def test_dangling_kind_leaves_geometry_and_dof_unchanged(kind):
    """Every factory kind with a dangling operand is a no-op residual."""
    dangling = _sketch()
    ents = _entities(dangling)
    dangling.constrain(_dangling_expr(
        dangling, kind, ents, UnresolvedOperand('Gone'),
    ))
    clean = _sketch()
    _entities(clean)
    solved_d = ConstraintSolver().solve(dangling)
    solved_c = ConstraintSolver().solve(clean)
    assert solved_d.converged, (kind, solved_d.status, solved_d.errors)
    assert solved_c.converged, (kind, solved_c.status, solved_c.errors)
    _positions_match(solved_d.positions, solved_c.positions)
    assert entity_dof(dangling).total_dof == entity_dof(clean).total_dof
    assert diagnose_sketch(dangling) is diagnose_sketch(clean)
    assert dangling_operand_warning('Gone') in solved_d.warnings


def test_dangling_angle_does_not_rotate_the_live_line():
    """KR-A B1: angle(L2, L9)==30 must not become angle-to-+X."""
    sk = _sketch()
    c = sk.point(0.0 * mm, 6.0 * mm, name='C')
    d = sk.point(8.0 * mm, 6.0 * mm, name='D')
    L2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(d),
        sk.angle(L2, UnresolvedOperand('L9')) == (30 * degree),
    )
    solved = ConstraintSolver().solve(sk)
    assert solved.converged
    cx, cy = solved.positions['C']
    dx, dy = solved.positions['D']
    assert cx == pytest.approx(0.0, abs=1e-9)
    assert cy == pytest.approx(0.006, abs=1e-9)
    assert dx == pytest.approx(0.008, abs=1e-9)
    assert dy == pytest.approx(0.006, abs=1e-9)
    assert dangling_operand_warning('L9') in solved.warnings


def test_a_fake_unresolved_object_still_raises_typeerror():
    class Fake:
        unresolved = True

    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    with pytest.raises(TypeError, match='SketchPoint'):
        sk.line(a, Fake(), name='L1')
    assert not is_unresolved_operand(Fake())


def test_ordinary_sketch_global_write_survives():
    """Locals are not placeholders, so global writes hit the real dict."""
    source = '''\
COUNT = 1
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    global COUNT
    COUNT += 1
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(0.0 * mm, 4.0 * mm, name='C')
    d = sk.point(10.0 * mm, 4.0 * mm, name='D')
    L1 = sk.line(a, b, name='L1')
    L2 = sk.line(c, d, name='L2')
    sk.constrain(sk.parallel(L1, L2))
    return sk

profile()
'''
    result = KenformaRunner().run_source(source)
    assert result.success, result.errors
    assert result.namespace['COUNT'] == 2
    assert dangling_relations(result.namespace['profile']._last_sketch) == ()

    def sound_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.horizontal(L1))
        return sk

    assert 'L1' not in relation_operand_only_names(sound_body)
    assert unresolved_placeholders(sound_body) == {}


def test_relation_operand_typo_warns_and_lists_dangling(caplog):
    def typo_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L33))  # noqa: F821
        return sk

    sketch = invoke_sketch_function(typo_body, _sketch())
    hits = dangling_relations(sketch)
    assert len(hits) == 1
    assert hits[0].kind == 'parallel'
    assert is_unresolved_operand(hits[0].rhs)
    assert hits[0].rhs.name == 'L33'
    with caplog.at_level('WARNING', logger='kenforma.solver'):
        solved = ConstraintSolver().solve(sketch)
    warn = dangling_operand_warning('L33')
    assert warn in solved.warnings
    assert warn in caplog.text


def test_attribute_access_still_raises_nameerror():
    def attr_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        sk.constrain(sk.coincident(L3.start, a))  # noqa: F821
        return sk

    with pytest.raises(NameError, match="name 'L3' is not defined"):
        invoke_sketch_function(attr_body, _sketch())


def test_name_inside_an_expression_still_raises_nameerror():
    def expr_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        v = a
        sk.constrain(sk.distance(a, L3 + v) == (5.0 * mm))  # noqa: F821
        return sk

    with pytest.raises(NameError, match="name 'L3' is not defined"):
        invoke_sketch_function(expr_body, _sketch())


def test_non_relation_typo_still_raises_nameerror():
    def typo_line(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        sk.line(a, bb, name='L1')  # noqa: F821
        return sk

    with pytest.raises(NameError, match="name 'bb' is not defined"):
        invoke_sketch_function(typo_line, _sketch())


def test_lambda_and_comprehension_scopes_still_raise():
    def lambda_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        (lambda: sk.constrain(sk.parallel(L1, L3)))()  # noqa: F821
        return sk

    def comp_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        [_ for _ in [sk.constrain(sk.parallel(L1, L3))]]  # noqa: F821
        return sk

    with pytest.raises(NameError, match="name 'L3' is not defined"):
        invoke_sketch_function(lambda_body, _sketch())
    with pytest.raises(NameError, match="name 'L3' is not defined"):
        invoke_sketch_function(comp_body, _sketch())


def _mixed_nested_bodies():
    """Operand use at function level plus a non-operand use in a nested scope."""

    def lambda_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        (lambda: L3.start)()  # noqa: F821
        return sk

    def listcomp_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        [_ for _ in (L3,)]  # noqa: F821
        return sk

    def setcomp_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        {_ for _ in (L3,)}  # noqa: F821
        return sk

    def dictcomp_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        {_: None for _ in (L3,)}  # noqa: F821
        return sk

    def genexp_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        tuple(_ for _ in (L3,))  # noqa: F821
        return sk

    def nested_def_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821

        def helper():
            return L3.length  # noqa: F821

        helper()
        return sk

    def nested_class_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821

        class Box:
            x = L3  # noqa: F821

        return sk

    return {
        'lambda': lambda_body,
        'listcomp': listcomp_body,
        'setcomp': setcomp_body,
        'dictcomp': dictcomp_body,
        'genexp': genexp_body,
        'nested_def': nested_def_body,
        'nested_class': nested_class_body,
    }


@pytest.mark.parametrize('kind', [
    'lambda', 'listcomp', 'setcomp', 'dictcomp', 'genexp',
    'nested_def', 'nested_class',
])
def test_mixed_use_in_nested_scope_still_raises_nameerror(kind):
    """QA2 A1: nested-scope use is non-operand, so L3 stays a NameError."""
    body = _mixed_nested_bodies()[kind]
    assert 'L3' not in relation_operand_only_names(body)
    assert 'L3' not in unresolved_placeholders(body)
    with pytest.raises(NameError, match="name 'L3' is not defined"):
        invoke_sketch_function(body, _sketch())


COUNT_DANGLING = 1


def test_placeholder_path_global_write_survives():
    """QA2 N1: a dangling sketch's global write hits the real module dict."""
    global COUNT_DANGLING
    before = COUNT_DANGLING

    def dangling_count(sk):
        global COUNT_DANGLING
        COUNT_DANGLING += 1
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        return sk

    assert 'L3' in unresolved_placeholders(dangling_count)
    sketch = invoke_sketch_function(dangling_count, _sketch())
    assert COUNT_DANGLING == before + 1
    assert any(is_unresolved_operand(getattr(expr, 'rhs', None))
               for expr in sketch.constraints)


def test_injected_names_are_removed_from_globals():
    """QA2 N2: placeholders leave ``func.__globals__`` even if the body raises."""

    def dangling_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        return sk

    def raising_body(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        L1 = sk.line(a, b, name='L1')
        sk.constrain(sk.parallel(L1, L3))  # noqa: F821
        raise RuntimeError('boom')

    for body in (dangling_body, raising_body):
        assert 'L3' in unresolved_placeholders(body)
        assert 'L3' not in body.__globals__

    invoke_sketch_function(dangling_body, _sketch())
    assert 'L3' not in dangling_body.__globals__

    with pytest.raises(RuntimeError, match='boom'):
        invoke_sketch_function(raising_body, _sketch())
    assert 'L3' not in raising_body.__globals__
