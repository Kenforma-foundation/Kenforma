// Flat cache-friendly binned-SAH Triangle-BVH raycast & vertex snap engine.
//
// Compiles cleanly on Linux (GCC/Clang) and Windows (MSVC /std:c++20 /O2 /openmp /DNOMINMAX).
// All OpenMP parallel loops use signed 32-bit `int` indices for MSVC OpenMP 2.0 compliance.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

#if defined(_WIN32)
#define KF_RAY_API __declspec(dllexport)
#else
#define KF_RAY_API __attribute__((visibility("default")))
#endif

namespace {

constexpr int kSahBins = 12;
constexpr uint32_t kLeafMaxTris = 4;
constexpr double kTriEps = 1.0e-12;

struct Vec3d {
    double x = 0.0;
    double y = 0.0;
    double z = 0.0;
};

inline Vec3d operator+(const Vec3d& a, const Vec3d& b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline Vec3d operator-(const Vec3d& a, const Vec3d& b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline Vec3d operator*(double s, const Vec3d& a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot3(const Vec3d& a, const Vec3d& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3d cross3(const Vec3d& a, const Vec3d& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

struct AABB {
    float bmin[3];
    float bmax[3];

    void reset() {
        const float inf = std::numeric_limits<float>::infinity();
        bmin[0] = bmin[1] = bmin[2] = inf;
        bmax[0] = bmax[1] = bmax[2] = -inf;
    }

    void grow(float x, float y, float z) {
        if (x < bmin[0]) bmin[0] = x;
        if (y < bmin[1]) bmin[1] = y;
        if (z < bmin[2]) bmin[2] = z;
        if (x > bmax[0]) bmax[0] = x;
        if (y > bmax[1]) bmax[1] = y;
        if (z > bmax[2]) bmax[2] = z;
    }

    void grow(const AABB& o) {
        for (int k = 0; k < 3; ++k) {
            if (o.bmin[k] < bmin[k]) bmin[k] = o.bmin[k];
            if (o.bmax[k] > bmax[k]) bmax[k] = o.bmax[k];
        }
    }

    float half_area() const {
        const float dx = bmax[0] - bmin[0];
        const float dy = bmax[1] - bmin[1];
        const float dz = bmax[2] - bmin[2];
        if (dx < 0.0f || dy < 0.0f || dz < 0.0f) return 0.0f;
        return dx * dy + dy * dz + dz * dx;
    }
};

struct alignas(32) BVHNode {
    float bmin[3];
    uint32_t left_first;
    float bmax[3];
    uint32_t tri_count;
};

struct TriBVH {
    std::vector<double> verts;     // V * 3
    std::vector<int32_t> indices;  // T * 3
    std::vector<uint32_t> tri_order;
    std::vector<BVHNode> nodes;
    int32_t n_verts = 0;
    int32_t n_tris = 0;
};

struct BuildTemp {
    std::vector<AABB> tri_bounds;
    std::vector<float> tri_centroids;  // T * 3
};

void update_node_bounds(TriBVH& bvh, const BuildTemp& tmp, uint32_t node_idx) {
    BVHNode& node = bvh.nodes[node_idx];
    AABB box;
    box.reset();
    for (uint32_t i = 0; i < node.tri_count; ++i) {
        const uint32_t ti = bvh.tri_order[node.left_first + i];
        box.grow(tmp.tri_bounds[ti]);
    }
    for (int k = 0; k < 3; ++k) {
        node.bmin[k] = box.bmin[k];
        node.bmax[k] = box.bmax[k];
    }
}

void subdivide_node(TriBVH& bvh, const BuildTemp& tmp, uint32_t node_idx, int depth) {
    const uint32_t first = bvh.nodes[node_idx].left_first;
    const uint32_t count = bvh.nodes[node_idx].tri_count;
    if (count <= kLeafMaxTris || depth >= 60) {
        return;
    }

    AABB cbox;
    cbox.reset();
    for (uint32_t i = 0; i < count; ++i) {
        const uint32_t ti = bvh.tri_order[first + i];
        const float* c = &tmp.tri_centroids[static_cast<size_t>(ti) * 3ULL];
        cbox.grow(c[0], c[1], c[2]);
    }

    int best_axis = -1;
    float best_split = 0.0f;
    float best_cost = std::numeric_limits<float>::infinity();

    struct Bin {
        AABB bounds;
        uint32_t count = 0;
    };

    for (int axis = 0; axis < 3; ++axis) {
        const float lo = cbox.bmin[axis];
        const float hi = cbox.bmax[axis];
        const float extent = hi - lo;
        if (extent <= 1.0e-12f) continue;

        Bin bins[kSahBins];
        for (int b = 0; b < kSahBins; ++b) {
            bins[b].bounds.reset();
            bins[b].count = 0;
        }

        const float scale = static_cast<float>(kSahBins) / extent;
        for (uint32_t i = 0; i < count; ++i) {
            const uint32_t ti = bvh.tri_order[first + i];
            const float c = tmp.tri_centroids[static_cast<size_t>(ti) * 3ULL + axis];
            int b = static_cast<int>((c - lo) * scale);
            if (b < 0) b = 0;
            if (b >= kSahBins) b = kSahBins - 1;
            bins[b].count++;
            bins[b].bounds.grow(tmp.tri_bounds[ti]);
        }

        float left_area[kSahBins - 1];
        uint32_t left_count[kSahBins - 1];
        AABB acc;
        acc.reset();
        uint32_t acc_count = 0;
        for (int b = 0; b < kSahBins - 1; ++b) {
            acc.grow(bins[b].bounds);
            acc_count += bins[b].count;
            left_area[b] = acc.half_area();
            left_count[b] = acc_count;
        }

        acc.reset();
        acc_count = 0;
        for (int b = kSahBins - 1; b >= 1; --b) {
            acc.grow(bins[b].bounds);
            acc_count += bins[b].count;
            const uint32_t lc = left_count[b - 1];
            if (lc == 0 || acc_count == 0) continue;
            const float cost = left_area[b - 1] * static_cast<float>(lc) +
                               acc.half_area() * static_cast<float>(acc_count);
            if (cost < best_cost) {
                best_cost = cost;
                best_axis = axis;
                best_split = lo + extent * (static_cast<float>(b) / static_cast<float>(kSahBins));
            }
        }
    }

    uint32_t mid = first;
    if (best_axis >= 0) {
        uint32_t i = first;
        uint32_t j = first + count - 1;
        while (i <= j) {
            const uint32_t ti = bvh.tri_order[i];
            if (tmp.tri_centroids[static_cast<size_t>(ti) * 3ULL + best_axis] < best_split) {
                ++i;
            } else {
                std::swap(bvh.tri_order[i], bvh.tri_order[j]);
                if (j == 0) break;
                --j;
            }
        }
        mid = i;
    }

    if (mid == first || mid == first + count) {
        // Fallback median split when centroids coincide or partition is degenerate.
        mid = first + count / 2;
        if (mid == first || mid == first + count) return;
    }

    const uint32_t left_idx = static_cast<uint32_t>(bvh.nodes.size());
    bvh.nodes.emplace_back();
    bvh.nodes.emplace_back();

    bvh.nodes[left_idx].left_first = first;
    bvh.nodes[left_idx].tri_count = mid - first;
    bvh.nodes[left_idx + 1].left_first = mid;
    bvh.nodes[left_idx + 1].tri_count = (first + count) - mid;

    bvh.nodes[node_idx].left_first = left_idx;
    bvh.nodes[node_idx].tri_count = 0;

    update_node_bounds(bvh, tmp, left_idx);
    update_node_bounds(bvh, tmp, left_idx + 1);

    subdivide_node(bvh, tmp, left_idx, depth + 1);
    subdivide_node(bvh, tmp, left_idx + 1, depth + 1);
}

inline double ray_aabb_enter(
    const Vec3d& orig,
    const Vec3d& inv_dir,
    const float bmin[3],
    const float bmax[3],
    double t_min,
    double t_best) {
    const double tx1 = (static_cast<double>(bmin[0]) - orig.x) * inv_dir.x;
    const double tx2 = (static_cast<double>(bmax[0]) - orig.x) * inv_dir.x;
    double tmin = tx1 < tx2 ? tx1 : tx2;
    double tmax = tx1 > tx2 ? tx1 : tx2;

    const double ty1 = (static_cast<double>(bmin[1]) - orig.y) * inv_dir.y;
    const double ty2 = (static_cast<double>(bmax[1]) - orig.y) * inv_dir.y;
    const double tymin = ty1 < ty2 ? ty1 : ty2;
    const double tymax = ty1 > ty2 ? ty1 : ty2;
    if (tymin > tmin) tmin = tymin;
    if (tymax < tmax) tmax = tymax;

    const double tz1 = (static_cast<double>(bmin[2]) - orig.z) * inv_dir.z;
    const double tz2 = (static_cast<double>(bmax[2]) - orig.z) * inv_dir.z;
    const double tzmin = tz1 < tz2 ? tz1 : tz2;
    const double tzmax = tz1 > tz2 ? tz1 : tz2;
    if (tzmin > tmin) tmin = tzmin;
    if (tzmax < tmax) tmax = tzmax;

    const double lo = tmin > t_min ? tmin : t_min;
    const double hi = tmax < t_best ? tmax : t_best;
    if (hi >= lo && lo < t_best) {
        return lo;
    }
    return std::numeric_limits<double>::infinity();
}

struct RayHit {
    int32_t hit = 0;
    double t = std::numeric_limits<double>::infinity();
    int32_t tri_idx = -1;
    double u = 0.0;
    double v = 0.0;
    Vec3d point{0.0, 0.0, 0.0};
    Vec3d normal{0.0, 0.0, 1.0};
    int32_t nearest_vert = -1;
    double nearest_vert_dist = std::numeric_limits<double>::infinity();
};

inline Vec3d safe_inv_dir(const Vec3d& d) {
    const double inf = std::numeric_limits<double>::infinity();
    return {
        std::abs(d.x) > 1.0e-15 ? (1.0 / d.x) : (d.x >= 0.0 ? inf : -inf),
        std::abs(d.y) > 1.0e-15 ? (1.0 / d.y) : (d.y >= 0.0 ? inf : -inf),
        std::abs(d.z) > 1.0e-15 ? (1.0 / d.z) : (d.z >= 0.0 ? inf : -inf),
    };
}

void raycast_single(
    const TriBVH& bvh,
    const Vec3d& orig,
    const Vec3d& dir,
    double t_min,
    double t_max,
    RayHit& out) {
    out = RayHit{};
    if (bvh.nodes.empty() || bvh.n_tris <= 0) return;

    const Vec3d inv_d = safe_inv_dir(dir);
    double best_t = t_max;

    const double root_t = ray_aabb_enter(orig, inv_d, bvh.nodes[0].bmin, bvh.nodes[0].bmax, t_min, best_t);
    if (!std::isfinite(root_t)) return;

    uint32_t stack[64];
    int sp = 0;
    stack[sp++] = 0;

    int32_t best_tri = -1;
    double best_u = 0.0;
    double best_v = 0.0;

    while (sp > 0) {
        const uint32_t idx = stack[--sp];
        const BVHNode& node = bvh.nodes[idx];

        if (node.tri_count > 0) {
            for (uint32_t k = 0; k < node.tri_count; ++k) {
                const uint32_t ti = bvh.tri_order[node.left_first + k];
                const int32_t i0 = bvh.indices[static_cast<size_t>(ti) * 3ULL + 0];
                const int32_t i1 = bvh.indices[static_cast<size_t>(ti) * 3ULL + 1];
                const int32_t i2 = bvh.indices[static_cast<size_t>(ti) * 3ULL + 2];
                const double* p0 = &bvh.verts[static_cast<size_t>(i0) * 3ULL];
                const double* p1 = &bvh.verts[static_cast<size_t>(i1) * 3ULL];
                const double* p2 = &bvh.verts[static_cast<size_t>(i2) * 3ULL];
                const Vec3d v0{p0[0], p0[1], p0[2]};
                const Vec3d v1{p1[0], p1[1], p1[2]};
                const Vec3d v2{p2[0], p2[1], p2[2]};

                const Vec3d e1 = v1 - v0;
                const Vec3d e2 = v2 - v0;
                const Vec3d h = cross3(dir, e2);
                const double a = dot3(e1, h);
                if (std::abs(a) <= kTriEps) continue;
                const double f = 1.0 / a;
                const Vec3d s = orig - v0;
                const double u = f * dot3(s, h);
                if (u < 0.0 || u > 1.0) continue;
                const Vec3d q = cross3(s, e1);
                const double v = f * dot3(dir, q);
                if (v < 0.0 || u + v > 1.0) continue;
                const double t = f * dot3(e2, q);
                if (t >= t_min && t < best_t) {
                    best_t = t;
                    best_tri = static_cast<int32_t>(ti);
                    best_u = u;
                    best_v = v;
                }
            }
        } else {
            const uint32_t c0 = node.left_first;
            const uint32_t c1 = c0 + 1;
            const double t0 = ray_aabb_enter(orig, inv_d, bvh.nodes[c0].bmin, bvh.nodes[c0].bmax, t_min, best_t);
            const double t1 = ray_aabb_enter(orig, inv_d, bvh.nodes[c1].bmin, bvh.nodes[c1].bmax, t_min, best_t);
            const bool h0 = std::isfinite(t0);
            const bool h1 = std::isfinite(t1);
            if (h0 && h1) {
                if (t0 <= t1) {
                    stack[sp++] = c1;
                    stack[sp++] = c0;
                } else {
                    stack[sp++] = c0;
                    stack[sp++] = c1;
                }
            } else if (h0) {
                stack[sp++] = c0;
            } else if (h1) {
                stack[sp++] = c1;
            }
        }
    }

    if (best_tri < 0) return;

    const int32_t i0 = bvh.indices[static_cast<size_t>(best_tri) * 3ULL + 0];
    const int32_t i1 = bvh.indices[static_cast<size_t>(best_tri) * 3ULL + 1];
    const int32_t i2 = bvh.indices[static_cast<size_t>(best_tri) * 3ULL + 2];
    const double* p0 = &bvh.verts[static_cast<size_t>(i0) * 3ULL];
    const double* p1 = &bvh.verts[static_cast<size_t>(i1) * 3ULL];
    const double* p2 = &bvh.verts[static_cast<size_t>(i2) * 3ULL];
    const Vec3d v0{p0[0], p0[1], p0[2]};
    const Vec3d v1{p1[0], p1[1], p1[2]};
    const Vec3d v2{p2[0], p2[1], p2[2]};

    const Vec3d hp = orig + best_t * dir;
    Vec3d n = cross3(v1 - v0, v2 - v0);
    const double nlen = std::sqrt(dot3(n, n));
    if (nlen > 1.0e-15) {
        n = (1.0 / nlen) * n;
    } else {
        n = {0.0, 0.0, 1.0};
    }

    const Vec3d d0 = hp - v0;
    const Vec3d d1 = hp - v1;
    const Vec3d d2 = hp - v2;
    const double l0 = dot3(d0, d0);
    const double l1 = dot3(d1, d1);
    const double l2 = dot3(d2, d2);
    int32_t nv = i0;
    double nvd2 = l0;
    if (l1 < nvd2) {
        nv = i1;
        nvd2 = l1;
    }
    if (l2 < nvd2) {
        nv = i2;
        nvd2 = l2;
    }

    out.hit = 1;
    out.t = best_t;
    out.tri_idx = best_tri;
    out.u = best_u;
    out.v = best_v;
    out.point = hp;
    out.normal = n;
    out.nearest_vert = nv;
    out.nearest_vert_dist = std::sqrt(nvd2);
}

}  // namespace

extern "C" {

KF_RAY_API int32_t kf_bvh_kernel_info(int32_t* out_openmp, int32_t* out_max_threads) {
    if (out_openmp) {
#ifdef _OPENMP
        *out_openmp = 1;
#else
        *out_openmp = 0;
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

KF_RAY_API void* kf_bvh_build(
    const void* vertices,
    int32_t n_verts,
    int32_t is_float64,
    const int32_t* indices,
    int32_t n_tris) {
    if (!vertices || !indices || n_verts <= 0 || n_tris <= 0) {
        return nullptr;
    }

    auto* bvh = new TriBVH();
    bvh->n_verts = n_verts;
    bvh->n_tris = n_tris;
    bvh->verts.resize(static_cast<size_t>(n_verts) * 3ULL);
    if (is_float64) {
        const auto* src = static_cast<const double*>(vertices);
        std::copy(src, src + static_cast<size_t>(n_verts) * 3ULL, bvh->verts.begin());
    } else {
        const auto* src = static_cast<const float*>(vertices);
        for (size_t i = 0; i < static_cast<size_t>(n_verts) * 3ULL; ++i) {
            bvh->verts[i] = static_cast<double>(src[i]);
        }
    }

    bvh->indices.assign(indices, indices + static_cast<size_t>(n_tris) * 3ULL);
    bvh->tri_order.resize(static_cast<size_t>(n_tris));

    BuildTemp tmp;
    tmp.tri_bounds.resize(static_cast<size_t>(n_tris));
    tmp.tri_centroids.resize(static_cast<size_t>(n_tris) * 3ULL);

    for (int t = 0; t < n_tris; ++t) {
        bvh->tri_order[static_cast<size_t>(t)] = static_cast<uint32_t>(t);
        const int32_t i0 = bvh->indices[static_cast<size_t>(t) * 3ULL + 0];
        const int32_t i1 = bvh->indices[static_cast<size_t>(t) * 3ULL + 1];
        const int32_t i2 = bvh->indices[static_cast<size_t>(t) * 3ULL + 2];
        if (i0 < 0 || i0 >= n_verts || i1 < 0 || i1 >= n_verts || i2 < 0 || i2 >= n_verts) {
            delete bvh;
            return nullptr;
        }
        const double* p0 = &bvh->verts[static_cast<size_t>(i0) * 3ULL];
        const double* p1 = &bvh->verts[static_cast<size_t>(i1) * 3ULL];
        const double* p2 = &bvh->verts[static_cast<size_t>(i2) * 3ULL];
        AABB box;
        box.reset();
        box.grow(static_cast<float>(p0[0]), static_cast<float>(p0[1]), static_cast<float>(p0[2]));
        box.grow(static_cast<float>(p1[0]), static_cast<float>(p1[1]), static_cast<float>(p1[2]));
        box.grow(static_cast<float>(p2[0]), static_cast<float>(p2[1]), static_cast<float>(p2[2]));
        // Small float32 safety pad so double-precision triangles never escape float32 node bounds.
        for (int k = 0; k < 3; ++k) {
            box.bmin[k] = std::nextafter(box.bmin[k], -std::numeric_limits<float>::infinity());
            box.bmax[k] = std::nextafter(box.bmax[k],  std::numeric_limits<float>::infinity());
        }
        tmp.tri_bounds[static_cast<size_t>(t)] = box;
        tmp.tri_centroids[static_cast<size_t>(t) * 3ULL + 0] = static_cast<float>((p0[0] + p1[0] + p2[0]) * (1.0 / 3.0));
        tmp.tri_centroids[static_cast<size_t>(t) * 3ULL + 1] = static_cast<float>((p0[1] + p1[1] + p2[1]) * (1.0 / 3.0));
        tmp.tri_centroids[static_cast<size_t>(t) * 3ULL + 2] = static_cast<float>((p0[2] + p1[2] + p2[2]) * (1.0 / 3.0));
    }

    bvh->nodes.reserve(static_cast<size_t>(n_tris) * 2ULL);
    BVHNode root{};
    root.left_first = 0;
    root.tri_count = static_cast<uint32_t>(n_tris);
    bvh->nodes.push_back(root);
    update_node_bounds(*bvh, tmp, 0);
    subdivide_node(*bvh, tmp, 0, 0);
    return static_cast<void*>(bvh);
}

KF_RAY_API void kf_bvh_free(void* handle) {
    if (handle) {
        delete static_cast<TriBVH*>(handle);
    }
}

KF_RAY_API int32_t kf_bvh_stats(
    const void* handle,
    int32_t* out_n_nodes,
    int32_t* out_n_tris,
    float out_bbox[6]) {
    if (!handle) return -1;
    const auto* bvh = static_cast<const TriBVH*>(handle);
    if (out_n_nodes) *out_n_nodes = static_cast<int32_t>(bvh->nodes.size());
    if (out_n_tris) *out_n_tris = bvh->n_tris;
    if (out_bbox && !bvh->nodes.empty()) {
        out_bbox[0] = bvh->nodes[0].bmin[0];
        out_bbox[1] = bvh->nodes[0].bmin[1];
        out_bbox[2] = bvh->nodes[0].bmin[2];
        out_bbox[3] = bvh->nodes[0].bmax[0];
        out_bbox[4] = bvh->nodes[0].bmax[1];
        out_bbox[5] = bvh->nodes[0].bmax[2];
    }
    return 0;
}

KF_RAY_API int32_t kf_bvh_raycast_batch(
    const void* handle,
    int32_t n_rays,
    const double* ray_origins,
    const double* ray_dirs,
    double t_min,
    double t_max,
    int32_t* out_hit,
    double* out_t,
    int32_t* out_tri_idx,
    double* out_u,
    double* out_v,
    double* out_point,
    double* out_normal,
    int32_t* out_nearest_vert,
    double* out_nearest_vert_dist) {
    if (!handle || n_rays < 0) return -1;
    if (n_rays == 0) return 0;
    if (!ray_origins || !ray_dirs || !out_hit || !out_t || !out_tri_idx ||
        !out_u || !out_v || !out_point || !out_normal ||
        !out_nearest_vert || !out_nearest_vert_dist) {
        return -2;
    }

    const auto* bvh = static_cast<const TriBVH*>(handle);
#pragma omp parallel for schedule(dynamic, 16) if(n_rays >= 64)
    for (int r = 0; r < n_rays; ++r) {
        const size_t o3 = static_cast<size_t>(r) * 3ULL;
        const Vec3d orig{ray_origins[o3 + 0], ray_origins[o3 + 1], ray_origins[o3 + 2]};
        const Vec3d dir{ray_dirs[o3 + 0], ray_dirs[o3 + 1], ray_dirs[o3 + 2]};
        RayHit hit;
        raycast_single(*bvh, orig, dir, t_min, t_max, hit);

        out_hit[r] = hit.hit;
        out_t[r] = hit.t;
        out_tri_idx[r] = hit.tri_idx;
        out_u[r] = hit.u;
        out_v[r] = hit.v;
        out_point[o3 + 0] = hit.point.x;
        out_point[o3 + 1] = hit.point.y;
        out_point[o3 + 2] = hit.point.z;
        out_normal[o3 + 0] = hit.normal.x;
        out_normal[o3 + 1] = hit.normal.y;
        out_normal[o3 + 2] = hit.normal.z;
        out_nearest_vert[r] = hit.nearest_vert;
        out_nearest_vert_dist[r] = hit.nearest_vert_dist;
    }
    return 0;
}

KF_RAY_API int32_t kf_bvh_raycast_instances(
    const void* handle,
    const double ray_origin[3],
    const double ray_dir[3],
    double t_min,
    double t_max,
    int32_t n_instances,
    const double* inv_matrices,
    int32_t* out_hit,
    int32_t* out_instance_idx,
    double* out_t,
    int32_t* out_tri_idx,
    double* out_u,
    double* out_v,
    double out_point[3],
    double out_normal[3],
    int32_t* out_nearest_vert,
    double* out_nearest_vert_dist) {
    if (!handle || !ray_origin || !ray_dir || n_instances < 0 || !out_hit || !out_instance_idx ||
        !out_t || !out_tri_idx || !out_u || !out_v || !out_point || !out_normal ||
        !out_nearest_vert || !out_nearest_vert_dist) {
        return -1;
    }
    *out_hit = 0;
    *out_instance_idx = -1;
    *out_t = std::numeric_limits<double>::infinity();
    *out_tri_idx = -1;
    *out_u = 0.0;
    *out_v = 0.0;
    out_point[0] = out_point[1] = out_point[2] = 0.0;
    out_normal[0] = out_normal[1] = 0.0;
    out_normal[2] = 1.0;
    *out_nearest_vert = -1;
    *out_nearest_vert_dist = std::numeric_limits<double>::infinity();
    if (n_instances == 0) return 0;
    if (!inv_matrices) return -2;

    const auto* bvh = static_cast<const TriBVH*>(handle);
    const Vec3d w_orig{ray_origin[0], ray_origin[1], ray_origin[2]};
    const Vec3d w_dir{ray_dir[0], ray_dir[1], ray_dir[2]};

    std::vector<RayHit> hits(static_cast<size_t>(n_instances));

#pragma omp parallel for schedule(static) if(n_instances >= 32)
    for (int inst = 0; inst < n_instances; ++inst) {
        const double* M = inv_matrices + static_cast<size_t>(inst) * 16ULL;
        const Vec3d l_orig{
            M[0] * w_orig.x + M[1] * w_orig.y + M[2]  * w_orig.z + M[3],
            M[4] * w_orig.x + M[5] * w_orig.y + M[6]  * w_orig.z + M[7],
            M[8] * w_orig.x + M[9] * w_orig.y + M[10] * w_orig.z + M[11],
        };
        const Vec3d l_dir{
            M[0] * w_dir.x + M[1] * w_dir.y + M[2]  * w_dir.z,
            M[4] * w_dir.x + M[5] * w_dir.y + M[6]  * w_dir.z,
            M[8] * w_dir.x + M[9] * w_dir.y + M[10] * w_dir.z,
        };
        raycast_single(*bvh, l_orig, l_dir, t_min, t_max, hits[static_cast<size_t>(inst)]);
    }

    int32_t best_inst = -1;
    double best_t = t_max;
    for (int inst = 0; inst < n_instances; ++inst) {
        const RayHit& h = hits[static_cast<size_t>(inst)];
        if (h.hit && h.t < best_t) {
            best_t = h.t;
            best_inst = inst;
        }
    }
    if (best_inst < 0) return 0;

    const RayHit& h = hits[static_cast<size_t>(best_inst)];
    const double* M = inv_matrices + static_cast<size_t>(best_inst) * 16ULL;
    // World normal = normalize(inv(M)[:3,:3]^T * local_normal)
    Vec3d wn{
        M[0] * h.normal.x + M[4] * h.normal.y + M[8]  * h.normal.z,
        M[1] * h.normal.x + M[5] * h.normal.y + M[9]  * h.normal.z,
        M[2] * h.normal.x + M[6] * h.normal.y + M[10] * h.normal.z,
    };
    const double wlen = std::sqrt(dot3(wn, wn));
    if (wlen > 1.0e-15) {
        wn = (1.0 / wlen) * wn;
    } else {
        wn = {0.0, 0.0, 1.0};
    }

    const Vec3d wp = w_orig + h.t * w_dir;
    *out_hit = 1;
    *out_instance_idx = best_inst;
    *out_t = h.t;
    *out_tri_idx = h.tri_idx;
    *out_u = h.u;
    *out_v = h.v;
    out_point[0] = wp.x;
    out_point[1] = wp.y;
    out_point[2] = wp.z;
    out_normal[0] = wn.x;
    out_normal[1] = wn.y;
    out_normal[2] = wn.z;
    *out_nearest_vert = h.nearest_vert;
    *out_nearest_vert_dist = h.nearest_vert_dist;
    return 0;
}

}  // extern "C"
