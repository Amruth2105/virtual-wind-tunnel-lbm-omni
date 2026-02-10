"""
vtk_to_usd.py - Convert FluidX3D VTK output to OpenUSD scenes.

Reads VTK structured grid files (.vti) containing velocity/pressure fields
and generates rich USD scenes with isosurfaces, streamlines, and slice planes.
"""

import os
import glob
import numpy as np
from pathlib import Path

try:
    import vtk
    from vtk.util.numpy_support import vtk_to_numpy
except ImportError:
    raise ImportError("VTK is required. Install with: pip install vtk")

try:
    from pxr import Usd, UsdGeom, UsdShade, Gf, Vt, Sdf
except ImportError:
    raise ImportError("OpenUSD is required. Install with: pip install usd-core")

from .materials import create_colormap_material, apply_vertex_colors, get_colormap_colors


class VTKtoUSDConverter:
    """Convert FluidX3D VTK output files to OpenUSD scenes."""

    def __init__(self, vtk_dir: str, usd_output_path: str, config: dict = None):
        self.vtk_dir = Path(vtk_dir)
        self.usd_output_path = Path(usd_output_path)
        self.config = config or {}

        # Visualization settings from config
        viz = self.config.get('visualization', {})
        self.do_streamlines = viz.get('streamlines', True)
        self.do_isosurfaces = viz.get('isosurfaces', True)
        self.n_streamlines = viz.get('n_streamlines', 50)
        self.q_threshold = viz.get('q_criterion_threshold', 0.001)
        self.colormap_name = viz.get('colormap', 'turbo')
        self.slice_planes = viz.get('slice_planes', ['xz_mid'])

    def find_vtk_files(self, pattern: str = "u-*.vtk") -> list:
        """Find all VTK velocity field files, sorted by timestep."""
        files = sorted(glob.glob(str(self.vtk_dir / pattern)))
        if not files:
            # Also check for .vti files
            files = sorted(glob.glob(str(self.vtk_dir / "*.vti")))
        if not files:
            # Check in bin/export subdirectory (FluidX3D default)
            files = sorted(glob.glob(str(self.vtk_dir / "**" / "u-*.vtk"), recursive=True))
        return files

    def read_vtk_file(self, filepath: str):
        """Read a VTK file and return the dataset."""
        filepath = str(filepath)
        if filepath.endswith('.vti'):
            reader = vtk.vtkXMLImageDataReader()
        elif filepath.endswith('.vtk'):
            reader = vtk.vtkStructuredGridReader()
            reader.ReadAllVectorsOn()
            reader.ReadAllScalarsOn()
        else:
            # Try generic reader
            reader = vtk.vtkDataSetReader()
            reader.ReadAllVectorsOn()
            reader.ReadAllScalarsOn()

        reader.SetFileName(filepath)
        reader.Update()
        return reader.GetOutput()

    def compute_velocity_magnitude(self, dataset):
        """Add velocity magnitude as a scalar field."""
        calc = vtk.vtkArrayCalculator()
        calc.SetInputData(dataset)
        calc.SetAttributeTypeToPointData()
        
        # Try to find velocity array
        pd = dataset.GetPointData()
        velocity_name = None
        for i in range(pd.GetNumberOfArrays()):
            name = pd.GetArrayName(i)
            arr = pd.GetArray(i)
            if arr and arr.GetNumberOfComponents() == 3:
                velocity_name = name
                break
        
        if velocity_name is None:
            print("  Warning: No 3-component velocity array found in VTK data")
            return dataset, None

        calc.AddVectorArrayName(velocity_name)
        calc.SetFunction(f"mag({velocity_name})")
        calc.SetResultArrayName("velocity_magnitude")
        calc.Update()
        return calc.GetOutput(), velocity_name

    def compute_q_criterion(self, dataset, velocity_name: str):
        """Compute Q-criterion for vortex identification."""
        gradient = vtk.vtkGradientFilter()
        gradient.SetInputData(dataset)
        gradient.SetInputScalars(vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS, velocity_name)
        gradient.SetResultArrayName("VelocityGradient")
        gradient.ComputeQCriterionOn()
        gradient.SetQCriterionArrayName("Q-criterion")
        gradient.Update()
        return gradient.GetOutput()

    def extract_isosurface(self, dataset, field_name: str, iso_value: float):
        """Extract an isosurface as polygonal mesh."""
        contour = vtk.vtkContourFilter()
        contour.SetInputData(dataset)
        pd = dataset.GetPointData()
        
        # Find and set the active scalars
        arr_idx = -1
        for i in range(pd.GetNumberOfArrays()):
            if pd.GetArrayName(i) == field_name:
                arr_idx = i
                break
        
        if arr_idx < 0:
            print(f"  Warning: Array '{field_name}' not found for isosurface")
            return None

        contour.SetInputArrayToProcess(0, 0, 0, 
                                       vtk.vtkDataObject.FIELD_ASSOCIATION_POINTS, 
                                       field_name)
        contour.SetValue(0, iso_value)
        contour.Update()

        output = contour.GetOutput()
        if output.GetNumberOfPoints() == 0:
            print(f"  Warning: No isosurface generated at value {iso_value}")
            return None

        # Compute normals for nice rendering
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(output)
        normals.ComputePointNormalsOn()
        normals.Update()
        return normals.GetOutput()

    def generate_streamlines(self, dataset, velocity_name: str, n_lines: int = 50):
        """Generate streamlines from velocity field."""
        # Create seed points in a plane perpendicular to flow
        bounds = dataset.GetBounds()
        x_min, x_max = bounds[0], bounds[1]
        y_min, y_max = bounds[2], bounds[3]
        z_min, z_max = bounds[4], bounds[5]

        # Seed at ~30% into domain (upstream of model)
        seed_y = y_min + 0.3 * (y_max - y_min)

        seed = vtk.vtkPointSource()
        seed.SetCenter((x_min + x_max) / 2, seed_y, (z_min + z_max) / 2)
        seed.SetRadius(min(x_max - x_min, z_max - z_min) * 0.3)
        seed.SetNumberOfPoints(n_lines)
        seed.Update()

        # Set active vectors
        dataset.GetPointData().SetActiveVectors(velocity_name)

        streamer = vtk.vtkStreamTracer()
        streamer.SetInputData(dataset)
        streamer.SetSourceConnection(seed.GetOutputPort())
        streamer.SetMaximumPropagation(2.0 * (y_max - y_min))
        streamer.SetIntegrationDirectionToForward()
        streamer.SetIntegratorTypeToRungeKutta45()
        streamer.SetInitialIntegrationStep(0.5)
        streamer.Update()

        output = streamer.GetOutput()
        if output.GetNumberOfPoints() == 0:
            print("  Warning: No streamlines generated")
            return None
        return output

    def extract_slice(self, dataset, plane_type: str):
        """Extract a 2D slice plane from the dataset."""
        bounds = dataset.GetBounds()
        center = [(bounds[0] + bounds[1]) / 2,
                  (bounds[2] + bounds[3]) / 2,
                  (bounds[4] + bounds[5]) / 2]

        plane = vtk.vtkPlane()
        plane.SetOrigin(*center)

        if plane_type == "xy_mid":
            plane.SetNormal(0, 0, 1)
        elif plane_type == "xz_mid":
            plane.SetNormal(0, 1, 0)
        elif plane_type == "yz_mid":
            plane.SetNormal(1, 0, 0)
        else:
            print(f"  Warning: Unknown slice plane type: {plane_type}")
            return None

        cutter = vtk.vtkCutter()
        cutter.SetInputData(dataset)
        cutter.SetCutFunction(plane)
        cutter.Update()

        output = cutter.GetOutput()
        if output.GetNumberOfPoints() == 0:
            print(f"  Warning: Empty slice for {plane_type}")
            return None
        return output

    def polydata_to_usd_mesh(self, stage, path: str, polydata, color_array_name: str = None):
        """Convert VTK polydata to a UsdGeomMesh prim."""
        mesh_prim = UsdGeom.Mesh.Define(stage, path)

        # Extract points
        points = polydata.GetPoints()
        n_points = points.GetNumberOfPoints()
        point_array = []
        for i in range(n_points):
            p = points.GetPoint(i)
            point_array.append(Gf.Vec3f(p[0], p[1], p[2]))
        mesh_prim.GetPointsAttr().Set(Vt.Vec3fArray(point_array))

        # Extract faces
        face_counts = []
        face_indices = []
        polys = polydata.GetPolys()
        polys.InitTraversal()
        id_list = vtk.vtkIdList()
        while polys.GetNextCell(id_list):
            n_ids = id_list.GetNumberOfIds()
            face_counts.append(n_ids)
            for j in range(n_ids):
                face_indices.append(id_list.GetId(j))

        mesh_prim.GetFaceVertexCountsAttr().Set(Vt.IntArray(face_counts))
        mesh_prim.GetFaceVertexIndicesAttr().Set(Vt.IntArray(face_indices))

        # Apply vertex colors if available
        if color_array_name:
            pd = polydata.GetPointData()
            color_arr = pd.GetArray(color_array_name)
            if color_arr:
                scalars = vtk_to_numpy(color_arr)
                if scalars.ndim == 1:
                    # Map scalar to colormap
                    colors = get_colormap_colors(scalars, self.colormap_name)
                    apply_vertex_colors(mesh_prim, colors)

        # Set normals if available
        normals_arr = polydata.GetPointData().GetNormals()
        if normals_arr:
            normals_np = vtk_to_numpy(normals_arr)
            normal_array = [Gf.Vec3f(n[0], n[1], n[2]) for n in normals_np]
            mesh_prim.GetNormalsAttr().Set(Vt.Vec3fArray(normal_array))
            mesh_prim.SetNormalsInterpolation(UsdGeom.Tokens.vertex)

        return mesh_prim

    def streamlines_to_usd_curves(self, stage, path: str, polydata):
        """Convert VTK streamlines to UsdGeomBasisCurves."""
        curves_prim = UsdGeom.BasisCurves.Define(stage, path)

        # Extract points and line connectivity
        points = polydata.GetPoints()
        n_points = points.GetNumberOfPoints()
        point_array = [Gf.Vec3f(*points.GetPoint(i)) for i in range(n_points)]
        curves_prim.GetPointsAttr().Set(Vt.Vec3fArray(point_array))

        # Extract curve vertex counts from lines
        lines = polydata.GetLines()
        if lines is None or lines.GetNumberOfCells() == 0:
            return curves_prim

        curve_counts = []
        lines.InitTraversal()
        id_list = vtk.vtkIdList()
        while lines.GetNextCell(id_list):
            curve_counts.append(id_list.GetNumberOfIds())

        curves_prim.GetCurveVertexCountsAttr().Set(Vt.IntArray(curve_counts))
        curves_prim.GetTypeAttr().Set(UsdGeom.Tokens.linear)

        # Set width
        widths = [0.5] * n_points  # thin lines
        curves_prim.GetWidthsAttr().Set(Vt.FloatArray(widths))

        # Color by velocity magnitude if available
        vel_mag = polydata.GetPointData().GetArray("velocity_magnitude")
        if vel_mag:
            scalars = vtk_to_numpy(vel_mag)
            colors = get_colormap_colors(scalars, self.colormap_name)
            apply_vertex_colors(curves_prim, colors)

        return curves_prim

    def convert_single_timestep(self, stage, vtk_filepath: str, 
                                  time_code: float = None, root_path: str = "/FlowViz"):
        """Convert a single VTK file into USD prims under root_path."""
        print(f"  Processing: {os.path.basename(vtk_filepath)}")

        # Read VTK data
        dataset = self.read_vtk_file(vtk_filepath)
        if dataset is None or dataset.GetNumberOfPoints() == 0:
            print(f"  Warning: Empty dataset in {vtk_filepath}")
            return

        # Compute derived fields
        dataset, vel_name = self.compute_velocity_magnitude(dataset)
        if vel_name is None:
            return

        # Q-criterion for vortex identification
        if self.do_isosurfaces:
            try:
                dataset = self.compute_q_criterion(dataset, vel_name)
            except Exception as e:
                print(f"  Warning: Q-criterion computation failed: {e}")

        # --- Isosurfaces ---
        if self.do_isosurfaces:
            try:
                iso_data = self.extract_isosurface(dataset, "Q-criterion", self.q_threshold)
                if iso_data and iso_data.GetNumberOfPoints() > 0:
                    iso_path = f"{root_path}/Isosurfaces/QCriterion"
                    self.polydata_to_usd_mesh(stage, iso_path, iso_data, "velocity_magnitude")
                    print(f"    Isosurface: {iso_data.GetNumberOfPoints()} points")
            except Exception as e:
                print(f"    Isosurface extraction failed: {e}")

        # --- Streamlines ---
        if self.do_streamlines:
            try:
                stream_data = self.generate_streamlines(dataset, vel_name, self.n_streamlines)
                if stream_data and stream_data.GetNumberOfPoints() > 0:
                    stream_path = f"{root_path}/Streamlines"
                    self.streamlines_to_usd_curves(stage, stream_path, stream_data)
                    print(f"    Streamlines: {stream_data.GetNumberOfPoints()} points")
            except Exception as e:
                print(f"    Streamline generation failed: {e}")

        # --- Slice planes ---
        for sp in self.slice_planes:
            try:
                slice_data = self.extract_slice(dataset, sp)
                if slice_data and slice_data.GetNumberOfPoints() > 0:
                    slice_path = f"{root_path}/Slices/{sp}"
                    self.polydata_to_usd_mesh(stage, slice_path, slice_data, "velocity_magnitude")
                    print(f"    Slice {sp}: {slice_data.GetNumberOfPoints()} points")
            except Exception as e:
                print(f"    Slice {sp} extraction failed: {e}")

    def convert_all(self):
        """Convert all VTK files to a single USD scene with time samples."""
        vtk_files = self.find_vtk_files()
        if not vtk_files:
            print(f"No VTK files found in {self.vtk_dir}")
            print("  Looked for: u-*.vtk, *.vti")
            return None

        print(f"Found {len(vtk_files)} VTK files")

        # Create USD stage
        self.usd_output_path.parent.mkdir(parents=True, exist_ok=True)
        stage = Usd.Stage.CreateNew(str(self.usd_output_path))
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(stage, 1.0)

        # Create root xform
        root = UsdGeom.Xform.Define(stage, "/WindTunnel")
        flow_viz = UsdGeom.Xform.Define(stage, "/WindTunnel/FlowViz")

        # Process each timestep
        for i, vtk_file in enumerate(vtk_files):
            print(f"\n[{i+1}/{len(vtk_files)}] Converting timestep...")
            self.convert_single_timestep(stage, vtk_file, 
                                          time_code=float(i),
                                          root_path="/WindTunnel/FlowViz")

        # Save
        stage.GetRootLayer().Save()
        print(f"\nUSD scene saved: {self.usd_output_path}")
        return str(self.usd_output_path)


def convert_vtk_to_usd(vtk_dir: str, usd_path: str, config: dict = None) -> str:
    """Convenience function for VTK to USD conversion."""
    converter = VTKtoUSDConverter(vtk_dir, usd_path, config)
    return converter.convert_all()
