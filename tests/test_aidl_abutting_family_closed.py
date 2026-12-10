"""G30 Path A: Abutting+ family is closed.

Named acceptance tests from docs/sc-g30-aidl.md §9.1 (spec PR #2973,
approved at 035735b1). Path A does not change residuals.
``TestAbuttingRightHonesty`` / ``TestAtopHonesty`` / ``TestOnFrontHonesty``
and ``TestSolveHonestScope.test_emit_does_not_solve_length`` stay the
honesty pins beside this close.

S1 (#2977 follow-up): ``ABUTTING_PLUS_FAMILY`` is the live membership
gate for assembly consume and sketch refuse.

#2998 review nits: pin ``_NON_FAMILY_PLACEMENT`` as a literal, keep the
import-time partition as a raise (not ``assert``), and pin the sketch
dispatch against a restored if-chain.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.solver import assembly_from_aidl, emit_aidl, solve_aidl
from kenforma.solver.aidl import (
    ABUTTING_PLUS_FAMILY,
    ABUTTING_PLUS_FAMILY_CLOSED,
    _INVENTED_CENTERED_FAMILY_CTORS,
    _NON_FAMILY_PLACEMENT,
    _PLACEMENT_CONSUME,
    _SKETCH_ABUTTING_PLUS_REFUSE,
    _SOLVE_CTORS,
    _abutting_plus_placement_spec,
    _placement_consume_spec,
    _unknown_constructor_skip,
)

_AIDL_PY = Path(__file__).resolve().parents[1] / 'kenforma' / 'solver' / 'aidl.py'

#: The 26 non-family placement names. A name added to both
#: ``_PLACEMENT_CONSUME`` and ``_NON_FAMILY_PLACEMENT`` would pass the
#: relative partition; this literal makes that change visible.
_PINNED_NON_FAMILY_PLACEMENT = frozenset({
    'Above',
    'Below',
    'InFront',
    'Behind',
    'LeftOf',
    'RightOf',
    'ToTheRightOf',
    'FullyRightOf',
    'ToTheLeftOf',
    'FullyLeftOf',
    'FullyAbove',
    'FullyInFront',
    'FullyBelow',
    'FullyBehind',
    'RightAligned',
    'AtRight',
    'LeftAligned',
    'AtLeft',
    'TopAligned',
    'AtTop',
    'BottomAligned',
    'AtBottom',
    'FrontAligned',
    'AtFront',
    'BackAligned',
    'AtBack',
})

_FAMILY_NAME_LITERALS = frozenset({
    'AbuttingRight',
    'OnRight',
    'AbuttingTop',
    'OnTop',
    'Atop',
    'AbuttingFront',
    'OnFront',
})

_ALLOWED_FAMILY_LISTING_NAMES = frozenset({
    'ABUTTING_PLUS_FAMILY',
    '_PLACEMENT_CONSUME',
    '_SKETCH_ABUTTING_PLUS_REFUSE',
    '_COMPOSITIONAL_CTORS',
})

from .aidl_solve_fixtures import (
    INCH_SI,
    _flush_above_from_mates,
    _in_front_from_mates,
    _left_of_from_mates,
    _length_off_target,
)


#: Sketch residual constructors ``solve_aidl`` already drives.
#: Path A must not add to or rewrite this set.
_PINNED_SOLVE_CTORS = frozenset({
    'Length',
    'Angle',
    'Horizontal',
    'Vertical',
    'Coincident',
    'Parallel',
    'Perpendicular',
    'Equal',
    'EqualLength',
    'EqualRadius',
    'EqualAngle',
    'EqualPointLineDistance',
    'LengthRatio',
    'LengthDifference',
    'AtMidpoint',
    'Fixed',
    'Distance',
    'Concentric',
    'Radius',
    'OnCurve',
    'PointOn',
    'Symmetric',
    'Tangent',
    'Diameter',
    'Equation',
    'HorizontallySymmetric',
    'VerticallySymmetric',
    'Orthogonal',
    'Above',
    'LeftOf',
    'Taller',
    'Inside',
    'Centered',
})


class TestAidlAbuttingFamilyClosed:
    """Honest close of Abutting+ — frozen set, refuse, emit, consume."""

    def test_closed_constructor_set(self):
        """The frozen set equals the seven first-class Abutting+ names."""
        assert ABUTTING_PLUS_FAMILY == frozenset({
            'AbuttingRight',
            'OnRight',
            'AbuttingTop',
            'OnTop',
            'Atop',
            'AbuttingFront',
            'OnFront',
        })
        assert 'OnRight' in ABUTTING_PLUS_FAMILY
        assert 'OnTop' in ABUTTING_PLUS_FAMILY
        assert 'Atop' in ABUTTING_PLUS_FAMILY
        assert 'OnFront' in ABUTTING_PLUS_FAMILY
        assert 'TransverselyAligned' not in ABUTTING_PLUS_FAMILY
        assert 'AlignedWith' not in ABUTTING_PLUS_FAMILY
        assert 'LeftoverSlot' not in ABUTTING_PLUS_FAMILY
        assert ABUTTING_PLUS_FAMILY <= frozenset(_PLACEMENT_CONSUME)
        assert ABUTTING_PLUS_FAMILY.isdisjoint(_INVENTED_CENTERED_FAMILY_CTORS)
        assert _NON_FAMILY_PLACEMENT == _PINNED_NON_FAMILY_PLACEMENT
        assert len(_NON_FAMILY_PLACEMENT) == 26
        assert frozenset(_PLACEMENT_CONSUME) - ABUTTING_PLUS_FAMILY == _NON_FAMILY_PLACEMENT
        assert _NON_FAMILY_PLACEMENT.isdisjoint(ABUTTING_PLUS_FAMILY)

    def test_unknown_name_refuses_family_closed(self):
        """Unknown names refuse with the same closed-family sentence."""
        closed = ABUTTING_PLUS_FAMILY_CLOSED
        assert closed == 'Abutting+ family is closed'
        stems = []
        for ctor in ('TransverselyAligned', 'LeftoverSlot', 'AlignedWith'):
            expected = _unknown_constructor_skip(ctor)
            assert expected == (
                f'solve_aidl skips unknown constructor {ctor} '
                f'(not a first-class leftover after CenteredWith; '
                f'{closed}; do not invent)'
            )
            text = (
                'Assembly("stack")\n'
                'bracket = Solid("bracket")\n'
                'plate = Solid("plate")\n'
                f'AddConstraint({ctor}(plate, bracket))\n'
            )
            asm, skipped = assembly_from_aidl(text)
            assert asm.mates == []
            assert expected in skipped
            result = solve_aidl(text)
            assert expected in result.warnings
            stems.append(expected.replace(ctor, '<ctor>'))
            assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-12)
            assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-12)
        assert len(set(stems)) == 1

        sketch = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(TransverselyAligned(A, B))\n'
        )
        result = solve_aidl(sketch)
        expected = _unknown_constructor_skip('TransverselyAligned')
        assert expected in result.warnings
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_emit_does_not_invent_abutting(self):
        """Mate-derived LeftOf / Above / InFront stay those names."""
        left = emit_aidl(_left_of_from_mates())
        assert 'AddConstraint(LeftOf(left, right' in left
        assert 'AbuttingRight' not in left
        assert 'Atop' not in left
        assert 'OnFront' not in left
        assert 'TransverselyAligned' not in left

        above = emit_aidl(_flush_above_from_mates())
        assert 'AddConstraint(Above(plate, bracket' in above
        assert 'AbuttingRight' not in above
        assert 'Atop' not in above
        assert 'OnFront' not in above
        assert 'TransverselyAligned' not in above

        front = emit_aidl(_in_front_from_mates())
        assert 'AddConstraint(InFront(front, back' in front
        assert 'AbuttingRight' not in front
        assert 'Atop' not in front
        assert 'OnFront' not in front
        assert 'TransverselyAligned' not in front

    def test_authored_abutting_right_still_consumes(self):
        """Authored AbuttingRight still consumes as +X / −X flush."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Abutting+ family is closed' in w for w in result.warnings)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_emit_still_does_not_solve(self):
        """Off-target Length emit leaves the free point unmoved."""
        sk = _length_off_target()
        assert getattr(sk, '_system_status', None) is None
        text = emit_aidl(sk)
        assert getattr(sk, '_system_status', None) is None
        bx = next(e.x for e in sk.entities if getattr(e, 'name', None) == 'B')
        assert float(bx) == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert 'Length(L, 5.0 * inch)' in text

    def test_residuals_unchanged(self):
        """Path A does not add or rewrite residual constructors."""
        assert _SOLVE_CTORS == _PINNED_SOLVE_CTORS
        assert ABUTTING_PLUS_FAMILY.isdisjoint(_SOLVE_CTORS)

    def test_family_membership_returns_placement_spec(self):
        """The frozen set is the live family-consume gate."""
        for name in ABUTTING_PLUS_FAMILY:
            assert _abutting_plus_placement_spec(name) == _PLACEMENT_CONSUME[name]
            assert _placement_consume_spec(name) == _PLACEMENT_CONSUME[name]
        assert _abutting_plus_placement_spec('LeftOf') is None
        assert _placement_consume_spec('LeftOf') == _PLACEMENT_CONSUME['LeftOf']
        assert _abutting_plus_placement_spec('Above') is None
        assert _abutting_plus_placement_spec('InFront') is None
        assert _abutting_plus_placement_spec('RightOf') is None
        assert _abutting_plus_placement_spec('TransverselyAligned') is None
        assert _abutting_plus_placement_spec('AlignedWith') is None
        assert _abutting_plus_placement_spec('LeftoverSlot') is None
        assert _placement_consume_spec('TransverselyAligned') is None
        assert _placement_consume_spec('LeftoverSlot') is None

    def test_placement_spec_consults_family_set(self, monkeypatch):
        """Emptying the frozen set stops family consume; fallback cannot catch it."""
        import kenforma.solver.aidl as aidl
        monkeypatch.setattr(aidl, 'ABUTTING_PLUS_FAMILY', frozenset())
        assert aidl._abutting_plus_placement_spec('AbuttingRight') is None
        assert aidl._abutting_plus_placement_spec('OnFront') is None
        assert aidl._placement_consume_spec('AbuttingRight') is None
        assert aidl._placement_consume_spec('OnFront') is None
        assert aidl._placement_consume_spec('LeftOf') == aidl._PLACEMENT_CONSUME['LeftOf']

        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert asm.mates == []
        assert skipped

    def test_each_family_member_assembly_consumes(self):
        """Every closed-family name still consumes as flush placement."""
        operands = {
            'AbuttingRight': ('right', 'left'),
            'OnRight': ('right', 'left'),
            'AbuttingTop': ('plate', 'bracket'),
            'OnTop': ('plate', 'bracket'),
            'Atop': ('plate', 'bracket'),
            'AbuttingFront': ('front', 'back'),
            'OnFront': ('front', 'back'),
        }
        plus_minus = {
            'AbuttingRight': ('+X', '-X'),
            'OnRight': ('+X', '-X'),
            'AbuttingTop': ('+Z', '-Z'),
            'OnTop': ('+Z', '-Z'),
            'Atop': ('+Z', '-Z'),
            'AbuttingFront': ('+Y', '-Y'),
            'OnFront': ('+Y', '-Y'),
        }
        assert frozenset(operands) == ABUTTING_PLUS_FAMILY
        for ctor in sorted(ABUTTING_PLUS_FAMILY):
            arg0, arg1 = operands[ctor]
            plus_face, minus_face = plus_minus[ctor]
            text = (
                'Assembly("stack")\n'
                f'{arg1} = Solid("{arg1}")\n'
                f'{arg0} = Solid("{arg0}")\n'
                f'AddConstraint({ctor}({arg0}, {arg1}))\n'
            )
            asm, skipped = assembly_from_aidl(text)
            assert skipped == [], (ctor, skipped)
            assert len(asm.mates) == 1, ctor
            mate = asm.mates[0]
            assert mate.kind.name == 'COINCIDENT', ctor
            assert mate.entity_a.name == plus_face, ctor
            assert mate.entity_a.instance.name == arg1, ctor
            assert mate.entity_b.name == minus_face, ctor
            assert mate.entity_b.instance.name == arg0, ctor
            result = solve_aidl(text)
            assert result.converged, (ctor, result.summary())
            assert not any(ABUTTING_PLUS_FAMILY_CLOSED in w for w in result.warnings)

    def test_each_family_member_sketch_refuses_via_family(self):
        """Sketch Abutting+ names refuse through family membership."""
        assert frozenset(_SKETCH_ABUTTING_PLUS_REFUSE) == ABUTTING_PLUS_FAMILY
        for ctor in sorted(ABUTTING_PLUS_FAMILY):
            text = (
                'Solid("sketch")\n'
                'A = Point((0.0 * inch, 0.0 * inch))\n'
                'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
                f'AddConstraint({ctor}(A, B))\n'
            )
            result = solve_aidl(text)
            assert any(
                f'sketch {ctor} is not a residual' in w
                and 'no AABB invent' in w
                for w in result.warnings
            ), (ctor, result.warnings)
            ax, ay = result.positions['A']
            assert ax == pytest.approx(0.0, abs=1e-12), ctor
            assert ay == pytest.approx(0.0, abs=1e-12), ctor

    def test_sketch_refuse_consults_family_set(self, monkeypatch):
        """Emptying the frozen set stops the per-name sketch refuse.

        Reverting the sketch dispatch to ``if ctor == 'AbuttingRight'``
        (QA #2998) would still emit the per-name sentence after this
        patch, so the if-chain cannot come back unnoticed.
        """
        import kenforma.solver.aidl as aidl
        monkeypatch.setattr(aidl, 'ABUTTING_PLUS_FAMILY', frozenset())
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingRight(A, B))\n'
        )
        result = solve_aidl(text)
        assert not any(
            'sketch AbuttingRight is not a residual' in w
            for w in result.warnings
        ), result.warnings
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_family_invariants_are_raises_not_asserts(self):
        """The import-time partition is a raise, so ``-O`` cannot strip it."""
        tree = ast.parse(_AIDL_PY.read_text(encoding='utf-8'))
        watched = {
            'ABUTTING_PLUS_FAMILY',
            '_NON_FAMILY_PLACEMENT',
            '_SKETCH_ABUTTING_PLUS_REFUSE',
            '_PLACEMENT_CONSUME',
        }
        leftover = []
        for node in tree.body:
            if not isinstance(node, ast.Assert):
                continue
            names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
            if names & watched:
                leftover.append(ast.dump(node.test)[:80])
        assert leftover == []

    def test_partition_survives_python_optimize(self):
        """``python -O`` still imports and still holds the partition."""
        script = (
            'from kenforma.solver.aidl import ('
            'ABUTTING_PLUS_FAMILY, _NON_FAMILY_PLACEMENT, _PLACEMENT_CONSUME'
            '); '
            'ok = _NON_FAMILY_PLACEMENT == ('
            'frozenset(_PLACEMENT_CONSUME) - ABUTTING_PLUS_FAMILY); '
            'raise SystemExit(0 if ok else "partition drifted under -O")'
        )
        repo = Path(__file__).resolve().parents[1]
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(
            [str(repo), env.get('PYTHONPATH', '')]
        )
        proc = subprocess.run(
            [sys.executable, '-O', '-c', script],
            check=False,
            capture_output=True,
            text=True,
            cwd=repo,
            env=env,
        )
        assert proc.returncode == 0, proc.stderr or proc.stdout

    def test_no_hardcoded_family_membership_bypass(self):
        """Family names are not ``ctor == 'AbuttingRight'`` dispatch.

        KR-A #2998: sites outside the frozen set / consume table / sketch
        refuse map / compositional listing must not re-list the seven
        names as an equality or an inline tuple membership check.
        ``kenforma/aidl.py`` does not exist; the module is
        ``kenforma/solver/aidl.py``.
        """
        assert not (Path(__file__).resolve().parents[1] / 'kenforma' / 'aidl.py').exists()
        tree = ast.parse(_AIDL_PY.read_text(encoding='utf-8'))
        assigned = _family_listing_assignment_nodes(tree)
        hits = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            if _compare_is_inside(node, assigned):
                continue
            for name in _family_names_in_compare(node):
                hits.append((node.lineno, name))
        assert hits == []


