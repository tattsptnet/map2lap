"""Export each Circuit tunnel and its turbine from the corresponding Blender collection."""
from pathlib import Path

import bpy


def export():
    """Move the six collections to their local origins without saving layout changes."""
    if not bpy.app.background or Path(bpy.data.filepath).name != "song-vaults.blend":
        raise RuntimeError("Run blender -b tools/data/music/song-vaults.blend -P tools/data/music/export_vaults.py")
    folder = Path(__file__).resolve().parents[3] / "assets/music"
    for group in bpy.context.scene.collection.children:
        bpy.ops.object.select_all(action="DESELECT")
        materials = set()
        for obj in group.objects:
            if obj.type == "MESH" and obj.get("module"):
                obj.location -= group.instance_offset
                obj.select_set(True)
                materials.update(obj.data.materials)
        for material in materials:
            material.name = material.name.removeprefix(group.name+".")
        bpy.ops.export_scene.gltf(filepath=str(folder / f"vault_{group.name}.glb"), use_selection=True,
                                  export_format="GLB", export_animations=False, export_image_format="AUTO")
        for material in materials:
            material.name = group.name+"."+material.name


if __name__ == "__main__":
    export()
