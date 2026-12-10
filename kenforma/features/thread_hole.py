"""
kenforma.features.thread_hole
=============================
Self-registering plugin for ``Part.thread_hole`` (Monolith Burn-Down Wave 10).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.constants import INCH_TO_METER
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


def _blind_hole_fit_warning(
    part,
    plane,
    cut_depth_amb,
    depth_amb,
    major_amb,
    *,
    spec,
    direction: Optional[str] = None,
) -> Optional[str]:
    """Warn when a hole recorded as blind is cutting straight through."""
    from kenforma.geometry import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    if frame is None:
        return None

    axis = max(range(3), key=lambda i: abs(frame.normal[i]))
    if abs(frame.normal[axis]) < 0.5:
        return None
    cut_dir = part._entry_cut_direction(plane, direction)

    lo, hi = part._unposed_bbox_si()
    if lo == (0.0, 0.0, 0.0) and hi == (0.0, 0.0, 0.0):
        return None

    entry_si = frame.origin[axis]
    far_si = lo[axis] if cut_dir.startswith('-') else hi[axis]
    available_si = abs(entry_si - far_si)
    available_amb = float(
        Q_(available_si, 'meter').to(part._units.length).magnitude)

    if cut_depth_amb <= available_amb:
        return None

    unit = part._units.length
    allowance_amb = 1.5 * major_amb
    message = (
        f"thread_hole({spec}, blind=True) bores {cut_depth_amb:.3f} "
        f"{unit} but only {available_amb:.3f} {unit} of material lies "
        f"below the entry face, so the hole is a through-bore while its "
        f"metadata says blind — a STEP export would describe a blind "
        f"hole this part does not have. The bore is the "
        f"{depth_amb:.3f} {unit} thread depth plus a "
        f"{allowance_amb:.3f} {unit} allowance for the tap to reach "
        f"it. Either thicken the material, reduce depth=, or pass "
        f"through=True if the hole is meant to go through."
    )
    if allowance_amb > available_amb:
        message += (
            " Note that the allowance alone exceeds the material, so "
            "no thread depth would make this hole blind."
        )
    return message


def thread_hole(
    self,
    plane:      Optional['ReferencePlane'] = None,
    center:     object                       = None,   # default: (0,0) at part axis
    spec:       str                         = 'M8x1.25',
    depth:      Union[float, object]        = None,
    blind:      bool                        = True,
    through:    bool                        = False,
    chamfer:    bool                        = True,
    engagement: float                       = 75.0,
    hand:       Optional[str]               = None,
    left_handed: Optional[bool]             = None,
    direction:  Optional[str]               = None,
    name:       Optional[str]               = None,
) -> 'FeatureNode':
    """
    Tapped (female) thread hole. Adds the geometry a manufacturer would
    actually machine: a tap-drill bore plus optional entry chamfer.

    The actual helical threads are NOT modelled. The bore is rendered at
    the tap-drill diameter, which leaves a small step-down to minor
    diameter that visually reads as 'this is a tapped hole'. STEP export
    tags the cylindrical face with the thread spec for downstream cosmetic-
    thread display in NX/SolidWorks/etc.

    Parameters
    ----------
    plane : ReferencePlane
        The face the hole enters through. **Required** — there is no
        default. The bore is cut inward from this face, along the
        plane's negative normal, so naming the wrong face produces a
        hole that removes no material. For a slab extruded +Z from the
        XY plane, the entry face is
        ``part.offset_plane(part.XY_plane, offset=THICKNESS)``.
        To enter from the opposite side (a face whose normal
        points away from the body), pass ``direction='+Z'`` or
        ``offset_plane(..., flip=True)``.
    center : tuple of (x, y)
        Hole centre on that plane, in ambient units.
    spec : str
        Thread spec (e.g. 'M8x1.25', '1/4-20', 'G1/2'). See
        ``kenforma.thread.thread_spec`` for accepted forms.
    depth : float
        Functional thread depth, in ambient units. Required.
    blind : bool
        If True (default), the bore is extended by ``1.5 × major_dia`` past
        the thread depth so a bottoming tap can cut full threads to the
        functional depth without bottoming out (ASME B1.1 recommendation).
        Ignored when ``through=True``.
    through : bool
        If True, the bore goes all the way through. ``depth`` is the
        functional travel of the cut and ``blind`` is ignored. The
        modelled cut adds a 1 mm through-clearance
        (``THROUGH_CLEARANCE_SI``) so the exit face breaks — not
        a half inch.
    chamfer : bool
        If True (default), record a chamfer in the feature metadata for
        STEP export. NOTE: in v1, the chamfer is NOT modelled in the
        viewport SDF — only tagged in metadata. See "v1 limitations" below.
    engagement : float
        Tap-drill calculation engagement percent (default 75, the industry
        standard from ASME B1.1 / ISO 724).
    hand : {'right', 'left'}, optional
        Thread hand. Default ``'right'``. Stamped as ``thread_hand``
        beside ``thread_spec``. The helix is not modelled — this is
        authoring / export / callout truth, not a second solid.
    left_handed : bool, optional
        Alternate spelling of ``hand='left'``. Must agree with
        ``hand`` when both are given.
    direction : {'-Z', '+Z', ...}, optional
        Cut travel, same spelling as ``cut_extrude``. Default
        ``'-Z'`` follows the plane's negative normal. ``'+Z'``
        (or a flipped entry plane) enters the opposite side.
    name : str, optional
        Feature name. Auto-generated if omitted.

    v1 limitations
    --------------
    - The bore is drawn as a through-cut in the viewport regardless of
      ``blind`` or ``through``: the underlying cut_extrude SDF emitter
      auto-pierces the body. ``blind=True`` is faithfully recorded in
      the feature metadata so STEP export can emit a blind hole, but
      the live viewport will show a through-bore.
    - The entry chamfer is recorded in metadata but not modelled in
      the viewport SDF. STEP export can read it to emit a cosmetic
      chamfer.

    Returns
    -------
    FeatureNode
        The cut_extrude feature representing the bore. Thread metadata
        is attached to ``feature.params`` for STEP export to consume.
    """
    self._require_entry_plane(
        plane, _method='Part.thread_hole',
        _what='the hole enters through')
    cut_dir = self._entry_cut_direction(plane, direction)

    from kenforma.part._hole import through_clearance_amb
    from kenforma.thread import thread_hand as _thread_hand
    from kenforma.thread import thread_spec as _thread_spec
    s = _thread_spec(spec, engagement=engagement)
    hand_stamp = _thread_hand(hand=hand, left_handed=left_handed)

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)

    major_amb = _amb(s.major_dia)
    tap_amb   = _amb(s.tap_drill)

    if depth is None:
        raise ValueError("thread_hole requires depth=")
    depth_si = self._to_si_length(depth, _method='Part.thread_hole', _arg_name='depth')

    depth_amb = float(Q_(depth_si, 'meter').to(u.length).magnitude)
    if through:
        cut_depth_amb = depth_amb + through_clearance_amb(u)
    elif blind:
        cut_depth_amb = depth_amb + 1.5 * major_amb
    else:
        cut_depth_amb = depth_amb

    blind_warning = None
    if blind and not through:
        blind_warning = _blind_hole_fit_warning(
            self, plane, cut_depth_amb, depth_amb, major_amb, spec=s.name,
            direction=cut_dir)

    feature_name = name or self._auto_name(f'Tap_{s.name.replace("/","_")}')

    cx, cy = self._extract_center(center, _method="Part.thread_hole")
    tap_radius_amb = tap_amb / 2.0

    tap_radius = Q_(tap_radius_amb, u.length)
    bore_sketch_name = f'{feature_name}_bore_sk'
    @self.sketch(plane, name=bore_sketch_name)
    def _bore_sk(sk):
        o = sk.point(Q_(cx, u.length), Q_(cy, u.length), name=f'{feature_name}_ctr')
        circ = sk.circle(o, tap_radius, name=f'{feature_name}_bore')
        sk.constrain(sk.fixed_point(o), sk.radius(circ) == tap_radius)
        return sk

    bore = self.cut_extrude(
        _bore_sk,
        depth     = Q_(cut_depth_amb, u.length),
        direction = cut_dir,
        name      = feature_name,
    )
    bore.params['thread_spec']    = s.name
    bore.params['thread_hand']    = hand_stamp
    bore.params['thread_standard'] = s.standard
    bore.params['thread_major_si'] = float(s.major_dia * INCH_TO_METER)
    bore.params['thread_minor_si'] = float(s.minor_dia * INCH_TO_METER)
    bore.params['thread_pitch_si'] = float(s.pitch * INCH_TO_METER)
    bore.params['thread_depth_si'] = float(depth_si)
    bore.params['thread_through']  = bool(through)
    bore.params['thread_blind']    = bool(blind and not through)
    if blind_warning is not None:
        bore.params['_blind_fit_warnings'] = [blind_warning]

    if chamfer:
        bore.params['thread_chamfer_pitch_si'] = float(s.pitch * INCH_TO_METER)
        bore.params['thread_chamfer_skipped_reason'] = (
            'Entry chamfer not modelled in v1 viewport; tagged for STEP export.'
        )

    bore.params['hole_role'] = 'bore'
    self._rebuild_face_registry()

    return bore


THREAD_HOLE_SPEC = register_feature(FeatureSpec(
    kind='thread_hole',
    part_method='thread_hole',
    part_builder=thread_hole,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
