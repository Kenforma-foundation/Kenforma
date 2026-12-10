# Phase G1 — Sparse mate solver backend

**Seat:** 4 (GPU and rendering) · **Status:** design + implementation, one PR
**Roadmap item:** ROADMAP.md, Seat 4 — *"OSQP mate solver"*, and the target
that goes with it: **1,000 mates in under 500 ms**.

This note exists because the roadmap item names a solution (OSQP) before
anyone had measured the problem. Everything below was measured on the cloud
tier with `scripts/run_benchmark.py`, on 4 cores and no GPU, before the
solver was written. Nothing here is an estimate. Where a number came out
against the design I expected, it is in the note anyway — §4 is mostly a
record of two approaches that looked better on paper than they measured.

---

## 1. What is being measured

`scripts/run_benchmark.py --suite assembly` builds synthetic assemblies of N
part instances and times one **cold** solve — the warm-start cache is cleared
first, so the number is what a user pays on opening a file, not the warm
re-solve after nudging a part. Each configuration runs in its own child
process; §8 says why.

Each assembly is a set of 10 mm plates. At every junction:

| mate | residual rows |
|---|---:|
| `mate_concentric` on the bolt axis | 4 — three direction, one point |
| `mate_coincident` / `mate_distance` on the ±Z faces, alternating | 1 |
| `mate_coincident` on the ±X faces — a register against a datum | 1 |
| `mate_aligned` back to the base, every tenth instance | 3 |

Six rows against six DOF per junction, of which five are independent:
rotation about the bolt axis stays free. That is deliberate. A real bolted
joint behaves exactly that way, the resulting system is rank-deficient, and
a benchmark built on a fully-determined system would be measuring a problem
Kenforma does not have.

The ±X register is not decoration — see §7.1. Without it the model has a
genuinely free translation direction, and a second-order solver walks it.

**Two topologies**, because one number would hide the difference:

- **`grouped`** (the default, and the one the target is judged on) —
  sub-assemblies of ten parts, each group's first part bolted straight to a
  fixed base plate and the rest chained to their predecessor. Depth from the
  base is bounded by the group size. This is the shape real CAD assemblies
  have: a frame, and runs of parts hung off it.
- **`chain`** — one serial chain N parts deep. Not what an assembly looks
  like; it is the same shape as a 1000-link robot arm and its Jacobian is as
  ill-conditioned as this problem class gets. Reported so the headline number
  is not read as a claim about the worst case.

The generator builds assemblies in memory (`PartInstance(part=None)`) rather
than from `.kenforma` files. At N=1000 the file-backed path would spend all
its time in the runner resolving a thousand identical parts, which is not
what is being measured; mate residuals depend only on instance transforms and
the face/axis frames on the mate, which is the same shortcut
`tests/test_assembly_properties.py` already takes.

---

## 2. Where the time goes — measured, on CPU

### 2.1 The result

Cold solve, 4-core cloud runner, no GPU. `T/O` means the solve did not finish
inside a 300-second budget.

| topology | N | mates | residual rows | free DOF | dense — `backend='dense'` | sparse — `backend='sparse'` | speed-up |
|---|---:|---:|---:|---:|---|---|---:|
| grouped | 10 | 28 | 54 | 54 | 12 309 ms, 67 iter, RMS 4.8e-09 | **9.8 ms**, 6 iter, RMS 1.4e-12 | 1 256× |
| grouped | 100 | 307 | 621 | 594 | **T/O** (>300 s) | **57.6 ms**, 14 iter, RMS 1.4e-12 | >5 200× |
| grouped | 1000 | 3 097 | 6 291 | 5 994 | **T/O** (>300 s) | **367.8 ms**, 11 iter, RMS 8.5e-12 | >800× |
| chain | 10 | 28 | 54 | 54 | 12 980 ms, 67 iter, RMS 4.8e-09 | **13.7 ms**, 6 iter, RMS 1.4e-12 | 948× |
| chain | 100 | 307 | 621 | 594 | **T/O** (>300 s) | **47.5 ms**, 12 iter, RMS 8.1e-12 | >6 300× |
| chain | 1000 | 3 097 | 6 291 | 5 994 | **T/O** (>300 s) | **427.4 ms**, 17 iter, RMS 1.9e-11 | >700× |

**The roadmap's target is met with room to spare, and at three times the
stated size.** It asks for 1,000 mates under 500 ms; the N=1000 row is 3,097
mates, and the sparse backend solves it in 368 ms on the realistic topology
and 427 ms on the stress case. The residual is five orders inside the
threshold, not sitting on it.

