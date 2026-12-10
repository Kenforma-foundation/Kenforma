# Kenforma FEM — lifting-eye linear static (phase 1)
# Study: docs/fem-lifting-eye-linear-static-2026-09-20.md
# CAD:   examples/lifting_eye.kenforma (bolted pad eye; aliases #1390)
#   mount_face ← Flange.bottom
#   bolt_1..4  ← Bolt1.wall .. Bolt4.wall (M8 clearance bores)
#   hoist_bore ← HoistBore.wall
# Mesh:  fem/lifting_eye/mesh/lifting_eye.msh (envelope of that example)
# Stack: MOOSE on libMesh; Exodus → VisIt. Not CalculiX. Not deal.II.
#
# MOOSE_DIR is the MOOSE checkout. Default: $HOME/projects/moose.
# Laptop (aduggleby, MOOSE conda env from the 2026-09-19 spike):
#   conda activate moose
#   cd fem/lifting_eye
#   "${MOOSE_DIR:-$HOME/projects/moose}/modules/solid_mechanics/solid_mechanics-opt" \
#     -i lifting_eye_linear_static.i
#
# SI: E in Pa, traction in Pa, lengths in m. 10 kN hoist smeared
# over the CAD bore A = 2*pi*0.010*0.022.

[GlobalParams]
  displacements = 'disp_x disp_y disp_z'
[]

[Mesh]
  [file]
    type = FileMeshGenerator
    file = mesh/lifting_eye.msh
  []
[]

[Physics]
  [SolidMechanics]
    [QuasiStatic]
      [all]
        add_variables = true
        strain = SMALL
        incremental = false
        generate_output = 'stress_xx stress_yy stress_zz vonmises_stress'
      []
    []
  []
[]

[BCs]
  [fix_x]
    type = DirichletBC
    variable = disp_x
    boundary = 'mount_face bolt_1 bolt_2 bolt_3 bolt_4'
    value = 0
  []
  [fix_y]
    type = DirichletBC
    variable = disp_y
    boundary = 'mount_face bolt_1 bolt_2 bolt_3 bolt_4'
    value = 0
  []
  [fix_z]
    type = DirichletBC
    variable = disp_z
    boundary = 'mount_face bolt_1 bolt_2 bolt_3 bolt_4'
    value = 0
  []
  [hoist_z]
    type = NeumannBC
    variable = disp_z
    boundary = hoist_bore
    # 10000 N / (2 * pi * 0.010 m * 0.022 m)
    value = 7.234315595086e6
  []
[]

[Materials]
  [elasticity]
    type = ComputeIsotropicElasticityTensor
    youngs_modulus = 2.10e11
    poissons_ratio = 0.30
  []
  [stress]
    type = ComputeLinearElasticStress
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
  file_base = lifting_eye_linear_static
[]
