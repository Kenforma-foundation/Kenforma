// Direct C++20 + OpenMP OpenCASCADE tessellation & bbox bridge for Kenforma.
//
// Receives raw TopoDS_Shape* pointers via pythonocc-core's ``int(shape.this)``
// and executes BRepMesh_IncrementalMesh + face triangulation extraction in a
// single GIL-free OpenMP parallel pass into flat contiguous C buffers.

#include <Bnd_Box.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp.hxx>
#include <BRepMesh_IncrementalMesh.hxx>
#include <BRep_Tool.hxx>
#include <GProp_GProps.hxx>
#include <Poly_Triangulation.hxx>
#include <Standard_Failure.hxx>
#include <TopAbs_Orientation.hxx>
#include <TopAbs_ShapeEnum.hxx>
#include <TopExp_Explorer.hxx>
#include <TopLoc_Location.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <gp_Mat.hxx>
#include <gp_Pnt.hxx>
#include <gp_Trsf.hxx>
#ifdef KENFORMA_OCC_HAS_STEP
#include <IFSelect_ReturnStatus.hxx>
#include <STEPControl_Reader.hxx>
#endif

#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <exception>
#include <vector>

#if defined(_WIN32)
#define KF_OCC_API __declspec(dllexport)
#else
#define KF_OCC_API __attribute__((visibility("default")))
#endif

namespace {

constexpr double kMmToMeters = 1.0e-3;

struct FaceTriInfo {
    TopoDS_Face face;
    Handle(Poly_Triangulation) tri;
    gp_Trsf trsf;
    bool is_identity = true;
    bool is_reversed = false;
    uint32_t v_offset = 0;
    uint32_t t_offset = 0;
    int32_t n_nodes = 0;
    int32_t n_tris = 0;
};

}  // namespace

