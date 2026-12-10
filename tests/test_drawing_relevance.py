"""
tests/test_drawing_relevance.py
================================
The drawing-relevant geometry filter — ``kenforma/drawing/relevance.py``,
phase D6 items 1 and 2.

What the filter is for
----------------------
Before it, the only safe rule was "any geometry-hash mismatch is
drawing-relevant". That is true and useless: every drawing of a part
mismatches on every change to it, so nothing is ever filtered and every
sheet in the tree reads as stale at once. The filter narrows the
question from *did anything change* to *did anything this sheet points
at change*.

Which makes the two tests that matter a pair, and neither means anything
alone:

* a change to a **referenced** face must move the hash — a filter that
  misses its own subject is worse than none, because it is trusted;
* a change to an **unreferenced** face must not — that is the entire
  value proposition, and a filter that fails it is the conservative
  fallback wearing a hash.

Why the walk is tested so hard
------------------------------
The walk reads dataclass fields and follows anything carrying both a
``view`` and a ``geom_ref``, rather than checking a list of attribute
names. The failure mode of the list version is silent under-reporting:
a seventh anchor field arrives, the walk does not see it, and a sheet
that depends on that face reads as current forever. So the tests below
include an annotation with a field name this module has never heard of,
and it is the point of the exercise rather than a curiosity.

Most of this file needs no kernel: the walk is pure structure, and the
hash tests substitute a known component map for the real one so that a
failure here is about *this* module rather than about part hashing. The
``occ``-marked class at the end runs the real thing on a shipped sheet.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import pytest

import kenforma.geometry as geometry_pkg                       # noqa: E402
from kenforma.drawing._abc import Annotation                   # noqa: E402
from kenforma.drawing.annotation.dimension import (            # noqa: E402
    LinearDimension,
)
from kenforma.drawing.annotation.gdt import (                  # noqa: E402
    Characteristic,
    CompositeFrame,
    FeatureControlFrame,
    ToleranceZone,
)
from kenforma.drawing.document import Drawing                  # noqa: E402
from kenforma.drawing.relevance import (                       # noqa: E402
    RELEVANCE_HASH_VERSION,
    drawing_relevance_hash,
    is_relevant,
    referenced_geometry,
)
from kenforma.drawing.sheet import Sheet                       # noqa: E402
from kenforma.drawing.view.assembly import (                   # noqa: E402
    InstanceEdge,
    InstanceFace,
)
from kenforma.drawing.annotation.gdt import DatumReference     # noqa: E402
from kenforma.drawing.view.orthographic import ViewPoint       # noqa: E402
from kenforma.geometry.datum import Datum                      # noqa: E402
from kenforma.geometry.face import FaceStatus, NamedFace       # noqa: E402
from kenforma.geometry.edge import NamedEdge                   # noqa: E402


# ── Stand-ins ────────────────────────────────────────────────────────────────
#
# A view here needs to be nothing but an object with a ``part``: the walk
# never resolves an anchor, which is the reason it costs nothing to run
# on every sheet in a tree.

class _FakeView:
    def __init__(self, part=None, assembly=None):
        self.part = part
        if assembly is not None:
            self.assembly = assembly


class _FakePart:
    def __init__(self, name='part', datums=None):
        self.name = name
        self.datums = {letter: Datum(letter=letter, face_id=face)
                       for letter, face in (datums or {}).items()}


class _FakeInstance:
    def __init__(self, name, part=None):
        self.name = name
        self.part = part


class _FakeAssembly:
    def __init__(self, *names, parts=None):
        parts = parts or {}
        self.instances = [_FakeInstance(n, parts.get(n)) for n in names]


@dataclass
class _AnnotationWithANewAnchor(Annotation):
    """An annotation whose anchor field this module has never seen.

    Standing in for whatever lands in D7. If the walk needs to be edited
    before this one is found, it is the wrong walk.
    """

    anchor_nobody_has_written_yet: object = None
    pos: tuple = (0.0, 0.0)

    def uses_default_tolerance(self) -> bool:
        return False


@dataclass
class _AnnotationHoldingAList(Annotation):
    """An annotation whose anchors arrive in a list rather than singly."""

    anchors: list = field(default_factory=list)

    def uses_default_tolerance(self) -> bool:
        return False


@dataclass
class _AnnotationPointingAtAnother(Annotation):
    """Two of these can be made to point at each other."""

    other: object = None

    def uses_default_tolerance(self) -> bool:
        return False


def _face(identifier):
    return NamedFace(identifier=identifier, status=FaceStatus.ACTIVE,
                     created_by='test')


def _edge(parent, index=0):
    return NamedEdge(identifier=f'{parent.identifier}.edge_{index}',
                     parent_face=parent, index=index)


def _drawing(*annotations, part=None, assembly=None):
    """A drawing carrying one view and the given annotations."""
    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(_FakeView(part=part, assembly=assembly))
    for annotation in annotations:
        drawing.annotate(annotation)
    return drawing


def _point(view, geom_ref):
    return ViewPoint(view=view, geom_ref=geom_ref)


def _dimension(view, a, b):
    return LinearDimension(from_=_point(view, a), to_=_point(view, b))


def _frame(applies_to):
    return FeatureControlFrame(
        characteristic=Characteristic.FLATNESS,
        zone=ToleranceZone(value=0.05),
        applies_to=applies_to,
    )


def _position_frame(applies_to, *letters):
    return FeatureControlFrame(
        characteristic=Characteristic.POSITION,
        zone=ToleranceZone(value=0.254, diametral=True),
        datums=tuple(DatumReference(letter=letter) for letter in letters),
        applies_to=applies_to,
    )


# ── The walk ─────────────────────────────────────────────────────────────────

class TestTheWalkFindsWhatASheetPointsAt:

    def test_a_dimension_records_both_of_its_endpoints(self):
        view = _FakeView()
        drawing = _drawing(_dimension(view, _face('Boss1.top'),
                                      _face('Cut1.wall')))

        found = referenced_geometry(drawing).face_identifiers

        assert found == {'Boss1.top', 'Cut1.wall'}

    def test_an_anchor_on_a_field_nobody_has_written_yet_is_found(self):
        """The whole reason the walk is generic.

        A list of the six anchor field names that exist today would pass
        every other test in this file and fail this one — silently, in
        production, by reporting a stale sheet as current.
        """
        view = _FakeView()
        annotation = _AnnotationWithANewAnchor(
            anchor_nobody_has_written_yet=_point(view, _face('Boss1.top')))

        found = referenced_geometry(_drawing(annotation)).face_identifiers

        assert found == {'Boss1.top'}

    def test_anchors_arriving_in_a_list_are_found_too(self):
        view = _FakeView()
        annotation = _AnnotationHoldingAList(anchors=[
            _point(view, _face('Boss1.top')),
            _point(view, _face('Boss1.bottom')),
        ])

        found = referenced_geometry(_drawing(annotation)).face_identifiers

        assert found == {'Boss1.top', 'Boss1.bottom'}

    def test_a_frame_hung_beneath_a_dimension_inherits_its_anchors(self):
        """Y14.5 form 1: the frame qualifies the feature the dimension
        measures, so it depends on whatever that dimension depends on."""
        view = _FakeView()
        dimension = _dimension(view, _face('Boss1.top'), _face('Cut1.wall'))

        found = referenced_geometry(
            _drawing(_frame(applies_to=dimension))).face_identifiers

        assert found == {'Boss1.top', 'Cut1.wall'}

    def test_a_composite_frame_reaches_through_both_segments(self):
        view = _FakeView()
        composite = CompositeFrame(
            upper=_frame(_point(view, _face('Boss1.top'))),
            lower=_frame(_point(view, _face('Boss1.bottom'))),
        )

        found = referenced_geometry(_drawing(composite)).face_identifiers

        assert found == {'Boss1.top', 'Boss1.bottom'}

    def test_an_edge_is_recorded_as_its_parent_face(self):
        """The components a hash exposes are per face; an edge moves
        exactly when its face does."""
        view = _FakeView()
        parent = _face('Panel.side_1')
        annotation = _AnnotationWithANewAnchor(
            anchor_nobody_has_written_yet=_point(view, _edge(parent)))

        found = referenced_geometry(_drawing(annotation)).face_identifiers

        assert found == {'Panel.side_1'}

    def test_an_annotation_that_anchors_on_nothing_contributes_nothing(self):
        annotation = _AnnotationWithANewAnchor(pos=(10.0, 10.0))

        assert referenced_geometry(_drawing(annotation)).faces == frozenset()

    def test_two_annotations_pointing_at_each_other_do_not_hang(self):
        first = _AnnotationPointingAtAnother()
        second = _AnnotationPointingAtAnother(other=first)
        first.other = second

        # The assertion is that this returns at all.
        assert referenced_geometry(_drawing(first)).faces == frozenset()


class TestAnAssemblySheetIsQualifiedByInstance:

    def test_an_instance_face_records_its_instance_and_its_face(self):
        view = _FakeView()
        anchor = InstanceFace('port_wing', _face('Panel.top'))
        annotation = _AnnotationWithANewAnchor(
            anchor_nobody_has_written_yet=_point(view, anchor))

        referenced = referenced_geometry(_drawing(annotation))

        assert referenced.faces == frozenset({('port_wing', 'Panel.top')})
        assert referenced.instances == frozenset({'port_wing'})

    def test_two_instances_of_one_part_do_not_collapse(self):
        """The starfighter's four wings are one part at four poses.

        ``NamedFace`` hashes by identifier, so anything keyed on the
        face alone reads four annotated wings as one — which is how a
        sheet of the port wing would pass as covering the starboard.
        """
        view = _FakeView()
        annotation = _AnnotationHoldingAList(anchors=[
            _point(view, InstanceFace('port_wing', _face('Panel.top'))),
            _point(view, InstanceFace('starboard_wing', _face('Panel.top'))),
        ])

        referenced = referenced_geometry(_drawing(annotation))

        assert len(referenced.faces) == 2
        assert referenced.instances == frozenset({'port_wing',
                                                  'starboard_wing'})
        # ...and they are one face, seen twice.
        assert referenced.face_identifiers == {'Panel.top'}

    def test_an_instance_edge_reduces_to_the_instance_and_parent_face(self):
        view = _FakeView()
        parent = _face('Hull.lateral_2')
        anchor = InstanceEdge('hull', _edge(parent))
        annotation = _AnnotationWithANewAnchor(
            anchor_nobody_has_written_yet=_point(view, anchor))

        referenced = referenced_geometry(_drawing(annotation))

        assert referenced.faces == frozenset({('hull', 'Hull.lateral_2')})

    def test_the_assembly_is_collected_from_the_view(self):
        assembly = _FakeAssembly('hull')
        referenced = referenced_geometry(_drawing(assembly=assembly))

        assert referenced.assemblies == (assembly,)
        assert referenced.parts == ()


class TestWhatThePartsAreTakenFrom:

    def test_a_view_names_its_part(self):
        part = _FakePart()
        referenced = referenced_geometry(_drawing(part=part))

        assert referenced.parts == (part,)

    def test_one_part_in_two_views_is_collected_once(self):
        part = _FakePart()
        drawing = _drawing(part=part)
        drawing.views.append(_FakeView(part=part))

        assert referenced_geometry(drawing).parts == (part,)

    def test_a_part_reaches_the_walk_through_part_refs_as_well(self):
        """A sheet can reference a part it draws no view of — a parts
        list on an assembly sheet is the case that exists today."""
        part = _FakePart()
        drawing = Drawing(sheet=Sheet.B())

        class _Ref:
            pass

        ref = _Ref()
        ref.part = part
        drawing.part_refs.append(ref)

        assert referenced_geometry(drawing).parts == (part,)


class TestADatumLetterIsAnAnchorToo:
    """``|⌖|⌀0.254 Ⓜ|A|BⓂ|`` is measured *from* A and B, so it depends on
    their faces — and names them by letter, which is not geometry."""

    def test_a_frame_depends_on_the_faces_of_the_datums_it_cites(self):
        part = _FakePart(datums={'A': 'Panel.bottom', 'B': 'Panel.side_3'})
        view = _FakeView(part=part)
        frame = _position_frame(_point(view, _face('HingeBore.wall')),
                                'A', 'B')

        found = referenced_geometry(
            _drawing(frame, part=part)).face_identifiers

        assert found == {'HingeBore.wall', 'Panel.bottom', 'Panel.side_3'}

    def test_the_letters_are_recorded_as_cited_whether_or_not_they_resolve(
            self):
        part = _FakePart(datums={'A': 'Panel.bottom'})
        view = _FakeView(part=part)
        frame = _position_frame(_point(view, _face('HingeBore.wall')), 'A')

        assert referenced_geometry(
            _drawing(frame, part=part)).datums == frozenset({(None, 'A')})

    def test_a_letter_the_part_never_declared_adds_nothing(self):
        """Not this module's business to complain: ``Drawing.release()``
        already refuses a frame citing an undeclared datum, and a second
        differently-worded refusal in the path of a *hash* helps nobody."""
        part = _FakePart(datums={'A': 'Panel.bottom'})
        view = _FakeView(part=part)
        frame = _position_frame(_point(view, _face('HingeBore.wall')), 'Z')

        found = referenced_geometry(
            _drawing(frame, part=part)).face_identifiers

        assert found == {'HingeBore.wall'}

    def test_a_letter_is_resolved_against_the_instances_own_part(self):
        """One wing's datum A must not drag in another part's."""
        wing = _FakePart('wing', datums={'A': 'Panel.bottom'})
        hull = _FakePart('hull', datums={'A': 'Hull.keel'})
        assembly = _FakeAssembly('port_wing', 'hull',
                                 parts={'port_wing': wing, 'hull': hull})
        view = _FakeView(assembly=assembly)
        frame = _position_frame(
            _point(view, InstanceFace('port_wing', _face('HingeBore.wall'))),
            'A')

        referenced = referenced_geometry(_drawing(frame, assembly=assembly))

        assert referenced.faces == frozenset({
            ('port_wing', 'HingeBore.wall'),
            ('port_wing', 'Panel.bottom'),
        })

    def test_a_frame_spanning_two_instances_leaves_its_letter_unresolved(
            self):
        """Which instance's table ``A`` means is ambiguous, and guessing
        across all of them is how a sheet acquires a dependency on a part
        it does not draw."""
        wing = _FakePart('wing', datums={'A': 'Panel.bottom'})
        hull = _FakePart('hull', datums={'A': 'Hull.keel'})
        assembly = _FakeAssembly('port_wing', 'hull',
                                 parts={'port_wing': wing, 'hull': hull})
        view = _FakeView(assembly=assembly)
        annotation = _AnnotationHoldingAList(anchors=[
            _point(view, InstanceFace('port_wing', _face('Panel.top'))),
            _point(view, InstanceFace('hull', _face('Hull.deck'))),
            DatumReference(letter='A'),
        ])

        found = referenced_geometry(
            _drawing(annotation, assembly=assembly)).face_identifiers

        assert found == {'Panel.top', 'Hull.deck'}

# ── The digest ───────────────────────────────────────────────────────────────

@pytest.fixture
def part_components(monkeypatch):
    """A known face-component map in place of the real part hash.

    Part hashing is another module's contract with its own tests; using
    it here would mean a failure in it shows up as a failure in this
    file, and the thing under test — *which* components reach the digest
    — would be the part nobody could see.
    """
    faces = {'Boss1.top': 'h-top',
             'Boss1.bottom': 'h-bottom',
             'Cut1.wall': 'h-wall'}
    monkeypatch.setattr(
        geometry_pkg, 'geometry_hash_components',
        lambda part: {'features': {}, 'faces': dict(faces)})
    return faces


@pytest.fixture
def assembly_components(monkeypatch):
    lines = {'port_wing': 'instance|port_wing|sha256:aaa|1 0 0 0',
             'starboard_wing': 'instance|starboard_wing|sha256:bbb|1 0 0 0'}
    monkeypatch.setattr(
        geometry_pkg, 'assembly_hash_components',
        lambda assembly: {'instances': list(lines.values()), 'mates': []})
    return lines


def _sheet_of_one_face(identifier='Boss1.top', part=None):
    view = _FakeView(part=part if part is not None else _FakePart())
    drawing = Drawing(sheet=Sheet.B())
    drawing.views.append(view)
    drawing.annotate(_AnnotationWithANewAnchor(
        anchor_nobody_has_written_yet=_point(view, _face(identifier))))
    return drawing


class TestOnlyWhatTheSheetReferencesReachesTheDigest:
    """The pair of tests the module exists for. Neither means anything
    without the other: a constant function passes the second, and the
    conservative fallback it replaces passes the first."""

    def test_a_change_to_a_referenced_face_moves_the_hash(self,
                                                          part_components):
        drawing = _sheet_of_one_face('Boss1.top')
        before = drawing_relevance_hash(drawing)

        part_components['Boss1.top'] = 'h-top-moved'

        assert drawing_relevance_hash(drawing) != before

    def test_a_change_to_an_unreferenced_face_does_not(self,
                                                       part_components):
        drawing = _sheet_of_one_face('Boss1.top')
        before = drawing_relevance_hash(drawing)

        part_components['Cut1.wall'] = 'h-wall-moved'

        assert drawing_relevance_hash(drawing) == before

    def test_a_referenced_face_that_stopped_existing_moves_the_hash(
            self, part_components):
        """Its line goes absent, which is a difference. A face that was
        removed is exactly the change a sheet naming it has to see."""
        drawing = _sheet_of_one_face('Boss1.top')
        before = drawing_relevance_hash(drawing)

        del part_components['Boss1.top']

        assert drawing_relevance_hash(drawing) != before

    def test_the_hash_is_the_same_twice(self, part_components):
        drawing = _sheet_of_one_face('Boss1.top')

        assert drawing_relevance_hash(drawing) == \
            drawing_relevance_hash(drawing)

    def test_two_sheets_of_different_faces_hash_differently(
            self, part_components):
        assert (drawing_relevance_hash(_sheet_of_one_face('Boss1.top'))
                != drawing_relevance_hash(
                    _sheet_of_one_face('Boss1.bottom')))

    def test_a_change_to_a_cited_datums_face_moves_the_hash(
            self, part_components):
        """The payoff for following the letter: a frame's reference
        frame moving is a change to the sheet even though no anchor on
        it names that face."""
        part = _FakePart(datums={'A': 'Cut1.wall'})
        view = _FakeView(part=part)
        drawing = Drawing(sheet=Sheet.B())
        drawing.views.append(view)
        drawing.annotate(_position_frame(
            _point(view, _face('Boss1.top')), 'A'))
        before = drawing_relevance_hash(drawing)

        part_components['Cut1.wall'] = 'h-wall-moved'

        assert drawing_relevance_hash(drawing) != before

    def test_the_version_is_in_the_digest(self, part_components,
                                          monkeypatch):
        """A stored hash from an older canonical form must compare
        unequal rather than appearing to match."""
        drawing = _sheet_of_one_face('Boss1.top')
        before = drawing_relevance_hash(drawing)

        monkeypatch.setattr('kenforma.drawing.relevance.'
                            'RELEVANCE_HASH_VERSION',
                            RELEVANCE_HASH_VERSION + 1)

        assert drawing_relevance_hash(drawing) != before


class TestAnAssemblySheetSelectsItsInstances:

    def _sheet(self, instance_name, assembly):
        view = _FakeView(assembly=assembly)
        drawing = Drawing(sheet=Sheet.B())
        drawing.views.append(view)
        drawing.annotate(_AnnotationWithANewAnchor(
            anchor_nobody_has_written_yet=_point(
                view, InstanceFace(instance_name, _face('Panel.top')))))
        return drawing

    def test_a_pose_change_on_a_referenced_instance_moves_the_hash(
            self, assembly_components):
        assembly = _FakeAssembly('port_wing', 'starboard_wing')
        drawing = self._sheet('port_wing', assembly)
        before = drawing_relevance_hash(drawing)

        assembly_components['port_wing'] = (
            'instance|port_wing|sha256:aaa|0 1 0 0')

        assert drawing_relevance_hash(drawing) != before

    def test_a_pose_change_on_an_unreferenced_instance_does_not(
            self, assembly_components):
        """The starfighter has thirteen instances and a sheet of one
        wing. Twelve of them moving is not this sheet's problem."""
        assembly = _FakeAssembly('port_wing', 'starboard_wing')
        drawing = self._sheet('port_wing', assembly)
        before = drawing_relevance_hash(drawing)

        assembly_components['starboard_wing'] = (
            'instance|starboard_wing|sha256:bbb|0 1 0 0')

        assert drawing_relevance_hash(drawing) == before


