"""
tests/test_part_fillet_validation_contract.py
============================================
Authoring-time rounding validation: exact diagnostics and no-write.

``Part.fillet_full_round``, ``Part.fillet_faces``, and
``Part.chamfer_vertex`` are already shipped. Existing
``test_part_fillet_chamfer_vertex.py`` pins first/second zero-or-negative
distance via the production message constant, and unknown full-round
faces as a bare ``KeyError``. This module is the remaining static gap:

* d1/d2/d3 over zero, negative, NaN, and +inf Quantities, with an
  independent literal sentence (not the production constant)
* malformed vertex identifiers, unsupported vertex types, coordinate
  index/type, and wrong-dimensionality coordinates (with cause chaining)
* face-fillet nonpositive/nonfinite radius text, full-round wrong face
  type, and that every authoring refusal leaves the tree, history, and
  auto-name counters unchanged

No OCC. Topology and B-rep live in
``test_part_fillet_chamfer_vertex_occ.py``. Evaluator geometry failures
are not authoring-time transactions and are not claimed here.
"""

from __future__ import annotations

import pint
import pytest

from kenforma.geometry.vertex import NamedVertex
from kenforma.part import Material, Part
from kenforma.part.feature_names import next_auto_name
from kenforma.units import UnitSystem, degree, inch, mm


# Independent oracles — not imported from kenforma.part._fillet_parity.
CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE = (
    'Part.chamfer_vertex: distances must be positive.'
)
CHAMFER_VERTEX_WRONG_DIMENSIONALITY = (
    'Part.chamfer_vertex(v=...) a coordinate triple requires length '
    'Quantities, got a Quantity with the wrong dimensionality.'
)
_FACE_FILLET_RADIUS_PREFIX = 'Part.fillet_faces(r=...) must be positive, got '


