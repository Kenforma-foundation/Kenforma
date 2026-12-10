"""
tests/test_drawing_owning_face_contract.py
=========================================
Owning-face precedence and modifier-face propagation.

``owning_face`` walks ``from_``, ``circle``, ``applies_to``, then
``to_``. ``modifiers_for`` stamps that face on every ``ModifierSpec``.
``tests/test_drawing_commands.py`` already pins the 81-row emitter/key
catalog for one linear dimension. This module is the remaining matrix:
circle / applies_to / to_ fallback, all-resolve precedence, missing-owner
propagation, and the ``geom_ref`` / identifier protocol.

Calls the real ``owning_face`` and ``modifiers_for``. No new public API.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from kenforma.drawing.annotation.datum_symbol import DatumFeatureSymbol
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.annotation.radial import DiametralDimension
from kenforma.drawing.commands import ModifierSpec, modifiers_for, owning_face
from kenforma.drawing.document import Drawing
from kenforma.drawing.sheet import Sheet
from kenforma.drawing.view.orthographic import (
    OrthographicView,
    ViewCircle,
    ViewFace,
    ViewPoint,
)
from kenforma.geometry.face import FaceStatus, NamedFace


# Independent identities. A wrong branch cannot pass by matching a label.
FROM_FACE = object()
CIRCLE_FACE = object()
APPLIES_FACE = object()
TO_FACE = object()


def _view():
    return OrthographicView.__new__(OrthographicView)


def _point(face):
    return ViewPoint(view=_view(), geom_ref=face)


def _circle(face):
    return ViewCircle(view=_view(), geom_ref=face)


def _face(face):
    return ViewFace(view=_view(), geom_ref=face)


def _named(identifier):
    return NamedFace(
        identifier=identifier,
        status=FaceStatus.ACTIVE,
        created_by='Pad',
    )


def _assert_all_faces(specs, face):
    assert len(specs) == 81
    assert all(isinstance(spec, ModifierSpec) for spec in specs)
    assert all(spec.face is face for spec in specs)


class _GuardedDimension:
    """Protocol dimension whose unread attributes fail if consulted."""

    def __init__(self, **present):
        self._present = present

    @property
    def from_(self):
        return self._read('from_')

    @property
    def circle(self):
        return self._read('circle')

    @property
    def applies_to(self):
        return self._read('applies_to')

    @property
    def to_(self):
        return self._read('to_')

    def _read(self, name):
        if name not in self._present:
            raise AssertionError(f'{name} was consulted')
        return self._present[name]


def _precedence_cases():
    view = _view()
    all_dim = SimpleNamespace(
        from_=ViewPoint(view=view, geom_ref=FROM_FACE),
        circle=ViewCircle(view=view, geom_ref=CIRCLE_FACE),
        applies_to=ViewFace(view=view, geom_ref=APPLIES_FACE),
        to_=ViewPoint(view=view, geom_ref=TO_FACE),
    )
    missing_from = SimpleNamespace(
        circle=ViewCircle(view=view, geom_ref=CIRCLE_FACE),
        applies_to=ViewFace(view=view, geom_ref=APPLIES_FACE),
        to_=ViewPoint(view=view, geom_ref=TO_FACE),
    )
    unresolvable_from = SimpleNamespace(
        from_=ViewPoint(view=view, geom_ref=None),
        circle=ViewCircle(view=view, geom_ref=CIRCLE_FACE),
        applies_to=ViewFace(view=view, geom_ref=APPLIES_FACE),
        to_=ViewPoint(view=view, geom_ref=TO_FACE),
    )
    applies_dim = SimpleNamespace(
        from_=None,
        circle=None,
        applies_to=ViewFace(view=view, geom_ref=APPLIES_FACE),
        to_=ViewPoint(view=view, geom_ref=TO_FACE),
    )
    to_only = SimpleNamespace(
        from_=ViewPoint(view=view, geom_ref=None),
        circle=SimpleNamespace(geom_ref=None, identifier=''),
        applies_to=None,
        to_=ViewPoint(view=view, geom_ref=TO_FACE),
    )
    empty = SimpleNamespace(
        from_=None,
        circle=None,
        applies_to=None,
        to_=None,
    )
    return [
        pytest.param(
            all_dim, FROM_FACE, (CIRCLE_FACE, APPLIES_FACE, TO_FACE),
            id='all_resolve_from_wins',
        ),
        pytest.param(
            missing_from, CIRCLE_FACE, (FROM_FACE, APPLIES_FACE, TO_FACE),
            id='missing_from_circle_wins',
        ),
        pytest.param(
            unresolvable_from, CIRCLE_FACE, (FROM_FACE, APPLIES_FACE, TO_FACE),
            id='unresolvable_from_circle_wins',
        ),
        pytest.param(
            applies_dim, APPLIES_FACE, (FROM_FACE, CIRCLE_FACE, TO_FACE),
            id='from_and_circle_gone_applies_to_wins',
        ),
        pytest.param(
            to_only, TO_FACE, (FROM_FACE, CIRCLE_FACE, APPLIES_FACE),
            id='only_to_resolves',
        ),
        pytest.param(
            empty, None, (FROM_FACE, CIRCLE_FACE, APPLIES_FACE, TO_FACE),
            id='nothing_resolves',
        ),
        pytest.param(
            None, None, (FROM_FACE, CIRCLE_FACE, APPLIES_FACE, TO_FACE),
            id='dimension_is_none',
        ),
    ]


@pytest.mark.parametrize('dimension, expected, skipped', _precedence_cases())
def test_owning_face_precedence_matrix(dimension, expected, skipped):
    got = owning_face(dimension)
    assert got is expected
    for rival in skipped:
        assert got is not rival


def test_geom_ref_beats_wrapper_identifier():
    view = _view()
    geom = object()
    wrapper = ViewPoint(view=view, geom_ref=geom)
    object.__setattr__(wrapper, 'identifier', 'Pad.top')
    assert owning_face(SimpleNamespace(from_=wrapper)) is geom
    assert owning_face(SimpleNamespace(from_=wrapper)) is not wrapper

    falsy_geom = []
    falsy_wrapper = ViewPoint(view=view, geom_ref=falsy_geom)
    object.__setattr__(falsy_wrapper, 'identifier', 'Pad.side_0')
    # geom_ref is compared with ``is not None``, not truthiness: a falsy
    # geom_ref still wins over the wrapper's own identifier.
    assert owning_face(SimpleNamespace(from_=falsy_wrapper)) is falsy_geom
    assert owning_face(SimpleNamespace(from_=falsy_wrapper)) is not falsy_wrapper

    named = _named('Pad.top')
    assert owning_face(SimpleNamespace(from_=named)) is named

    direct = SimpleNamespace(identifier='Pad.bottom')
    assert owning_face(SimpleNamespace(from_=direct)) is direct

    assert owning_face(SimpleNamespace(from_=SimpleNamespace(identifier=''))) is None
    assert owning_face(SimpleNamespace(from_=SimpleNamespace(identifier=None))) is None
    assert owning_face(SimpleNamespace(from_=SimpleNamespace())) is None
    assert owning_face(SimpleNamespace(from_=object())) is None


def test_view_identifier_is_not_a_face():
    drawing = Drawing(sheet=Sheet.A(scale='1:1'))
    drawing.identifier = 'Pad.top'
    assert drawing.identifier == 'Pad.top'
    assert hasattr(drawing, 'views')
    assert owning_face(SimpleNamespace(from_=drawing)) is None
    assert owning_face(SimpleNamespace(from_=drawing)) is not drawing

    view_bearing = SimpleNamespace(identifier='Pad.bottom', views=drawing.views)
    assert owning_face(SimpleNamespace(from_=view_bearing)) is None
    assert owning_face(SimpleNamespace(from_=view_bearing)) is not view_bearing

    # A NamedFace carries an identifier and is itself the face. A document
    # with ``views`` is not, even when the identifier string matches.
    named = _named('Pad.top')
    assert owning_face(SimpleNamespace(from_=named)) is named
    assert owning_face(SimpleNamespace(from_=named)) is not drawing


def test_higher_priority_short_circuits():
    from_wins = _GuardedDimension(from_=_point(FROM_FACE))
    assert owning_face(from_wins) is FROM_FACE
    _assert_all_faces(modifiers_for(from_wins), FROM_FACE)

    circle_wins = _GuardedDimension(
        from_=None,
        circle=_circle(CIRCLE_FACE),
    )
    assert owning_face(circle_wins) is CIRCLE_FACE
    _assert_all_faces(modifiers_for(circle_wins), CIRCLE_FACE)

    applies_wins = _GuardedDimension(
        from_=None,
        circle=None,
        applies_to=_face(APPLIES_FACE),
    )
    assert owning_face(applies_wins) is APPLIES_FACE
    _assert_all_faces(modifiers_for(applies_wins), APPLIES_FACE)

    to_wins = _GuardedDimension(
        from_=None,
        circle=None,
        applies_to=None,
        to_=_point(TO_FACE),
    )
    assert owning_face(to_wins) is TO_FACE
    _assert_all_faces(modifiers_for(to_wins), TO_FACE)


def test_resolver_does_not_mutate_references():
    from_face = {'role': 'from', 'tags': ['a']}
    circle_face = ['circle-face']
    applies_face = {'role': 'applies', 'tags': ['b']}
    to_face = ['to-face']
    from_wrap = SimpleNamespace(geom_ref=from_face, extra=['from-extra'])
    circle_wrap = SimpleNamespace(geom_ref=circle_face, extra=['circle-extra'])
    applies_wrap = SimpleNamespace(geom_ref=applies_face, extra=['applies-extra'])
    to_wrap = SimpleNamespace(geom_ref=to_face, extra=['to-extra'])
    dimension = SimpleNamespace(
        from_=from_wrap,
        circle=circle_wrap,
        applies_to=applies_wrap,
        to_=to_wrap,
        notes=[{'keep': True}],
    )

    before = {
        'from_face': copy.deepcopy(from_face),
        'circle_face': copy.deepcopy(circle_face),
        'applies_face': copy.deepcopy(applies_face),
        'to_face': copy.deepcopy(to_face),
        'from_extra': copy.deepcopy(from_wrap.extra),
        'circle_extra': copy.deepcopy(circle_wrap.extra),
        'applies_extra': copy.deepcopy(applies_wrap.extra),
        'to_extra': copy.deepcopy(to_wrap.extra),
        'notes': copy.deepcopy(dimension.notes),
        'keys': tuple(vars(dimension)),
    }

    assert owning_face(dimension) is from_face
    specs = modifiers_for(dimension)
    _assert_all_faces(specs, from_face)

    assert from_face == before['from_face']
    assert circle_face == before['circle_face']
    assert applies_face == before['applies_face']
    assert to_face == before['to_face']
    assert from_wrap.extra == before['from_extra']
    assert circle_wrap.extra == before['circle_extra']
    assert applies_wrap.extra == before['applies_extra']
    assert to_wrap.extra == before['to_extra']
    assert dimension.notes == before['notes']
    assert tuple(vars(dimension)) == before['keys']
    assert dimension.from_ is from_wrap
    assert dimension.circle is circle_wrap
    assert dimension.applies_to is applies_wrap
    assert dimension.to_ is to_wrap
    assert from_wrap.geom_ref is from_face
    assert circle_wrap.geom_ref is circle_face
    assert applies_wrap.geom_ref is applies_face
    assert to_wrap.geom_ref is to_face


def _circular_callout(view, faces):
    annotation = DiametralDimension(
        circle=ViewCircle(view=view, geom_ref=faces['circle']),
        pos=(0.0, 0.0),
    )
    annotation.applies_to = ViewFace(view=view, geom_ref=faces['applies'])
    annotation.to_ = ViewPoint(view=view, geom_ref=faces['to'])
    return annotation, faces['circle'], (faces['applies'], faces['to'])


def _leader(view, faces):
    annotation = DatumFeatureSymbol(
        datum='A',
        applies_to=ViewFace(view=view, geom_ref=faces['applies']),
        pos=(12.0, 8.0),
    )
    annotation.to_ = ViewPoint(view=view, geom_ref=faces['to'])
    return annotation, faces['applies'], (faces['circle'], faces['to'])


def _linear_to_fallback(view, faces):
    annotation = LinearDimension(
        from_=ViewPoint(view=view, geom_ref=None),
        to_=ViewPoint(view=view, geom_ref=faces['to']),
        pos=(0.0, 0.0),
    )
    return annotation, faces['to'], (faces['from'], faces['circle'], faces['applies'])


@pytest.mark.parametrize(
    'factory',
    [_circular_callout, _leader, _linear_to_fallback],
    ids=['circular_callout', 'leader', 'linear_to'],
)
def test_modifier_faces_for_real_annotation_fallbacks(factory):
    view = _view()
    faces = {
        'from': object(),
        'circle': object(),
        'applies': object(),
        'to': object(),
    }
    annotation, expected, skipped = factory(view, faces)
    assert owning_face(annotation) is expected
    for rival in skipped:
        assert owning_face(annotation) is not rival
        assert expected is not rival
    specs = modifiers_for(annotation)
    _assert_all_faces(specs, expected)
    for spec in specs:
        for rival in skipped:
            assert spec.face is not rival


def test_missing_owner_propagates_none_without_catalog_change():
    view = _view()
    face = object()
    other = object()
    resolved = LinearDimension(
        from_=ViewPoint(view=view, geom_ref=face),
        to_=ViewPoint(view=view, geom_ref=other),
        pos=(0.0, 0.0),
    )
    unowned = LinearDimension(
        from_=ViewPoint(view=view, geom_ref=None),
        to_=ViewPoint(view=view, geom_ref=None),
        pos=(0.0, 0.0),
    )
    resolved_specs = modifiers_for(resolved)
    unowned_specs = modifiers_for(unowned)
    none_specs = modifiers_for(None)

    assert owning_face(resolved) is face
    assert owning_face(unowned) is None
    assert owning_face(None) is None
    _assert_all_faces(resolved_specs, face)
    _assert_all_faces(unowned_specs, None)
    _assert_all_faces(none_specs, None)

    catalog = tuple(
        (spec.emitter, spec.key, spec.label, spec.category)
        for spec in resolved_specs
    )
    assert tuple(
        (spec.emitter, spec.key, spec.label, spec.category)
        for spec in unowned_specs
    ) == catalog
    assert tuple(
        (spec.emitter, spec.key, spec.label, spec.category)
        for spec in none_specs
    ) == catalog
    assert all(spec.face is face for spec in resolved_specs)
    assert all(spec.face is None for spec in unowned_specs)
    assert all(spec.face is None for spec in none_specs)
