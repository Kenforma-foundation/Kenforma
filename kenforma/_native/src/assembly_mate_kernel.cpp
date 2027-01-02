// Direct C++20 + Eigen + OpenMP SE(3) tangent-space Levenberg-Marquardt
// assembly mate constraint solver for Kenforma.
//
// Compiles cleanly on Linux (GCC/Clang) and Windows (MSVC /std:c++20 /O2 /openmp /DNOMINMAX).
// All OpenMP parallel loops use signed 32-bit `int` indices for MSVC OpenMP 2.0 compliance.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

#ifdef KENFORMA_USE_EIGEN
#include <Eigen/Dense>
#include <Eigen/Sparse>
#include <Eigen/SparseCholesky>
#endif

#if defined(_WIN32)
#define KF_MATE_API __declspec(dllexport)
#else
#define KF_MATE_API __attribute__((visibility("default")))
#endif

namespace {

// Mate kind codes matching kenforma/_native/mate_solver_bridge.py
constexpr int32_t MATE_COINCIDENT    = 0;
constexpr int32_t MATE_OFFSET        = 1;
constexpr int32_t MATE_ALIGNED       = 2;
constexpr int32_t MATE_CONCENTRIC    = 3;
constexpr int32_t MATE_ANGLE         = 4;
constexpr int32_t MATE_PARALLEL      = 5;
constexpr int32_t MATE_PERPENDICULAR = 6;
constexpr int32_t MATE_TANGENT       = 7;
constexpr int32_t MATE_FRAME         = 8;

struct Vec3 {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

inline Vec3 operator+(const Vec3& a, const Vec3& b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3 operator-(const Vec3& a, const Vec3& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3 operator*(double s, const Vec3& a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot3(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross3(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

struct BodyPose {
    double R[9];  // row-major 3x3
    Vec3 t;
};

inline Vec3 rot_vec(const double R[9], const Vec3& v) {
    return {
        R[0] * v.x + R[1] * v.y + R[2] * v.z,
        R[3] * v.x + R[4] * v.y + R[5] * v.z,
        R[6] * v.x + R[7] * v.y + R[8] * v.z,
    };
}

inline void mat3_mul(const double A[9], const double B[9], double C[9]) {
    for (int i = 0; i < 3; ++i) {
        const double a0 = A[i * 3 + 0];
        const double a1 = A[i * 3 + 1];
        const double a2 = A[i * 3 + 2];
        C[i * 3 + 0] = a0 * B[0] + a1 * B[3] + a2 * B[6];
        C[i * 3 + 1] = a0 * B[1] + a1 * B[4] + a2 * B[7];
        C[i * 3 + 2] = a0 * B[2] + a1 * B[5] + a2 * B[8];
    }
}

// Rodrigues exponential map exp([w]_x)
inline void so3_exp(const Vec3& w, double R[9]) {
    const double th2 = dot3(w, w);
    double A = 0.0;
    double B = 0.0;
    if (th2 < 1.0e-12) {
        A = 1.0 - th2 / 6.0 + (th2 * th2) / 120.0;
        B = 0.5 - th2 / 24.0 + (th2 * th2) / 720.0;
    } else {
        const double th = std::sqrt(th2);
        A = std::sin(th) / th;
        B = (1.0 - std::cos(th)) / th2;
    }
    const double wx = w.x, wy = w.y, wz = w.z;
    // [w]_x^2
    const double xx = -(wy * wy + wz * wz);
    const double yy = -(wx * wx + wz * wz);
    const double zz = -(wx * wx + wy * wy);
    const double xy = wx * wy;
    const double xz = wx * wz;
    const double yz = wy * wz;

    R[0] = 1.0 + B * xx;
    R[1] = -A * wz + B * xy;
    R[2] =  A * wy + B * xz;
    R[3] =  A * wz + B * xy;
    R[4] = 1.0 + B * yy;
    R[5] = -A * wx + B * yz;
    R[6] = -A * wy + B * xz;
    R[7] =  A * wx + B * yz;
    R[8] = 1.0 + B * zz;
}

inline void orthonormalize_R(double R[9]) {
    Vec3 c0{R[0], R[3], R[6]};
    Vec3 c1{R[1], R[4], R[7]};
    const double n0 = std::sqrt(dot3(c0, c0));
    if (n0 > 1.0e-15) {
        c0 = (1.0 / n0) * c0;
    }
    c1 = c1 - dot3(c0, c1) * c0;
    const double n1 = std::sqrt(dot3(c1, c1));
    if (n1 > 1.0e-15) {
        c1 = (1.0 / n1) * c1;
    }
    const Vec3 c2 = cross3(c0, c1);
    R[0] = c0.x; R[1] = c1.x; R[2] = c2.x;
    R[3] = c0.y; R[4] = c1.y; R[5] = c2.y;
    R[6] = c0.z; R[7] = c1.z; R[8] = c2.z;
}

// Skew matrix [v]_x (row-major 3x3)
inline void skew3(const Vec3& v, double S[9]) {
    S[0] =  0.0; S[1] = -v.z; S[2] =  v.y;
    S[3] =  v.z; S[4] =  0.0; S[5] = -v.x;
    S[6] = -v.y; S[7] =  v.x; S[8] =  0.0;
}

struct MateBlock {
    int32_t body_a = -1;
    int32_t body_b = -1;
    int32_t n_rows = 0;
    double r[9];
    double ja[9][6];
    double jb[9][6];
};

inline void set_row_zero(MateBlock& blk, int row) {
    for (int k = 0; k < 6; ++k) {
        blk.ja[row][k] = 0.0;
        blk.jb[row][k] = 0.0;
    }
}

// Append scalar separation row: dot(pb - pa, na) - target
// where pa = ta + ra, pb = tb + rb, na = Ra * na_loc
inline void add_sep_row(
    MateBlock& blk,
    const Vec3& pb_minus_pa,
    const Vec3& pb_minus_ta,
    const Vec3& rb,
    const Vec3& na,
    double target,
    bool need_jac) {
    const int row = blk.n_rows++;
    blk.r[row] = dot3(pb_minus_pa, na) - target;
    if (!need_jac) return;
    set_row_zero(blk, row);
    const Vec3 dfa_w = cross3(na, pb_minus_ta);
    const Vec3 dfb_w = cross3(rb, na);
    blk.ja[row][0] = -na.x; blk.ja[row][1] = -na.y; blk.ja[row][2] = -na.z;
    blk.ja[row][3] = dfa_w.x; blk.ja[row][4] = dfa_w.y; blk.ja[row][5] = dfa_w.z;
    blk.jb[row][0] =  na.x; blk.jb[row][1] =  na.y; blk.jb[row][2] =  na.z;
    blk.jb[row][3] = dfb_w.x; blk.jb[row][4] = dfb_w.y; blk.jb[row][5] = dfb_w.z;
}

// Append 3 rows: cross(da, db)
// d/dwa = [db]_x [da]_x, d/dwb = -[da]_x [db]_x
inline void add_dir_cross_rows(
    MateBlock& blk, const Vec3& da, const Vec3& db, bool need_jac) {
    const Vec3 c = cross3(da, db);
    const int r0 = blk.n_rows;
    blk.n_rows += 3;
    blk.r[r0 + 0] = c.x;
    blk.r[r0 + 1] = c.y;
    blk.r[r0 + 2] = c.z;
    if (!need_jac) return;
    double Sa[9], Sb[9], Ja[9], Jb[9];
    skew3(da, Sa);
    skew3(db, Sb);
    mat3_mul(Sb, Sa, Ja);
    mat3_mul(Sa, Sb, Jb);
    for (int i = 0; i < 3; ++i) {
        set_row_zero(blk, r0 + i);
        for (int j = 0; j < 3; ++j) {
            blk.ja[r0 + i][3 + j] =  Ja[i * 3 + j];
            blk.jb[r0 + i][3 + j] = -Jb[i * 3 + j];
        }
    }
}

// Append 3 rows: da - s * db
// d/dwa = -[da]_x, d/dwb = +s * [db]_x
inline void add_dir_diff_rows(
    MateBlock& blk, const Vec3& da, const Vec3& db, double s, bool need_jac) {
    const int r0 = blk.n_rows;
    blk.n_rows += 3;
    blk.r[r0 + 0] = da.x - s * db.x;
    blk.r[r0 + 1] = da.y - s * db.y;
    blk.r[r0 + 2] = da.z - s * db.z;
    if (!need_jac) return;
    double Sa[9], Sb[9];
    skew3(da, Sa);
    skew3(db, Sb);
    for (int i = 0; i < 3; ++i) {
        set_row_zero(blk, r0 + i);
        for (int j = 0; j < 3; ++j) {
            blk.ja[r0 + i][3 + j] = -Sa[i * 3 + j];
            blk.jb[r0 + i][3 + j] =  s * Sb[i * 3 + j];
        }
    }
}

// Append 1 row: dot(da, db) - target
// d/dwa = cross(da, db)^T, d/dwb = -cross(da, db)^T
inline void add_dir_dot_row(
    MateBlock& blk, const Vec3& da, const Vec3& db, double target, bool need_jac) {
    const int row = blk.n_rows++;
    blk.r[row] = dot3(da, db) - target;
    if (!need_jac) return;
    set_row_zero(blk, row);
    const Vec3 g = cross3(da, db);
    blk.ja[row][3] =  g.x; blk.ja[row][4] =  g.y; blk.ja[row][5] =  g.z;
    blk.jb[row][3] = -g.x; blk.jb[row][4] = -g.y; blk.jb[row][5] = -g.z;
}

// Append 3 rows: cross(pb - pa, da)
// d/dta = +[da]_x, d/dwa = [da]_x [ra]_x - [dp]_x [da]_x
// d/dtb = -[da]_x, d/dwb = [da]_x [rb]_x
inline void add_perp_offset_rows(
    MateBlock& blk, const Vec3& dp, const Vec3& ra, const Vec3& rb, const Vec3& da, bool need_jac) {
    const Vec3 c = cross3(dp, da);
    const int r0 = blk.n_rows;
    blk.n_rows += 3;
    blk.r[r0 + 0] = c.x;
    blk.r[r0 + 1] = c.y;
    blk.r[r0 + 2] = c.z;
    if (!need_jac) return;
    double Sda[9], Sra[9], Srb[9], Sdp[9];
    double T1[9], T2[9], Jwb[9];
    skew3(da, Sda);
    skew3(ra, Sra);
    skew3(rb, Srb);
    skew3(dp, Sdp);
    mat3_mul(Sda, Sra, T1);
    mat3_mul(Sdp, Sda, T2);
    mat3_mul(Sda, Srb, Jwb);
    for (int i = 0; i < 3; ++i) {
        set_row_zero(blk, r0 + i);
        for (int j = 0; j < 3; ++j) {
            blk.ja[r0 + i][j]     =  Sda[i * 3 + j];
            blk.ja[r0 + i][3 + j] =  T1[i * 3 + j] - T2[i * 3 + j];
            blk.jb[r0 + i][j]     = -Sda[i * 3 + j];
            blk.jb[r0 + i][3 + j] =  Jwb[i * 3 + j];
        }
    }
}

inline void eval_one_mate(
    int32_t kind,
    int32_t ba,
    int32_t bb,
    const double* geom,    // 18 doubles
    const double* params,  // 3 doubles: scalar, sense, cos_angle
    const std::vector<BodyPose>& poses,
    bool need_jac,
    MateBlock& blk) {
    blk.body_a = ba;
    blk.body_b = bb;
    blk.n_rows = 0;

    const BodyPose& pa_pose = poses[static_cast<size_t>(ba)];
    const BodyPose& pb_pose = poses[static_cast<size_t>(bb)];

    const Vec3 pa_loc{geom[0], geom[1], geom[2]};
    const Vec3 da_loc{geom[3], geom[4], geom[5]};
    const Vec3 pb_loc{geom[6], geom[7], geom[8]};
    const Vec3 db_loc{geom[9], geom[10], geom[11]};

    const Vec3 ra = rot_vec(pa_pose.R, pa_loc);
    const Vec3 rb = rot_vec(pb_pose.R, pb_loc);
    const Vec3 pa = pa_pose.t + ra;
    const Vec3 pb = pb_pose.t + rb;
    const Vec3 da = rot_vec(pa_pose.R, da_loc);
    const Vec3 db = rot_vec(pb_pose.R, db_loc);
    const Vec3 dp = pb - pa;
    const Vec3 pb_minus_ta = pb - pa_pose.t;

    const double scalar = params[0];
    const double sense  = params[1];
    const double cos_ang = params[2];

    switch (kind) {
        case MATE_COINCIDENT: {
            add_sep_row(blk, dp, pb_minus_ta, rb, da, 0.0, need_jac);
            if (sense == 0.0) {
                add_dir_cross_rows(blk, da, db, need_jac);
            } else {
                add_dir_diff_rows(blk, da, db, sense, need_jac);
            }
            break;
        }
        case MATE_OFFSET: {
            add_sep_row(blk, dp, pb_minus_ta, rb, da, scalar, need_jac);
            break;
        }
        case MATE_ALIGNED: {
            if (sense == 0.0) {
                add_dir_cross_rows(blk, da, db, need_jac);
            } else {
                add_dir_diff_rows(blk, da, db, sense, need_jac);
            }
            break;
        }
        case MATE_CONCENTRIC: {
            add_dir_cross_rows(blk, da, db, need_jac);
            add_perp_offset_rows(blk, dp, ra, rb, da, need_jac);
            if (sense != 0.0) {
                add_dir_diff_rows(blk, da, db, sense, need_jac);
            }
            break;
        }
        case MATE_ANGLE: {
            if (sense != 0.0) {
                add_dir_diff_rows(blk, da, db, sense, need_jac);
            } else {
                add_dir_dot_row(blk, da, db, cos_ang, need_jac);
            }
            break;
        }
        case MATE_PARALLEL: {
            add_dir_cross_rows(blk, da, db, need_jac);
            break;
        }
        case MATE_PERPENDICULAR: {
            add_dir_dot_row(blk, da, db, 0.0, need_jac);
            break;
        }
        case MATE_TANGENT: {
            add_dir_dot_row(blk, da, db, 0.0, need_jac);
            add_sep_row(blk, dp, pb_minus_ta, rb, da, scalar, need_jac);
            break;
        }
        case MATE_FRAME: {
            const Vec3 ya_loc{geom[12], geom[13], geom[14]};
            const Vec3 yb_loc{geom[15], geom[16], geom[17]};
            const Vec3 ya = rot_vec(pa_pose.R, ya_loc);
            const Vec3 yb = rot_vec(pb_pose.R, yb_loc);
            const Vec3 za = cross3(da, ya);
            add_sep_row(blk, dp, pb_minus_ta, rb, da, 0.0, need_jac);
            add_sep_row(blk, dp, pb_minus_ta, rb, ya, 0.0, need_jac);
            add_sep_row(blk, dp, pb_minus_ta, rb, za, 0.0, need_jac);
            add_dir_diff_rows(blk, da, db, 1.0, need_jac);
            add_dir_diff_rows(blk, ya, yb, 1.0, need_jac);
            break;
        }
        default:
            break;
    }
}

#ifndef KENFORMA_USE_EIGEN
// Self-contained dense Cholesky LL^T solver for (H * x = b), H SPD (n x n row-major).
bool solve_dense_cholesky(int n, std::vector<double>& A, const std::vector<double>& b, std::vector<double>& x) {
    for (int i = 0; i < n; ++i) {
        for (int j = 0; j <= i; ++j) {
            double sum = A[static_cast<size_t>(i) * n + j];
            for (int k = 0; k < j; ++k) {
                sum -= A[static_cast<size_t>(i) * n + k] * A[static_cast<size_t>(j) * n + k];
            }
            if (i == j) {
                if (!(sum > 1.0e-18)) return false;
                A[static_cast<size_t>(i) * n + i] = std::sqrt(sum);
            } else {
                A[static_cast<size_t>(i) * n + j] = sum / A[static_cast<size_t>(j) * n + j];
            }
        }
    }
    x.assign(static_cast<size_t>(n), 0.0);
    for (int i = 0; i < n; ++i) {
        double sum = b[static_cast<size_t>(i)];
        for (int k = 0; k < i; ++k) {
            sum -= A[static_cast<size_t>(i) * n + k] * x[static_cast<size_t>(k)];
        }
        x[static_cast<size_t>(i)] = sum / A[static_cast<size_t>(i) * n + i];
    }
    for (int i = n - 1; i >= 0; --i) {
        double sum = x[static_cast<size_t>(i)];
        for (int k = i + 1; k < n; ++k) {
            sum -= A[static_cast<size_t>(k) * n + i] * x[static_cast<size_t>(k)];
        }
        x[static_cast<size_t>(i)] = sum / A[static_cast<size_t>(i) * n + i];
    }
    return true;
}
#endif

double evaluate_blocks(
    int32_t n_mates,
    const int32_t* mate_kind,
    const int32_t* mate_body_a,
    const int32_t* mate_body_b,
    const double* mate_geom,
    const double* mate_params,
    const std::vector<BodyPose>& poses,
    bool need_jac,
    std::vector<MateBlock>& blocks,
    int32_t& total_rows) {
    double sum_sq = 0.0;
    int32_t rows = 0;
#pragma omp parallel for schedule(static) reduction(+:sum_sq, rows) if(n_mates >= 64)
    for (int m = 0; m < n_mates; ++m) {
        MateBlock& blk = blocks[static_cast<size_t>(m)];
        eval_one_mate(
            mate_kind[m],
            mate_body_a[m],
            mate_body_b[m],
            mate_geom + static_cast<size_t>(m) * 18ULL,
            mate_params + static_cast<size_t>(m) * 3ULL,
            poses,
            need_jac,
            blk);
        double local_sq = 0.0;
        for (int r = 0; r < blk.n_rows; ++r) {
            local_sq += blk.r[r] * blk.r[r];
        }
        sum_sq += local_sq;
        rows += blk.n_rows;
    }
    total_rows = rows;
    return sum_sq;
}

bool solve_lm_step(
    int32_t n_free,
    const std::vector<MateBlock>& blocks,
    double lambda,
    std::vector<double>& step_out) {
    const int dof = static_cast<int>(n_free) * 6;
    step_out.assign(static_cast<size_t>(dof), 0.0);
    if (dof == 0) return true;

#ifdef KENFORMA_USE_EIGEN
    if (dof > 120) {
        // O(N) sparse normal equations via Eigen::SimplicialLDLT
        std::vector<Eigen::Triplet<double>> triplets;
        triplets.reserve(blocks.size() * 144ULL + static_cast<size_t>(dof));
        Eigen::VectorXd rhs = Eigen::VectorXd::Zero(dof);
        Eigen::VectorXd diag = Eigen::VectorXd::Zero(dof);

        for (const MateBlock& blk : blocks) {
            const bool fa = (blk.body_a >= 0 && blk.body_a < n_free);
            const bool fb = (blk.body_b >= 0 && blk.body_b < n_free);
            if (!fa && !fb) continue;
            const int oa = blk.body_a * 6;
            const int ob = blk.body_b * 6;
            double Haa[36] = {0.0};
            double Hbb[36] = {0.0};
            double Hab[36] = {0.0};

            for (int r = 0; r < blk.n_rows; ++r) {
                const double rv = blk.r[r];
                if (fa) {
                    for (int i = 0; i < 6; ++i) {
                        const double jai = blk.ja[r][i];
                        rhs[oa + i] -= jai * rv;
                        for (int j = 0; j < 6; ++j) {
                            Haa[i * 6 + j] += jai * blk.ja[r][j];
                        }
                    }
                }
                if (fb) {
                    for (int i = 0; i < 6; ++i) {
                        const double jbi = blk.jb[r][i];
                        rhs[ob + i] -= jbi * rv;
                        for (int j = 0; j < 6; ++j) {
                            Hbb[i * 6 + j] += jbi * blk.jb[r][j];
                        }
                    }
                }
                if (fa && fb) {
                    for (int i = 0; i < 6; ++i) {
                        const double jai = blk.ja[r][i];
                        for (int j = 0; j < 6; ++j) {
                            Hab[i * 6 + j] += jai * blk.jb[r][j];
                        }
                    }
                }
            }

            if (fa) {
                for (int i = 0; i < 6; ++i) {
                    diag[oa + i] += Haa[i * 6 + i];
                    for (int j = 0; j < 6; ++j) {
                        const double v = Haa[i * 6 + j];
                        if (v != 0.0) triplets.emplace_back(oa + i, oa + j, v);
                    }
                }
            }
            if (fb) {
                for (int i = 0; i < 6; ++i) {
                    diag[ob + i] += Hbb[i * 6 + i];
                    for (int j = 0; j < 6; ++j) {
                        const double v = Hbb[i * 6 + j];
                        if (v != 0.0) triplets.emplace_back(ob + i, ob + j, v);
                    }
                }
            }
            if (fa && fb) {
                for (int i = 0; i < 6; ++i) {
                    for (int j = 0; j < 6; ++j) {
                        const double v = Hab[i * 6 + j];
                        if (v != 0.0) {
                            triplets.emplace_back(oa + i, ob + j, v);
                            triplets.emplace_back(ob + j, oa + i, v);
                        }
                    }
                }
            }
        }
        for (int i = 0; i < dof; ++i) {
            const double d = lambda * (diag[i] > 1.0 ? diag[i] : 1.0);
            triplets.emplace_back(i, i, d);
        }
        Eigen::SparseMatrix<double> H(dof, dof);
        H.setFromTriplets(triplets.begin(), triplets.end());
        Eigen::SimplicialLDLT<Eigen::SparseMatrix<double>> solver;
        solver.compute(H);
        if (solver.info() != Eigen::Success) return false;
        Eigen::VectorXd sol = solver.solve(rhs);
        if (solver.info() != Eigen::Success || !sol.allFinite()) return false;
        for (int i = 0; i < dof; ++i) step_out[static_cast<size_t>(i)] = sol[i];
        return true;
    }

    // Small/medium dense Eigen::LDLT
    Eigen::MatrixXd H = Eigen::MatrixXd::Zero(dof, dof);
    Eigen::VectorXd rhs = Eigen::VectorXd::Zero(dof);
    for (const MateBlock& blk : blocks) {
        const bool fa = (blk.body_a >= 0 && blk.body_a < n_free);
        const bool fb = (blk.body_b >= 0 && blk.body_b < n_free);
        if (!fa && !fb) continue;
        const int oa = blk.body_a * 6;
        const int ob = blk.body_b * 6;
        for (int r = 0; r < blk.n_rows; ++r) {
            const double rv = blk.r[r];
            if (fa) {
                for (int i = 0; i < 6; ++i) {
                    const double jai = blk.ja[r][i];
                    rhs[oa + i] -= jai * rv;
                    for (int j = 0; j < 6; ++j) {
                        H(oa + i, oa + j) += jai * blk.ja[r][j];
                    }
                }
            }
            if (fb) {
                for (int i = 0; i < 6; ++i) {
                    const double jbi = blk.jb[r][i];
                    rhs[ob + i] -= jbi * rv;
                    for (int j = 0; j < 6; ++j) {
                        H(ob + i, ob + j) += jbi * blk.jb[r][j];
                    }
                }
            }
            if (fa && fb) {
                for (int i = 0; i < 6; ++i) {
                    const double jai = blk.ja[r][i];
                    for (int j = 0; j < 6; ++j) {
                        const double v = jai * blk.jb[r][j];
                        H(oa + i, ob + j) += v;
                        H(ob + j, oa + i) += v;
                    }
                }
            }
        }
    }
    for (int i = 0; i < dof; ++i) {
        const double di = H(i, i);
        H(i, i) += lambda * (di > 1.0 ? di : 1.0);
    }
    Eigen::VectorXd sol = H.ldlt().solve(rhs);
    if (!sol.allFinite()) return false;
    for (int i = 0; i < dof; ++i) step_out[static_cast<size_t>(i)] = sol[i];
    return true;
#else
    std::vector<double> H(static_cast<size_t>(dof) * dof, 0.0);
    std::vector<double> rhs(static_cast<size_t>(dof), 0.0);
    for (const MateBlock& blk : blocks) {
        const bool fa = (blk.body_a >= 0 && blk.body_a < n_free);
        const bool fb = (blk.body_b >= 0 && blk.body_b < n_free);
        if (!fa && !fb) continue;
        const int oa = blk.body_a * 6;
        const int ob = blk.body_b * 6;
        for (int r = 0; r < blk.n_rows; ++r) {
            const double rv = blk.r[r];
            if (fa) {
                for (int i = 0; i < 6; ++i) {
                    const double jai = blk.ja[r][i];
                    rhs[static_cast<size_t>(oa + i)] -= jai * rv;
                    for (int j = 0; j < 6; ++j) {
                        H[static_cast<size_t>(oa + i) * dof + (oa + j)] += jai * blk.ja[r][j];
                    }
                }
            }
            if (fb) {
                for (int i = 0; i < 6; ++i) {
                    const double jbi = blk.jb[r][i];
                    rhs[static_cast<size_t>(ob + i)] -= jbi * rv;
                    for (int j = 0; j < 6; ++j) {
                        H[static_cast<size_t>(ob + i) * dof + (ob + j)] += jbi * blk.jb[r][j];
                    }
                }
            }
            if (fa && fb) {
                for (int i = 0; i < 6; ++i) {
                    const double jai = blk.ja[r][i];
                    for (int j = 0; j < 6; ++j) {
                        const double v = jai * blk.jb[r][j];
                        H[static_cast<size_t>(oa + i) * dof + (ob + j)] += v;
                        H[static_cast<size_t>(ob + j) * dof + (oa + i)] += v;
                    }
                }
            }
        }
    }
    for (int i = 0; i < dof; ++i) {
        const size_t idx = static_cast<size_t>(i) * dof + i;
        H[idx] += lambda * (H[idx] > 1.0 ? H[idx] : 1.0);
    }
    return solve_dense_cholesky(dof, H, rhs, step_out);
#endif
}

}  // namespace

extern "C" {

KF_MATE_API int32_t kf_mate_kernel_info(
    int32_t* out_openmp,
    int32_t* out_eigen,
    int32_t* out_max_threads) {
    if (out_openmp) {
#ifdef _OPENMP
        *out_openmp = 1;
#else
        *out_openmp = 0;
#endif
    }
    if (out_eigen) {
#ifdef KENFORMA_USE_EIGEN
        *out_eigen = 1;
#else
        *out_eigen = 0;
#endif
    }
    if (out_max_threads) {
#ifdef _OPENMP
        *out_max_threads = omp_get_max_threads();
#else
        *out_max_threads = 1;
#endif
    }
    return 0;
}

KF_MATE_API int32_t kf_mate_solve_se3(
    int32_t n_bodies,
    int32_t n_free,
    double* body_T,
    int32_t n_mates,
    const int32_t* mate_kind,
    const int32_t* mate_body_a,
    const int32_t* mate_body_b,
    const double* mate_geom,
    const double* mate_params,
    int32_t max_iter,
    double tol,
    double damping_init,
    double* out_rms,
    int32_t* out_iters,
    int32_t* out_n_rows) {
    if (n_bodies <= 0 || n_free < 0 || n_free > n_bodies || !body_T || n_mates < 0) {
        return -1;
    }
    if (n_mates > 0 && (!mate_kind || !mate_body_a || !mate_body_b || !mate_geom || !mate_params)) {
        return -2;
    }
    if (max_iter <= 0) max_iter = 200;
    if (!(tol > 0.0)) tol = 1.0e-8;
    if (!(damping_init > 0.0)) damping_init = 1.0e-6;

    std::vector<BodyPose> poses(static_cast<size_t>(n_bodies));
    for (int b = 0; b < n_bodies; ++b) {
        const double* src = body_T + static_cast<size_t>(b) * 12ULL;
        BodyPose& p = poses[static_cast<size_t>(b)];
        p.R[0] = src[0]; p.R[1] = src[1]; p.R[2] = src[2];  p.t.x = src[3];
        p.R[3] = src[4]; p.R[4] = src[5]; p.R[5] = src[6];  p.t.y = src[7];
        p.R[6] = src[8]; p.R[7] = src[9]; p.R[8] = src[10]; p.t.z = src[11];
    }

    for (int m = 0; m < n_mates; ++m) {
        if (mate_body_a[m] < 0 || mate_body_a[m] >= n_bodies ||
            mate_body_b[m] < 0 || mate_body_b[m] >= n_bodies) {
            return -3;
        }
    }

    std::vector<MateBlock> blocks(static_cast<size_t>(n_mates));
    int32_t total_rows = 0;
    double cost = evaluate_blocks(
        n_mates, mate_kind, mate_body_a, mate_body_b, mate_geom, mate_params,
        poses, true, blocks, total_rows);

    if (out_n_rows) *out_n_rows = total_rows;
    if (total_rows == 0 || n_free == 0) {
        const double rms = (total_rows > 0) ? std::sqrt(cost / static_cast<double>(total_rows)) : 0.0;
        if (out_rms) *out_rms = rms;
        if (out_iters) *out_iters = 0;
        return (rms < tol) ? 1 : 0;
    }

    double rms = std::sqrt(cost / static_cast<double>(total_rows));
    int32_t iters = 0;
    double lambda = damping_init;
    std::vector<BodyPose> trial_poses = poses;
    std::vector<MateBlock> trial_blocks(static_cast<size_t>(n_mates));
    std::vector<double> step;

    for (int it = 0; it < max_iter; ++it) {
        if (rms < tol) {
            break;
        }
        bool accepted = false;
        double step_norm = 0.0;

        for (int inner = 0; inner < 10; ++inner) {
            if (!solve_lm_step(n_free, blocks, lambda, step)) {
                lambda = (lambda < 1.0e10) ? (lambda * 10.0) : 1.0e12;
                continue;
            }
            step_norm = 0.0;
            for (double v : step) step_norm += v * v;
            step_norm = std::sqrt(step_norm);

            // Apply SE(3) update to free bodies
            for (int b = 0; b < n_free; ++b) {
                const size_t o = static_cast<size_t>(b) * 6ULL;
                const Vec3 dt{step[o + 0], step[o + 1], step[o + 2]};
                const Vec3 dw{step[o + 3], step[o + 4], step[o + 5]};
                double dR[9];
                so3_exp(dw, dR);
                trial_poses[static_cast<size_t>(b)].t = poses[static_cast<size_t>(b)].t + dt;
                mat3_mul(dR, poses[static_cast<size_t>(b)].R, trial_poses[static_cast<size_t>(b)].R);
                if ((it & 7) == 7) {
                    orthonormalize_R(trial_poses[static_cast<size_t>(b)].R);
                }
            }

            int32_t trial_rows = 0;
            const double trial_cost = evaluate_blocks(
                n_mates, mate_kind, mate_body_a, mate_body_b, mate_geom, mate_params,
                trial_poses, false, trial_blocks, trial_rows);

            if (std::isfinite(trial_cost) && trial_cost < cost) {
                poses.swap(trial_poses);
                cost = trial_cost;
                rms = std::sqrt(cost / static_cast<double>(total_rows));
                lambda = (lambda * 0.3 > 1.0e-12) ? (lambda * 0.3) : 1.0e-12;
                accepted = true;
                break;
            }
            lambda = (lambda * 5.0 < 1.0e12) ? (lambda * 5.0) : 1.0e12;
            if (step_norm < 1.0e-14) {
                break;
            }
        }

        ++iters;
        if (!accepted) {
            break;
        }
        if (rms < tol) {
            break;
        }
        if (step_norm < 1.0e-14) {
            break;
        }
        // Re-evaluate Jacobian at new accepted pose
        int32_t rows_dummy = 0;
        cost = evaluate_blocks(
            n_mates, mate_kind, mate_body_a, mate_body_b, mate_geom, mate_params,
            poses, true, blocks, rows_dummy);
        rms = std::sqrt(cost / static_cast<double>(total_rows));
    }

    // Write final orthonormalized poses back to body_T
    for (int b = 0; b < n_free; ++b) {
        BodyPose& p = poses[static_cast<size_t>(b)];
        orthonormalize_R(p.R);
        double* dst = body_T + static_cast<size_t>(b) * 12ULL;
        dst[0] = p.R[0]; dst[1] = p.R[1]; dst[2]  = p.R[2]; dst[3]  = p.t.x;
        dst[4] = p.R[3]; dst[5] = p.R[4]; dst[6]  = p.R[5]; dst[7]  = p.t.y;
        dst[8] = p.R[6]; dst[9] = p.R[7]; dst[10] = p.R[8]; dst[11] = p.t.z;
    }

    if (out_rms) *out_rms = rms;
    if (out_iters) *out_iters = iters;
    return (rms < tol) ? 1 : 0;
}

}  // extern "C"
