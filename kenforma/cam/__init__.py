"""
kenforma.cam
============
AI-native 2.5D / 3-axis CAM toolpath generation and ISO G-code emission.
Pure Python + NumPy — zero OCC imports.
"""

from kenforma.cam.drilling_and_post import (
    POST_PROFILES,
    DrillingOperation,
    DrillTool,
    HoleOpSpec,
    PostProcessorProfile,
    emit_post_gcode,
    generate_drilling_toolpath,
    generate_helical_ramp_entry,
)
from kenforma.cam.toolpath import (
    CuttingParams,
    EndMillTool,
    ToolpathMove,
    ToolpathOperation,
    compute_cycle_time_s,
    emit_gcode,
    generate_contour_toolpath,
    generate_facing_toolpath,
    generate_pocket_toolpath,
    verify_gouge_free,
)

__all__ = [
    'EndMillTool',
    'CuttingParams',
    'ToolpathMove',
    'ToolpathOperation',
    'generate_facing_toolpath',
    'generate_contour_toolpath',
    'generate_pocket_toolpath',
    'compute_cycle_time_s',
    'verify_gouge_free',
    'emit_gcode',
    'DrillTool',
    'HoleOpSpec',
    'DrillingOperation',
    'PostProcessorProfile',
    'POST_PROFILES',
    'generate_drilling_toolpath',
    'generate_helical_ramp_entry',
    'emit_post_gcode',
]