**The dense path does not reach the target at any size.** It takes 12 seconds
on ten instances and does not finish a hundred inside five minutes. That is
not a marginal gap to close by tuning; §2.2 says where it goes.

### 2.2 The profile

`cProfile` on one dense solve of the 10-instance grouped assembly (28 mates,
54 residual rows, 54 free DOF):

| phase | share of the solve |
|---|---:|
| XLA compilation of the `value_and_grad` graph | 73% |
| JAX tracing — `residuals_jax` → jaxpr, then `jax.vjp` linearisation | 22% |
| everything else: L-BFGS-B, 67 iterations, the numpy callback | ~5% |

That is the whole story, and it is not what the roadmap item assumed. The
dense path's cost is dominated not by linear algebra but by **building the
computation graph**, and the graph is built by a Python loop over the mate
list:

```python
# kenforma/assembly/solver.py, _build_jax_residual_fn
for spec in mate_specs:          # one iteration per mate, unrolled into
    ...                          # the traced graph
    parts.append(...)
return jnp.concatenate(parts)
```

Every mate contributes its own nodes to the jaxpr, so the graph grows with
the mate count and XLA's compile time grows faster than linearly:

| mates | trace + compile of `value_and_grad` |
|---:|---:|
| 19 | 6.3 s |
| 61 | 61.5 s |

Three times the mates, ten times the compile. There is no reuse across solves
of different assemblies, and none across a structural edit to the same one.
At N=100 XLA prints its own `slow_operation_alarm`.

The second cost, invisible in a small profile but not at scale, is the
per-iteration callback: `solve_assembly` calls `_compute_residuals` — a Python
`for` loop over every mate, with `np.cross` and 4×4 products inside — once per
L-BFGS-B iteration, purely to record an RMS for the iteration history.

### 2.3 What is *not* the bottleneck

Nothing CUDA-shaped. The dense path's time is XLA's C++ compiler and CPython
bytecode; there is no GPU work here to make faster. That is why this backend,
despite living in `kenforma/gpu/`, contains no CUDA — see §7.4.

---

## 3. What a sparse Jacobian buys

Every mate references exactly two instances. So a row of the Jacobian has at
most 12 non-zeros — six pose DOF at each end — out of 6N columns:

| N | mates | Jacobian | non-zeros | fill |
|---:|---:|---|---:|---:|
| 10 | 28 | 54 × 54 | 612 | 20.99% |
| 100 | 307 | 621 × 594 | 6 930 | 1.88% |
| 1000 | 3 097 | 6 291 × 5 994 | 70 110 | 0.19% |

Three things follow.

1. **The graph problem disappears.** The derivative of each residual kind with
   respect to a pose is a closed form — one per mate kind, derived by hand in
   `kenforma/gpu/sparse_mate_solver.py` and checked against central
   differences in `tests/test_gpu_sparse_mate_solver.py`. There is no tracing
   and no compilation. Mates are bucketed by kind and each bucket is evaluated
   for all its mates at once in numpy, so there is no per-mate Python either:
   the Python cost is O(number of mate *kinds*), not O(number of mates).

2. **The sparsity pattern is built once.** Row and column indices do not depend
   on the pose, only the values do, so each evaluation is a gather into a fixed
   COO pattern rather than a symbolic re-assembly.

3. **Second-order steps become affordable.** L-BFGS-B is a first-order method
   approximating curvature it is never told. With J in hand, a Gauss-Newton
   step comes from one sparse factorisation, and the iteration count drops
   from 67 to 6 at N=10.

The measured effect of (1) and (2), per evaluation, grouped topology:

| N | mates | dense: `_compute_residuals` | sparse: residuals | sparse: residuals **and** analytic J |
|---:|---:|---:|---:|---:|
| 10 | 28 | 0.51 ms | 0.08 ms | 0.32 ms |
| 100 | 307 | 6.32 ms | 0.14 ms | 0.62 ms |
| 1000 | 3 097 | 58.79 ms | 0.47 ms | **2.63 ms** |

At N=1000 the dense path spends 59 ms per iteration on bookkeeping alone. The
sparse path produces the residual *and* the full analytic Jacobian in 2.6 ms.

---

## 4. Why not OSQP — and why it ships anyway

The roadmap suggests OSQP. OSQP solves

    min ½ δᵀPδ + qᵀδ    s.t.   l ≤ Aδ ≤ u

so a Gauss-Newton step maps onto it as **P = JᵀJ**, **q = Jᵀr**, with a box
`−Δ ≤ δ ≤ Δ` as the trust region. That is a real and principled formulation:
the box globalises the step by clipping it to a region the linearisation is
good over, instead of inflating a damping parameter until the step is short
enough. It is implemented, tested, and selected by `backend='osqp'`.

