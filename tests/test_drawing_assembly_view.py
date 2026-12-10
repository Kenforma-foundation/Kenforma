"""
tests/test_drawing_assembly_view.py
====================================
``AssemblyView`` — a solved assembly projected as one drawing.

Phase D6's first piece. ``docs/phase-d6-assembly-drawing-design.md`` §3
is the argument; this is what it has to be true for.

The two things that make it more than a loop
---------------------------------------------
**One HLR pass over the union**, so an instance behind another is
hidden. A stack of per-part projections would draw every part in full
and call it an assembly.

**A face index per instance.** ``HiddenLineData``'s binding maps are
keyed by the face, and ``examples/starfighter.kenforma`` inserts one
wing file four times — four instances presenting the *same*
``NamedFace`` objects. Keyed by the face, three of the four wings lose
every anchor and nothing says so. ``InstanceFace`` is the key instead.

The order that is not a preference
----------------------------------
The index is built on each part's **own** compound and carried forward
through the transform, not built on the moved one.
``_build_face_index`` binds by attribute matching against expectations
derived from the feature tree, which is in the part's local frame — so
a moved compound disagrees with every one of them. Measured, and it is
the failure this file exists to keep out: with the index built the
other way round, the hull (the one instance at identity) bound 28 faces
and the other twelve bound **none**, silently.

Marked ``occ``: this evaluates thirteen parts and runs HLR over them.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for HLR')

from kenforma.drawing import AssemblyView                      # noqa: E402
from kenforma.drawing.view.assembly import (                   # noqa: E402
    InstanceEdge,
    InstanceFace,
    transform_in_mm,
)
from kenforma.runner import KenformaRunner                     # noqa: E402


EXAMPLES = 'examples/starfighter.kenforma'

#: Every instance the starfighter places. Named rather than counted, so
#: a wing appearing or disappearing is a diff here.
INSTANCES = (
    'hull',
    'wing_0', 'wing_1', 'wing_2', 'wing_3',
    'engine_0', 'engine_1', 'engine_2', 'engine_3',
    'cannon_0', 'cannon_1', 'cannon_2', 'cannon_3',
)


@pytest.fixture(scope='module')
def assembly():
    result = KenformaRunner().run(EXAMPLES)
    assert result.assembly is not None, result.errors
    return result.assembly


@pytest.fixture(scope='module')
def view(assembly):
    v = AssemblyView(assembly=assembly, projection='front', pos=(300.0, 250.0))
    v.hidden_line_data()          # one projection, shared by the module
    return v


class TestItProjectsTheWholeAssembly:

    def test_every_instance_is_placed(self, assembly):
        assert sorted(i.name for i in assembly.instances) == sorted(INSTANCES)

    def test_there_is_geometry_from_more_than_one_instance(self, view):
        """The union, not the first part."""
        data = view.hidden_line_data()
        instances = {f.instance for f in data.face_to_polylines
                     if f is not None}
        assert instances == set(INSTANCES), (
            f'these instances contributed no bound faces: '
            f'{sorted(set(INSTANCES) - instances)} — the face index is '
            f'being built in the wrong frame (see this file\'s docstring).')

    def test_something_is_hidden_behind_something(self, view):
        """Occlusion is the reason for one pass rather than thirteen.

        A stack of per-part projections has no hidden edges *between*
        parts at all, so this is the assertion that distinguishes them.
        """
        data = view.hidden_line_data()
        assert data.all_hidden(), 'nothing is hidden — parts are not occluding'
        assert data.all_visible()

    def test_the_view_is_as_wide_as_the_ship(self, view):
        """A single-part projection would be a wing, not a starfighter.

        The wing alone is 406.4 mm; the ship spans both wing pairs plus
        the hull, so anything near 406 means only one instance made it.
        """
        xmin, _, xmax, _ = view.hidden_line_data().bbox
        assert xmax - xmin > 800.0


class TestFacesAreKeyedByInstance:
    """The collision the starfighter exists to expose here."""

    def test_the_four_wings_are_four_distinct_keys(self, view):
        data = view.hidden_line_data()
        wings = {f.instance for f in data.face_to_polylines
                 if f is not None and f.instance.startswith('wing_')}
        assert wings == {'wing_0', 'wing_1', 'wing_2', 'wing_3'}

    def test_the_same_face_on_two_wings_is_two_keys(self, view):
        """The collision, stated exactly.

        Each instance runs the part file for itself, so the two wings
        hold different ``Part`` objects and different ``NamedFace``
        objects — the collision is not object identity. It is *value*:
        ``NamedFace`` equality and hashing are by identifier, both wings
        name the face ``Panel.side_3``, and a dict keyed by the face
        therefore collapses them into one entry. ``InstanceFace`` is
        what makes them two.
        """
        a = view.named_face('wing_0', 'WingRoot')
        b = view.named_face('wing_1', 'WingRoot')

        assert a.face is not b.face          # different objects...
        assert a.face == b.face              # ...that compare equal,
        assert hash(a.face) == hash(b.face)  # ...and hash the same,
        assert len({a.face: 1, b.face: 2}) == 1   # so they collide.

        assert a != b                        # qualified, they do not
        assert len({a, b}) == 2

    def test_the_four_wings_resolve_to_four_places(self, view):
        """Distinct keys are only worth having if they give distinct
        answers. The four wings sit at four S-foil azimuths."""
        points = set()
        for i in range(4):
            region = view.face(view.named_face(f'wing_{i}', 'WingRoot')).resolve()
            points.add(tuple(round(c, 1) for c in view.to_sheet(region.centroid)))
        assert len(points) == 4, (
            f'the four wings resolve to {len(points)} distinct positions, '
            f'so at least two are reading the same binding')

    def test_the_identifier_is_spelled_like_the_hash_table(self, view):
        """``<instance>:<face>`` — the spelling
        ``tests/test_geometry_hash.py``'s EXAMPLE_HASHES already uses,
        so an assembly's faces and its hashes read the same way.

        The face half is read from the wing's own alias table rather
        than written out. It was 'Panel.side_3' until the planform
        gained a leading-edge kink and the root rib became side_4; which
        segment it is is the part file's business, and the spelling of
        the identifier is what this test is about.
        """
        wing = [i for i in view.assembly.instances
                if i.name == 'wing_0'][0]
        root = wing.part.aliases()['WingRoot']
        assert (view.named_face('wing_0', 'WingRoot').identifier
                == f'wing_0:{root}')


class TestTheEdgeFallbackFollowsThePose:
    """D5.3's NamedEdge fallback resolves geometrically rather than
    through the visibility map, which is what makes an edge-on face
    anchorable. In an assembly it has to resolve at the *instance's*
    pose — a part's own edge coordinates would put the anchor at the
    assembly origin, which is a wrong answer that looks like a right
    one."""

    def test_the_same_edge_on_two_wings_is_in_two_places(self, view):
        a = view.named_face('wing_0', 'HingeBore').edges[0]
        b = view.named_face('wing_1', 'HingeBore').edges[0]
        assert isinstance(a, InstanceEdge)
        assert a.start != b.start, (
            'both wings report their hinge bore at the same point, so the '
            'instance transform is not reaching the edge fallback')

    def test_a_wrapped_edge_resolves_through_the_view(self, view):
        """The regression, and it is not hypothetical.

        ``_resolve_geom_point`` dispatched on ``isinstance(NamedEdge)``.
        An ``InstanceEdge`` is deliberately not a NamedEdge subclass — a
        NamedEdge owns an OCC edge and a cache and an instance wrapper
        owns neither — so a wrapped edge fell through to the *face*
        branch and raised "no projected polylines for face
        'hull:Hull.lateral_2.edge_0'". An edge identifier inside a
        message about faces is what gave it away.

        Found by rendering a ballooned assembly and reading the skip,
        not by a test: the wrapper's own tests exercised it directly and
        never went through the view, which is exactly the gap this
        closes.
        """
        edge = view.named_face('wing_0', 'HingeBore').edges[0]
        for at in ('start', 'end', 'midpoint'):
            point = view.endpoint(edge, at=at).resolve()
            assert len(point) == 2
            assert all(isinstance(c, float) for c in point)

    def test_two_wings_resolve_that_edge_to_two_sheet_points(self, view):
        """End to end: the pose reaches the sheet, not just the wrapper."""
        a = view.endpoint(view.named_face('wing_0', 'HingeBore').edges[0],
                          at='midpoint').resolve()
        b = view.endpoint(view.named_face('wing_1', 'HingeBore').edges[0],
                          at='midpoint').resolve()
        assert a != b

    def test_an_untransformed_edge_is_the_part_s_own(self, view, assembly):
        """The control: the underlying NamedEdges *are* identical, which
        is why the wrapper has to exist."""
        wing = next(i for i in assembly.instances if i.name == 'wing_0')
        other = next(i for i in assembly.instances if i.name == 'wing_1')
        raw_a = wing.part.named_face('HingeBore').edges[0]
        raw_b = other.part.named_face('HingeBore').edges[0]
        assert raw_a.start == raw_b.start


class TestUnits:
    """``FeatureEvaluator`` makes millimetres; ``PartInstance.transform``
    is SI metres. A missed conversion puts the assembly a thousand times
    too far apart."""

    def test_the_translation_is_scaled_and_the_rotation_is_not(self):
        import numpy as np

        pose = np.eye(4)
        pose[:3, 3] = (0.1, -0.25, 2.0)          # metres
        pose[0, 0], pose[0, 1] = 0.0, -1.0       # a quarter turn about Z
        pose[1, 0], pose[1, 1] = 1.0, 0.0

        out = transform_in_mm(pose)
        assert [out[r][3] for r in range(3)] == [100.0, -250.0, 2000.0]
        assert out[0][:3] == [0.0, -1.0, 0.0]
        assert out[1][:3] == [1.0, 0.0, 0.0]
        assert out[3] == [0.0, 0.0, 0.0, 1.0]

    def test_the_ship_is_metres_not_kilometres(self, view):
        """The end-to-end version of the same check. The starfighter is
        a few hundred millimetres across; a missed conversion would
        make it hundreds of metres."""
        xmin, ymin, xmax, ymax = view.hidden_line_data().bbox
        assert 100.0 < (xmax - xmin) < 10_000.0
        assert 100.0 < (ymax - ymin) < 10_000.0


class TestTheAuthoringSurface:

    def test_an_instance_object_works_as_well_as_its_name(self, view,
                                                          assembly):
        by_name = view.named_face('wing_0', 'WingRoot')
        instance = next(i for i in assembly.instances if i.name == 'wing_0')
        assert view.named_face(instance, 'WingRoot') == by_name

    def test_an_unknown_instance_says_what_it_knows(self, view):
        with pytest.raises(KeyError) as excinfo:
            view.named_face('wing_9', 'WingRoot')
        message = str(excinfo.value)
        assert 'wing_9' in message
        assert 'wing_0' in message, 'the error should list what is there'

    def test_it_refuses_to_be_built_without_an_assembly(self):
        with pytest.raises(ValueError) as excinfo:
            AssemblyView(projection='front', pos=(0, 0))
        assert 'OrthographicView' in str(excinfo.value), (
            'the error should point a single-part caller at the right class')

    def test_a_bad_projection_name_fails_at_construction(self, assembly):
        with pytest.raises(ValueError) as excinfo:
            AssemblyView(assembly=assembly, projection='sideways',
                         pos=(0, 0))
        assert 'sideways' in str(excinfo.value)

    def test_an_explicit_look_dir_bypasses_the_name(self, assembly):
        view = AssemblyView(assembly=assembly, look_dir=(0.0, -1.0, 0.0),
                            projection='not-a-view', pos=(0, 0))
        assert view.effective_look_dir == (0.0, -1.0, 0.0)


def test_the_face_index_must_be_built_in_the_part_s_own_frame(assembly):
    """The finding, pinned.

    ``_build_face_index`` matches by attribute, and the expectations it
    matches against come from the feature tree in the part's local
    frame. Give it a compound that has been moved and the positions
    disagree, so it binds nothing — which is what makes the order in
    ``project_assembly`` load-bearing rather than incidental.
    """
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    from kenforma.drawing.view._hidden_line import _build_face_index
    from kenforma.export.step import FeatureEvaluator

    wing = next(i for i in assembly.instances if i.name == 'wing_0')
    compound, _shapes = FeatureEvaluator(wing.part).evaluate()

    local = [nf for _occ, nf in _build_face_index(wing.part, compound)
             if nf is not None]
    assert local, 'the wing binds nothing even in its own frame'

    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(1000.0, 500.0, 250.0))
    moved = BRepBuilderAPI_Transform(compound, trsf, True).Shape()
    after_move = [nf for _occ, nf in _build_face_index(wing.part, moved)
                  if nf is not None]

    assert len(after_move) < len(local), (
        'attribute matching now survives a transform. If that is a real '
        'improvement in the binder, project_assembly can be simplified to '
        'index the moved compound directly — but check it, because this '
        'test is the only thing recording why it does not.')


def test_an_instance_face_reprs_as_its_identifier(view):
    """The repr is the identifier, whatever the identifier happens to be.

    It read 'hull:Hull.lateral_2' until the hull profile gained a
    boat-tail and segment 2 became a cone; HullBarrel is the name the
    fuselage publishes so a consumer need not count segments.
    """
    hull = [i for i in view.assembly.instances if i.name == 'hull'][0]
    barrel = hull.part.aliases()['HullBarrel']
    face = view.named_face('hull', 'HullBarrel')
    assert repr(face) == f"InstanceFace('hull:{barrel}')"
    assert isinstance(face, InstanceFace)