def _boxed():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='parity',
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 40 * mm),
            (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(box_sk, depth=40 * mm, name='Box')
    return part


@pytest.fixture
def boxed():
    return _boxed()


def _authoring_snapshot(part):
    """Feature identity, lookup, undo/redo, and auto-name bookkeeping."""
    features = tuple(part.features)
    names = tuple(node.name for node in features)
    return {
        'n': part.n_features,
        'list_id': id(part._features),
        'ids': tuple(id(node) for node in features),
        'order': tuple((node.name, node.kind) for node in features),
        'lookup': {name: part.get_feature(name) for name in names},
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_ids': tuple(id(snap) for snap in part._undo_stack),
        'redo_ids': tuple(id(snap) for snap in part._redo_stack),
        'counters': dict(part._counters),
        'next_vertex': next_auto_name(part, 'VertexChamfer'),
        'next_face': next_auto_name(part, 'FaceFillet'),
        'next_full': next_auto_name(part, 'FullRound'),
    }


def _assert_no_write(part, before):
    after = _authoring_snapshot(part)
    assert after['n'] == before['n']
    assert after['list_id'] == before['list_id']
    assert after['ids'] == before['ids']
    assert after['order'] == before['order']
    assert after['lookup'] == before['lookup']
    for name, node in before['lookup'].items():
        assert part.get_feature(name) is node
    assert after['undo'] == before['undo']
    assert after['redo'] == before['redo']
    assert after['can_undo'] == before['can_undo']
    assert after['can_redo'] == before['can_redo']
    assert after['undo_ids'] == before['undo_ids']
    assert after['redo_ids'] == before['redo_ids']
    assert after['counters'] == before['counters']
    assert after['next_vertex'] == before['next_vertex']
    assert after['next_face'] == before['next_face']
    assert after['next_full'] == before['next_full']


def _assert_unnamed_matches_control(part, operate):
    """A later unnamed success must not see a consumed auto-name."""
    control = _boxed()
    got = operate(part)
    expected = operate(control)
    assert got.name == expected.name


def _refuse(part, call, exc_type, message):
    before = _authoring_snapshot(part)
    with pytest.raises(exc_type) as caught:
        call()
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    _assert_no_write(part, before)
    return caught


def _distances_with(position, bad):
    d1, d2, d3 = 2 * mm, 3 * mm, 4 * mm
    if position == 'd1':
        d1 = bad
    elif position == 'd2':
        d2 = bad
    else:
        d3 = bad
    return d1, d2, d3


def _malformed_vertex_message(identifier):
    return (
        f'Not a vertex identifier: {identifier!r}. Expected '
        f"'<face>.vertex_<N>', e.g. 'Box.top.vertex_0'."
    )


def _unsupported_vertex_message(vertex):
    return (
        'Part.chamfer_vertex requires a vertex identifier, a '
        'NamedVertex, or a 3-tuple of length Quantities, got '
        f'{type(vertex).__name__}.'
    )


def _bare_coordinate_message(value, index):
    return (
        'Part.chamfer_vertex(v=...) a coordinate triple requires length '
        f'Quantities, got {type(value).__name__} at index {index}.'
    )


def _full_round_type_message(value):
    return (
        'Part.fillet_full_round requires a NamedFace or an identifier '
        f'string, got {type(value).__name__}.'
    )


def _face_fillet_radius_message(r):
    """Authored prefix plus this process's Pint rendering of ``r``.

    ``Part.fillet_faces`` interpolates the Quantity with ``{r}``. The
    prefix is Kenforma-authored. The tail is Pint's registry ``~P``
    formatter (inspected on this checkout: ``0 mm``, ``-1 mm``,
    ``nan mm``, ``inf mm`` for the integer/nonfinite millimetre
    fixtures). Composing the sentence keeps the prefix an independent
    oracle without guessing a Pint version string.
    """
    return f'{_FACE_FILLET_RADIUS_PREFIX}{r}.'


def _valid_chamfer_vertex(part):
    return part.chamfer_vertex('Box.top.vertex_0', 2 * mm, 3 * mm, 4 * mm)


def _valid_fillet_faces(part):
    return part.fillet_faces(['Box.top'], ['Box.side_0'], 3 * mm)


def _valid_full_round(part):
    return part.fillet_full_round('Box.side_0', 'Box.top', 'Box.side_2')


class TestChamferVertexNonpositiveNonfiniteDistances:
    """Every d1/d2/d3 slot refuses zero, negative, NaN, and +inf."""

    @pytest.mark.parametrize('position', ['d1', 'd2', 'd3'])
    @pytest.mark.parametrize(
        'bad',
        [
            pytest.param(0 * mm, id='zero'),
            pytest.param(-1 * mm, id='negative'),
            pytest.param(float('nan') * mm, id='nan'),
            pytest.param(float('inf') * mm, id='pos-inf'),
        ],
    )
    def test_refuses_with_exact_sentence_and_does_not_write(
            self, boxed, position, bad):
        d1, d2, d3 = _distances_with(position, bad)
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex('Box.top.vertex_0', d1, d2, d3),
            ValueError,
            CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE,
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)


class TestChamferVertexSelectorDiagnostics:
    @pytest.mark.parametrize(
        'identifier',
        [
            'Box.top',
            'not_a_vertex',
            'Box.top.vertex_',
            'Box.top.vertex_x',
            'Box.top.edge_0',
            'Box.top.vertex_-1',
            '',
            'vertex_0',
        ],
    )
    def test_malformed_string_identifier(self, boxed, identifier):
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(identifier, 2 * mm, 3 * mm, 4 * mm),
            ValueError,
            _malformed_vertex_message(identifier),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    @pytest.mark.parametrize('identifier', ['Box.top', 'nope', ''])
    def test_malformed_named_vertex_identifier(self, boxed, identifier):
        vertex = NamedVertex(identifier=identifier)
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            ValueError,
            _malformed_vertex_message(identifier),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_unsupported_int(self, boxed):
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(1, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _unsupported_vertex_message(1),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_unsupported_none(self, boxed):
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(None, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _unsupported_vertex_message(None),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_unsupported_named_face(self, boxed):
        face = boxed.named_face('Box.top')
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(face, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _unsupported_vertex_message(face),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_unsupported_two_tuple(self, boxed):
        vertex = (1 * mm, 2 * mm)
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _unsupported_vertex_message(vertex),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_unsupported_four_tuple(self, boxed):
        vertex = (1 * mm, 2 * mm, 3 * mm, 4 * mm)
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _unsupported_vertex_message(vertex),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)


class TestChamferVertexCoordinateTriple:
    @pytest.mark.parametrize('index', [0, 1, 2])
    @pytest.mark.parametrize(
        'bare',
        [pytest.param(1, id='int'), pytest.param(2.0, id='float')],
    )
    def test_bare_number_names_the_index_and_type(self, boxed, index, bare):
        coords = [0 * mm, 0 * mm, 0 * mm]
        coords[index] = bare
        vertex = tuple(coords)
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _bare_coordinate_message(bare, index),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    def test_bare_number_in_a_list_still_names_the_index(self, boxed):
        vertex = [0 * mm, 1, 0 * mm]
        _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            _bare_coordinate_message(1, 1),
        )
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)

    @pytest.mark.parametrize('index', [0, 1, 2])
    def test_wrong_dimensionality_wraps_conversion_error(self, boxed, index):
        coords = [0 * mm, 0 * mm, 0 * mm]
        coords[index] = 30 * degree
        vertex = tuple(coords)
        caught = _refuse(
            boxed,
            lambda: boxed.chamfer_vertex(vertex, 2 * mm, 3 * mm, 4 * mm),
            TypeError,
            CHAMFER_VERTEX_WRONG_DIMENSIONALITY,
        )
        assert isinstance(caught.value.__cause__, pint.DimensionalityError)
        assert caught.value.__cause__ is not caught.value
        _assert_unnamed_matches_control(boxed, _valid_chamfer_vertex)


