"""
kenforma.ui.new_document
========================
File → New is a live blank Part: origin, the three datum planes,
and the default file template. No solid.

No Qt. The window writes :data:`BLANK_PART_SOURCE` and loads
:func:`blank_part` so the tree does not wait on F5. Tests pin
the same values without a display.

What this slice is
------------------
* New (and the startup empty document) lands millimetres,
  degrees, ``Material.default()``, origin, and XY / XZ / YZ.
* The viewport ground grid is the shader's existing 0.02 m
  pitch (20 mm). There is no per-document grid field; New
  does not invent one.
* A featureless Part compiles to an empty distance field,
  not the 100 mm placeholder cube.

What this slice is not
----------------------
* DualBrep / CADFS (parked).
* The hour-path sample or any other teaching solid.
* A second grid setting.
"""

from __future__ import annotations

from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


#: Decision strings the window and the tests share.
NEW_PART_NAME = 'Part'
NEW_PART_STATUS = 'Blank part — XY, XZ, YZ origin.'
DATUM_PLANE_LABELS = ('XY Plane', 'XZ Plane', 'YZ Plane')
DATUM_PLANE_KEYS = ('XY_plane', 'XZ_plane', 'YZ_plane')

#: Half-extent of the placeholder cube ``sdf_box(p, vec3(0.05, …))``.
#: 0.05 m on a side from the origin is a 100 mm cube. File → New
#: must not emit it.
PLACEHOLDER_SOLID = 'sdf_box(p, vec3(0.05'
EMPTY_FIELD_DISTANCE = 1e9
EMPTY_FIELD_GLSL = (
    '\nfloat sdf_scene(vec3 p) {\n'
    '    float d1 = 1e9;\n'
    '    return d1;\n'
    '}\n'
)

#: ``kenforma/ui/gl/shaders.py`` draws the ground with
#: ``fract(gp.xz / 0.02)``. 0.02 m is 20 mm, the template length.
VIEWPORT_GROUND_GRID_M = 0.02


BLANK_PART_SOURCE = """\
# Classification: UNCONTROLLED
# File → New. Origin + XY / XZ / YZ. No solid.
# Units: millimetres and degrees. Material: Material.default().
# Viewport ground grid stays the shader pitch (0.02 m = 20 mm).

from kenforma.units import UnitSystem
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
reg   = ColorRegistry()

part = Part(
    name     = 'Part',
    units    = units,
    material = Material.default(),
    registry = reg,
)
"""


def blank_part_source(name: str = NEW_PART_NAME) -> str:
    """The File → New template with ``Part(name=…)`` set to *name*."""
    chosen = str(name or NEW_PART_NAME)
    return BLANK_PART_SOURCE.replace(
        "name     = 'Part'",
        f'name     = {chosen!r}',
        1,
    )


def blank_part() -> Part:
    """Live blank Part File → New loads without waiting for F5.

    Same units, material, name, origin, and datum planes as
    :data:`BLANK_PART_SOURCE`. No sketches and no solid.
    """
    from kenforma.color import ColorRegistry

    return Part(
        name=NEW_PART_NAME,
        units=UnitSystem('mm', 'degree'),
        material=Material.default(),
        registry=ColorRegistry(),
    )


def part_is_featureless(part) -> bool:
    """True when ``part`` has no feature-tree nodes.

    The check lives in :func:`kenforma.ui.gl.compiler.part_is_featureless`.
    File → New and the viewport ask it through this name. The
    compiler's empty field and its point-box extents call the
    same function, so the two cannot drift, and ``ui/gl`` does
    not import back up into ``ui``.
    """
    from kenforma.ui.gl.compiler import part_is_featureless as _gl
    return _gl(part)


def is_blank_part_source(source: str) -> bool:
    """True when ``source`` is the blank-part starter (not a solid)."""
    text = source or ''
    return (
        'part = Part(' in text
        and "name     = 'Part'" in text
        and "UnitSystem('mm', 'degree')" in text
        and 'Material.default()' in text
        and 'part.extrude' not in text
        and 'first_hour' not in text
    )