It is not the default. Measured, N=1000, cold, both topologies:

| step | grouped ms | grouped RMS | chain ms | chain RMS |
|---|---:|---:|---:|---:|
| damped normal equations + `splu` (**default**) | **368** | 8.5e-12 | **427** | 1.9e-11 |
| OSQP box trust region | 807 | 2.2e-12 | 1 384 | 7.6e-09 |

OSQP is 2.2× slower on the realistic topology and 3.2× on the stress case, and
loses its accuracy advantage on the harder one (7.6e-09 against 1.9e-11). It re-factorises its KKT matrix on
every outer iteration — each accept/reject re-linearises, so its warm-start
machinery never gets to amortise — and forming `P = JᵀJ` costs it the same
squared conditioning the damped normal equations pay anyway.

### 4.1 The one that looked like the winner

`scipy.optimize.least_squares(method='trf', tr_solver='lsmr', x_scale='jac')`
fed the same analytic Jacobian looks unbeatable: **123 ms at N=1000 with an
RMS of 3.8e-17**, against 315 ms and 8.5e-12 for the shipped default. It never
forms JᵀJ, so it never squares the condition number.

Then look at where it put the parts: **up to 11.9 m from where they started.**

That is not a bug in scipy. The mate system is under-determined (§7.1), so
"the pose with the smallest residual" is a subspace rather than a point, and a
trust-region method walks to the far side of it. Pinning it with a Tikhonov
term `w²‖x − x₀‖²` is the textbook fix and fails in practice — at every weight
tried it either does not bind or destroys the conditioning the LSMR step
depends on:

| anchor weight | Jacobians | RMS | max displacement | time |
|---:|---:|---:|---:|---:|
| 0 | 8 | 3.8e-17 | 11.9 | 123 ms |
| 1e-7 | 427 | 1.7e-05 | 4 738 | 84 s |
| 1e-5 | 490 | 6.5e-08 | 21.8 | 55 s |
| 1e-3 | 497 | 1.9e-05 | 11.9 | 4.1 s |

Only the first row converged at all.

**Levenberg-Marquardt's damping is the regularisation this problem needs, and
it is free.** `λ·diag(JᵀJ)` penalises movement away from the *current* iterate,
so a direction nothing constrains barely moves, and the solve lands next to
the pose the user started from. That is the answer a CAD user means, and it is
what makes the two backends agree on the shipped examples. So the default is

    (JᵀJ + λ·diag(JᵀJ)) δ = −Jᵀr

factorised with `scipy.sparse.linalg.splu` (SuiteSparse), with the
Levenberg-Marquardt accept/reject loop around it.

### 4.2 The stopping rule, and the limit it works around

Forming JᵀJ squares the condition number of J. On a long mate graph that costs
roughly half the available digits, and past RMS ≈ 1e-8 the iteration can stop
taking Newton steps and start creeping — measured, on an early version of this
benchmark, at 290 iterations to move from 1.9e-8 to 9.2e-11.

`solve_assembly` declares a solve converged at **RMS < 100·tol**, i.e. 1e-6 at
the default tolerance. So the backend stops when:

- the RMS reaches the numerical floor (100× *below* the default tolerance), or
- the gradient goes flat, or
- no step reduces the residual, or
- the answer is already an order of magnitude inside the acceptance threshold
  **and** the last step bought less than 10% of the remaining cost, or
- 20 steps have been spent polishing an answer that was already inside.

Above the acceptance threshold none of the stall rules can fire, so a solve
that has not yet reached tolerance is never cut short. The margin requirement
(an order inside, not merely inside) exists so a converged solve is never
reported sitting on the line it is measured against — that would make
`converged` a coin flip across machines.

In the event the stall rules do not fire on the benchmark at all: the shipped
default reaches 8.5e-12 (grouped) and 1.9e-11 (chain) at N=1000, five orders
inside the threshold, on a residual-floor or flat-gradient exit. They are
there for the case that is not in the benchmark — the early version of this
model, which was under-constrained, hit them repeatedly.

---

## 5. Warm start

Unchanged, and deliberately so. The warm-start cache (`_WarmStartCache`, keyed
on a host document token compared by value (`assembly._warm_document_id`),
assembly name, instance names, and a mate fingerprint of entity refs —
including local point / normal / direction — plus kinds) lives in `kenforma/assembly/solver.py`
and is *outside* the backend dispatch. Both backends:

- get the same warm → cold → identity candidate sequence;
- read and write the same cache;
- report the same `MateSolveResult.warm_start` flag.

