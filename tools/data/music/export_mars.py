"""Export the open Circuit scenery library from its packed Blender source."""
from pathlib import Path

import bpy

# alien.glb already belongs to the pit crew.
ASSETS = {"song-"+key+".blend": key for key in ("mars", "orbital", "wasteland", "ice", "jungle", "rainforest", "ocean", "oceanpass", "lava", "ejecta", "canyon", "glacier", "polar", "aquarium", "canopy", "lavatube")}
ASSETS["song-alien.blend"] = "mycelium"
ASSETS["song-barriers.blend"] = "barriers"
ASSETS["song-runoff.blend"] = "runoff"


def export():
    """Export the open Blender source to the music assets without saving layout changes."""
    asset = ASSETS.get(Path(bpy.data.filepath).name)
    if not bpy.app.background or asset is None:
        raise RuntimeError("Run blender -b tools/data/music/song-mars.blend -P tools/data/music/export_mars.py")
    target = Path(__file__).resolve().parents[3] / "assets/music" / (asset+".glb")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in bpy.context.scene.objects:
        if obj.type == "MESH" and obj.get("module"):
            # The tunnel fittings share one origin at the portal. Landscape props are independent.
            if asset not in ("canyon", "glacier", "aquarium", "canopy", "lavatube"):
                obj.location = (0., 0., 0.)
            if asset == "mycelium" and obj.data.shape_keys:
                # The preview keys stay in Blender. CSP animates the exported rest pose.
                obj.shape_key_clear()
            obj.select_set(True)
    bpy.ops.export_scene.gltf(filepath=str(target), use_selection=True, export_format="GLB",
                              export_apply=asset == "polar", export_extras=asset == "runoff",
                              export_animations=False, export_image_format="AUTO")


if __name__ == "__main__":
    export()
