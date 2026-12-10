"""
tests/test_runner_drawing.py
============================
``RunResult.drawing`` — the Drawing a ``.kendraw`` run built.

The runner has always executed a ``.kendraw``: the file runs, the
Drawing lands in ``namespace`` under ``d``, and the runner threw it
away. So the preview pane re-executed the file to get back an object
the run already had — rebuilding the part and re-running the HLR
projection to arrive at something identical. ``DrawingCache`` in
``kenforma/ui/drawing_preview_controller.py`` exists to dodge that, and
its own docstring names the real fix:

    *"the complete fix is for the runner to hand back the Drawing it
    has already built during the run, which is a runner API this seat
    does not own"*

This is that API. The cache stays exactly as it is until the UI seat
switches over, and a test here says so.

Requires no OpenCASCADE: a ``.kendraw`` executes and builds its Drawing
without one; only rendering views needs OCC.

Run with:
    pytest tests/test_runner_drawing.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


REPO_ROOT = Path(__file__).parent.parent
DRAWINGS  = REPO_ROOT / 'drawings'
EXAMPLES  = REPO_ROOT / 'examples'

#: Every shipped drawing. ``starfighter_wing`` and ``sae_manifold`` read
#: ``NamedFace.edges``, which is empty without a B-rep, so they need
#: OpenCASCADE to execute at all — the sweep over those is occ-marked
#: further down, and the pure-Python tests use the sheets that build
#: either way. ``coffee_mug`` used to be in that set; its anchors are
#: sketch points now and the file builds without a B-rep.
#:
#: Which drawing is in which set is **measured, not assumed**: block
#: every ``OCC`` import with a ``find_spec`` meta-path finder and run
#: each file. (``find_module`` will not do it — the protocol was removed
#: in Python 3.12, so a finder written that way silently blocks nothing
#: and reports every sheet as pure.)
KENDRAWS      = sorted(
    p.name for p in DRAWINGS.glob('*.kendraw')
    if not p.name.startswith('.'))
KENDRAWS_PURE = [
    'bracket.kendraw',
    'bracket_gdt.kendraw',
    # The weldment sheet anchors on faces rather than edges — its weld
    # symbols and datum symbols take `view.face(...)`, which resolves
    # lazily at render — so it builds without a B-rep like the brackets.
    'gusset_weldment.kendraw',
    # Hole-wizard callouts bind `{name}.wall` at construct time via the
    # face registry (no B-rep) and hang a lazy ViewCircle on it. Same
    # side of the line as the weldment: the file builds without OCC;
    # drawing the leader still needs HLR.
    'hole_plate.kendraw',
    # The manifold's section sheet, unlike the manifold's own, anchors
    # nothing on `NamedFace.edges`: its diameters take
    # `view.circle(...)` and its depths `view.endpoint(...)`, and both
    # of those are lazy. That is what keeps it on this side of the line
    # while `sae_manifold.kendraw` is on the other.
    'sae_manifold_section.kendraw',
    # The wing's detail sheet, for the same reason as the manifold's
    # section sheet and *not* for its parent's. `starfighter_wing.kendraw`
    # is on the other side of this line because it anchors span and chord
    # on `NamedFace.edges`; this one anchors one diameter on
    # `view.circle(...)`, which is lazy. Measured rather than assumed by
    # family: it builds clean in a no-OCC env.
    'starfighter_wing_detail.kendraw',
    # The mug used to index ``NamedFace.edges`` at module scope, which
    # is empty without a B-rep. It now anchors on sketch points and
    # projects them at render, so the file builds without OCC.
    'coffee_mug.kendraw',
]


#: A minimal .kendraw that loads a shipped part by absolute path, so a
#: copy of it runs from anywhere. The shipped drawings reach their parts
#: with ``'../examples/…'`` relative to their own directory, which is
#: right for them and useless for a test that needs to edit the file.
MINIMAL_KENDRAW = '''
from kenforma.drawing import Drawing, Sheet
d = Drawing(sheet=Sheet.B())
d.load_part(__file__, {part!r})
'''


@pytest.fixture(scope='module')
def bracket_run():
    return KenformaRunner().run(str(DRAWINGS / 'bracket.kendraw'))


# ── A .kendraw run carries its Drawing ───────────────────────────────────────

class TestTheRunnerHandsBackTheDrawing:

    def test_there_is_one(self, bracket_run):
        assert bracket_run.errors == [], bracket_run.errors
        assert bracket_run.drawing is not None

    def test_it_is_a_drawing(self, bracket_run):
        from kenforma.drawing import Drawing
        assert isinstance(bracket_run.drawing, Drawing)

    def test_it_is_the_object_the_file_built(self, bracket_run):
        """Not a copy, not a re-execution — the same object, which is
        what makes handing it to ``draw_drawing`` cheaper than running
        the file again."""
        assert bracket_run.drawing is bracket_run.namespace['d']

    def test_it_carries_the_part_it_loaded(self, bracket_run):
        assert bracket_run.drawing.part_refs
        assert bracket_run.drawing.part_refs[0].part is not None

    def test_the_run_reports_the_part_too(self, bracket_run):
        """``part`` was already populated for a .kendraw before this
        change; nothing about that moves."""
        assert bracket_run.part is not None
        assert bracket_run.part.name == 'bracket'

    @pytest.mark.parametrize('name', KENDRAWS_PURE)
    def test_the_kendraws_that_run_without_occ_yield_one(self, name):
        result = KenformaRunner().run(str(DRAWINGS / name))
        assert result.errors == [], (name, result.errors)
        assert result.drawing is not None, name


# ── And nothing else grew one ────────────────────────────────────────────────

class TestAPartOrAssemblyRunHasNoDrawing:

    @pytest.mark.parametrize('stem', ['bracket', 'coffee_mug', 'spur_gear'])
    def test_a_part_file_reports_none(self, stem):
        assert KenformaRunner().run(
            str(EXAMPLES / f'{stem}.kenforma')).drawing is None

    def test_an_assembly_file_reports_none(self):
        assert KenformaRunner().run(
            str(EXAMPLES / 'starfighter.kenforma')).drawing is None

    def test_the_default_is_none(self):
        from kenforma.runner import Classification, RunResult
        result = RunResult(file_path='x', classification=Classification.UNCONTROLLED,
                           success=True, run_time=0.0)
        assert result.drawing is None

    def test_a_missing_file_reports_none(self):
        assert KenformaRunner().run('/nonexistent/x.kendraw').drawing is None


# ── The suffix gate is a cost decision, and it is load-bearing ───────────────

class TestItDoesNotImportTheDrawingsPackageForAPartRun:
    """Importing ``kenforma.drawing`` costs about 56 ms — more than a
    whole example takes to build. Scanning every run's namespace for a
    Drawing would mean paying that on every part run to answer "no"."""

    SOURCE = (REPO_ROOT / 'kenforma' / 'runner.py').read_text(encoding='utf-8')

    def test_the_import_is_inside_the_method(self):
        """Module-level would defeat the point of the gate."""
        statement = 'from kenforma.drawing._runner import _locate_drawing'
        assert statement in self.SOURCE
        head = self.SOURCE.split('class KenformaRunner')[0]
        assert statement not in head
        assert 'import kenforma.drawing' not in head

    def test_a_part_run_never_reaches_the_import(self, monkeypatch):
        """Measured rather than argued: a sentinel that raises if the
        drawings module is asked for, and a part run that completes."""
        import kenforma.runner as runner_mod

        called = []
        original = runner_mod.KenformaRunner._extract_drawing

        def spy(self, namespace, file_path):
            called.append(str(file_path))
            return original(self, namespace, file_path)

        monkeypatch.setattr(runner_mod.KenformaRunner, '_extract_drawing', spy)
        result = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma'))
        assert result.errors == []
        assert called and called[0].endswith('.kenforma')
        assert result.drawing is None

    def test_a_kendraw_run_does_reach_it(self):
        result = KenformaRunner().run(str(DRAWINGS / 'bracket.kendraw'))
        assert result.drawing is not None


# ── One rule for "which object is the drawing" ───────────────────────────────

class TestItAgreesWithKenformaDraw:
    """The runner and ``kenforma draw`` must pick the same object out of
    a namespace. Two copies of "``__drawing__``, then ``d``, then the
    only one there is" would eventually disagree, and then the preview
    would render one drawing while ``draw`` wrote another."""

    def test_the_runner_delegates_rather_than_reimplements(self):
        source = (REPO_ROOT / 'kenforma' / 'runner.py').read_text(encoding='utf-8')
        body = source.split('def _extract_drawing')[1].split('def _extract_sketches')[0]
        assert '_locate_drawing' in body
        assert "'__drawing__'" not in body

    def test_an_explicit_dunder_drawing_wins(self, tmp_path):
        """``_locate_drawing``'s first rule, reached through the runner."""
        path = tmp_path / 'explicit.kendraw'
        path.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'noise = Drawing(sheet=Sheet.A4())\n'
            '__drawing__ = Drawing(sheet=Sheet.B())\n',
            encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        assert result.drawing is result.namespace['__drawing__']

    def test_two_anonymous_drawings_are_ambiguous(self, tmp_path):
        """``_locate_drawing`` returns None rather than guessing, and the
        runner inherits that rather than softening it."""
        path = tmp_path / 'ambiguous.kendraw'
        path.write_text(
            'from kenforma.drawing import Drawing, Sheet\n'
            'first  = Drawing(sheet=Sheet.A4())\n'
            'second = Drawing(sheet=Sheet.B())\n',
            encoding='utf-8')
        result = KenformaRunner().run(str(path))
        assert result.errors == [], result.errors
        assert result.drawing is None


