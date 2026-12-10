# Kenforma FEM — pipe expansion loop Path A (2D shell / thin-wall)
# Study: docs/fem-pipe-expansion-loop-phase2-2026-09-20.md
# CAD:   examples/pipe_expansion_loop.kenforma (#1397)
#   anchor_inlet  ← Loop.bottom   (end-circle fixity)
#   anchor_outlet ← Loop.top      (end-circle fixity)
#   inner_bore    ← Bore.lateral  (shell-plane pressure; mid-surface
#                                  has no distinct ID face)
# Mesh:  fem/pipe_expansion_loop/mesh/pipe_expansion_loop_shell.msh
# Stack: MOOSE on libMesh; Exodus → VisIt. Not CalculiX. Not deal.II.
# No heat modules. No T. Same geometry as Path B.
#
# MOOSE_DIR is the MOOSE checkout. Default: $HOME/projects/moose.
# Laptop (aduggleby, same solid_mechanics-opt as the lifting eye):
#   conda activate moose
#   cd fem/pipe_expansion_loop
#   "${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
#     -i path_a_shell_linear_static.i
#
# SI: E in Pa, pressure in Pa, lengths in m, thickness = WALL.

[Mesh]
  [file]
    type = FileMeshGenerator
    file = mesh/pipe_expansion_loop_shell.msh
  []
[]

[Variables]
  [disp_x]
  []
  [disp_y]
  []
  [disp_z]
  []
  [rot_x]
  []
  [rot_y]
  []
[]

[AuxVariables]
  [vonmises_stress]
    order = CONSTANT
    family = MONOMIAL
  []
[]

[Kernels]
  [solid_disp_x]
    type = ADStressDivergenceShell
    variable = disp_x
    component = 0
    through_thickness_order = SECOND
  []
  [solid_disp_y]
    type = ADStressDivergenceShell
    variable = disp_y
    component = 1
    through_thickness_order = SECOND
  []
  [solid_disp_z]
    type = ADStressDivergenceShell
    variable = disp_z
    component = 2
    through_thickness_order = SECOND
  []
  [solid_rot_x]
    type = ADStressDivergenceShell
    variable = rot_x
    component = 3
    through_thickness_order = SECOND
  []
  [solid_rot_y]
    type = ADStressDivergenceShell
    variable = rot_y
    component = 4
    through_thickness_order = SECOND
  []
  # inner_bore pressure on the mid-surface. Quad winding puts
  # +normal along +r_tube; positive function is internal pressure.
  [pressure_inner_bore_x]
    type = ADDistributedLoadShell
    variable = disp_x
    displacements = 'disp_x disp_y disp_z'
    function = 1.0e6
    project_load_to_normal = true
  []
  [pressure_inner_bore_y]
    type = ADDistributedLoadShell
    variable = disp_y
    displacements = 'disp_x disp_y disp_z'
    function = 1.0e6
    project_load_to_normal = true
  []
  [pressure_inner_bore_z]
    type = ADDistributedLoadShell
    variable = disp_z
    displacements = 'disp_x disp_y disp_z'
    function = 1.0e6
    project_load_to_normal = true
  []
[]

[AuxKernels]
  [vonmises]
    type = RankTwoScalarAux
    rank_two_tensor = global_stress_t_points_0
    variable = vonmises_stress
    scalar_type = VonMisesStress
  []
[]

[BCs]
  [fix_disp_x]
    type = ADDirichletBC
    variable = disp_x
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_disp_y]
    type = ADDirichletBC
    variable = disp_y
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_disp_z]
    type = ADDirichletBC
    variable = disp_z
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_rot_x]
    type = ADDirichletBC
    variable = rot_x
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
  [fix_rot_y]
    type = ADDirichletBC
    variable = rot_y
    boundary = 'anchor_inlet anchor_outlet'
    value = 0
  []
[]

[Materials]
  [elasticity]
    type = ADComputeIsotropicElasticityTensorShell
    youngs_modulus = 2.10e11
    poissons_ratio = 0.30
    through_thickness_order = SECOND
  []
  [strain]
    type = ADComputeIncrementalShellStrain
    displacements = 'disp_x disp_y disp_z'
    rotations = 'rot_x rot_y'
    # WALL = 0.154 inch
    thickness = 3.9116e-3
    through_thickness_order = SECOND
  []
  [stress]
    type = ADComputeShellStress
    through_thickness_order = SECOND
  []
[]

[Preconditioning]
  [smp]
    type = SMP
    full = true
  []
[]

[Executioner]
  type = Transient
  solve_type = NEWTON
  petsc_options_iname = '-pc_type'
  petsc_options_value = 'lu'
  dt = 1
  end_time = 1
[]

[Outputs]
  exodus = true
  file_base = path_a_shell_linear_static
[]
