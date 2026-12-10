"""Linear-static studies for any Kenforma part.

``StudyMesh`` is the study mesh — not a mesher product. It writes a
Gmsh 2.2 ``.msh`` that MOOSE ``FileMeshGenerator`` already reads.
In-app fringe plots are out of scope. A solve writes Exodus for VisIt.
"""

from kenforma.fem.mesh import StudyMesh
from kenforma.fem.study import Force, LinearStaticStudy, Pressure
from kenforma.fem.thermal_modal import (
    ALUMINUM_6061_T6,
    COPPER_C110,
    STEEL_1018,
    THERMAL_MATERIALS,
    TITANIUM_6AL4V,
    ConvectionBC,
    FixedDisplacementBC,
    FixedTemperatureBC,
    HeatFluxBC,
    InternalHeatGeneration,
    ModalBeamResult,
    ModalStudy,
    SteadyStateThermalStudy,
    ThermalAnalyticResult,
    ThermalMaterial,
    resolve_thermal_material,
)
from kenforma.fem.nonlinear_buckling import (
    BUCKLING_K_FACTORS,
    YIELD_STRENGTH_PA,
    BucklingResult,
    BucklingStudy,
    ElastoplasticResult,
    NonlinearStaticStudy,
    SurfaceTractionBC,
)
from kenforma.fem.fatigue_and_bolts import (
    SN_MATERIALS,
    BoltedJointResult,
    BoltedJointSpec,
    CycleBlockFatigueResult,
    FatigueResult,
    SNMaterialCurve,
    StressCycleBlock,
    analyze_bolted_joint,
    analyze_fatigue,
)
from kenforma.fem.thermo_mechanical import (
    CTE_PER_K,
    ThermoMechanicalResult,
    ThermoMechanicalStudy,
)

__all__ = [
    'Force',
    'LinearStaticStudy',
    'Pressure',
    'StudyMesh',
    'ALUMINUM_6061_T6',
    'BUCKLING_K_FACTORS',
    'COPPER_C110',
    'CTE_PER_K',
    'SN_MATERIALS',
    'STEEL_1018',
    'THERMAL_MATERIALS',
    'TITANIUM_6AL4V',
    'YIELD_STRENGTH_PA',
    'BoltedJointResult',
    'BoltedJointSpec',
    'BucklingResult',
    'BucklingStudy',
    'ConvectionBC',
    'CycleBlockFatigueResult',
    'ElastoplasticResult',
    'FatigueResult',
    'FixedDisplacementBC',
    'FixedTemperatureBC',
    'HeatFluxBC',
    'InternalHeatGeneration',
    'ModalBeamResult',
    'ModalStudy',
    'NonlinearStaticStudy',
    'SNMaterialCurve',
    'SteadyStateThermalStudy',
    'StressCycleBlock',
    'SurfaceTractionBC',
    'ThermalAnalyticResult',
    'ThermalMaterial',
    'ThermoMechanicalResult',
    'ThermoMechanicalStudy',
    'analyze_bolted_joint',
    'analyze_fatigue',
    'resolve_thermal_material',
]
