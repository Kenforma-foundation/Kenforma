"""
tests/test_step_rounded_solids.py
=================================
K1 step 5, the STEP half — a rounding reaches the file, or no file is
written.

The outline (`docs/phase-k1-fillet-chamfer-outline.md` §4) predicted this
step would be empty: *"Once 3a exists, STEP needs nothing new: the fillet
is in the solid before the writer sees it."* That prediction is correct,
and it was still worth checking rather than assuming — the export path
has its own broad ``except``, its own error channel, and its own
export-control gate, and a rounding interacts with all three. Nothing in
the tree asserted any of it, and "nothing new was needed" is a claim
about behaviour, not a reason to skip the assertion.

What is pinned here, and why each one is a way this could go wrong
without anything failing:

- **The round survives as analytic geometry.** A fillet that arrived as a
  spline approximation would import, measure right, and machine wrong —
  and `docs/step_round1_checklist.md` exists because that class of thing
  is what a vendor discovers, not what a test does. Measured: four
  ``CYLINDRICAL_SURFACE`` entities for a box's whole-face fillet.
- **The round-trip is exact.** Volume and face count read back from the
  written file, not from the in-memory solid.
- **The NX pre-flight properties hold on a rounded part.** The existing
  sweep (`test_step_nx_preflight.py`) runs over `examples/`, and no
  shipped example uses a rounding, so a rounded part had never been
  through those checks at all.
- **A rounding that cannot build writes no file.** This is Andrew's
  ruling arriving at the place it was made for. A half-written or
  silently-unrounded `.step` is the artifact that goes to a vendor and
  comes back as a wrong part.
- **Export control still comes first.** The gate runs before the feature
  tree is evaluated, so an ITAR part with an unbuildable rounding is
  refused for being ITAR — not told which of its features would have
  failed.
"""

from __future__ import annotations

import re

import pytest

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm

pytestmark = pytest.mark.occ

# The marker says which tier these belong to; it does not make them
# skip when pythonocc is absent. ``pytest.ini`` is explicit that the two
# are different things — *"Marking a test does not change how it behaves
# when its dependency is missing: every marked test keeps the
# importorskip / skipif guard it already had, so a plain `pytest tests`
# still skips rather than errors."* This file shipped with the marker and
# no guard, so a plain run in a pip-only sandbox failed eleven of its
# thirteen tests on ``ExportUnavailableError`` from ``export_step``
# rather than skipping them. Reported by the UI seat off #309; the same
# gap #288 closed for the weldment sheet, and the guard is spelled the
# way its sibling ``test_step_nx_preflight.py`` spells it.
#
# The other two tests passed, which is worse rather than better: they are
# the export-control ones, and they pass without OCC only because the
# ITAR gate refuses *before* the feature tree is evaluated. That is the
# ordering ``TestExportControlStillComesFirst`` exists to pin, so without
# a guard a no-OCC run reported it as verified while every assertion
# about the rounding itself was failing.
pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required for STEP export')


BOX_VOLUME_MM3 = 65548.256           # 2in x 2in x 1in
FILLET_RADIUS = 3.0 * mm


def _part(name='rounded'):
    return Part(units=UnitSystem(length=inch, angle=degree),
                name=name, material=Material.aluminum())


def box_part(kind=None, size=FILLET_RADIUS, selector='Box.top'):
    part = _part()

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                     (2 * inch, 2 * inch), (0 * inch, 2 * inch)])
        return sk

    part.extrude(sk_, depth=1.0 * inch, name='Box')
    if kind == 'fillet':
        part.fillet(part.named_face(selector), radius=size, name='R1')
    elif kind == 'chamfer':
        part.chamfer(part.named_face(selector), distance=size, name='C1')
    return part


def _entity_count(text: str, name: str) -> int:
    """STEP entities of one type, counted the way the pre-flight does."""
    return len(re.findall(rf'=\s*{name}\s*\(', text))


def _export(part, path):
    from kenforma.export.step import export_step
    return export_step(part, path)


def _read_back(path):
    """(faces, edges, volume_mm3) as a STEP *reader* sees the file.

    Deliberately not the in-memory solid: the question is what a vendor's
    CAD system receives, and the writer is between the two.
    """
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    reader = STEPControl_Reader()
    reader.ReadFile(str(path))
    reader.TransferRoots()
    shape = reader.OneShape()

    counts = []
    for kind in (TopAbs_FACE, TopAbs_EDGE):
        seen, walk = TopTools_IndexedMapOfShape(), TopExp_Explorer(shape, kind)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        counts.append(seen.Size())

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return counts[0], counts[1], props.Mass()


