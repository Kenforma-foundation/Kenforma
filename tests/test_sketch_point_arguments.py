"""
tests/test_sketch_point_arguments.py
====================================
A ``SketchPoint`` parameter takes a ``SketchPoint``, and says so.

The defect: ``sk.circle((0 * inch, 0 * inch), R)`` was accepted where the
signature says ``SketchPoint``. The part **built** — ``Disc.bottom``,
``Disc.lateral`` and ``Disc.top`` all named, the solid correct — and then
``part.geometry_hash()`` raised ``AttributeError: 'tuple' object has no
attribute '_x_si'``. A part that looked entirely valid had no obtainable
hash, and the hash is what pins a ``.kendraw`` to its part and drives
change detection, so the failure landed a long way from its cause.

Measured while fixing it: **all seven** of ``Sketch``'s ``SketchPoint``
parameters took a bare tuple, and all four entity constructors —
``circle``, ``ellipse``, ``arc``, ``line`` — reached the same
``AttributeError``. So the guard is one shared boundary check, not a
special case for circles.

The fix is at the boundary, not in the hasher. A hasher that coped with a
tuple would be guessing at what the tuple was meant to be, and the part
would still be unconstrainable.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, inch


UNITS = UnitSystem(length=inch, angle=degree)


def _sketch():
    return Sketch(plane=SketchPlane.XY, units=UNITS, registry=ColorRegistry())


def _part(name='disc'):
    return Part(units=UNITS, name=name, material=Material.aluminum(),
                registry=ColorRegistry())


#: Every ``SketchPoint`` parameter on ``Sketch``, and a call that reaches
#: it with a bare tuple. ``TestTheTableIsComplete`` reads the signatures
#: and asserts this table covers all of them, so a new point-taking method
#: fails here rather than shipping unguarded.
def _entity_calls(sk):
    origin = sk.point(0 * inch, 0 * inch, name='O')
    other = sk.point(1 * inch, 0 * inch, name='B')
    line = sk.line(origin, other, name='ref')
    tup = (0 * inch, 0 * inch)
    return {
        'sk.circle(center)': lambda: sk.circle(tup, 1 * inch, name='c'),
        'sk.ellipse(center)': lambda: sk.ellipse(tup, 1 * inch, 0.5 * inch,
                                                 name='e'),
        'sk.arc(center)': lambda: sk.arc(tup, 1 * inch, 0 * degree,
                                         180 * degree, name='a'),
        'sk.line(start)': lambda: sk.line(tup, other, name='l1'),
        'sk.line(end)': lambda: sk.line(origin, tup, name='l2'),
        'sk.infinite_line(p)': lambda: sk.infinite_line(tup, (1 * inch, 0 * inch)),
        'sk.fixed_point(point)': lambda: sk.fixed_point(tup),
        'sk.midpoint(point)': lambda: sk.midpoint(tup, line),
        'sk.on_curve(point)': lambda: sk.on_curve(tup, line),
        'sk.pierce(point)': lambda: sk.pierce(tup, line),
        'sk.horizontally_symmetric(a)':
            lambda: sk.horizontally_symmetric(tup, other),
        'sk.horizontally_symmetric(b)':
            lambda: sk.horizontally_symmetric(origin, tup),
        'sk.vertically_symmetric(a)':
            lambda: sk.vertically_symmetric(tup, other),
        'sk.vertically_symmetric(b)':
            lambda: sk.vertically_symmetric(origin, tup),
        'sk.equal_point_line_distance(point_a)':
            lambda: sk.equal_point_line_distance(tup, line, other, line),
        'sk.equal_point_line_distance(point_b)':
            lambda: sk.equal_point_line_distance(origin, line, tup, line),
        'sk.conic(start)': lambda: sk.conic(tup, other, origin, name='cn1'),
        'sk.conic(end)': lambda: sk.conic(origin, tup, other, name='cn2'),
        'sk.conic(apex)': lambda: sk.conic(origin, other, tup, name='cn3'),
        'sk.parabola(focus)':
            lambda: sk.parabola(tup, other, origin, other, name='pb1'),
        'sk.parabola(vertex)':
            lambda: sk.parabola(origin, tup, other, origin, name='pb2'),
        'sk.parabola(start)':
            lambda: sk.parabola(origin, other, tup, other, name='pb3'),
        'sk.parabola(end)':
            lambda: sk.parabola(origin, other, origin, tup, name='pb4'),
    }


CALL_NAMES = sorted(_entity_calls(_sketch()))


class TestEveryPointArgumentIsChecked:

    @pytest.mark.parametrize('call_name', CALL_NAMES)
    def test_a_bare_tuple_is_refused(self, call_name):
        sk = _sketch()
        with pytest.raises(TypeError, match='requires a SketchPoint'):
            _entity_calls(sk)[call_name]()

    @pytest.mark.parametrize('call_name', CALL_NAMES)
    def test_the_message_names_the_method_and_the_argument(self, call_name):
        sk = _sketch()
        method, argument = call_name.rstrip(')').split('(')
        with pytest.raises(TypeError) as excinfo:
            _entity_calls(sk)[call_name]()
        message = str(excinfo.value)
        assert f'{method}({argument}=...)' in message
        assert 'got tuple' in message

    def test_the_message_shows_the_way_out(self):
        sk = _sketch()
        with pytest.raises(TypeError) as excinfo:
            sk.circle((0 * inch, 0 * inch), 1 * inch, name='c')
        assert 'sk.point(' in str(excinfo.value)

    @pytest.mark.parametrize('bad', [
        pytest.param([0, 0], id='list'),
        pytest.param(None, id='none'),
        pytest.param(0.0, id='float'),
        pytest.param('origin', id='str-name'),
    ])
    def test_other_wrong_types_are_refused_too(self, bad):
        """Including the plausible near-miss: the point's *name*."""
        sk = _sketch()
        with pytest.raises(TypeError, match='requires a SketchPoint'):
            sk.circle(bad, 1 * inch, name='c')