The pose vector means the same thing to both — same packing, same Euler
convention — so a dense solution warm-starts a sparse solve and vice versa.
`tests/test_gpu_sparse_mate_solver.py::TestWarmStartWithSparse` pins that
crossover explicitly.

What the sparse backend adds is that a warm start is genuinely free: from the
cached solution the gradient is already flat, the loop exits at iteration
zero, and no factorisation happens. The dense path still pays its full
trace-and-compile cost on a warm start, because the graph is per-assembly and
the cache holds a vector, not a compiled function. That is the largest
remaining win available to the dense path, and it is not this PR's to take.

---

## 6. The hook in the kernel's solver

One argument and one dispatch, in `kenforma/assembly/solver.py`:

```python
def solve_assembly(assembly, tol=1e-8, max_iter=500, verbose=False,
                   should_cancel=None, backend='auto') -> MateSolveResult:
```

`backend` defaults to `'auto'`. That name is dense L-BFGS-B below
`_SPARSE_AUTO_MIN_MATES` (256) and the sparse Jacobian / LM path at or
above it when every mate kind is one the sparse residual implements.
An explicit `'dense'` or `'sparse'` is left alone, so a crossover bench
at 64/128/256/512 must pass `backend=` on every row — omitting it now
runs `auto`, which is sparse at 256+ mates. Inside, after
fixed-instance detection and the trivial-case returns:

```python
sparse_problem = None
if backend != 'dense':
    from kenforma.gpu.sparse_mate_solver import SparseMateProblem
    sparse_problem = SparseMateProblem(free_insts, all_transforms, mates)
```

and, in the candidate-start loop, one more branch calling `minimize_sparse`
instead of `scipy.optimize.minimize`. The import is lazy, so
`kenforma.assembly` does not grow a dependency on `kenforma.gpu`.

**Everything else stays in the kernel's file** — fixed-instance detection, the
warm/cold/identity sequence, applying the solution onto the instances, the
per-mate residual dict, the `MateSolveResult`. That is the point of putting
the seam at the inner minimisation: the two backends cannot disagree about
what a fixed instance is, or about when a solve counts as converged, because
neither of them decides.

`minimize_sparse` returns an object shaped like the part of scipy's
`OptimizeResult` that `solve_assembly` reads — `.x`, `.nit`, `.message` — so
the branch stays a branch and not a translation layer.

### Not changed, and why

- **`Assembly.solve()`** takes no `backend` argument. The passthrough is two
  lines in `kenforma/assembly/__init__.py`; it belongs to the kernel seat, and
  this PR deliberately touches exactly one file under `kenforma/assembly/`.
- **The residual definitions.** `SparseMateProblem` mirrors
  `_compute_residuals` row for row, including the mates it silently skips
  (FIXED, a missing entity, an entity type that does not match the kind).
  Where the dense path is wrong the sparse path is wrong identically, on
  purpose — a backend is not the place to change semantics. §7.1 is the
  sharpest instance of that.

---

## 7. Known limitations, and one bug for the kernel seat

### 7.1 `MateType.CONCENTRIC` does not make axes concentric

This is the significant finding of the exercise, and it is not in this seat's
code. `kenforma/assembly/solver.py`'s point-on-axis residual is

```python
residuals.append(float(np.cross(pb - pa, da)[0]))
```

— one *component* of the cross product, where the docstring says "1
point-on-axis distance". For the usual case of a `+Z` axis,
`cross(v, Z) = (v_y, −v_x, 0)`, so component `[0]` constrains `v_y` and says
nothing whatever about `v_x`. `MateConstraint.residual()` in
`kenforma/assembly/__init__.py` has the matching gap: for CONCENTRIC it
returns only the direction cross-product norm and never looks at the points at
all.

A stack of concentric mates therefore leaves a whole translation direction
free. Measured on 1000 plates joined by a bolt axis and a face mate and
nothing else: every residual reads 1e-14 with a plate **915 m** from where it
started. The dense L-BFGS-B path hides this — a first-order method with a
small step budget stays near where it started — which is why it has gone
unnoticed. A second-order method does not.

**For the kernel seat.** The fix is to constrain the perpendicular offset
rather than one component of it — but *which* rows matters, and the obvious
answer is wrong. `cross(v, da)` as a function of `v` has rank 2 (it is
perpendicular to `da`), so it is tempting to keep two of its three components.
That only works for one axis direction:

| axis | rank of all three rows | rank of components [0] and [1] |
|---|---:|---:|
| `+Z` | 2 | 2 |
| `+X` | 2 | **1** |
| `+Y` | 2 | **1** |

