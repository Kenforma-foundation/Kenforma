"""
tests/test_classification.py
============================
Export control has to reach the objects that gate on it.

Two gaps, both found by the AI seat and both real:

  1. ``export_step`` refused ITAR parts by reading ``part._classification``,
     but nothing outside its own tests ever set that attribute. The runner
     detected the classification and put it on the RunResult; the export
     path is handed the *Part*. So every real export of an ITAR part went
     through ungated, including the UI's Export STEP action.

  2. ``Assembly.classification`` was a filename heuristic: ITAR if any
     inserted file's *name* contained "itar", never reading the
     ``# Classification:`` header. It was wrong in both directions — a
     genuinely controlled part in a plainly-named file read UNCONTROLLED,
     and an uncontrolled part in a file called ``itar_bracket.kenforma``
     read ITAR.

The tests here are written against behaviour a reviewer can check by
hand: run the shipped ITAR example, ask the Part what it is, try to
export it. The OCC half — the export actually refusing — is in
``tests/test_classification_occ.py``.

Run with:
    pytest tests/test_classification.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.assembly import Assembly
from kenforma.part import Part, Material
from kenforma.runner import (
    Classification, KenformaRunner, at_least_as_restrictive,
    detect_classification, most_restrictive, read_classification_header,
)
from kenforma.units import UnitSystem, degree, inch


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'

#: A shipped example that declares ITAR in its header.
ITAR_EXAMPLE = 'nozzle.kenforma'
#: A shipped example that declares UNCONTROLLED.
PLAIN_EXAMPLE = 'bracket.kenforma'


# ── Part files written for the assembly tests ─────────────────────────────────

def _part_source(name: str, classification: str) -> str:
    """A minimal but real .kenforma part with the given header."""
    return f"""# PART: {name}
# Classification: {classification}

from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material

units = UnitSystem('inch', 'degree')
part = Part(name='{name}', units=units, material=Material.aluminum())

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (1 * inch, 0 * inch),
        (1 * inch, 1 * inch),
        (0 * inch, 1 * inch),
    ], name='outline')
    return sk

