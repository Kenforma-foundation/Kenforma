"""
tests/test_d1_doc_matches_the_tree.py
=====================================
``docs/phase-d1-named-faces-design.md`` against the tree it describes.

Round ten, Andrew's decision: correct the D1 design doc in place rather
than annotate it as superseded. Five claims were corrected (PR #76
established each). A correction that can drift again is barely better
than the claim it replaced, so this file pins the corrections to the
code that makes them true.

Two of these used to assert that something was **absent** so that
whoever built it found the paragraphs that still said otherwise. The
STEP face-name key is no longer one of them: 4e attached
``kenforma/face_name``, and the tests now pin that it is present.

Pure Python: this reads source text and the propagator registry, and
runs the examples through the runner. No OpenCASCADE.

Run with:
    pytest tests/test_d1_doc_matches_the_tree.py -v
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kenforma.geometry import FaceStatus
from kenforma.geometry._propagation import _PROPAGATORS
from kenforma.part import Part
from kenforma.runner import KenformaRunner


REPO_ROOT = Path(__file__).parent.parent
DOC       = REPO_ROOT / 'docs' / 'phase-d1-named-faces-design.md'
EXAMPLES  = REPO_ROOT / 'examples'


@pytest.fixture(scope='module')
def doc() -> str:
    return DOC.read_text(encoding='utf-8')


@pytest.fixture(scope='module')
def roadmap() -> str:
    return (REPO_ROOT / 'ROADMAP.md').read_text(encoding='utf-8')


# ── Every correction is dated and sourced ────────────────────────────────────

class TestTheCorrectionsCarryTheirProvenance:
    """A correction without a date and a PR is an assertion, not a
    record. The point of correcting in place rather than rewriting is
    that a reader can see what changed and check it."""

    def test_there_are_corrections(self, doc):
        assert doc.count('⚠️') >= 5

    def test_each_one_is_dated(self, doc):
        for block in re.findall(r'> \*\*⚠️[^*]*\*\*', doc):
            assert re.search(r'\d{4}-\d{2}-\d{2}', block), block

    def test_each_one_names_a_pr(self, doc):
        for block in re.findall(r'> \*\*⚠️[^*]*\*\*', doc):
            assert re.search(r'PR #\d+', block), block

    def test_the_header_says_the_doc_was_corrected(self, doc):
        assert 'Corrected in place, 2026-09-07' in doc


# ── Claim 1: SPLIT and MERGED are retired ────────────────────────────────────

class TestTheSplitMergedModelIsRetired:
    """This class used to assert the two statuses were never *assigned*.

    That was the corrected claim: `FaceStatus` had five members and
    production code only ever wrote three, so `children()`,
    `descendants()`, `needs_alias` and `DatumFaceSplitError` could not
    do anything. The ROADMAP carried "Retire the unreachable
    SPLIT/MERGED face model" as the candidate, and it shipped
    2026-09-09.

    So the assertions invert rather than disappear: what is pinned is
    still that the doc matches the tree, and the tree now has three
    statuses and no parent/child machinery. The shipped model — one
    name owning several OCC faces — is what handles a cut that divides
    a surface, and it is tested where it lives.
    """

    PROPAGATION = REPO_ROOT / 'kenforma' / 'geometry' / '_propagation.py'
    FACE = REPO_ROOT / 'kenforma' / 'geometry' / 'face.py'

    def test_there_are_three_statuses(self):
        assert {s.name for s in FaceStatus} == {'ACTIVE', 'INTERIOR', 'REMOVED'}

    def test_the_propagators_assign_all_of_them(self):
        """The grep, still. It used to catch a fourth or fifth name
        appearing; now it also catches one going missing."""
        source = self.PROPAGATION.read_text(encoding='utf-8')
        assigned = set(re.findall(r'FaceStatus\.(\w+)', source))
        assert assigned == {'ACTIVE', 'INTERIOR', 'REMOVED'}, assigned

    @pytest.mark.parametrize('gone', [
        'needs_alias', 'children', 'descendants', 'ancestors', 'parent_id',
    ])
    def test_the_vestigial_accessors_are_gone(self, gone):
        """Each could only ever answer empty or False. If you are here
        because you are restoring one, give it a reason to exist in the
        same change — that is the choice the ROADMAP entry named."""
        part = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        face = part._face_registry.all_faces()[0]
        assert not hasattr(face, gone)

    def test_the_split_errors_are_gone_too(self):
        """`DatumFaceSplitError` and `ToleranceFaceSplitError` guarded a
        status nothing assigned. A non-ACTIVE datum or tolerance face
        still refuses — through the consumed error, which is reachable.

        Checks the **defining modules**, not only the package. The first
        version of this test checked ``kenforma.geometry`` alone, and a
        mutation that restored the class in ``datum.py`` without
        re-exporting it passed — which is the one way somebody would
        actually reintroduce it.
        """
        import kenforma.geometry as geometry
        import kenforma.geometry.datum as datum
        import kenforma.geometry.tolerance as tolerance

        for module in (geometry, datum):
            assert not hasattr(module, 'DatumFaceSplitError'), module.__name__
        for module in (geometry, tolerance):
            assert not hasattr(module, 'ToleranceFaceSplitError'), \
                module.__name__

        # The reachable ones stay.
        assert hasattr(geometry, 'DatumFaceConsumedError')
        assert hasattr(tolerance, 'ToleranceFaceConsumedError')

    @pytest.mark.parametrize('module_path', [
        'kenforma/geometry/__init__.py',
        'kenforma/geometry/face.py',
        'kenforma/geometry/registry.py',
        'kenforma/geometry/datum.py',
        'kenforma/geometry/tolerance.py',
        'kenforma/geometry/_propagation.py',
    ])
    def test_no_docstring_still_promises_the_retired_machinery(
            self, module_path):
        """The prose half of the same claim, and it is the half #346
        missed.

        `test_the_vestigial_accessors_are_gone` asserts the methods are
        absent, and it passed throughout — while
        `kenforma/geometry/__init__.py` went on listing ``FaceStatus``
        as *"(ACTIVE / SPLIT / REMOVED / INTERIOR / MERGED)"* and three
        modules went on telling the reader that ``_registry`` exists so
        ``children``/``descendants``/``ancestors`` can walk it. A
        docstring that promises a method the test suite proves absent
        is worse than no docstring: it is the first thing somebody
        reads and the last thing anybody re-checks.

        **Prose, not identifiers.** These modules may name the retired
        machinery when they are explaining that it was retired — that
        is the record, and it is the reason the corrections are
        readable at all. What this refuses is a sentence that offers
        one as something a caller can use, which in practice is the
        parenthesised enumeration: a bare ``(``children``,
        ``descendants``, ``ancestors``)`` run, or a ``FaceStatus``
        member list carrying a name the enum does not have.
        """
        source = (REPO_ROOT / module_path).read_text(encoding='utf-8')

        offered = re.findall(
            r'\(``children``,\s*``descendants``,\s*``ancestors``\)',
            source)
        assert offered == [], (
            f'{module_path} offers the retired accessors as usable: '
            f'{offered}')

        # A "(A / B / C)" enumeration beside FaceStatus is a claim about
        # the enum's members, so every name in one has to be a member.
        live = {s.name for s in FaceStatus}
        for run in re.findall(r'``FaceStatus``[^\n]*?\(([A-Z/ ]+)\)', source):
            named = {w for w in run.replace('/', ' ').split() if w}
            assert named <= live, (
                f'{module_path} lists {sorted(named - live)} as a '
                f'FaceStatus member; the enum has {sorted(live)}')

    def test_no_shipped_example_has_a_face_outside_the_three(self):
        found = []
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            parts = ([result.part] if result.part is not None else
                     [i.part for i in result.assembly.instances]
                     if result.assembly is not None else [])
            for part in parts:
                if part is None:
                    continue
                for face in part._face_registry.all_faces():
                    if face.status not in (FaceStatus.ACTIVE,
                                           FaceStatus.INTERIOR,
                                           FaceStatus.REMOVED):
                        found.append(f'{path.stem}:{face.identifier}')
        assert found == []


# ── Claim 2: STEP 4e carries face names; CAF writer stays ────────────────────

class TestStepCarriesFaceNames:

    def test_the_attribute_key_is_on_the_exporter(self):
        """D1 §C3 specifies ``kenforma/face_name`` on each TopoDS_Face.

        4e shipped that key on the CAF document. The two D1 corrections
        (under "What Phase D1 delivers" and §C3) record it. ROADMAP is
        the planner's file — this test does not edit it.
        """
        hits = [p for p in (REPO_ROOT / 'kenforma').rglob('*.py')
                if 'kenforma/face_name' in p.read_text(encoding='utf-8')]
        assert hits, '4e must write kenforma/face_name from export/step.py'
        rel = {p.relative_to(REPO_ROOT).as_posix() for p in hits}
        assert 'kenforma/export/step.py' in rel

    def test_the_exporter_uses_the_caf_writer_and_4e_hooks(self):
        """STEP 4d switched the writer. 4e attaches face names and the
        GeomTolerance path (``pmi=True``). S1's reader is in
        ``geometry/step_import.py``, not this file.

        ``TopTools_ListIteratorOfShape`` stays unimported: evaluate()
        used to pull it while counting G1 edges and took down every
        FeatureEvaluator call on the laptop (hardware / quick).
        """
        from kenforma.geometry.format_spec import step_export_source
        source = step_export_source()
        assert 'STEPCAFControl_Writer()' in source
        assert 'from OCC.Core.STEPCAFControl import' in source
        assert 'STEPControl_Writer()' not in source
        assert 'SetDimTolMode' in source
        assert 'XCAFDoc_GeomTolerance' in source
        assert 'DimTolTool' in source
        assert 'kenforma/face_name' in source
        assert 'TopTools_ListIteratorOfShape' not in source
        assert 'STEPControl_Reader' not in source


# ── Claim 3: the typed pattern accessor, built 2026-09-08 ────────────────────

class TestPatternInstancesAreAddressableBothWays:
    """This class used to assert the accessor was **absent**.

    It did its job: building `Part.pattern` failed
    `test_there_is_no_typed_accessor` in the same change, which is
    exactly what the file header says these absence tests are for —
    *"so that whoever builds one finds out, in the same change, that a
    document now says otherwise."* The three corrections it pointed at
    (the status line, the "Pattern instance addressing" block, and
    Commit 5's own) are updated, and the assertions are inverted rather
    than deleted: the claim being pinned is still that the doc matches
    the tree, and the tree now has the accessor.

    The accessor's own behaviour is pinned in
    `tests/test_pattern_instance_accessor.py`. What stays here is only
    what keeps the *document* honest.
    """

    def test_the_typed_accessor_exists(self):
        assert hasattr(Part, 'pattern')

    def test_the_doc_no_longer_says_it_was_never_built(self, doc):
        """The correction is rewritten, not annotated twice over. If you
        are here because you removed the accessor, restore the "Not
        built" wording in both places rather than leaving a doc that
        promises an API the tree has not got."""
        assert '`part.pattern()`,\n> `PatternRef` and `InstanceRef` do not exist' \
            not in doc
        assert 'Shipped 2026-09-08' in doc

    def test_the_doc_names_where_it_lives(self, doc):
        """It is not where Commit 5 said it would be — the ref types are
        in the geometry package rather than in `part/__init__.py` — so
        the doc has to say so or a reader goes looking in the wrong
        file."""
        assert 'kenforma/geometry/pattern_ref.py' in doc

    def test_the_documented_example_resolves(self):
        part = KenformaRunner().run(str(EXAMPLES / 'spur_gear.kenforma')).part
        face = part.pattern('ToothPattern').instance(2).face('wall')
        assert face.identifier == 'ToothPattern.instance_2.GapCut.wall'
        assert face.status is FaceStatus.ACTIVE

    def test_the_string_spelling_still_works(self):
        """The accessor is addressing, not a replacement. Every
        `.kenforma` and `.kendraw` that names an instance face by string
        keeps working, which is why the doc still shows that form."""
        part = KenformaRunner().run(str(EXAMPLES / 'spur_gear.kenforma')).part
        face = part.named_face('ToothPattern.instance_2.GapCut.wall')
        assert face.status is FaceStatus.ACTIVE

    def test_the_doc_still_shows_the_form_that_works(self, doc):
        assert "part.named_face('ToothPattern.instance_2.GapCut.wall')" in doc


# ── Claim 4: the §C2 role table ──────────────────────────────────────────────

class TestTheRoleTableIsTheOneTheTreeImplements:

    #: Kinds the corrected §C2 table gives rows to, as feature kinds.
    DOCUMENTED = {
        'extrude', 'revolve', 'sweep', 'cut_extrude', 'cut_revolve',
        'cut_sweep', 'pattern_linear', 'pattern_circular',
        'pattern_curve', 'pattern_sketch', 'pattern_fill', 'mirror',
        'union', 'intersection', 'difference', 'smooth_union',
        # K1: registered so the kind reads as handled rather than
        # unknown. They name nothing yet; the row says why, and why
        # that is an open naming question rather than an omission.
        'fillet', 'fillet_variable', 'chamfer',
        # Loft left UNBUILT_FEATURE_KINDS when ThruSections started
        # building the solid. The row names start / end / laterals.
        'loft',
        # Boundary boss: dir-1 profiles name start / end / laterals.
        'boundary',
        # Shell left UNBUILT_FEATURE_KINDS when MakeThickSolid started
        # hollowing the solid. The row names inner / outer.
        'shell',
        # Draft arrived already building (DraftAngle on a named
        # face set). The row says host names survive.
        'draft',
        # Rib is a native solid: open profile, thicken, fill to
        # the body, fuse. Names top / bottom / side_i.
        'rib',
        # Fastening. mounting_boss names top / lateral / bore; no .bottom.
        'mounting_boss',
        # vent names wall; no .bottom.
        'vent',
        # Modelled helical thread: host names survive the cut / fuse.
        'thread',
        # Thicken / offset / delete face (rank 4 first slice).
        'thicken', 'offset_face', 'delete_face',
        # Direct-edit S1/S2: translate or tilt a planar face; host names survive.
        'move_face',
        'rotate_face',
        # B11 wrap: closed sketch onto a cylindrical face; host names survive.
        'wrap',
        # B15 body ops: rigid move/copy, drop a body, split into named
        # halves, keep-common intersect, derived/mirror part.
        'move_body', 'delete_body', 'split', 'intersect', 'derived',
        'surface_extrude',
        'surface_revolve',
        'surface_offset',
        'planar_surface',
        'surface_trim',
        'surface_extend',
        'knit',
        'replace_face',
        # Flex warps the current solid between two trim planes.
        # Host names are REMOVED (faceted rebuild); the row says so.
        'flex',
        # Fastening: host names survive; hook / lip / groove walls
        # are unnamed this slice.
        'snap_hook', 'lip_groove',
        # S1 foreign body: faces named by surface kind and an exact
        # (area, centroid) sort. Fillet, chamfer, cut, shell, draft,
        # cut_revolve, or cut_sweep of a named imported face is
        # allowed; remnant names survive by surface identity.
        'import_step',
        'import_iges',
        # TJ-T6 path helpers. Registered so the kind reads as handled
        # rather than unknown. They name nothing: a helix or 3D
        # polyline is a sweep path, not a solid.
        'helix', 'polyline_path',
        # A8 free 3D sketch. A sweep path, not a solid.
        'sketch_3d',
        # Derived / shared sketch. A linked profile, not a solid.
        'derived_sketch',
        # User reference geometry. Registered so the kind reads as
        # handled rather than unknown. They name nothing: an axis,
        # point, or coordinate system is a datum, not a solid.
        'reference_axis', 'reference_point', 'coordinate_system',
        # Self-registering feature plugins: scale preserves host faces;
        # dome replaces target face with ``.cap``; filled_surface names
        # ``.surface``; indent names ``.inner`` (and ``.outer`` when cut=False).
        'scale', 'dome', 'filled_surface', 'indent',
        'mid_surface', 'radiate_surface', 'fillet_setback',
        'surface_sweep', 'pattern_table', 'insert_part',
        'center_of_mass', 'split_part', 'mirror_part',
        # Industrial curves & face splitting (@register_feature plugins).
        'projected_curve', 'split_line', 'variable_helix',
        'deform', 'stud', 'snap_hook_groove',
    }

    def test_every_registered_propagator_has_a_row(self):
        """``sketch`` is the one registered kind with no row: it makes no
        faces, and a row saying so would be noise."""
        assert set(_PROPAGATORS) - {'sketch'} == self.DOCUMENTED

    @pytest.mark.parametrize('kind', sorted(DOCUMENTED))
    def test_the_row_is_in_the_doc(self, kind, doc):
        assert f'`{kind}`' in doc

    def test_the_flex_row_says_host_names_are_removed(self, doc):
        assert 'Host faces are marked `REMOVED`' in doc
        assert 'faceted triangle mesh' in doc

    @pytest.mark.parametrize('helper', [
        'thread_hole', 'thread_bolt', 'oring_groove', 'sae_port', 'flange',
        'hole',
    ])
    def test_the_standards_helpers_have_no_propagator(self, helper):
        """The five rows the old table promised role names for. They are
        Part methods, but they compose from primitives rather than
        propagating faces of their own."""
        assert helper not in _PROPAGATORS
        assert hasattr(Part, helper)

    def test_a_circular_cut_names_wall_and_a_polygonal_one_names_wall_i(self):
        """The correction the old table got wrong in the direction that
        mattered: every hole in the shipped set is the singular case."""
        bracket = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        assert bracket.has_named_face('Cut1.wall')

        hull = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_fuselage.kenforma')).part
        assert hull.has_named_face('Cockpit.wall_0')
        assert not hull.has_named_face('Cockpit.wall')

    def test_an_annular_extrude_names_outer_and_inner(self):
        part = KenformaRunner().run(str(EXAMPLES / 'gearbox_flange.kenforma')).part
        assert part.has_named_face('FlangeBody.lateral_outer')
        assert part.has_named_face('FlangeBody.lateral_inner')

    def test_a_single_circle_extrude_names_one_lateral(self):
        part = KenformaRunner().run(str(EXAMPLES / 'turbine_vane.kenforma')).part
        assert part.has_named_face('Vane1.lateral')
        assert not part.has_named_face('Vane1.lateral_outer')

    def test_a_revolve_numbers_its_laterals(self):
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_cannon.kenforma')).part
        assert part.has_named_face('Barrel.lateral_0')
        assert part.has_named_face('Barrel.lateral_5')

    def test_a_cut_revolve_names_only_lateral_inner(self):
        """`cap_<i>` was promised and never built."""
        source = (REPO_ROOT / 'kenforma' / 'geometry'
                  / '_propagation.py').read_text(encoding='utf-8')
        body = source.split("@_register('cut_revolve')")[1].split('@_register')[0]
        assert 'lateral_inner' in body
        assert 'cap_' not in body


# ── Claim 5: §C4, the geometry hash ──────────────────────────────────────────

class TestTheHashSectionPointsAtWhatShipped:

    def test_it_is_marked_built(self, doc):
        assert '✅ Built in round 9, 2026-09-07 (PR #76)' in doc

    def test_the_module_it_names_exists(self):
        from kenforma.geometry import part_geometry_hash
        part = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part
        assert part_geometry_hash(part).startswith('sha256:')


# ── The promises that moved rather than vanished ─────────────────────────────

class TestNothingWasQuietlyDeleted:
    """Andrew's instruction: where the doc promised something still worth
    building, move it to ROADMAP rather than deleting it."""

    @pytest.mark.parametrize('candidate', [
        'Typed pattern-instance face accessor',
        'Retire the unreachable SPLIT/MERGED face model',
        'Role names for the standards helpers',
    ])
    def test_the_candidate_is_on_the_roadmap(self, candidate, roadmap):
        assert candidate in roadmap

    def test_step_4e_was_already_there(self, roadmap):
        """The fourth promise needed no new entry — seat 2 already owns
        it, and duplicating it would have split the work in two."""
        assert 'STEP 4d and 4e' in roadmap

    def test_the_doc_still_shows_the_api_it_specified(self, doc):
        """Corrected in place means the specification is still readable;
        a reader can see what was promised next to what shipped."""
        assert 'part.pattern(pattern_name: str) -> PatternRef' in doc
