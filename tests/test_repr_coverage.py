"""
tests/test_repr_coverage.py
===========================
Every public kernel object must survive ``repr()`` and ``str()``.

Not to be confused with ``tests/test_repr.py`` (kernel seat), which pins
the ``UnitSystem`` field normalisation that fixed the bug below and walks
the sketch entities. This file is the breadth sweep over everything else.

Why this file exists
--------------------
The planner found that ``repr()`` *raised* on ``SketchPoint`` and
``UnitSystem`` and that 2,400 tests had not noticed. Nothing had — the
suite asserts on values, never on how an object prints, so a broken
``__repr__`` is invisible until someone debugs, logs, or drops into a
REPL, which is exactly when they can least afford a second failure on top
of the one they were chasing.

The root cause, reproduced below: both ``__repr__`` implementations
format the ambient length unit with ``f"{unit:~}"``, pint's short-form
spec. That works on a ``pint.Unit`` and raises ``ValueError: Unknown
format code '~' for object of type 'str'`` on a plain string — and the
string form is not exotic, it is the shipped one. Every ``.kenforma`` in
``examples/``, the README, and DESIGN.md all declare
``UnitSystem('inch', 'degree')``. The form that works,
``UnitSystem(length=inch, angle=degree)``, is the one the tests happened
to use, which is why the bug survived.

So both construction forms are built here, and every object is checked
under each.

Coverage, not assertion strength, is the point: this file does not care
what an object prints, only that asking does not blow up and does not
come back empty. That keeps it cheap to keep passing when someone
improves a repr, while still catching a repr that dies.

The xfails are gone, and that is the point
------------------------------------------
Four parameters used to carry ``xfail(strict=True)`` — ``repr`` and
``str`` on ``SketchPoint`` and ``UnitSystem`` under the string form,
which was the whole of the known bug. The kernel seat fixed it in PR #22
by normalising every ``UnitSystem`` field to a ``pint.Unit`` in
``__post_init__``, so both spellings converge on the same object.

``strict`` did its job: the merge turned all four into XPASS failures
rather than letting them sit green and forgotten, and removing them was
forced rather than remembered. An xfail with an owner and a deadline,
not a quarantine — which is the only basis on which anything in this
repo may use one.

This file stays the breadth sweep: every public object, both
construction forms, so the next repr that dies is caught by coverage
rather than by someone hitting it in a debugger.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.units import UnitSystem, inch, degree
from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.part import Part, Material, FeatureStatus


REPO_ROOT    = Path(__file__).parent.parent
EXAMPLES_DIR = REPO_ROOT / 'examples'


# ── The two ways a UnitSystem gets built ──────────────────────────────────────

#: What the tests have always used: pint.Unit objects by keyword.
UNITS_OBJECTS = 'unit-objects'

#: What every shipped .kenforma, the README and DESIGN.md use: positional
#: strings. This is the form the bug lives in.
UNITS_STRINGS = 'strings'

UNIT_FORMS = {
    UNITS_OBJECTS: lambda: UnitSystem(length=inch, angle=degree),
    UNITS_STRINGS: lambda: UnitSystem('inch', 'degree'),
}


#: The kernel objects built from scratch, per unit form. Declared as a
#: constant rather than derived from the builder so that a builder that
#: quietly stops producing one is a failure (test_builder_covers_every_kind)
#: instead of silently reduced coverage.
KERNEL_KINDS = [
    'UnitSystem',
    'Material',
    'Part',
    'ReferencePlane',
    'Sketch',
    'SketchPlane',
    'SketchPoint',
    'SketchLine',
    'SketchArc',
    'SketchCircle',
    'SketchConstruction',
    'SketchCurve',
    'FeatureNode(sketch)',
    'FeatureNode(extrude)',
    'FeatureNode(cut_extrude)',
    'FeatureNode(pattern_linear)',
    'FeatureStatus',
    'NamedFace',
]

#: Assembly-side objects, built by running a shipped assembly example.
ASSEMBLY_KINDS = [
    'Assembly',
    'PartInstance',
    'MateConstraint',
    'MateType',
    'FaceRef',
    'AxisRef',
]

# ── Builders ──────────────────────────────────────────────────────────────────

def _build_kernel_objects(units) -> dict:
    """One of every public kernel object, from a small part."""
    reg  = ColorRegistry()
    part = Part(name='repr_probe', units=units,
                material=Material.aluminum(), registry=reg)

    # A standalone sketch carries the entity kinds a part sketch does not
    # happen to use (arc, circle, construction, curve).
    sk = Sketch(plane=SketchPlane.XY, units=units, registry=reg)
    A  = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B  = sk.point(2.0 * inch, 0.0 * inch, name='B')
    L  = sk.line(A, B, name='L1')
    arc = sk.arc(center=A, radius=0.5 * inch,
                 start_angle=0.0 * degree, sweep_angle=90.0 * degree, name='AR1')
    circ = sk.circle(center=B, radius=0.25 * inch, name='CI1')
    cons = sk.construction(L, name='CL1')
    curve = sk.curve_points(
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]) * inch,
        closed=True, name='CV1',
    )

    # A real feature tree, so the FeatureNode kinds and the named faces
    # they propagate are the ones a .kenforma actually produces.
    @part.sketch(part.XY_plane)
    def profile(s):
        p0 = s.point(0.0 * inch, 0.0 * inch)
        p1 = s.point(2.0 * inch, 0.0 * inch)
        p2 = s.point(2.0 * inch, 1.0 * inch)
        p3 = s.point(0.0 * inch, 1.0 * inch)
        e0 = s.line(p0, p1)
        e1 = s.line(p1, p2)
        s.line(p2, p3)
        s.line(p3, p0)
        s.constrain(s.coincident(p0, s.origin), s.horizontal(e0), s.vertical(e1))
        return s

    part.extrude(profile, depth=0.25 * inch, name='Boss1')

    @part.sketch(part.offset_plane(part.XY_plane, offset=0.25 * inch))
    def hole(s):
        c = s.point(0.5 * inch, 0.5 * inch)
        s.circle(c, radius=0.1 * inch, name='H1')
        s.constrain(s.fixed_point(c))
        return s

    cut = part.cut_extrude(hole, depth=0.25 * inch, name='Cut1')
    part.pattern_linear(cut, direction='+X', spacing=0.6 * inch,
                        count=2, name='Pat1')

    by_kind = {f.kind: f for f in part.features}
    named   = part.named_faces()
    assert named, 'the probe part produced no named faces'

    return {
        'UnitSystem':                     units,
        'Material':                       part.material,
        'Part':                           part,
        'ReferencePlane':                 part.XY_plane,
        'Sketch':                         sk,
        'SketchPlane':                    SketchPlane.XY,
        'SketchPoint':                    A,
        'SketchLine':                     L,
        'SketchArc':                      arc,
        'SketchCircle':                   circ,
        'SketchConstruction':             cons,
        'SketchCurve':                    curve,
        'FeatureNode(sketch)':            by_kind['sketch'],
        'FeatureNode(extrude)':           by_kind['extrude'],
        'FeatureNode(cut_extrude)':       by_kind['cut_extrude'],
        'FeatureNode(pattern_linear)':    by_kind['pattern_linear'],
        'FeatureStatus':                  FeatureStatus.PENDING,
        'NamedFace':                      named[0],
    }


def _build_assembly_objects() -> dict:
    """Assembly-side objects, from a shipped multi-part example.

    Assembly.insert() loads .kenforma files from disk, so unlike the
    kernel objects these cannot be built in the abstract.
    """
    source = EXAMPLES_DIR / 'bolt_stack.kenforma'
    if not source.exists():
        pytest.skip(f'{source} not shipped')

    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run(str(source))
    assert result.success, result.summary()

    asm      = result.assembly
    instance = asm.instances[0]
    mate     = asm.mates[0]

    return {
        'Assembly':       asm,
        'PartInstance':   instance,
        'MateConstraint': mate,
        'MateType':       mate.kind,
        'FaceRef':        instance.face('+Z'),
        'AxisRef':        instance.axis('X'),
    }


@pytest.fixture(scope='module')
def kernel_objects():
    """{unit form: {kind: object}} — built once for the module."""
    return {form: _build_kernel_objects(make())
            for form, make in UNIT_FORMS.items()}


@pytest.fixture(scope='module')
def assembly_objects():
    return _build_assembly_objects()


# ── Parameter construction ────────────────────────────────────────────────────

def _kernel_params():
    """(form, kind) for every combination. All of them must pass.

    This carried xfail marks for the two objects PR #22 fixed; there is
    no known-broken list any more, and a new one would need the same
    justification the old one had — a named owner and a fix in flight.
    """
    return [
        pytest.param(form, kind, id=f'{form}-{kind}')
        for form in UNIT_FORMS
        for kind in KERNEL_KINDS
    ]


def _check(obj, fn, label):
    """`fn(obj)` must not raise and must return a non-empty string."""
    out = fn(obj)
    assert isinstance(out, str), f'{label}: {fn.__name__}() returned {type(out).__name__}'
    assert out.strip(), f'{label}: {fn.__name__}() returned an empty string'


# ── The tests ─────────────────────────────────────────────────────────────────

class TestKernelObjectReprs:

    @pytest.mark.parametrize('form,kind', _kernel_params())
    def test_repr(self, kernel_objects, form, kind):
        _check(kernel_objects[form][kind], repr, f'{form}/{kind}')

    @pytest.mark.parametrize('form,kind', _kernel_params())
    def test_str(self, kernel_objects, form, kind):
        _check(kernel_objects[form][kind], str, f'{form}/{kind}')


class TestAssemblyObjectReprs:

    @pytest.mark.parametrize('kind', ASSEMBLY_KINDS)
    def test_repr(self, assembly_objects, kind):
        _check(assembly_objects[kind], repr, kind)

    @pytest.mark.parametrize('kind', ASSEMBLY_KINDS)
    def test_str(self, assembly_objects, kind):
        _check(assembly_objects[kind], str, kind)


# ── Guards on the harness itself ──────────────────────────────────────────────

class TestCoverageIsWhatItClaims:
    """A builder that stops producing an object must fail, not shrink."""

    @pytest.mark.parametrize('form', list(UNIT_FORMS))
    def test_builder_covers_every_kind(self, kernel_objects, form):
        assert set(kernel_objects[form]) == set(KERNEL_KINDS)

    def test_assembly_builder_covers_every_kind(self, assembly_objects):
        assert set(assembly_objects) == set(ASSEMBLY_KINDS)

    def test_both_unit_forms_are_exercised(self, kernel_objects):
        assert set(kernel_objects) == {UNITS_OBJECTS, UNITS_STRINGS}

    def test_the_string_form_is_the_one_examples_use(self):
        """Why both unit forms are worth the doubled parameter list.

        Every shipped .kenforma declares its units positionally with
        strings. That is what made the old repr bug a real-world one
        rather than a curiosity — the form the tests used worked, the
        form the product used did not. If the examples ever stop using
        strings, the second form here stops earning its keep and this
        test says so.
        """
        if not EXAMPLES_DIR.is_dir():
            pytest.skip(f'examples dir not found: {EXAMPLES_DIR}')
        sources = sorted(EXAMPLES_DIR.glob('*.kenforma'))
        assert sources, 'no .kenforma examples shipped'
        with_strings = [
            s for s in sources
            if "UnitSystem('" in s.read_text(encoding='utf-8') or 'UnitSystem("' in s.read_text(encoding='utf-8')
        ]
        assert with_strings, (
            'no shipped example declares UnitSystem with string units any '
            'more — re-check whether exercising both construction forms '
            'still reflects how the product is actually written'
        )