part.extrude(profile, depth=0.25 * inch, name='Body')
"""


def _write(directory: Path, filename: str, classification: str) -> Path:
    path = directory / filename
    path.write_text(_part_source(path.stem, classification), encoding='utf-8')
    return path


# ── most_restrictive ──────────────────────────────────────────────────────────

class TestMostRestrictive:

    def test_nothing_is_uncontrolled(self):
        assert most_restrictive() == Classification.UNCONTROLLED

    def test_itar_beats_uncontrolled(self):
        assert most_restrictive(Classification.UNCONTROLLED,
                                Classification.ITAR) == Classification.ITAR

    def test_classified_beats_itar(self):
        assert most_restrictive(Classification.ITAR,
                                Classification.CLASSIFIED) == Classification.CLASSIFIED

    def test_order_of_arguments_does_not_matter(self):
        assert most_restrictive(Classification.CLASSIFIED,
                                Classification.UNCONTROLLED) == \
               most_restrictive(Classification.UNCONTROLLED,
                                Classification.CLASSIFIED)

    def test_nones_are_ignored(self):
        assert most_restrictive(None, Classification.ITAR, None) == \
               Classification.ITAR

    def test_all_none_is_uncontrolled(self):
        assert most_restrictive(None, None) == Classification.UNCONTROLLED


class TestAnUnrecognisedLevelIsTreatedAsTheThingToProtect:
    """The ranking helpers fail closed on a value they cannot read.

    Both helpers used to rank an unknown value with
    ``_CLASSIFICATION_RANK.get(c, 0)`` — rank 0, *least* restrictive.
    Every other unknown-value default in the chain goes the other way
    (``collab._cache.is_controlled`` and ``repo_classification`` all
    treat what they do not recognise as controlled), so these two were
    the only pair pointing the wrong way.

    What that cost, before the fix, reproduced against the real
    functions:

      - ``most_restrictive(UNCONTROLLED, 'ITAR CONTROLLED')`` returned
        ``UNCONTROLLED``. The hosted AI tier that used to route that
        value was removed before the public release (2026-09-26).
      - ``check_classification_boundary('ITAR CONTROLLED',
        UNCONTROLLED)`` **allowed** the part into the assembly, because
        ``at_least_as_restrictive`` scored both sides 0.

    No production path reaches either: every caller passes a
    ``Classification``, ``Part.classification`` is a read-only property
    returning the enum, and the collab path converts through
    ``Classification(...)`` or ``repo_classification``, both of which
    raise or coerce first. This is defence in depth, and the tests below
    are what stop the next caller from being the one that isn't.
    """

    # A string that *names* a controlled level is the sharp case: it
    # looks right to a human reading a traceback and is not the enum.
    UNKNOWN = ['ITAR CONTROLLED', 'CLASSIFIED', 'itar', '', 0, [],
               object()]

    @pytest.mark.parametrize('value', UNKNOWN)
    def test_most_restrictive_reports_an_unknown_level_as_classified(
            self, value):
        assert most_restrictive(Classification.UNCONTROLLED, value) == \
               Classification.CLASSIFIED

    @pytest.mark.parametrize('value', UNKNOWN)
    def test_it_wins_from_either_argument_position(self, value):
        # `max` returns the first of equal keys, so the old bug was
        # order-dependent and only one of these two failed.
        assert most_restrictive(value, Classification.UNCONTROLLED) == \
               Classification.CLASSIFIED

    def test_the_result_is_still_a_classification(self):
        """Callers read ``.value`` off it — ``record_repo_classification``
        writes it straight into the cache index."""
        result = most_restrictive(Classification.UNCONTROLLED, 'ITAR')
        assert isinstance(result, Classification)
        assert result.value == 'CLASSIFIED'

    @pytest.mark.parametrize('value', UNKNOWN)
    def test_nothing_clears_an_unknown_floor(self, value):
        for level in Classification:
            assert at_least_as_restrictive(level, value) is False

    @pytest.mark.parametrize('value', UNKNOWN)
    def test_an_unknown_level_clears_nothing(self, value):
        for floor in Classification:
            assert at_least_as_restrictive(value, floor) is False

    def test_the_known_answers_are_unchanged(self):
        C = Classification
        assert at_least_as_restrictive(C.ITAR, C.UNCONTROLLED) is True
        assert at_least_as_restrictive(C.ITAR, C.ITAR) is True
        assert at_least_as_restrictive(C.CLASSIFIED, C.ITAR) is True
        assert at_least_as_restrictive(C.UNCONTROLLED, C.ITAR) is False
        assert at_least_as_restrictive(None, C.ITAR) is False
        assert at_least_as_restrictive(C.ITAR, None) is True

    @pytest.mark.parametrize('value', ['ITAR CONTROLLED', 'CLASSIFIED'])
    def test_the_c1d_boundary_refuses_a_string_level(self, value):
        """The gate this was reachable through, if anything reached it."""
        from kenforma.collab import check_classification_boundary
        from kenforma.collab._errors import ClassificationBoundaryError

        with pytest.raises(ClassificationBoundaryError):
            check_classification_boundary(
                value, Classification.UNCONTROLLED,
                part_description='p.kenforma',
            )

    def test_an_unhashable_value_is_answered_rather_than_raising(self):
        """A dict lookup on a list is a TypeError, and a gate that
        crashes on a bad value is only accidentally safe."""
        assert most_restrictive([], None) == Classification.CLASSIFIED
        assert at_least_as_restrictive({}, Classification.ITAR) is False


class TestDetectionScansTheWholeHeader:
    """The marker is found wherever the header block puts it.

    Detection used to scan a flat first 20 lines, which is shorter than
    the banner header the shipped examples use.
    ``examples/turbopump_impeller.kenforma`` declares ITAR on line 22 and
    was read as UNCONTROLLED by every gate in the system.
    """

    def _banner(self, lines_before: int, classification: str) -> str:
        filler = '\n'.join(f'#   detail line {i}' for i in range(lines_before))
        return (f'# ═══ PART ═══\n{filler}\n'
                f'# Classification: {classification}\n'
                f'# ═══════════\n\npart = None\n')

    @pytest.mark.parametrize('lines_before', [0, 5, 19, 25, 60])
    def test_found_at_any_depth_in_the_header(self, lines_before):
        source = self._banner(lines_before, 'ITAR CONTROLLED')
        assert detect_classification(source) == Classification.ITAR

    def test_the_shipped_example_that_exposed_this(self):
        path = EXAMPLES / 'turbopump_impeller.kenforma'
        source = path.read_text(encoding='utf-8')
        line_no = next(i + 1 for i, line in enumerate(source.splitlines())
                       if 'Classification:' in line)
        assert line_no > 20, 'this example is the regression case for a reason'
        assert detect_classification(source) == Classification.ITAR

    def test_a_marker_below_the_header_but_inside_the_old_window(self):
        """The 20-line floor: strictly wider than before, never narrower."""
        source = ('import kenforma\n' * 3
                  + '# Classification: ITAR CONTROLLED\n')
        assert detect_classification(source) == Classification.ITAR

    def test_a_comment_deep_in_the_code_is_not_a_marker(self):
        """Scanning the header is not scanning the file."""
        source = ('# Classification: UNCONTROLLED\n'
                  + 'part = None\n' * 40
                  + '# Classification: ITAR CONTROLLED\n')
        assert detect_classification(source) == Classification.UNCONTROLLED

    def test_no_header_at_all_is_uncontrolled(self):
        assert detect_classification('part = None\n') == \
               Classification.UNCONTROLLED

    def test_empty_source_is_uncontrolled(self):
        assert detect_classification('') == Classification.UNCONTROLLED


class TestReadClassificationHeader:

    def test_reads_the_header(self, tmp_path):
        path = _write(tmp_path, 'controlled.kenforma', 'ITAR CONTROLLED')
        assert read_classification_header(path) == Classification.ITAR

    def test_missing_file_is_uncontrolled(self, tmp_path):
        assert read_classification_header(tmp_path / 'nope.kenforma') == \
               Classification.UNCONTROLLED

    def test_does_not_execute_the_file(self, tmp_path):
        """A part that cannot build must still declare what it is."""
        path = tmp_path / 'broken.kenforma'
        path.write_text('# Classification: ITAR CONTROLLED\n'
                        'raise RuntimeError("this file does not build")\n', encoding='utf-8')
        assert read_classification_header(path) == Classification.ITAR


# ── Part carries its classification ───────────────────────────────────────────

class TestPartClassification:

    def test_a_bare_part_is_uncontrolled(self):
        part = Part(name='bare', units=UnitSystem('inch', 'degree'),
                    material=Material.aluminum())
        assert part.classification == Classification.UNCONTROLLED

    def test_the_runner_attaches_itar_to_the_part(self):
        """The gap: the answer used to stop at the RunResult."""
        result = KenformaRunner().run(str(EXAMPLES / ITAR_EXAMPLE))
        assert result.classification == Classification.ITAR
        assert result.part is not None
        assert result.part.classification == Classification.ITAR

    def test_the_runner_attaches_uncontrolled_too(self):
        result = KenformaRunner().run(str(EXAMPLES / PLAIN_EXAMPLE))
        assert result.part.classification == Classification.UNCONTROLLED

    def test_the_part_agrees_with_the_run_result(self):
        """Two answers for one question is how they drift apart."""
        for name in (ITAR_EXAMPLE, PLAIN_EXAMPLE):
            result = KenformaRunner().run(str(EXAMPLES / name))
            assert result.part.classification == result.classification, name

    def test_private_alias_still_works(self):
        """`_classification` is the backing store, kept for one release."""
        result = KenformaRunner().run(str(EXAMPLES / ITAR_EXAMPLE))
        assert result.part._classification == Classification.ITAR

    def test_setting_the_private_alias_is_visible_publicly(self):
        """Callers that set it directly — export_step's own tests do."""
        part = Part(name='manual', units=UnitSystem('inch', 'degree'),
                    material=Material.aluminum())
        part._classification = Classification.ITAR
        assert part.classification == Classification.ITAR

    def test_classification_is_read_only(self):
        """A part's control status comes from its file, not its holder."""
        part = Part(name='bare', units=UnitSystem('inch', 'degree'),
                    material=Material.aluminum())
        with pytest.raises(AttributeError):
            part.classification = Classification.UNCONTROLLED


