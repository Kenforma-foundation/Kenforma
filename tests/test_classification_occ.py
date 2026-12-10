"""
tests/test_classification_occ.py
================================
The STEP export gate has to actually refuse a controlled part.

``export_step`` has always contained an ITAR check. It read
``part._classification``, which nothing outside its own tests ever set,
so on every real part the attribute was absent, the check was skipped,
and the export went through. The unit tests passed because they set the
attribute by hand — the one path no user takes.

So these tests do not set anything. They run a shipped ITAR example
through the runner exactly as the UI does, hand the resulting Part to
``export_step``, and require it to refuse.

Requires pythonocc-core; skipped where OCC isn't installed.
"""

from __future__ import annotations

from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')


from kenforma.export.step import (
    ITARViolationError, StepExportConfig, export_step,
)
from kenforma.runner import Classification, KenformaRunner


REPO_ROOT = Path(__file__).parent.parent
EXAMPLES = REPO_ROOT / 'examples'


def _run(name: str):
    result = KenformaRunner().run(str(EXAMPLES / name))
    assert result.part is not None, f'{name} did not build'
    return result


class TestItarPartsAreRefused:

    @pytest.mark.parametrize('name', ['nozzle.kenforma',
                                      'turbine_vane.kenforma',
                                      'turbopump_impeller.kenforma'])
    def test_export_refuses_without_an_override(self, name, tmp_path):
        """No attribute set by the test — just run the file and export it."""
        result = _run(name)
        assert result.part.classification == Classification.ITAR

        with pytest.raises(ITARViolationError) as excinfo:
            export_step(result.part, str(tmp_path / 'out.step'))

        assert result.part.name in str(excinfo.value)
        assert 'allow_itar' in str(excinfo.value)

    def test_nothing_is_written_when_the_gate_fires(self, tmp_path):
        out = tmp_path / 'nozzle.step'
        result = _run('nozzle.kenforma')
        with pytest.raises(ITARViolationError):
            export_step(result.part, str(out))
        assert not out.exists(), 'a refused export must leave no file'

    def test_the_override_still_works(self, tmp_path):
        """The gate is a guard rail, not a wall — deliberate export is allowed."""
        out = tmp_path / 'nozzle.step'
        result = _run('nozzle.kenforma')
        export_step(result.part, str(out),
                    config=StepExportConfig(allow_itar=True))
        assert out.exists() and out.stat().st_size > 0


class TestUncontrolledPartsExportNormally:

    def test_a_plain_part_exports(self, tmp_path):
        out = tmp_path / 'bracket.step'
        result = _run('bracket.kenforma')
        assert result.part.classification == Classification.UNCONTROLLED
        export_step(result.part, str(out))
        assert out.exists() and out.stat().st_size > 0

    def test_a_part_built_by_hand_exports(self, tmp_path):
        """A Part that never came from a file has no header, so no gate."""
        from kenforma.part import Part, Material
        from kenforma.units import UnitSystem, inch

        part = Part(name='handmade', units=UnitSystem('inch', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='sk')
        def sk(s):
            s.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                        (1 * inch, 1 * inch), (0 * inch, 1 * inch)],
                       name='outline')
            return s

        part.extrude(sk, depth=0.25 * inch, name='Body')

        out = tmp_path / 'handmade.step'
        export_step(part, str(out))
        assert out.exists()


class TestClassifiedIsGatedToo:
    """CLASSIFIED outranks ITAR; the gate used to test only for ITAR."""

    def test_a_classified_part_is_refused(self, tmp_path):
        from kenforma.part import Part, Material
        from kenforma.units import UnitSystem, inch

        part = Part(name='secret', units=UnitSystem('inch', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane, name='sk')
        def sk(s):
            s.polyline([(0 * inch, 0 * inch), (1 * inch, 0 * inch),
                        (1 * inch, 1 * inch), (0 * inch, 1 * inch)],
                       name='outline')
            return s

        part.extrude(sk, depth=0.25 * inch, name='Body')
        part._classification = Classification.CLASSIFIED

        with pytest.raises(ITARViolationError):
            export_step(part, str(tmp_path / 'secret.step'))
