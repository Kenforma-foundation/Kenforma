// kenforma/_native/src/sketch_lm_kernel.cpp
// C++20 + OpenMP + optional Eigen3 analytic 2D sketch Levenberg-Marquardt kernel.
// Compiles cleanly with:
//   Linux/macOS: g++ -std=c++20 -O3 -fopenmp -shared -fPIC sketch_lm_kernel.cpp -o libkenforma_solver_native.so
//   Windows:     cl /std:c++20 /O2 /openmp /LD sketch_lm_kernel.cpp /Fe:kenforma_solver_native.dll

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

#ifdef KENFORMA_USE_EIGEN
#include <Eigen/Cholesky>
#include <Eigen/Core>
#endif

#if defined(_WIN32)
#define KF_EXPORT extern "C" __declspec(dllexport)
#else
#define KF_EXPORT extern "C" __attribute__((visibility("default")))
#endif

namespace {

constexpr double kCollinearEps2 = 1e-24;  // (1e-12 m)^2
constexpr int32_t kIdxStride = 10;
constexpr int32_t kConstStride = 6;

enum OpCode : int32_t {
    OP_LINEAR = 0,
    OP_DIST2 = 1,
    OP_DIST2_DIFF = 2,
    OP_DIST2_MINUS_R2 = 3,
    OP_CROSS = 4,
    OP_DOT = 5,
    OP_SYM_MID_ON_LINE = 6,
    OP_COLLINEAR_DIR = 7,
    OP_COLLINEAR_DIST = 8,
    OP_CIRCLE_LINE_TAN = 9,
    OP_ARC_LINE_TAN_RANK = 10,
    OP_CIRCLE_CIRCLE_TAN = 11,
};

inline void add_j(
    double* out_j,
    int32_t row_i,
    int32_t n_free,
    const int32_t* all_to_free,
    int32_t ai,
    double val
) {
    if (ai >= 0) {
        const int32_t col = all_to_free[ai];
        if (col >= 0) {
            out_j[static_cast<size_t>(row_i) * static_cast<size_t>(n_free) + static_cast<size_t>(col)] += val;
        }
    }
}

void eval_rj_impl(
    int32_t n_rows,
    const int32_t* ops,
    const int32_t* idx,
    const double* c,
    int32_t n_all,
    const double* base_values,
    int32_t n_free,
    const int32_t* free_to_all,
    const int32_t* all_to_free,
    const double* x_free,
    double* v_buf,
    double* out_r,
    double* out_j
) {
    std::memcpy(v_buf, base_values, static_cast<size_t>(n_all) * sizeof(double));
    if (x_free != nullptr) {
        for (int32_t col = 0; col < n_free; ++col) {
            v_buf[free_to_all[col]] = x_free[col];
        }
    }
    const bool need_j = (out_j != nullptr && n_free > 0);
    if (need_j) {
        std::memset(out_j, 0, static_cast<size_t>(n_rows) * static_cast<size_t>(n_free) * sizeof(double));
    }

    const double* v = v_buf;
    const double nan_val = std::numeric_limits<double>::quiet_NaN();

    for (int32_t row_i = 0; row_i < n_rows; ++row_i) {
        const int32_t op = ops[row_i];
        const int32_t* ri = idx + static_cast<size_t>(row_i) * kIdxStride;
        const double* rc = c + static_cast<size_t>(row_i) * kConstStride;

        switch (op) {
            case OP_LINEAR: {
                double val = rc[0];
                const int32_t n_terms = ri[4];
                for (int32_t k = 0; k < n_terms; ++k) {
                    const int32_t ai = ri[k];
                    const double ck = rc[k + 1];
                    val += ck * v[ai];
                    if (need_j) add_j(out_j, row_i, n_free, all_to_free, ai, ck);
                }
                out_r[row_i] = val;
                break;
            }
            case OP_DIST2: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const double dx = v[bx] - v[ax];
                const double dy = v[by] - v[ay];
                out_r[row_i] = dx * dx + dy * dy - rc[0];
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, -2.0 * dx);
                    add_j(out_j, row_i, n_free, all_to_free, ay, -2.0 * dy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, 2.0 * dx);
                    add_j(out_j, row_i, n_free, all_to_free, by, 2.0 * dy);
                }
                break;
            }
            case OP_DIST2_DIFF: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const int32_t cx = ri[4], cy = ri[5], dx_i = ri[6], dy_i = ri[7];
                const double ux = v[bx] - v[ax], uy = v[by] - v[ay];
                const double wx = v[dx_i] - v[cx], wy = v[dy_i] - v[cy];
                out_r[row_i] = (ux * ux + uy * uy) - (wx * wx + wy * wy);
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, -2.0 * ux);
                    add_j(out_j, row_i, n_free, all_to_free, ay, -2.0 * uy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, 2.0 * ux);
                    add_j(out_j, row_i, n_free, all_to_free, by, 2.0 * uy);
                    add_j(out_j, row_i, n_free, all_to_free, cx, 2.0 * wx);
                    add_j(out_j, row_i, n_free, all_to_free, cy, 2.0 * wy);
                    add_j(out_j, row_i, n_free, all_to_free, dx_i, -2.0 * wx);
                    add_j(out_j, row_i, n_free, all_to_free, dy_i, -2.0 * wy);
                }
                break;
            }
            case OP_DIST2_MINUS_R2: {
                const int32_t px = ri[0], py = ri[1], cx = ri[2], cy = ri[3], rad_i = ri[4];
                const double sgn = rc[0];
                const double rv = (rad_i >= 0) ? v[rad_i] : rc[1];
                const double dx = v[px] - v[cx], dy = v[py] - v[cy];
                out_r[row_i] = sgn * (dx * dx + dy * dy - rv * rv);
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, px, 2.0 * sgn * dx);
                    add_j(out_j, row_i, n_free, all_to_free, py, 2.0 * sgn * dy);
                    add_j(out_j, row_i, n_free, all_to_free, cx, -2.0 * sgn * dx);
                    add_j(out_j, row_i, n_free, all_to_free, cy, -2.0 * sgn * dy);
                    if (rad_i >= 0) add_j(out_j, row_i, n_free, all_to_free, rad_i, -2.0 * sgn * rv);
                }
                break;
            }
            case OP_CROSS: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const int32_t cx = ri[4], cy = ri[5], dx_i = ri[6], dy_i = ri[7];
                const double ux = v[bx] - v[ax], uy = v[by] - v[ay];
                const double wx = v[dx_i] - v[cx], wy = v[dy_i] - v[cy];
                out_r[row_i] = ux * wy - uy * wx - rc[0];
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, -wy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, wy);
                    add_j(out_j, row_i, n_free, all_to_free, ay, wx);
                    add_j(out_j, row_i, n_free, all_to_free, by, -wx);
                    add_j(out_j, row_i, n_free, all_to_free, cx, uy);
                    add_j(out_j, row_i, n_free, all_to_free, dx_i, -uy);
                    add_j(out_j, row_i, n_free, all_to_free, cy, -ux);
                    add_j(out_j, row_i, n_free, all_to_free, dy_i, ux);
                }
                break;
            }
            case OP_DOT: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const int32_t cx = ri[4], cy = ri[5], dx_i = ri[6], dy_i = ri[7];
                const double ux = v[bx] - v[ax], uy = v[by] - v[ay];
                const double wx = v[dx_i] - v[cx], wy = v[dy_i] - v[cy];
                out_r[row_i] = ux * wx + uy * wy - rc[0];
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, -wx);
                    add_j(out_j, row_i, n_free, all_to_free, bx, wx);
                    add_j(out_j, row_i, n_free, all_to_free, ay, -wy);
                    add_j(out_j, row_i, n_free, all_to_free, by, wy);
                    add_j(out_j, row_i, n_free, all_to_free, cx, -ux);
                    add_j(out_j, row_i, n_free, all_to_free, dx_i, ux);
                    add_j(out_j, row_i, n_free, all_to_free, cy, -uy);
                    add_j(out_j, row_i, n_free, all_to_free, dy_i, uy);
                }
                break;
            }
            case OP_SYM_MID_ON_LINE: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const int32_t lx1 = ri[4], ly1 = ri[5], lx2 = ri[6], ly2 = ri[7];
                const double mx = 0.5 * (v[ax] + v[bx]) - v[lx1];
                const double my = 0.5 * (v[ay] + v[by]) - v[ly1];
                const double ldx = v[lx2] - v[lx1];
                const double ldy = v[ly2] - v[ly1];
                out_r[row_i] = mx * ldy - my * ldx;
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, 0.5 * ldy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, 0.5 * ldy);
                    add_j(out_j, row_i, n_free, all_to_free, ay, -0.5 * ldx);
                    add_j(out_j, row_i, n_free, all_to_free, by, -0.5 * ldx);
                    add_j(out_j, row_i, n_free, all_to_free, lx1, -ldy + my);
                    add_j(out_j, row_i, n_free, all_to_free, lx2, -my);
                    add_j(out_j, row_i, n_free, all_to_free, ly1, ldx - mx);
                    add_j(out_j, row_i, n_free, all_to_free, ly2, mx);
                }
                break;
            }
            case OP_COLLINEAR_DIR: {
                const int32_t a0x = ri[0], a0y = ri[1], a1x = ri[2], a1y = ri[3];
                const int32_t b0x = ri[4], b0y = ri[5], b1x = ri[6], b1y = ri[7];
                const double sgn = rc[0];
                const double ux = v[a1x] - v[a0x], uy = v[a1y] - v[a0y];
                const double wx = v[b1x] - v[b0x], wy = v[b1y] - v[b0y];
                const double Y = ux * wy - uy * wx;
                const double X = sgn * (ux * wx + uy * wy + kCollinearEps2);
                out_r[row_i] = std::atan2(Y, X);
                if (need_j) {
                    const double denom = X * X + Y * Y;
                    if (denom == 0.0) {
                        for (int32_t col = 0; col < n_free; ++col) {
                            out_j[static_cast<size_t>(row_i) * n_free + col] = nan_val;
                        }
                    } else {
                        const double dY = X / denom, dX = -Y / denom;
                        const double dux = dY * wy + dX * sgn * wx;
                        const double duy = -dY * wx + dX * sgn * wy;
                        const double dwx = -dY * uy + dX * sgn * ux;
                        const double dwy = dY * ux + dX * sgn * uy;
                        add_j(out_j, row_i, n_free, all_to_free, a1x, dux);
                        add_j(out_j, row_i, n_free, all_to_free, a0x, -dux);
                        add_j(out_j, row_i, n_free, all_to_free, a1y, duy);
                        add_j(out_j, row_i, n_free, all_to_free, a0y, -duy);
                        add_j(out_j, row_i, n_free, all_to_free, b1x, dwx);
                        add_j(out_j, row_i, n_free, all_to_free, b0x, -dwx);
                        add_j(out_j, row_i, n_free, all_to_free, b1y, dwy);
                        add_j(out_j, row_i, n_free, all_to_free, b0y, -dwy);
                    }
                }
                break;
            }
            case OP_COLLINEAR_DIST: {
                const int32_t a0x = ri[0], a0y = ri[1], a1x = ri[2], a1y = ri[3];
                const int32_t b0x = ri[4], b0y = ri[5];
                const double ux = v[a1x] - v[a0x], uy = v[a1y] - v[a0y];
                const double wx = v[b0x] - v[a0x], wy = v[b0y] - v[a0y];
                const double n2 = ux * ux + uy * uy + kCollinearEps2;
                const double n = std::sqrt(n2);
                const double num = ux * wy - uy * wx;
                out_r[row_i] = num / n;
                if (need_j) {
                    const double inv_n = 1.0 / n;
                    const double inv_n3 = inv_n / n2;
                    const double dux = wy * inv_n - num * ux * inv_n3;
                    const double duy = -wx * inv_n - num * uy * inv_n3;
                    const double dwx = -uy * inv_n;
                    const double dwy = ux * inv_n;
                    add_j(out_j, row_i, n_free, all_to_free, a1x, dux);
                    add_j(out_j, row_i, n_free, all_to_free, a0x, -dux - dwx);
                    add_j(out_j, row_i, n_free, all_to_free, b0x, dwx);
                    add_j(out_j, row_i, n_free, all_to_free, a1y, duy);
                    add_j(out_j, row_i, n_free, all_to_free, a0y, -duy - dwy);
                    add_j(out_j, row_i, n_free, all_to_free, b0y, dwy);
                }
                break;
            }
            case OP_CIRCLE_LINE_TAN: {
                const int32_t cx = ri[0], cy = ri[1], ax = ri[2], ay = ri[3];
                const int32_t bx = ri[4], by = ri[5], rad_i = ri[6], sx = ri[7], sy = ri[8];
                const double dx = v[bx] - v[ax], dy = v[by] - v[ay];
                const double L2 = dx * dx + dy * dy;
                if (L2 == 0.0) {
                    out_r[row_i] = nan_val;
                    if (need_j) {
                        for (int32_t col = 0; col < n_free; ++col) {
                            out_j[static_cast<size_t>(row_i) * n_free + col] = nan_val;
                        }
                    }
                    break;
                }
                const double cross = (v[cx] - v[ax]) * dy - (v[cy] - v[ay]) * dx;
                double r2 = 0.0, rv = 0.0, dsx = 0.0, dsy = 0.0;
                if (sx >= 0) {
                    dsx = v[sx] - v[cx];
                    dsy = v[sy] - v[cy];
                    r2 = dsx * dsx + dsy * dsy;
                } else {
                    rv = (rad_i >= 0) ? v[rad_i] : rc[0];
                    r2 = rv * rv;
                }
                out_r[row_i] = (cross * cross) / L2 - r2;
                if (need_j) {
                    const double k = 2.0 * cross / L2;
                    const double m_c = -2.0 * cross * cross / (L2 * L2);
                    const double ddx = k * (-(v[cy] - v[ay])) + m_c * dx;
                    const double ddy = k * (v[cx] - v[ax]) + m_c * dy;
                    add_j(out_j, row_i, n_free, all_to_free, cx, k * dy);
                    add_j(out_j, row_i, n_free, all_to_free, cy, -k * dx);
                    add_j(out_j, row_i, n_free, all_to_free, ax, -k * dy - ddx);
                    add_j(out_j, row_i, n_free, all_to_free, ay, k * dx - ddy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, ddx);
                    add_j(out_j, row_i, n_free, all_to_free, by, ddy);
                    if (sx >= 0) {
                        add_j(out_j, row_i, n_free, all_to_free, sx, -2.0 * dsx);
                        add_j(out_j, row_i, n_free, all_to_free, sy, -2.0 * dsy);
                        add_j(out_j, row_i, n_free, all_to_free, cx, 2.0 * dsx);
                        add_j(out_j, row_i, n_free, all_to_free, cy, 2.0 * dsy);
                    } else if (rad_i >= 0) {
                        add_j(out_j, row_i, n_free, all_to_free, rad_i, -2.0 * rv);
                    }
                }
                break;
            }
            case OP_ARC_LINE_TAN_RANK: {
                const int32_t cx = ri[0], cy = ri[1], px = ri[2], py = ri[3];
                const int32_t ax = ri[4], ay = ri[5], bx = ri[6], by = ri[7];
                const double dx = v[bx] - v[ax], dy = v[by] - v[ay];
                const double L2 = dx * dx + dy * dy;
                if (L2 == 0.0) {
                    out_r[row_i] = nan_val;
                    if (need_j) {
                        for (int32_t col = 0; col < n_free; ++col) {
                            out_j[static_cast<size_t>(row_i) * n_free + col] = nan_val;
                        }
                    }
                    break;
                }
                const double L = std::sqrt(L2);
                const double ux = v[cx] - v[px], uy = v[cy] - v[py];
                const double dot = ux * dx + uy * dy;
                out_r[row_i] = dot / L;
                if (need_j) {
                    const double inv_L = 1.0 / L;
                    const double inv_L3 = inv_L / L2;
                    const double dux = dx * inv_L, duy = dy * inv_L;
                    const double ddx = ux * inv_L - dot * dx * inv_L3;
                    const double ddy = uy * inv_L - dot * dy * inv_L3;
                    add_j(out_j, row_i, n_free, all_to_free, cx, dux);
                    add_j(out_j, row_i, n_free, all_to_free, px, -dux);
                    add_j(out_j, row_i, n_free, all_to_free, cy, duy);
                    add_j(out_j, row_i, n_free, all_to_free, py, -duy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, ddx);
                    add_j(out_j, row_i, n_free, all_to_free, ax, -ddx);
                    add_j(out_j, row_i, n_free, all_to_free, by, ddy);
                    add_j(out_j, row_i, n_free, all_to_free, ay, -ddy);
                }
                break;
            }
            case OP_CIRCLE_CIRCLE_TAN: {
                const int32_t ax = ri[0], ay = ri[1], bx = ri[2], by = ri[3];
                const int32_t r1i = ri[4], s1x = ri[5], s1y = ri[6];
                const int32_t r2i = ri[7], s2x = ri[8], s2y = ri[9];
                const double dx = v[ax] - v[bx], dy = v[ay] - v[by];
                double r1 = 0.0, d1x = 0.0, d1y = 0.0;
                if (s1x >= 0) {
                    d1x = v[s1x] - v[ax];
                    d1y = v[s1y] - v[ay];
                    r1 = std::hypot(d1x, d1y);
                } else {
                    r1 = (r1i >= 0) ? v[r1i] : rc[0];
                }
                double r2 = 0.0, d2x = 0.0, d2y = 0.0;
                if (s2x >= 0) {
                    d2x = v[s2x] - v[bx];
                    d2y = v[s2y] - v[by];
                    r2 = std::hypot(d2x, d2y);
                } else {
                    r2 = (r2i >= 0) ? v[r2i] : rc[1];
                }
                const double rsum = r1 + r2;
                out_r[row_i] = dx * dx + dy * dy - rsum * rsum;
                if (need_j) {
                    add_j(out_j, row_i, n_free, all_to_free, ax, 2.0 * dx);
                    add_j(out_j, row_i, n_free, all_to_free, ay, 2.0 * dy);
                    add_j(out_j, row_i, n_free, all_to_free, bx, -2.0 * dx);
                    add_j(out_j, row_i, n_free, all_to_free, by, -2.0 * dy);
                    if (s1x >= 0) {
                        if (r1 > 0.0) {
                            const double f1 = -2.0 * rsum / r1;
                            add_j(out_j, row_i, n_free, all_to_free, s1x, f1 * d1x);
                            add_j(out_j, row_i, n_free, all_to_free, ax, -f1 * d1x);
                            add_j(out_j, row_i, n_free, all_to_free, s1y, f1 * d1y);
                            add_j(out_j, row_i, n_free, all_to_free, ay, -f1 * d1y);
                        }
                    } else if (r1i >= 0) {
                        add_j(out_j, row_i, n_free, all_to_free, r1i, -2.0 * rsum);
                    }
                    if (s2x >= 0) {
                        if (r2 > 0.0) {
                            const double f2 = -2.0 * rsum / r2;
                            add_j(out_j, row_i, n_free, all_to_free, s2x, f2 * d2x);
                            add_j(out_j, row_i, n_free, all_to_free, bx, -f2 * d2x);
                            add_j(out_j, row_i, n_free, all_to_free, s2y, f2 * d2y);
                            add_j(out_j, row_i, n_free, all_to_free, by, -f2 * d2y);
                        }
                    } else if (r2i >= 0) {
                        add_j(out_j, row_i, n_free, all_to_free, r2i, -2.0 * rsum);
                    }
                }
                break;
            }
            default:
                out_r[row_i] = nan_val;
                break;
        }
    }
}

