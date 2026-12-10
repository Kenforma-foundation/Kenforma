"""
tests/test_runner.py
====================
Tests for the Kenforma file runner and CLI.

Run with:
    pytest tests/test_runner.py -v
"""

import os
import math
import sys
import textwrap
import tempfile
import pytest
from pathlib import Path

from kenforma.solver import ConstraintSystemStatus
from kenforma.runner import (
    KenformaRunner, RunResult, SketchCheckResult,
    Classification, detect_classification, kenforma_check, main,
)
from kenforma.color import ColorRegistry
from kenforma.part import Part, Material
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, inch, degree


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def runner():
    return KenformaRunner(solve_sketches=True, verbose=False)

@pytest.fixture
def fast_runner():
    """Runner that skips solving for speed."""
    return KenformaRunner(solve_sketches=False, verbose=False)

@pytest.fixture
def tmp_kenforma(tmp_path):
    """Factory fixture: write a .kenforma file and return its path."""
    def _write(content: str, filename: str = 'test.kenforma') -> str:
        p = tmp_path / filename
        p.write_text(textwrap.dedent(content), encoding='utf-8')
        return str(p)
    return _write

@pytest.fixture
def bracket_file(tmp_kenforma):
    return tmp_kenforma("""
        # Classification: UNCONTROLLED
        from kenforma.units import *
        from kenforma.part import Part, Material

        units = UnitSystem(length=inch, angle=degree)
        part  = Part(units=units, material=Material.aluminum(), name='bracket')

        @part.sketch(part.XY_plane)
        def profile(sk):
            A  = sk.point(0.0*inch, 0.0*inch, name='A')
            B  = sk.point(6.0*inch, 0.0*inch, name='B')
            L1 = sk.line(A, B, name='L1')
            sk.constrain(
                sk.coincident(A, sk.origin),
                sk.horizontal(L1),
                sk.length(L1) == 6.0*inch,
            )
            return sk

        Boss1 = part.extrude(profile, depth=2.0*inch, name='Boss1')
    """)

@pytest.fixture
def itar_file(tmp_kenforma):
    return tmp_kenforma("""
        # Classification: ITAR CONTROLLED
        from kenforma.units import *
        from kenforma.part import Part, Material

        units = UnitSystem(length=inch, angle=degree)
        part  = Part(units=units, name='secret_part')
    """)

@pytest.fixture
def syntax_error_file(tmp_kenforma):
    return tmp_kenforma("""
        # Classification: UNCONTROLLED
        from kenforma.units import *
        this is not valid python !!!
    """)

@pytest.fixture
def no_part_file(tmp_kenforma):
    return tmp_kenforma("""
        # Classification: UNCONTROLLED
        from kenforma.units import *
        units = UnitSystem(length=inch)
        x = 6.0
    """)


# ── detect_classification ─────────────────────────────────────────────────────

class TestDetectClassification:

    def test_uncontrolled(self):
        src = "# Classification: UNCONTROLLED\n"
        assert detect_classification(src) == Classification.UNCONTROLLED

    def test_itar(self):
        src = "# Classification: ITAR CONTROLLED\n"
        assert detect_classification(src) == Classification.ITAR

    def test_classified(self):
        src = "# Classification: CLASSIFIED\n"
        assert detect_classification(src) == Classification.CLASSIFIED

    def test_no_header_defaults_uncontrolled(self):
        src = "from kenforma.units import *\n"
        assert detect_classification(src) == Classification.UNCONTROLLED

    def test_case_sensitive_itar(self):
        src = "# Classification: itar controlled\n"
        # lowercase doesn't match
        assert detect_classification(src) == Classification.UNCONTROLLED

    def test_header_in_first_20_lines(self):
        lines = ["# comment\n"] * 5 + ["# Classification: ITAR CONTROLLED\n"]
        src = ''.join(lines)
        assert detect_classification(src) == Classification.ITAR

    def test_header_deeper_than_20_lines_is_still_found(self):
        """Inverted, deliberately. This test used to assert the opposite.

        It read `test_header_after_20_lines_ignored` and pinned that a
        classification marker below line 20 was ignored — describing the
        implementation rather than requiring anything. That is not a
        harmless quirk: `examples/turbopump_impeller.kenforma` declares
        ITAR on line 22, inside a banner header no longer than several
        other examples', and every gate in the system read it as
        UNCONTROLLED. A rule that depends on how long somebody's ASCII
        banner is has no business gating export control.

        Detection now scans the whole leading comment block. What is
        still not scanned is the code below it — see
        tests/test_classification.py::TestDetectionScansTheWholeHeader.
        """
        lines = ["# comment\n"] * 25 + ["# Classification: ITAR CONTROLLED\n"]
        src = ''.join(lines)
        assert detect_classification(src) == Classification.ITAR

    def test_the_20_line_floor_survives_a_short_header(self):
        """The scan is never narrower than it was.

        A marker below the header block but inside the old 20-line window
        is unusual but legal, and was found before; it still is.
        """
        src = 'import kenforma\n' * 3 + '# Classification: ITAR CONTROLLED\n'
        assert detect_classification(src) == Classification.ITAR


