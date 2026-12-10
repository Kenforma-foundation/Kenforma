"""
kenforma.features.shell
=======================
Self-registering plugin for ``kind='shell'`` (Monolith Burn-Down Wave 11).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def _shell_face_thickness_si(part, face_thickness, opening_ids):
    """Canonical face identifier → SI thickness. Omit empty / None."""
    from kenforma.geometry.rounding_select import identifier_of

    if face_thickness is None:
        return {}
    if not isinstance(face_thickness, dict):
        raise TypeError(
            "Part.shell(face_thickness=...) takes a mapping of "
            "named faces or identifiers to lengths."
        )
    opening_set = set(opening_ids)
    out = {}
    for raw_key, raw_value in face_thickness.items():
        raw = identifier_of(raw_key)
        named = part.named_face(raw)
        ident = named.identifier
        if ident in opening_set:
            raise ValueError(
                f"'{ident}' is an opening, so it has no wall "
                f"thickness."
            )
        value_si = part._to_si_length(
            raw_value, _method='Part.shell',
            _arg_name='face_thickness')
        if (value_si is None or not math.isfinite(value_si)
                or value_si <= 0.0):
            raise ValueError(
                "Part.shell(face_thickness=...) needs a positive wall "
                "thickness — a zero or inward-negative offset is "
                "not a shell."
            )
        if ident in out and abs(out[ident] - value_si) > 0.0:
            raise ValueError(
                f"Part.shell(face_thickness=...) names {ident!r} "
                f"twice with different thicknesses."
            )
        out[ident] = value_si
    return out


def _refuse_native_fillet_shell_chain(
    part, opening_ids, override_si, default_si,
) -> None:
    """Refuse mixed thicknesses on a native-fillet G1 chain."""
    from kenforma.geometry.rounding_select import (
        parse_edge_identifier,
        predicted_fillet_edge_faces,
        rounding_edge_ids,
    )

    opening_set = set(opening_ids)
    parent: dict[str, str] = {}

    def find(ident):
        while parent[ident] != ident:
            parent[ident] = parent[parent[ident]]
            ident = parent[ident]
        return ident

    def union(left, right):
        parent.setdefault(left, left)
        parent.setdefault(right, right)
        a, b = find(left), find(right)
        if a != b:
            parent[a] = b

    features = getattr(part, '_features', None) or getattr(
        part, 'features', ()) or ()
    for node in features:
        if getattr(node, 'kind', None) != 'fillet':
            continue
        params = getattr(node, 'params', None) or {}
        for raw in rounding_edge_ids(params):
            pair = predicted_fillet_edge_faces(part, raw)
            if pair is None:
                parsed = parse_edge_identifier(raw)
                if parsed is None:
                    continue
                pair = (parsed[0],)
            remaining = [
                ident for ident in pair if ident not in opening_set
            ]
            if not remaining:
                continue
            parent.setdefault(remaining[0], remaining[0])
            for left, right in zip(remaining, remaining[1:]):
                union(left, right)
    groups: dict[str, list[str]] = {}
    for ident in parent:
        groups.setdefault(find(ident), []).append(ident)
    for faces in groups.values():
        if len(faces) < 2:
            continue
        thicknesses = {
            ident: float(override_si[ident]) if ident in override_si
            else float(default_si)
            for ident in faces
        }
        if len(set(thicknesses.values())) < 2:
            continue
        named = ', '.join(faces)
        raise ValueError(
            f"Part.shell(face_thickness=...) mixes thicknesses on "
            f"the G1-tangent chain {named}."
        )


def shell(
    self,
    thickness,
    openings=None,
    face_thickness=None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Hollow the current solid with a default wall thickness.

    ``openings`` is an optional named face, identifier, or list of
    either. Those faces are removed so the cavity opens through
    them — the SolidWorks / OCC ``MakeThickSolid`` closing-face
    list. Omit it, or pass an empty list, for a closed hollow
    body (the original solid minus the solid shrunk by
    ``thickness`` on every side).

    ``face_thickness`` is an optional mapping of face identifier
    → length. Those faces keep that wall; every other remaining
    face uses ``thickness``. An empty map or ``None`` is omitted,
    so a uniform shell's stored params stay byte-identical.

        part.shell(2 * mm, name='Skin')
        part.shell(2 * mm, openings='Boss.top', name='Tray')
        part.shell(2 * mm, openings=['Boss.top', 'Boss.bottom'])
        part.shell(
            2 * mm, openings='Boss.top',
            face_thickness={'Boss.bottom': 4 * mm},
        )

    The feature stores the opening **identifiers**, not OCC face
    ids, and resolves them late in whichever evaluator is
    running. A typo is still an error here, where the author can
    see it.

    ``thickness`` is a length Quantity, the same way
    :meth:`extrude` takes ``depth``. Zero or a negative wall is
    refused here so the feature cannot name faces a solid will
    not have. An opening cannot also carry an override. A native
    fillet whose selectors name two remaining faces with
    different thicknesses is refused here; imported G1 chains
    are refused in ``_hollow_solid``.
    """
    from kenforma.geometry.rounding_select import identifier_of
    from kenforma.part import FeatureNode
    from kenforma.part.flex import refuse_face_op_after_flex

    refuse_face_op_after_flex(self, 'shell')

    thickness_si = self._to_si_length(
        thickness, _method='Part.shell', _arg_name='thickness')
    if (thickness_si is None or not math.isfinite(thickness_si)
            or thickness_si <= 0.0):
        raise ValueError(
            "Part.shell(thickness=...) needs a positive wall "
            "thickness — a zero or inward-negative offset is not "
            "a shell."
        )

    opening_ids = []
    if openings is not None:
        items = (list(openings)
                 if isinstance(openings, (list, tuple, set))
                 else [openings])
        seen = set()
        for item in items:
            if isinstance(item, (list, tuple, set)):
                raise TypeError(
                    "Part.shell(openings=...) takes named faces "
                    "or identifiers, not a nested collection."
                )
            raw = identifier_of(item)
            named = self.named_face(raw)
            if named.identifier not in seen:
                seen.add(named.identifier)
                opening_ids.append(named.identifier)

    override_si = _shell_face_thickness_si(self, face_thickness, opening_ids)
    _refuse_native_fillet_shell_chain(self, opening_ids, override_si, thickness_si)

    feature_name = name or self._auto_name('Skin')
    params = {
        'thickness_si': thickness_si,
    }
    if opening_ids:
        params['openings'] = opening_ids
    if override_si:
        params['face_thickness'] = override_si
    node = FeatureNode(
        name   = feature_name,
        kind   = 'shell',
        params = params,
    )
    return self._register_feature(node)


def propagate_shell(reg, node, part):
    """Shell creates: inner, outer. Opened faces become REMOVED."""
    from kenforma.geometry._propagation import _add, _remove, _stem
    from kenforma.geometry.rounding_select import shell_opening_ids

    _add(reg, f'{_stem(node)}.inner', node.name)
    _add(reg, f'{_stem(node)}.outer', node.name)
    for ident in shell_opening_ids(node.params or {}):
        _remove(reg, ident, node.name)


def eval_shell(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='shell'``."""
    if current_solid is None and evaluator._imported_shapes:
        return evaluator._shell_imported_bodies(node, params)
    return evaluator._shell(node, params, current_solid)


SHELL_SPEC = register_feature(FeatureSpec(
    kind='shell',
    part_method='shell',
    part_builder=shell,
    propagate=propagate_shell,
    occ_eval='kenforma.features.shell:eval_shell',
    format_spec_shipped=True,
    modifies_faces=True,
))
