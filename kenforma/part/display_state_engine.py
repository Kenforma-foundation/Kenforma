"""Runtime Display States engine with RGBA/transparency/wireframe overrides & glTF export (Sprint 105 Track 1).

Implements full SolidWorks/NX Display States parity:
- Multiple named display states with runtime switching & optional configuration linking
- Per-body and per-face RGBA, transparency, display mode, visibility, and PBR overrides
- Hierarchical appearance resolution (face -> body -> state default)
- Deterministic JSON round-trip persistence & glTF 2.0 PBR materials export

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

_VALID_DISPLAY_MODES = frozenset({
    'shaded',
    'shaded_with_edges',
    'wireframe',
    'hidden_lines_visible',
    'hidden',
})


@dataclass(frozen=True)
class VisualOverride:
    """Visual appearance override for a body, face, or display-state default."""

    rgba: tuple[float, float, float, float] = (0.75, 0.78, 0.82, 1.0)
    display_mode: str = 'shaded_with_edges'
    visible: bool = True
    metallic: float = 0.2
    roughness: float = 0.45

    def __post_init__(self) -> None:
        if len(self.rgba) != 4 or any(not (0.0 <= c <= 1.0) for c in self.rgba):
            raise ValueError(f'rgba must be 4 floats in [0, 1], got {self.rgba!r}')
        if self.display_mode not in _VALID_DISPLAY_MODES:
            raise ValueError(f'display_mode must be one of {sorted(_VALID_DISPLAY_MODES)}, got {self.display_mode!r}')
        if not (0.0 <= self.metallic <= 1.0) or not (0.0 <= self.roughness <= 1.0):
            raise ValueError('metallic and roughness must be in [0, 1]')

    @property
    def transparency(self) -> float:
        return 1.0 - self.rgba[3]

    def to_dict(self) -> dict[str, Any]:
        return {
            'rgba': list(self.rgba),
            'display_mode': self.display_mode,
            'visible': self.visible,
            'metallic': self.metallic,
            'roughness': self.roughness,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> 'VisualOverride':
        r, g, b, a = data['rgba']
        return cls(
            rgba=(float(r), float(g), float(b), float(a)),
            display_mode=str(data.get('display_mode', 'shaded_with_edges')),
            visible=bool(data.get('visible', True)),
            metallic=float(data.get('metallic', 0.2)),
            roughness=float(data.get('roughness', 0.45)),
        )


@dataclass
class DisplayStateConfig:
    """Named display state holding body/face overrides and optional config link."""

    name: str
    linked_configuration: str | None = None
    default_override: VisualOverride = field(default_factory=VisualOverride)
    body_overrides: dict[str, VisualOverride] = field(default_factory=dict)
    face_overrides: dict[str, VisualOverride] = field(default_factory=dict)


class DisplayStateEngine:
    """Runtime manager for named CAD display states and material exports."""

    def __init__(self, initial_state: str = 'Default') -> None:
        if not initial_state.strip():
            raise ValueError('initial_state must be non-empty')
        self._states: dict[str, DisplayStateConfig] = {
            initial_state: DisplayStateConfig(name=initial_state),
        }
        self._active_name: str = initial_state

    @property
    def active_name(self) -> str:
        return self._active_name

    @property
    def active_state(self) -> DisplayStateConfig:
        return self._states[self._active_name]

    def list_states(self) -> tuple[str, ...]:
        return tuple(self._states.keys())

    def create_state(
        self,
        name: str,
        *,
        linked_configuration: str | None = None,
        clone_from: str | None = None,
        default_override: VisualOverride | None = None,
    ) -> DisplayStateConfig:
        if not name.strip():
            raise ValueError('Display state name must be non-empty')
        if name in self._states:
            raise ValueError(f'Display state {name!r} already exists')
        if clone_from is not None:
            if clone_from not in self._states:
                raise KeyError(f'Source display state {clone_from!r} not found')
            src = self._states[clone_from]
            cfg = DisplayStateConfig(
                name=name,
                linked_configuration=linked_configuration or src.linked_configuration,
                default_override=default_override or src.default_override,
                body_overrides=dict(src.body_overrides),
                face_overrides=dict(src.face_overrides),
            )
        else:
            cfg = DisplayStateConfig(
                name=name,
                linked_configuration=linked_configuration,
                default_override=default_override or VisualOverride(),
            )
        self._states[name] = cfg
        return cfg

    def activate(self, name: str) -> DisplayStateConfig:
        if name not in self._states:
            raise KeyError(f'Display state {name!r} not found')
        self._active_name = name
        return self._states[name]

    def activate_for_configuration(self, config_name: str) -> DisplayStateConfig | None:
        """Activate the first display state linked to ``config_name``."""
        for st in self._states.values():
            if st.linked_configuration == config_name:
                self._active_name = st.name
                return st
        return None

    def set_body_override(self, body_id: str, override: VisualOverride, *, state_name: str | None = None) -> None:
        st = self._states[state_name or self._active_name]
        st.body_overrides[body_id] = override

    def set_face_override(self, face_id: str, override: VisualOverride, *, state_name: str | None = None) -> None:
        st = self._states[state_name or self._active_name]
        st.face_overrides[face_id] = override

    def resolve_appearance(
        self,
        body_id: str,
        face_id: str | None = None,
        *,
        state_name: str | None = None,
    ) -> VisualOverride:
        """Resolve effective appearance with precedence: face -> body -> state default."""
        st = self._states[state_name or self._active_name]
        if face_id is not None and face_id in st.face_overrides:
            return st.face_overrides[face_id]
        if body_id in st.body_overrides:
            return st.body_overrides[body_id]
        return st.default_override

    def export_gltf_materials(self, *, state_name: str | None = None) -> list[dict[str, Any]]:
        """Export active display state overrides as a glTF 2.0 ``materials`` array."""
        st = self._states[state_name or self._active_name]
        mats: list[dict[str, Any]] = []

        def _to_gltf(mat_name: str, ov: VisualOverride) -> dict[str, Any]:
            alpha_mode = 'BLEND' if ov.rgba[3] < 0.999 else 'OPAQUE'
            return {
                'name': mat_name,
                'pbrMetallicRoughness': {
                    'baseColorFactor': list(ov.rgba),
                    'metallicFactor': ov.metallic,
                    'roughnessFactor': ov.roughness,
                },
                'alphaMode': alpha_mode,
                'doubleSided': ov.rgba[3] < 0.999,
                'extras': {
                    'display_mode': ov.display_mode,
                    'visible': ov.visible,
                },
            }

        mats.append(_to_gltf(f'{st.name}::default', st.default_override))
        for bid in sorted(st.body_overrides):
            mats.append(_to_gltf(f'{st.name}::body::{bid}', st.body_overrides[bid]))
        for fid in sorted(st.face_overrides):
            mats.append(_to_gltf(f'{st.name}::face::{fid}', st.face_overrides[fid]))
        return mats

    def to_json(self) -> str:
        """Serialize all display states deterministically to JSON."""
        payload = {
            'schema': 'kenforma.display_states.v1',
            'active_state': self._active_name,
            'states': {
                name: {
                    'linked_configuration': st.linked_configuration,
                    'default_override': st.default_override.to_dict(),
                    'body_overrides': {k: v.to_dict() for k, v in sorted(st.body_overrides.items())},
                    'face_overrides': {k: v.to_dict() for k, v in sorted(st.face_overrides.items())},
                }
                for name, st in self._states.items()
            },
        }
        return json.dumps(payload, indent=2, sort_keys=True) + '\n'

    @classmethod
    def from_json(cls, text: str) -> 'DisplayStateEngine':
        """Deserialize a ``DisplayStateEngine`` from JSON."""
        data = json.loads(text)
        states_raw = data['states']
        active = str(data['active_state'])
        first_name = next(iter(states_raw))
        engine = cls(initial_state=first_name)
        engine._states.clear()
        for name, raw in states_raw.items():
            engine._states[name] = DisplayStateConfig(
                name=name,
                linked_configuration=raw.get('linked_configuration'),
                default_override=VisualOverride.from_dict(raw['default_override']),
                body_overrides={k: VisualOverride.from_dict(v) for k, v in raw.get('body_overrides', {}).items()},
                face_overrides={k: VisualOverride.from_dict(v) for k, v in raw.get('face_overrides', {}).items()},
            )
        engine.activate(active)
        return engine
