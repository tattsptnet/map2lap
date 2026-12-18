"""Export the two Circuit luminaires with their placement origins at the centre of the road."""
from pathlib import Path

import bmesh
import bpy


def export():
    """Export the open Blender source without saving any changes to the editable fixtures."""
    if not bpy.app.background or Path(bpy.data.filepath).name != "song-lights.blend":
        raise RuntimeError("Run blender -b tools/data/music/song-lights.blend -P tools/data/music/export_lights.py")
    folder = Path(__file__).resolve().parents[3] / "assets/music"
    for label in ("Wing", "Twin"):
        bpy.ops.object.select_all(action="DESELECT")
        parts = list(bpy.data.collections[label].objects)
        for obj in parts:
            obj.location = (0., 0., 0.)
            # At seven metres overhead the bevels on the individual LED tiles are subpixel.
            # Keep the authored curves and their smooth normals for the swept beam and intakes.
            obj.modifiers.clear()
            mesh = bmesh.new()
            mesh.from_mesh(obj.data)
            # Intake rings have four corners per radial section. Keep alternate sections
            # around the small openings. Dissolving flat faces here would cap the annulus.
            if obj.name.startswith(("Rear intake", "Fan hub", "Impeller ring", "Marker")):
                verts = list(mesh.verts)
                bmesh.ops.weld_verts(mesh, targetmap={v: verts[i-4] for i, v in enumerate(verts) if i//4 % 2})
            else:
                bmesh.ops.dissolve_limit(mesh, angle_limit=.10, verts=list(mesh.verts), edges=list(mesh.edges))
            mesh.to_mesh(obj.data)
            mesh.free()
            obj.data.shade_smooth()
            obj.data.set_sharp_from_angle(angle=.65)
            obj.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        bpy.ops.object.join()
        bpy.ops.export_scene.gltf(filepath=str(folder/f"lamp_{label.lower()}.glb"), use_selection=True,
                                  export_format="GLB", export_animations=False)


if __name__ == "__main__":
    export()