Keeping a fixed pair of components reproduces exactly the present bug on a
different axis. Take **all three components** of `cross(pb − pa, da)` — the
redundancy is benign in a least-squares residual — or equivalently the three
components of the rejection `(pb − pa) − ((pb − pa)·da) da`. Not the norm of
either: it is not differentiable at zero, which is where the solution is.

That makes CONCENTRIC six residual rows rather than four, so `n_constraints`
and every RMS this solver reports move with it, and
`MateConstraint.residual()` needs the point term it currently omits
altogether.

**Why this seat is not making that change.** It is not local to a solver
backend. It touches `MateConstraint.residual()` in
`kenforma/assembly/__init__.py`, both residual paths in
`kenforma/assembly/solver.py`, and the row count every caller sees; it can
move the solved pose of every shipped example that uses a concentric mate;
and `tests/test_assembly_properties.py::TestConcentricAlignsAxes` documents
the present behaviour as *deliberate* Round-1 semantics — "concentric
currently enforces direction parallelism only, not full axis coincidence
(that's planned for Round 2). The property test pins the current semantics so
any future change is intentional." Changing semantics a kernel-owned test
deliberately pins is the kernel seat's call, not a GPU-seat backend's.

The sparse side of it is small and this seat will make it in the same pass on
request: three more rows in the `concentric` bucket, and the two extra
derivative rows alongside the one already derived. Until then:

- the benchmark's assemblies carry an explicit ±X register so they are not
  free-floating (§1);
- `minimize_sparse` reports the displacement in
  `MateSolveResult.message` when a solve moves an instance more than a metre,
  so a model with this problem says so rather than quietly relocating;
- `tests/test_gpu_sparse_mate_solver.py::TestNumericalEdges` pins both the
  runaway and the note, so a fix in the kernel will visibly change them.

Clamping the step was tried first and is worse: with a cap anywhere from 0.05
to 10 the same model runs out of iterations at RMS 6e-2 instead of converging,
because shortening the step shortens its useful component along with the
runaway one. Reporting beats preventing here.

### 7.2 The angle mate at the pole

`mate_angle`'s residual is `arccos(na·nb) − θ`. Where the two normals are
exactly parallel, `d(arccos u)/du` is infinite while `du/dθ` is exactly zero,
so the gradient vanishes and no first- or second-order method moves. **Both
backends fail this case identically** — the dense path returns `ABNORMAL` with
the instance unmoved, the sparse one reports a flat gradient. It is a property
of the residual formulation in `kenforma/assembly/`, not of either solver, and
fixing it (a `1 − cos` formulation, or nudging the start pose off the pole) is
the kernel seat's call. `TestNumericalEdges` pins the parity so a future fix
has to fix both.

### 7.3 Under-determined systems have no unique pose

Four of the five shipped example assemblies solve to bit-identical transforms
on both backends. The fifth, `rocker_arm`, has a direction in which the pose
moves ~2 µm while the residual moves ~1e-10, so the backends stop at different
points of the same solution set. The contract is on residuals, and the sparse
backend's are the smaller of the two there (1.7e-15 against 7.7e-10). The
parity test allows 1e-5 m and says why.

### 7.4 No GPU

Sparse factorisation of a 6000×6000 banded matrix is latency-bound, not
throughput-bound; a GPU would lose to SuiteSparse at this size. If a batched
CUDA solve is ever worth having — many small assemblies at once, which is the
shape `jax.vmap` is good at — it starts from this Jacobian, and that is why
the module lives under `kenforma/gpu/`.

### 7.5 `osqp` is optional

It is in `setup.py`'s `gpu` extra. `backend='osqp'` without it raises an
`ImportError` naming the extra and pointing at `backend='sparse'`; nothing
else in Kenforma imports it.

---

## 8. Reproducing this

```bash
# The table in §2.1
python scripts/run_benchmark.py --suite assembly \
    --assembly-n 10 100 1000 \
    --assembly-topology grouped chain \
    --assembly-backend dense sparse osqp \
    --assembly-timeout 300

# The CI smoke test, N=100
python scripts/run_benchmark.py --suite assembly --ci --assembly-backend sparse
```

Each configuration runs in its own child process with a hard timeout. A
signal-based timeout is not enough, and the first version of this harness used
one: the dense backend spends most of the large cases inside XLA's C++
compiler, where a Python signal handler never gets to run, so `SIGALRM` never
fired and the harness hung instead of reporting. A timed-out row prints `T/O`
— that is a result, not an error, and it is the honest thing to print about a
case that does not finish. The `gradient_backend` cell on that row is
`timeout`, not the requested name: the solve did not finish, so it did
not run a backend.