class TestTheRealPathStillWorks:
    """A guard that refused a valid call would be worse than the defect."""

    def test_a_sketchpoint_centre_still_builds_and_hashes(self):
        part = _part()

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            origin = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(origin, 1 * inch, name='outer')
            return sk

        part.extrude(disc_sk, depth=0.25 * inch, name='Disc')

        assert part.has_named_face('Disc.lateral')
        assert part.geometry_hash.startswith('sha256:')

    def test_the_sketch_origin_is_accepted(self):
        """``sk.origin`` is the one point an author does not create."""
        sk = _sketch()
        assert sk.circle(sk.origin, 1 * inch, name='c') is not None


class TestTheDefectItself:
    """The exact sequence from the handoff note, now refused up front.

    Before the guard this reached ``geometry_hash`` and raised
    ``AttributeError: 'tuple' object has no attribute '_x_si'`` — after
    building a part with three correctly named faces. The point of this
    test is the *ordering*: the refusal must arrive at the sketch, not at
    the hash, because by the time the hash raises the author has a part,
    a drawing that may reference it, and no clue which line is wrong.
    """

    def test_it_fails_at_the_sketch_not_at_the_hash(self):
        part = _part()

        @part.sketch(part.XY_plane, name='disc_sk')
        def disc_sk(sk):
            sk.circle((0 * inch, 0 * inch), 1 * inch, name='outer')
            return sk

        # The decorator does not run the body, so nothing has failed yet —
        # which is the whole point: the refusal has to arrive the moment
        # the sketch is built, and before any feature is registered.
        assert part.n_features == 0

        with pytest.raises(TypeError, match='requires a SketchPoint'):
            part.extrude(disc_sk, depth=0.25 * inch, name='Disc')

        assert [f.identifier for f in part.all_named_faces()] == []
        assert [f.kind for f in part.features if f.kind != 'sketch'] == []

    def test_no_part_reaches_the_hasher_with_a_tuple_centre(self):
        """The AttributeError is now unreachable through the public API."""
        sk = _sketch()
        with pytest.raises(TypeError):
            sk.circle((0 * inch, 0 * inch), 1 * inch, name='c')
        assert sk._circles == {}


class TestTheTableIsComplete:
    """Every declared ``SketchPoint`` parameter is exercised above.

    Read off the signatures rather than listed by hand, so a new
    point-taking method on ``Sketch`` fails here — with the name of the
    parameter nobody guarded — instead of shipping unchecked and
    reproducing the defect somewhere new.
    """

    @staticmethod
    def _declared_point_parameters() -> set:
        import inspect

        found = set()
        for attr in dir(Sketch):
            if attr.startswith('_'):
                continue
            member = getattr(Sketch, attr)
            if not callable(member):
                continue
            try:
                signature = inspect.signature(member)
            except (TypeError, ValueError):
                continue
            for parameter in signature.parameters.values():
                if 'SketchPoint' in str(parameter.annotation):
                    found.add(f'sk.{attr}({parameter.name})')
        return found

    def test_no_point_parameter_is_left_untested(self):
        declared = self._declared_point_parameters()
        assert declared, 'read no signatures — the check would pass vacuously'
        assert declared - set(CALL_NAMES) == set()


class TestTheShippedFilesArePointFirst:
    """No shipped example passes a tuple — checked, not assumed.

    The examples sweep is the broad gate; this narrows it to the reason,
    so a file that reintroduced the pattern would name it here.
    """

    def test_every_example_builds_its_points_before_using_them(self):
        from pathlib import Path

        from kenforma.runner import KenformaRunner

        examples = sorted((Path(__file__).parent.parent / 'examples')
                          .glob('*.kenforma'))
        assert examples, 'no examples found — the check would pass vacuously'

        runner = KenformaRunner()
        offenders = [path.name for path in examples
                     if 'requires a SketchPoint'
                     in (runner.run(str(path)).exception or '')]
        assert offenders == []


