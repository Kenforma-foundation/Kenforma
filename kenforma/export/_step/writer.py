"""STEP header / organisation and XCAF document helpers."""

from __future__ import annotations

from kenforma.config import organisation_name

from kenforma.export._step.pmi import _attach_named_face_colors, _attach_named_face_labels, _set_tdf_name


# ── STEP writer ───────────────────────────────────────────────────────────────

def _part_source_path(part):
    """Where the part's own ``.kenforma`` file lives, or ``None``.

    The runner attaches ``_source_path`` beside ``_classification``, and
    for the same reason its comment there gives: everything downstream
    is handed the Part, not the run's result, so anything that has to
    know where the part came from has to read it off the Part.

    ``None`` for a part built in a test, a notebook or the REPL, which
    have no source file — those keep the working-directory behaviour.
    """
    return getattr(part, '_source_path', None)


def _resolved_organization(part, config) -> str:
    """The organisation to stamp, resolved against the part's project.

    An explicit ``organization`` wins untouched. A value that came from
    ``kenforma.toml`` is re-resolved by walking up from the part's own
    file rather than from the working directory — ``kenforma.toml``'s
    own comment says it is "found the way git finds .git, by walking up
    from the file being run", and that "two people working on the same
    repository stamp identical output". Neither held for an export
    invoked from outside the project.

    The runner already scopes ``searching_from`` around a file it runs,
    so an export triggered *inside* a run was correct; one called later,
    from the UI or a script, was not.
    """
    if not getattr(config, 'organization_from_config', False):
        return config.organization
    source = _part_source_path(part)
    if source is None:
        return config.organization
    return organisation_name(source)


def _write_header(writer, part, config) -> None:
    """Stamp FILE_NAME with the part's name, author and organisation.

    Best-effort by design: a header that cannot be written is not worth
    failing an otherwise good export over, and the caller has already
    transferred the geometry by the time this runs.
    """
    try:
        from OCC.Core.APIHeaderSection import APIHeaderSection_MakeHeader
        from OCC.Core.TCollection import TCollection_HAsciiString

        header = APIHeaderSection_MakeHeader(writer.Model())
        name = getattr(part, 'name', None) or 'Kenforma Part'
        header.SetName(TCollection_HAsciiString(str(name)))
        header.SetAuthorValue(1, TCollection_HAsciiString(str(config.author)))
        from kenforma.export._step import step_attr
        resolved = step_attr('_resolved_organization', _resolved_organization)
        header.SetOrganizationValue(
            1, TCollection_HAsciiString(resolved(part, config)))
    except Exception:                              # noqa: BLE001
        pass


def _dedupe_warnings(warnings: list[str]) -> list[str]:
    """Each warning once, first-seen order.

    The empty-shape path used to concatenate ``evaluator.warnings``
    onto a list that already held them, so every message printed
    twice. A later path that appends the same list twice should not
    be able to bring the double back.
    """
    seen: set[str] = set()
    out: list[str] = []
    for warning in warnings:
        if warning in seen:
            continue
        seen.add(warning)
        out.append(warning)
    return out


def _enable_subshape_names() -> None:
    """Ask the CAF writer to emit TDF names on subshapes.

    Off by default in OCC. Without it the per-face labels stay in
    the document and never reach the STEP text.
    """
    from OCC.Core.Interface import Interface_Static

    if hasattr(Interface_Static, 'SetIVal'):
        try:
            Interface_Static.SetIVal('write.stepcaf.subshapes.name', 1)
            return
        except Exception:                          # noqa: BLE001
            pass
    Interface_Static.SetCVal('write.stepcaf.subshapes.name', 'ON')


def _xcaf_document_with_shape(shape, name: str, part=None, bindings=None):
    """An XCAF document holding ``shape`` as its one free shape.

    Same construction the AP242 PMI spike validated:
    ``TDocStd_Document`` takes a plain str (an ExtendedString aborts
    with ``Standard_NullObject``), and the document is created
    through the XCAF application so releasing it does not crash.

    When ``part`` is given, each bound named face gets a subshape
    label (STEP 4e / D1 §C3). Named faces that carry a colour also
    get an XCAF ColorTool presentation on those same labels.
    Geometric tolerances and size/location dimensions are attached
    by the caller when ``pmi=True``.
    """
    from OCC.Core.TDocStd import TDocStd_Document
    from OCC.Core.XCAFApp import XCAFApp_Application
    from OCC.Core.XCAFDoc import XCAFDoc_DocumentTool

    app = XCAFApp_Application.GetApplication()
    doc = TDocStd_Document('MDTV-XCAF')
    app.NewDocument('MDTV-XCAF', doc)
    shape_tool = XCAFDoc_DocumentTool.ShapeTool(doc.Main())
    label = shape_tool.AddShape(shape, False)
    _set_tdf_name(label, str(name))
    face_labels: dict[str, list] = {}
    if part is not None:
        face_labels = _attach_named_face_labels(
            shape_tool, label, shape, part, bindings=bindings)
        _attach_named_face_colors(doc, part, face_labels)
    return doc, face_labels


def _step_writer_for_header(caf_writer):
    """The underlying ``STEPControl_Writer`` the CAF writer transferred into.

    ``APIHeaderSection_MakeHeader`` wants a STEP model. The CAF writer
    owns one after ``Transfer``.
    """
    inner = getattr(caf_writer, 'Writer', None)
    if callable(inner):
        inner = inner()
    if inner is None:
        change = getattr(caf_writer, 'ChangeWriter', None)
        inner = change() if callable(change) else change
    return inner if inner is not None else caf_writer