bool solve_spd_system(
    int32_t n,
    const std::vector<double>& A,
    const std::vector<double>& b,
    std::vector<double>& x
) {
#ifdef KENFORMA_USE_EIGEN
    Eigen::Map<const Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor>> mat(A.data(), n, n);
    Eigen::Map<const Eigen::VectorXd> rhs(b.data(), n);
    Eigen::LDLT<Eigen::MatrixXd> ldlt(mat);
    if (ldlt.info() != Eigen::Success) return false;
    Eigen::VectorXd sol = ldlt.solve(rhs);
    if (!sol.allFinite()) return false;
    for (int32_t i = 0; i < n; ++i) x[static_cast<size_t>(i)] = sol[i];
    return true;
#else
    // Built-in dense Cholesky (L L^T = A) for symmetric positive-definite normal equations.
    std::vector<double> L(static_cast<size_t>(n) * static_cast<size_t>(n), 0.0);
    for (int32_t i = 0; i < n; ++i) {
        for (int32_t j = 0; j <= i; ++j) {
            double sum = A[static_cast<size_t>(i) * n + j];
            for (int32_t k = 0; k < j; ++k) {
                sum -= L[static_cast<size_t>(i) * n + k] * L[static_cast<size_t>(j) * n + k];
            }
            if (i == j) {
                if (sum <= 1e-30 || !std::isfinite(sum)) return false;
                L[static_cast<size_t>(i) * n + j] = std::sqrt(sum);
            } else {
                L[static_cast<size_t>(i) * n + j] = sum / L[static_cast<size_t>(j) * n + j];
            }
        }
    }
    std::vector<double> y(static_cast<size_t>(n), 0.0);
    for (int32_t i = 0; i < n; ++i) {
        double sum = b[static_cast<size_t>(i)];
        for (int32_t k = 0; k < i; ++k) sum -= L[static_cast<size_t>(i) * n + k] * y[static_cast<size_t>(k)];
        y[static_cast<size_t>(i)] = sum / L[static_cast<size_t>(i) * n + i];
    }
    for (int32_t i = n - 1; i >= 0; --i) {
        double sum = y[static_cast<size_t>(i)];
        for (int32_t k = i + 1; k < n; ++k) sum -= L[static_cast<size_t>(k) * n + i] * x[static_cast<size_t>(k)];
        const double val = sum / L[static_cast<size_t>(i) * n + i];
        if (!std::isfinite(val)) return false;
        x[static_cast<size_t>(i)] = val;
    }
    return true;
#endif
}

