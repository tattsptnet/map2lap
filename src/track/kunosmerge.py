"""A Kunos layout's KN5 files (models_<layout>.ini) as one KN5 the Editor can edit: every mesh in the world's frame under one
root, as our builds write them (trackview.index), names unchanged.

AC reads node names: AC_START_0, AC_PIT_*, AC_TIME_*, AC_POBJECT_* (a cone AC moves as a body around its node's origin),
AC_CREW_* (with LOD children). An AC_* node with children therefore stays a subtree with its world matrix and its children
as they were; a dummy without children (a point) keeps its world matrix. Other dummies (the FBX root, groups) only carry
frames: their meshes are baked into world coordinates and the dummies go.

Textures: a name the files share with equal bytes is one texture; a name with other bytes becomes <stem>~<n><ext> in that
file's materials (Kunos files of one track are made separately: two can each hold their own grass.dds).
"""
import copy
import dataclasses
import hashlib
import os
import shutil
import struct
import tempfile

import numpy as np

from track import kn5

AC = "AC_"
_CHUNK = 16 << 20


def _hash(f, offset, size):
    """SHA-256 of size bytes at offset in the open file f."""
    f.seek(offset)
    h, left = hashlib.sha256(), size
    while left:
        piece = f.read(min(left, _CHUNK))
        h.update(piece)
        left -= len(piece)
    return h.hexdigest()


def _free(name, taken):
    """name, or <stem>~<n><ext> for the first n not in taken. Pure."""
    if name not in taken:
        return name
    stem, ext = os.path.splitext(name)
    n = 1
    while f"{stem}~{n}{ext}" in taken:
        n += 1
    return f"{stem}~{n}{ext}"


def _tables(paths):
    """(textures [(name, path, offset, size)], materials [Material], material offset per file) of the merged file."""
    textures, by_name, materials, offsets = [], {}, [], []
    for path in paths:
        scan = kn5.scan(path)
        renamed = {}
        with open(path, "rb") as f:
            for name, offset, size in scan["textures"]:
                digest = _hash(f, offset, size)
                same = next((n for n in by_name.get(name, ()) if n[1] == digest), None)
                if same:
                    renamed[name] = same[0]
                    continue
                new = _free(name, {t[0] for t in textures})
                by_name.setdefault(name, []).append((new, digest))
                renamed[name] = new
                textures.append((new, path, offset, size))
        offsets.append(len(materials))
        for m in scan["materials"]:
            materials.append(dataclasses.replace(m, maps=[(n, slot, renamed.get(t, t)) for n, slot, t in m.maps]))
    return textures, materials, offsets


def _world(matrix, frame):
    """A node's matrix in the world: its local one, then its parents' frame (KN5 row vectors). Pure."""
    local = np.asarray(matrix, float).reshape(4, 4)
    return local if frame is None else local @ frame


def _bake(node, frame, offset):
    """Mesh node with its vertices in the world's frame and its material numbered in the merged file. Pure."""
    v = np.array(node.vertices, kn5.VERTEX)
    if frame is not None:
        turn = frame[:3, :3]
        v["pos"] = v["pos"] @ turn + frame[3, :3]
        for field in ("normal", "tangent"):
            turned = v[field] @ turn
            length = np.linalg.norm(turned, axis=1, keepdims=True)
            v[field] = np.divide(turned, length, out=turned, where=length > 0)
    center = np.asarray(node.bs_center, float)
    radius = node.bs_radius
    if frame is not None:
        center = center @ frame[:3, :3] + frame[3, :3]
        radius *= float(np.max(np.linalg.norm(frame[:3, :3], axis=1)))
    return dataclasses.replace(node, vertices=v, indices=np.array(node.indices), material=node.material + offset,
                               bs_center=tuple(float(c) for c in center), bs_radius=float(radius), children=[])


