# SPDX-License-Identifier: Apache-2.0
"""DEXPI export of the multi-sheet example, and class mappings for the drawing-set types."""

from __future__ import annotations

import sys
import types
from pathlib import Path

import pytest

pytest.importorskip('yaml')

import kenforma.pid.dexpi as dexpi  # noqa: E402
from kenforma.pid.deps import pydexpi_available  # noqa: E402
from kenforma.pid.drawing_set import (  # noqa: E402
    NEW_EQUIPMENT_TYPES,
    NEW_INSTRUMENT_TYPES,
    NEW_VALVE_TYPES,
    load_drawing_set,
)

REPO = Path(__file__).resolve().parent.parent
PASS = REPO / 'examples' / 'pid' / 'utility_skid' / 'passes' / 'pass-01'


def test_every_new_type_has_a_dexpi_class():
    new = NEW_EQUIPMENT_TYPES | NEW_VALVE_TYPES | NEW_INSTRUMENT_TYPES
    assert set(dexpi.NEW_TYPE_CLASSES) == new
    for name in NEW_EQUIPMENT_TYPES:
        assert dexpi.NEW_TYPE_CLASSES[name][0] == 'equipment'
    for name in NEW_VALVE_TYPES:
        module, classes = dexpi.NEW_TYPE_CLASSES[name]
        assert module == 'piping' and classes[-1] == 'OperatedValve'
    for name in NEW_INSTRUMENT_TYPES:
        assert dexpi.NEW_TYPE_CLASSES[name] == ('instrumentation', ('ProcessInstrumentationFunction',))


def test_example_export_without_pydexpi(tmp_path, monkeypatch):
    monkeypatch.setattr(dexpi, 'pydexpi_available', lambda: False)
    project = load_drawing_set(PASS).project
    message = dexpi.export_dexpi(project, tmp_path)
    assert (tmp_path / dexpi.SKIP_NAME).read_text(encoding='utf-8') == message.rstrip() + '\n'
    assert not (tmp_path / dexpi.XML_NAME).exists()


@pytest.mark.skipif(not pydexpi_available(), reason='pydexpi is not installed')
def test_example_export_with_pydexpi(tmp_path):
    project = load_drawing_set(PASS).project
    assert 'wrote' in dexpi.export_dexpi(project, tmp_path)
    assert (tmp_path / dexpi.XML_NAME).stat().st_size > 0
    text = (tmp_path / dexpi.XML_NAME).read_text(encoding='utf-8')
    for tag in project.live_tags():
        if tag.type in dexpi.NEW_TYPE_CLASSES or tag.type in {'tank', 'pump'}:
            assert tag.tag in text, tag.tag


def _fake_pydexpi(monkeypatch) -> dict:
    """Minimal stand-in for the pyDEXPI 2.x modules the exporter imports."""
    saved: dict = {}
    name_keys = ('tagName', 'pipingComponentName', 'positionNumber',
                 'processInstrumentationFunctionNumber')

    def make(name):
        def init(self, **kwargs):
            self.__dict__.update(kwargs)
            self.tag = next((kwargs[k] for k in name_keys if k in kwargs), None)
        return type(name, (), {'__init__': init})

    def module(name, **attrs):
        mod = types.ModuleType(name)
        for key, value in attrs.items():
            setattr(mod, key, value)
        monkeypatch.setitem(sys.modules, name, mod)
        return mod

    class Serializer:
        def save(self, model, directory, name):
            saved['model'] = model
            Path(directory, name).write_text('<fake/>', encoding='utf-8')

    names = ('Tank', 'CentrifugalPump', 'HeatExchanger', 'GateValve',
             'SpringLoadedGlobeSafetyValve', 'LiquidFilter', 'StaticMixer',
             'PressureVessel', 'BallValve', 'GlobeValve', 'OperatedValve',
             'ProcessInstrumentationFunction', 'PipingNetworkSegment',
             'PipingNetworkSystem', 'PlantModel', 'EngineeringModel')
    root = module('pydexpi')
    root.loaders = module('pydexpi.loaders', DexpiXmlSerializer=Serializer)
    root.pydexpi_classes = module('pydexpi.pydexpi_classes')
    root.pydexpi_classes.pydexpi_classes = module(
        'pydexpi.pydexpi_classes.pydexpi_classes', **{n: make(n) for n in names},
    )
    return saved


def _exported_items(model) -> list:
    plant = model.conceptualModel
    items = list(plant.taggedPlantItems)
    for system in plant.pipingNetworkSystems:
        for segment in system.segments:
            items.extend(segment.items)
    items.extend(plant.processInstrumentationFunctions)
    return items


def test_new_types_map_to_dexpi_classes(tmp_path, monkeypatch):
    saved = _fake_pydexpi(monkeypatch)
    monkeypatch.setattr(dexpi, 'pydexpi_available', lambda: True)
    project = load_drawing_set(PASS).project
    assert 'wrote' in dexpi.export_dexpi(project, tmp_path)
    got = {item.tag: type(item).__name__ for item in _exported_items(saved['model'])}
    want_new = {'filter': 'LiquidFilter', 'actuated_valve': 'BallValve', 'pressure_regulator': 'GlobeValve',
                'differential_pressure_transmitter': 'ProcessInstrumentationFunction'}
    for tag in project.live_tags():
        if tag.type in want_new:
            assert got.get(tag.tag) == want_new[tag.type], tag.tag
    # Existing mappings are unchanged.
    for tag in project.live_tags():
        if tag.type == 'tank':
            assert got[tag.tag] == 'Tank'
        if tag.type == 'pump':
            assert got[tag.tag] == 'CentrifugalPump'
    # Unmapped existing types (e.g. plain instruments) stay out, as before.
    assert not any(project.tags[t].type == 'pressure_transmitter' for t in got)
