"""
materials.py - USD PBR materials and colormap utilities for the wind tunnel.

Provides colormap generation, vertex color application, and PBR material
definitions (glass, metallic, ground) for the wind tunnel scene.
"""

import numpy as np

try:
    from pxr import Usd, UsdGeom, UsdShade, Gf, Vt, Sdf
except ImportError:
    raise ImportError("OpenUSD is required. Install with: pip install usd-core")

try:
    import matplotlib.pyplot as plt
    import matplotlib.cm as cm
except ImportError:
    raise ImportError("Matplotlib is required. Install with: pip install matplotlib")


def get_colormap_colors(scalars: np.ndarray, colormap_name: str = 'turbo') -> np.ndarray:
    """Map scalar values to RGB colors using a matplotlib colormap.
    
    Args:
        scalars: 1D array of scalar values
        colormap_name: matplotlib colormap name ('turbo', 'viridis', 'coolwarm', 'jet')
    
    Returns:
        Nx3 array of RGB colors in [0, 1] range
    """
    if len(scalars) == 0:
        return np.array([])

    cmap = cm.get_cmap(colormap_name)
    
    # Normalize to [0, 1]
    vmin, vmax = np.nanmin(scalars), np.nanmax(scalars)
    if vmax - vmin < 1e-12:
        normalized = np.zeros_like(scalars)
    else:
        normalized = (scalars - vmin) / (vmax - vmin)
    
    # Get RGBA, keep only RGB
    colors = cmap(normalized)[:, :3]
    return colors.astype(np.float32)


def apply_vertex_colors(geom_prim, colors: np.ndarray):
    """Apply per-vertex colors to a UsdGeom prim via displayColor.
    
    Args:
        geom_prim: UsdGeomMesh or UsdGeomBasisCurves prim
        colors: Nx3 array of RGB colors in [0, 1]
    """
    if colors is None or len(colors) == 0:
        return

    color_array = Vt.Vec3fArray([Gf.Vec3f(float(c[0]), float(c[1]), float(c[2])) for c in colors])

    # Set displayColor with vertex interpolation
    color_attr = geom_prim.GetDisplayColorAttr()
    color_attr.Set(color_array)

    # Set interpolation to vertex
    color_primvar = UsdGeom.PrimvarsAPI(geom_prim).CreatePrimvar(
        "displayColor", Sdf.ValueTypeNames.Color3fArray, UsdGeom.Tokens.vertex)
    color_primvar.Set(color_array)


def create_colormap_material(stage, mat_path: str, base_color: tuple = (0.5, 0.5, 0.8),
                             opacity: float = 1.0, metallic: float = 0.0,
                             roughness: float = 0.5) -> UsdShade.Material:
    """Create a UsdPreviewSurface PBR material.
    
    Args:
        stage: USD stage
        mat_path: Path for the material prim
        base_color: RGB tuple (0-1)
        opacity: 0=transparent, 1=opaque
        metallic: 0=dielectric, 1=metallic
        roughness: 0=mirror, 1=matte
    
    Returns:
        UsdShade.Material prim
    """
    material = UsdShade.Material.Define(stage, mat_path)
    
    shader = UsdShade.Shader.Define(stage, f"{mat_path}/PreviewSurface")
    shader.CreateIdAttr("UsdPreviewSurface")
    
    shader.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(
        Gf.Vec3f(*base_color))
    shader.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(metallic)
    shader.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(roughness)
    shader.CreateInput("opacity", Sdf.ValueTypeNames.Float).Set(opacity)
    
    # For glass-like materials
    if opacity < 1.0:
        shader.CreateInput("ior", Sdf.ValueTypeNames.Float).Set(1.5)
    
    material.CreateSurfaceOutput().ConnectToSource(shader.ConnectableAPI(), "surface")
    
    return material


def create_glass_material(stage, mat_path: str) -> UsdShade.Material:
    """Create a transparent glass material for tunnel walls."""
    return create_colormap_material(
        stage, mat_path,
        base_color=(0.85, 0.92, 0.98),
        opacity=0.12,
        metallic=0.0,
        roughness=0.05
    )


def create_metallic_material(stage, mat_path: str, 
                              color: tuple = (0.7, 0.72, 0.75)) -> UsdShade.Material:
    """Create a metallic material for the test model."""
    return create_colormap_material(
        stage, mat_path,
        base_color=color,
        opacity=1.0,
        metallic=1.0,
        roughness=0.3
    )


def create_ground_material(stage, mat_path: str) -> UsdShade.Material:
    """Create a dark ground material with subtle texture."""
    return create_colormap_material(
        stage, mat_path,
        base_color=(0.15, 0.15, 0.18),
        opacity=1.0,
        metallic=0.0,
        roughness=0.8
    )


def create_flow_viz_material(stage, mat_path: str, 
                              colormap_name: str = 'turbo') -> UsdShade.Material:
    """Create a semi-transparent material for flow visualization surfaces."""
    # Use a mid-range color from the colormap as the base
    cmap = cm.get_cmap(colormap_name)
    base = cmap(0.5)[:3]
    
    return create_colormap_material(
        stage, mat_path,
        base_color=base,
        opacity=0.6,
        metallic=0.1,
        roughness=0.4
    )


def bind_material(prim, material: UsdShade.Material):
    """Bind a material to a prim."""
    UsdShade.MaterialBindingAPI.Apply(prim.GetPrim()).Bind(material)
