"""Export local frontage meshes and their packed mask from song-neoncity.blend using Blender -b."""
import json
from pathlib import Path
import sys

import bpy
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "src"))
from track import kn5


def exported_mesh(obj):
    """Read the local Blender mesh and split vertices at UV and normal seams."""
    mesh = obj.data
    mesh.calc_loop_triangles()
    layer = mesh.uv_layers["CityUV"].data
    points = []
    indices = []
    unique = {}
    for triangle in mesh.loop_triangles:
        for index in triangle.loops:
            vertex = mesh.vertices[mesh.loops[index].vertex_index]
            x, y, z = vertex.co
            nx, ny, nz = triangle.normal
            u, v = layer[index].uv
            attrs = ((x, z, -y), (nx, nz, -ny), (u, 1-v))
            if attrs not in unique:
                unique[attrs] = len(points)
                points.append((*attrs, (0, 0, 0)))
            indices.append(unique[attrs])
    vertices = np.asarray(points, dtype=kn5.VERTEX)
    if len(vertices) > 65535:
        raise ValueError(f"{obj.name} exceeds KN5's index range")
    xyz = vertices["pos"]
    midpoint = (xyz.min(axis=0) + xyz.max(axis=0)) / 2
    radius = np.linalg.norm(xyz - midpoint, axis=1).max()
    node = kn5.Node(2, obj.name, 1, visible=1, renderable=1, vertices=vertices,
                    indices=np.asarray(indices, np.uint16), bs_center=tuple(midpoint), bs_radius=radius)
    layout = dict(name=obj.name, width=round(float(np.ptp(xyz[:, 0])), 3), depth=round(float(xyz[:, 2].max()), 3))
    return node, layout


def main():
    folder = ROOT / "assets/music/neoncity"
    folder.mkdir(exist_ok=True, parents=True)
    mask = bpy.data.images["map2lap_neoncity_mask.png"]
    (folder / mask.name).write_bytes(mask.packed_file.data)
    nodes = []
    variants = []
    for obj in sorted(bpy.data.objects, key=lambda o: o.name):
        if obj.type == "MESH" and obj.name.startswith("nocol_nc_"):
            node, layout = exported_mesh(obj)
            nodes.append(node)
            variants.append(layout)
    if not nodes:
        raise ValueError("Open song-neoncity.blend before running the exporter")
    material = kn5.Material("MusicNeonCity", "ksPerPixel", 0, 0, 0, [], [])
    root = kn5.Node(1, "NeonCityModules", 1, matrix=tuple(np.eye(4).ravel()), children=nodes)
    kn5.write(folder / "map2lap_neoncity.kn5", [], [material], root)
    (folder / "layout.json").write_text(json.dumps(variants, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
