"""Export a Highway frontage library in Blender background mode."""
from pathlib import Path

import bpy

ROOT = Path(__file__).resolve().parents[3]
LIBRARIES = {
    "overhead": ("bundle", "crossing", "market", "express"),
    "overpass": ("Gateway", "Cinema", "Works", "Service", "Tanks", "Annex"),
    "shophouses": ("noodles", "radio", "hotel", "pharmacy", "video"),
    "tenements": ("laundry", "flats08", "garage", "flats12", "records"),
    "towers": ("court", "exchange", "relay", "twins"),
}


def join_module(name):
    """Join a shop at its curb, a tunnel bay at its first rib or a span at its midpoint."""
    pieces = [o for o in bpy.data.collections[name].all_objects if o.type == "MESH"]
    bpy.ops.object.select_all(action="DESELECT")
    for piece in pieces:
        piece.select_set(True)
    body = next(o for o in pieces if o.name.endswith(("Beton · Kern", "Podium")))
    bpy.context.view_layer.objects.active = body
    bpy.ops.object.join()
    # In the Blender preview each portal and its roof sit in a separate lane.
    if name in LIBRARIES["overpass"] + LIBRARIES["overhead"]:
        body.location = (0, 0, 0)
        body.rotation_euler = (0, 0, 0)
    body.name = name
    body.data.name = name
    return body


def main():
    """Export a compact model library, leaving the editable source on disk untouched."""
    asset = Path(bpy.data.filepath).stem.removeprefix("song-")
    if not bpy.app.background or asset not in LIBRARIES:
        raise RuntimeError("Run blender -b tools/data/music/song-shophouses.blend -P tools/data/music/export_shophouses.py")
    modules = [join_module(name) for name in LIBRARIES[asset]]
    for obj in modules:
        obj.select_set(True)
    export(asset)
    if asset == "tenements":
        bpy.ops.object.select_all(action="DESELECT")
        for piece in bpy.data.collections["Sodium"].objects:
            piece.location = (0, 0, 0)
            piece.rotation_euler = (0, 0, 0)
            piece.select_set(True)
        export("sodium")


def export(asset):
    """Write the selected library to a self-contained game model."""
    bpy.ops.export_scene.gltf(filepath=str(ROOT/"assets/music"/(asset+".glb")), use_selection=True,
                              export_format="GLB", export_image_format="AUTO", export_animations=False)


if __name__ == "__main__":
    main()
