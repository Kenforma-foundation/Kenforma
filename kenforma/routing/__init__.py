"""
kenforma.routing
================
Pipe routing helpers. M1 ships the weldment primitive behind
:meth:`kenforma.part.Part.pipe_run`; see :mod:`kenforma.routing.weldment`.
"""

from kenforma.routing.structural_profiles import (
    STRUCTURAL_CATALOG,
    AngleIron,
    CChannel,
    CircularTube,
    CutListItem,
    ISection,
    RectangularTube,
    StructuralMember,
    StructuralProfile,
    WeldmentCutList,
    build_member_shape,
    build_weldment_cut_list,
    get_structural_profile,
)
from kenforma.routing.weldment import (
    RouteError,
    RouteSegment,
    elbow_radius,
    fillet_route,
)
from kenforma.routing.flex_tube import (
    BendViolation,
    FlexTubeRoute,
    FlexTubeSpec,
    route_flex_tube,
)
from kenforma.routing.weldment_ops import (
    EndCapSpec,
    end_cap,
    trim_extend_member,
)

__all__ = [
    'BendViolation',
    'EndCapSpec',
    'FlexTubeRoute',
    'FlexTubeSpec',
    'RouteError',
    'RouteSegment',
    'elbow_radius',
    'end_cap',
    'fillet_route',
    'route_flex_tube',
    'trim_extend_member',
    'STRUCTURAL_CATALOG',
    'AngleIron',
    'CChannel',
    'CircularTube',
    'CutListItem',
    'ISection',
    'RectangularTube',
    'StructuralMember',
    'StructuralProfile',
    'WeldmentCutList',
    'build_member_shape',
    'build_weldment_cut_list',
    'get_structural_profile',
]
