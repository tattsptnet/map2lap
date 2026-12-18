"""Static bolt-ons in the stock E30 model frame. Preserve the car's animated and skinned nodes."""
import functools
from pathlib import Path
import shutil
import struct

import numpy as np
from PIL import Image

from app import garagephysics, modeldata, paths
from app.racecarassets import _header, _stamp
from track import kn5, textures

ASSETS = Path(paths.ROOT, "assets/garage")


@functools.lru_cache(maxsize=4)
def model(key):
    """The shipped GLB for a known kit part."""
    if key not in garagephysics.PARTS:
        raise ValueError("Unknown garage part")
    return modeldata.load((ASSETS / (key + ".glb")).read_bytes())


def part_meshes(key, first_material):
    """Build KN5 meshes grouped by GLB material. The GLBs are Y-up, +Z forward."""
    obj = model(key)
    groups = {}
    for instance in obj.instances:
        basis = instance.transform[:3, :3]
        for index in instance.primitives:
            p = obj.primitives[index]
            v = np.zeros(len(p.positions), kn5.VERTEX)
            v["pos"] = p.positions @ basis.T + instance.transform[:3, 3]
            v["normal"] = p.normals @ np.linalg.inv(basis)
            v["normal"] /= np.maximum(1e-9, np.linalg.norm(v["normal"], axis=1, keepdims=True))
            v["uv"] = .5
            v["tangent"][:, 0] = 1
            groups.setdefault(p.material, []).append((v, p.indices))
    nodes = []
    for material, group in groups.items():
        v = np.concatenate([vertices for vertices, _ in group])
        offsets = np.cumsum([0] + [len(vertices) for vertices, _ in group[:-1]])
        indices = np.concatenate([i + off for (_, i), off in zip(group, offsets)]).ravel()
        centre = (v["pos"].min(axis=0) + v["pos"].max(axis=0)) / 2
        radius = np.linalg.norm(v["pos"] - centre, axis=1).max()
        nodes.append(kn5.Node(2, f"M2L_{key}_{material}", 1, visible=1, cast_shadows=1, vertices=v,
                              indices=indices, material=first_material + material, bs_center=centre, bs_radius=radius))
    return nodes


def _finish(key, material):
    """Approximate the GLB finish with AC's specular exponent and a flat DDS swatch. Pure."""
    pbr = material["pbrMetallicRoughness"]
    name = "M2L_" + key + "_" + material["name"]
    colour = tuple(round(255 * (1.055 * c**(1/2.4) - .055)) for c in pbr["baseColorFactor"][:3])
    raw = textures.dds_mipmaps(Image.new("RGB", (4, 4), colour), smallest=1)
    values = dict(ksAmbient=.45, ksDiffuse=.55, ksSpecular=pbr["metallicFactor"],
                  ksSpecularEXP=min(255, 2 / pbr["roughnessFactor"]**4 - 2), ksEmissive=0, ksAlphaRef=0)
    props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0)) for k, v in values.items()]
    return kn5.Material(name, "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, name+".dds")]), (name+".dds", raw)


def append(source, target, keys):
    """Append root children to a staged KN5 without round-tripping the skinned shift boot."""
    _, original = _header(source, _stamp(source))
    materials, images, nodes = list(original), [], []
    for key in keys:
        nodes.extend(part_meshes(key, len(materials)))
        for finish in model(key).materials:
            material, image = _finish(key, finish)
            materials.append(material)
            images.append(image)
    with source.open("rb") as f, target.open("wb") as out:
        kn5._copy_header(f, out, None, materials, images)
        r = kn5.FileReader(f)
        cls, root = r.take("<i"), r.string()
        count, active, matrix = r.take("<i"), r.take("<B"), r.take("<16f")
        if cls != 1 or not np.allclose(np.array(matrix).reshape(4, 4), np.eye(4)):
            raise ValueError("Incompatible E30 model origin")
        out.writelines(kn5.node_bytes(kn5.Node(1, root, active, matrix=matrix), children=count+len(nodes)))
        shutil.copyfileobj(f, out)
        for node in nodes:
            out.writelines(kn5.node_bytes(node))