extern "C" {

KF_OCC_API int32_t kf_occ_tessellate_shape(
    uintptr_t shape_ptr,
    double linear_deflection,
    double angular_deflection,
    float** out_verts,
    float** out_normals,
    uint32_t** out_indices,
    uint32_t* out_n_verts,
    uint32_t* out_n_tris) {
    if (!out_verts || !out_normals || !out_indices || !out_n_verts || !out_n_tris) {
        return -1;
    }
    *out_verts = nullptr;
    *out_normals = nullptr;
    *out_indices = nullptr;
    *out_n_verts = 0;
    *out_n_tris = 0;

    if (shape_ptr == 0 || linear_deflection <= 0.0 || angular_deflection <= 0.0) {
        return -2;
    }

    try {
        const auto* shape = reinterpret_cast<const TopoDS_Shape*>(shape_ptr);
        if (shape->IsNull()) {
            return -3;
        }

        BRepMesh_IncrementalMesh mesher(
            *shape, linear_deflection, Standard_False, angular_deflection, Standard_True);
        mesher.Perform();

        std::vector<FaceTriInfo> faces;
        uint64_t total_verts = 0;
        uint64_t total_tris = 0;

        for (TopExp_Explorer exp(*shape, TopAbs_FACE); exp.More(); exp.Next()) {
            TopoDS_Face face = TopoDS::Face(exp.Current());
            TopLoc_Location loc;
            Handle(Poly_Triangulation) tri = BRep_Tool::Triangulation(face, loc);
            if (tri.IsNull()) {
                continue;
            }
            const int32_t nn = static_cast<int32_t>(tri->NbNodes());
            const int32_t nt = static_cast<int32_t>(tri->NbTriangles());
            if (nn <= 0 || nt <= 0) {
                continue;
            }
            FaceTriInfo info;
            info.face = face;
            info.tri = tri;
            info.trsf = loc.Transformation();
            info.is_identity = (info.trsf.Form() == gp_Identity);
            info.is_reversed = (face.Orientation() == TopAbs_REVERSED);
            info.v_offset = static_cast<uint32_t>(total_verts);
            info.t_offset = static_cast<uint32_t>(total_tris);
            info.n_nodes = nn;
            info.n_tris = nt;
            faces.push_back(std::move(info));
            total_verts += static_cast<uint64_t>(nn);
            total_tris += static_cast<uint64_t>(nt);
        }

        if (total_verts == 0 || total_tris == 0) {
            return 0;
        }
        if (total_verts > UINT32_MAX || total_tris > UINT32_MAX) {
            return -4;
        }

        auto* verts = static_cast<float*>(std::malloc(total_verts * 3ULL * sizeof(float)));
        auto* normals = static_cast<float*>(std::malloc(total_tris * 3ULL * sizeof(float)));
        auto* indices = static_cast<uint32_t*>(std::malloc(total_tris * 3ULL * sizeof(uint32_t)));
        if (!verts || !normals || !indices) {
            std::free(verts);
            std::free(normals);
            std::free(indices);
            return -5;
        }

        const int n_faces = static_cast<int>(faces.size());
#pragma omp parallel for schedule(dynamic, 4)
        for (int f = 0; f < n_faces; ++f) {
            const FaceTriInfo& info = faces[static_cast<size_t>(f)];
            const uint32_t v_off = info.v_offset;
            const uint32_t t_off = info.t_offset;

            for (int32_t i = 1; i <= info.n_nodes; ++i) {
                gp_Pnt p = info.tri->Node(i);
                if (!info.is_identity) {
                    p.Transform(info.trsf);
                }
                const size_t base = static_cast<size_t>(v_off + static_cast<uint32_t>(i - 1)) * 3ULL;
                verts[base + 0] = static_cast<float>(p.X() * kMmToMeters);
                verts[base + 1] = static_cast<float>(p.Y() * kMmToMeters);
                verts[base + 2] = static_cast<float>(p.Z() * kMmToMeters);
            }

            for (int32_t j = 1; j <= info.n_tris; ++j) {
                Standard_Integer n1 = 0, n2 = 0, n3 = 0;
                info.tri->Triangle(j).Get(n1, n2, n3);
                if (info.is_reversed) {
                    const Standard_Integer tmp = n2;
                    n2 = n3;
                    n3 = tmp;
                }
                const uint32_t i1 = v_off + static_cast<uint32_t>(n1 - 1);
                const uint32_t i2 = v_off + static_cast<uint32_t>(n2 - 1);
                const uint32_t i3 = v_off + static_cast<uint32_t>(n3 - 1);

                const size_t tbase = static_cast<size_t>(t_off + static_cast<uint32_t>(j - 1)) * 3ULL;
                indices[tbase + 0] = i1;
                indices[tbase + 1] = i2;
                indices[tbase + 2] = i3;

                const size_t b1 = static_cast<size_t>(i1) * 3ULL;
                const size_t b2 = static_cast<size_t>(i2) * 3ULL;
                const size_t b3 = static_cast<size_t>(i3) * 3ULL;
                const double ux = static_cast<double>(verts[b2 + 0]) - static_cast<double>(verts[b1 + 0]);
                const double uy = static_cast<double>(verts[b2 + 1]) - static_cast<double>(verts[b1 + 1]);
                const double uz = static_cast<double>(verts[b2 + 2]) - static_cast<double>(verts[b1 + 2]);
                const double vx = static_cast<double>(verts[b3 + 0]) - static_cast<double>(verts[b1 + 0]);
                const double vy = static_cast<double>(verts[b3 + 1]) - static_cast<double>(verts[b1 + 1]);
                const double vz = static_cast<double>(verts[b3 + 2]) - static_cast<double>(verts[b1 + 2]);
                const double nx = uy * vz - uz * vy;
                const double ny = uz * vx - ux * vz;
                const double nz = ux * vy - uy * vx;
                const double len = std::sqrt(nx * nx + ny * ny + nz * nz);
                if (len > 1.0e-15) {
                    normals[tbase + 0] = static_cast<float>(nx / len);
                    normals[tbase + 1] = static_cast<float>(ny / len);
                    normals[tbase + 2] = static_cast<float>(nz / len);
                } else {
                    normals[tbase + 0] = 0.0f;
                    normals[tbase + 1] = 0.0f;
                    normals[tbase + 2] = 1.0f;
                }
            }
        }

        *out_verts = verts;
        *out_normals = normals;
        *out_indices = indices;
        *out_n_verts = static_cast<uint32_t>(total_verts);
        *out_n_tris = static_cast<uint32_t>(total_tris);
        return 0;
    } catch (...) {
        return -99;
    }
}

KF_OCC_API int32_t kf_occ_shape_bbox_and_faces(
    uintptr_t shape_ptr,
    double out_bbox[6],
    int32_t* out_n_faces) {
    if (!out_bbox || !out_n_faces || shape_ptr == 0) {
        return -1;
    }
    *out_n_faces = 0;
    try {
        const auto* shape = reinterpret_cast<const TopoDS_Shape*>(shape_ptr);
        if (shape->IsNull()) {
            return -2;
        }
        Bnd_Box bbox;
        BRepBndLib::AddOptimal(*shape, bbox, Standard_True, Standard_False);
        if (bbox.IsVoid()) {
            return -3;
        }
        Standard_Real xmin = 0.0, ymin = 0.0, zmin = 0.0;
        Standard_Real xmax = 0.0, ymax = 0.0, zmax = 0.0;
        bbox.Get(xmin, ymin, zmin, xmax, ymax, zmax);
        out_bbox[0] = static_cast<double>(xmin) * kMmToMeters;
        out_bbox[1] = static_cast<double>(ymin) * kMmToMeters;
        out_bbox[2] = static_cast<double>(zmin) * kMmToMeters;
        out_bbox[3] = static_cast<double>(xmax) * kMmToMeters;
        out_bbox[4] = static_cast<double>(ymax) * kMmToMeters;
        out_bbox[5] = static_cast<double>(zmax) * kMmToMeters;

        int32_t n_faces = 0;
        for (TopExp_Explorer exp(*shape, TopAbs_FACE); exp.More(); exp.Next()) {
            ++n_faces;
        }
        *out_n_faces = n_faces;
        return 0;
    } catch (...) {
        return -99;
    }
}

KF_OCC_API int32_t kf_occ_extract_face_fingerprints(
    uintptr_t shape_ptr,
    int32_t** out_surf_types,
    double** out_props,
    int32_t** out_n_edges,
    int32_t* out_n_faces) {
    if (!out_surf_types || !out_props || !out_n_edges || !out_n_faces) {
        return -1;
    }
    *out_surf_types = nullptr;
    *out_props = nullptr;
    *out_n_edges = nullptr;
    *out_n_faces = 0;
    if (shape_ptr == 0) {
        return -2;
    }
    try {
        const auto* shape = reinterpret_cast<const TopoDS_Shape*>(shape_ptr);
        if (shape->IsNull()) {
            return -3;
        }
        TopTools_IndexedMapOfShape seen;
        for (TopExp_Explorer exp(*shape, TopAbs_FACE); exp.More(); exp.Next()) {
            seen.Add(exp.Current());
        }
        const int n_faces = static_cast<int>(seen.Extent());
        if (n_faces <= 0) {
            return 0;
        }
        std::vector<TopoDS_Face> faces(static_cast<size_t>(n_faces));
        for (int i = 1; i <= n_faces; ++i) {
            faces[static_cast<size_t>(i - 1)] = TopoDS::Face(seen.FindKey(i));
        }

        auto* surf_types = static_cast<int32_t*>(std::malloc(static_cast<size_t>(n_faces) * sizeof(int32_t)));
        auto* props = static_cast<double*>(std::malloc(static_cast<size_t>(n_faces) * 10ULL * sizeof(double)));
        auto* n_edges = static_cast<int32_t*>(std::malloc(static_cast<size_t>(n_faces) * sizeof(int32_t)));
        if (!surf_types || !props || !n_edges) {
            std::free(surf_types);
            std::free(props);
            std::free(n_edges);
            return -4;
        }

#pragma omp parallel for schedule(dynamic, 8)
        for (int i = 0; i < n_faces; ++i) {
            const TopoDS_Face& face = faces[static_cast<size_t>(i)];
            BRepAdaptor_Surface adapt(face, Standard_False);
            surf_types[i] = static_cast<int32_t>(adapt.GetType());

            GProp_GProps gprops;
            BRepGProp::SurfaceProperties(face, gprops);
            const gp_Pnt c = gprops.CentreOfMass();

            Bnd_Box fbox;
            BRepBndLib::Add(face, fbox);
            Standard_Real x0 = 0.0, y0 = 0.0, z0 = 0.0, x1 = 0.0, y1 = 0.0, z1 = 0.0;
            if (!fbox.IsVoid()) {
                fbox.Get(x0, y0, z0, x1, y1, z1);
            }

            const size_t base = static_cast<size_t>(i) * 10ULL;
            props[base + 0] = static_cast<double>(gprops.Mass());
            props[base + 1] = static_cast<double>(c.X());
            props[base + 2] = static_cast<double>(c.Y());
            props[base + 3] = static_cast<double>(c.Z());
            props[base + 4] = static_cast<double>(x0);
            props[base + 5] = static_cast<double>(y0);
            props[base + 6] = static_cast<double>(z0);
            props[base + 7] = static_cast<double>(x1);
            props[base + 8] = static_cast<double>(y1);
            props[base + 9] = static_cast<double>(z1);

            int32_t ec = 0;
            for (TopExp_Explorer eexp(face, TopAbs_EDGE); eexp.More(); eexp.Next()) {
                ++ec;
            }
            n_edges[i] = ec;
        }

        *out_surf_types = surf_types;
        *out_props = props;
        *out_n_edges = n_edges;
        *out_n_faces = n_faces;
        return 0;
    } catch (...) {
        return -99;
    }
}

KF_OCC_API int32_t kf_occ_read_step_bbox_and_faces(
    const char* step_path,
    double out_bbox[6],
    int32_t* out_n_faces) {
    if (!step_path || !out_bbox || !out_n_faces) {
        return -1;
    }
    *out_n_faces = 0;
#ifdef KENFORMA_OCC_HAS_STEP
    try {
        STEPControl_Reader reader;
        const IFSelect_ReturnStatus status = reader.ReadFile(step_path);
        if (status != IFSelect_RetDone) {
            return -2;
        }
        reader.TransferRoots();
        TopoDS_Shape shape = reader.OneShape();
        if (shape.IsNull()) {
            return -3;
        }
        Bnd_Box bbox;
        BRepBndLib::AddOptimal(shape, bbox, Standard_True, Standard_False);
        if (bbox.IsVoid()) {
            return -4;
        }
        Standard_Real xmin = 0.0, ymin = 0.0, zmin = 0.0;
        Standard_Real xmax = 0.0, ymax = 0.0, zmax = 0.0;
        bbox.Get(xmin, ymin, zmin, xmax, ymax, zmax);
        out_bbox[0] = static_cast<double>(xmin) * kMmToMeters;
        out_bbox[1] = static_cast<double>(ymin) * kMmToMeters;
        out_bbox[2] = static_cast<double>(zmin) * kMmToMeters;
        out_bbox[3] = static_cast<double>(xmax) * kMmToMeters;
        out_bbox[4] = static_cast<double>(ymax) * kMmToMeters;
        out_bbox[5] = static_cast<double>(zmax) * kMmToMeters;

        TopTools_IndexedMapOfShape seen;
        for (TopExp_Explorer exp(shape, TopAbs_FACE); exp.More(); exp.Next()) {
            seen.Add(exp.Current());
        }
        *out_n_faces = static_cast<int32_t>(seen.Extent());
        return 0;
    } catch (...) {
        return -99;
    }
#else
    return -10;
#endif
}

KF_OCC_API int32_t kf_occ_mass_props_batch(
    int32_t n_shapes,
    const uintptr_t* shape_ptrs,
    double* out_volume,
    double* out_area,
    double* out_cog,
    double* out_inertia,
    int32_t* out_status
) {
    if (n_shapes < 0) {
        return -1;
    }
    if (n_shapes == 0) {
        return 0;
    }
    if (!shape_ptrs || !out_volume || !out_area || !out_cog || !out_inertia || !out_status) {
        return -2;
    }

    #pragma omp parallel for schedule(dynamic)
    for (int i = 0; i < n_shapes; ++i) {
        out_volume[i] = 0.0;
        out_area[i] = 0.0;
        out_cog[3 * i + 0] = 0.0;
        out_cog[3 * i + 1] = 0.0;
        out_cog[3 * i + 2] = 0.0;
        for (int k = 0; k < 9; ++k) {
            out_inertia[9 * i + k] = 0.0;
        }
        out_status[i] = -1;

        const uintptr_t raw = shape_ptrs[i];
        if (raw == 0) {
            out_status[i] = -1;
            continue;
        }
        try {
            const TopoDS_Shape* shape = reinterpret_cast<const TopoDS_Shape*>(raw);
            if (!shape || shape->IsNull()) {
                out_status[i] = -1;
                continue;
            }
            GProp_GProps vprops;
            BRepGProp::VolumeProperties(*shape, vprops);
            GProp_GProps sprops;
            BRepGProp::SurfaceProperties(*shape, sprops);

            out_volume[i] = static_cast<double>(vprops.Mass());
            out_area[i] = static_cast<double>(sprops.Mass());
            const gp_Pnt cog = vprops.CentreOfMass();
            out_cog[3 * i + 0] = static_cast<double>(cog.X());
            out_cog[3 * i + 1] = static_cast<double>(cog.Y());
            out_cog[3 * i + 2] = static_cast<double>(cog.Z());
            const gp_Mat mat = vprops.MatrixOfInertia();
            for (int r = 0; r < 3; ++r) {
                for (int c = 0; c < 3; ++c) {
                    out_inertia[9 * i + r * 3 + c] = static_cast<double>(mat.Value(r + 1, c + 1));
                }
            }
            out_status[i] = 0;
        } catch (const Standard_Failure&) {
            out_status[i] = -2;
        } catch (const std::exception&) {
            out_status[i] = -3;
        } catch (...) {
            out_status[i] = -4;
        }
    }
    return 0;
}

KF_OCC_API int32_t kf_occ_min_distance_batch(
    int32_t n_pairs,
    const uintptr_t* shape_a_ptrs,
    const uintptr_t* shape_b_ptrs,
    double* out_dist,
    double* out_pt_a,
    double* out_pt_b,
    int32_t* out_status
) {
    if (n_pairs < 0) {
        return -1;
    }
    if (n_pairs == 0) {
        return 0;
    }
    if (!shape_a_ptrs || !shape_b_ptrs || !out_dist || !out_pt_a || !out_pt_b || !out_status) {
        return -2;
    }

    #pragma omp parallel for schedule(dynamic)
    for (int i = 0; i < n_pairs; ++i) {
        out_dist[i] = 0.0;
        for (int k = 0; k < 3; ++k) {
            out_pt_a[3 * i + k] = 0.0;
            out_pt_b[3 * i + k] = 0.0;
        }
        out_status[i] = -1;

        const uintptr_t raw_a = shape_a_ptrs[i];
        const uintptr_t raw_b = shape_b_ptrs[i];
        if (raw_a == 0 || raw_b == 0) {
            out_status[i] = -1;
            continue;
        }
        try {
            const TopoDS_Shape* shape_a = reinterpret_cast<const TopoDS_Shape*>(raw_a);
            const TopoDS_Shape* shape_b = reinterpret_cast<const TopoDS_Shape*>(raw_b);
            if (!shape_a || !shape_b || shape_a->IsNull() || shape_b->IsNull()) {
                out_status[i] = -1;
                continue;
            }
            BRepExtrema_DistShapeShape ext(*shape_a, *shape_b);
            ext.Perform();
            if (!ext.IsDone() || ext.NbSolution() < 1) {
                out_status[i] = -5;
                continue;
            }
            out_dist[i] = static_cast<double>(ext.Value());
            const gp_Pnt pa = ext.PointOnShape1(1);
            const gp_Pnt pb = ext.PointOnShape2(1);
            out_pt_a[3 * i + 0] = static_cast<double>(pa.X());
            out_pt_a[3 * i + 1] = static_cast<double>(pa.Y());
            out_pt_a[3 * i + 2] = static_cast<double>(pa.Z());
            out_pt_b[3 * i + 0] = static_cast<double>(pb.X());
            out_pt_b[3 * i + 1] = static_cast<double>(pb.Y());
            out_pt_b[3 * i + 2] = static_cast<double>(pb.Z());
            out_status[i] = 0;
        } catch (const Standard_Failure&) {
            out_status[i] = -2;
        } catch (const std::exception&) {
            out_status[i] = -3;
        } catch (...) {
            out_status[i] = -4;
        }
    }
    return 0;
}

KF_OCC_API void kf_occ_free_buffer(void* ptr) {
    std::free(ptr);
}

}  // extern "C"
