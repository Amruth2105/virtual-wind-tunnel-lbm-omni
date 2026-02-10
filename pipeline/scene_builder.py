"""
scene_builder.py - Build the wind tunnel USD environment.

Creates the wind tunnel geometry (test section walls, floor, model mount),
cameras, lighting, and composes the flow visualization data into a
complete Omniverse-compatible USD scene.
"""

import math
from pathlib import Path

try:
    from pxr import Usd, UsdGeom, UsdShade, UsdLux, Gf, Vt, Sdf
except ImportError:
    raise ImportError("OpenUSD is required. Install with: pip install usd-core")

from .materials import (create_glass_material, create_metallic_material,
                        create_ground_material, create_flow_viz_material, bind_material)


class WindTunnelSceneBuilder:
    """Build a complete wind tunnel scene in OpenUSD."""

    def __init__(self, config: dict = None):
        self.config = config or {}
        
    def build_scene(self, stage, flow_viz_usd_path: str = None):
        """Build the full wind tunnel scene on the given stage."""
        
        # Set stage metadata
        UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.z)
        UsdGeom.SetStageMetersPerUnit(stage, 1.0)
        stage.SetStartTimeCode(0)
        stage.SetEndTimeCode(100)
        
        # Root transform
        root = UsdGeom.Xform.Define(stage, "/WindTunnel")
        
        # Build scene components
        self._build_tunnel_geometry(stage)
        self._build_floor(stage)
        self._build_model_mount(stage)
        self._build_cameras(stage)
        self._build_lighting(stage)
        self._build_materials(stage)
        
        # Reference flow visualization data if provided
        if flow_viz_usd_path and Path(flow_viz_usd_path).exists():
            self._reference_flow_viz(stage, flow_viz_usd_path)
        
        return stage

    def _build_tunnel_geometry(self, stage):
        """Create the wind tunnel test section as transparent glass walls."""
        tunnel = UsdGeom.Xform.Define(stage, "/WindTunnel/TunnelStructure")
        
        # Get domain size from config or use defaults
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        box_scale = geo.get('box_scale', 6.0)
        
        # Tunnel dimensions (proportional to simulation domain)
        width = char_l * box_scale       # X
        length = char_l * box_scale * 2  # Y (flow direction)
        height = char_l * box_scale      # Z

        hw, hl, hh = width/2, length/2, height/2
        
        # Create 4 glass walls (top, left, right, back) as thin boxes
        wall_thickness = char_l * 0.02
        
        # Top wall
        self._create_box(stage, "/WindTunnel/TunnelStructure/TopWall",
                        center=(0, 0, hh), size=(width, length, wall_thickness))
        
        # Left wall
        self._create_box(stage, "/WindTunnel/TunnelStructure/LeftWall",
                        center=(-hw, 0, hh/2), size=(wall_thickness, length, height))
        
        # Right wall
        self._create_box(stage, "/WindTunnel/TunnelStructure/RightWall",
                        center=(hw, 0, hh/2), size=(wall_thickness, length, height))
        
        # Inlet (upstream) - semi-transparent
        self._create_box(stage, "/WindTunnel/TunnelStructure/Inlet",
                        center=(0, -hl, hh/2), size=(width, wall_thickness, height))
        
        # Contraction cone (simplified as tapered box upstream of test section)
        contraction_length = length * 0.15
        contraction = UsdGeom.Xform.Define(stage, "/WindTunnel/TunnelStructure/Contraction")
        
    def _create_box(self, stage, path: str, center: tuple, size: tuple):
        """Create a box mesh at the given position."""
        cube = UsdGeom.Cube.Define(stage, path)
        
        # Scale to desired size
        sx, sy, sz = size[0]/2, size[1]/2, size[2]/2
        xform = UsdGeom.Xformable(cube)
        xform.AddTranslateOp().Set(Gf.Vec3d(*center))
        xform.AddScaleOp().Set(Gf.Vec3f(sx, sy, sz))
        
        return cube

    def _build_floor(self, stage):
        """Create the tunnel floor with grid markings."""
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        box_scale = geo.get('box_scale', 6.0)
        
        width = char_l * box_scale
        length = char_l * box_scale * 2
        
        floor = UsdGeom.Mesh.Define(stage, "/WindTunnel/Floor")
        
        hw, hl = width/2, length/2
        
        # Floor as a simple quad
        points = Vt.Vec3fArray([
            Gf.Vec3f(-hw, -hl, 0),
            Gf.Vec3f(hw, -hl, 0),
            Gf.Vec3f(hw, hl, 0),
            Gf.Vec3f(-hw, hl, 0),
        ])
        face_counts = Vt.IntArray([4])
        face_indices = Vt.IntArray([0, 1, 2, 3])
        normals = Vt.Vec3fArray([Gf.Vec3f(0, 0, 1)] * 4)
        
        floor.GetPointsAttr().Set(points)
        floor.GetFaceVertexCountsAttr().Set(face_counts)
        floor.GetFaceVertexIndicesAttr().Set(face_indices)
        floor.GetNormalsAttr().Set(normals)
        floor.SetNormalsInterpolation(UsdGeom.Tokens.vertex)
        
        # Grid lines as BasisCurves
        grid_spacing = char_l * 0.5
        grid_points = []
        grid_counts = []
        
        # Lines along Y (flow direction)
        x = -hw
        while x <= hw + 0.001:
            grid_points.extend([Gf.Vec3f(x, -hl, 0.001), Gf.Vec3f(x, hl, 0.001)])
            grid_counts.append(2)
            x += grid_spacing
        
        # Lines along X
        y = -hl
        while y <= hl + 0.001:
            grid_points.extend([Gf.Vec3f(-hw, y, 0.001), Gf.Vec3f(hw, y, 0.001)])
            grid_counts.append(2)
            y += grid_spacing
        
        if grid_points:
            grid = UsdGeom.BasisCurves.Define(stage, "/WindTunnel/Floor/GridLines")
            grid.GetPointsAttr().Set(Vt.Vec3fArray(grid_points))
            grid.GetCurveVertexCountsAttr().Set(Vt.IntArray(grid_counts))
            grid.GetTypeAttr().Set(UsdGeom.Tokens.linear)
            grid.GetWidthsAttr().Set(Vt.FloatArray([0.3] * len(grid_points)))
            grid.GetDisplayColorAttr().Set(Vt.Vec3fArray([Gf.Vec3f(0.3, 0.3, 0.35)]))

    def _build_model_mount(self, stage):
        """Create a sting mount (vertical cylinder) for the test model."""
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        
        # Sting as a thin cylinder from floor to model center
        sting = UsdGeom.Cylinder.Define(stage, "/WindTunnel/ModelMount/Sting")
        sting.GetRadiusAttr().Set(char_l * 0.02)
        sting.GetHeightAttr().Set(char_l * 2)
        sting.GetAxisAttr().Set("Z")
        
        xform = UsdGeom.Xformable(sting)
        xform.AddTranslateOp().Set(Gf.Vec3d(0, 0, char_l))

    def _build_cameras(self, stage):
        """Create camera presets for different viewpoints."""
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        box_scale = geo.get('box_scale', 6.0)
        
        domain = char_l * box_scale
        
        cameras = {
            "IsometricCamera": {
                "pos": (domain * 1.5, -domain * 0.8, domain * 1.2),
                "target": (0, 0, domain * 0.3),
                "focal": 35.0
            },
            "SideCamera": {
                "pos": (domain * 2.5, 0, domain * 0.3),
                "target": (0, 0, domain * 0.3),
                "focal": 50.0
            },
            "TopCamera": {
                "pos": (0, 0, domain * 3),
                "target": (0, 0, 0),
                "focal": 50.0
            },
            "FrontCamera": {
                "pos": (0, -domain * 2.5, domain * 0.3),
                "target": (0, 0, domain * 0.3),
                "focal": 50.0
            },
            "WakeCamera": {
                "pos": (domain * 0.5, domain * 1.5, domain * 0.5),
                "target": (0, domain * 0.5, domain * 0.3),
                "focal": 35.0
            },
        }
        
        cam_root = UsdGeom.Xform.Define(stage, "/WindTunnel/Cameras")
        
        for name, params in cameras.items():
            cam = UsdGeom.Camera.Define(stage, f"/WindTunnel/Cameras/{name}")
            cam.GetFocalLengthAttr().Set(params['focal'])
            cam.GetClippingRangeAttr().Set(Gf.Vec2f(0.01, domain * 50))
            
            # Position camera
            xform = UsdGeom.Xformable(cam)
            xform.AddTranslateOp().Set(Gf.Vec3d(*params['pos']))

    def _build_lighting(self, stage):
        """Create a studio-style 3-point lighting rig."""
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        box_scale = geo.get('box_scale', 6.0)
        domain = char_l * box_scale
        
        lights = UsdGeom.Xform.Define(stage, "/WindTunnel/Lights")
        
        # Dome light for ambient
        dome = UsdLux.DomeLight.Define(stage, "/WindTunnel/Lights/DomeLight")
        dome.GetIntensityAttr().Set(500.0)
        dome.GetColorAttr().Set(Gf.Vec3f(0.9, 0.92, 1.0))
        
        # Key light (main directional)
        key = UsdLux.DistantLight.Define(stage, "/WindTunnel/Lights/KeyLight")
        key.GetIntensityAttr().Set(2500.0)
        key.GetColorAttr().Set(Gf.Vec3f(1.0, 0.98, 0.95))
        key.GetAngleAttr().Set(2.0)
        xform = UsdGeom.Xformable(key)
        xform.AddRotateXYZOp().Set(Gf.Vec3f(-45, 30, 0))
        
        # Fill light (softer, opposite side)
        fill = UsdLux.DistantLight.Define(stage, "/WindTunnel/Lights/FillLight")
        fill.GetIntensityAttr().Set(800.0)
        fill.GetColorAttr().Set(Gf.Vec3f(0.8, 0.85, 1.0))
        fill.GetAngleAttr().Set(5.0)
        xform = UsdGeom.Xformable(fill)
        xform.AddRotateXYZOp().Set(Gf.Vec3f(-30, -60, 0))
        
        # Rim light (backlight for edge definition)
        rim = UsdLux.DistantLight.Define(stage, "/WindTunnel/Lights/RimLight")
        rim.GetIntensityAttr().Set(1500.0)
        rim.GetColorAttr().Set(Gf.Vec3f(1.0, 1.0, 1.0))
        rim.GetAngleAttr().Set(1.0)
        xform = UsdGeom.Xformable(rim)
        xform.AddRotateXYZOp().Set(Gf.Vec3f(-10, 160, 0))

    def _build_materials(self, stage):
        """Create and bind materials to scene elements."""
        mat_root = "/WindTunnel/Materials"
        
        # Glass for tunnel walls
        glass_mat = create_glass_material(stage, f"{mat_root}/Glass")
        for wall_name in ["TopWall", "LeftWall", "RightWall", "Inlet"]:
            wall_path = f"/WindTunnel/TunnelStructure/{wall_name}"
            prim = stage.GetPrimAtPath(wall_path)
            if prim.IsValid():
                bind_material(UsdGeom.Gprim(prim), glass_mat)
        
        # Ground material
        ground_mat = create_ground_material(stage, f"{mat_root}/Ground")
        floor_prim = stage.GetPrimAtPath("/WindTunnel/Floor")
        if floor_prim.IsValid():
            bind_material(UsdGeom.Gprim(floor_prim), ground_mat)
        
        # Metallic for model mount
        metal_mat = create_metallic_material(stage, f"{mat_root}/Metal")
        sting_prim = stage.GetPrimAtPath("/WindTunnel/ModelMount/Sting")
        if sting_prim.IsValid():
            bind_material(UsdGeom.Gprim(sting_prim), metal_mat)
        
        # Flow viz material
        viz_config = self.config.get('visualization', {})
        cmap = viz_config.get('colormap', 'turbo')
        create_flow_viz_material(stage, f"{mat_root}/FlowViz", cmap)

    def _reference_flow_viz(self, stage, flow_viz_usd_path: str):
        """Reference the flow visualization USD file into the scene."""
        flow_ref = UsdGeom.Xform.Define(stage, "/WindTunnel/FlowViz")
        flow_ref.GetPrim().GetReferences().AddReference(flow_viz_usd_path)


def build_wind_tunnel_scene(output_path: str, config: dict = None,
                            flow_viz_usd_path: str = None) -> str:
    """Build a complete wind tunnel USD scene.
    
    Args:
        output_path: Path for the output .usda file
        config: Configuration dictionary
        flow_viz_usd_path: Optional path to flow visualization USD
    
    Returns:
        Path to the saved USD file
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    stage = Usd.Stage.CreateNew(str(output_path))
    
    builder = WindTunnelSceneBuilder(config)
    builder.build_scene(stage, flow_viz_usd_path)
    
    stage.GetRootLayer().Save()
    print(f"Wind tunnel scene saved: {output_path}")
    return str(output_path)