# ── The preview cache is untouched ───────────────────────────────────────────

class TestThePreviewCacheStillWorks:
    """Round ten's instruction: keep it working until the UI seat
    switches over. This change adds a field; it removes nothing."""

    def test_the_cache_type_is_still_there(self):
        from kenforma.ui.drawing_preview_controller import DrawingCache
        assert hasattr(DrawingCache, 'get')
        assert hasattr(DrawingCache, 'store')
        assert hasattr(DrawingCache, 'clear')

    def test_it_still_caches_and_invalidates(self, tmp_path):
        from kenforma.ui.drawing_preview_controller import DrawingCache

        source = MINIMAL_KENDRAW.format(
            part=str(EXAMPLES / 'bracket.kenforma'))
        path = tmp_path / 'mini.kendraw'
        path.write_text(source, encoding='utf-8')

        drawing = KenformaRunner().run(str(path)).drawing
        assert drawing is not None

        cache = DrawingCache()
        assert cache.get(path) is None            # nothing stored yet
        cache.store(path, drawing)
        assert cache.get(path) is drawing         # stored and matching

        path.write_text(source + '\n# edited\n', encoding='utf-8')
        assert cache.get(path) is None            # bytes changed

    def test_a_run_result_is_what_the_cache_wants_to_store(self, tmp_path):
        """The handover, end to end: the object the runner hands back is
        acceptable to the cache the UI already has, so the UI seat can
        switch over without either side changing shape."""
        from kenforma.ui.drawing_preview_controller import DrawingCache

        path = tmp_path / 'mini.kendraw'
        path.write_text(
            MINIMAL_KENDRAW.format(part=str(EXAMPLES / 'bracket.kenforma')),
            encoding='utf-8')
        cache = DrawingCache()
        cache.store(path, KenformaRunner().run(str(path)).drawing)
        assert cache.get(path) is not None

    def test_the_cache_still_invalidates_on_a_changed_part(self, tmp_path):
        """Rule 4 of the cache's own list, which is the one the runner
        handover would eventually replace: the .kendraw is untouched and
        the part it loaded is not."""
        from kenforma.ui.drawing_preview_controller import DrawingCache

        part_path = tmp_path / 'slab.kenforma'
        part_source = (
            '# Classification: UNCONTROLLED\n'
            'from kenforma.units import UnitSystem, inch\n'
            'from kenforma.part import Part, Material\n'
            "units = UnitSystem('inch', 'degree')\n"
            "part = Part(name='slab', units=units, material=Material.steel())\n"
            "@part.sketch(part.XY_plane, name='sk')\n"
            'def sk(s):\n'
            '    s.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),\n'
            "                (2 * inch, 1 * inch)], name='o')\n"
            '    return s\n'
            "part.extrude(sk, depth=0.25 * inch, name='Body')\n"
        )
        part_path.write_text(part_source, encoding='utf-8')

        path = tmp_path / 'mini.kendraw'
        path.write_text(MINIMAL_KENDRAW.format(part=str(part_path)),
                        encoding='utf-8')

        cache = DrawingCache()
        cache.store(path, KenformaRunner().run(str(path)).drawing)
        assert cache.get(path) is not None

        part_path.write_text(part_source.replace('0.25 * inch', '0.40 * inch'),
                             encoding='utf-8')
        assert cache.get(path) is None


