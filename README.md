# 🌬️ Virtual Wind Tunnel

**FluidX3D × OpenUSD × NVIDIA Omniverse**

A virtual wind tunnel that combines the GPU-accelerated [FluidX3D](https://github.com/ProjectPhysX/FluidX3D) Lattice Boltzmann CFD solver with [OpenUSD](https://openusd.org/) scene description and [NVIDIA Omniverse](https://www.nvidia.com/en-us/omniverse/) compatibility for photorealistic flow visualization.

## Architecture

```
STL Model → FluidX3D (C++/OpenCL) → VTK → Python Pipeline → OpenUSD (.usda)
                                                                  ↓
                                                           PyVista Viewer
                                                           NVIDIA Omniverse
```

## Quick Start

### Prerequisites

- **Python 3.10+**
- **Visual Studio 2022** (Windows) with "Desktop development with C++" workload
- **OpenCL-capable GPU** (NVIDIA, AMD, or Intel)
- **Git**

### 1. Install Python dependencies

```bash
cd virtual_wind_tunnel
pip install -r requirements.txt
```

### 2. Generate FluidX3D setup (from YAML config)

```bash
python run_tunnel.py --generate-only
```

This generates:
- `FluidX3D/src/setup.cpp` — wind tunnel simulation setup
- `FluidX3D/src/defines.hpp` — enabled extensions
- `FluidX3D/stl/sphere.stl` — test geometry (if not present)

### 3. Compile FluidX3D

**Option A — Automated:**
```bash
python run_tunnel.py --compile-only
```

**Option B — Manual (Visual Studio):**
1. Open `FluidX3D/FluidX3D.sln`
2. Set configuration to **Release x64**
3. Build (Ctrl+Shift+B)

### 4. Run the full pipeline

```bash
python run_tunnel.py
```

This runs the simulation → converts VTK → builds USD scene → launches 3D viewer.

### 5. Open in NVIDIA Omniverse

The generated `output/usd/wind_tunnel_scene.usda` can be opened directly in:
- NVIDIA Omniverse USD Composer
- NVIDIA Omniverse Code
- Any USD-compatible application

## CLI Options

| Command | Description |
|---------|-------------|
| `python run_tunnel.py` | Full pipeline |
| `python run_tunnel.py --generate-only` | Only generate C++ setup files |
| `python run_tunnel.py --compile-only` | Generate + compile |
| `python run_tunnel.py --simulate-only` | Generate + compile + simulate |
| `python run_tunnel.py --convert-only` | Only VTK → USD conversion |
| `python run_tunnel.py --view-only` | Only launch 3D viewer |
| `python run_tunnel.py --no-compile --no-simulate` | Skip compile & sim, just convert + view |
| `python run_tunnel.py --config path/to/config.yaml` | Use custom config |

## Configuration

Edit `config/default_config.yaml`:

```yaml
simulation:
  vram_mb: 2000         # GPU VRAM budget
  reynolds: 100000      # Reynolds number
  lattice_velocity: 0.075

geometry:
  stl_file: "my_model.stl"  # place in FluidX3D/stl/
  characteristic_length: 0.1

physics:
  si_velocity: 60.0     # m/s
  si_viscosity: 1.48e-5  # air
  si_density: 1.225

visualization:
  streamlines: true
  isosurfaces: true
  colormap: "turbo"      # turbo, viridis, coolwarm, jet
```

## Project Structure

```
virtual_wind_tunnel/
├── config/default_config.yaml    # Simulation parameters
├── FluidX3D/                     # GPU LBM solver (cloned from GitHub)
│   ├── src/setup.cpp             # Auto-generated wind tunnel setup
│   ├── src/defines.hpp           # Auto-generated extensions config
│   └── stl/                      # Place STL models here
├── pipeline/
│   ├── setup_generator.py        # YAML → C++ code generation
│   ├── vtk_to_usd.py            # VTK → OpenUSD conversion
│   ├── scene_builder.py         # Wind tunnel USD environment
│   └── materials.py             # PBR materials & colormaps
├── viewer/
│   └── viewer_app.py            # PyVista 3D viewer
├── run_tunnel.py                # Main orchestrator
├── output/
│   ├── vtk/                     # FluidX3D VTK output
│   └── usd/                     # Generated USD scenes
└── requirements.txt
```

## Flow Visualization Features

- **Q-criterion isosurfaces** — vortex structure identification
- **Streamlines** — flow path visualization seeded upstream
- **Slice planes** — colored cross-sections (XY, XZ, YZ)
- **Force coefficients** — Cd, Cl, Cs computed each timestep
- **Color maps** — turbo, viridis, coolwarm, jet

## Technologies

| Component | Technology |
|-----------|-----------|
| CFD Solver | [FluidX3D](https://github.com/ProjectPhysX/FluidX3D) — GPU LBM via OpenCL |
| Scene Format | [OpenUSD](https://openusd.org/) — Universal Scene Description |
| Visualization | [NVIDIA Omniverse](https://www.nvidia.com/en-us/omniverse/) + [PyVista](https://pyvista.org/) |
| Pipeline | Python (VTK, usd-core, matplotlib) |

## License

This project integrates FluidX3D which is available under its own license. See [FluidX3D License](https://github.com/ProjectPhysX/FluidX3D/blob/master/LICENSE.md).
