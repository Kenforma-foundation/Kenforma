"""
kenforma.features.sae_port
==========================
Self-registering plugin for ``Part.sae_port`` (Monolith Burn-Down Wave 9).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.constants import INCH_TO_METER
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


def sae_port(
    self,
    plane:    Optional['ReferencePlane'] = None,
    center:   object                       = None,   # default: (0,0) at part axis
    spec:     str                         = 'SAE-08',
    direction: Optional[str]              = None,
    name:     Optional[str]               = None,
) -> 'FeatureNode':
    """
    SAE J1926-1 (ISO 11926-1) straight thread o-ring boss port.

    Cuts the standard hydraulic port geometry into a body: a counterbore
    at the entry face, a threaded section (recorded as cosmetic thread
    metadata, not modelled as helical geometry), and a tap-drill bore
    below the threads.

    The o-ring belongs to the FITTING that screws into this port — it
    is NOT a separate groove machined into the port itself. The seal
    happens between the fitting's o-ring face and the flat bottom of
    the counterbore.

    Parameters
    ----------
    plane : ReferencePlane
        The face the port enters through. **Required** — there is no
        default. The counterbore and bore are cut inward from this
        face, so naming the wrong face produces a port that removes no
        material. For a slab extruded +Z from the XY plane, the entry
        face is ``part.offset_plane(part.XY_plane, offset=THICKNESS)``.
        To enter from the opposite side, pass ``direction='+Z'``
        or ``offset_plane(..., flip=True)``.
    center : tuple of (x, y)
        Port center on that plane, in ambient units.
    spec : str
        SAE dash size: 'SAE-08', '-08', '08', '8' all work. Or pass an
        integer directly. Supported sizes: 2, 3, 4, 5, 6, 8, 10, 12, 14,
        16, 20, 24, 32 (covering tube ODs 1/8" through 2").
    direction : {'-Z', '+Z', ...}, optional
        Cut travel, same spelling as ``cut_extrude``. Default
        ``'-Z'`` follows the plane's negative normal. ``'+Z'``
        (or a flipped entry plane) enters the opposite side.
    name : str, optional
        Feature name. Auto-generated if omitted.

    Returns
    -------
    FeatureNode
        The bore feature (cut_extrude). Counterbore is registered as a
        sub-feature. Thread spec metadata is attached for STEP export.

    Notes
    -----
    v1 limitations (inherited from cut_extrude):
    - The port renders as a through-cut in the viewport regardless of
      the bottoming-tap relief specified in the SAE table. Metadata
      records the correct functional and total bore depths.
    - Entry chamfer angle is recorded in metadata but not modelled in
      the viewport.
    - Counterbore corner radius is recorded but not modelled.
    - Only XY_plane / offset XY plane entries are supported in v1.
    """
    from kenforma.part._hole import COUNTERBORE_SUFFIX, derived_feature_name
    from kenforma.sae_port import sae_port_spec as _sae_spec
    from kenforma.thread    import thread_spec as _thread_spec
    s = _sae_spec(spec)

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)

    cb_dia_amb     = _amb(s.counterbore_dia)
    cb_depth_amb   = _amb(s.counterbore_depth)
    tap_dia_amb    = _amb(s.tap_drill_dia)
    bore_total_amb = _amb(s.bore_depth)

    self._require_entry_plane(
        plane, _method='Part.sae_port',
        _what='the port enters through')
    cut_dir = self._entry_cut_direction(plane, direction)
    travel = -1.0 if cut_dir.startswith('-') else 1.0
    feature_name = name or self._auto_name(f'Port_{s.name}')

    cx, cy = self._extract_center(center, _method="Part.sae_port")

    cb_sk_name = f'{feature_name}_cb_sk'
    cb_radius  = Q_(cb_dia_amb / 2.0, u.length)
    @self.sketch(plane, name=cb_sk_name)
    def _cb_sk(sk):
        o = sk.point(Q_(cx, u.length), Q_(cy, u.length))
        circ = sk.circle(o, cb_radius, name=f'{feature_name}_cb')
        sk.constrain(sk.fixed_point(o), sk.radius(circ) == cb_radius)
        return sk

    cb = self.cut_extrude(
        _cb_sk,
        depth     = Q_(cb_depth_amb, u.length),
        direction = cut_dir,
        name      = derived_feature_name(feature_name, COUNTERBORE_SUFFIX),
    )
    cb.params['port_role'] = 'counterbore'

    plane_offset_si = getattr(plane, 'offset', 0.0)
    plane_offset_amb = float(
        Q_(plane_offset_si, 'meter').to(u.length).magnitude
    ) if plane_offset_si else 0.0
    cb_bottom_offset_amb = plane_offset_amb + travel * cb_depth_amb

    bore_plane = self.offset_plane(self.XY_plane, offset=Q_(cb_bottom_offset_amb, u.length))

    bore_sk_name = f'{feature_name}_bore_sk'
    tap_radius = Q_(tap_dia_amb / 2.0, u.length)
    @self.sketch(bore_plane, name=bore_sk_name)
    def _bore_sk(sk):
        o = sk.point(Q_(cx, u.length), Q_(cy, u.length))
        circ = sk.circle(o, tap_radius, name=f'{feature_name}_bore')
        sk.constrain(sk.fixed_point(o), sk.radius(circ) == tap_radius)
        return sk

    bore_extra = bore_total_amb - cb_depth_amb
    bore = self.cut_extrude(
        _bore_sk,
        depth     = Q_(bore_extra, u.length),
        direction = cut_dir,
        name      = feature_name,
    )

    try:
        t = _thread_spec(s.thread_spec)
        bore.params['thread_spec']        = t.name
        bore.params['thread_standard']    = t.standard
        bore.params['thread_major_si']    = float(t.major_dia * INCH_TO_METER)
        bore.params['thread_minor_si']    = float(t.minor_dia * INCH_TO_METER)
        bore.params['thread_pitch_si']    = float(t.pitch * INCH_TO_METER)
        bore.params['thread_depth_si']    = float(s.thread_depth * INCH_TO_METER)
    except (ValueError, KeyError, AttributeError) as _e:
        import logging
        logging.getLogger('kenforma.part').warning(
            "Could not attach thread metadata for SAE port %r "
            "(spec %r): %s", feature_name, s.thread_spec, _e,
        )

    bore.params['port_role']             = 'bore'
    bore.params['port_spec']             = s.name
    bore.params['port_dash']             = int(s.dash)
    bore.params['port_thread_spec']      = s.thread_spec
    bore.params['port_tap_drill_si']     = float(s.tap_drill_dia * INCH_TO_METER)
    bore.params['port_counterbore_dia_si']   = float(s.counterbore_dia * INCH_TO_METER)
    bore.params['port_counterbore_depth_si'] = float(s.counterbore_depth * INCH_TO_METER)
    bore.params['port_bore_depth_si']    = float(s.bore_depth * INCH_TO_METER)
    bore.params['port_chamfer_deg']      = float(s.chamfer_angle_deg)
    bore.params['port_tube_od_si']       = float(s.nominal_tube_od * INCH_TO_METER)

    self._rebuild_face_registry()

    return bore


SAE_PORT_SPEC = register_feature(FeatureSpec(
    kind='sae_port',
    part_method='sae_port',
    part_builder=sae_port,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
