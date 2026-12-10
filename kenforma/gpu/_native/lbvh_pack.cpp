// kenforma/gpu/_native/lbvh_pack.cpp
// C++17 + OpenMP parallel 30-bit Morton LBVH builder (Karras 2012) and
// SIMD RGBA32F texel packer exposing a flat C ABI for ctypes.
//
// Build:
//   g++ -O3 -fopenmp -shared -fPIC lbvh_pack.cpp -o libkf_lbvh.so

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

namespace {

inline uint32_t expand_bits_10(uint32_t v) noexcept {
    v = (v | (v << 16u)) & 0x030000FFu;
    v = (v | (v << 8u))  & 0x0300F00Fu;
    v = (v | (v << 4u))  & 0x030C30C3u;
    v = (v | (v << 2u))  & 0x09249249u;
    return v;
}

inline uint32_t morton30(float nx, float ny, float nz) noexcept {
    const float cx = std::min(std::max(nx * 1024.0f, 0.0f), 1023.0f);
    const float cy = std::min(std::max(ny * 1024.0f, 0.0f), 1023.0f);
    const float cz = std::min(std::max(nz * 1024.0f, 0.0f), 1023.0f);
    return (expand_bits_10(static_cast<uint32_t>(cx)) << 2u) |
           (expand_bits_10(static_cast<uint32_t>(cy)) << 1u) |
            expand_bits_10(static_cast<uint32_t>(cz));
}

// 4-pass 8-bit LSD radix sort on 30-bit Morton codes with index payload.
void radix_sort_morton(int32_t n,
                       std::vector<uint32_t>& keys,
                       std::vector<int32_t>& vals) {
    std::vector<uint32_t> tmp_keys(n);
    std::vector<int32_t> tmp_vals(n);
#ifdef _OPENMP
    const int n_threads = std::max(1, omp_get_max_threads());
#else
    const int n_threads = 1;
#endif
    std::vector<int32_t> hist(static_cast<size_t>(n_threads) * 256u);
    std::vector<int32_t> offsets(static_cast<size_t>(n_threads) * 256u);

    for (uint32_t shift = 0; shift < 32u; shift += 8u) {
        std::fill(hist.begin(), hist.end(), 0);
#pragma omp parallel num_threads(n_threads)
        {
#ifdef _OPENMP
            const int tid = omp_get_thread_num();
#else
            const int tid = 0;
#endif
            int32_t* local = hist.data() + static_cast<size_t>(tid) * 256u;
            const int32_t chunk = (n + n_threads - 1) / n_threads;
            const int32_t beg = std::min(n, tid * chunk);
            const int32_t end = std::min(n, beg + chunk);
            for (int32_t i = beg; i < end; ++i) {
                ++local[(keys[i] >> shift) & 0xFFu];
            }
        }
        int32_t running = 0;
        for (int b = 0; b < 256; ++b) {
            for (int t = 0; t < n_threads; ++t) {
                const size_t idx = static_cast<size_t>(t) * 256u + static_cast<size_t>(b);
                offsets[idx] = running;
                running += hist[idx];
            }
        }
#pragma omp parallel num_threads(n_threads)
        {
#ifdef _OPENMP
            const int tid = omp_get_thread_num();
#else
            const int tid = 0;
#endif
            int32_t* local_off = offsets.data() + static_cast<size_t>(tid) * 256u;
            const int32_t chunk = (n + n_threads - 1) / n_threads;
            const int32_t beg = std::min(n, tid * chunk);
            const int32_t end = std::min(n, beg + chunk);
            for (int32_t i = beg; i < end; ++i) {
                const uint32_t k = keys[i];
                const int32_t dst = local_off[(k >> shift) & 0xFFu]++;
                tmp_keys[dst] = k;
                tmp_vals[dst] = vals[i];
            }
        }
        keys.swap(tmp_keys);
        vals.swap(tmp_vals);
    }
}

inline int lcp64(const uint32_t* codes, int32_t n, int32_t i, int32_t j) noexcept {
    if (j < 0 || j >= n) return -1;
    const uint64_t ki = (static_cast<uint64_t>(codes[i]) << 32u) | static_cast<uint32_t>(i);
    const uint64_t kj = (static_cast<uint64_t>(codes[j]) << 32u) | static_cast<uint32_t>(j);
    const uint64_t diff = ki ^ kj;
    return diff == 0u ? 64 : __builtin_clzll(diff);
}

}  // namespace