# ── Assembly derives from its parts, not from filenames ───────────────────────

class TestAssemblyClassification:

    def test_empty_assembly_is_uncontrolled(self, tmp_path):
        asm = Assembly(name='empty', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        assert asm.classification == 'UNCONTROLLED'
        assert asm.classification_level == Classification.UNCONTROLLED

    def test_one_itar_part_makes_the_assembly_itar(self, tmp_path):
        _write(tmp_path, 'plain_widget.kenforma', 'UNCONTROLLED')
        _write(tmp_path, 'plain_housing.kenforma', 'ITAR CONTROLLED')

        asm = Assembly(name='mixed', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('plain_widget.kenforma',  name='w')
        asm.insert('plain_housing.kenforma', name='h')

        assert asm.classification == 'ITAR'
        assert asm.classification_level == Classification.ITAR

    def test_neither_filename_mentions_itar(self, tmp_path):
        """The point of the test above: the names carry no signal at all."""
        _write(tmp_path, 'plain_widget.kenforma', 'UNCONTROLLED')
        _write(tmp_path, 'plain_housing.kenforma', 'ITAR CONTROLLED')
        asm = Assembly(name='mixed', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('plain_widget.kenforma',  name='w')
        asm.insert('plain_housing.kenforma', name='h')

        for inst in asm.instances:
            assert 'itar' not in inst.source_path.name.lower()
        assert asm.classification == 'ITAR'

    def test_all_uncontrolled_parts_stay_uncontrolled(self, tmp_path):
        _write(tmp_path, 'a.kenforma', 'UNCONTROLLED')
        _write(tmp_path, 'b.kenforma', 'UNCONTROLLED')
        asm = Assembly(name='plain', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('a.kenforma', name='a')
        asm.insert('b.kenforma', name='b')
        assert asm.classification == 'UNCONTROLLED'

    def test_a_misleadingly_named_file_is_not_itar(self, tmp_path):
        """The old heuristic's exact failure, in the other direction.

        `itar_bracket.kenforma` declares UNCONTROLLED in its header. The
        filename check called that assembly ITAR; the header says it is
        not, and the header is what the export-control decision was
        actually recorded in.
        """
        _write(tmp_path, 'itar_bracket.kenforma', 'UNCONTROLLED')
        asm = Assembly(name='named_badly', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('itar_bracket.kenforma', name='b')

        assert 'itar' in asm.instances[0].source_path.name.lower()
        assert asm.classification == 'UNCONTROLLED'

    def test_classified_outranks_itar(self, tmp_path):
        _write(tmp_path, 'one.kenforma', 'ITAR CONTROLLED')
        _write(tmp_path, 'two.kenforma', 'CLASSIFIED')
        asm = Assembly(name='secret', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('one.kenforma', name='one')
        asm.insert('two.kenforma', name='two')
        assert asm.classification == 'CLASSIFIED'
        assert asm.classification_level == Classification.CLASSIFIED

    def test_a_part_that_fails_to_build_still_declares_itself(self, tmp_path):
        """Detection reads the header; it never needs the file to run."""
        broken = tmp_path / 'broken.kenforma'
        broken.write_text('# Classification: ITAR CONTROLLED\n'
                          'raise RuntimeError("does not build")\n', encoding='utf-8')

        asm = Assembly(name='has_broken', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('broken.kenforma', name='b')

        assert asm.instances[0].part is None      # it did fail
        assert asm.errors                          # and said so
        assert asm.classification == 'ITAR'        # and is still ITAR

    def test_the_string_form_is_the_enum_member_name(self, tmp_path):
        """`Classification[assembly.classification]` round-trips.

        The UI interpolates the string into its status line, so the short
        form has to stay a string; this is the coupling that makes it
        safe to convert back.
        """
        _write(tmp_path, 'c.kenforma', 'ITAR CONTROLLED')
        asm = Assembly(name='rt', units=UnitSystem('inch', 'degree'),
                       base_path=tmp_path)
        asm.insert('c.kenforma', name='c')

        assert Classification[asm.classification] == asm.classification_level

    @pytest.mark.parametrize('level', list(Classification))
    def test_every_member_name_round_trips(self, level):
        assert Classification[level.name] is level


# ── The assembly file's own header counts too ─────────────────────────────────

class TestAssemblyFileHeader:

    def _assembly_source(self, classification: str, member: str) -> str:
        return f"""# ASSEMBLY
# Classification: {classification}

from kenforma.assembly import Assembly
from kenforma.units import UnitSystem

units = UnitSystem('inch', 'degree')
assembly = Assembly(name='asm', units=units)
assembly.insert('{member}', name='m')
"""

    def test_an_itar_assembly_of_plain_parts_is_itar(self, tmp_path):
        _write(tmp_path, 'plain.kenforma', 'UNCONTROLLED')
        asm_path = tmp_path / 'controlled_asm.kenforma'
        asm_path.write_text(self._assembly_source('ITAR CONTROLLED',
                                                  'plain.kenforma'), encoding='utf-8')

        result = KenformaRunner().run(str(asm_path))
        assert result.errors == []
        assert result.classification == Classification.ITAR
        assert result.assembly.classification == 'ITAR'

    def test_a_plain_assembly_of_an_itar_part_is_itar(self, tmp_path):
        """The propagation the runner always meant to do."""
        _write(tmp_path, 'controlled.kenforma', 'ITAR CONTROLLED')
        asm_path = tmp_path / 'plain_asm.kenforma'
        asm_path.write_text(self._assembly_source('UNCONTROLLED',
                                                  'controlled.kenforma'), encoding='utf-8')

        result = KenformaRunner().run(str(asm_path))
        assert result.errors == []
        assert result.classification == Classification.ITAR
        assert result.assembly.classification == 'ITAR'

    def test_a_plain_assembly_of_plain_parts_stays_plain(self, tmp_path):
        _write(tmp_path, 'plain.kenforma', 'UNCONTROLLED')
        asm_path = tmp_path / 'plain_asm.kenforma'
        asm_path.write_text(self._assembly_source('UNCONTROLLED',
                                                  'plain.kenforma'), encoding='utf-8')

        result = KenformaRunner().run(str(asm_path))
        assert result.classification == Classification.UNCONTROLLED
        assert result.assembly.classification == 'UNCONTROLLED'


# ── The shipped examples ──────────────────────────────────────────────────────

class TestShippedExamples:

    @pytest.mark.parametrize('name', ['nozzle.kenforma',
                                      'turbine_vane.kenforma',
                                      'turbopump_impeller.kenforma'])
    def test_the_itar_examples_report_itar(self, name):
        result = KenformaRunner().run(str(EXAMPLES / name))
        assert result.part.classification == Classification.ITAR, name

    def test_every_example_part_agrees_with_its_header(self):
        """No example may disagree with the file it came from."""
        mismatches = []
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            target = result.part if result.part is not None else result.assembly
            if target is None:
                continue
            expected = detect_classification(path.read_text(encoding='utf-8'))
            if result.part is not None:
                actual = result.part.classification
            else:
                actual = result.assembly.classification_level
            # An assembly may be *more* restrictive than its own header,
            # because a part it inserts can be.
            if result.part is not None and actual != expected:
                mismatches.append((path.name, expected, actual))
            elif result.assembly is not None and \
                    most_restrictive(actual, expected) != actual:
                mismatches.append((path.name, expected, actual))
        assert not mismatches, mismatches
