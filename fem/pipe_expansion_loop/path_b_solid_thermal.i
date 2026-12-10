# Kenforma FEM — pipe expansion loop Path B (3D solid, heat + stress)
# Study: docs/fem-pipe-expansion-loop-phase2-2026-09-20.md
# CAD:   examples/pipe_expansion_loop.kenforma (#1397)
#   anchor_inlet  ← Loop.bottom   (annular-end fixity)
#   anchor_outlet ← Loop.top      (annular-end fixity)
#   inner_bore    ← Bore.lateral  (pressure + fluid T)
#   outer_od      ← Loop.lateral  (convection)
# Mesh:  fem/pipe_expansion_loop/mesh/pipe_expansion_loop_solid.msh
# Stack: MOOSE on libMesh; Exodus → VisIt. Not CalculiX. Not deal.II.
# Same geometry as Path A. This deck needs CombinedApp — see below.
#
# solid_mechanics-opt cannot run this file: HeatConduction,
# HeatConductionMaterial, and ConvectiveHeatFluxBC live in
# HeatTransferApp. Build CombinedApp once if missing:
# MOOSE_DIR is the MOOSE checkout. Default: $HOME/projects/moose.
#   cd "${MOOSE_DIR:-$HOME/projects/moose}/modules/combined"
#   make -j 8 METHOD=opt
#
# Laptop (aduggleby, moose conda env from the 2026-09-19 spike):
#   conda activate moose
#   cd fem/pipe_expansion_loop
#   "${MOOSE_DIR:-$HOME/projects/moose}/modules/combined/combined-opt" \
#     -i path_b_solid_thermal.i
#
# SI: E in Pa, pressure in Pa, T in K, lengths in m.

[GlobalParams]
  displacements = 'disp_x disp_y disp_z'
[]

[Mesh]
  [file]
    type = FileMeshGenerator
    file = mesh/pipe_expansion_loop_solid.msh
  []
[]

[Variables]
  [T]
    initial_condition = 293.15
  []
[]

[Kernels]
  [heat]
    type = HeatConduction
    variable = T
  []
[]

[Physics]
  [SolidMechanics]
    [QuasiStatic]
      [all]
        add_variables = true
        strain = SMALL
        incremental = false
        eigenstrain_names = thermal_expansion
        generate_output = 'stress_xx stress_yy stress_zz vonmises_stress'
      []
    []
  []
[]

[BCs]
  [fix_x]
    type = DirichletBC
    variable = disp_x
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_y]
    type = DirichletBC
    variable = disp_y
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_z]
    type = DirichletBC
    variable = disp_z
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fluid_T]
    type = DirichletBC
    variable = T
    boundary = inner_bore
    # 150 C process fluid
    value = 423.15
  []
  [outer_film]
    type = ConvectiveHeatFluxBC
    variable = T
    boundary = outer_od
    T_infinity = 293.15
    heat_transfer_coefficient = 25
  []
  [Pressure]
    [inner_bore]
      boundary = inner_bore
      factor = 1.0e6
    []
  []
[]

[Materials]
  [elasticity]
    type = ComputeIsotropicElasticityTensor
    youngs_modulus = 2.10e11
    poissons_ratio = 0.30
  []
  [thermal_expansion]
    type = ComputeThermalExpansionEigenstrain
    temperature = T
    stress_free_temperature = 293.15
    thermal_expansion_coeff = 1.2e-5
    eigenstrain_name = thermal_expansion
  []
  [stress]
    type = ComputeLinearElasticStress
  []
  [conductivity]
    type = HeatConductionMaterial
    thermal_conductivity = 45
  []
[]

[Preconditioning]
  [smp]
    type = SMP
    full = true
  []
[]

[Executioner]
  type = Steady
  solve_type = NEWTON
  petsc_options_iname = '-pc_type'
  petsc_options_value = 'lu'
[]

[Outputs]
  exodus = true
  file_base = path_b_solid_thermal
[]
