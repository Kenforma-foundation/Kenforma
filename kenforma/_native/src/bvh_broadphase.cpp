// kenforma/_native/src/bvh_broadphase.cpp
// ========================================
// C++20 + OpenMP multi-core AABB overlap broadphase (Sweep-and-Prune).
//
// Exports a minimal C ABI (`extern "C"`) for zero-copy ctypes invocation
// (which releases the Python GIL automatically on every call):
//   - kf_native_info
//   - kf_aabb_overlap_pairs
//   - kf_free_buffer
//
// Build (Linux/macOS):
//   g++ -std=c++20 -O3 -fopenmp -shared -fPIC bvh_broadphase.cpp -o libkenforma_native.so
// Build (Windows MSVC):
//   cl /std:c++20 /O2 /openmp /LD bvh_broadphase.cpp /Fe:kenforma_native.dll

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

#if defined(_WIN32) || defined(__CYGWIN__)
#define KF_API __declspec(dllexport)
#else
#define KF_API __attribute__((visibility("default")))
#endif

namespace {

struct SortedBox {
    double lo[3];
    double hi[3];
    int32_t orig_idx;
};

inline uint64_t pack_pair(int32_t a, int32_t b) noexcept {
    const uint32_t u = static_cast<uint32_t>(a < b ? a : b);
    const uint32_t v = static_cast<uint32_t>(a < b ? b : a);
    return (static_cast<uint64_t>(u) << 32) | static_cast<uint64_t>(v);
}

int32_t choose_sweep_axis(const double* mins, const double* maxs, int32_t n) noexcept {
    if (n <= 1) {
        return 0;
    }
    double mean[3] = {0.0, 0.0, 0.0};
    for (int32_t i = 0; i < n; ++i) {
        const int64_t base = static_cast<int64_t>(i) * 3;
        mean[0] += 0.5 * (mins[base + 0] + maxs[base + 0]);
        mean[1] += 0.5 * (mins[base + 1] + maxs[base + 1]);
        mean[2] += 0.5 * (mins[base + 2] + maxs[base + 2]);
    }
    const double inv_n = 1.0 / static_cast<double>(n);
    mean[0] *= inv_n;
    mean[1] *= inv_n;
    mean[2] *= inv_n;

    double var[3] = {0.0, 0.0, 0.0};
    for (int32_t i = 0; i < n; ++i) {
        const int64_t base = static_cast<int64_t>(i) * 3;
        for (int k = 0; k < 3; ++k) {
            const double c = 0.5 * (mins[base + k] + maxs[base + k]) - mean[k];
            var[k] += c * c;
        }
    }
    int32_t best = 0;
    if (var[1] > var[best]) best = 1;
    if (var[2] > var[best]) best = 2;
    return best;
}

}  // namespace