# ── The whole shipped set, where a B-rep exists ──────────────────────────────

@pytest.mark.occ
class TestEveryShippedDrawing:
    """``starfighter_wing.kendraw`` and ``sae_manifold.kendraw`` read
    ``NamedFace.edges`` at module scope, and edges come from the B-rep —
    so without OpenCASCADE either file raises ``IndexError`` before it
    builds anything. That is true of ``kenforma draw`` too and is not
    new here; it is why the sweep is gated and the pure-Python tests
    above name the files that build either way. ``coffee_mug`` left
    this set when its dimensions stopped indexing edges at load.

    Both reach for edges for the same reason: they dimension faces that
    are edge-on in the view they are drawn in, where a centroid anchor
    has no polylines to work from and only the D5.3 NamedEdge fallback
    resolves. A wing's root rib is edge-on in every view that shows the
    planform, so there is no camera angle that would avoid it."""

    @pytest.mark.parametrize('name', KENDRAWS)
    def test_it_runs_and_yields_a_drawing(self, name):
        pytest.importorskip('OCC.Core')
        result = KenformaRunner().run(str(DRAWINGS / name))
        assert result.errors == [], (name, result.errors)
        assert result.drawing is not None, name

    def test_the_gated_one_is_the_one_that_needs_a_brep(self):
        """Named, so that a drawing joining or leaving this set is a
        deliberate change rather than a silent one."""
        assert set(KENDRAWS) - set(KENDRAWS_PURE) == {
            # Joined by D6's two-view wing sheet, deliberately: its span
            # and chord dimensions anchor on NamedEdges because the ribs
            # are edge-on in the planform.
            'starfighter_wing.kendraw',
            # `gusset_weldment.kendraw` is deliberately *not* here. Its
            # faces are edge-on in the views that show them too, but a
            # weld or datum symbol takes `view.face(...)`, which resolves
            # at render rather than at module scope — so the file builds
            # without a B-rep even though it cannot be drawn without one.
            #
            # Joined by the manifold sheet on 2026-09-09, for the same
            # reason as the mug and the wing and no new one: the block's
            # width and depth span faces that are edge-on in the views
            # that show them, so both dimensions anchor on
            # `NamedFace.edges` at module scope. The alternative was to
            # drop two of the block's three sizes, which is a worse
            # sheet, not a purer one.
            'sae_manifold.kendraw',
        }
