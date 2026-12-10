"""
tests/test_sketch_origin.py
===========================
Kernel side of the nine origin tests, plus a stale byte column.

Remove's refusals and the editor write live in the UI seat.
These tests record the origin facts that write depends on:
shared sites, helper lines, the branch that ran, digest mismatch,
span bytes, copy / pickle / undo, hashes, and UTF-8 columns.
"""

from __future__ import annotations

import ast
import copy
import hashlib
import inspect
import linecache
import pickle
import subprocess
import sys
import textwrap
import time

import pytest

from kenforma.geometry import part_geometry_hash
from kenforma.sketch import ConstraintOrigin, Sketch
from kenforma.units import (
    UnitSystem,
    execute_kenforma_source,
    matching_executed_source,
    meter,
    mm,
)


def _run(source: str, filename: str = 'doc.kenforma') -> dict:
    return execute_kenforma_source(textwrap.dedent(source).strip() + '\n', filename=filename)


def _sketch(namespace: dict, name: str = 'profile'):
    return namespace['part'].get_feature(name).params['sketch']


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _site(origin: ConstraintOrigin) -> tuple:
    return (origin.file, origin.line, origin.column, origin.call_index)


class TestLoopSharedSite:
    def test_loop_shared_site_refuses(self):
        """A loop and a comprehension each repeat one call site."""
        namespace = _run('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='loop', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                pts = [
                    sk.point(x * mm, 0 * mm, name=f'p{i}')
                    for i, x in enumerate((0, 10, 20))
                ]
                for point in pts:
                    sk.constrain(sk.coincident(point, sk.origin))
                [sk.constrain(sk.coincident(pts[0], pts[1])) for _ in (0, 1)]
                return sk
            profile()
        ''')
        constraints = _sketch(namespace).constraints
        loop = constraints[:3]
        comprehension = constraints[3:]
        assert len(loop) == 3
        assert len(comprehension) == 2
        assert len({_site(expr.origin) for expr in loop}) == 1
        assert len({_site(expr.origin) for expr in comprehension}) == 1
        assert _site(loop[0].origin) != _site(comprehension[0].origin)
        assert all(expr.origin.file == 'doc.kenforma' for expr in constraints)


class TestHelperAndImport:
    def test_helper_refuses(self, tmp_path):
        """A same-file helper records its own line. An import leaves origin unset."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            def helper(sk, line):
                sk.constrain(sk.horizontal(line))
            part = Part(name='help', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                helper(sk, line)
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        origin = _sketch(namespace).constraints[0].origin
        helper_line = next(
            index for index, line in enumerate(source.splitlines(), start=1)
            if line.strip() == 'sk.constrain(sk.horizontal(line))'
        )
        caller_line = next(
            index for index, line in enumerate(source.splitlines(), start=1)
            if line.strip() == 'helper(sk, line)'
        )
        assert origin is not None
        assert origin.file == 'doc.kenforma'
        assert origin.line == helper_line
        assert origin.line != caller_line

        module_name = 'kf_origin_helper_mod'
        module = tmp_path / f'{module_name}.py'
        module.write_text(
            'def pin(sk, line):\n'
            '    sk.constrain(sk.vertical(line))\n',
            encoding='utf-8',
        )
        imported = textwrap.dedent(f'''
            import sys
            sys.path.insert(0, {str(tmp_path)!r})
            import {module_name}
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='imp', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                {module_name}.pin(sk, line)
                return sk
            profile()
        ''').strip() + '\n'
        imported_ns = execute_kenforma_source(imported, filename='doc.kenforma')
        assert _sketch(imported_ns).constraints[0].origin is None


class TestBranchThatRan:
    def test_if_branch_counts_match_mapping_would_be_wrong(self):
        """Equal constrain counts. The origin is the branch that ran."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            flag = True
            part = Part(name='branch', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                if flag:
                    sk.constrain(sk.horizontal(line))
                else:
                    sk.constrain(sk.vertical(line))
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        origin = _sketch(namespace).constraints[0].origin
        horizontal = source.splitlines().index(
            '        sk.constrain(sk.horizontal(line))') + 1
        vertical = source.splitlines().index(
            '        sk.constrain(sk.vertical(line))') + 1
        assert origin.line == horizontal
        assert origin.line != vertical
        span = origin.span_bytes(source)
        assert span is not None
        assert b'horizontal' in span
        assert b'vertical' not in span
        assert origin.span_digest == _digest(span)


class TestDigestAndSpan:
    def test_stale_file_refuses(self):
        """An insert moves the line. An interior edit changes the digest."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='stale', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(
                    sk.horizontal(line)
                )
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        origin = _sketch(namespace).constraints[0].origin
        span = origin.span_bytes(source)
        assert span is not None
        assert origin.span_digest == _digest(span)
        assert origin.end_line > origin.line

        inserted = '# inserted above\n' + source
        moved = origin.span_bytes(inserted)
        assert moved != span
        start_line = inserted.splitlines()[origin.line - 1]
        assert 'sk.constrain' not in start_line

        lines = source.splitlines(keepends=True)
        # The horizontal line is not the first line of the call.
        body = origin.line  # 0-based index of the line after the start
        assert 'horizontal' in lines[body]
        lines[body] = lines[body].replace('horizontal', 'horizontax', 1)
        edited = ''.join(lines)
        assert 'sk.constrain' in edited.splitlines()[origin.line - 1]
        edited_span = origin.span_bytes(edited)
        assert edited_span is not None
        assert _digest(edited_span) != origin.span_digest

    def test_remove_happy_path_untouched_lines_byte_identical(self):
        """The span is one call. The neighbouring call is outside it."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='happy', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line)); sk.constrain(sk.vertical(line))
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        first, second = _sketch(namespace).constraints
        assert first.origin.call_index == 0
        assert second.origin.call_index == 1
        assert first.origin.line == second.origin.line
        left = first.origin.span_bytes(source)
        right = second.origin.span_bytes(source)
        assert left == b'sk.constrain(sk.horizontal(line))'
        assert right == b'sk.constrain(sk.vertical(line))'
        assert first.origin.span_digest == _digest(left)
        encoded = source.encode('utf-8')
        start = encoded.index(left)
        end = start + len(left)
        assert encoded[end:end + 2] == b'; '
        without = encoded[:start] + encoded[end:]
        assert right in without
        assert left not in without

    def test_remove_multiline_call_happy_path(self):
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='multi', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                kept = sk.point(1 * mm, 2 * mm, name='c')
                sk.constrain(
                    sk.horizontal(line)
                )
                sk.constrain(sk.coincident(a, kept))
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        origin = _sketch(namespace).constraints[0].origin
        assert origin.end_line > origin.line
        span = origin.span_bytes(source)
        assert span is not None
        assert span.startswith(b'sk.constrain(')
        assert b'sk.horizontal(line)' in span
        assert origin.span_digest == _digest(span)
        encoded = source.encode('utf-8')
        start = encoded.index(span)
        end = start + len(span)
        rest = encoded[:start] + encoded[end:]
        assert b'sk.constrain(sk.coincident(a, kept))' in rest
        assert b'sk.horizontal(line)' not in rest


class TestOriginSurvival:
    def test_origin_survives_copy_deepcopy_pickle_undo(self):
        namespace = _run('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='undo', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='first')
            def first(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 0 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line))
                return sk
            first()
        ''')
        part = namespace['part']
        expr = part.get_feature('first').params['sketch'].constraints[0]
        origin = expr.origin
        assert origin is not None
        assert origin.end_column > origin.column
        assert copy.copy(expr).origin == origin
        assert copy.deepcopy(expr).origin == origin
        assert pickle.loads(pickle.dumps(expr)).origin == origin
        assert pickle.loads(pickle.dumps(expr)).origin.span_digest == origin.span_digest

        @part.sketch(part.XY_plane, name='second')
        def second(sk):
            a = sk.point(0 * mm, 0 * mm, name='a')
            b = sk.point(3 * mm, 0 * mm, name='b')
            sk.line(a, b, name='M')
            return sk
        second()
        assert part.undo() is True
        restored = part.get_feature('first').params['sketch'].constraints[0]
        assert restored.origin == origin
        assert restored.origin.end_line == origin.end_line
        assert restored.origin.span_digest == origin.span_digest
        assert part.get_feature('second') is None

    def test_origin_not_in_hashes(self):
        namespace = _run('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='hash', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.distance(a, b) == 20 * mm)
                return sk
            profile()
        ''')
        part = namespace['part']
        sketch = _sketch(namespace)
        digest = part_geometry_hash(part)
        payload = sketch.to_dict()
        stored = sketch.constraints[0].origin
        sketch.constraints[0].origin = None
        assert part_geometry_hash(part) == digest
        assert sketch.to_dict() == payload
        sketch.constraints[0].origin = ConstraintOrigin(
            file='shifted.kenforma',
            line=4,
            column=2,
            call_index=1,
            end_line=6,
            end_column=3,
            span_digest='a' * 64,
        )
        assert part_geometry_hash(part) == digest
        assert sketch.to_dict() == payload
        assert 'span_digest' not in str(payload)
        sketch.constraints[0].origin = stored


class TestUtf8Columns:
    def test_non_ascii_before_call(self):
        """'°' is one character and two bytes. Columns are bytes."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='utf', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                mark = '°'; sk.constrain(sk.horizontal(line))
                sk.constrain(sk.horizontal(line) if '°' else sk.vertical(line))
                return sk
            profile()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        before, inside = _sketch(namespace).constraints
        line_text = source.splitlines()[before.origin.line - 1]
        character_index = line_text.index('sk.constrain')
        assert '°' in line_text[:character_index]
        assert before.origin.column == len(line_text[:character_index].encode('utf-8'))
        assert before.origin.column == character_index + 1
        span = before.origin.span_bytes(source)
        assert span == b'sk.constrain(sk.horizontal(line))'
        assert before.origin.span_digest == _digest(span)

        inner = inside.origin.span_bytes(source)
        assert inner is not None
        assert '°'.encode('utf-8') in inner
        assert inside.origin.span_digest == _digest(inner)
        assert inside.origin.end_line == inside.origin.line
        last = source.splitlines()[inside.origin.end_line - 1]
        assert inside.origin.end_column == len(last.encode('utf-8')) - len(
            last.encode('utf-8').split(b')')[-1])
        # Start and end convert on their own: the two-byte character
        # sits between them, so the end is not start plus a character count.
        assert inside.origin.end_column - inside.origin.column != len(inner.decode('utf-8'))

    def test_stale_byte_column_refuses(self):
        """A column in a character, or past the buffer, is None and does not raise."""
        source = "mark = '°'\n"
        original = source
        mid = ConstraintOrigin(
            file='doc.kenforma',
            line=1,
            column=8,
            call_index=0,
            end_line=1,
            end_column=9,
            span_digest='c' * 64,
        )
        past = ConstraintOrigin(
            file='doc.kenforma',
            line=1,
            column=0,
            call_index=0,
            end_line=1,
            end_column=10_000,
            span_digest='d' * 64,
        )
        assert mid.span_bytes(source) is None
        assert past.span_bytes(source) is None
        assert source == original


class TestContextAndCopy:
    def test_nested_exec_restores_outer_text_and_a_failure_clears_it(self):
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm, execute_kenforma_source
            from kenforma.part import Part
            inner = """
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='inner', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(4 * mm, 0 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.horizontal(line))
                return sk
            profile()
            """
            execute_kenforma_source(textwrap.dedent(inner), filename='doc.kenforma')
            part = Part(name='outer', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(8 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                sk.constrain(sk.vertical(line))
                return sk
            profile()
        ''').strip() + '\n'
        # ``inner`` is indented with the outer dedent. Dedent it at run time.
        source = source.replace(
            'execute_kenforma_source(textwrap.dedent(inner), filename=\'doc.kenforma\')',
            'import textwrap\n'
            'execute_kenforma_source(textwrap.dedent(inner), filename=\'doc.kenforma\')',
        )
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        origin = _sketch(namespace).constraints[0].origin
        assert origin is not None
        span = origin.span_bytes(source)
        assert span == b'sk.constrain(sk.vertical(line))'
        assert origin.span_digest == _digest(span)
        assert matching_executed_source('doc.kenforma') is None

        try:
            execute_kenforma_source('raise RuntimeError("boom")', filename='doc.kenforma')
        except RuntimeError:
            pass
        else:
            raise AssertionError('the failed exec did not raise')
        assert matching_executed_source('doc.kenforma') is None

    def test_execute_publishes_source_and_marks_a_source_run(self):
        """Merge of #2698 origins and main's suppress pending window."""
        source = textwrap.dedent('''
            from kenforma.part.active import in_source_run
            from kenforma.units import matching_executed_source
            seen['in_source'] = in_source_run()
            seen['source'] = matching_executed_source('doc.kenforma')
        ''').strip() + '\n'
        seen = {}
        execute_kenforma_source(
            source, extra_globals={'seen': seen}, filename='doc.kenforma',
        )
        assert seen['in_source'] is True
        assert seen['source'] == source
        assert matching_executed_source('doc.kenforma') is None

    def test_merged_public_names_import_in_a_fresh_subprocess(self):
        """Lazy wiring after the main merge: sketch, solver, and units."""
        script = textwrap.dedent('''
            from kenforma.sketch import ConstraintOrigin, Sketch, SketchCornerError
            from kenforma.solver import (
                EntityDofFinding, EntityDofReport, entity_dof,
            )
            from kenforma.units import (
                execute_kenforma_source, matching_executed_source,
            )
            assert callable(entity_dof)
            assert callable(execute_kenforma_source)
            assert callable(matching_executed_source)
            print(ConstraintOrigin.__name__, Sketch.__name__,
                  SketchCornerError.__name__)
            print(EntityDofFinding.__name__, EntityDofReport.__name__)
        ''').strip()
        result = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr

    def test_second_registration_stores_a_copy(self):
        sketch = Sketch(name='copy', units=UnitSystem('mm', 'degree'))
        a = sketch.point(0 * mm, 0 * mm, name='a')
        b = sketch.point(10 * mm, 0 * mm, name='b')
        line = sketch.line(a, b, name='L')
        expr = sketch.horizontal(line)
        sketch.constrain(expr)
        sketch.constrain(expr)
        assert sketch.constraints[0] is not sketch.constraints[1]
        sketch.constraints[1].origin = ConstraintOrigin(
            file='other.kenforma',
            line=1,
            column=0,
            call_index=0,
            end_line=1,
            end_column=4,
            span_digest='e' * 64,
        )
        assert sketch.constraints[0].origin is None

    def test_eq_passes_origin_through(self):
        sketch = Sketch(name='eq', units=UnitSystem('mm', 'degree'))
        a = sketch.point(0 * mm, 0 * mm, name='a')
        b = sketch.point(10 * mm, 0 * mm, name='b')
        line = sketch.line(a, b, name='L')
        origin = ConstraintOrigin(
            file='doc.kenforma',
            line=2,
            column=4,
            call_index=0,
            end_line=2,
            end_column=20,
            span_digest='f' * 64,
        )
        length = sketch.length(line)
        length.origin = origin
        built = length == 10 * mm
        assert built.origin == origin
        assert built.origin.span_digest == origin.span_digest

    def test_trim_keeps_origin(self):
        sketch = Sketch(name='trim', units=UnitSystem('mm', 'degree'))
        start = sketch.point(0 * meter, 0 * meter, name='a')
        end = sketch.point(10 * meter, 0 * meter, name='b')
        target = sketch.line(start, end, name='L')
        sketch.line(
            sketch.point(4 * meter, -1 * meter, name='c'),
            sketch.point(4 * meter, 1 * meter, name='d'),
            name='cut',
        )
        origin = ConstraintOrigin(
            file='doc.kenforma',
            line=3,
            column=0,
            call_index=0,
            end_line=3,
            end_column=28,
            span_digest='1' * 64,
        )
        sketch.constrain(sketch.horizontal(target))
        sketch.constraints[0].origin = origin
        created = sketch.trim(target, (1 * meter, 0 * meter))
        assert len(created) == 1
        kept = [expr for expr in sketch.constraints if expr.kind == 'horizontal']
        assert len(kept) == 1
        assert kept[0].lhs is created[0]
        assert kept[0].origin == origin
        assert kept[0].origin.end_column == origin.end_column
        assert kept[0].origin.span_digest == origin.span_digest