extern "C" {

int kf_build_lbvh_f32(
    int32_t n,
    const float* inst_mins,
    const float* inst_maxs,
    const int32_t* part_idx,
    float* out_mins,
    float* out_maxs,
    int32_t* out_left,
    int32_t* out_right,
    int32_t* out_part_idx) {
    if (n <= 0) return 0;
    if (!inst_mins || !inst_maxs || !out_mins || !out_maxs ||
        !out_left || !out_right || !out_part_idx) {
        return -1;
    }

    if (n == 1) {
        for (int c = 0; c < 3; ++c) {
            out_mins[c] = inst_mins[c];
            out_maxs[c] = inst_maxs[c];
        }
        out_left[0] = -1;
        out_right[0] = -1;
        out_part_idx[0] = part_idx ? part_idx[0] : 0;
        return 0;
    }

    // 1. Scene centroid bounds
    float cmin_x = std::numeric_limits<float>::infinity();
    float cmin_y = std::numeric_limits<float>::infinity();
    float cmin_z = std::numeric_limits<float>::infinity();
    float cmax_x = -std::numeric_limits<float>::infinity();
    float cmax_y = -std::numeric_limits<float>::infinity();
    float cmax_z = -std::numeric_limits<float>::infinity();

#pragma omp parallel for reduction(min:cmin_x,cmin_y,cmin_z) reduction(max:cmax_x,cmax_y,cmax_z)
    for (int32_t i = 0; i < n; ++i) {
        const float cx = 0.5f * (inst_mins[i * 3 + 0] + inst_maxs[i * 3 + 0]);
        const float cy = 0.5f * (inst_mins[i * 3 + 1] + inst_maxs[i * 3 + 1]);
        const float cz = 0.5f * (inst_mins[i * 3 + 2] + inst_maxs[i * 3 + 2]);
        if (cx < cmin_x) cmin_x = cx;
        if (cy < cmin_y) cmin_y = cy;
        if (cz < cmin_z) cmin_z = cz;
        if (cx > cmax_x) cmax_x = cx;
        if (cy > cmax_y) cmax_y = cy;
        if (cz > cmax_z) cmax_z = cz;
    }

    const float inv_x = (cmax_x > cmin_x) ? (1.0f / (cmax_x - cmin_x)) : 0.0f;
    const float inv_y = (cmax_y > cmin_y) ? (1.0f / (cmax_y - cmin_y)) : 0.0f;
    const float inv_z = (cmax_z > cmin_z) ? (1.0f / (cmax_z - cmin_z)) : 0.0f;

    // 2. Morton codes + parallel radix sort
    std::vector<uint32_t> codes(static_cast<size_t>(n));
    std::vector<int32_t> order(static_cast<size_t>(n));

#pragma omp parallel for
    for (int32_t i = 0; i < n; ++i) {
        const float cx = 0.5f * (inst_mins[i * 3 + 0] + inst_maxs[i * 3 + 0]);
        const float cy = 0.5f * (inst_mins[i * 3 + 1] + inst_maxs[i * 3 + 1]);
        const float cz = 0.5f * (inst_mins[i * 3 + 2] + inst_maxs[i * 3 + 2]);
        codes[i] = morton30((cx - cmin_x) * inv_x,
                            (cy - cmin_y) * inv_y,
                            (cz - cmin_z) * inv_z);
        order[i] = i;
    }

    radix_sort_morton(n, codes, order);

    // 3. Populate leaf nodes at indices [n - 1 .. 2*n - 2]
    const int32_t leaf_base = n - 1;
    std::vector<int32_t> parent(static_cast<size_t>(2 * n - 1), -1);

#pragma omp parallel for
    for (int32_t i = 0; i < n; ++i) {
        const int32_t src = order[i];
        const int32_t dst = leaf_base + i;
        out_mins[dst * 3 + 0] = inst_mins[src * 3 + 0];
        out_mins[dst * 3 + 1] = inst_mins[src * 3 + 1];
        out_mins[dst * 3 + 2] = inst_mins[src * 3 + 2];
        out_maxs[dst * 3 + 0] = inst_maxs[src * 3 + 0];
        out_maxs[dst * 3 + 1] = inst_maxs[src * 3 + 1];
        out_maxs[dst * 3 + 2] = inst_maxs[src * 3 + 2];
        out_left[dst] = -1;
        out_right[dst] = -1;
        out_part_idx[dst] = part_idx ? part_idx[src] : src;
    }

    // 4. Karras (2012) parallel binary radix tree for internal nodes [0 .. n - 2]
    const uint32_t* code_ptr = codes.data();

#pragma omp parallel for
    for (int32_t i = 0; i < n - 1; ++i) {
        out_part_idx[i] = -1;
        const int lcp_r = lcp64(code_ptr, n, i, i + 1);
        const int lcp_l = lcp64(code_ptr, n, i, i - 1);
        const int32_t d = (lcp_r > lcp_l) ? 1 : -1;
        const int delta_min = (d > 0) ? lcp_l : lcp_r;

        int32_t l_max = 2;
        while (lcp64(code_ptr, n, i, i + l_max * d) > delta_min) {
            l_max <<= 1;
        }
        int32_t l = 0;
        for (int32_t t = l_max >> 1; t >= 1; t >>= 1) {
            if (lcp64(code_ptr, n, i, i + (l + t) * d) > delta_min) {
                l += t;
            }
        }
        const int32_t j = i + l * d;
        const int delta_node = lcp64(code_ptr, n, i, j);
        int32_t s = 0;
        for (int32_t t = (l + 1) >> 1; ; t = (t + 1) >> 1) {
            if (lcp64(code_ptr, n, i, i + (s + t) * d) > delta_node) {
                s += t;
            }
            if (t == 1) break;
        }
        const int32_t gamma = i + s * d + std::min(d, 0);
        const int32_t left_child  = (std::min(i, j) == gamma) ? (leaf_base + gamma) : gamma;
        const int32_t right_child = (std::max(i, j) == gamma + 1) ? (leaf_base + gamma + 1) : (gamma + 1);
        out_left[i] = left_child;
        out_right[i] = right_child;
        parent[left_child] = i;
        parent[right_child] = i;
    }

    // 5. Parallel bottom-up atomic-counter AABB refit
    std::vector<std::atomic<int>> visited(static_cast<size_t>(n - 1));
    for (int32_t i = 0; i < n - 1; ++i) {
        visited[i].store(0, std::memory_order_relaxed);
    }

#pragma omp parallel for
    for (int32_t i = 0; i < n; ++i) {
        int32_t cur = parent[leaf_base + i];
        while (cur >= 0) {
            const int prev = visited[cur].fetch_add(1, std::memory_order_acq_rel);
            if (prev == 0) {
                break;  // first child stops; second child computes AABB
            }
            const int32_t lc = out_left[cur];
            const int32_t rc = out_right[cur];
            out_mins[cur * 3 + 0] = std::min(out_mins[lc * 3 + 0], out_mins[rc * 3 + 0]);
            out_mins[cur * 3 + 1] = std::min(out_mins[lc * 3 + 1], out_mins[rc * 3 + 1]);
            out_mins[cur * 3 + 2] = std::min(out_mins[lc * 3 + 2], out_mins[rc * 3 + 2]);
            out_maxs[cur * 3 + 0] = std::max(out_maxs[lc * 3 + 0], out_maxs[rc * 3 + 0]);
            out_maxs[cur * 3 + 1] = std::max(out_maxs[lc * 3 + 1], out_maxs[rc * 3 + 1]);
            out_maxs[cur * 3 + 2] = std::max(out_maxs[lc * 3 + 2], out_maxs[rc * 3 + 2]);
            cur = parent[cur];
        }
    }

    return 0;
}

int kf_pack_bvh_texels_f32(
    int32_t m,
    const float* mins,
    const float* maxs,
    const int32_t* left,
    const int32_t* right,
    const int32_t* part_idx,
    const uint8_t* culled,
    int32_t /*nodes_per_tile*/,
    int32_t /*nodes_per_row*/,
    float* out_rgba) {
    if (m <= 0) return 0;
    if (!mins || !maxs || !left || !right || !part_idx || !out_rgba) {
        return -1;
    }

    constexpr int32_t kSubtreeCulled = -2;

#pragma omp parallel for schedule(static)
    for (int32_t i = 0; i < m; ++i) {
        const float min_x = mins[i * 3 + 0];
        const float min_y = mins[i * 3 + 1];
        const float min_z = mins[i * 3 + 2];
        const float max_x = maxs[i * 3 + 0];
        const float max_y = maxs[i * 3 + 1];
        const float max_z = maxs[i * 3 + 2];
        const float dx = max_x - min_x;
        const float dy = max_y - min_y;
        const float dz = max_z - min_z;
        const float radius = std::sqrt(0.25f * (dx * dx + dy * dy + dz * dz));
        int32_t pidx = part_idx[i];
        if (culled && pidx < 0 && culled[i]) {
            pidx = kSubtreeCulled;
        }
        float* dst = out_rgba + static_cast<size_t>(i) * 12u;
        dst[0]  = min_x;
        dst[1]  = min_y;
        dst[2]  = min_z;
        dst[3]  = radius;
        dst[4]  = max_x;
        dst[5]  = max_y;
        dst[6]  = max_z;
        dst[7]  = static_cast<float>(pidx);
        dst[8]  = static_cast<float>(left[i]);
        dst[9]  = static_cast<float>(right[i]);
        dst[10] = 0.0f;
        dst[11] = 0.0f;
    }
    return 0;
}

}  // extern "C"