int32_t solve_lm_impl(
    int32_t n_rows,
    const int32_t* ops,
    const int32_t* idx,
    const double* c,
    int32_t n_all,
    const double* base_values,
    int32_t n_free,
    const int32_t* free_to_all,
    const int32_t* all_to_free,
    const double* x_init,
    int32_t max_iter,
    double tol,
    double damping_init,
    double* out_x,
    double* out_rms,
    int32_t* out_iters
) {
    if (n_rows < 0 || n_all < 0 || n_free < 0) return -1;
    std::vector<double> x(static_cast<size_t>(n_free));
    if (n_free > 0) {
        std::memcpy(x.data(), x_init, static_cast<size_t>(n_free) * sizeof(double));
    }
    std::vector<double> v_buf(static_cast<size_t>(n_all));
    std::vector<double> r(static_cast<size_t>(n_rows));
    std::vector<double> r_trial(static_cast<size_t>(n_rows));
    std::vector<double> J(static_cast<size_t>(n_rows) * static_cast<size_t>(n_free));
    std::vector<double> A(static_cast<size_t>(n_free) * static_cast<size_t>(n_free));
    std::vector<double> A_damped(static_cast<size_t>(n_free) * static_cast<size_t>(n_free));
    std::vector<double> g(static_cast<size_t>(n_free));
    std::vector<double> dx(static_cast<size_t>(n_free));
    std::vector<double> x_trial(static_cast<size_t>(n_free));

    eval_rj_impl(n_rows, ops, idx, c, n_all, base_values, n_free, free_to_all, all_to_free,
                 x.data(), v_buf.data(), r.data(), J.data());

    auto compute_cost = [](const std::vector<double>& rv) -> double {
        double s = 0.0;
        for (double val : rv) s += val * val;
        return s;
    };

    double cost = compute_cost(r);
    double rms = (n_rows > 0) ? std::sqrt(cost / static_cast<double>(n_rows)) : 0.0;
    int32_t iters = 0;
    double lam = (damping_init > 0.0) ? damping_init : 1e-6;

    if (n_free > 0 && n_rows > 0 && std::isfinite(rms)) {
        for (; iters < max_iter && rms > tol; ++iters) {
            // Normal equations: A = J^T J, g = -J^T r
            std::fill(A.begin(), A.end(), 0.0);
            std::fill(g.begin(), g.end(), 0.0);
            for (int32_t row_i = 0; row_i < n_rows; ++row_i) {
                const double* jrow = J.data() + static_cast<size_t>(row_i) * n_free;
                const double rval = r[static_cast<size_t>(row_i)];
                for (int32_t i = 0; i < n_free; ++i) {
                    const double ji = jrow[i];
                    if (ji == 0.0) continue;
                    g[static_cast<size_t>(i)] -= ji * rval;
                    for (int32_t j = i; j < n_free; ++j) {
                        A[static_cast<size_t>(i) * n_free + j] += ji * jrow[j];
                    }
                }
            }
            for (int32_t i = 0; i < n_free; ++i) {
                for (int32_t j = 0; j < i; ++j) {
                    A[static_cast<size_t>(i) * n_free + j] = A[static_cast<size_t>(j) * n_free + i];
                }
            }

            bool accepted = false;
            for (int32_t sub = 0; sub < 12; ++sub) {
                A_damped = A;
                for (int32_t i = 0; i < n_free; ++i) {
                    const double d = std::max(A[static_cast<size_t>(i) * n_free + i], 1e-8);
                    A_damped[static_cast<size_t>(i) * n_free + i] += lam * d;
                }
                if (solve_spd_system(n_free, A_damped, g, dx)) {
                    double dx_norm2 = 0.0, x_norm2 = 0.0;
                    for (int32_t i = 0; i < n_free; ++i) {
                        x_trial[static_cast<size_t>(i)] = x[static_cast<size_t>(i)] + dx[static_cast<size_t>(i)];
                        dx_norm2 += dx[static_cast<size_t>(i)] * dx[static_cast<size_t>(i)];
                        x_norm2 += x[static_cast<size_t>(i)] * x[static_cast<size_t>(i)];
                    }
                    eval_rj_impl(n_rows, ops, idx, c, n_all, base_values, n_free, free_to_all, all_to_free,
                                 x_trial.data(), v_buf.data(), r_trial.data(), nullptr);
                    const double trial_cost = compute_cost(r_trial);
                    if (std::isfinite(trial_cost) && trial_cost < cost) {
                        x.swap(x_trial);
                        cost = trial_cost;
                        rms = std::sqrt(cost / static_cast<double>(n_rows));
                        lam = std::max(lam * 0.3, 1e-12);
                        accepted = true;
                        eval_rj_impl(n_rows, ops, idx, c, n_all, base_values, n_free, free_to_all, all_to_free,
                                     x.data(), v_buf.data(), r.data(), J.data());
                        if (std::sqrt(dx_norm2) <= 1e-14 * (1.0 + std::sqrt(x_norm2))) {
                            ++iters;
                            goto done;
                        }
                        break;
                    }
                }
                lam = std::min(lam * 4.0, 1e12);
            }
            if (!accepted) break;
        }
    }

done:
    if (n_free > 0) {
        std::memcpy(out_x, x.data(), static_cast<size_t>(n_free) * sizeof(double));
    }
    if (out_rms != nullptr) *out_rms = rms;
    if (out_iters != nullptr) *out_iters = iters;
    return (std::isfinite(rms) && rms <= tol) ? 1 : 0;
}

}  // namespace