# ── The sweep that would have caught the miss ────────────────────────────────

#: Which positional slots and keyword names of each method take a point.
_POINT_PARAMETERS = {
    'circle': {0: 'center'},
    'ellipse': {0: 'center'},
    'arc': {0: 'center'},
    'line': {0: 'start', 1: 'end'},
    'fixed_point': {0: 'point'},
    'midpoint': {0: 'point'},
    'on_curve': {0: 'point'},
    'pierce': {0: 'point'},
    'horizontally_symmetric': {0: 'a', 1: 'b'},
    'vertically_symmetric': {0: 'a', 1: 'b'},
    'equal_point_line_distance': {0: 'point_a', 2: 'point_b'},
    'conic': {0: 'start', 1: 'end', 2: 'apex'},
    'parabola': {0: 'focus', 1: 'vertex', 2: 'start', 3: 'end'},
}
# Per-method names only. A global set would treat every ``a=`` /
# ``b=`` keyword as a point slot.

#: This module passes tuples deliberately, to assert they are refused.
_DELIBERATE = {'test_sketch_point_arguments.py'}


def _tuple_point_arguments(source: str, label: str) -> list:
    """Every ``method(point_arg=<tuple or list literal>)`` in ``source``."""
    import ast

    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []                     # a doc fence that is not whole Python

    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if not isinstance(node.func, ast.Attribute):
            continue
        slots = _POINT_PARAMETERS.get(node.func.attr)
        if slots is None:
            continue
        for index, argument in slots.items():
            if index < len(node.args) and isinstance(
                    node.args[index], (ast.Tuple, ast.List)):
                found.append(f'{label}:{node.lineno}: '
                             f'{node.func.attr}({argument}=...) positional')
        for keyword in node.keywords:
            if keyword.arg in slots.values() and isinstance(
                    keyword.value, (ast.Tuple, ast.List)):
                found.append(f'{label}:{node.lineno}: '
                             f'{node.func.attr}({keyword.arg}=...) keyword')
    return found


class TestNothingInTheTreePassesATuple:
    """Read the tree, not just the tiers this sandbox can run.

    This exists because the first version of this PR missed two of them.
    ``tests/test_ui_feature_tree.py`` and
    ``tests/test_ui_sketch_overlay_widget.py`` both built their fixture
    part with ``sk.circle(center=(1 * inch, 0.5 * inch), ...)``, and both
    are ``display``-marked — so they skip wherever PyQt6 is absent, and a
    cloud-tier and OCC-tier run said nothing while 41 tests were about to
    error on the integrated tree. A sweep that runs everywhere beats a
    suite run that only covers the tiers you happen to have.

    Static on purpose: it reads source rather than importing, so it
    covers files this tier cannot execute — Qt tests, GPU tests, and
    fenced snippets in docs, which no test run reaches at all.
    """

    @staticmethod
    def _sweep():
        import re
        from pathlib import Path

        root = Path(__file__).parent.parent
        offenders = []
        for directory in ('tests', 'docs', 'examples', 'drawings', 'skills',
                          'spikes', 'tools', 'kenforma', 'scripts'):
            base = root / directory
            if not base.is_dir():
                continue
            for path in sorted(base.rglob('*')):
                if not path.is_file() or '__pycache__' in path.parts:
                    continue
                if path.name in _DELIBERATE:
                    continue
                label = str(path.relative_to(root))
                if path.suffix in ('.py', '.kenforma', '.kendraw'):
                    offenders += _tuple_point_arguments(
                        path.read_text(errors='ignore', encoding='utf-8'), label)
                elif path.suffix == '.md':
                    text = path.read_text(errors='ignore', encoding='utf-8')
                    for fence in re.finditer(
                            r'```(?:python|py)?\n(.*?)```', text, re.S):
                        offenders += _tuple_point_arguments(
                            fence.group(1), f'{label} (code fence)')
        return offenders

    def test_no_file_passes_a_bare_tuple_where_a_point_is_required(self):
        offenders = self._sweep()
        assert offenders == [], (
            'these pass a tuple where a SketchPoint is required, and will '
            'raise TypeError the moment the code runs:\n  '
            + '\n  '.join(offenders))

    def test_the_sweep_actually_reads_something(self):
        """Guard against a stale walk passing vacuously."""
        source = "sk.circle(center=(1 * inch, 0.5 * inch), radius=0.1 * inch)"
        assert _tuple_point_arguments(source, 'probe') == [
            'probe:1: circle(center=...) keyword']
        assert _tuple_point_arguments('sk.circle(o, 1 * inch)', 'probe') == []
