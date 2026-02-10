#!/usr/bin/env python3
"""
run_tunnel.py - Main orchestrator for the Virtual Wind Tunnel.

Automates the full pipeline:
  1. Generate FluidX3D setup.cpp / defines.hpp from config
  2. (Optional) Compile FluidX3D
  3. (Optional) Run FluidX3D simulation
  4. Convert VTK output → OpenUSD scene
  5. Build wind tunnel environment scene
  6. Launch 3D viewer

Usage:
  python run_tunnel.py                          # Full pipeline with defaults
  python run_tunnel.py --config my_config.yaml  # Custom config
  python run_tunnel.py --generate-only          # Only generate setup.cpp
  python run_tunnel.py --convert-only           # Only VTK→USD conversion
  python run_tunnel.py --view-only              # Only launch viewer
  python run_tunnel.py --view-only --vtk-file path/to/file.vtk  # View specific VTK
"""

import argparse
import sys
import os
import subprocess
import yaml
from pathlib import Path


def load_config(config_path: str) -> dict:
    """Load YAML config file."""
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


def step_generate_setup(config: dict, project_dir: Path):
    """Step 1: Generate FluidX3D setup.cpp and defines.hpp."""
    print("\n" + "=" * 60)
    print("STEP 1: Generating FluidX3D setup files")
    print("=" * 60)
    
    from pipeline.setup_generator import generate_defines_hpp, generate_setup_cpp, generate_stl_sphere
    
    fluidx3d_dir = project_dir / "FluidX3D"
    src_dir = fluidx3d_dir / "src"
    stl_dir = fluidx3d_dir / "stl"
    stl_dir.mkdir(exist_ok=True)
    
    # Generate defines.hpp
    defines_content = generate_defines_hpp(config)
    defines_path = src_dir / "defines.hpp"
    with open(defines_path, 'w') as f:
        f.write(defines_content)
    print(f"  ✓ Generated: {defines_path}")
    
    # Generate setup.cpp
    setup_content = generate_setup_cpp(config)
    setup_path = src_dir / "setup.cpp"
    with open(setup_path, 'w') as f:
        f.write(setup_content)
    print(f"  ✓ Generated: {setup_path}")
    
    # Generate test STL if needed
    stl_file = config['geometry']['stl_file']
    stl_path = stl_dir / stl_file
    if not stl_path.exists():
        print(f"  Generating test STL: {stl_path}")
        try:
            char_l = config['geometry']['characteristic_length']
            generate_stl_sphere(str(stl_path), radius=char_l / 2.0)
            print(f"  ✓ Generated: {stl_path}")
        except ImportError:
            print("  ⚠ numpy-stl not installed, skipping STL generation")


def step_compile_fluidx3d(project_dir: Path):
    """Step 2: Compile FluidX3D."""
    print("\n" + "=" * 60)
    print("STEP 2: Compiling FluidX3D")
    print("=" * 60)
    
    fluidx3d_dir = project_dir / "FluidX3D"
    
    if sys.platform == 'win32':
        # Try MSBuild
        sln_file = fluidx3d_dir / "FluidX3D.sln"
        if sln_file.exists():
            # Find MSBuild
            msbuild_paths = [
                r"C:\Program Files\Microsoft Visual Studio\2022\Community\MSBuild\Current\Bin\MSBuild.exe",
                r"C:\Program Files\Microsoft Visual Studio\2022\Professional\MSBuild\Current\Bin\MSBuild.exe",
                r"C:\Program Files\Microsoft Visual Studio\2022\Enterprise\MSBuild\Current\Bin\MSBuild.exe",
                r"C:\Program Files (x86)\Microsoft Visual Studio\2019\Community\MSBuild\Current\Bin\MSBuild.exe",
            ]
            
            msbuild = None
            for p in msbuild_paths:
                if os.path.exists(p):
                    msbuild = p
                    break
            
            if msbuild is None:
                # Try finding via vswhere
                try:
                    vswhere = r"C:\Program Files (x86)\Microsoft Visual Studio\Installer\vswhere.exe"
                    if os.path.exists(vswhere):
                        result = subprocess.run([vswhere, "-latest", "-property", "installationPath"],
                                              capture_output=True, text=True)
                        vs_path = result.stdout.strip()
                        msbuild = os.path.join(vs_path, "MSBuild", "Current", "Bin", "MSBuild.exe")
                        if not os.path.exists(msbuild):
                            msbuild = None
                except Exception:
                    pass
            
            if msbuild:
                print(f"  Using MSBuild: {msbuild}")
                cmd = [msbuild, str(sln_file), "/p:Configuration=Release", "/p:Platform=x64",
                       "/m", "/verbosity:minimal"]
                result = subprocess.run(cmd, cwd=str(fluidx3d_dir), capture_output=True, text=True)
                if result.returncode == 0:
                    print("  ✓ FluidX3D compiled successfully")
                    return True
                else:
                    print(f"  ✗ Compilation failed:\n{result.stderr}")
                    return False
            else:
                print("  ⚠ MSBuild not found. Please compile FluidX3D manually:")
                print(f"    1. Open {sln_file} in Visual Studio")
                print(f"    2. Set configuration to Release x64")
                print(f"    3. Build the solution")
                return False
        else:
            print(f"  ✗ Solution file not found: {sln_file}")
            return False
    else:
        # Linux/Mac: use make.sh
        make_script = fluidx3d_dir / "make.sh"
        if make_script.exists():
            subprocess.run(["chmod", "+x", str(make_script)])
            result = subprocess.run(["bash", str(make_script)], cwd=str(fluidx3d_dir),
                                  capture_output=True, text=True)
            if result.returncode == 0:
                print("  ✓ FluidX3D compiled successfully")
                return True
            else:
                print(f"  ✗ Compilation failed:\n{result.stderr}")
                return False
        else:
            print(f"  ✗ make.sh not found: {make_script}")
            return False


