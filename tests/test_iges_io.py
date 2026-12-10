"""
tests/test_iges_io.py
=====================
IGES import / export contracts that do not need pythonocc-core.

Pins the public entry points, File-menu emit, refusals, and the
committed fixture sitting on disk. OCC-touching round-trips live in
``tests/test_iges_io_occ.py``.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.export import (
    ExportUnavailableError,
    IgesExportConfig,
    export_iges,
)
from kenforma.export.iges import ASSEMBLY_EMPTY_SENTENCE, NO_OCC_SENTENCE, normalize_iges_unit
from kenforma.geometry import IMPORT_IGES_KIND
from kenforma.geometry.iges_import import (
    BSPLINE_LOSS_SENTENCE,
    MULTI_BODY_SENTENCE,
    READ_CACHE_LIMIT,
    SKIPPED_ROOTS_SENTENCE,
    IgesContentChangedWarning,
    IgesImportWarning,
    IgesReadResult,
    check_iges_content_hash,
    clear_iges_read_cache,
    copy_iges_read_result,
    count_iges_directory_type,
    hash_iges_bytes,
    multi_body_sentence,
    parse_iges_global_section,
    sew_tolerance_for_path,
)
from kenforma.part import Material, Part, _PUBLIC_PART_METHODS
from kenforma.runner import Classification
from kenforma.units import UnitSystem, mm
from kenforma.ui.import_emit import (
    apply_iges_import,
    iges_call_text,
    import_status_summary,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / 'tests' / 'data' / 'iges_corpus' / 'box_face_20x10.igs'
INCH_FIXTURE = REPO / 'tests' / 'data' / 'iges_corpus' / 'inch_face_1x1.igs'
TWO_FACES = REPO / 'tests' / 'data' / 'iges_corpus' / 'two_faces.igs'
TWO_BOXES = REPO / 'tests' / 'data' / 'iges_corpus' / 'two_boxes_10.igs'
NURBS_FACE = REPO / 'tests' / 'data' / 'iges_corpus' / 'nurbs_face_20x10.igs'

PART = '''\
from kenforma.part import Part

part = Part(name='housing')
'''


def _box():
    part = Part(name='box', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ])
        return sk

    part.extrude(profile, depth=10 * mm, name='Box')
    return part


class TestTheEntryPointMatchesStep:
    def test_export_iges_is_a_function_like_export_step(self):
        import kenforma.export as pkg
        from kenforma.part import Part as PartCls

        assert callable(pkg.export_iges)
        assert callable(pkg.export_step)
        assert callable(pkg.IgesExporter)
        assert not hasattr(PartCls, 'export_iges')
        assert not hasattr(PartCls, 'export_step')
        assert hasattr(PartCls, 'import_iges')
        assert hasattr(PartCls, 'import_step')

    def test_import_iges_is_a_public_part_method(self):
        assert 'import_iges' in _PUBLIC_PART_METHODS
        assert IMPORT_IGES_KIND == 'import_iges'

    def test_the_runner_has_no_export_subcommand(self):
        source = (REPO / 'kenforma' / 'runner.py').read_text(encoding='utf-8')
        assert 'export_iges' not in source

    def test_the_writer_is_igescaf_and_brep_mode(self):
        source = (REPO / 'kenforma' / 'export' / 'iges.py').read_text(
            encoding='utf-8')
        assert 'IGESCAFControl_Writer' in source
        assert 'write.iges.brep.mode' in source
        assert 'write.iges.unit' in source
        assert 'InterfaceStaticGuard' in source
        assert '_transfer_ok' in source
        assert 'set_xcaf_length_unit_mm' in source

    def test_the_reader_is_igescaf_and_igescontrol(self):
        source = (REPO / 'kenforma' / 'geometry' / 'iges_import.py').read_text(
            encoding='utf-8')
        assert 'IGESCAFControl_Reader' in source
        assert 'IGESControl_Reader' in source
        assert 'xstep.cascade.unit' in source
        assert "SetCVal('read.iges.unit'" not in source
        assert 'InterfaceStaticGuard' in source
        assert 'BRepBuilderAPI_Sewing' in source
        assert 'assemble_iges_shapes' in source
        assert 'each root on its own' in source
        assert 'copy_iges_read_result' in source
        assert 'READ_CACHE_LIMIT' in source
        assert 'ShapeFix_Solid' in source
        assert 'SKIPPED_ROOTS_SENTENCE' in source
        assert 'BSPLINE_LOSS_SENTENCE' in source
        assert 'MULTI_BODY_SENTENCE' in source
        assert 'IMPORT_ASSEMBLY_SENTENCE' not in source
        assert 'assembly_refusal_sentence' not in source
        assert 'referenced_surface_des' not in source
        assert 'count_lone_bspline_surfaces' not in source
        assert '_count_failed_bspline_transfers' in source
        assert 'File pointers are not used' in source
        assert 'IGESCAFControl does not' in source or 'XCAF assembly labels' in source
        assert '_iges_import_warnings' in (
            REPO / 'kenforma' / 'features' / 'import_iges.py'
        ).read_text(encoding='utf-8')
        assert '_iges_import_warnings' in (
            REPO / 'kenforma' / 'runner.py'
        ).read_text(encoding='utf-8')


class TestUnitsAndConfig:
    def test_mm_and_inch_are_accepted(self):
        assert normalize_iges_unit('mm') == 'MM'
        assert normalize_iges_unit('INCH') == 'INCH'
        assert normalize_iges_unit('inch') == 'INCH'
        assert IgesExportConfig().unit == 'MM'
        assert IgesExportConfig(unit='inch').unit == 'INCH'

    def test_a_bad_unit_is_refused(self):
        with pytest.raises(ValueError, match='MM or INCH'):
            normalize_iges_unit('furlong')


class TestNoPythonoccIsASentence:
    def test_the_sentence_names_pythonocc_and_is_not_an_importerror(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.iges._occ_available', lambda: False)
        with pytest.raises(ExportUnavailableError) as caught:
            export_iges(_box(), tmp_path / 'box.igs')
        assert str(caught.value) == NO_OCC_SENTENCE
        assert isinstance(caught.value, ExportUnavailableError)
        assert not isinstance(caught.value, ImportError)
        assert 'pythonocc' in str(caught.value)

    def test_itar_is_refused_without_the_flag(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.iges._occ_available', lambda: False)
        part = _box()
        part._classification = Classification.ITAR
        from kenforma.export import ITARViolationError
        with pytest.raises(ITARViolationError):
            export_iges(part, tmp_path / 'box.igs')

    def test_an_assembly_needs_occ_like_a_part(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.iges._occ_available', lambda: False)

        class Assembly:
            instances = ()
            n_instances = 0

        with pytest.raises(ExportUnavailableError):
            export_iges(Assembly(), tmp_path / 'asm.igs')
        assert not (tmp_path / 'asm.igs').exists()

    def test_an_itar_assembly_is_refused_without_the_flag(
            self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.export.iges._occ_available', lambda: False)

        class Assembly:
            instances = ()
            n_instances = 0
            name = 'rig'
            classification_level = Classification.ITAR

        from kenforma.export import ITARViolationError
        with pytest.raises(ITARViolationError, match='IgesExportConfig'):
            export_iges(Assembly(), tmp_path / 'asm.igs')
        assert not (tmp_path / 'asm.igs').exists()


class TestImportIgesNodeWithoutOcc:
    def test_the_node_stores_path_and_content_hash(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.features.import_iges.occ_available', lambda: False)
        monkeypatch.setattr(
            'kenforma.geometry.iges_import.occ_available', lambda: False)
        fixture = tmp_path / 'vendor.igs'
        fixture.write_bytes(b'S      1\n')
        part = Part(
            name='imported',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
        )
        node = part.import_iges(fixture, name='Housing')
        assert node.kind == IMPORT_IGES_KIND
        assert node.name == 'Housing'
        assert node.params['path'] == str(fixture)
        assert node.params['content_hash'].startswith('sha256:')
        mixin = (
            REPO / 'kenforma' / 'features' / 'import_iges.py'
        ).read_text(encoding='utf-8')
        loc = mixin.index('assert_iges_location_allowed')
        hashed = mixin.index('hash_iges_bytes')
        assert loc < hashed

    def test_a_missing_file_is_named(self, tmp_path, monkeypatch):
        monkeypatch.setattr(
            'kenforma.features.import_iges.occ_available', lambda: False)
        from kenforma.geometry.iges_import import IgesImportError
        part = Part(name='imported', units=UnitSystem('mm', 'degree'))
        with pytest.raises(IgesImportError, match='IGES file not found'):
            part.import_iges(tmp_path / 'missing.igs', name='Nope')


class TestContentHashWarnsInIgesWords:
    def test_a_changed_file_names_iges_not_step(self, tmp_path):
        path = tmp_path / 'vendor.igs'
        path.write_bytes(b'S      1\n')
        node = type('N', (), {
            'params': {'path': str(path), 'content_hash': 'sha256:deadbeef'},
        })()
        with pytest.warns(IgesContentChangedWarning, match='Imported IGES'):
            digest = check_iges_content_hash(node, path)
        assert digest == hash_iges_bytes(path.read_bytes())
        assert node.params['content_hash'] == digest
        assert digest.startswith('sha256:')


class TestTheCommittedFixture:
    def test_the_fixture_is_eighty_column_iges(self):
        assert FIXTURE.is_file()
        text = FIXTURE.read_text(encoding='ascii')
        lines = text.splitlines()
        assert lines
        assert all(len(line) == 80 for line in lines), [
            (i, len(line)) for i, line in enumerate(lines, 1) if len(line) != 80
        ]
        assert lines[0][72] == 'S'
        assert any(line[72] == 'G' for line in lines)
        assert any(line[72] == 'D' for line in lines)
        assert any(line[72] == 'P' for line in lines)
        assert lines[-1][72] == 'T'
        assert '2HMM' in text
        assert '144,' in text or '128,' in text
        info = parse_iges_global_section(text)
        assert info['unit_flag'] == 2
        assert info['unit_name'] in {'MM', 'mm'}

    def test_the_inch_fixture_stamps_inch(self):
        assert INCH_FIXTURE.is_file()
        text = INCH_FIXTURE.read_text(encoding='ascii')
        assert all(len(line) == 80 for line in text.splitlines())
        info = parse_iges_global_section(text)
        assert info['unit_flag'] == 1
        assert info['unit_name'] in {'IN', 'INCH'}

    def test_the_two_face_fixture_is_eighty_column(self):
        assert TWO_FACES.is_file()
        text = TWO_FACES.read_text(encoding='ascii')
        assert all(len(line) == 80 for line in text.splitlines())
        assert text.count('144,') >= 2 or text.count('128,') >= 2
        info = parse_iges_global_section(text)
        assert info['min_resolution'] == pytest.approx(1.0e-7)

    def test_the_two_box_fixture_is_two_type_186_solids(self):
        assert TWO_BOXES.is_file()
        text = TWO_BOXES.read_text(encoding='ascii')
        lines = text.splitlines()
        assert all(len(line) == 80 for line in lines)
        assert text.count('186,') == 2
        assert text.count('514,') == 2
        assert text.count('510,') == 12
        assert '150,' not in text
        info = parse_iges_global_section(text)
        assert info['unit_flag'] == 2

    def test_the_nurbs_fixture_is_a_lone_type_128(self):
        assert NURBS_FACE.is_file()
        text = NURBS_FACE.read_text(encoding='ascii')
        lines = text.splitlines()
        assert lines
        assert all(len(line) == 80 for line in lines), [
            (i, len(line)) for i, line in enumerate(lines, 1) if len(line) != 80
        ]
        assert lines[0][72] == 'S'
        assert lines[-1][72] == 'T'
        assert count_iges_directory_type(NURBS_FACE, 128) == 1
        assert count_iges_directory_type(NURBS_FACE, 144) == 0
        assert count_iges_directory_type(FIXTURE, 128) == 0
        assert count_iges_directory_type(TWO_BOXES, 128) == 12
        assert '128,' in text
        assert '144,' not in text
        # Well-formed type 128 ends with U(0), U(1), V(0), V(1).
        assert '0.,1.,0.,1.;' in text
        info = parse_iges_global_section(text)
        assert info['unit_flag'] == 2

    def test_bspline_loss_is_the_transfer_result_not_file_pointers(self):
        source = (REPO / 'kenforma' / 'geometry' / 'iges_import.py').read_text(
            encoding='utf-8')
        assert 'count_lone_bspline_surfaces' not in source
        assert 'referenced_surface_des' not in source
        assert '_iges_has_other_bodies' not in source
        assert '_count_failed_bspline_transfers' in source
        assert 'RootForTransfer' in source
        assert 'ShapeResult' in source
        # The old 143 read used fields[3] (N, the boundary count).
        assert "kind == 143 and len(fields) > 3" not in source

    def test_unit_is_found_when_g_fields_are_shifted(self):
        blob = (
            '1H,,1H;,4HNONE,7Hbox.igs,3HOCC,32,38,6,30,8,15,1.0,'
            '15H20261031.000000,1.0E-3,1000.0,2,2HMM,1;'
        )
        g_lines = []
        rest, seq = blob, 1
        while rest:
            chunk, rest = rest[:72], rest[72:]
            g_lines.append(f'{chunk:<72}G{seq:7d}')
            seq += 1
        info = parse_iges_global_section('\n'.join(g_lines) + '\n')
        assert info['unit_flag'] == 2
        assert str(info['unit_name']).upper().startswith('MM')


class TestIgesImportEmit:
    def test_it_writes_import_iges(self):
        got = apply_iges_import(PART, 'vendor/housing.igs', name='Housing')
        assert isinstance(got, SourceEdit), got
        ast.parse(got.text)
        assert "part.import_iges('vendor/housing.igs', name='Housing')" in got.text

    def test_call_text(self):
        assert iges_call_text('part', 'vendor/box.igs', name='Imported') == (
            "part.import_iges('vendor/box.igs', name='Imported')"
        )

    def test_it_refuses_a_file_with_no_part(self):
        got = apply_iges_import('x = 1\n', 'vendor/box.igs')
        assert isinstance(got, Refusal)

    def test_it_refuses_an_empty_path(self):
        got = apply_iges_import(PART, '')
        assert isinstance(got, Refusal)


class TestFileMenuFollowsStep:
    def test_mainwindow_has_import_and_export_iges(self):
        source = (
            REPO / 'kenforma' / 'ui' / 'mainwindow.py'
        ).read_text(encoding='utf-8')
        assert 'Export &IGES' in source
        assert 'Import &IGES' in source
        assert "add_owned_menu(mb, '&Export'" in source
        assert 'def _export_iges(' in source
        assert 'def _import_iges(' in source
        assert 'def _choose_export_path(' in source
        assert 'with_export_suffix' in source
        assert 'WaitCursor' in source
        assert 'def _with_wait_cursor(' in source
        export_iges = source[source.index('def _export_iges('):]
        export_step = source[source.index('def _export_step('):]
        assert '_with_wait_cursor' in export_iges
        assert '_with_wait_cursor' in export_step
        assert 'export_written_message' in export_iges
        assert 'export_written_message' in export_step
        after = source[source.index('def _import_after_edit'):]
        assert after.index('self._mate_result = None') < after.index(
            '_run_now_after_edit')
        assert after.index('_run_now_after_edit') < after.index(
            'import_status_summary')
        run = source[source.index('def _run('):]
        assert run.index("self._mate_result = None") < run.index(
            'if not source.strip()')
        assert 'export_iges' in source
        assert 'apply_iges_import' in source

    def test_export_iges_is_in_the_palette(self):
        from kenforma.ui.primary_chrome import command_by_key, filter_commands

        assert command_by_key('export_iges') is not None
        assert command_by_key('import_iges') is not None
        assert any(cmd.key == 'export_iges' for cmd in filter_commands('iges'))
        assert any(cmd.key == 'import_iges' for cmd in filter_commands('iges'))


class TestAssemblySentenceIsShared:
    def test_import_and_export_name_the_slice(self):
        assert 'nothing to export' in ASSEMBLY_EMPTY_SENTENCE
        assert 'not fused' in MULTI_BODY_SENTENCE
        assert '{n_bodies}' not in MULTI_BODY_SENTENCE
        assert 'those entities were not transferred' in SKIPPED_ROOTS_SENTENCE
        assert BSPLINE_LOSS_SENTENCE.format(n=1) == (
            '1 B-spline surfaces could not be transferred by OCC 8.0.1.2')
        assert issubclass(IgesImportWarning, UserWarning)

    def test_the_multi_body_count_is_solids_or_shells_not_faces(self):
        faces_only = multi_body_sentence(n_solids=0, n_shells=0, n_faces=12)
        assert '12 disconnected' not in faces_only
        assert 'disconnected bodies' in faces_only
        assert '12 face(s)' in faces_only
        solids = multi_body_sentence(n_solids=3, n_shells=3, n_faces=18)
        assert '3 disconnected bodies' in solids
        shells = multi_body_sentence(n_solids=0, n_shells=2, n_faces=8)
        assert '2 disconnected bodies' in shells


class TestImportStatusSummary:
    def test_it_appends_the_skip_count(self):
        node = type('N', (), {
            'kind': 'import_iges',
            'name': 'Housing',
            'params': {'n_skipped': 1, 'n_roots': 2, 'path': 'vendor/housing.igs'},
        })()
        result = type('R', (), {'part': type('P', (), {'_features': [node]})()})()
        assert import_status_summary('Imported Housing', result) == (
            'Imported Housing — skipped 1 of 2 roots')

    def test_no_skips_keeps_the_summary(self):
        node = type('N', (), {
            'kind': 'import_iges',
            'name': 'Housing',
            'params': {'n_skipped': 0, 'n_roots': 1, 'path': 'vendor/housing.igs'},
        })()
        result = type('R', (), {'part': type('P', (), {'_features': [node]})()})()
        assert import_status_summary('Imported Housing', result) == (
            'Imported Housing')

    def test_it_does_not_sum_other_imports(self):
        other = type('N', (), {
            'kind': 'import_iges',
            'name': 'Older',
            'params': {'n_skipped': 4, 'n_roots': 5, 'path': 'vendor/old.igs'},
        })()
        this = type('N', (), {
            'kind': 'import_iges',
            'name': 'Housing',
            'params': {'n_skipped': 1, 'n_roots': 2, 'path': 'vendor/housing.igs'},
        })()
        result = type('R', (), {
            'part': type('P', (), {'_features': [other, this]})(),
        })()
        assert import_status_summary('Imported Housing', result) == (
            'Imported Housing — skipped 1 of 2 roots')
        assert import_status_summary('Imported housing.igs', result) == (
            'Imported housing.igs — skipped 1 of 2 roots')

    def test_a_bspline_skip_is_in_the_status_line(self):
        node = type('N', (), {
            'kind': 'import_iges',
            'name': 'Nurbs',
            'params': {
                'n_skipped': 1,
                'n_roots': 1,
                'path': 'nurbs_face_20x10.igs',
            },
        })()
        result = type('R', (), {'part': type('P', (), {'_features': [node]})()})()
        assert import_status_summary('Imported Nurbs', result) == (
            'Imported Nurbs — skipped 1 of 1 roots')


class TestReadCacheAndTolerance:
    def test_the_read_cache_hands_out_copies_and_is_capped(self):
        clear_iges_read_cache()
        from kenforma.geometry.iges_import import _READ_CACHE, _cache_put
        stored = IgesReadResult(
            shape='shape', n_roots=1, doc=None, content_hash='sha256:a')
        copied = _cache_put(('k', 0, 0), stored)
        copied.content_hash = 'sha256:b'
        assert stored.content_hash == 'sha256:a'
        again = copy_iges_read_result(stored)
        again.warnings.append('x')
        assert stored.warnings == []
        for i in range(READ_CACHE_LIMIT + 2):
            _cache_put((str(i), 0, 0), IgesReadResult(
                shape=i, n_roots=1, doc=None))
        assert len(_READ_CACHE) == READ_CACHE_LIMIT
        clear_iges_read_cache()

    def test_sew_tolerance_uses_a_coarser_file_resolution(self, tmp_path):
        assert sew_tolerance_for_path(TWO_FACES) == pytest.approx(1.0e-4)
        text = TWO_FACES.read_text(encoding='ascii')
        coarse = tmp_path / 'coarse.igs'
        coarse.write_text(text.replace('1.0E-7', '1.0E-3'), encoding='ascii')
        assert sew_tolerance_for_path(coarse) == pytest.approx(1.0e-3)


class TestStepRegression:
    def test_imported_mesh_errors_default_empty_and_export_step_is_unchanged(self):
        from kenforma.geometry.step_tessellate import ImportedMeshSet
        from kenforma.export import export_step

        assert ImportedMeshSet().errors == []
        assert callable(export_step)
        source = (REPO / 'kenforma' / 'ui' / 'mainwindow.py').read_text(
            encoding='utf-8')
        step = source[source.index('def _export_step('):]
        nxt = source.find('\n    def ', source.index('def _export_step(') + 1)
        step = source[source.index('def _export_step('):nxt if nxt != -1 else None]
        assert 'export_step(' in step
        assert 'except ITARViolationError' in step
        assert '_with_wait_cursor' in step
        assert '_choose_export_path' in step
