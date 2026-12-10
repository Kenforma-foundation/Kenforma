"""
tests/test_step_nx_preflight.py
===============================
Everything about a STEP export that a machine can check, so the NX
session only has to look at what it cannot.

Why this exists
---------------
`docs/step_round1_checklist.md` is a manual procedure: open eight parts
in NX and tick boxes. It has never been run — ROADMAP has carried it as
the last big unverified item — and it is expensive, because it needs a
licensed CAD seat and a person.

Most of what it asks, though, is not a judgement call. "Does the header
declare a unit", "is the solid a closed shell", "is an ITAR part refused"
are yes/no questions about the bytes on disk, and a machine should answer
them before anybody opens NX. What is left for the human is the part that
genuinely needs eyes: does the geometry look right, are the named faces
where they should be, does a 4-inch dimension measure 4 inches.

So this file is the pre-flight. Everything here failing means NX will
reject or misread the file; everything here passing means the manual
checklist starts from a file that is at least structurally sound.

What is checked, and what NX does with it
-----------------------------------------
- **Schema.** AP203 or AP214. A reader that does not recognise the schema
  will not open the file at all.
- **Length unit declared, and metric.** NX auto-detects from the header.
  A file with no LENGTH_UNIT imports at an arbitrary scale.
- **Unit and geometry agree.** The declared unit is checked against the
  part's own `bbox_si()`. This is the check that catches the classic
  disaster: geometry written in metres with a header saying millimetres,
  which imports as a model 1000x too small and looks plausible until
  somebody measures it.
- **Closed shells, no open ones.** An OPEN_SHELL or a
  SHELL_BASED_SURFACE_MODEL imports as a sheet body, not a solid. NX will
  open it and it will be useless for anything downstream — no mass
  properties, no boolean, no machining.
- **The ITAR gate.** Every ITAR-classified example must be refused
  without `allow_itar=True`, and must export with it. A gate that fails
  open is worse than no gate.

Marked `occ`: exporting STEP needs pythonocc-core.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required to export STEP')

from kenforma.runner import (                                   # noqa: E402
    KenformaRunner, Classification, read_classification_header,
)
from kenforma.export.step import export_step                    # noqa: E402


REPO_ROOT    = Path(__file__).parent.parent
EXAMPLES_DIR = REPO_ROOT / 'examples'
EXAMPLE_FILES = sorted(EXAMPLES_DIR.glob('*.kenforma'))

#: The count at the time of writing; the guard asserts "no fewer".
SHIPPED_EXAMPLE_COUNT = 27

#: Schemas a STEP reader is expected to know. AP214 is what OCC writes.
ACCEPTED_SCHEMAS = ('AUTOMOTIVE_DESIGN', 'CONFIG_CONTROL_DESIGN', 'AP203')

#: Metric SI length prefixes STEP may declare. An imperial or absent unit
#: is a finding, not a preference: kenforma is SI internally.
METRIC_PREFIX_TO_MM = {
    'MILLI': 1.0,
    'CENTI': 10.0,
    '':      1000.0,      # bare METRE
    '$':     1000.0,      # STEP's "no prefix"
}

_LENGTH_UNIT = re.compile(
    r'LENGTH_UNIT\(\)[^;]*?SI_UNIT\s*\(\s*\.?([A-Z$]*)\.?\s*,\s*\.([A-Z]+)\.\s*\)',
    re.DOTALL,
)
_CARTESIAN = re.compile(
    r"(#\d+)\s*=\s*CARTESIAN_POINT\s*\(\s*'[^']*'\s*,\s*\(([^)]*)\)\s*\)"
)
_VERTEX_POINT = re.compile(r"VERTEX_POINT\s*\(\s*'[^']*'\s*,\s*(#\d+)\s*\)")


def _entity_count(text: str, name: str) -> int:
    """How many times an entity type appears. Word-bounded, because
    CLOSED_SHELL is a substring of nothing but OPEN_SHELL is a substring
    of nothing either — the boundary keeps it honest anyway."""
    return len(re.findall(rf'\b{name}\b', text))


def _declared_mm_per_unit(text: str) -> float:
    """Millimetres per model unit, from the header. Fails the test if the
    file declares no length unit or a non-metric one."""
    m = _LENGTH_UNIT.search(text)
    assert m, 'no LENGTH_UNIT in the STEP header — NX imports at an arbitrary scale'
    prefix, unit = m.group(1), m.group(2)
    assert unit == 'METRE', f'length unit is {unit!r}, not METRE'
    assert prefix in METRIC_PREFIX_TO_MM, f'unhandled SI prefix {prefix!r}'
    return METRIC_PREFIX_TO_MM[prefix]


def _max_abs_vertex_coordinate(text: str) -> float:
    """The largest absolute coordinate among the B-rep's VERTEX_POINTs.

    Vertices, not every CARTESIAN_POINT, and the difference matters. A
    STEP file is full of points that are not on the solid: every
    AXIS2_PLACEMENT_3D carries an origin, and a placement origin
    legitimately sits wherever the local frame was defined.
    coffee_mug.kenforma has two of them at z = -609.6 mm — exactly -24
    inches, a revolve axis frame — while the mug itself is 101.6 mm tall.
    Measuring all points called that a 6x scale error; measuring vertices
    puts it at 1.00.

    Across the 21 shipped examples that export, the vertex measure agrees
    with `bbox_si()` to within 10%: 1.00 for twenty of them, and 0.90 for
    volute_casing, whose extreme lies on a smooth surface rather than at
    a vertex. That is the expected shape of the exception, and the band
    below has room for it.
    """
    points = {eid: body for eid, body in _CARTESIAN.findall(text)}
    best = 0.0
    for vertex_id in _VERTEX_POINT.findall(text):
        body = points.get(vertex_id)
        if body is None:
            continue
        for token in body.split(','):
            token = token.strip()
            if not token:
                continue
            try:
                best = max(best, abs(float(token)))
            except ValueError:
                pass
    return best


def _parts_and_assemblies():
    """(path, part-or-None) for every example, built once per session."""
    for path in EXAMPLE_FILES:
        result = KenformaRunner().run(str(path))
        yield path, (result.part if result.errors == [] else None)


@pytest.fixture(scope='module')
def exported(tmp_path_factory):
    """{stem: (path, part, step_text)} for every example that is a Part.

    Assemblies are skipped here: export_step takes a Part. Five of the
    shipped examples are assemblies, and their STEP path is a separate
    concern.
    """
    out_dir = tmp_path_factory.mktemp('nx_preflight')
    built = {}
    for path, part in _parts_and_assemblies():
        if part is None:
            continue
        step_path = out_dir / f'{path.stem}.step'
        result = export_step(part, step_path, allow_itar=True)
        built[path.stem] = (path, part, result, step_path)
    return built


#: Examples that produce a Part, resolved at import so the parametrize
#: ids are stable. Assemblies and any example that fails to build are
#: covered by tests/test_examples_sweep.py, not here.
def _part_example_stems():
    stems = []
    for path in EXAMPLE_FILES:
        try:
            result = KenformaRunner().run(str(path))
        except Exception:
            continue
        if result.part is not None:
            stems.append(path.stem)
    return stems


PART_STEMS = _part_example_stems()

ITAR_STEMS = [
    p.stem for p in EXAMPLE_FILES
    if read_classification_header(p) is Classification.ITAR
]


# ── Guards on the sweep itself ───────────────────────────────────────────────

def test_examples_directory_is_populated():
    assert EXAMPLES_DIR.is_dir(), f'examples dir missing: {EXAMPLES_DIR}'
    assert len(EXAMPLE_FILES) >= SHIPPED_EXAMPLE_COUNT, (
        f'expected at least {SHIPPED_EXAMPLE_COUNT} examples, '
        f'found {len(EXAMPLE_FILES)}'
    )


def test_some_examples_export_as_parts():
    """Guard against a sweep that passes because it found nothing."""
    assert len(PART_STEMS) >= 20, (
        f'only {len(PART_STEMS)} examples produced a Part; the sweep would '
        f'be nearly empty'
    )


def test_the_itar_set_is_not_empty():
    """If this is ever empty, the gate below is asserting nothing."""
    assert ITAR_STEMS, (
        'no shipped example is ITAR-classified, so the export gate is '
        'untested by this file'
    )


# ── Per-example structural checks ────────────────────────────────────────────

# Module fixture `exported` builds every example; first case pays (~115s+).
# The 300s occ default is too tight on a slow runner (#3679).
@pytest.mark.timeout(900)
@pytest.mark.parametrize('stem', PART_STEMS)
class TestEveryExportIsImportable:

    def test_export_succeeds(self, exported, stem):
        _path, _part, result, step_path = exported[stem]
        assert result.success, f'{stem}: export failed: {result.errors}'
        assert step_path.exists(), f'{stem}: no file written'
        assert step_path.stat().st_size > 0, f'{stem}: empty file'

    def test_schema_is_one_a_reader_knows(self, exported, stem):
        _p, _part, _r, step_path = exported[stem]
        text = step_path.read_text(errors='replace', encoding='utf-8')
        m = re.search(r'FILE_SCHEMA\s*\(\s*\(\s*\'([^\']+)\'', text)
        assert m, f'{stem}: no FILE_SCHEMA in the header'
        schema = m.group(1)
        assert any(s in schema for s in ACCEPTED_SCHEMAS), (
            f'{stem}: schema {schema!r} is not one NX is expected to read'
        )

    def test_declares_a_metric_length_unit(self, exported, stem):
        _p, _part, _r, step_path = exported[stem]
        _declared_mm_per_unit(step_path.read_text(errors='replace', encoding='utf-8'))

    def test_the_geometry_matches_the_declared_unit(self, exported, stem):
        """The classic import disaster, caught before NX sees it.

        A file whose geometry is in metres but whose header says
        millimetres imports 1000x too small and looks entirely plausible
        until somebody measures a hole. Comparing the file's largest
        coordinate against the part's own bbox is the cheapest way to
        catch a scale error of that size.
        """
        _p, part, _r, step_path = exported[stem]
        text = step_path.read_text(errors='replace', encoding='utf-8')
        mm_per_unit = _declared_mm_per_unit(text)

        lo, hi = part.bbox_si()
        expected_mm = max(abs(v) for v in (*lo, *hi)) * 1000.0
        actual_mm = _max_abs_vertex_coordinate(text) * mm_per_unit

        if expected_mm == 0.0:
            pytest.skip(f'{stem}: degenerate bbox, nothing to scale-check')

        ratio = actual_mm / expected_mm
        # The observed spread across the shipped examples is 0.90 to
        # 1.00, so this band has better than 40% headroom either side. It
        # is aimed at unit errors, which are factors of 10, 25.4 or 1000
        # — nothing subtle — and would catch anything off by 2x.
        assert 0.5 <= ratio <= 2.0, (
            f'{stem}: geometry and declared unit disagree. Header says '
            f'{mm_per_unit} mm per unit, so the largest vertex sits at '
            f'{actual_mm:.3f} mm, but the part bbox is {expected_mm:.3f} mm '
            f'(ratio {ratio:.4g}). A ratio near 1000, 25.4 or 0.001 means '
            f'the header and the geometry are in different units.'
        )

    def test_is_a_closed_solid(self, exported, stem):
        """An open shell imports as a sheet body: no mass properties, no
        booleans, no machining. NX will open it and it will be useless."""
        _p, _part, _r, step_path = exported[stem]
        text = step_path.read_text(errors='replace', encoding='utf-8')

        n_open = _entity_count(text, 'OPEN_SHELL')
        n_ssm = _entity_count(text, 'SHELL_BASED_SURFACE_MODEL')
        n_closed = _entity_count(text, 'CLOSED_SHELL')
        n_brep = _entity_count(text, 'MANIFOLD_SOLID_BREP')

        assert n_open == 0, (
            f'{stem}: {n_open} OPEN_SHELL — imports as a sheet body'
        )
        assert n_ssm == 0, (
            f'{stem}: {n_ssm} SHELL_BASED_SURFACE_MODEL — surface model, '
            f'not a solid'
        )
        assert n_closed >= 1, f'{stem}: no CLOSED_SHELL'
        assert n_brep >= 1, f'{stem}: no MANIFOLD_SOLID_BREP'

    def test_has_faces(self, exported, stem):
        """A structurally valid file with no faces is an empty model."""
        _p, _part, _r, step_path = exported[stem]
        text = step_path.read_text(errors='replace', encoding='utf-8')
        assert _entity_count(text, 'ADVANCED_FACE') >= 1, (
            f'{stem}: no ADVANCED_FACE — the export produced no geometry'
        )


# ── The classification gate ──────────────────────────────────────────────────

class TestTheITARGateHolds:
    """A gate that fails open is worse than no gate."""

    @pytest.mark.parametrize('stem', ITAR_STEMS)
    def test_itar_export_is_refused_by_default(self, stem, tmp_path):
        from kenforma.export.step import ITARViolationError

        result = KenformaRunner().run(str(EXAMPLES_DIR / f'{stem}.kenforma'))
        assert result.part is not None, f'{stem} did not build'
        assert result.part.classification is Classification.ITAR, (
            f'{stem} declares ITAR in its header but the built Part says '
            f'{result.part.classification.name}'
        )

        with pytest.raises(ITARViolationError):
            export_step(result.part, tmp_path / f'{stem}.step')

        assert not (tmp_path / f'{stem}.step').exists(), (
            f'{stem}: refused, but a file was written anyway'
        )

    @pytest.mark.parametrize('stem', ITAR_STEMS)
    def test_itar_export_succeeds_when_explicitly_allowed(self, stem, tmp_path):
        """The gate must be a gate, not a wall: the deliberate path works."""
        result = KenformaRunner().run(str(EXAMPLES_DIR / f'{stem}.kenforma'))
        out = tmp_path / f'{stem}.step'
        export_result = export_step(result.part, out, allow_itar=True)
        assert export_result.success, export_result.errors
        assert out.stat().st_size > 0

    def test_an_uncontrolled_part_is_not_gated(self, tmp_path):
        """The gate must not refuse what it should pass."""
        result = KenformaRunner().run(str(EXAMPLES_DIR / 'bracket.kenforma'))
        assert result.part.classification is Classification.UNCONTROLLED
        out = tmp_path / 'bracket.step'
        assert export_step(result.part, out).success