def step_run_simulation(project_dir: Path):
    """Step 3: Run the FluidX3D simulation."""
    print("\n" + "=" * 60)
    print("STEP 3: Running FluidX3D simulation")
    print("=" * 60)
    
    fluidx3d_dir = project_dir / "FluidX3D"
    
    if sys.platform == 'win32':
        exe = fluidx3d_dir / "bin" / "FluidX3D.exe"
        if not exe.exists():
            exe = fluidx3d_dir / "x64" / "Release" / "FluidX3D.exe"
    else:
        exe = fluidx3d_dir / "bin" / "FluidX3D"
    
    if not exe.exists():
        print(f"  ✗ FluidX3D executable not found at: {exe}")
        print("    Please compile first (Step 2) or provide the correct path.")
        return False
    
    print(f"  Running: {exe}")
    result = subprocess.run([str(exe)], cwd=str(fluidx3d_dir), capture_output=False)
    
    if result.returncode == 0:
        print("  ✓ Simulation complete")
        return True
    else:
        print(f"  ✗ Simulation failed (return code: {result.returncode})")
        return False


def step_convert_vtk_to_usd(config: dict, project_dir: Path):
    """Step 4: Convert VTK output to OpenUSD."""
    print("\n" + "=" * 60)
    print("STEP 4: Converting VTK → OpenUSD")
    print("=" * 60)
    
    from pipeline.vtk_to_usd import VTKtoUSDConverter
    
    output_cfg = config.get('output', {})
    vtk_dir = project_dir / output_cfg.get('vtk_dir', 'output/vtk')
    
    # FluidX3D exports to bin/export by default
    fluidx3d_export = project_dir / "FluidX3D" / "bin" / "export"
    if fluidx3d_export.exists() and not vtk_dir.exists():
        vtk_dir = fluidx3d_export
    
    usd_dir = project_dir / output_cfg.get('usd_dir', 'output/usd')
    usd_dir.mkdir(parents=True, exist_ok=True)
    
    # Flow viz USD (intermediate)
    flow_usd = usd_dir / "flow_viz.usda"
    
    converter = VTKtoUSDConverter(str(vtk_dir), str(flow_usd), config)
    result = converter.convert_all()
    
    if result:
        print(f"  ✓ Flow visualization USD: {flow_usd}")
    else:
        print("  ⚠ No VTK files found for conversion")
    
    return result


def step_build_scene(config: dict, project_dir: Path, flow_viz_usd: str = None):
    """Step 5: Build the complete wind tunnel USD scene."""
    print("\n" + "=" * 60)
    print("STEP 5: Building wind tunnel scene")
    print("=" * 60)
    
    from pipeline.scene_builder import build_wind_tunnel_scene
    
    output_cfg = config.get('output', {})
    usd_dir = project_dir / output_cfg.get('usd_dir', 'output/usd')
    usd_filename = output_cfg.get('usd_filename', 'wind_tunnel_scene.usda')
    usd_path = usd_dir / usd_filename
    
    result = build_wind_tunnel_scene(str(usd_path), config, flow_viz_usd)
    print(f"  ✓ Wind tunnel scene: {usd_path}")
    
    return result