class TestFilletFacesNonpositiveNonfiniteRadius:
    def test_pint_pretty_format_of_explicit_radius_fixtures(self):
        """Boundary of the composed radius diagnostic, not the prefix.

        Inspected on origin/main de0d0438 with this env's Pint (0.26.2,
        registry ``~P``). If a future Pint changes these strings, this
        fixture fails first; the prefix oracle stays independent.
        """
        assert str(0 * mm) == '0 mm'
        assert str(-1 * mm) == '-1 mm'
        assert str(float('nan') * mm) == 'nan mm'
        assert str(float('inf') * mm) == 'inf mm'

    @pytest.mark.parametrize(
        'bad',
        [
            pytest.param(0 * mm, id='zero'),
            pytest.param(-1 * mm, id='negative'),
            pytest.param(float('nan') * mm, id='nan'),
            pytest.param(float('inf') * mm, id='pos-inf'),
        ],
    )
    def test_refuses_with_authored_prefix_and_does_not_write(self, boxed, bad):
        _refuse(
            boxed,
            lambda: boxed.fillet_faces(['Box.top'], ['Box.side_0'], bad),
            ValueError,
            _face_fillet_radius_message(bad),
        )
        _assert_unnamed_matches_control(boxed, _valid_fillet_faces)


class TestFilletFullRoundWrongFaceType:
    @pytest.mark.parametrize('position', ['f1', 'center', 'f2'])
    @pytest.mark.parametrize(
        'bad',
        [
            pytest.param(None, id='none'),
            pytest.param(1, id='int'),
            pytest.param(1.5, id='float'),
        ],
    )
    def test_refuses_with_exact_sentence_and_does_not_write(
            self, boxed, position, bad):
        f1, center, f2 = 'Box.side_0', 'Box.top', 'Box.side_2'
        if position == 'f1':
            f1 = bad
        elif position == 'center':
            center = bad
        else:
            f2 = bad
        caught = _refuse(
            boxed,
            lambda: boxed.fillet_full_round(f1, center, f2),
            TypeError,
            _full_round_type_message(bad),
        )
        assert isinstance(caught.value.__cause__, TypeError)
        assert caught.value.__cause__ is not caught.value
        assert str(caught.value.__cause__) == (
            'expected a NamedFace, NamedEdge, or identifier string, '
            f'got {type(bad).__name__}'
        )
        _assert_unnamed_matches_control(boxed, _valid_full_round)


class TestAuthoringRefusalLeavesHistory:
    def test_undo_still_rolls_the_pre_refusal_extrude(self, boxed):
        before = _authoring_snapshot(boxed)
        with pytest.raises(ValueError) as caught:
            boxed.chamfer_vertex(
                'Box.top.vertex_0', 2 * mm, 3 * mm, 0 * mm)
        assert str(caught.value) == CHAMFER_VERTEX_DISTANCES_MUST_BE_POSITIVE
        _assert_no_write(boxed, before)
        assert boxed.undo() is True
        assert boxed.get_feature('Box') is None
        assert boxed.redo() is True
        restored = boxed.get_feature('Box')
        assert restored is not None
        assert restored.kind == 'extrude'
        assert restored.name == 'Box'


