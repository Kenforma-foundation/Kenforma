"""Kenforma Sheet-Metal Module (flanges, hems, bend reliefs, 3D B-Rep & 2D unfold)."""

from kenforma.sheet_metal.advanced_ops import (
    ClosedCornerResult,
    ConvertedSheetMetalResult,
    RipCorner,
    SheetMetalGussetResult,
    SketchedBendResult,
    closed_corner,
    convert_to_sheet_metal,
    sheet_metal_gusset,
    sketched_bend,
)
from kenforma.sheet_metal.flanges import (
    EdgeFlangeResult,
    MiterCorner,
    MiterFlangeResult,
    edge_flange,
    export_flat_pattern_dxf,
    miter_flange,
)
from kenforma.sheet_metal.jog_and_tables import (
    BendTable,
    FormingAnnotation,
    FormingToolResult,
    SheetJogResult,
    forming_tool,
    sheet_jog,
)
from kenforma.sheet_metal.sheet_metal import (
    BendReliefSpec,
    FlangeSpec,
    SheetMetalPart,
)
from kenforma.sheet_metal.tab_and_loft import (
    LoftedBendResult,
    SlotGeometry,
    TabAndSlotResult,
    TabGeometry,
    lofted_bend,
    tab_and_slot,
)
from kenforma.sheet_metal.unfold import (
    BendLine,
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
    unfold_sheet_metal,
)

__all__ = [
    "BendLine",
    "BendReliefSpec",
    "BendTable",
    "ClosedCornerResult",
    "ConvertedSheetMetalResult",
    "EdgeFlangeResult",
    "FlangeSpec",
    "FlatPattern",
    "FormingAnnotation",
    "FormingToolResult",
    "LoftedBendResult",
    "MiterCorner",
    "MiterFlangeResult",
    "RipCorner",
    "SheetJogResult",
    "SheetMetalGussetResult",
    "SheetMetalPart",
    "SketchedBendResult",
    "SlotGeometry",
    "TabAndSlotResult",
    "TabGeometry",
    "closed_corner",
    "compute_bend_allowance",
    "compute_bend_deduction",
    "compute_outside_setback",
    "convert_to_sheet_metal",
    "edge_flange",
    "export_flat_pattern_dxf",
    "forming_tool",
    "lofted_bend",
    "miter_flange",
    "sheet_jog",
    "sheet_metal_gusset",
    "sketched_bend",
    "tab_and_slot",
    "unfold_sheet_metal",
]
