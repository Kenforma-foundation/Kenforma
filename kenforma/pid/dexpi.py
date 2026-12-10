"""Optional pyDEXPI / DEXPI XML export."""

from __future__ import annotations

from pathlib import Path

from kenforma.pid.deps import PYDEXPI_SKIP, pydexpi_available
from kenforma.pid.model import PidProject

SKIP_NAME = 'DEXPI_SKIPPED.txt'
XML_NAME = 'dexpi.xml'

# DEXPI classes for the drawing-set type values (kenforma.pid.drawing_set
# NEW_*_TYPES): tag type -> (pyDEXPI class module, class names, first found wins).
NEW_TYPE_CLASSES = {
    'filter': ('equipment', ('LiquidFilter', 'Filter')),
    'mixer': ('equipment', ('StaticMixer', 'Mixer')),
    'receiver': ('equipment', ('PressureVessel', 'Vessel')),
    'cooler': ('equipment', ('HeatExchanger',)),
    'actuated_valve': ('piping', ('BallValve', 'OperatedValve')),
    'pressure_regulator': ('piping', ('GlobeValve', 'OperatedValve')),
    'level_transmitter': ('instrumentation', ('ProcessInstrumentationFunction',)),
    'level_switch': ('instrumentation', ('ProcessInstrumentationFunction',)),
    'pressure_switch': ('instrumentation', ('ProcessInstrumentationFunction',)),
    'differential_pressure_transmitter': ('instrumentation', ('ProcessInstrumentationFunction',)),
    'flow_controller': ('instrumentation', ('ProcessInstrumentationFunction',)),
}
# pyDEXPI 2.x keeps every DEXPI class in one module; the module names above
# are the DEXPI groups and decide which PlantModel list an item goes into.
_CLASS_MODULE = 'pydexpi.pydexpi_classes.pydexpi_classes'


def _skip(directory: Path, message: str) -> str:
    path = Path(directory) / SKIP_NAME
    path.write_text(message.rstrip() + '\n', encoding='utf-8')
    print(message)
    return message


def _new_type_class(type_name: str) -> type | None:
    """pyDEXPI class for a drawing-set type value, or None when unmapped or absent."""
    entry = NEW_TYPE_CLASSES.get(type_name)
    if entry is None:
        return None
    try:
        module = __import__(_CLASS_MODULE, fromlist=['*'])
    except ImportError:
        return None
    for class_name in entry[1]:
        cls = getattr(module, class_name, None)
        if cls is not None:
            return cls
    return None


def _try_build_and_save(project: PidProject, directory: Path) -> None:
    from pydexpi.loaders import DexpiXmlSerializer
    from pydexpi.pydexpi_classes import pydexpi_classes as classes

    # pyDEXPI 2.x (DEXPI 2.0.1): equipment is a TaggedPlantItem named by
    # tagName; valves are piping components inside a PipingNetworkSegment.
    equipment_map = {
        'tank': classes.Tank,
        'pump': classes.CentrifugalPump,
        'heat_exchanger': classes.HeatExchanger,
    }
    equipment = []
    piping_items = []
    functions = []
    for tag in project.live_tags():
        if tag.type in equipment_map:
            equipment.append(equipment_map[tag.type](tagName=tag.tag))
        elif tag.type == 'isolation_valve':
            piping_items.append(classes.GateValve(pipingComponentName=tag.tag))
        elif tag.type == 'relief':
            piping_items.append(
                classes.SpringLoadedGlobeSafetyValve(positionNumber=tag.tag)
            )
        elif tag.type in NEW_TYPE_CLASSES:
            cls = _new_type_class(tag.type)
            if cls is None:
                continue
            group = NEW_TYPE_CLASSES[tag.type][0]
            if group == 'equipment':
                equipment.append(cls(tagName=tag.tag))
            elif group == 'piping':
                piping_items.append(cls(pipingComponentName=tag.tag))
            else:
                functions.append(
                    cls(processInstrumentationFunctionNumber=tag.tag)
                )
    systems = []
    if piping_items:
        segment = classes.PipingNetworkSegment(items=piping_items)
        systems.append(classes.PipingNetworkSystem(segments=[segment]))
    plant = classes.PlantModel(
        taggedPlantItems=equipment,
        pipingNetworkSystems=systems,
        processInstrumentationFunctions=functions,
    )
    model = classes.EngineeringModel(
        conceptualModel=plant, originatingSystemName='Kenforma'
    )
    serializer = DexpiXmlSerializer()
    serializer.save(model, str(directory), XML_NAME)


def export_dexpi(project: PidProject, directory: Path) -> str:
    """Write DEXPI XML, or skip with a clear message if pyDEXPI is absent."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    skip_path = directory / SKIP_NAME
    xml_path = directory / XML_NAME
    if not pydexpi_available():
        if xml_path.exists():
            xml_path.unlink()
        return _skip(directory, PYDEXPI_SKIP)
    if skip_path.exists():
        skip_path.unlink()
    _try_build_and_save(project, directory)
    return f'wrote {xml_path}'