def step_launch_viewer(config: dict, project_dir: Path, vtk_file: str = None):
    """Step 6: Launch the 3D viewer."""
    print("\n" + "=" * 60)
    print("STEP 6: Launching 3D Viewer")
    print("=" * 60)
    
    from viewer.viewer_app import WindTunnelViewer
    
    output_cfg = config.get('output', {})
    vtk_dir = project_dir / output_cfg.get('vtk_dir', 'output/vtk')
    
    # Try FluidX3D's default export location
    fluidx3d_export = project_dir / "FluidX3D" / "bin" / "export"
    if fluidx3d_export.exists() and not vtk_dir.exists():
        vtk_dir = fluidx3d_export
    
    viewer = WindTunnelViewer(vtk_dir=str(vtk_dir), config=config)
    viewer.launch(vtk_file=vtk_file)


def main():
    parser = argparse.ArgumentParser(description="Virtual Wind Tunnel - FluidX3D + OpenUSD")
    parser.add_argument('--config', type=str, default=None,
                       help='Path to config YAML (default: config/default_config.yaml)')
    parser.add_argument('--generate-only', action='store_true',
                       help='Only generate setup.cpp and defines.hpp')
    parser.add_argument('--compile-only', action='store_true',
                       help='Generate + compile FluidX3D')
    parser.add_argument('--simulate-only', action='store_true',
                       help='Generate + compile + run simulation')
    parser.add_argument('--convert-only', action='store_true',
                       help='Only convert existing VTK → USD')
    parser.add_argument('--view-only', action='store_true',
                       help='Only launch the 3D viewer')
    parser.add_argument('--vtk-file', type=str, default=None,
                       help='Specific VTK file to view')
    parser.add_argument('--no-viewer', action='store_true',
                       help='Skip launching the viewer')
    parser.add_argument('--no-compile', action='store_true',
                       help='Skip compilation step')
    parser.add_argument('--no-simulate', action='store_true',
                       help='Skip simulation step')
    
    args = parser.parse_args()
    
    # Project directory
    project_dir = Path(__file__).parent.resolve()
    
    # Load config
    config_path = args.config or str(project_dir / "config" / "default_config.yaml")
    print(f"Configuration: {config_path}")
    config = load_config(config_path)
    
    print("\n" + "╔" + "═" * 58 + "╗")
    print("║" + "  VIRTUAL WIND TUNNEL — FluidX3D + OpenUSD + Omniverse  ".center(58) + "║")
    print("╚" + "═" * 58 + "╝")

    # Determine which steps to run
    if args.view_only:
        step_launch_viewer(config, project_dir, args.vtk_file)
        return
    
    if args.convert_only:
        flow_usd = step_convert_vtk_to_usd(config, project_dir)
        step_build_scene(config, project_dir, flow_usd)
        return

    # Full pipeline
    # Step 1: Generate setup
    step_generate_setup(config, project_dir)
    if args.generate_only:
        return
    
    # Step 2: Compile
    if not args.no_compile:
        compiled = step_compile_fluidx3d(project_dir)
        if not compiled:
            print("\n⚠  Compilation step failed or skipped.")
            print("   You can compile manually and re-run with --no-compile")
            if args.compile_only:
                return
    
    if args.compile_only:
        return
    
    # Step 3: Simulate
    if not args.no_simulate:
        simulated = step_run_simulation(project_dir)
        if not simulated:
            print("\n⚠  Simulation step failed or skipped.")
            print("   You can run manually and re-run with --no-simulate")
    
    if args.simulate_only:
        return
    
    # Step 4: Convert VTK → USD
    flow_usd = step_convert_vtk_to_usd(config, project_dir)
    
    # Step 5: Build scene
    step_build_scene(config, project_dir, flow_usd)
    
    # Step 6: Launch viewer
    if not args.no_viewer:
        step_launch_viewer(config, project_dir, args.vtk_file)
    
    print("\n" + "=" * 60)
    print("Pipeline complete! Output files:")
    output_cfg = config.get('output', {})
    usd_dir = project_dir / output_cfg.get('usd_dir', 'output/usd')
    print(f"  USD scene: {usd_dir / output_cfg.get('usd_filename', 'wind_tunnel_scene.usda')}")
    print(f"  → Open in NVIDIA Omniverse for photorealistic rendering")
    print("=" * 60)


if __name__ == "__main__":
    main()
