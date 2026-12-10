"""
tests/test_first_hour_path.py
=============================
Wave 219 UI leftover (Decision 4′ 0.1 IN): install → sketch →
boolean → drawing in about an hour.

Pins the path a new user follows, not a second boolean kernel
or a JARVIS redo. DualBrep / CADFS stay parked.

What is in this slice
---------------------
* ``examples/first_hour.kenforma`` builds and teaches
  sketch → extrude → union. Comments do not offer
  ``difference`` or ``intersection`` as a swap on this
  geometry: the boss shares no volume with the pad.
* The pad declares a shop-sheet square size.
* ``docs/first-hour/first_hour.kendraw`` loads that part and
  annotates a ``LinearDimension`` that consumes □.
* ``INSTALL.md`` has Linux venv steps and a Windows note.
* Help → Hour path names the same files.

What is not
-----------
* DualBrep / CADFS (parked).
* ``smooth_union``.
* #1450 JARVIS ``suppress_feature``.
* An OCC HLR render of the teaching sheet (drawings sweep
  stays on ``drawings/``). Consume is pure Python.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

import pytest

from kenforma.drawing import Drawing, PartRef, View
from kenforma.drawing.annotation.dimension import LinearDimension
from kenforma.drawing.sheet import Sheet
from kenforma.geometry._propagation import UNBUILT_FEATURE_KINDS
from kenforma.geometry.dimension import (
    DimensionKind,
    declared_square_for,
    sheet_square_prefix,
)
from kenforma.geometry.presentation_view import SQUARE_PREFIX
from kenforma.runner import KenformaRunner
from kenforma.ui.first_hour import (
    FIRST_HOUR_DOC,
    FIRST_HOUR_DRAWING,
    FIRST_HOUR_EXAMPLE,
    FIRST_HOUR_HTML,
    INSTALL_DOC,
    PARKED_SYSTEMS,
    first_hour_paths,
    repo_root,
)
from kenforma.ui.hour_path import format_tour_script


REPO = repo_root()
PATHS = first_hour_paths(REPO)


def _run_example():
    result = KenformaRunner().run(str(PATHS['example']))
    assert result.errors == [], result.errors
    assert result.part is not None
    return result.part


def _kinds(part):
    return [n.kind for n in part._features if n.kind != 'sketch']


@dataclass
class _View(View):
    """Minimum view — consume only, no OCC."""

    part: object = None
    pos: tuple = (0.0, 0.0)
    scale: float | None = None

    def endpoint(self, geom_ref, at: str = 'center'):
        return (geom_ref, at)


def _linear(drawing, part, from_id, to_id):
    view = _View(part=part)
    drawing.views.append(view)

    class _Face:
        def __init__(self, identifier):
            self.identifier = identifier

    class _Point:
        def __init__(self, identifier):
            self.view = view
            self.geom_ref = _Face(identifier)
            self.at = 'center'

    return LinearDimension(
        from_=_Point(from_id), to_=_Point(to_id), pos=(100.0, 80.0))


class TestTheFirstHourFilesExist:

    def test_the_named_paths_are_the_module_constants(self):
        assert PATHS['doc'] == REPO / FIRST_HOUR_DOC
        assert PATHS['example'] == REPO / FIRST_HOUR_EXAMPLE
        assert PATHS['drawing'] == REPO / FIRST_HOUR_DRAWING
        assert PATHS['install'] == REPO / INSTALL_DOC

    def test_every_named_file_is_on_disk(self):
        for key, path in PATHS.items():
            assert path.is_file(), key


class TestTheExampleTeachesSketchThenUnion:

    def test_the_boss_sits_on_the_named_face(self):
        source = PATHS['example'].read_text(encoding='utf-8')
        assert "part.plane_from_face('Pad.top')" in source
        assert 'SketchPlane(' not in source

    def test_the_taught_tree_is_pad_then_boss_then_union(self):
        part = _run_example()
        assert _kinds(part) == ['extrude', 'extrude', 'union']
        assert part.get_feature('Pad').kind == 'extrude'
        assert part.get_feature('Boss').kind == 'extrude'
        joined = part.get_feature('Joined')
        assert joined.kind == 'union'
        assert joined.params.get('bodies') == ['Pad', 'Boss']

    def test_two_sketches_feed_the_extrudes(self):
        part = _run_example()
        sketches = [n for n in part._features if n.kind == 'sketch']
        assert {s.name for s in sketches} == {'pad_profile', 'boss_profile'}
        assert part.get_feature('Pad').params.get('sketch') == 'pad_profile'
        assert part.get_feature('Boss').params.get('sketch') == 'boss_profile'

    def test_smooth_union_is_still_unbuilt(self):
        assert 'smooth_union' in UNBUILT_FEATURE_KINDS
        source = PATHS['example'].read_text(encoding='utf-8')
        assert 'smooth_union' in source
        assert 'part.smooth_union' not in source


class TestTheExampleDeclaresShopSheetSquare:

    def test_the_pad_declares_square_size(self):
        part = _run_example()
        assert part.named_face('Pad.side_0')
        assert part.named_face('Pad.side_2')
        square = next(d for d in part.dimensions if d.square)
        assert square.kind is DimensionKind.LINEAR
        assert square.square is True
        assert square.face_ids == ('Pad.side_0', 'Pad.side_2')
        assert square.nominal == pytest.approx(40.0)

    def test_thickness_is_declared_on_the_sketch_face(self):
        part = _run_example()
        assert part.named_face('Pad.top')
        assert part.named_face('Pad.bottom')
        thick = next(d for d in part.dimensions if not d.square)
        assert thick.kind is DimensionKind.LINEAR
        assert thick.face_ids == ('Pad.top', 'Pad.bottom')
        assert thick.nominal == pytest.approx(8.0)

    def test_a_linear_on_those_faces_consumes_square(self):
        from kenforma.drawing.annotation.tolerance import BilateralTol

        part = _run_example()
        drawing = Drawing(sheet=Sheet.A())
        drawing.add_part_ref(PartRef(
            path=PATHS['example'], part=part))
        dim = _linear(drawing, part, 'Pad.side_0', 'Pad.side_2')
        drawing.annotate(dim)

        assert declared_square_for(dim, drawing) is True
        assert sheet_square_prefix() == SQUARE_PREFIX
        printed = dim._format_value(40.0, BilateralTol(0.1), drawing=drawing)
        assert printed.startswith(SQUARE_PREFIX)
        assert printed.count(SQUARE_PREFIX) == 1
        assert '40' in printed


class TestTheTeachingSheetIsTheConsume:

    def test_the_sheet_loads_the_first_hour_part(self):
        text = PATHS['drawing'].read_text(encoding='utf-8')
        assert 'first_hour.kenforma' in text
        assert 'load_part' in text
        assert 'LinearDimension' in text
        assert 'Pad.side_0' in text
        assert 'Pad.side_2' in text
        assert 'Pad.top' in text
        assert 'Pad.bottom' in text
        # The sheet consumes; LinearDimension gained no square= field.
        # Comments may name the part's square=True declaration.
        assert 'LinearDimension(' in text
        assert 'square=True,' not in text
        assert 'square=True)' not in text

    def test_the_sheet_is_not_in_the_occ_drawings_sweep(self):
        drawings = REPO / 'drawings'
        assert not (drawings / 'first_hour.kendraw').exists()
        assert PATHS['drawing'].parent == REPO / 'docs' / 'first-hour'


class TestTheInstallDocIsTheLinuxPath:

    def test_linux_uses_a_venv(self):
        text = PATHS['install'].read_text(encoding='utf-8')
        assert 'python3.12-venv' in text
        assert 'python3.12 -m venv .venv' in text
        assert 'source .venv/bin/activate' in text
        assert 'pip install -e ".[ui]"' in text

    def test_windows_is_noted_not_primary(self):
        text = PATHS['install'].read_text(encoding='utf-8')
        assert 'Windows' in text
        assert 'py -3.12 -m venv .venv' in text
        assert 'Activate.ps1' in text
        assert 'PYTHONUTF8=1' in text
        assert 'git checkout v0.1.0' in text

    def test_the_written_path_pins_a_release_tag(self):
        doc = PATHS['doc'].read_text(encoding='utf-8')
        assert 'git checkout v0.1.0' in doc
        assert doc.count('git checkout v0.1.0') >= 2

    def test_it_points_at_the_first_hour_path(self):
        text = PATHS['install'].read_text(encoding='utf-8')
        assert FIRST_HOUR_DOC in text
        assert FIRST_HOUR_EXAMPLE in text
        assert 'Help → Hour path' in text
        assert 'Help → Hour path tour' in text
        assert 'Help → First hour' in text
        assert '### Step 4 — Hour path' in text


class TestTheWrittenPathAndTheInAppSheetAgree:

    def test_the_html_names_the_same_files(self):
        sheet = FIRST_HOUR_HTML
        assert FIRST_HOUR_DOC in sheet
        assert FIRST_HOUR_EXAMPLE in sheet
        assert FIRST_HOUR_DRAWING in sheet
        assert INSTALL_DOC in sheet

    def test_the_html_teaches_udi_and_square(self):
        sheet = FIRST_HOUR_HTML.lower()
        assert 'union' in sheet
        assert 'difference' in sheet
        assert 'intersection' in sheet
        assert 'square=true' in sheet or '□' in FIRST_HOUR_HTML
        assert 'venv' in sheet
        assert 'linux' in sheet
        assert 'windows' in sheet

    def test_the_writeup_is_the_same_hour(self):
        text = PATHS['doc'].read_text(encoding='utf-8')
        assert FIRST_HOUR_EXAMPLE in text
        assert FIRST_HOUR_DRAWING in text or 'first_hour.kendraw' in text
        assert 'python3.12 -m venv .venv' in text
        assert 'part.union' in text
        assert 'square=True' in text
        assert 'Help → Hour path' in text
        assert 'Help → First hour' not in text
        assert 'Help → Hour path tour' not in text


class TestParkedAndOutOfScopeStayOut:

    def test_dualbrep_and_cadfs_stay_parked(self):
        assert PARKED_SYSTEMS == frozenset({'DualBrep', 'CADFS'})
        sources = [
            PATHS['example'].read_text(encoding='utf-8'),
            PATHS['drawing'].read_text(encoding='utf-8'),
            FIRST_HOUR_HTML,
        ]
        for source in sources:
            assert 'import DualBrep' not in source
            assert 'import CADFS' not in source
            assert 'class DualBrep' not in source
            assert 'class CADFS' not in source
            assert 'DualBrep(' not in source
            assert 'CADFS(' not in source

    def test_this_is_not_the_jarvis_leftover(self):
        source = PATHS['example'].read_text(encoding='utf-8')
        assert 'suppress_feature' not in source
        assert 'jarvis' not in source.lower()
        sheet = FIRST_HOUR_HTML.lower()
        assert 'suppress_feature' in sheet
        assert 'different leftover' in sheet
        assert '#1450' in FIRST_HOUR_HTML


# ── Swap suggestions on this geometry ─────────────────────────────────────────

#: Exact teaching comments. A rewrite that brings the swap back,
#: or that drops the measured facts, fails here without OCC.
_HEADER_FACT = (
    "#                 The boss sits on Pad.top and shares no\n"
    "#                 volume with the pad. difference(Pad, Boss)\n"
    "#                 removes no material: the volume stays the\n"
    "#                 pad's (the cut only splits Pad.top).\n"
    "#                 intersection(Pad, Boss) is refused (no\n"
    "#                 solid volume). This file ships the union.\n"
    "#                 smooth_union still refuses.\n"
)
_STEP_FACT = (
    "# difference(Pad, Boss) removes no material: the volume\n"
    "# stays the pad's (the cut only splits Pad.top).\n"
    "# intersection(Pad, Boss) is refused (no solid volume).\n"
    "# This file ships the union so F5 shows one solid.\n"
)

#: What the false comments used to say, in the example and in
#: every writeup that quoted them.
_FALSE_SWAP = (
    'Swap union for',
    'Swap `union`',
    'Swap <code>union</code>',
    'to see the other two',
    'are the other two',
    'Try one:',
    'all three U/D/I ops are real solids',
    'Union, Difference, or Intersection',
    'Difference, or Intersection',
    'Union/Difference/Intersection',
    'U/D/I boolean',
)

_TRY_INSTEAD = re.compile(
    r'try\s+(difference|intersection)\s+instead',
    re.IGNORECASE,
)
_SWAP_FOR = re.compile(
    r'swap\s+union\s+for\b([^\n.]*)',
    re.IGNORECASE,
)

#: A cut that moves the pad by less than this removed no material.
_VOLUME_CHANGE_MM3 = 1.0

_INTERSECTION_REFUSAL = (
    "'Joined': intersection produced no solid volume (0.000000 mm3). "
    "The operands do not overlap, or the operation is empty. "
    "This refuses rather than exporting an empty part."
)


def _quoted_first_hour_texts() -> list[tuple[str, str]]:
    """The example and the writeups that quote its boolean comments."""
    paths = [
        PATHS['example'],
        PATHS['doc'],
        REPO / 'docs' / 'how-the-kernel-works.md',
        REPO / 'kenforma' / 'ui' / 'first_hour.py',
    ]
    return [(str(path.relative_to(REPO)), path.read_text(encoding='utf-8'))
            for path in paths]


def _comment_blocks(source: str) -> list[str]:
    """Consecutive ``#`` lines, joined, code between them splits blocks."""
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in source.splitlines():
        stripped = line.strip()
        if stripped.startswith('#'):
            current.append(stripped.lstrip('#').strip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return [' '.join(block) for block in blocks]


def _suggested_ops(block: str) -> set[str]:
    """Ops a comment tells the reader to use instead of union."""
    ops: set[str] = set()
    for match in _TRY_INSTEAD.finditer(block):
        ops.add(match.group(1).lower())
    for match in _SWAP_FOR.finditer(block):
        tail = match.group(1).lower()
        for op in ('difference', 'intersection'):
            if op in tail:
                ops.add(op)
    return ops


def _named_refused(block: str, op: str) -> bool:
    """True when this comment says ``op`` is refused."""
    for sentence in re.split(r'[.!;]', block):
        low = sentence.lower()
        if op in low and 'refus' in low:
            return True
    return False


def _unqualified_suggestions(source: str, volumes: dict | None) -> list[str]:
    """Suggestions that neither name a refusal nor change the pad volume.

    ``volumes`` maps an op to its result volume in mm³, or ``None``
    when that op is refused. Omit it to require an explicit refusal:
    this geometry's difference does not move the pad, so it cannot
    pass on the volume clause until a measurement says it does.
    """
    problems = []
    for block in _comment_blocks(source):
        for op in sorted(_suggested_ops(block)):
            if _named_refused(block, op):
                continue
            volume = None if volumes is None else volumes.get(op)
            if (volumes is not None and volume is not None
                    and abs(volume - volumes['pad']) > _VOLUME_CHANGE_MM3):
                continue
            problems.append(op)
    return problems


def _swap_union(source: str, op: str) -> str:
    needle = 'part.union('
    assert source.count(needle) == 1
    return source.replace(needle, f'part.{op}(', 1)


def _pad_only(source: str) -> str:
    """The same file with the boss extrude and the union removed."""
    kept = []
    for line in source.splitlines(keepends=True):
        code = line.split('#', 1)[0]
        if 'Boss = part.extrude' in code or 'Joined = part.union' in code:
            continue
        kept.append(line)
    return ''.join(kept)


class TestSwapSuggestionsStayTrue:

    def test_the_example_states_the_measured_facts(self):
        source = PATHS['example'].read_text(encoding='utf-8')
        assert _HEADER_FACT in source
        assert _STEP_FACT in source
        assert 'part.union(' in source
        assert 'part.difference(' not in source
        assert 'part.intersection(' not in source

    def test_quoted_writeups_match_the_example(self):
        for name, text in _quoted_first_hour_texts():
            for phrase in _FALSE_SWAP:
                assert phrase not in text, f'{name} still says {phrase!r}'
            assert 'removes no material' in text, name
            assert 'intersection(Pad, Boss)' in text, name
            assert 'is refused' in text, name

    def test_hour_path_and_tour_do_not_teach_the_swap(self):
        hour_path = (REPO / 'kenforma' / 'ui' / 'hour_path.py').read_text(
            encoding='utf-8')
        script = format_tour_script()
        for phrase in _FALSE_SWAP:
            assert phrase not in hour_path, phrase
            assert phrase not in script, phrase
        assert 'View ▸ Sketch on Plane' not in PATHS['example'].read_text(
            encoding='utf-8')

    def test_a_try_instead_comment_must_name_a_refusal(self):
        """Plain tier: no measured volume, so a suggestion must say refused.

        difference is not a refusal on this file. The occ test is what
        allows a suggestion whose volume actually leaves the pad.
        """
        source = PATHS['example'].read_text(encoding='utf-8')
        assert _unqualified_suggestions(source, None) == []
        for block in _comment_blocks(source):
            assert not _named_refused(block, 'difference')


@pytest.mark.occ
class TestFirstHourBooleanSwaps:

    def test_difference_leaves_the_pad_volume_and_intersection_refuses(self):
        """Ran on pythonocc-core 7.9.0 (OCC.VERSION 7.9.0).

        Union: 19199.999999999996 mm³, 11 faces.
        difference(Pad, Boss): 12799.999999999998 mm³, 7 faces
        (the pad is 12799.999999999996 mm³, 6 faces — the extra
        face is the boss footprint split out of Pad.top).
        intersection(Pad, Boss) raises the refusal below.
        """
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for STEP evaluate')
        from kenforma.export.step import FeatureBuildError, FeatureEvaluator
        from kenforma.units import execute_kenforma_source

        source = PATHS['example'].read_text(encoding='utf-8')

        def evaluate(text):
            part = execute_kenforma_source(text)['part']
            try:
                _compound, solids = FeatureEvaluator(part).evaluate()
            except FeatureBuildError as exc:
                return None, str(exc)
            assert len(solids) == 1
            return _solid_volume_and_faces(solids[0]), None

        union, union_err = evaluate(source)
        difference, diff_err = evaluate(_swap_union(source, 'difference'))
        pad, pad_err = evaluate(_pad_only(source))
        _intersection, inter_err = evaluate(
            _swap_union(source, 'intersection'))

        assert union_err is None and union is not None
        assert diff_err is None and difference is not None
        assert pad_err is None and pad is not None
        assert union == (pytest.approx(19200.0, abs=1e-3), 11)
        assert pad[0] == pytest.approx(12800.0, abs=1e-3)
        assert pad[1] == 6
        # Volume no-op against the pad. The seventh face is the
        # imprint of the boss on Pad.top, not removed material.
        assert difference[0] == pytest.approx(pad[0], abs=1e-6)
        assert difference[1] == 7
        assert abs(union[0] - difference[0]) > _VOLUME_CHANGE_MM3
        assert inter_err == _INTERSECTION_REFUSAL

        volumes = {
            'pad': pad[0],
            'difference': difference[0],
            'intersection': None,
        }
        assert _unqualified_suggestions(source, volumes) == []


def _solid_volume_and_faces(solid) -> tuple[float, int]:
    """Public OCC measure. Not a helper imported from another test."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    faces = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        faces.Add(walk.Current())
        walk.Next()
    return float(props.Mass()), int(faces.Size())