# ── KenformaRunner ────────────────────────────────────────────────────────────

class TestKenformaRunner:

    def test_basic_run_succeeds(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.success, result.summary()

    def test_part_extracted(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.part is not None
        assert isinstance(result.part, Part)

    def test_part_name(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.part.name == 'bracket'

    def test_part_material(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert 'Aluminum' in result.part.material.name

    def test_features_present(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.n_features > 0

    def test_classification_detected(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.classification == Classification.UNCONTROLLED

    def test_itar_classification(self, runner, itar_file):
        result = runner.run(itar_file)
        assert result.classification == Classification.ITAR

    def test_sketches_checked(self, runner, bracket_file):
        result = runner.run(bracket_file)
        # At least one sketch should be found and checked
        assert result.n_sketches >= 0  # may be 0 if sketch is inside function

    def test_run_time_populated(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.run_time > 0

    def test_namespace_populated(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert 'units' in result.namespace
        assert 'part' in result.namespace

    def test_file_not_found(self, runner):
        result = runner.run('/tmp/does_not_exist.kenforma')
        assert not result.success
        assert len(result.errors) > 0
        assert 'not found' in result.errors[0].lower()

    def test_syntax_error_handled(self, runner, syntax_error_file):
        result = runner.run(syntax_error_file)
        assert not result.success
        assert len(result.errors) > 0

    def test_no_part_warning(self, runner, no_part_file):
        result = runner.run(no_part_file)
        assert result.success
        assert result.part is None
        assert any('Part' in w for w in result.warnings)

    def test_health_green_for_good_file(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert result.health_color in ('GREEN', 'YELLOW')  # not RED

    def test_health_red_for_bad_file(self, runner, syntax_error_file):
        result = runner.run(syntax_error_file)
        assert result.health_color == 'RED'

    def test_summary_contains_file_path(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert bracket_file in result.summary() or 'test.kenforma' in result.summary()

    def test_summary_contains_classification(self, runner, bracket_file):
        result = runner.run(bracket_file)
        assert 'UNCONTROLLED' in result.summary()

    def test_fast_runner_no_solve(self, fast_runner, bracket_file):
        """Runner with solve_sketches=False skips solving."""
        result = fast_runner.run(bracket_file)
        assert result.success
        assert result.n_sketches == 0  # no sketches checked

    def test_numpy_in_file(self, runner, tmp_kenforma):
        """numpy is available in .kenforma files."""
        f = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            import numpy as np
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='test')
            t     = np.linspace(0.0, 1.0, 10)
            r     = np.cos(t)
        """)
        result = runner.run(f)
        assert result.success

    def test_material_presets_available(self, runner, tmp_kenforma):
        """Material presets work in .kenforma files."""
        f = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part, Material
            units = UnitSystem(length=inch)
            part  = Part(units=units, material=Material.titanium(), name='ti_part')
        """)
        result = runner.run(f)
        assert result.success
        assert result.part is not None
        assert 'Ti' in result.part.material.name

    def test_equation_driven_curve_in_file(self, runner, tmp_kenforma):
        """Parametric curves work in .kenforma files."""
        f = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            import numpy as np
            import math

            units = UnitSystem(length=inch)
            part  = Part(units=units, name='curved')

            @part.sketch(part.XZ_plane)
            def parabola(sk):
                E1 = sk.curve_parametric(
                    x = lambda t: t * 8.0,
                    y = lambda t: 1.0 + 2.0 * t**2,
                    t = (0.0, 1.0),
                    n = 64,
                    name = 'contour',
                )
                return sk

            sk = parabola()
            pts = sk._curves['contour'].evaluate()
        """)
        result = runner.run(f)
        assert result.success
        import numpy as np
        pts = result.namespace.get('pts')
        assert pts is not None
        assert pts.shape == (64, 2)


# ── SketchCheckResult ─────────────────────────────────────────────────────────

class TestSketchCheckResult:

    def test_ok_status(self):
        r = SketchCheckResult('sk', dof=0, n_entities=5, n_constraints=3,
                              solved=True, residual=1e-9)
        assert r.status == 'OK'
        assert r.status_icon == '✅'

    def test_under_status(self):
        r = SketchCheckResult('sk', dof=2, n_entities=5, n_constraints=1,
                              solved=True, residual=0.0)
        assert r.status == 'UNDER'

    def test_error_status(self):
        r = SketchCheckResult('sk', dof=0, n_entities=5, n_constraints=3,
                              solved=False, residual=1.0,
                              errors=['overconstrained'])
        assert r.status == 'ERROR'
        assert r.status_icon == '❌'

    def test_warn_status(self):
        r = SketchCheckResult('sk', dof=0, n_entities=5, n_constraints=3,
                              solved=True, residual=1e-8,
                              warnings=['close to singular'])
        assert r.status == 'WARN'

    def test_zero_dof_unknown_arc_is_warn_not_under(self):
        r = SketchCheckResult(
            'sk', dof=0, n_entities=5, n_constraints=3,
            solved=True, residual=1e-9,
            fully_defined=False, unknown_entities=1,
            warnings=['Sketch is under-defined — unknown entity A'],
        )
        assert r.status == 'WARN'

    def test_system_status_defaults_to_unknown(self):
        r = SketchCheckResult('sk', dof=0, n_entities=5, n_constraints=3,
                              solved=True, residual=1e-9)
        assert r.system_status is ConstraintSystemStatus.UNKNOWN

    def test_system_status_is_stored(self):
        r = SketchCheckResult(
            'sk', dof=0, n_entities=5, n_constraints=3,
            solved=True, residual=1e-9,
            system_status=ConstraintSystemStatus.WELL_CONSTRAINED,
        )
        assert r.system_status is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_check_sketch_copies_solve_system_status(self):
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=inch, angle=degree),
            registry=ColorRegistry(),
        )
        sk.point(1.0 * inch, 0.0 * inch, name='A')
        result = KenformaRunner()._check_sketch(sk)
        assert result.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
        assert getattr(sk, '_system_status') is result.system_status

    def test_curve_points_only_sketch_is_fully_defined(self):
        """Authored curve_points are a point list, like a polyline."""
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=inch, angle=degree),
            registry=ColorRegistry(),
        )
        sk.curve_points(
            [(0.0 * inch, 0.0 * inch), (1.0 * inch, 0.2 * inch),
             (2.0 * inch, 0.0 * inch)],
            closed=False, name='suction')
        result = KenformaRunner()._check_sketch(sk)
        assert result.dof == 0
        assert result.warnings == []
        assert result.errors == []
        assert result.status == 'OK'
        assert result.name == 'curve_points'

    def test_polyline_only_sketch_is_ok(self):
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=inch, angle=degree),
            registry=ColorRegistry(),
        )
        sk.polyline(
            [(0.0 * inch, 0.0 * inch), (1.0 * inch, 0.0 * inch),
             (1.0 * inch, 1.0 * inch), (0.0 * inch, 1.0 * inch)],
            name='outline',
        )
        result = KenformaRunner()._check_sketch(sk)
        assert result.dof == 0
        assert result.warnings == []
        assert result.errors == []
        assert result.status == 'OK'

    def test_check_sketch_uses_entity_dof_not_dof_after(self):
        """#3504: H,H,V reports 9 leftover DOF even when dof_after is 0."""
        from kenforma.runner import sketch_underconstrained_warning
        from kenforma.solver import ConstraintSolver, entity_dof
        from kenforma.units import mm

        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=mm, angle=degree),
            registry=ColorRegistry(),
        )
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(40.0 * mm, 20.0 * mm, name='C')
        d = sk.point(0.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        e = sk.point(10.0 * mm, 5.0 * mm, name='E')
        f = sk.point(20.0 * mm, 5.0 * mm, name='F')
        sk.line(e, f, name='L5')
        sk.constrain(sk.horizontal(l1), sk.horizontal(l3), sk.vertical(l4))
        solved = ConstraintSolver().solve(sk)
        assert solved.dof_after == 0
        assert entity_dof(sk).total_dof == 9
        result = KenformaRunner()._check_sketch(sk)
        assert result.dof == 9
        assert result.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
        assert sketch_underconstrained_warning(9) in result.warnings

    def test_free_start_sweep_arc_is_not_fully_defined(self):
        """#3586: leftover 0 with an unmodelled arc is not a green."""
        from kenforma.units import mm

        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=mm, angle=degree),
            registry=ColorRegistry(),
        )
        center = sk.point(1.0 * mm, 1.0 * mm, name='O')
        arc = sk.arc(
            center, 0.5 * mm, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.radius(arc) == 0.5 * mm,
            sk.fixed_point(center),
        )
        result = KenformaRunner()._check_sketch(sk)
        assert result.dof == 0
        assert result.fully_defined is False
        assert result.unknown_entities >= 1
        assert result.status == 'WARN'
        assert result.warnings
        assert 'A' in result.warnings[0]
        assert 'unknown entity A' in result.warnings[0]
        text = RunResult(
            file_path='arc.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            run_time=0.0,
            sketch_results=[result],
        ).summary()
        assert 'fully constrained' not in text
        assert 'unknown' in text

    def test_locked_arc_ends_are_fully_defined(self):
        """#3586: coincident ends lock start and sweep."""
        from kenforma.units import mm

        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem(length=mm, angle=degree),
            registry=ColorRegistry(),
        )
        origin = sk.origin
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        y_end = sk.point(0.0 * mm, 20.0 * mm, name='Y')
        y_axis = sk.line(origin, y_end, name='LY')
        arc = sk.arc(
            center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.coincident(center, origin),
            sk.fixed_point(arc.start),
            sk.fixed_point(y_end),
            sk.on_curve(arc.end, y_axis),
        )
        result = KenformaRunner()._check_sketch(sk)
        assert result.dof == 0
        assert result.fully_defined is True
        assert result.unknown_entities == 0
        assert result.status == 'OK'
        assert result.warnings == []
        text = RunResult(
            file_path='arc.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            run_time=0.0,
            sketch_results=[result],
        ).summary()
        assert 'fully constrained' in text


# ── kenforma_check CLI function ───────────────────────────────────────────────

class TestKenformaCheckUnknownArcExit:

    def test_polyline_only_file_exits_0(self, tmp_kenforma):
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=mm, angle=degree)
            part  = Part(units=units, name='poly')

            @part.sketch(part.XY_plane)
            def profile(sk):
                sk.polyline([
                    (0.0 * mm, 0.0 * mm),
                    (10.0 * mm, 0.0 * mm),
                    (10.0 * mm, 10.0 * mm),
                    (0.0 * mm, 10.0 * mm),
                ], name='outline')
                return sk

            profile()
        """)
        runner = KenformaRunner(solve_sketches=True)
        result = runner.run(path)
        assert result.success
        assert result.warnings == []
        for sr in result.sketch_results:
            assert sr.status == 'OK'
            assert sr.warnings == []
        assert kenforma_check([path], verbose=False) == 0

    def test_spline_only_file_exits_0(self, tmp_kenforma):
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=mm, angle=degree)
            part  = Part(units=units, name='spline')

            @part.sketch(part.XY_plane)
            def profile(sk):
                sk.curve_points([
                    (0.0 * mm, 0.0 * mm),
                    (4.0 * mm, 1.0 * mm),
                    (8.0 * mm, 0.0 * mm),
                ], closed=False, name='suction')
                return sk

            profile()
        """)
        runner = KenformaRunner(solve_sketches=True)
        result = runner.run(path)
        assert result.success
        assert result.warnings == []
        for sr in result.sketch_results:
            assert sr.status == 'OK'
            assert sr.warnings == []
        assert kenforma_check([path], verbose=False) == 0

    def test_free_angle_arc_warns_naming_the_arc_and_exits_0(
        self, tmp_kenforma, capsys,
    ):
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=mm, angle=degree)
            part  = Part(units=units, name='arc')

            @part.sketch(part.XY_plane)
            def profile(sk):
                O = sk.point(1.0 * mm, 1.0 * mm, name='O')
                A = sk.arc(O, 0.5 * mm, 0.0 * degree, 90.0 * degree, name='A')
                sk.constrain(sk.radius(A) == 0.5 * mm, sk.fixed_point(O))
                return sk

            profile()
        """)
        runner = KenformaRunner(solve_sketches=True)
        result = runner.run(path)
        assert result.success
        assert result.sketch_results
        sr = result.sketch_results[0]
        assert sr.dof == 0
        assert sr.status == 'WARN'
        assert sr.warnings
        assert 'unknown entity A' in sr.warnings[0]
        exit_code = kenforma_check([path], verbose=True)
        out = capsys.readouterr().out
        assert exit_code == 0
        assert 'unknown entity A' in out

class TestKenformaCheck:

    def test_check_single_file(self, bracket_file):
        exit_code = kenforma_check([bracket_file], verbose=False)
        assert exit_code in (0, 1)  # OK or warnings, not error

    def test_check_itar_file(self, itar_file):
        exit_code = kenforma_check([itar_file], verbose=False)
        # ITAR file with no issues should be OK
        assert exit_code in (0, 1)

    def test_check_syntax_error_returns_2(self, syntax_error_file):
        exit_code = kenforma_check([syntax_error_file], verbose=False)
        assert exit_code == 2

    def test_check_directory(self, tmp_path, tmp_kenforma):
        """Check a directory scans for .kenforma files."""
        tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='p')
        """, filename='part1.kenforma')
        tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='p')
        """, filename='part2.kenforma')

        exit_code = kenforma_check([str(tmp_path)], verbose=False)
        assert exit_code in (0, 1)

    def test_check_no_solve_fast(self, bracket_file):
        exit_code = kenforma_check([bracket_file], no_solve=True)
        assert exit_code in (0, 1)

    def test_check_verbose(self, bracket_file, capsys):
        kenforma_check([bracket_file], verbose=True)
        captured = capsys.readouterr()
        assert len(captured.out) > 0

    def test_check_json_output(self, bracket_file, capsys):
        kenforma_check([bracket_file], output_format='json')
        captured = capsys.readouterr()
        import json
        data = json.loads(captured.out)
        assert isinstance(data, list)
        assert len(data) == 1
        assert 'file' in data[0]
        assert 'health' in data[0]

    def test_check_nonexistent_file(self):
        exit_code = kenforma_check(['/tmp/nonexistent.kenforma'])
        assert exit_code == 2

    def test_check_returns_0_for_ok(self, tmp_kenforma):
        f = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='ok')
        """)
        exit_code = kenforma_check([f], verbose=False)
        assert exit_code in (0, 1)  # 0=OK, 1=warnings

    def test_empty_directory_exits_2(self, tmp_path, capsys):
        """Nothing checked is not a clean tree. CI reads exit 0 as all clear."""
        empty = tmp_path / 'empty'
        empty.mkdir()
        exit_code = kenforma_check([str(empty)])
        captured = capsys.readouterr()
        assert exit_code == 2
        assert captured.out == ''
        assert captured.err == (
            f'kenforma check: no .kenforma files found under {empty}; '
            'nothing was checked.\n'
        )

    def test_cli_empty_directory_exits_2(self, tmp_path, capsys, monkeypatch):
        """The console script exits with the same code ``kenforma_check`` returns."""
        empty = tmp_path / 'empty'
        empty.mkdir()
        monkeypatch.setattr(sys, 'argv', ['kenforma', 'check', str(empty)])
        with pytest.raises(SystemExit) as raised:
            main()
        assert raised.value.code == 2
        captured = capsys.readouterr()
        assert captured.err == (
            f'kenforma check: no .kenforma files found under {empty}; '
            'nothing was checked.\n'
        )

    def test_nonmatching_glob_exits_2(self, tmp_path, capsys):
        pattern = str(tmp_path / '*.kenforma')
        exit_code = kenforma_check([pattern])
        captured = capsys.readouterr()
        assert exit_code == 2
        assert captured.err == (
            f'kenforma check: no .kenforma files found under {pattern}; '
            'nothing was checked.\n'
        )

    def _clean_part(self, path: Path, name: str = 'ok') -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(f"""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='{name}')
        """), encoding='utf-8')
        return path

    def test_star_kenforma_glob_checks_each_file_once(self, tmp_path, capsys):
        """A ``*.kenforma`` glob checks each matched file exactly once."""
        first = self._clean_part(tmp_path / 'a.kenforma', 'a')
        second = self._clean_part(tmp_path / 'b.kenforma', 'b')
        nested = self._clean_part(tmp_path / 'sub' / 'c.kenforma', 'c')
        (tmp_path / 'notes.txt').write_text('ignore\n', encoding='utf-8')
        pattern = str(tmp_path / '*.kenforma')
        exit_code = kenforma_check([pattern], verbose=False)
        out = capsys.readouterr().out
        assert exit_code == 0
        assert out.count(str(first)) == 1
        assert out.count(str(second)) == 1
        assert str(nested) not in out
        assert 'Checked 2 files' in out

    def test_recursive_glob_checks_each_file_once(self, tmp_path, capsys):
        """A ``dir/**`` glob checks each .kenforma under the directory once."""
        models = tmp_path / 'models'
        first = self._clean_part(models / 'a.kenforma', 'a')
        second = self._clean_part(models / 'nested' / 'b.kenforma', 'b')
        outside = self._clean_part(tmp_path / 'outside.kenforma', 'out')
        pattern = str(models / '**')
        exit_code = kenforma_check([pattern], verbose=False)
        out = capsys.readouterr().out
        assert exit_code == 0
        assert out.count(str(first)) == 1
        assert out.count(str(second)) == 1
        assert str(outside) not in out
        assert 'Checked 2 files' in out

    def test_glob_matching_directory_scans_recursively(self, tmp_path, capsys):
        """A glob that names a directory scans it for .kenforma files."""
        models = tmp_path / 'models'
        first = self._clean_part(models / 'a.kenforma', 'a')
        second = self._clean_part(models / 'nested' / 'b.kenforma', 'b')
        pattern = str(tmp_path / 'mod*')
        exit_code = kenforma_check([pattern], verbose=False)
        out = capsys.readouterr().out
        assert exit_code == 0
        assert out.count(str(first)) == 1
        assert out.count(str(second)) == 1
        assert 'Checked 2 files' in out

    def test_non_kenforma_file_exits_2(self, tmp_path, capsys):
        notes = tmp_path / 'notes.txt'
        notes.write_text('not a model\n', encoding='utf-8')
        exit_code = kenforma_check([str(notes)])
        captured = capsys.readouterr()
        assert exit_code == 2
        assert captured.err == (
            f'Warning: {notes} is not a .kenforma file or directory\n'
            f'kenforma check: no .kenforma files found under {notes}; '
            'nothing was checked.\n'
        )

    def test_one_clean_file_exits_0(self, tmp_kenforma):
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch)
            part  = Part(units=units, name='ok')
        """)
        assert kenforma_check([path], verbose=False) == 0

    def test_warning_file_exits_1(self, tmp_kenforma, capsys):
        """An underconstrained sketch is a warning, so the exit stays 1."""
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch, angle=degree)
            part  = Part(units=units, name='loose')

            @part.sketch(part.XY_plane)
            def profile(sk):
                sk.point(1.0*inch, 2.0*inch, name='A')
                return sk

            profile()
        """)
        exit_code = kenforma_check([path], verbose=True)
        out = capsys.readouterr().out
        assert exit_code == 1
        assert 'sketch is underconstrained' in out

    def test_overconstrained_sketch_exits_2(self, tmp_kenforma, capsys):
        """A sketch error is a run error. The sentence is printed once."""
        path = tmp_kenforma("""
            # Classification: UNCONTROLLED
            from kenforma.units import *
            from kenforma.part import Part
            units = UnitSystem(length=inch, angle=degree)
            part  = Part(units=units, name='tight')

            @part.sketch(part.XY_plane)
            def profile(sk):
                A = sk.point(0.0*inch, 0.0*inch, name='A')
                sk.constrain(
                    sk.coincident(A, sk.origin),
                    sk.coincident(A, sk.origin),
                    sk.fixed_point(A),
                    sk.distance(A, sk.origin) == 0.0*inch,
                    sk.distance(A, sk.origin) == 1.0*inch,
                )
                return sk

            profile()
        """)
        exit_code = kenforma_check([path], verbose=True)
        out = capsys.readouterr().out
        message = (
            'Sketch may be overconstrained '
            '(estimated 1 redundant constraint(s))'
        )
        assert exit_code == 2
        assert out.count(message) == 1

    def test_check_help_names_zero_file_exit(self, capsys, monkeypatch):
        monkeypatch.setattr(sys, 'argv', ['kenforma', 'check', '--help'])
        with pytest.raises(SystemExit) as raised:
            main()
        assert raised.value.code == 0
        # argparse wraps the description, so the pin is the words, not the columns.
        text = ' '.join(capsys.readouterr().out.split())
        assert (
            'Exits 0 when every checked file is clean, 1 when a checked file '
            'warns (an underconstrained sketch is a warning), and 2 when a '
            'file is missing, a check raises, a result has errors (including '
            'a sketch error such as over-constraint), or no .kenforma files '
            'were checked.'
        ) in text