def _const_str(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _family_listing_assignment_nodes(tree: ast.AST) -> frozenset[ast.AST]:
    """Set / dict literals that list family names on purpose."""
    out = []
    for node in tree.body:
        targets = []
        value = None
        if isinstance(node, ast.Assign):
            targets = node.targets
            value = node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
            value = node.value
        if value is None:
            continue
        for target in targets:
            if isinstance(target, ast.Name) and target.id in _ALLOWED_FAMILY_LISTING_NAMES:
                out.append(value)
    return frozenset(out)


def _compare_is_inside(node: ast.AST, containers: frozenset[ast.AST]) -> bool:
    for container in containers:
        for child in ast.walk(container):
            if child is node:
                return True
    return False


def _family_names_in_compare(node: ast.Compare) -> list[str]:
    found = []
    eq_sides = [_const_str(node.left)]
    in_containers = []
    for op, comparator in zip(node.ops, node.comparators):
        if isinstance(op, (ast.Eq, ast.NotEq)):
            eq_sides.append(_const_str(comparator))
        elif isinstance(op, (ast.In, ast.NotIn)):
            in_containers.append(comparator)
    for name in eq_sides:
        if name in _FAMILY_NAME_LITERALS:
            found.append(name)
    for container in in_containers:
        if isinstance(container, ast.Name):
            continue
        if isinstance(container, (ast.Tuple, ast.List, ast.Set)):
            for elt in container.elts:
                name = _const_str(elt)
                if name in _FAMILY_NAME_LITERALS:
                    found.append(name)
    return found