class TestPositiveCrossUnitAndSupportedSelectors:
    """Finite authoring paths that do not need OCC."""

    def test_chamfer_distances_convert_to_si(self, boxed):
        node = boxed.chamfer_vertex(
            'Box.top.vertex_0',
            1 * inch,
            2 * mm,
            0.1 * inch,
            name='Corner',
        )
        assert node.kind == 'chamfer'
        assert node.params['chamfer_kind'] == 'vertex'
        assert node.params['distance_si'] == pytest.approx(0.0254)
        assert node.params['distance2_si'] == pytest.approx(0.002)
        assert node.params['distance3_si'] == pytest.approx(0.00254)
        assert boxed.get_feature('Corner') is node

    def test_string_vertex_identifier(self, boxed):
        node = boxed.chamfer_vertex(
            'Box.top.vertex_0', 3 * mm, 4 * mm, 5 * mm, name='FromString')
        assert node.params['vertex'] == 'Box.top.vertex_0'
        assert node.params['selector'] == 'Box.top.vertex_0'

    def test_named_vertex_handle(self, boxed):
        vertex = NamedVertex(identifier='Box.top.vertex_0')
        node = boxed.chamfer_vertex(
            vertex, 3 * mm, 4 * mm, 5 * mm, name='FromNamed')
        assert node.params['vertex'] == 'Box.top.vertex_0'
        assert node.params['selector'] == 'Box.top.vertex_0'

    def test_finite_coordinate_tuple(self, boxed):
        node = boxed.chamfer_vertex(
            (1 * inch, 2 * mm, 10 * mm),
            3 * mm,
            4 * mm,
            5 * mm,
            name='FromTuple',
        )
        assert node.params['vertex_point_si'] == pytest.approx(
            (0.0254, 0.002, 0.010))
        assert node.params['selector'] == 'vertex'
        assert 'vertex' not in node.params

    def test_finite_coordinate_list(self, boxed):
        node = boxed.chamfer_vertex(
            [1 * inch, 2 * mm, 10 * mm],
            3 * mm,
            4 * mm,
            5 * mm,
            name='FromList',
        )
        assert node.params['vertex_point_si'] == pytest.approx(
            (0.0254, 0.002, 0.010))
        assert node.params['selector'] == 'vertex'

    def test_face_fillet_radius_converts_to_si(self, boxed):
        node = boxed.fillet_faces(
            ['Box.top'], ['Box.side_0'], 1 * inch, name='InchBlend')
        assert node.kind == 'fillet'
        assert node.params['fillet_kind'] == 'faces'
        assert node.params['radius_si'] == pytest.approx(0.0254)
        assert boxed.get_feature('InchBlend') is node

    def test_full_round_accepts_named_faces(self, boxed):
        node = boxed.fillet_full_round(
            boxed.named_face('Box.side_0'),
            boxed.named_face('Box.top'),
            boxed.named_face('Box.side_2'),
            name='FromFaces',
        )
        assert node.kind == 'fillet'
        assert node.params['fillet_kind'] == 'full_round'
        assert node.params['f1'] == 'Box.side_0'
        assert node.params['center'] == 'Box.top'
        assert node.params['f2'] == 'Box.side_2'
        assert boxed.get_feature('FromFaces') is node

    def test_unnamed_defaults_match_a_fresh_control(self, boxed):
        control = _boxed()
        assert _valid_chamfer_vertex(boxed).name == (
            _valid_chamfer_vertex(control).name)
        boxed2, control2 = _boxed(), _boxed()
        assert _valid_fillet_faces(boxed2).name == (
            _valid_fillet_faces(control2).name)
        boxed3, control3 = _boxed(), _boxed()
        assert _valid_full_round(boxed3).name == (
            _valid_full_round(control3).name)
        assert _valid_chamfer_vertex(_boxed()).name == 'VertexChamfer1'
        assert _valid_fillet_faces(_boxed()).name == 'FaceFillet1'
        assert _valid_full_round(_boxed()).name == 'FullRound1'