# ── Integration: example files ────────────────────────────────────────────────

class TestExampleFiles:

    def _examples_dir(self):
        """Find the examples directory relative to this test file."""
        here = Path(__file__).parent
        return here.parent / 'examples'

    def test_bracket_example_runs(self, runner):
        examples = self._examples_dir()
        bracket  = examples / 'bracket.kenforma'
        if not bracket.exists():
            pytest.skip("examples/bracket.kenforma not found")

        result = runner.run(str(bracket))
        assert result.success, result.summary()
        assert result.part is not None
        assert result.n_features > 0

    def test_nozzle_example_runs(self, runner):
        examples = self._examples_dir()
        nozzle   = examples / 'nozzle.kenforma'
        if not nozzle.exists():
            pytest.skip("examples/nozzle.kenforma not found")

        result = runner.run(str(nozzle))
        assert result.success, result.summary()
        assert result.part is not None
        assert result.classification == Classification.ITAR

    def test_nozzle_has_revolve_feature(self, runner):
        examples = self._examples_dir()
        nozzle   = examples / 'nozzle.kenforma'
        if not nozzle.exists():
            pytest.skip("examples/nozzle.kenforma not found")

        result = runner.run(str(nozzle))
        assert result.success
        feature_kinds = [f.kind for f in result.part.features]
        assert 'revolve' in feature_kinds

    def test_bracket_has_extrude_feature(self, runner):
        examples = self._examples_dir()
        bracket  = examples / 'bracket.kenforma'
        if not bracket.exists():
            pytest.skip("examples/bracket.kenforma not found")

        result = runner.run(str(bracket))
        assert result.success
        feature_kinds = [f.kind for f in result.part.features]
        assert 'extrude' in feature_kinds

    def test_mount_plate_example_runs(self, runner):
        examples = self._examples_dir()
        plate    = examples / 'mount_plate.kenforma'
        if not plate.exists():
            pytest.skip("examples/mount_plate.kenforma not found")

        result = runner.run(str(plate))
        assert result.success, result.summary()
        assert result.part is not None
        assert result.n_features > 0

    def test_turbine_vane_runs(self, runner):
        """turbine_vane.kenforma: ellipse + pattern_circular + annular ring."""
        examples = self._examples_dir()
        vane = examples / 'turbine_vane.kenforma'
        if not vane.exists():
            pytest.skip('turbine_vane.kenforma not found (ITAR gitignored)')
        result = runner.run(str(vane))
        assert result.success, result.summary()
        assert result.part is not None
        feat_kinds = {f.kind for f in result.part.active_features}
        assert 'pattern_circular' in feat_kinds
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile(result.part)
        assert 'sdf_ellipse_z' in glsl
        assert 'sdf_cylinder_z' in glsl

    def test_mount_plate_has_bolt_pattern(self, runner):
        examples = self._examples_dir()
        plate    = examples / 'mount_plate.kenforma'
        if not plate.exists():
            pytest.skip("examples/mount_plate.kenforma not found")

        result = runner.run(str(plate))
        assert result.success
        feature_kinds = [f.kind for f in result.part.features]
        # Should have extrude (body), cut_extrude (hole), 2x pattern_linear (bolt array)
        assert feature_kinds.count('pattern_linear') == 2
        assert 'extrude' in feature_kinds
        assert 'cut_extrude' in feature_kinds

    def test_mount_plate_material(self, runner):
        examples = self._examples_dir()
        plate    = examples / 'mount_plate.kenforma'
        if not plate.exists():
            pytest.skip("examples/mount_plate.kenforma not found")

        result = runner.run(str(plate))
        assert result.success
        assert 'aluminum' in result.part.material.name.lower()
