"""Named display states — visibility and color per body/feature.

``Part.display_state('Exploded')`` activates a named state. The
maps are data-model only: they persist in the file and are not
applied as UI widgets. Old dumps omit ``display_states``. A reader
that sees ``version`` greater than :data:`DISPLAY_STATE_FORMAT`
refuses. Missing ``version`` is format 0.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from kenforma.part._freeze import _unwrap_table, in_source_run_safe
from kenforma.part.feature_names import (
    AmbiguousFeatureName,
    FeatureNameError,
    ambiguous_name_message,
)


DISPLAY_STATE_FORMAT = 1
DISPLAY_STATE_TABLE_BAD_VERSION = (
    'Display-state table version {got!r} is not supported '
    f'(expected {DISPLAY_STATE_FORMAT}).'
)
DISPLAY_STATE_UNKNOWN = (
    'Display state {name!r} was not found. '
    'States that resolve: {shown}.'
)


def _check_display_version(version) -> None:
    if version is None:
        return
    try:
        number = int(version)
    except (TypeError, ValueError):
        raise ValueError(
            DISPLAY_STATE_TABLE_BAD_VERSION.format(got=version)) from None
    if number > DISPLAY_STATE_FORMAT:
        raise ValueError(
            DISPLAY_STATE_TABLE_BAD_VERSION.format(got=version))


@dataclass
class DisplayState:
    """One named display state: visibility and color per feature/body."""

    name: str
    visibility: dict = field(default_factory=dict)
    color: dict = field(default_factory=dict)

    def copy(self) -> 'DisplayState':
        return DisplayState(
            name=self.name,
            visibility=dict(self.visibility),
            color={key: tuple(value) for key, value in self.color.items()},
        )

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'visibility': dict(self.visibility),
            'color': {
                key: list(value) for key, value in self.color.items()
            },
        }


def _parse_color(value):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise ValueError(
            f'Display color must be an RGB triple, got {value!r}.')
    return (float(value[0]), float(value[1]), float(value[2]))


def _visibility_map(visibility) -> dict:
    return {str(k): bool(v) for k, v in dict(visibility).items()}


def _color_map(color) -> dict:
    parsed = {}
    for key, value in dict(color).items():
        item = _parse_color(value)
        if item is not None:
            parsed[str(key)] = item
    return parsed


def _unknown_display_state(name, states) -> ValueError:
    shown = ', '.join(states) or 'none'
    return ValueError(DISPLAY_STATE_UNKNOWN.format(name=name, shown=shown))


def parse_display_state_table(payload):
    """``(active, [DisplayState, ...])``. Empty payload is ``(None, [])``."""
    payload = _unwrap_table(payload, 'display_states')
    if not payload:
        return None, []
    if not isinstance(payload, dict):
        raise TypeError(
            'Part.apply_display_state_table requires a dict, '
            f'got {type(payload).__name__}.')
    _check_display_version(payload.get('version'))
    active = payload.get('active', payload.get('active_display_state'))
    raw = payload.get('states')
    if raw is None:
        raw = payload.get('display_states')
    if raw is None:
        return active, []
    if isinstance(raw, dict):
        items = []
        for name, body in raw.items():
            if not isinstance(body, dict):
                body = {}
            items.append(_parse_state_row({'name': name, **body}))
        return active, items
    if not isinstance(raw, (list, tuple)):
        raise TypeError(
            'Display-state table states must be a list or dict, '
            f'got {type(raw).__name__}.')
    return active, [_parse_state_row(item) for item in raw]


def _parse_state_row(item) -> DisplayState:
    if isinstance(item, str):
        return DisplayState(name=item)
    if not isinstance(item, dict):
        raise TypeError(
            'Display-state row must be a dict, '
            f'got {type(item).__name__}.')
    name = item.get('name')
    if not name:
        raise ValueError('Display-state row is missing a name.')
    visibility = item.get('visibility') or {}
    if not isinstance(visibility, dict):
        raise TypeError(
            'Display-state visibility must be a dict, '
            f'got {type(visibility).__name__}.')
    raw_color = item.get('color') or item.get('colors') or {}
    if not isinstance(raw_color, dict):
        raise TypeError(
            'Display-state color must be a dict, '
            f'got {type(raw_color).__name__}.')
    return DisplayState(
        name=str(name),
        visibility=_visibility_map(visibility),
        color=_color_map(raw_color),
    )


class DisplayStateMixin:
    """Named display states on a Part."""

    def _init_display_states(self) -> None:
        self._display_states = {}
        self._active_display_state = None

    def _migrate_display_states(self) -> None:
        data = self.__dict__
        if '_display_states' not in data or data['_display_states'] is None:
            data['_display_states'] = {}
        if '_active_display_state' not in data:
            data['_active_display_state'] = None

    def _snapshot_display_states(self) -> dict:
        states = getattr(self, '_display_states', None) or {}
        return {
            'display_states': {
                name: state.copy() for name, state in states.items()
            },
            'active_display_state': getattr(
                self, '_active_display_state', None),
        }

    def _restore_display_states(self, snapshot: dict) -> None:
        raw = snapshot.get('display_states') or {}
        self._display_states = {
            name: (state.copy() if hasattr(state, 'copy') else state)
            for name, state in raw.items()
        }
        self._active_display_state = snapshot.get('active_display_state')

    def _require_display_state(self, name: str) -> DisplayState:
        states = getattr(self, '_display_states', None) or {}
        found = states.get(name)
        if found is None:
            raise _unknown_display_state(name, states)
        return found

    def _require_display_target(self, name: str):
        try:
            return self._feature_index[name]
        except KeyError as exc:
            raise FeatureNameError(str(exc)) from None
        except AmbiguousFeatureName as exc:
            raise FeatureNameError(ambiguous_name_message(exc)) from exc

    def _validate_display_maps(self, visibility, color) -> None:
        for key in dict(visibility or {}):
            self._require_display_target(key)
        for key in dict(color or {}):
            self._require_display_target(key)

    @property
    def display_states(self) -> tuple:
        """Display-state names, in creation order."""
        return tuple((getattr(self, '_display_states', None) or {}))

    @property
    def active_display_state(self) -> Optional[str]:
        """The display state the live tree currently shows, or ``None``."""
        return getattr(self, '_active_display_state', None)

    def add_display_state(
        self,
        name: str,
        *,
        visibility=None,
        color=None,
    ) -> DisplayState:
        """Define a named display state. The name must be free."""
        name = str(name)
        if not name:
            raise ValueError('Display state name must be non-empty.')
        states = getattr(self, '_display_states', None)
        if states is None:
            self._display_states = {}
            states = self._display_states
        if name in states:
            raise ValueError(f'Display state {name!r} already exists.')
        visibility = _visibility_map(visibility or {})
        parsed_color = _color_map(color or {})
        self._validate_display_maps(visibility, parsed_color)
        if not in_source_run_safe():
            self._push_undo()
        state = DisplayState(
            name=name, visibility=visibility, color=parsed_color)
        states[name] = state
        return state.copy()

    def display_state(
        self,
        name: str,
        *,
        visibility=None,
        color=None,
    ) -> DisplayState:
        """Activate ``name``. Define it when visibility/color are given.

        An unknown name with no definition data refuses
        :data:`DISPLAY_STATE_UNKNOWN`.
        """
        name = str(name)
        states = getattr(self, '_display_states', None)
        if states is None:
            self._display_states = {}
            states = self._display_states
        defining = visibility is not None or color is not None
        if name not in states:
            if not defining:
                raise _unknown_display_state(name, states)
            self.add_display_state(
                name, visibility=visibility or {}, color=color or {})
        elif defining:
            self._validate_display_maps(visibility, color)
            new_visibility = (
                _visibility_map(visibility) if visibility is not None
                else None)
            parsed_color = (
                _color_map(color) if color is not None else None)
            if not in_source_run_safe():
                self._push_undo()
            state = states[name]
            if new_visibility is not None:
                state.visibility = new_visibility
            if parsed_color is not None:
                state.color = parsed_color
        elif self._active_display_state != name and not in_source_run_safe():
            self._push_undo()
        self._active_display_state = name
        return states[name].copy()

    def display_state_table(self) -> dict:
        """Format field. Empty when no states are defined (old files)."""
        states = getattr(self, '_display_states', None) or {}
        if not states:
            return {}
        return {
            'version': DISPLAY_STATE_FORMAT,
            'active': getattr(self, '_active_display_state', None),
            'states': [state.to_dict() for state in states.values()],
        }

    def apply_display_state_table(self, payload) -> None:
        """Load named display states from a format-field table.

        A missing or empty payload is a no-op (old files). A
        ``version`` greater than :data:`DISPLAY_STATE_FORMAT` refuses.
        An ``active`` name that is not in the table refuses
        :data:`DISPLAY_STATE_UNKNOWN`.
        """
        active, rows = parse_display_state_table(payload)
        if not rows and active is None:
            return
        prepared = {row.name: row for row in rows}
        if active is not None and active not in prepared:
            raise _unknown_display_state(active, prepared)
        if not in_source_run_safe():
            self._push_undo()
        self._display_states = prepared
        if active is not None:
            self._active_display_state = active
        elif rows:
            self._active_display_state = rows[0].name
