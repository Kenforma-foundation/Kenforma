"""
kenforma.export
===============
File export backends for Kenforma.

Currently implemented
---------------------
step    — STEP AP214 via pythonocc-core (B-rep reconstruction at export time)
iges    — IGES 5.3 via IGESCAFControl / IGESControl (solids, surfaces,
          units, XCAF names and colours)
stl     — Watertight triangle mesh (millimetres in the file) via
          BRepMesh_IncrementalMesh and StlAPI_Writer

Planned (Round 2)
-----------------
obj     — Wavefront OBJ for visualization
dxf     — DXF 2D sketch export
"""

from kenforma.export._step.ap242_pmi import (
    PMI_SCHEMA_VERSION,
    SUPPORTED_CHARACTERISTICS,
    SUPPORTED_MODIFIERS,
    DatumFeature,
    GDTFrame,
    StepPMIExportResult,
    build_pmi_sidecar_dict,
    export_step_ap242_pmi,
)
from kenforma.geometry.step_pmi_read import (
    StepPMIReadResult,
    read_step_pmi,
)
from kenforma.export.iges import (
    IgesExportConfig,
    IgesExportResult,
    IgesExporter,
    export_iges,
)
from kenforma.export.step import (
    BooleanBuildError,
    StepExporter,
    export_step,
    ExportError,
    ExportUnavailableError,
    ITARViolationError,
    PMIUnavailable,
    PMIUnbound,
)
from kenforma.export.gltf import (
    GltfExportResult,
    GltfMeshInstance,
    export_glb,
    export_gltf,
    read_glb_summary,
)
from kenforma.export.stl import (
    StlExportResult,
    export_stl,
)

# The three error types are re-exported because callers that handle an
# export failure reach for them here, next to ``export_step``. The UI's
# Export -> STEP action did exactly that and raised ImportError on every
# click, from the root commit until round four, because it could not be
# reached from this package. Anything a public caller has to catch
# belongs in this namespace.
__all__ = [
    'BooleanBuildError',
    'StepExporter',
    'export_step',
    'IgesExporter',
    'IgesExportConfig',
    'IgesExportResult',
    'export_iges',
    'ExportError',
    'ExportUnavailableError',
    'ITARViolationError',
    'PMIUnavailable',
    'PMIUnbound',
    'StlExportResult',
    'export_stl',
    'GltfExportResult',
    'GltfMeshInstance',
    'export_glb',
    'export_gltf',
    'read_glb_summary',
    'PMI_SCHEMA_VERSION',
    'SUPPORTED_CHARACTERISTICS',
    'SUPPORTED_MODIFIERS',
    'DatumFeature',
    'GDTFrame',
    'StepPMIExportResult',
    'StepPMIReadResult',
    'build_pmi_sidecar_dict',
    'export_step_ap242_pmi',
    'read_step_pmi',
]