class TestSharedOrigin:
    def test_second_sketch_keeps_the_first_origin(self):
        """A shared expression records the first ``constrain`` call."""
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='share', units=UnitSystem('mm', 'degree'))
            holder = {}
            @part.sketch(part.XY_plane, name='first')
            def first(sk):
                a = sk.point(0 * mm, 0 * mm, name='a')
                b = sk.point(10 * mm, 1 * mm, name='b')
                line = sk.line(a, b, name='L')
                expr = sk.horizontal(line)
                holder['expr'] = expr
                sk.constrain(expr)
                return sk
            @part.sketch(part.XY_plane, name='second')
            def second(sk):
                sk.constrain(holder['expr'])
                return sk
            first()
            second()
        ''').strip() + '\n'
        namespace = execute_kenforma_source(source, filename='doc.kenforma')
        part = namespace['part']
        first = part.get_feature('first').params['sketch'].constraints[0]
        second = part.get_feature('second').params['sketch'].constraints[0]
        assert first.origin is not None
        assert second.origin is first.origin
        first_line = next(
            index for index, line in enumerate(source.splitlines(), start=1)
            if line.strip() == 'sk.constrain(expr)'
        )
        second_line = next(
            index for index, line in enumerate(source.splitlines(), start=1)
            if line.strip() == "sk.constrain(holder['expr'])"
        )
        assert first.origin.line == first_line
        assert first.origin.line != second_line


class TestOriginCost:
    @pytest.mark.timing
    def test_eight_hundred_constrains_parse_once(self, monkeypatch):
        """800 calls stay at one cached parse, near a no-origin run."""
        marker = 'MARKER800'
        parses = {'n': 0}
        real_parse = ast.parse

        def spy(source, *args, **kwargs):
            text = source if isinstance(source, str) else ''
            if marker in text:
                parses['n'] += 1
            return real_parse(source, *args, **kwargs)

        monkeypatch.setattr(ast, 'parse', spy)
        disk = {'frame': 0, 'lines': 0}
        real_frame = inspect.getframeinfo
        real_lines = linecache.getlines

        def boom_frame(*args, **kwargs):
            disk['frame'] += 1
            return real_frame(*args, **kwargs)

        def boom_lines(*args, **kwargs):
            disk['lines'] += 1
            return real_lines(*args, **kwargs)

        monkeypatch.setattr(inspect, 'getframeinfo', boom_frame)
        monkeypatch.setattr(linecache, 'getlines', boom_lines)

        def source_for(name: str) -> str:
            return textwrap.dedent(f'''
                from kenforma.units import UnitSystem, mm
                from kenforma.part import Part
                # {marker} {name}
                part = Part(name={name!r}, units=UnitSystem('mm', 'degree'))
                @part.sketch(part.XY_plane, name='profile')
                def profile(sk):
                    for i in range(800):
                        point = sk.point(i * mm, 0 * mm, name=f'p{{i}}')
                        sk.constrain(sk.coincident(point, sk.origin))
                    return sk
                profile()
            ''').strip() + '\n'

        execute_kenforma_source(source_for('warm'), filename='warm.kenforma')
        parses['n'] = 0
        disk['frame'] = 0
        disk['lines'] = 0
        started = time.perf_counter()
        namespace = execute_kenforma_source(
            source_for('cost'), filename='cost.kenforma',
        )
        elapsed = time.perf_counter() - started
        sketch = namespace['part'].get_feature('profile').params['sketch']
        assert len(sketch.constraints) == 800
        assert sketch.constraints[0].origin is not None
        assert parses['n'] == 2
        assert disk['frame'] == 0
        assert disk['lines'] == 0

        import kenforma.sketch._sketch as sketch_mod
        monkeypatch.setattr(sketch_mod, 'origin_from_frame', lambda frame: None)
        parses['n'] = 0
        started = time.perf_counter()
        execute_kenforma_source(source_for('bare'), filename='bare.kenforma')
        baseline = time.perf_counter() - started
        assert parses['n'] == 1
        assert elapsed < max(4.0 * baseline, baseline + 1.0)