KF_EXPORT int32_t kf_sketch_kernel_info(
    int32_t* out_openmp,
    int32_t* out_eigen,
    int32_t* out_max_threads
) {
#ifdef _OPENMP
    if (out_openmp) *out_openmp = 1;
    if (out_max_threads) *out_max_threads = omp_get_max_threads();
#else
    if (out_openmp) *out_openmp = 0;
    if (out_max_threads) *out_max_threads = 1;
#endif
#ifdef KENFORMA_USE_EIGEN
    if (out_eigen) *out_eigen = 1;
#else
    if (out_eigen) *out_eigen = 0;
#endif
    return 1;
}

KF_EXPORT int32_t kf_sketch_eval_rj(
    int32_t n_rows,
    const int32_t* ops,
    const int32_t* idx,
    const double* c,
    int32_t n_all,
    const double* base_values,
    int32_t n_free,
    const int32_t* free_to_all,
    const int32_t* all_to_free,
    const double* x_free,
    double* out_r,
    double* out_j
) {
    if (n_rows < 0 || n_all < 0 || n_free < 0) return -1;
    std::vector<double> v_buf(static_cast<size_t>(n_all));
    eval_rj_impl(n_rows, ops, idx, c, n_all, base_values, n_free, free_to_all, all_to_free,
                 x_free, v_buf.data(), out_r, out_j);
    return 0;
}