class TestIsRelevant:

    def test_nothing_stored_is_relevant(self, part_components):
        """An unknown state is not a match. Treating it as one lets a
        sheet that has never been checked pass as current."""
        assert is_relevant(_sheet_of_one_face('Boss1.top'), None) is True

    def test_a_matching_stored_hash_is_not_relevant(self, part_components):
        drawing = _sheet_of_one_face('Boss1.top')

        assert is_relevant(drawing, drawing_relevance_hash(drawing)) is False

    def test_a_stale_stored_hash_is_relevant(self, part_components):
        drawing = _sheet_of_one_face('Boss1.top')
        stored = drawing_relevance_hash(drawing)

        part_components['Boss1.top'] = 'h-top-moved'

        assert is_relevant(drawing, stored) is True

    def test_a_change_elsewhere_in_the_part_leaves_the_sheet_current(
            self, part_components):
        """The filter's whole point, stated as the caller sees it."""
        drawing = _sheet_of_one_face('Boss1.top')
        stored = drawing_relevance_hash(drawing)

        part_components['Cut1.wall'] = 'h-wall-moved'
        part_components['Boss1.bottom'] = 'h-bottom-moved'

        assert is_relevant(drawing, stored) is False


# ── On a real sheet ──────────────────────────────────────────────────────────

