"""Unpickled Part re-watches nodes and rebuilds a matching face registry.

``FeatureNode.__getstate__`` drops ``_owning_part_ref``. ``Part.__setstate__``
re-runs ``_watch_node`` so a params edit after load copy-on-writes.
``_face_registry_dirty`` and the registry stores are pickled as-is; a
dirty part rebuilds on the first read. A pre-#3536 state dict that
only has ``_face_registry`` / ``_registration_registry`` is migrated
into the store keys.
"""

from __future__ import annotations

import pickle

from kenforma.part import Part
from kenforma.part.active import force_full_registry_rebuild
from kenforma.units import execute_kenforma_source


def _face_rows(registry) -> tuple:
    if registry is None:
        return ()
    rows = []
    for face in registry.all_faces():
        status = getattr(face.status, 'name', str(face.status))
        rows.append((
            face.identifier,
            status,
            getattr(face, 'display_name', None),
            getattr(face, 'created_by', None),
        ))
    return tuple(sorted(rows))


def _registry_picture(part: Part) -> dict:
    part._ensure_face_registry()
    published = part._face_registry
    registration = getattr(part, '_registration_registry', None)
    return {
        'published': _face_rows(published),
        'registration': _face_rows(registration),
        'aliases': tuple(sorted(published.aliases().items())),
        'colors': tuple(sorted(published.colors().items())),
        'named': tuple(sorted(f.identifier for f in part.named_faces())),
        'hash': part.geometry_hash,
        'tree': tuple(
            (node.name, node.kind, bool(node.suppressed))
            for node in part._features
        ),
    }


def _box_source() -> str:
    return """
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
size = 20.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline(
        [(zero, zero), (size, zero), (size, size), (zero, size)],
        name='sq',
    )
    return sk

part.extrude(outline, depth=size, name='Box')
part.rename_face('Box.top', 'lid')
part.fillet(part.named_face('lid'), radius=1.0 * mm, name='TopRound')
"""


def test_pickle_clean_and_dirty_registry_equals_eager_rebuild():
    with force_full_registry_rebuild():
        eager = execute_kenforma_source(_box_source(), filename='<box>')
    eager_picture = _registry_picture(eager['part'])

    clean = execute_kenforma_source(_box_source(), filename='<box>')['part']
    assert clean._face_registry_dirty is False
    loaded_clean = pickle.loads(pickle.dumps(clean))
    assert _registry_picture(loaded_clean) == eager_picture

    dirty = execute_kenforma_source(_box_source(), filename='<box>')['part']
    dirty._mark_face_registry_dirty()
    assert dirty._face_registry_dirty is True
    loaded_dirty = pickle.loads(pickle.dumps(dirty))
    assert _registry_picture(loaded_dirty) == eager_picture


def test_legacy_pickle_keys_migrate_into_stores():
    with force_full_registry_rebuild():
        eager = execute_kenforma_source(_box_source(), filename='<box>')
    eager_picture = _registry_picture(eager['part'])

    part = execute_kenforma_source(_box_source(), filename='<box>')['part']
    part._ensure_face_registry()
    state = dict(part.__dict__)
    store = state.pop('_face_registry_store')
    registration = state.pop('_registration_registry_store', None)
    state.pop('_face_registry_dirty', None)
    state['_face_registry'] = store
    state['_registration_registry'] = registration
    assert '_face_registry_store' not in state
    assert '_registration_registry_store' not in state

    loaded = Part.__new__(Part)
    loaded.__setstate__(state)
    assert loaded.__dict__.get('_face_registry_store') is not None
    assert _registry_picture(loaded) == eager_picture


def test_params_edit_after_unpickle_triggers_cow():
    part = execute_kenforma_source(_box_source(), filename='<box>')['part']
    box = part.get_feature('Box')
    assert box is not None
    original = box.params['depth_si']
    loaded = pickle.loads(pickle.dumps(part))
    loaded_box = loaded.get_feature('Box')
    assert loaded_box is not None
    owner = getattr(loaded_box, '_owning_part_ref', None)
    assert owner is not None and owner() is loaded
    loaded_box.params['depth_si'] = original + 0.01
    assert loaded.undo() is True
    restored = loaded.get_feature('Box')
    assert restored is not None
    assert restored.params['depth_si'] == original


def test_pickle_round_trip_with_frozen_nested_params():
    part = execute_kenforma_source(_box_source(), filename='<box>')['part']
    box = part.get_feature('Box')
    assert box is not None
    box.params['pts'] = [(0, 0), (1, 1)]
    box.params['opts'] = {'k': 1}
    loaded = pickle.loads(pickle.dumps(part))
    loaded_box = loaded.get_feature('Box')
    assert loaded_box is not None
    assert list(loaded_box.params['pts']) == [(0, 0), (1, 1)]
    assert dict(loaded_box.params['opts']) == {'k': 1}
    assert type(pickle.loads(pickle.dumps(loaded_box.params['pts']))) is list
    assert type(pickle.loads(pickle.dumps(loaded_box.params['opts']))) is dict