def _renumbered(node, offset):
    """A copy of an AC_* subtree with its meshes' materials numbered in the merged file. Pure."""
    out = copy.copy(node)
    if node.cls == 2:
        out.material = node.material + offset
        out.vertices, out.indices = np.array(node.vertices, kn5.VERTEX), np.array(node.indices)
    out.children = [_renumbered(c, offset) for c in node.children]
    return out


def _box(vertices, frame):
    """{"lo", "hi"}: the world bounds of vertices (in frame). Pure."""
    pos = np.asarray(vertices["pos"], float)
    if frame is not None:
        pos = pos @ frame[:3, :3] + frame[3, :3]
    if not len(pos):
        return {"lo": [0.0] * 3, "hi": [0.0] * 3}
    return {"lo": pos.min(0).tolist(), "hi": pos.max(0).tolist()}


def _ac_boxes(node, frame, boxes):
    """Append the world bounds of the meshes in an AC_* subtree, in file order."""
    if node.cls == 1:
        frame = _world(node.matrix, frame)
    else:
        boxes.append({"name": node.name, **_box(node.vertices, frame), "ac": True})
    for c in node.children:
        _ac_boxes(c, frame, boxes)


def _flatten(node, frame, offset, out, boxes):
    """Append the merged file's root children for node under frame: baked meshes, AC_* subtrees, points."""
    if node.cls == 2:
        baked = _bake(node, frame, offset)
        out.append(baked)
        boxes.append({"name": node.name, **_box(baked.vertices, None), "ac": False})
        return
    world = _world(node.matrix, frame)
    if node.name.startswith(AC) and node.children or not node.children:
        kept = _renumbered(node, offset)
        kept.matrix = tuple(float(v) for v in world.ravel())
        out.append(kept)
        for c in node.children:
            _ac_boxes(c, world, boxes)
        return
    for c in node.children:
        _flatten(c, world, offset, out, boxes)


def _copy(f, g, offset, size):
    f.seek(offset)
    left = size
    while left:
        piece = f.read(min(left, _CHUNK))
        g.write(piece)
        left -= len(piece)


def merge(models, out):
    """Write the KN5 out from models [(path of a source KN5, its placement in the layout: a 4×4 row-vector matrix or None)]
    in manifest order. Returns per mesh of out, in its order: {"name", "lo", "hi", "ac"} (world bounds; ac: inside an
    AC_* subtree, which keeps its own frame). Only one source is in memory at a time."""
    textures, materials, offsets = _tables([path for path, _ in models])
    boxes, count = [], 0
    with tempfile.NamedTemporaryFile(dir=os.path.dirname(os.path.abspath(out)), prefix=".kunos_nodes_", delete=False) as nodes:
        try:
            for (path, placement), offset in zip(models, offsets):
                root = kn5.read(path)["root"]
                children = []
                # (the file's root is a dummy like any: its matrix counts, then the placement from models_<layout>.ini)
                _flatten(root, placement, offset, children, boxes)
                for child in children:
                    for piece in kn5.node_bytes(child):
                        nodes.write(piece)
                count += len(children)
            nodes.close()
            _write(out, textures, materials, count, nodes.name)
        finally:
            nodes.close()
            os.unlink(nodes.name)
    return boxes


def _write(out, textures, materials, count, nodes):
    """The merged file: header with the texture bytes copied from their sources, the root, then the written nodes."""
    root = kn5.Node(1, "root", 1, matrix=tuple(np.eye(4).ravel().tolist()))
    with open(out, "wb") as g:
        g.write(b"sc6969" + struct.pack("<ii", 6, 0) + struct.pack("<i", len(textures)))
        for name, path, offset, size in textures:
            encoded = name.encode("utf-8")
            g.write(struct.pack("<ii", 1, len(encoded)) + encoded + struct.pack("<i", size))
            with open(path, "rb") as f:
                _copy(f, g, offset, size)
        for piece in kn5.material_bytes(materials) + kn5.node_bytes(root, children=count):
            g.write(piece)
        with open(nodes, "rb") as f:
            shutil.copyfileobj(f, g, _CHUNK)
