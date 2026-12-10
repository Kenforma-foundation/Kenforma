"""
kenforma.features.cut_sweep
===========================
Self-registering plugin for ``Part.cut_sweep`` (Monolith Burn-Down Wave 19).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def cut_sweep(
    self,
    sketch_start: object,
    sketch_end: object,
    length: object,
    name: Optional[str] = None,
    z_offset: object = None,
    spine: object = None,
    guides=None,
    thin=None,
    thin_dir: str = 'both',
) -> 'FeatureNode':
    """Hollow frustum sweep — subtracts interior from the last body."""
    from kenforma.geometry.sweep_path import THIN_DIRS, THIN_NONPOSITIVE
    from kenforma.part import FeatureNode
    from kenforma.units import meter

    thin_si, thin_dir_stored, thin_display = self._sweep_thin_si(
        thin, thin_dir, _method='Part.cut_sweep')
    if thin is not None and thin_si is not None and thin_si <= 0.0:
        shown = thin_display if thin_display is not None else (
            f'{float(thin_si) * 1000.0:g} mm')
        raise ValueError(THIN_NONPOSITIVE.format(t=shown))
    if thin is not None and thin_dir_stored not in THIN_DIRS:
        raise ValueError(
            "Part.cut_sweep(thin_dir=...) must be 'inside', "
            f"'outside', or 'both', got {thin_dir!r}."
        )
    feature_name = self._name_planar_feature(
        name, 'CutSweep', sketch_start, sketch_end,
        refs=(sketch_start, sketch_end), verb='cut_sweep')
    sk_start = self._resolve_sketch(sketch_start)
    sk_end = self._resolve_sketch(sketch_end)

    if not hasattr(length, 'to'):
        raise TypeError(
            f"Part.cut_sweep(length=...) requires a length Quantity "
            f"(e.g. 1.0 * inch), got {type(length).__name__}."
        )
    length_si = float(length.to(meter).magnitude)

    def _circle_radius_si(sk, *, which: str):
        circles = list((getattr(sk, '_circles', None) or {}).values())
        if not circles:
            name_ = getattr(sk, 'name', '?')
            raise ValueError(
                f"Part.cut_sweep({which}=...) got sketch "
                f"'{name_}', which has no circle to sweep. A "
                f"swept cut needs a circular section at each "
                f"end."
            )
        return float(circles[0].radius)

    r_start = _circle_radius_si(sk_start, which='sketch_start')
    r_end = _circle_radius_si(sk_end, which='sketch_end')

    spine_name = None
    spine_sk = None
    if spine is not None:
        spine_sk = self._require_path(
            self._resolve_sketch_ref(
                spine, _method='Part.cut_sweep', _arg_name='spine'),
            _method='Part.cut_sweep',
            _arg_name='spine',
        )
        spine_name = spine_sk.name

    if z_offset is not None:
        if not hasattr(z_offset, 'to'):
            raise TypeError(
                f"Part.cut_sweep(z_offset=...) requires a length Quantity "
                f"(e.g. 1.0 * inch), got {type(z_offset).__name__}."
            )
        z_off_si = float(z_offset.to(meter).magnitude)
    else:
        z_off_si = 0.0
        for feat in self.features:
            if feat.kind == 'sweep' and not feat.params.get('hollow', True):
                z_off_si = feat.params.get('z_offset', 0.0)
                break

    node = FeatureNode(
        name=feature_name,
        kind='sweep',
        params={
            'sketch_start': sk_start.name if sk_start else 'unknown',
            'sketch_end': sk_end.name if sk_end else 'unknown',
            'r_start': r_start,
            'r_end': r_end,
            'length_si': length_si,
            'z_offset': z_off_si,
            'hollow': True,
        },
    )
    if spine_name is not None:
        node.params['spine'] = spine_name
    path_kind = 'sketch' if spine_name is not None else 'straight'
    guide_names = self._sweep_guide_names(
        feature_name, sk_start, guides,
        path_kind, None, spine_sk,
    )
    self._refuse_sweep_thin_too_thick(
        feature_name, sk_start, thin_si, thin_dir_stored, thin_display)
    if guide_names:
        node.params['guides'] = list(guide_names)
    if thin_si is not None:
        node.params['thin_si'] = float(thin_si)
        node.params['thin_dir'] = thin_dir_stored
    return self._register_feature(node)


CUT_SWEEP_SPEC = register_feature(FeatureSpec(
    kind='cut_sweep',
    part_method='cut_sweep',
    part_builder=cut_sweep,
    propagate=None,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
