"""Read-only view of the static models of one locally installed Kunos layout."""
from functools import lru_cache
import hashlib
from pathlib import Path
import struct

import numpy as np

from app import kunostracks, trackview
from track import fastlane, kn5


def _placement(position, rotation):
    """AC model translation and heading in KN5 row-vector coordinates. Pure."""
    if position == rotation == "0,0,0":
        return None
    heading, pitch, roll = np.radians([float(v) for v in rotation.split(",")])
    matrix = np.eye(4)
    for angle, i, j in ((roll, 0, 1), (pitch, 1, 2), (heading, 2, 0)):
        c, s = np.cos(angle), np.sin(angle)
        matrix[:, [i, j]] = matrix[:, [i, j]] @ np.array([[c, s], [-s, c]])
    matrix[3, :3] = [float(v) for v in position.split(",")]
    return matrix


def _route(path):
    """Optional road camera path from this layout's installed AI line."""
    try:
        points, _, _ = fastlane.read_lane(path)
        return points["pos"][:, [0, 2, 1]].tolist()
    except (OSError, fastlane.NoLine):
        return []


@lru_cache(maxsize=2)
def _layout(models, lane, revision):
    """Combine the layout's model indices, keeping geometry and texture bytes in their source files."""
    meshes, materials, textures = [], [], []
    parts, images = [], []
    start = None
    for path, stamp, position, rotation in models:
        scan = kn5.scan(path, rigid_frames=True, model_frame=_placement(position, rotation))
        if start is None:
            start = trackview._start(scan["points"].get(trackview.START))
        for i, mesh in enumerate(scan["meshes"]):
            if mesh["active"] and mesh["renderable"]:
                info = trackview._mesh_info(len(parts), mesh)
                info["material"] += len(materials)
                meshes.append(info)
                parts.append((path, scan, i, stamp))
        materials.extend(trackview._material(m) for m in scan["materials"])
        linear = trackview._linear_images(scan["materials"])
        for i, (name, _, size) in enumerate(scan["textures"]):
            textures.append({"name": name, "size": size, "linear": name in linear})
            images.append((path, scan, i, stamp))
    data = dict(revision=revision, mesh_batch=trackview.BATCH_PARTS, start=start, anchor=None, route=_route(lane),
                objects={}, meshes=meshes, materials=materials, textures=textures)
    return data, parts, images


def asset(ac, name, layout, kind, number, revision):
    """Read an index or numbered part from the selected installed layout at revision."""
    if not kunostracks.entry(ac, name, layout):
        raise trackview.NotOurs(name)
    folder = Path(ac, "content/tracks", name)
    lane = folder / layout / fastlane.FILE
    models = tuple((folder/file, trackview._revision((folder/file).stat()), position, rotation)
                   for file, position, rotation in kunostracks.layout_models(folder, layout))
    # A change in one model can renumber the materials and parts of every model after it.
    key = (models, layout, trackview._revision(lane.stat()) if lane.is_file() else None)
    current = hashlib.sha256(repr(key).encode()).hexdigest()
    if kind and current != revision:
        raise trackview.Unreadable("The installed layout changed. Reopen the 3D view.")
    try:
        data, parts, images = _layout(models, lane, current)
    except (AssertionError, struct.error) as error:
        raise trackview.Unreadable("Could not read the installed layout.") from error
    if not kind:
        return data, "application/json"
    if kind == "texture":
        body = trackview.scanned_texture_bytes(*images[int(number)])
    elif kind == "meshes":
        indices = [int(i) for i in number.split(",")]
        trackview.check_mesh_batch(data["meshes"], indices)
        body = b"".join(trackview.scanned_mesh_bytes(*parts[i]) for i in indices)
    else:
        body = trackview.scanned_mesh_bytes(*parts[int(number)])
    return body, "application/octet-stream"