@pytest.mark.occ
class TestOnAShippedSheet:
    """``drawings/starfighter_wing.kendraw`` — a real part, real named
    faces, real annotations, and the real part hash."""

    KENDRAW = (Path(__file__).parent.parent / 'drawings' /
               'starfighter_wing.kendraw')

    @staticmethod
    @pytest.fixture(scope='class')
    def drawing(tmp_path_factory):
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required to build')
        from kenforma.drawing._runner import draw_kendraw_file

        out = tmp_path_factory.mktemp('relevance') / 'wing.svg'
        result = draw_kendraw_file(TestOnAShippedSheet.KENDRAW, out=out,
                                   backend='svg')
        assert result.success, result.errors
        return result.drawing

    def test_it_references_some_faces_but_not_all_of_them(self, drawing):
        """A filter that selects everything is the fallback it replaces,
        and one that selects nothing would pass every hash test above
        while reporting every sheet as current."""
        from kenforma.geometry import geometry_hash_components

        referenced = referenced_geometry(drawing).face_identifiers
        part = drawing.views[0].part
        every = set(geometry_hash_components(part)['faces'])

        assert referenced, 'the sheet is annotated; the walk found nothing'
        assert referenced < every, (
            f'the walk selected all {len(every)} faces, which is the '
            f'conservative fallback wearing a hash')

    def test_every_referenced_face_is_a_face_the_part_has(self, drawing):
        """A name the part does not carry would drop out of the digest
        silently, taking the sheet's dependency on it with it."""
        from kenforma.geometry import geometry_hash_components

        part = drawing.views[0].part
        every = set(geometry_hash_components(part)['faces'])

        assert referenced_geometry(drawing).face_identifiers <= every

    def test_the_hash_is_stable_across_two_computations(self, drawing):
        assert drawing_relevance_hash(drawing) == \
            drawing_relevance_hash(drawing)

    def test_the_sheet_is_current_against_its_own_hash(self, drawing):
        assert is_relevant(drawing, drawing_relevance_hash(drawing)) is False
