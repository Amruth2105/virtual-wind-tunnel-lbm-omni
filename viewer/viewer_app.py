"""
viewer_app.py - Interactive 3D viewer for the virtual wind tunnel.

Uses PyVista to render VTK simulation data with interactive controls
for toggling flow visualization layers, animation playback, and screenshots.
"""

import os
import sys
import glob
from pathlib import Path

try:
    import pyvista as pv
    import numpy as np
except ImportError:
    raise ImportError("PyVista is required. Install with: pip install pyvista")

try:
    import vtk
except ImportError:
    raise ImportError("VTK is required. Install with: pip install vtk")


class WindTunnelViewer:
    """Interactive 3D viewer for wind tunnel simulation results."""

    def __init__(self, vtk_dir: str = None, config: dict = None):
        self.vtk_dir = Path(vtk_dir) if vtk_dir else None
        self.config = config or {}
        self.plotter = None
        self.timesteps = []
        self.current_step = 0
        self.actors = {}
        self.visibility = {
            'streamlines': True,
            'isosurfaces': True,
            'slices': True,
            'tunnel': True,
            'model': True,
        }

        # Visualization config
        viz = self.config.get('visualization', {})
        self.colormap = viz.get('colormap', 'turbo')
        self.n_streamlines = viz.get('n_streamlines', 50)
        self.q_threshold = viz.get('q_criterion_threshold', 0.001)

    def find_vtk_files(self) -> list:
        """Find all VTK velocity files sorted by timestep."""
        if self.vtk_dir is None:
            return []
        
        patterns = ["u-*.vtk", "*.vti", "**/*.vtk"]
        files = []
        for pattern in patterns:
            found = sorted(glob.glob(str(self.vtk_dir / pattern), recursive=True))
            if found:
                files = found
                break
        return files

    def load_vtk_data(self, filepath: str):
        """Load a VTK file as a PyVista dataset."""
        try:
            return pv.read(filepath)
        except Exception as e:
            print(f"Error reading {filepath}: {e}")
            return None

    def compute_flow_viz(self, dataset):
        """Compute flow visualization from a VTK dataset."""
        results = {}

        # Find velocity array
        vel_name = None
        if dataset.point_data:
            for name in dataset.point_data.keys():
                arr = dataset.point_data[name]
                if arr.ndim == 2 and arr.shape[1] == 3:
                    vel_name = name
                    break

        if vel_name is None:
            print("Warning: No velocity vector found")
            return results

        # Velocity magnitude
        vel = dataset.point_data[vel_name]
        vel_mag = np.linalg.norm(vel, axis=1)
        dataset.point_data['velocity_magnitude'] = vel_mag

        # Q-criterion via VTK gradient filter
        try:
            dataset.set_active_scalars(vel_name)
            gradient = dataset.compute_derivative(scalars=vel_name, 
                                                   qcriterion=True,
                                                   faster=True)
            if 'qcriterion' in gradient.point_data:
                dataset.point_data['Q-criterion'] = gradient.point_data['qcriterion']

                # Isosurface
                try:
                    iso = dataset.contour([self.q_threshold], scalars='Q-criterion')
                    if iso.n_points > 0:
                        results['isosurface'] = iso
                except Exception:
                    pass
        except Exception as e:
            print(f"  Q-criterion computation: {e}")

        # Streamlines
        try:
            bounds = dataset.bounds
            x_mid = (bounds[0] + bounds[1]) / 2
            z_mid = (bounds[4] + bounds[5]) / 2
            y_start = bounds[2] + 0.3 * (bounds[3] - bounds[2])

            seed = pv.Disc(center=(x_mid, y_start, z_mid),
                          inner=0,
                          outer=min(bounds[1]-bounds[0], bounds[5]-bounds[4]) * 0.25,
                          normal=(0, 1, 0),
                          r_res=3, c_res=max(self.n_streamlines // 3, 5))

            dataset.set_active_vectors(vel_name)
            streams = dataset.streamlines_from_source(
                seed,
                vectors=vel_name,
                max_time=2.0 * (bounds[3] - bounds[2]),
                integration_direction='forward',
            )
            if streams.n_points > 0:
                results['streamlines'] = streams
        except Exception as e:
            print(f"  Streamline generation: {e}")

        # Slice planes
        slices = {}
        viz_config = self.config.get('visualization', {})
        slice_planes = viz_config.get('slice_planes', ['xz_mid'])
        
        for sp in slice_planes:
            try:
                bounds = dataset.bounds
                center = [(bounds[0]+bounds[1])/2, (bounds[2]+bounds[3])/2, 
                          (bounds[4]+bounds[5])/2]
                if sp == "xz_mid":
                    sl = dataset.slice(normal='y', origin=center)
                elif sp == "xy_mid":
                    sl = dataset.slice(normal='z', origin=center)
                elif sp == "yz_mid":
                    sl = dataset.slice(normal='x', origin=center)
                else:
                    continue
                if sl.n_points > 0:
                    slices[sp] = sl
            except Exception:
                pass
        
        if slices:
            results['slices'] = slices

        return results

    def build_tunnel_geometry(self):
        """Create wind tunnel walls as PyVista objects."""
        geo = self.config.get('geometry', {})
        char_l = geo.get('characteristic_length', 0.1)
        box_scale = geo.get('box_scale', 6.0)
        
        width = char_l * box_scale
        length = char_l * box_scale * 2
        height = char_l * box_scale

        hw, hl, hh = width/2, length/2, height/2
        
        meshes = []
        
        # Floor
        floor = pv.Plane(center=(0, 0, 0), direction=(0, 0, 1),
                        i_size=width, j_size=length, i_resolution=10, j_resolution=20)
        meshes.append(('floor', floor))
        
        # Bounding box outline
        box = pv.Box(bounds=(-hw, hw, -hl, hl, 0, height))
        edges = box.extract_feature_edges()
        meshes.append(('box_edges', edges))
        
        return meshes

    def launch(self, vtk_file: str = None):
        """Launch the interactive 3D viewer."""

        # Set PyVista theme
        pv.set_plot_theme("dark")

        self.plotter = pv.Plotter(title="Virtual Wind Tunnel", window_size=(1600, 900))
        self.plotter.set_background('#1a1a2e', top='#16213e')

        # Find VTK files
        if vtk_file:
            vtk_files = [vtk_file]
        else:
            vtk_files = self.find_vtk_files()

        if not vtk_files:
            print("No VTK data found. Showing wind tunnel geometry only.")
            # Add tunnel geometry
            tunnel_meshes = self.build_tunnel_geometry()
            for name, mesh in tunnel_meshes:
                if name == 'floor':
                    self.plotter.add_mesh(mesh, color='#2d2d3d', opacity=0.9)
                elif name == 'box_edges':
                    self.plotter.add_mesh(mesh, color='#4a90d9', line_width=2, opacity=0.5)
            
            self.plotter.add_text("Virtual Wind Tunnel\nNo simulation data loaded",
                                 position='upper_left', font_size=12, color='white')
            self.plotter.show()
            return

        # Load first (or only) timestep
        print(f"Loading VTK data: {vtk_files[0]}")
        dataset = self.load_vtk_data(vtk_files[0])
        
        if dataset is None:
            print("Failed to load VTK data")
            return

        print(f"Dataset: {dataset.n_points} points, {dataset.n_cells} cells")
        print(f"Arrays: {list(dataset.point_data.keys())}")

        # Compute flow viz
        print("Computing flow visualization...")
        viz_data = self.compute_flow_viz(dataset)

        # Add tunnel geometry
        tunnel_meshes = self.build_tunnel_geometry()
        for name, mesh in tunnel_meshes:
            if name == 'floor':
                self.plotter.add_mesh(mesh, color='#2d2d3d', opacity=0.9, name='floor')
            elif name == 'box_edges':
                self.plotter.add_mesh(mesh, color='#4a90d9', line_width=2, 
                                     opacity=0.4, name='tunnel_edges')

        # Add isosurfaces
        if 'isosurface' in viz_data:
            iso = viz_data['isosurface']
            color_scalars = 'velocity_magnitude' if 'velocity_magnitude' in iso.point_data else None
            self.plotter.add_mesh(iso, scalars=color_scalars, cmap=self.colormap,
                                opacity=0.7, name='isosurface',
                                scalar_bar_args={'title': 'Velocity [m/s]',
                                                'color': 'white'})
            print(f"  Added isosurface: {iso.n_points} points")

        # Add streamlines
        if 'streamlines' in viz_data:
            streams = viz_data['streamlines']
            color_scalars = 'velocity_magnitude' if 'velocity_magnitude' in streams.point_data else None
            self.plotter.add_mesh(streams, scalars=color_scalars, cmap=self.colormap,
                                line_width=2, opacity=0.85, name='streamlines',
                                scalar_bar_args={'title': 'Velocity [m/s]',
                                                'position_x': 0.85, 'color': 'white'})
            print(f"  Added streamlines: {streams.n_points} points")

        # Add slice planes
        if 'slices' in viz_data:
            for sp_name, sl in viz_data['slices'].items():
                color_scalars = 'velocity_magnitude' if 'velocity_magnitude' in sl.point_data else None
                self.plotter.add_mesh(sl, scalars=color_scalars, cmap=self.colormap,
                                    opacity=0.6, name=f'slice_{sp_name}',
                                    show_scalar_bar=False)
                print(f"  Added slice {sp_name}: {sl.n_points} points")

        # Title and info
        phys = self.config.get('physics', {})
        sim = self.config.get('simulation', {})
        info_text = (f"Virtual Wind Tunnel\n"
                    f"Re = {sim.get('reynolds', 'N/A')}\n"
                    f"U∞ = {phys.get('si_velocity', 'N/A')} m/s")
        self.plotter.add_text(info_text, position='upper_left', font_size=10, 
                             color='white', name='info_text')

        # Add keyboard controls text
        controls = ("Controls:\n"
                   "  Q - Quit\n"
                   "  S - Screenshot\n"
                   "  R - Reset camera\n"
                   "  Mouse - Orbit/Pan/Zoom")
        self.plotter.add_text(controls, position='lower_left', font_size=8,
                             color='#888888', name='controls_text')

        # Screenshot callback
        def take_screenshot():
            output_dir = Path(self.config.get('output', {}).get('usd_dir', 'output/usd'))
            output_dir.mkdir(parents=True, exist_ok=True)
            screenshot_path = str(output_dir / 'screenshot.png')
            self.plotter.screenshot(screenshot_path)
            print(f"Screenshot saved: {screenshot_path}")

        self.plotter.add_key_event('s', take_screenshot)

        # Camera preset
        self.plotter.camera_position = 'xz'
        self.plotter.camera.zoom(0.8)

        print("\nLaunching viewer...")
        self.plotter.show()


def launch_viewer(vtk_dir: str = None, vtk_file: str = None, config: dict = None):
    """Convenience function to launch the viewer."""
    viewer = WindTunnelViewer(vtk_dir=vtk_dir, config=config)
    viewer.launch(vtk_file=vtk_file)
