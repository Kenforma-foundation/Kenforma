"""
kenforma.sketch
===============
Sketch entities for Kenforma parametric CAD.

Submodules
----------
_base       — SketchPlane, Point2D, ConstraintExpr, SketchEntity
_entities   — SketchPoint, SketchLine, SketchArc, SketchCircle,
               SketchConstruction, SketchCurve, SketchStyleSpline, SketchText,
               SketchPicture
_blocks     — SketchBlock / insert_block (named definitions, rigid instances)
_sketch     — Sketch (the main parametric sketch object)
_linked     — intersection_curve / silhouette / face_curves (live link)
_convert    — Sketch.convert / live convert source persistence
_trim       — plan_trim / Sketch.trim (line, arc, and circle)
_extend     — plan_extend / Sketch.extend (line or arc to line, arc, circle)
_split      — plan_split / Sketch.split (line, arc, or two-point circle)
_replace    — Sketch.replace_entity (keeps downstream references)
_repair     — Sketch.check / Sketch.repair / SketchIssue

All public names are re-exported from this package so existing code
like `from kenforma.sketch import Sketch, SketchPlane` continues to work.
"""

from kenforma.sketch._base import (
    SketchPlane,
    Point2D,
    ConstraintExpr,
    ConstraintOrigin,
    SketchEntity,
)

from kenforma.sketch._entities import (
    ArcEndOffCircleError,
    ArcStartOnCentreError,
    ConicDegenerateError,
    ConicRhoError,
    ParabolaOffCurveError,
    SketchPoint,
    SketchLine,
    SketchArc,
    SketchCircle,
    SketchConstruction,
    SketchCurve,
    SketchConic,
    SketchParabola,
    SketchStyleSpline,
    SketchText,
    SketchPicture,
)
from kenforma.sketch._infinite_line import (
    InfiniteLineError,
    SketchInfiniteLine,
)
from kenforma.sketch._close_to_model import (
    SKETCH_CLOSE_TO_MODEL_FORMAT,
    CloseToModelError,
)

from kenforma.sketch._blocks import (
    SKETCH_BLOCK_FORMAT,
    MSG_DUPLICATE,
    MSG_EMPTY,
    MSG_NAME,
    MSG_SCALE,
    MSG_UNKNOWN,
    BlockError,
    SketchBlock,
    SketchBlockInstance,
)
from kenforma.sketch._sketch import Sketch
from kenforma.geometry.model_curve import ModelCurve, PierceError
from kenforma.sketch._linked import (
    LINKED_SOURCE_MISSING,
    LinkedError,
    LinkedPolyline,
    LinkedSource,
    SKETCH_LINKED_FORMAT,
)
from kenforma.sketch._convert import (
    ConvertError,
    ConvertSource,
    LIVE_CONVERT_SOURCE_MISSING,
    SKETCH_CONVERT_FORMAT,
)

from kenforma.sketch._trim import (
    ArcPiece,
    LinePiece,
    TrimError,
    TrimPlan,
    plan_trim,
)
from kenforma.sketch._extend import ExtendError, ExtendPlan, plan_extend
from kenforma.sketch._fates import ConstraintFate
from kenforma.sketch._split import SplitError, SplitPlan, plan_split
from kenforma.sketch._replace import (
    MSG_ALIAS_CYCLE,
    MSG_ALIAS_NEW,
    MSG_DEGENERATE,
    MSG_FORMAT,
    MSG_FORMAT_INT,
    MSG_FORMAT_REQUIRED,
    MSG_KIND,
    MSG_MISSING_NEW,
    MSG_MISSING_OLD,
    MSG_OFF_CIRCLE,
    MSG_ORIGIN,
    MSG_ORIGIN_NEW,
    MSG_RECORD,
    MSG_SAME,
    MSG_TYPE,
    MSG_WRAPS,
    SKETCH_REPLACE_FORMAT,
    ReplaceError,
)

from kenforma.sketch._corner import SketchCornerError
from kenforma.sketch.transform import (
    SketchTransformError,
    circular_pattern_entities,
    linear_pattern_entities,
    mirror_entities,
    move_entities,
    rotate_entities,
    scale_entities,
    stretch_entities,
)
from kenforma.sketch._autoconstrain import infer_relations
from kenforma.sketch._repair import SketchIssue
from kenforma.sketch.curvature_comb import (
    CurvatureCombResult,
    CurvatureSample,
    compute_curvature_comb,
)

__all__ = [
    'SketchPlane',
    'ConstraintExpr',
    'ConstraintOrigin',
    'SketchEntity',
    'ArcEndOffCircleError',
    'ArcStartOnCentreError',
    'ConicDegenerateError',
    'ConicRhoError',
    'ParabolaOffCurveError',
    'SketchPoint',
    'SketchLine',
    'SketchArc',
    'SketchCircle',
    'SketchConstruction',
    'SketchCurve',
    'SketchConic',
    'SketchParabola',
    'SketchStyleSpline',
    'SketchText',
    'SketchPicture',
    'InfiniteLineError',
    'SketchInfiniteLine',
    'SKETCH_CLOSE_TO_MODEL_FORMAT',
    'CloseToModelError',
    'Sketch',
    'ModelCurve',
    'PierceError',
    'LINKED_SOURCE_MISSING',
    'LinkedError',
    'LinkedPolyline',
    'LinkedSource',
    'SKETCH_LINKED_FORMAT',
    'ConvertError',
    'ConvertSource',
    'LIVE_CONVERT_SOURCE_MISSING',
    'SKETCH_CONVERT_FORMAT',
    'SKETCH_BLOCK_FORMAT',
    'MSG_DUPLICATE',
    'MSG_EMPTY',
    'MSG_NAME',
    'MSG_SCALE',
    'MSG_UNKNOWN',
    'BlockError',
    'SketchBlock',
    'SketchBlockInstance',
    'ArcPiece',
    'LinePiece',
    'TrimError',
    'TrimPlan',
    'plan_trim',
    'ExtendError',
    'ExtendPlan',
    'plan_extend',
    'ConstraintFate',
    'SplitError',
    'SplitPlan',
    'plan_split',
    'SKETCH_REPLACE_FORMAT',
    'MSG_ALIAS_CYCLE',
    'MSG_ALIAS_NEW',
    'MSG_DEGENERATE',
    'MSG_FORMAT',
    'MSG_FORMAT_INT',
    'MSG_FORMAT_REQUIRED',
    'MSG_KIND',
    'MSG_MISSING_NEW',
    'MSG_MISSING_OLD',
    'MSG_OFF_CIRCLE',
    'MSG_ORIGIN',
    'MSG_ORIGIN_NEW',
    'MSG_RECORD',
    'MSG_SAME',
    'MSG_TYPE',
    'MSG_WRAPS',
    'ReplaceError',
    'SketchCornerError',
    'SketchTransformError',
    'circular_pattern_entities',
    'linear_pattern_entities',
    'mirror_entities',
    'move_entities',
    'rotate_entities',
    'scale_entities',
    'stretch_entities',
    'infer_relations',
    'SketchIssue',
]