extern "C" {

KF_API void kf_native_info(
    int32_t* out_api_version,
    int32_t* out_openmp_enabled,
    int32_t* out_max_threads
) {
    if (out_api_version) {
        *out_api_version = 1;
    }
#ifdef _OPENMP
    if (out_openmp_enabled) {
        *out_openmp_enabled = 1;
    }
    if (out_max_threads) {
        *out_max_threads = omp_get_max_threads();
    }
#else
    if (out_openmp_enabled) {
        *out_openmp_enabled = 0;
    }
    if (out_max_threads) {
        *out_max_threads = 1;
    }
#endif
}

// Finds all overlapping AABB pairs (i, j) with i < j where on every axis k in {0, 1, 2}:
//   mins[i, k] <= maxs[j, k] + margin  &&  mins[j, k] <= maxs[i, k] + margin.
// Output pairs are allocated with std::malloc and sorted deterministically by (i, j).
// Caller must release *out_pairs via kf_free_buffer(*out_pairs).
// Returns 0 on success, negative error code on invalid arguments or allocation failure.
KF_API int32_t kf_aabb_overlap_pairs(
    const double* mins,
    const double* maxs,
    int32_t n_boxes,
    double margin,
    int32_t sweep_axis,
    int32_t** out_pairs,
    int64_t* out_n_pairs
) {
    if (!out_pairs || !out_n_pairs) {
        return -1;
    }
    *out_pairs = nullptr;
    *out_n_pairs = 0;

    if (n_boxes < 0 || margin < 0.0 || !std::isfinite(margin)) {
        return -2;
    }
    if (n_boxes < 2) {
        return 0;
    }
    if (!mins || !maxs) {
        return -3;
    }

    int32_t ax = sweep_axis;
    if (ax < 0) {
        ax = choose_sweep_axis(mins, maxs, n_boxes);
    } else if (ax > 2) {
        return -4;
    }
    const int32_t ax1 = (ax == 0) ? 1 : 0;
    const int32_t ax2 = (ax == 2) ? 1 : 2;

    std::vector<SortedBox> boxes(static_cast<size_t>(n_boxes));
    for (int32_t i = 0; i < n_boxes; ++i) {
        const int64_t base = static_cast<int64_t>(i) * 3;
        boxes[static_cast<size_t>(i)] = SortedBox{
            {mins[base + 0], mins[base + 1], mins[base + 2]},
            {maxs[base + 0], maxs[base + 1], maxs[base + 2]},
            i,
        };
    }

    std::stable_sort(
        boxes.begin(),
        boxes.end(),
        [ax](const SortedBox& a, const SortedBox& b) noexcept {
            return a.lo[ax] < b.lo[ax];
        }
    );

    std::vector<uint64_t> all_pairs;

#ifdef _OPENMP
    const int n_threads = omp_get_max_threads();
    std::vector<std::vector<uint64_t>> thread_pairs(static_cast<size_t>(n_threads));

    #pragma omp parallel
    {
        const int tid = omp_get_thread_num();
        auto& local = thread_pairs[static_cast<size_t>(tid)];

        #pragma omp for schedule(dynamic, 64)
        for (int32_t i = 0; i < n_boxes; ++i) {
            const SortedBox& bi = boxes[static_cast<size_t>(i)];
            const double hi_ax = bi.hi[ax] + margin;
            const double lo_1 = bi.lo[ax1];
            const double hi_1 = bi.hi[ax1] + margin;
            const double lo_2 = bi.lo[ax2];
            const double hi_2 = bi.hi[ax2] + margin;

            for (int32_t j = i + 1; j < n_boxes; ++j) {
                const SortedBox& bj = boxes[static_cast<size_t>(j)];
                if (bj.lo[ax] > hi_ax) {
                    break;
                }
                if (lo_1 <= bj.hi[ax1] + margin &&
                    bj.lo[ax1] <= hi_1 &&
                    lo_2 <= bj.hi[ax2] + margin &&
                    bj.lo[ax2] <= hi_2) {
                    local.push_back(pack_pair(bi.orig_idx, bj.orig_idx));
                }
            }
        }
    }

    size_t total = 0;
    for (const auto& tp : thread_pairs) {
        total += tp.size();
    }
    all_pairs.reserve(total);
    for (const auto& tp : thread_pairs) {
        all_pairs.insert(all_pairs.end(), tp.begin(), tp.end());
    }
#else
    for (int32_t i = 0; i < n_boxes; ++i) {
        const SortedBox& bi = boxes[static_cast<size_t>(i)];
        const double hi_ax = bi.hi[ax] + margin;
        const double lo_1 = bi.lo[ax1];
        const double hi_1 = bi.hi[ax1] + margin;
        const double lo_2 = bi.lo[ax2];
        const double hi_2 = bi.hi[ax2] + margin;

        for (int32_t j = i + 1; j < n_boxes; ++j) {
            const SortedBox& bj = boxes[static_cast<size_t>(j)];
            if (bj.lo[ax] > hi_ax) {
                break;
            }
            if (lo_1 <= bj.hi[ax1] + margin &&
                bj.lo[ax1] <= hi_1 &&
                lo_2 <= bj.hi[ax2] + margin &&
                bj.lo[ax2] <= hi_2) {
                all_pairs.push_back(pack_pair(bi.orig_idx, bj.orig_idx));
            }
        }
    }
#endif

    if (all_pairs.empty()) {
        return 0;
    }

    std::sort(all_pairs.begin(), all_pairs.end());

    const size_t n_pairs = all_pairs.size();
    int32_t* buf = static_cast<int32_t*>(std::malloc(n_pairs * 2 * sizeof(int32_t)));
    if (!buf) {
        return -5;
    }
    for (size_t k = 0; k < n_pairs; ++k) {
        const uint64_t p = all_pairs[k];
        buf[k * 2 + 0] = static_cast<int32_t>(p >> 32);
        buf[k * 2 + 1] = static_cast<int32_t>(p & 0xFFFFFFFFu);
    }

    *out_pairs = buf;
    *out_n_pairs = static_cast<int64_t>(n_pairs);
    return 0;
}

KF_API void kf_free_buffer(void* ptr) {
    std::free(ptr);
}

}  // extern "C"