KF_EXPORT int32_t kf_sketch_solve_lm(
    int32_t n_rows,
    const int32_t* ops,
    const int32_t* idx,
    const double* c,
    int32_t n_all,
    const double* base_values,
    int32_t n_free,
    const int32_t* free_to_all,
    const int32_t* all_to_free,
    const double* x_init,
    int32_t max_iter,
    double tol,
    double damping_init,
    double* out_x,
    double* out_rms,
    int32_t* out_iters
) {
    return solve_lm_impl(
        n_rows, ops, idx, c, n_all, base_values, n_free, free_to_all, all_to_free,
        x_init, max_iter, tol, damping_init, out_x, out_rms, out_iters
    );
}

KF_EXPORT int32_t kf_sketch_batch_solve_lm(
    int32_t n_batch,
    int32_t n_rows,
    const int32_t* ops,
    const int32_t* idx,
    int32_t c_per_batch,
    const double* c_batch,
    int32_t n_all,
    const double* base_values,
    int32_t n_free,
    const int32_t* free_to_all,
    const int32_t* all_to_free,
    const double* x_init_batch,
    int32_t max_iter,
    double tol,
    double damping_init,
    double* out_x_batch,
    double* out_rms_batch,
    int32_t* out_iters_batch,
    int32_t* out_converged_batch
) {
    if (n_batch < 0 || n_rows < 0 || n_all < 0 || n_free < 0) return -1;
    const size_t c_stride = static_cast<size_t>(n_rows) * kConstStride;

#ifdef _OPENMP
#pragma omp parallel for schedule(static)
#endif
    for (int32_t b = 0; b < n_batch; ++b) {
        const double* cb = c_per_batch ? (c_batch + static_cast<size_t>(b) * c_stride) : c_batch;
        const double* xb_in = x_init_batch + static_cast<size_t>(b) * static_cast<size_t>(n_free);
        double* xb_out = out_x_batch + static_cast<size_t>(b) * static_cast<size_t>(n_free);
        double rms_b = 0.0;
        int32_t iters_b = 0;
        const int32_t conv_b = solve_lm_impl(
            n_rows, ops, idx, cb, n_all, base_values, n_free, free_to_all, all_to_free,
            xb_in, max_iter, tol, damping_init, xb_out, &rms_b, &iters_b
        );
        if (out_rms_batch) out_rms_batch[b] = rms_b;
        if (out_iters_batch) out_iters_batch[b] = iters_b;
        if (out_converged_batch) out_converged_batch[b] = conv_b;
    }
    return 0;
}
