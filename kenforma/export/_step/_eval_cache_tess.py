"""Persistent B-Rep cache, incremental tessellation & part pose mixin for FeatureEvaluator."""

from __future__ import annotations


class EvalCacheTessMixin:
    def _persistent_cache_key(self, prefix_hashes) -> str:
        """Compute canonical SHA-256 key for ``PersistentBRepDiskCache``."""
        from kenforma.geometry.persistent_brep_cache import compute_cache_key
        return compute_cache_key(
            'evaluator_brep_v1',
            {
                'part': getattr(self._part, 'name', ''),
                'posed': bool(self._posed),
                'prefixes': list(prefix_hashes),
            },
        )

    def _hot_shape_cache(self):
        from collections import OrderedDict
        hot = getattr(self._persistent_cache, '_hot_brep_shapes', None)
        if hot is None:
            hot = OrderedDict()
            try:
                self._persistent_cache._hot_brep_shapes = hot
            except Exception:
                return None
        return hot

    def _load_persistent_brep(self, key: str):
        """Restore a cached solid from ``PersistentBRepDiskCache`` if present."""
        import os
        import tempfile

        try:
            hot = self._hot_shape_cache()
            if hot is not None and key in hot:
                shape, cached_warnings = hot[key]
                hot.move_to_end(key)
                from OCC.Core.BRep import BRep_Builder
                from OCC.Core.TopoDS import TopoDS_Compound

                if hasattr(self._persistent_cache, 'hits'):
                    self._persistent_cache.hits += 1
                builder = BRep_Builder()
                compound = TopoDS_Compound()
                builder.MakeCompound(compound)
                builder.Add(compound, shape)
                for w in cached_warnings:
                    self._warnings.append(str(w))
                return compound, [shape]

            hit = self._persistent_cache.get_bytes(key)
            if hit is None:
                return None
            payload, meta = hit
            from OCC.Core.BRep import BRep_Builder
            from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Shape
            from kenforma.geometry.disk_cache import _bintools

            fd, tmp_path = tempfile.mkstemp(prefix='.kf_pbrep_', suffix='.brep')
            try:
                with os.fdopen(fd, 'wb') as f:
                    f.write(payload)
                shape = TopoDS_Shape()
                if not _bintools().Read(shape, tmp_path):
                    return None
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            warnings_tuple = tuple(str(w) for w in meta.get('warnings', ()))
            if hot is not None:
                hot[key] = (shape, warnings_tuple)
                hot.move_to_end(key)
                while len(hot) > 32:
                    hot.popitem(last=False)
            builder = BRep_Builder()
            compound = TopoDS_Compound()
            builder.MakeCompound(compound)
            builder.Add(compound, shape)
            for w in warnings_tuple:
                self._warnings.append(w)
            return compound, [shape]
        except Exception:
            return None

    def _store_persistent_brep(self, key: str, solid) -> None:
        """Persist a built OCC solid into ``PersistentBRepDiskCache``."""
        import os
        import tempfile

        try:
            hot = self._hot_shape_cache()
            if hot is not None:
                hot[key] = (solid, tuple(str(w) for w in self._warnings))
                hot.move_to_end(key)
                while len(hot) > 32:
                    hot.popitem(last=False)
            from kenforma.geometry.disk_cache import _bintools

            fd, tmp_path = tempfile.mkstemp(prefix='.kf_pbrep_', suffix='.brep')
            os.close(fd)
            try:
                tools = _bintools()
                try:
                    from OCC.Core.BinTools import BinTools_FormatVersion_CURRENT
                    ok = tools.Write(
                        solid, tmp_path, False, False,
                        BinTools_FormatVersion_CURRENT,
                    )
                except TypeError:
                    ok = tools.Write(solid, tmp_path)
                if not ok:
                    return
                with open(tmp_path, 'rb') as f:
                    payload = f.read()
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)
            self._persistent_cache.put_bytes(
                key,
                payload,
                metadata={
                    'part': getattr(self._part, 'name', ''),
                    'warnings': list(self._warnings),
                },
            )
        except Exception:
            return

    def tessellate_solid_incremental(
        self,
        solid,
        *,
        linear_deflection_mm: float = 0.1,
        angular_deflection_rad: float = 0.2,
    ):
        """Tessellate *solid* per-face through :class:`IncrementalTessCache`.

        Unchanged faces reuse cached triangle buffers by content hash; only
        modified or added faces run OCC ``BRepMesh_IncrementalMesh``.
        """
        import numpy as np
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.BRepBndLib import brepbndlib
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepMesh import BRepMesh_IncrementalMesh
        from OCC.Core.GProp import GProp_GProps
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopLoc import TopLoc_Location
        from OCC.Core.TopoDS import topods

        from kenforma.geometry.incremental_tess_cache import (
            FaceMeshBuffer,
            FaceTessSpec,
            IncrementalTessCache,
        )

        if self._tess_cache is None:
            self._tess_cache = IncrementalTessCache()

        specs = []
        faces_by_id = {}
        exp = TopExp_Explorer(solid, TopAbs_FACE)
        idx = 0
        while exp.More():
            face = topods.Face(exp.Current())
            surf = BRepAdaptor_Surface(face)
            stype = str(surf.GetType())
            sp = GProp_GProps()
            brepgprop.SurfaceProperties(face, sp)
            area = round(float(sp.Mass()), 5)
            com = sp.CentreOfMass()
            bb = Bnd_Box()
            brepbndlib.AddOptimal(face, bb, False, False)
            x0, y0, z0, x1, y1, z1 = bb.Get()
            fid = f'face_{idx}'
            faces_by_id[fid] = face
            specs.append(
                FaceTessSpec(
                    face_id=fid,
                    surface_type=stype,
                    geometry_signature={
                        'area': area,
                        'com': [round(float(com.X()), 4), round(float(com.Y()), 4), round(float(com.Z()), 4)],
                        'bbox': [round(float(v), 4) for v in (x0, y0, z0, x1, y1, z1)],
                    },
                    linear_deflection_mm=linear_deflection_mm,
                    angular_deflection_rad=angular_deflection_rad,
                )
            )
            idx += 1
            exp.Next()

        def _tessellate_face(spec: FaceTessSpec, content_hash: str) -> FaceMeshBuffer:
            face = faces_by_id[spec.face_id]
            BRepMesh_IncrementalMesh(
                face,
                spec.linear_deflection_mm,
                False,
                spec.angular_deflection_rad,
                False,
            )
            loc = TopLoc_Location()
            tri = BRep_Tool.Triangulation(face, loc)
            if tri is None or tri.NbNodes() == 0 or tri.NbTriangles() == 0:
                empty_v = np.zeros((0, 3), dtype=np.float32)
                empty_i = np.zeros((0, 3), dtype=np.uint32)
                return FaceMeshBuffer(spec.face_id, content_hash, empty_v, empty_i, empty_v)
            trsf = loc.Transformation()
            n_nodes = tri.NbNodes()
            verts = np.empty((n_nodes, 3), dtype=np.float32)
            for i in range(1, n_nodes + 1):
                p = tri.Node(i).Transformed(trsf)
                verts[i - 1] = (p.X(), p.Y(), p.Z())
            n_tris = tri.NbTriangles()
            indices = np.empty((n_tris, 3), dtype=np.uint32)
            for i in range(1, n_tris + 1):
                n1, n2, n3 = tri.Triangle(i).Get()
                indices[i - 1] = (n1 - 1, n2 - 1, n3 - 1)
            norms = np.zeros_like(verts)
            v0 = verts[indices[:, 0]]
            v1 = verts[indices[:, 1]]
            v2 = verts[indices[:, 2]]
            fn = np.cross(v1 - v0, v2 - v0)
            np.add.at(norms, indices[:, 0], fn)
            np.add.at(norms, indices[:, 1], fn)
            np.add.at(norms, indices[:, 2], fn)
            lens = np.linalg.norm(norms, axis=1, keepdims=True)
            norms = np.divide(norms, np.maximum(lens, 1e-12), dtype=np.float32)
            return FaceMeshBuffer(spec.face_id, content_hash, verts, indices, norms)

        combined = self._tess_cache.rebuild_mesh(specs, _tessellate_face)
        self._last_tess_result = combined
        return combined

    def _apply_part_pose(self, solid):
        """Apply ``Part._pose`` in millimetres. Skip identity / unposed."""
        if solid is None or not getattr(self, '_posed', True):
            return solid
        import numpy as np
        pose = getattr(self._part, '_pose', None)
        if pose is None:
            return solid
        from kenforma.part import require_rigid_pose
        T = require_rigid_pose(pose)
        if np.array_equal(T, np.eye(4)):
            return solid
        from kenforma.geometry.located import locate_shape, gp_trsf_from_si_matrix

        # Deep copy: posed STEP labels, PMI and reimported vertices
        # must match the unposed twin. copy=False leaves a location,
        # writes ITEM_DEFINED_TRANSFORMATION, and drops face names.
        return locate_shape(solid, gp_trsf_from_si_matrix(T), copy=True)