class TestARoundingReachesTheFile:

    def test_a_filleted_part_exports(self, tmp_path):
        path = tmp_path / 'filleted.step'
        result = _export(box_part('fillet'), path)
        assert result.success, result.errors
        assert result.warnings == []
        assert path.exists() and path.stat().st_size > 0

    def test_the_fillet_is_analytic_not_approximated(self, tmp_path):
        """Four cylinders, one per rounded edge.

        A fillet delivered as a spline patch would still import, still
        measure right, and still be the wrong thing to hand a machinist.
        This is the assertion that separates "a file was written" from
        "the round is in it."
        """
        path = tmp_path / 'filleted.step'
        _export(box_part('fillet'), path)
        text = path.read_text(errors='replace', encoding='utf-8')

        assert _entity_count(text, 'CYLINDRICAL_SURFACE') == 4
        assert _entity_count(text, 'PLANE') == 6      # the box's own faces

    def test_a_chamfer_is_planes_and_no_cylinders(self, tmp_path):
        """The other operator, and the check that the one above is not
        just counting whatever a rounded box happens to contain."""
        path = tmp_path / 'chamfered.step'
        _export(box_part('chamfer'), path)
        text = path.read_text(errors='replace', encoding='utf-8')

        assert _entity_count(text, 'CYLINDRICAL_SURFACE') == 0
        assert _entity_count(text, 'PLANE') == 10     # 6 + 4 chamfer faces

    def test_the_round_trip_is_exact(self, tmp_path):
        """Read back from the file, not from the solid that wrote it."""
        plain = tmp_path / 'plain.step'
        rounded = tmp_path / 'rounded.step'
        _export(box_part(), plain)
        _export(box_part('fillet'), rounded)

        assert _read_back(plain) == pytest.approx((6, 12, BOX_VOLUME_MM3),
                                                  rel=1e-9)
        faces, edges, volume = _read_back(rounded)
        assert (faces, edges) == (10, 20)
        # 382.110 mm3 removed by a 3 mm whole-face fillet, as
        # docs/phase-k1-step5-sdf-design.md measures it.
        assert volume == pytest.approx(65166.146, abs=1e-3)
        assert volume < BOX_VOLUME_MM3

    def test_it_passes_the_nx_pre_flight_properties(self, tmp_path):
        """The pre-flight sweep runs over examples/, and no shipped
        example uses a rounding — so a rounded part had never been
        through these checks at all."""
        path = tmp_path / 'filleted.step'
        _export(box_part('fillet'), path)
        text = path.read_text(errors='replace', encoding='utf-8')

        assert _entity_count(text, 'OPEN_SHELL') == 0
        assert _entity_count(text, 'SHELL_BASED_SURFACE_MODEL') == 0
        assert _entity_count(text, 'CLOSED_SHELL') >= 1
        assert _entity_count(text, 'MANIFOLD_SOLID_BREP') >= 1
        assert _entity_count(text, 'ADVANCED_FACE') >= 1


class TestARoundingThatCannotBuildWritesNothing:
    """Andrew's ruling, arriving where it was made for.

    A part exported without a fillet somebody asked for is wrong, and it
    goes to a vendor as wrong. The evaluator raises; these assert that
    the export path carries the refusal all the way out rather than
    turning it back into a warning, and — the part that actually protects
    someone — that it leaves no file behind to be sent.
    """

    UNBUILDABLE = 300.0 * mm      # far larger than the 25.4 mm box

    def test_the_export_does_not_succeed(self, tmp_path):
        result = _export(box_part('fillet', self.UNBUILDABLE),
                         tmp_path / 'bad.step')
        assert not result.success

    def test_no_file_is_written(self, tmp_path):
        """The assertion that matters to a person.

        A partially written .step is indistinguishable from a good one
        until it is opened somewhere else.
        """
        path = tmp_path / 'bad.step'
        _export(box_part('fillet', self.UNBUILDABLE), path)
        assert not path.exists()
        assert list(tmp_path.iterdir()) == []

    def test_the_error_says_which_feature_and_what_to_try(self, tmp_path):
        result = _export(box_part('fillet', self.UNBUILDABLE),
                         tmp_path / 'bad.step')
        joined = '\n'.join(result.errors)
        assert 'R1' in joined
        assert 'Box.top' in joined
        assert 'smaller radius' in joined

    def test_it_is_an_error_and_not_a_warning(self, tmp_path):
        """The whole ruling in one assertion. Before K1 this path
        produced a warning nobody reads and a file that looked
        finished."""
        result = _export(box_part('fillet', self.UNBUILDABLE),
                         tmp_path / 'bad.step')
        assert result.errors
        assert result.warnings == []


class TestExportControlStillComesFirst:
    """A rounding must not be able to answer a question the gate refuses.

    ``StepExporter.export`` runs the classification check before it
    evaluates the feature tree, so an ITAR part is refused for being ITAR
    rather than told which of its features would have failed to build.
    That ordering is easy to lose to a refactor and impossible to notice
    once lost, since both paths simply decline to write a file.
    """

    def _itar(self, radius):
        from kenforma.runner import Classification

        part = box_part('fillet', radius)
        # ``Part.classification`` is read-only — the runner attaches it
        # from the file's ``# Classification:`` header. The exporter reads
        # the backing store when the property is unset, and that is the
        # spelling a directly constructed Part has.
        part._classification = Classification.ITAR
        return part

    def test_an_itar_part_with_a_good_fillet_is_refused(self, tmp_path):
        from kenforma.export.step import ITARViolationError

        with pytest.raises(ITARViolationError):
            _export(self._itar(FILLET_RADIUS), tmp_path / 'itar.step')
        assert not (tmp_path / 'itar.step').exists()

    def test_an_itar_part_with_a_bad_fillet_is_refused_for_being_itar(
            self, tmp_path):
        from kenforma.export.step import ITARViolationError

        with pytest.raises(ITARViolationError) as caught:
            _export(self._itar(300.0 * mm), tmp_path / 'itar.step')
        assert 'ITAR' in str(caught.value)
        assert 'fillet' not in str(caught.value)

    def test_the_override_still_works_on_a_rounded_part(self, tmp_path):
        """A gate that cannot be opened deliberately is a gate people
        route around."""
        from kenforma.export.step import export_step

        path = tmp_path / 'itar.step'
        result = export_step(self._itar(FILLET_RADIUS), path,
                             allow_itar=True)
        assert result.success, result.errors
        assert _entity_count(path.read_text(errors='replace', encoding='utf-8'),
                             'CYLINDRICAL_SURFACE') == 4

    def test_an_unclassified_rounded_part_is_not_gated(self, tmp_path):
        path = tmp_path / 'ok.step'
        assert _export(box_part('fillet'), path).success
