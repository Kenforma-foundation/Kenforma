"""STEP assembly export via located XCAF components.

Lives beside ``step.py`` / ``_step/`` so the public facade stays a
re-export and the 1 MB tracked-file cap is not retouched.
One prototype per unique part; each instance is a ``TopLoc_Location``
(shared TShape). Face names stay on the prototype in the part-local
frame. Boolean inputs are not this path. Drawing HLR is not this path:
``project_assembly`` evaluates each instance, so each HLR instance has
its own TShape.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.assembly.explode import instance_export_transform
from kenforma.export.step import (
    ExportError,
    ExportUnavailableError,
    FeatureEvaluator,
    ITARViolationError,
    StepExportResult,
    _attach_named_face_colors,
    _attach_named_face_labels,
    _bind_active_faces,
    _count_faces,
    _dedupe_warnings,
    _enable_subshape_names,
    _occ_available,
    _set_tdf_name,
    _step_writer_for_header,
    _write_header,
)


def _is_assembly(obj) -> bool:
    """True for a Kenforma ``Assembly`` (duck-typed to avoid the import)."""
    return (
        obj is not None
        and type(obj).__name__ == 'Assembly'
        and hasattr(obj, 'instances')
    )


def _assembly_proto_key(part):
    """Share one XCAF prototype across instances of the same solid."""
    try:
        from kenforma.geometry.hashing import part_geometry_hash

        digest = part_geometry_hash(part)
    except Exception:
        digest = None
    if digest:
        return ('hash', digest)
    return ('id', id(part))


def step_export_matrix(instance, config=None):
    """The 4×4 SI placement XCAF writes for ``instance``.

    Solved by default. ``config.exploded`` or ``config.explode_view``
    is the only way to write the explode overlay.
    """
    exploded = bool(getattr(config, 'exploded', False))
    explode_view = getattr(config, 'explode_view', None)
    return instance_export_transform(
        instance, exploded=exploded, explode_view=explode_view,
    )


def _add_xcaf_component(shape_tool, assembly, proto, loc):
    """``AddComponent`` returning the component label when the wrap does."""
    add = getattr(shape_tool, 'AddComponent', None)
    if not callable(add):
        raise ExportError('XCAF ShapeTool.AddComponent is missing')
    try:
        return add(assembly, proto, loc)
    except TypeError:
        shape = shape_tool.GetShape(proto)
        return add(assembly, shape, loc)


def _xcaf_backend():
    """OCC + gp_Trsf constructors the XCAF writer uses.

    Isolated so a test can stub the backend and still execute the
    ``step_export_matrix`` placement line.
    """
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.TopLoc import TopLoc_Location
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    from kenforma.geometry.located import gp_trsf_from_si_matrix

    return (
        TDocStd_Document,
        TopLoc_Location,
        XCAFApp_Application,
        XCAFDoc_DocumentTool,
        gp_trsf_from_si_matrix,
    )


def _caf_write_backend():
    """OCC STEP writer the assembly export uses.

    Isolated so a test can stub the writer and still execute the
    ``_xcaf_document_with_assembly`` placement with the caller's config.
    """
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.Interface import Interface_Static
    from OCC.Core.STEPCAFControl import STEPCAFControl_Writer

    return IFSelect_RetDone, Interface_Static, STEPCAFControl_Writer


def _xcaf_document_with_assembly(assembly, config=None):
    """XCAF assembly: one prototype per unique part, located components.

    Face names are attached on the prototype in the part-local frame.
    Instance placement is a ``TopLoc_Location`` (shared TShape), not
    a deep-copied solid. This is STEP export only — HLR evaluates
    each instance separately and does not share that prototype.
    """
    (
        TDocStd_Document,
        TopLoc_Location,
        XCAFApp_Application,
        XCAFDoc_DocumentTool,
        gp_trsf_from_si_matrix,
    ) = _xcaf_backend()

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    root = shape_tool.NewShape()
    _set_tdf_name(
        root, str(getattr(assembly, 'name', None) or 'Kenforma Assembly'))

    protos: dict = {}
    warnings: list[str] = []
    n_solids = 0
    placed = 0

    from kenforma.assembly.subassembly import iter_world_leaves

    # Flat: parts inside unsuppressed subassemblies are placed under
    # the root at their world transforms (no nested product structure).
    for instance in iter_world_leaves(assembly):
        if bool(getattr(instance, 'suppressed', False)):
            continue
        part = getattr(instance, 'part', None)
        if part is None:
            continue
        key = _assembly_proto_key(part)
        if key not in protos:
            evaluator = FeatureEvaluator(part)
            try:
                compound, shapes = evaluator.evaluate()
            except Exception as exc:
                raise ExportError(
                    f'Feature evaluation failed for instance '
                    f'{getattr(instance, "name", "?")!r}: {exc}'
                ) from exc
            warnings.extend(evaluator.warnings)
            proto = shape_tool.AddShape(compound, False)
            _set_tdf_name(
                proto, str(getattr(part, 'name', None) or 'part'))
            try:
                bindings = _bind_active_faces(compound, part)
                face_labels = _attach_named_face_labels(
                    shape_tool, proto, compound, part, bindings=bindings)
                _attach_named_face_colors(doc, part, face_labels)
            except Exception as exc:                   # noqa: BLE001
                warnings.append(
                    f'Named-face labels skipped on '
                    f'{getattr(part, "name", "?")!r}: '
                    f'{type(exc).__name__}: {exc}')
            protos[key] = proto
            n_solids += len(shapes)
        loc = TopLoc_Location(
            gp_trsf_from_si_matrix(step_export_matrix(instance, config)))
        comp = _add_xcaf_component(shape_tool, root, protos[key], loc)
        inst_name = getattr(instance, 'name', None)
        if comp is not None and inst_name:
            _set_tdf_name(comp, str(inst_name))
        placed += 1

    updater = getattr(shape_tool, 'UpdateAssemblies', None)
    if callable(updater):
        updater()

    assembled = None
    getter = getattr(shape_tool, 'GetShape', None)
    if callable(getter):
        try:
            assembled = getter(root)
        except Exception:                              # noqa: BLE001
            assembled = None
    n_faces = _count_faces(assembled) if assembled is not None else 0
    return doc, {
        'n_shapes': placed,
        'n_solids': n_solids,
        'n_faces': n_faces,
        'n_protos': len(protos),
        'n_instances': placed,
        'warnings': _dedupe_warnings(warnings),
    }


def _export_assembly_step(assembly, output_path, config) -> StepExportResult:
    """Write an assembly STEP with located XCAF components."""
    from kenforma.runner import Classification

    output_path = Path(output_path)
    classification = getattr(assembly, 'classification_level', None)
    if classification is None:
        raw = getattr(assembly, 'classification', None)
        if raw is not None:
            try:
                classification = Classification[str(raw)]
            except Exception:
                classification = raw
    if classification in (Classification.ITAR, Classification.CLASSIFIED):
        if not config.allow_itar:
            name = getattr(assembly, 'name', None) or 'assembly'
            raise ITARViolationError(
                f"Assembly '{name}' is "
                f"{getattr(classification, 'value', classification)}. "
                f"Set allow_itar=True in StepExportConfig to override."
            )

    if not _occ_available():
        raise ExportUnavailableError(
            "pythonocc-core is required for STEP export.\n"
            "Install: conda install -c conda-forge pythonocc-core"
        )

    warnings: list[str] = []
    if config.pmi:
        warnings.append(
            'PMI skipped: assembly STEP export is geometry-only.')

    try:
        doc, meta = _xcaf_document_with_assembly(assembly, config)
    except ExportError as exc:
        return StepExportResult(success=False, errors=[str(exc)])
    except Exception as exc:
        return StepExportResult(
            success=False,
            errors=[f'Feature evaluation failed: {exc}'],
        )

    warnings.extend(meta['warnings'])
    n_shapes = meta['n_shapes']
    n_faces = meta['n_faces']
    if n_shapes == 0:
        return StepExportResult(
            success=False,
            n_shapes=0,
            n_faces=0,
            errors=[
                'Assembly has no instance with a resolved part, '
                'so there is nothing to export.'
            ],
            warnings=warnings,
        )

    try:
        IFSelect_RetDone, Interface_Static, STEPCAFControl_Writer = (
            _caf_write_backend()
        )

        writer = STEPCAFControl_Writer()
        schema = config.scheme.value
        Interface_Static.SetCVal('write.step.schema', schema)
        Interface_Static.SetCVal('write.step.unit', 'MM')
        _enable_subshape_names()
        if hasattr(writer, 'SetNameMode'):
            writer.SetNameMode(True)
        if hasattr(writer, 'SetColorMode'):
            writer.SetColorMode(True)

        transferred = writer.Transfer(doc)
        if transferred is False:
            return StepExportResult(
                success=False,
                n_shapes=n_shapes,
                n_faces=n_faces,
                errors=[
                    'STEPCAFControl_Writer.Transfer() refused the document'
                ],
                warnings=warnings,
            )
        _write_header(_step_writer_for_header(writer), assembly, config)
        status = writer.Write(str(output_path))
        if status != IFSelect_RetDone:
            return StepExportResult(
                success=False,
                n_shapes=n_shapes,
                n_faces=n_faces,
                errors=[
                    f'STEPCAFControl_Writer.Write() returned status {status}'
                ],
                warnings=warnings,
            )
    except ExportError as exc:
        return StepExportResult(
            success=False,
            n_shapes=n_shapes,
            n_faces=n_faces,
            errors=[str(exc)],
            warnings=warnings,
        )
    except Exception as exc:
        return StepExportResult(
            success=False,
            n_shapes=n_shapes,
            n_faces=n_faces,
            errors=[f'STEP write failed: {exc}'],
            warnings=warnings,
        )

    file_size = output_path.stat().st_size if output_path.exists() else 0
    return StepExportResult(
        success=True,
        path=output_path,
        n_shapes=n_shapes,
        n_faces=n_faces,
        file_size_bytes=file_size,
        warnings=warnings,
        errors=[],
    )
