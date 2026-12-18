"""Bangkok apartments and parking decks over the City's existing tunnel shell."""
from functools import lru_cache
import io
import random

import numpy as np
from PIL import Image

from track import obj_to_kn5, songstructures, textures


# One sheet shared by the dull concrete, occupied rooms and illuminated advertising.
PAINT = {"concrete": (1.04, 1.18, 1.68), "windows": (2.35, 2.13, 1.95), "neon": (3.3, 3., 3.25)}
SHEET = "music_underpass.dds"


@lru_cache(maxsize=1)
def _modules():
    """Read the Blender bays with the first rib at the origin and -Z into the tunnel."""
    model = songstructures._model("overpass")
    image, = model.images
    parts = {}
    for instance in model.instances:
        name = model.document["nodes"][instance.node]["name"]
        meshes = [model.primitives[i] for i in instance.primitives]
        parts[name] = {model.materials[m.material]["name"]: m for m in meshes}
    return parts, textures.dds_mipmaps(Image.open(io.BytesIO(image)))


def _fit(deck, xyz, start, end, number):
    """Fit one 18 m bay to two ribs. Decreasing stations face the exit back out. Pure."""
    x, y, z = xyz.astype(float).T
    direction = np.sign(end-start)
    at = start-z*(end-start)/18.
    centre, right, up = deck.frame(at)
    extra = np.interp(at, deck.distance, deck.extra_width)
    # The arch matches the tunnel's +/-3 m centre strip. Above the service walk the
    # parking deck takes the width change between the two 8 m sockets for the towers.
    lower = y < 8.5
    across = direction*(x + extra*np.clip(x/np.where(lower, 3., 8.), -1., 1.))
    # Continue horizontally beyond the shell. Carrying the bank another 12 m
    # would push the outer pipe supports up through the level service walkway.
    horizontal = songstructures._unit(right*[1., 0., 1.])
    edge = extra + 8.4
    banked = np.clip(across, -edge, edge)
    points = centre + banked[:, None]*right + y[:, None]*up + (across-banked)[:, None]*horizontal
    # Keep upper floors plumb, lifting the podium above the high edge of the bank.
    # The shell reaches 2.4 m past the driving edge at the portal.
    rise = abs(right[:, 1])*edge
    # Vary apartment heights above the maintenance walk without scaling the tunnel.
    height = y + rise + (number % 3 - 1)*.12*np.maximum(0., y-11.)
    upper = centre + across[:, None]*horizontal
    upper[:, 1] += height
    return np.where(lower[:, None], points, upper)


def _bays(stations, first, last, number):
    """Face different buildings out at the two portals and vary roof equipment between them. Pure."""
    gates = ("Gateway", "Cinema", "Works")
    yield gates[number % len(gates)], stations[first], stations[first+1]
    # Shuffle each group of three so every long roof gets all silhouettes,
    # with at most a pair of matching bays across group boundaries.
    roofs = ["Service", "Tanks", "Annex"]
    rng = random.Random(f"{first}/{last}")
    for i in range(first+1, last-1):
        index = (i-first-1) % len(roofs)
        if index == 0:
            rng.shuffle(roofs)
        yield roofs[index], stations[i], stations[i+1]
    yield gates[(number-1) % len(gates)], stations[last], stations[last-1]


def build(deck, layout, first_material):
    """Return paint roles, one mipmapped sheet and visual-only meshes at the shared tunnel ribs."""
    stations, spans = layout
    if not spans:
        return [], [], []
    modules, atlas = _modules()
    nodes = []
    for number, (a, b) in enumerate(spans):
        for i, (name, start, end) in enumerate(_bays(stations, a, b, number)):
            for role, part in modules[name].items():
                xyz = _fit(deck, part.positions, start, end, number)
                uv = part.uvs * [1., -1.]
                label = f"nocol_music_underpass_{number}_{i}_{role}"
                material = first_material + list(PAINT).index(role)
                nodes.extend(obj_to_kn5.mesh_nodes(label, material, True, xyz, uv, part.indices))
    for node in nodes:
        node.cast_shadows = 0
    return list(PAINT.items()), [(SHEET, atlas)], nodes