def template_units_match(part) -> bool:
    """Length is millimetres and angle is degrees."""
    units = getattr(part, 'units', None)
    if units is None:
        return False
    return units.length == mm and units.angle == degree


def tree_is_datums_only(names) -> bool:
    """True when the tree is the three origin planes and nothing else."""
    labels = tuple(str(n) for n in names if n)
    return labels == DATUM_PLANE_LABELS


def part_paints_a_solid(part) -> bool:
    """True when ``load_part`` should compile a body.

    A blank File → New Part has no features and no imported mesh.
    Compiling that used to emit the 100 mm placeholder box.
    """
    if part is None:
        return False
    if int(getattr(part, 'n_features', 0) or 0) > 0:
        return True
    try:
        from kenforma.geometry.step_import import imported_feature_nodes
        return bool(imported_feature_nodes(part))
    except (ImportError, AttributeError, TypeError):
        return False


def scene_glsl_for_part(part) -> str:
    """GLSL a featureless ``load_part`` uploads.

    Featureless is the empty field, never the 100 mm box. A part
    with a solid still goes through the compiler.
    """
    if part_paints_a_solid(part):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        return GlslSdfCompiler().compile(part)
    return EMPTY_FIELD_GLSL


# ``KenformaGLViewport.load_part`` wraps the compiler output with
# ``uPartPoseInv`` / ``sdf_scene_unposed``. Field eval has no
# uniforms; peel that layer so a blank part is still empty space
# and a real solid is still a solid. Keep in lock-step with
# ``wrap_sdf_scene_with_part_pose``.
_POSE_WRAPPER_UNIFORM = 'uniform mat4 uPartPoseInv = mat4(1.0);\n'
_POSE_WRAPPER_SCENE = (
    '\nfloat sdf_scene(vec3 p) {\n'
    '    return sdf_scene_unposed((uPartPoseInv * vec4(p, 1.0)).xyz);\n'
    '}\n'
)


def _unposed_scene_glsl(glsl: str) -> str:
    """Restore the unposed ``sdf_scene`` if a pose wrapper is present."""
    text = glsl or ''
    if 'sdf_scene_unposed' not in text:
        return text
    stripped = text.replace(_POSE_WRAPPER_UNIFORM, '', 1)
    stripped = stripped.replace(_POSE_WRAPPER_SCENE, '', 1)
    return stripped.replace(
        'float sdf_scene_unposed(vec3 p)', 'float sdf_scene(vec3 p)', 1)


def scene_distance_at(glsl: str, point=(0.0, 0.0, 0.0)) -> float:
    """Signed distance of uploaded ``sdf_scene`` at ``point`` (metres).

    This is the N1 pin: it reads the field, not FakeGL ``cleared``.
    A 100 mm placeholder box is inside (negative) at the origin.
    A constant ``1e9`` field is empty space; ``compile_field`` wants
    a per-point float, so a constant return is broadcast through ``p``.
    """
    import numpy as np
    from kenforma.gpu.glsl_eval import GlslFieldError, compile_field

    text = _unposed_scene_glsl(glsl) or EMPTY_FIELD_GLSL
    pts = np.asarray([point], dtype=float)
    try:
        return float(np.ravel(compile_field(text)(pts))[0])
    except GlslFieldError as exc:
        if 'returned a vector, not a float' not in str(exc):
            raise
    # Constant empty field (``float d1 = 1e9; return d1;``).
    patched = text.replace(
        'return d1;', 'return d1 + 0.0 * p.x;').replace(
        'return 1e9;', 'return 1e9 + 0.0 * p.x;')
    return float(np.ravel(compile_field(patched)(pts))[0])


def scene_is_empty_field(glsl: str) -> bool:
    """True when the uploaded SDF is infinite distance, not a solid."""
    text = _unposed_scene_glsl(glsl)
    if PLACEHOLDER_SOLID in text:
        return False
    try:
        return scene_distance_at(text) >= EMPTY_FIELD_DISTANCE * 0.5
    except (ValueError, TypeError, SyntaxError):
        return False
