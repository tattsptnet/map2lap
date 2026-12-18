"""Static far views of the City streets. Batch the visible faces of a neighbourhood into one draw."""
from collections import defaultdict
import json
from pathlib import Path

import numpy as np

from track import kn5


def _outline(node):
    """Retain the silhouette, larger window panes and lightboxes from one shop module. Pure."""
    faces = node.indices.reshape(-1, 3)
    v = node.vertices
    a, b, c = v["pos"][faces].transpose(1, 0, 2)
    area = np.linalg.norm(np.cross(b-a, c-a), axis=1)*.5
    # Beyond 500 m, a metre spans roughly two pixels at a 60-degree vertical FOV in 1080p.
    # Keep bright panels at this size. Small fittings and wires would alias against the sky.
    lit = v["uv"][faces[:, 0], 0] >= 3
    keep = area >= np.where(lit, .5, 5.)
    used, remapped = np.unique(faces[keep].ravel(), return_inverse=True)
    return v[used], remapped


def _street(blocks):
    """Group placements by neighbourhood and assign the tower palettes used at both distances."""
    cells = defaultdict(list)
    last, previous = {}, None
    for i, block in enumerate(blocks):
        x, _, z = block["pos"]
        # A city block per draw limits both overdraw on bends and changes of detail at the far border.
        cells[int(x//160), int(z//160)].append(i)
        if "radius" in block:
            model = block["variant"]
            paint = (int(x//1)+int(z//1)) % 6+1
            while paint in (previous, last.get(model)):
                paint = paint % 6+1
            block["paint"] = previous = last[model] = paint
    return cells.values()


def _place(template, block):
    """World coordinates and atlas coordinates for a distant instance, as in map2lap_neoncity.lua. Pure."""
    v = template.copy()
    axis, back = np.asarray(block["forward"]), np.asarray(block["outward"])
    if back[2]*axis[0] < back[0]*axis[2]:
        axis = -axis
    basis = np.array([axis, [0., 1., 0.], [back[0], 0., back[2]]])
    v["pos"] = v["pos"] @ basis + block["pos"]
    v["normal"] = v["normal"] @ basis
    # U's integer part holds five material roles. Higher bits store the tower palette.
    v["uv"][:, 0] += 8*block.get("paint", 0)
    return v


def _batch(ids, blocks, templates, root):
    """One draw cell, split again before crossing the KN5 vertex limit."""
    count, vertices, indices = 0, [], []
    for at, i in enumerate(ids):
        block = blocks[i]
        v, faces = templates[block["variant"]]
        if count+len(v) > 65535:
            yield from _batch(ids[:at], blocks, templates, root)
            yield from _batch(ids[at:], blocks, templates, root)
            return
        if len(v):
            vertices.append(_place(v, block))
            indices.append(faces+count)
            count += len(v)
    # Include the near meshes too, even a tower top or an overhead wire omitted by the far mesh.
    positions = np.array([blocks[i]["pos"] for i in ids])
    centre = (positions.min(axis=0)+positions.max(axis=0))*.5
    radii = [blocks[i].get("radius", 36) for i in ids]
    radius = np.max(np.linalg.norm(positions-centre, axis=1)+radii)
    group = dict(pos=centre.tolist(), radius=int(np.ceil(radius)), blocks=[i+1 for i in ids])
    if vertices:
        name = f"nocol_skyline_{len(root.children)}"
        root.children.append(kn5.Node(2, name, 1, visible=1, vertices=np.concatenate(vertices),
                                      indices=np.concatenate(indices).astype("<u2"), bs_center=tuple(centre),
                                      bs_radius=group["radius"]))
        group["mesh"] = name
    yield group


def prepare(extension, layout):
    """Bake the installed shop library and its placements into distant cells. No edits to the source files."""
    library = kn5.read(Path(extension, "map2lap_neoncity.kn5"))
    templates = {n.name: _outline(n) for n in kn5.walk_meshes(library["root"])}
    root = kn5.Node(1, "M2L_SKYLINE", 1, matrix=tuple(np.eye(4).ravel()))
    blocks = [b.copy() for b in layout["blocks"]]
    groups = [g for ids in _street(blocks) for g in _batch(ids, blocks, templates, root)]
    model = b"".join(kn5.header_bytes([], library["materials"])+kn5.node_bytes(root))
    scene = dict(layout, blocks=blocks, skyline=groups)
    return {"map2lap_skyline.kn5": model,
            "map2lap_neoncity.json": json.dumps(scene, separators=(",", ":"), allow_nan=False).encode()}
