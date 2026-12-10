"""
kenforma.drawing.annotation
===========================
Dimensions, tolerances, notes, GD&T frames — anything that sits on
top of the geometric views in a drawing.

D2 ships:
- ``Tolerance`` ABC and ``LimitTol`` / ``BilateralTol`` / ``UnilateralTol``
- ``LinearDimension`` (Commit 5)

D3 adds:
- ``DetailCallout`` (B3) — magnification circle + leader for DetailView

D3+ adds the other dimension types (radial, diametral, angular,
ordinate, baseline) and notes / surface finish symbols.

D5 adds GD&T:
- ``FeatureControlFrame`` / ``CompositeFrame`` and their vocabulary (D5.2)
- ``compute_frame_geometry`` — the drawn box in sheet mm, one layout
  the SVG, PDF and TikZ backends all format (D5.3)
- ``DatumFeatureSymbol`` / ``DatumTarget`` — the two ways a sheet says
  where a datum is, checked against the part's declaration (D5.4)
"""

from kenforma.drawing.annotation.weld import (
    WeldGeometry,
    WeldSide,
    WeldSymbol,
    WeldType,
    compute_weld_geometry,
)
from kenforma.drawing.annotation.surface_finish import (
    LAY_ASCII,
    SurfaceFinish,
    SurfaceFinishGeometry,
    SurfaceKind,
    compute_surface_finish_geometry,
)
from kenforma.drawing.annotation.revision_block import (
    RevisionBlock,
    RevisionBlockGeometry,
    compute_revision_block_geometry,
)
from kenforma.drawing.annotation.parts_list import (
    PartsList,
    PartsListGeometry,
    compute_parts_list_geometry,
)
from kenforma.drawing.annotation.balloon import (
    Balloon,
    BalloonGeometry,
    compute_balloon_geometry,
)
from kenforma.drawing.annotation.tolerance import (
    Tolerance,
    LimitTol,
    BilateralTol,
    UnilateralTol,
    GeneralNoteTol,
    DEFAULT_TOLERANCE,
)
from kenforma.drawing.annotation.dimension import (
    LinearDimension,
    DiameterDimension,
    OriginDimension,
    ChainDimension,
)
from kenforma.drawing.annotation.detail_callout import (
    DetailCallout,
)
from kenforma.drawing.annotation.radial import (
    RadialDimension,
    DiametralDimension,
    ThroughLineDimension,
)
from kenforma.drawing.annotation.hole_callout import (
    HoleCallout,
    format_hole_callout,
    hole_bore_face,
    hole_feature,
    thread_is_left_hand,
)
from kenforma.drawing.annotation.angular import (
    AngularDimension,
)
from kenforma.drawing.annotation.ordinate import (
    OrdinateDimension,
    BaselineDimension,
)
from kenforma.drawing.annotation.datum_symbol import (
    DatumFeatureSymbol,
    DatumTarget,
    DatumSymbolGeometry,
    DatumTargetGeometry,
    compute_datum_symbol_geometry,
    compute_datum_target_geometry,
)
from kenforma.drawing.annotation.gdt import (
    Characteristic,
    Modifier,
    ToleranceZone,
    DatumReference,
    FeatureControlFrame,
    CompositeFrame,
    validate_datum_letter,
    FORM_CHARACTERISTICS,
    DIAMETRAL_ZONE_CHARACTERISTICS,
    RESERVED_DATUM_LETTERS,
    MAX_DATUM_REFERENCES,
    FrameCell,
    FrameGeometry,
    compute_frame_geometry,
)

__all__ = [
    'PartsList',
    'PartsListGeometry',
    'compute_parts_list_geometry',
    'RevisionBlock',
    'RevisionBlockGeometry',
    'compute_revision_block_geometry',
    'SurfaceFinish',
    'SurfaceFinishGeometry',
    'SurfaceKind',
    'LAY_ASCII',
    'compute_surface_finish_geometry',
    'WeldSymbol',
    'WeldGeometry',
    'WeldSide',
    'WeldType',
    'compute_weld_geometry',
    'Balloon',
    'BalloonGeometry',
    'compute_balloon_geometry',
    'Tolerance',
    'LimitTol',
    'BilateralTol',
    'UnilateralTol',
    'GeneralNoteTol',
    'DEFAULT_TOLERANCE',
    'LinearDimension',
    'DiameterDimension',
    'OriginDimension',
    'ChainDimension',
    'DetailCallout',
    'RadialDimension',
    'DiametralDimension',
    'ThroughLineDimension',
    'HoleCallout',
    'format_hole_callout',
    'hole_bore_face',
    'hole_feature',
    'thread_is_left_hand',
    'AngularDimension',
    'OrdinateDimension',
    'BaselineDimension',
    # gdt.py (D5.2)
    'Characteristic',
    'Modifier',
    'ToleranceZone',
    'DatumReference',
    'FeatureControlFrame',
    'CompositeFrame',
    'validate_datum_letter',
    'FORM_CHARACTERISTICS',
    'DIAMETRAL_ZONE_CHARACTERISTICS',
    'RESERVED_DATUM_LETTERS',
    'MAX_DATUM_REFERENCES',
    # gdt.py (D5.3) — the drawn frame, shared by every backend
    'FrameCell',
    'FrameGeometry',
    'compute_frame_geometry',
    # datum_symbol.py (D5.4) — how a sheet says "this face is datum A"
    'DatumFeatureSymbol',
    'DatumTarget',
    'DatumSymbolGeometry',
    'DatumTargetGeometry',
    'compute_datum_symbol_geometry',
    'compute_datum_target_geometry',
]
