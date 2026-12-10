"""
kenforma.features.thread_bolt
=============================
Self-registering plugin for ``Part.thread_bolt`` (Monolith Burn-Down Wave 10).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.constants import INCH_TO_METER
from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import Q_, inch

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def thread_bolt(
    self,
    spec:          str                  = 'M8x1.25',
    length:        Union[float, object] = None,
    thread_length: Union[float, object] = None,
    head:          str                  = 'hex',
    runout:        bool                 = True,
    tip_chamfer:   bool                 = True,
    hand:          Optional[str]        = None,
    left_handed:   Optional[bool]       = None,
    name:          Optional[str]        = None,
) -> 'FeatureNode':
    """
    Build a bolt as a sequence of features on this part. Adds: head,
    unthreaded shank (if any), threaded portion at minor diameter, runout
    taper between shank and thread (optional), tip chamfer.

    Per drawing convention, the threaded portion is rendered at the minor
    thread diameter — it shows up as a slightly thinner cylinder, which is
    how engineering drawings traditionally depict threads. The full thread
    spec is recorded in the feature metadata for STEP cosmetic-thread
    annotation.

    Bolt is built along the +Z axis, with the head at z=0 and the tip at
    ``z = -length`` (so the bolt 'hangs down' from the head, consistent
    with how a bolt sits in a tapped hole below the head face).

    Parameters
    ----------
    spec : str
        Thread spec (e.g. 'M8x1.25', '1/4-20').
    length : float
        Total length under the head, in ambient units. Required.
    thread_length : float, optional
        Length of the threaded portion measured from the tip. Defaults to
        ``min(length, 2 * major_dia + 6mm)`` per ASME B18.2.1.
    head : str
        Head style: 'hex' (default), 'socket_cap', 'flat', 'button', 'none'.
        'none' produces a stud (threads at both ends, no head).
    runout : bool
        If True (default), add a 30 degree taper from major to shank
        diameter at the head end of the thread, ~1 pitch long.
    tip_chamfer : bool
        If True (default), add a 30 deg x 1 pitch chamfer at the tip.
    hand : {'right', 'left'}, optional
        Thread hand. Default ``'right'``. Stamped as ``thread_hand``
        beside ``thread_spec``. The helix is not modelled.
    left_handed : bool, optional
        Alternate spelling of ``hand='left'``. Must agree with
        ``hand`` when both are given.
    name : str, optional
        Base name for the bolt feature group. Auto-generated if omitted.

    Returns
    -------
    FeatureNode
        The terminal feature of the bolt (the threaded portion). Other
        sub-features (head, shank, runout, tip chamfer) are also registered.
    """
    from kenforma.thread import thread_hand as _thread_hand
    from kenforma.thread import thread_spec as _thread_spec
    s = _thread_spec(spec)
    hand_stamp = _thread_hand(hand=hand, left_handed=left_handed)

    u = self._units
    def _amb(inches: float) -> float:
        return float(Q_(inches, inch).to(u.length).magnitude)
    major_amb = _amb(s.major_dia)
    minor_amb = _amb(s.minor_dia)
    pitch_amb = _amb(s.pitch)

    if length is None:
        raise ValueError("thread_bolt requires length=")
    if isinstance(length, (int, float)):
        raise TypeError(
            f"Part.thread_bolt(length=...) requires a length Quantity "
            f"(e.g. 1.0 * inch), got {type(length).__name__}."
        )
    length_amb = float(Q_(self._to_si_length(length, _method='Part.thread_bolt', _arg_name='length'),
                           'meter').to(u.length).magnitude)

    if thread_length is None:
        tl_amb = min(length_amb, 2 * major_amb + _amb(6.0/25.4))
    elif isinstance(thread_length, (int, float)):
        raise TypeError(
            f"Part.thread_bolt(thread_length=...) requires a length "
            f"Quantity (e.g. 1.0 * inch), got {type(thread_length).__name__}."
        )
    else:
        tl_amb = float(Q_(self._to_si_length(thread_length, _method='Part.thread_bolt', _arg_name='thread_length'),
                           'meter').to(u.length).magnitude)

    if tl_amb > length_amb:
        raise ValueError(
            f"thread_length ({tl_amb:g}) cannot exceed length ({length_amb:g})")

    bolt_name = name or self._auto_name(f'Bolt_{s.name.replace("/","_").replace("#","n")}')

    if head == 'hex':
        head_h     = 0.7 * major_amb
        head_r_max = 0.866 * major_amb
    elif head == 'socket_cap':
        head_h     = 1.0 * major_amb
        head_r_max = 0.75 * major_amb
    elif head == 'flat':
        head_h     = 0.5 * major_amb
        head_r_max = 1.0 * major_amb
    elif head == 'button':
        head_h     = 0.5 * major_amb
        head_r_max = 0.95 * major_amb
    elif head == 'none':
        head_h     = 0.0
        head_r_max = 0.0
    else:
        raise ValueError(f"Unknown head style '{head}'. "
                         "Use 'hex', 'socket_cap', 'flat', 'button', or 'none'.")

    runout_len  = pitch_amb if runout else 0.0
    tip_cham    = pitch_amb if tip_chamfer else 0.0

    if head != 'none':
        head_sketch = f'{bolt_name}_head_sk'
        if head == 'flat':
            @self.sketch(self.XZ_plane, name=head_sketch)
            def _head_sk(sk):
                pts = [
                    (0.0,        0.0),
                    (head_r_max, 0.0),
                    (major_amb / 2.0, -head_h),
                    (0.0,        -head_h),
                ]
                pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in pts]
                sk.polyline(pts_q, name=f'{bolt_name}_head_profile')
                return sk
        else:
            @self.sketch(self.XZ_plane, name=head_sketch)
            def _head_sk(sk):
                pts = [
                    (0.0,        0.0),
                    (head_r_max, 0.0),
                    (head_r_max, head_h),
                    (0.0,        head_h),
                ]
                pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in pts]
                sk.polyline(pts_q, name=f'{bolt_name}_head_profile')
                return sk
        head_node = self.revolve(
            _head_sk,
            axis  = self.axis.Z,
            angle = Q_(360.0, u.angle),
            name  = f'{bolt_name}_head',
        )
        head_node.params['fastener_role'] = 'head'
        head_node.params['head_style']    = head

    shank_len    = length_amb - tl_amb
    thread_top_z = -shank_len
    thread_run_z = thread_top_z - runout_len
    tip_top_z    = -length_amb + tip_cham
    tip_z        = -length_amb
    major_r      = major_amb / 2.0
    minor_r      = minor_amb / 2.0

    shaft_sketch = f'{bolt_name}_shaft_sk'
    @self.sketch(self.XZ_plane, name=shaft_sketch)
    def _shaft_sk(sk):
        pts = [(0.0, 0.0), (major_r, 0.0)]
        if shank_len > 1e-9:
            pts.append((major_r, thread_top_z))
        if runout and runout_len > 1e-9:
            pts.append((minor_r, thread_run_z))
        else:
            pts.append((minor_r, thread_top_z))
        pts.append((minor_r, tip_top_z))
        if tip_chamfer and tip_cham > 1e-9:
            pts.append((0.0, tip_z))
        else:
            pts.append((0.0, tip_top_z))
        pts_q = [(Q_(x, u.length), Q_(z, u.length)) for x, z in pts]
        sk.polyline(pts_q, name=f'{bolt_name}_shaft_profile')
        return sk

    shaft_node = self.revolve(
        _shaft_sk,
        axis  = self.axis.Z,
        angle = Q_(360.0, u.angle),
        name  = f'{bolt_name}_shaft',
    )
    shaft_node.params['fastener_role']    = 'shaft'
    shaft_node.params['thread_spec']      = s.name
    shaft_node.params['thread_hand']      = hand_stamp
    shaft_node.params['thread_standard']  = s.standard
    shaft_node.params['thread_major_si']  = float(s.major_dia * INCH_TO_METER)
    shaft_node.params['thread_minor_si']  = float(s.minor_dia * INCH_TO_METER)
    shaft_node.params['thread_pitch_si']  = float(s.pitch * INCH_TO_METER)
    shaft_node.params['thread_length_si'] = float(Q_(tl_amb, u.length).to('meter').magnitude)
    shaft_node.params['shank_length_si']  = float(Q_(shank_len, u.length).to('meter').magnitude) if shank_len > 0 else 0.0
    shaft_node.params['bolt_total_si']    = float(Q_(length_amb, u.length).to('meter').magnitude)
    shaft_node.params['has_runout']       = bool(runout)
    shaft_node.params['has_tip_chamfer']  = bool(tip_chamfer)

    self._rebuild_face_registry()

    return shaft_node


THREAD_BOLT_SPEC = register_feature(FeatureSpec(
    kind='thread_bolt',
    part_method='thread_bolt',
    part_builder=thread_bolt,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
