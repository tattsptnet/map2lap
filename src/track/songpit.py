"""Fit the authored twenty-garage pit facility and its access roads to a song deck."""
from collections import defaultdict
from functools import lru_cache

import numpy as np

from app import modelmesh
from track import kn5, obj_to_kn5, songpresets, songstructures


# Blender's access roads taper for 63.6 m at both ends of a 192 m block of garages.
GARAGE_END = 96.
ACCESS_END = 159.6
# One garage: a 4.5 m car with more than its own length of room to steer in and out.
BAY = 9.6
# CSP replenishes traffic beyond 400 m. Leave another 400 m behind the start
# for approaching cars, even while the player waits in the pits.
APPROACH = 800.
RUNOUT = songstructures.RUNOUT
# Sample both long end quads at the song's two-metre pitch for traffic and scenery.
APPROACH_STEPS = round(APPROACH/2)
# Beside each mouth the race edge line breaks into ten dashes between eleven gaps of the same length (3.03 m), a gap
# first where the pit asphalt begins and last where the pit wall begins, as a broken edge line marks a slip road.
MOUTH_DASH = (ACCESS_END-GARAGE_END)/21
# The neon edge strip covers this share of the half road from its edge inward: 17 cm on a 6 m half deck.
EDGE_STRIP = .17/6
# The painted lines between the fast lane and the working apron: their middles, in metres out from the race edge,
# and the width of every pit line.
WORKING_LINES = (9.47, 10.03)
LINE_WIDTH = .065
# Keep the stall trim’s diffuse lighting but lift the yellow above cyan, below the magenta rim’s white-out point.
PIT_LIGHT = {"ksAmbient": .45, "ksDiffuse": .65}
PAINT = (2.85, 2.55, .18)
BOX_LIGHT = "music_box_light"
# Ground markings of the garage export painted in it.
PAINT_PARTS = ("Transit chevron", "Entry • directional chevron", "Exit • directional chevron", "Access lettering")


class PitLane:
    """Map metres along the Blender pit straight onto the right edge of the road."""

    access_end = ACCESS_END

    def __init__(self, rows, circuit):
        centre = rows[:, 1]
        self.deck = songstructures.Deck(centre, rows[:, 2]-centre, 0.)
        self.circuit = circuit
        self.origin = 0. if circuit else APPROACH

    def offset(self, stations):
        """Signed metres from the middle garage, including across the lap seam. Pure."""
        x = stations-self.origin
        length = self.deck.distance[-1]
        return (x + length/2) % length - length/2 if self.circuit else x

    def width(self, stations):
        """Additional asphalt past the race edge, tapering to zero at both mouths. Pure."""
        t = np.clip((ACCESS_END-abs(self.offset(stations)))/(ACCESS_END-GARAGE_END), 0., 1.)
        # Back walls end 22.53 m beyond the track edge. Allow a metre behind the garages.
        return 23.5*t*t*(3-2*t)

    def station(self, x):
        """Metres along the deck of authored stations, across the lap seam of a circuit. Pure."""
        at = self.origin+np.asarray(x, float)
        return at % self.deck.distance[-1] if self.circuit else at

    def rim(self, x):
        """Half width of the road at authored stations. Pure."""
        return np.interp(self.station(x), self.deck.distance, self.deck.rim)

    def axes(self, x):
        """Centre of the race edge and local right/up/forward at authored stations. Pure."""
        mid, right, up = self.deck.frame(self.station(x))
        return mid+self.rim(x)[..., None]*right, right, up, np.cross(up, right)

    def mouth_gap(self, stations):
        """Whether the race edge line is open at these deck stations: see MOUTH_DASH. Pure."""
        u = ACCESS_END-abs(self.offset(stations))
        return (u > 0) & (u < ACCESS_END-GARAGE_END) & (np.floor(u/MOUTH_DASH) % 2 == 0)

    def mouth_breaks(self):
        """Deck stations where the dashes beside both mouths begin and end, those on the deck only. Pure."""
        u = MOUTH_DASH*np.arange(22)
        at = self.station(np.concatenate((u-ACCESS_END, ACCESS_END-u)))
        return np.unique(at[(at > 0) & (at < self.deck.distance[-1])])

    def points(self, x, height, outward):
        """World positions from station, height and metres right of the race edge. Pure."""
        edge, right, up, _ = self.axes(x)
        return edge + np.asarray(outward)[..., None]*right + np.asarray(height)[..., None]*up

    def bays(self):
        """Position and axes at the painted stops, starting at the marshal’s bay 07. Pure."""
        x = BAY*(np.arange(20)-9.5)
        x = np.roll(x, -6)
        edge, right, _, _ = self.axes(x)
        # Bank changes have a longer lever arm on the apron than on the race line.
        # Fit the vehicle axes to the tyre contact plane at the centre of its bay.
        tangent = self.points(x+1., 0., 12.)-self.points(x-1., 0., 12.)
        up = songstructures._unit(np.cross(right, tangent))
        return zip(edge+12.*right, right, up, np.cross(up, right))


def perimeter_rows(rows, circuit):
    """Sample the straight approach and runout of an open stage at the same two-metre pitch as the song. Pure."""
    if circuit:
        return rows
    return np.concatenate((np.linspace(rows[0], rows[1], APPROACH_STEPS, endpoint=False), rows[1:-2],
                           np.linspace(rows[-2], rows[-1], round(RUNOUT/2)+1)))


def _replaced(asset, name, numbered=True):
    """Whether a part of the Blender export is left out because the build draws it or has no use for it. Pure."""
    if not numbered and name == "Board / PIT 07":
        return True
    # The independent wall module replaces these three pieces in the garage export.
    if asset == "pitlane" and name.startswith(("Pit wall •", "Reflector")):
        return True
    # CSP projects the moving cursor onto the pane using its UVs.
    if asset == "pitwall" and name.startswith("Scanner •"):
        return True
    # Wide flat slabs would cut chords through a turn. The banked PIT surface and the sampled working and mouth
    # lines below replace them and meet the existing road edge: the authored mouth lines began half a metre
    # inside the road and crossed its edge line.
    return name.startswith(("Main ", "Pit transit lane", "Service floor", "Working apron", "Pit working-line",
                            "Entry • transition asphalt", "Exit • transition asphalt",
                            "Entry • continuous edge", "Exit • continuous edge"))


def _on_road(asset, pos):
    """Whether a part of the pit export lies wholly on the race road, past its edge at z = 10 (see _fit). Pure.

    The first entry and the last exit chevron of the export do: painted over the racing line they would only
    distract a driver who stays on the road."""
    return asset == "pitlane" and pos[:, 2].min() > 10.


def _kept(asset, numbered=True):
    """Name and geometry of each part of an export that the build places. Pure."""
    model = songstructures._model(asset)
    for part in modelmesh.geometry(model, {"anchor": [0., 0., 0.], "metres_per_unit": 1.}):
        name = model.document["nodes"][part["node"]]["name"]
        if not (_replaced(asset, name, numbered) or _on_road(asset, part["vertices"]["pos"])):
            yield name, part


@lru_cache(maxsize=5)
def _parts(asset, numbered=True):
    """Read the Blender materials, artwork and fittings, batching solid parts by material."""
    model = songstructures._model(asset)
    mats, recipes = modelmesh.materials(model, asset, PIT_LIGHT)
    textures = [(name, modelmesh.dds(model, recipe)) for name, recipe in recipes.items()]
    for mat, src in zip(mats, model.materials):
        if src["name"] == "E04 / Box light":
            mat.name = BOX_LIGHT
        strength = src.get("extensions", {}).get("KHR_materials_emissive_strength", {}).get("emissiveStrength", 1.)
        # AC night stages have little ambient illumination. Preserve the swatch in shadow.
        glow = .18 + strength*np.array(src.get("emissiveFactor", [0., 0., 0.]))
        mat.props.append(("ksEmissive", 0., (0., 0.), tuple(glow), (0., 0., 0., 0.)))
    groups = defaultdict(list)
    for name, part in _kept(asset, numbered):
        # The garage export faces a left-hand pit lane. Counter-reflect
        # each lettering mesh locally so the side swap keeps its text legible.
        if asset == "pitlane" and name.startswith(("Access lettering", "Bay number", "Section letter")):
            axis = 2 if name.startswith("Access lettering") else 0
            coord = part["vertices"]["pos"][:, axis]
            coord[:] = coord.max()+coord.min()-coord
            part["vertices"]["normal"][:, axis] *= -1
            part["faces"] = part["faces"][:, ::-1]
        role = part["material"]
        if name.startswith(PAINT_PARTS):
            role = "paint"
            if "chevron" in name:
                # One pulse draw for the entire lane. U holds the arrow's station before
                # bending around the seam, so all its vertices brighten together.
                role = "arrows"
                vertices = part["vertices"]
                x = vertices["pos"][:, 0]
                vertices["uv"][:, 0] = (x.min()+x.max())/2
        groups[role].append(part)
    result = []
    for material, group in groups.items():
        vertices = np.concatenate([p["vertices"] for p in group])
        starts = np.cumsum([0]+[len(p["vertices"]) for p in group[:-1]])
        faces = np.concatenate([p["faces"]+i for p, i in zip(group, starts)])
        result.append((material, vertices, faces))
    return mats, textures, result


def _fit(pit, asset, first_material, numbered=True, paint=None):
    """Place a Blender export on the road and preserve the original surface normals.

    paint: the material of the ground markings in PAINT_PARTS, by default first_material."""
    mats, images, parts = _parts(asset, numbered)
    nodes = []
    label = asset if pit is None else "garage"
    paint = first_material if paint is None else paint
    for material, vertices, faces in parts:
        x, y, z = vertices["pos"].astype(float).T
        nx, ny, nz = vertices["normal"].T
        if pit is None:
            points, normals = vertices["pos"], vertices["normal"]
        else:
            edge, right, up, forward = pit.axes(x)
            # Mirror only the lateral axis. Arrows still point down the lane.
            points = edge + (10.-z)[:, None]*right + y[:, None]*up
            normals = nx[:, None]*forward + ny[:, None]*up - nz[:, None]*right
            faces = faces[:, ::-1]
        index = paint if material in ("paint", "arrows") else first_material+material
        nodes.extend(obj_to_kn5.mesh_nodes(f"nocol_music_{label}_{material}", index,
                     True, points, vertices["uv"], faces, normals=normals))
    return list(mats), list(images), nodes


def _stand_frame(pit, left, right, bounds):
    """Origin and axes for the model bounds beyond the left wall, or None at a close return. Pure."""
    low, high = bounds
    centre, across, _ = pit.deck.frame(pit.station(0.))
    # The collision wall is vertical even at a banked grid. Keep the stand upright
    # and leave a small gap for the wall contact effect at the nearest part of the plinth.
    # Turn the whole stand towards the garages, including the title panel.
    across = -songstructures._unit(across * [1., 0., 1.])
    up = np.array([0., 1., 0.])
    forward = np.cross(up, across)
    axis = np.stack((forward, up, across))
    walls = (np.stack((left, right), axis=1)-centre) @ axis.T
    # Account for wall segments that cross either end of the stand between samples.
    lo = np.minimum(walls[1:], walls[:-1]).min(axis=1)
    hi = np.maximum(walls[1:], walls[:-1]).max(axis=1)
    beside = (lo[:, 0] <= high[0]) & (hi[:, 0] >= low[0])
    local = abs(pit.offset(pit.deck.distance)) <= ACCESS_END
    facing = beside & (local[1:] | local[:-1])
    offset = hi[facing, 2].max() + .28 - low[2]
    if np.any(beside & (hi[:, 2] >= offset+low[2]) & (lo[:, 2] <= offset+high[2])):
        return None
    return centre + offset*across, axis


def grandstand(pit, left, right, first_material):
    """Fit the rigid stand outside the left collision wall, clear of nearby returns."""
    model = songstructures._model("grandstand")
    frame = _stand_frame(pit, left, right, model.bounds)
    if frame is None:
        return [], [], []
    origin, axis = frame
    mats, images, parts = _parts("grandstand")
    nodes = []
    for material, vertices, faces in parts:
        title = model.materials[material]["name"] == "Display"
        role = "title" if title else str(material)
        # Match the jet shader's top-left UV origin. From the pits, driving forward is screen right.
        uv = vertices["uv"]*[1., -1.] if title else vertices["uv"]
        nodes.extend(obj_to_kn5.mesh_nodes("nocol_music_stand_"+role, first_material+material, True,
                     origin+vertices["pos"]@axis, uv, faces, normals=vertices["normal"]@axis))
    return list(mats), list(images), nodes


def _pitwall(pit, first_material):
    """Bend twenty-four 8 m pairs and their transparent faces along the physical divider."""
    mats, images, parts = _parts("pitwall")
    surfaces = songstructures._model("pitwall").materials
    centres = np.arange(-GARAGE_END+4., GARAGE_END, 8.)
    colours = {"H01 / Cyan • signal pane": "cyan", "H02 / Magenta • signal pane": "magenta"}
    nodes = []
    for material, vertices, faces in parts:
        x, y, z = vertices["pos"].T
        nx, ny, nz = vertices["normal"].T
        edge, right, up, forward = pit.axes(centres[:, None]-x)
        # The module pivot sits halfway between the collision faces at 1.45 and 2.05 m.
        points = edge + (1.75-z)[:, None]*right + y[:, None]*up
        normals = -nx[:, None]*forward + ny[:, None]*up - nz[:, None]*right
        polygons = faces + (np.arange(len(centres))*len(x))[:, None, None]
        colour = colours.get(surfaces[material]["name"])
        role = "screen_"+colour if colour else f"body_{material}"
        batch = obj_to_kn5.mesh_nodes("nocol_music_pitwall_"+role, first_material+material, True,
            points.reshape(-1, 3), np.tile(vertices["uv"]*[1., -1.], (len(centres), 1)),
            polygons.reshape(-1, 3), normals=normals.reshape(-1, 3))
        if colour:
            for node in batch:
                node.transparent, node.cast_shadows = 1, 0
        nodes.extend(batch)
    return mats, images, nodes


def write_ai_marshal(path, asset="alien"):
    """Write the local-space board holder that CSP instances at occupied opponent pits."""
    mats, images, nodes = _fit(None, asset, 0, numbered=False)
    surfaces = songstructures._model(asset).materials
    colourable = {"C01 / Celadon skin": "skin", "C02 / Ear folds": "ears"}
    for node in nodes:
        role = colourable.get(surfaces[node.material]["name"])
        if role:
            node.name = "nocol_ai_alien_"+role
    root = kn5.Node(1, "M2L_AI_MARSHAL", 1, matrix=tuple(np.eye(4).ravel()), children=nodes)
    kn5.write(path, images, mats, root)


def _marshal(pit, asset, first_material):
    """Mount the selected board holder at the player's bay."""
    mats, images, marshal = _fit(None, asset, first_material)
    # A complete local model lets CSP move the board holder to AC's actual crew
    # position. If the driver disabled the stock crew, face the driver at bay 07.
    pos, right, up, forward = next(pit.bays())
    look = songstructures._unit(-4.*forward+2.*right)
    mount = np.eye(4)
    mount[:3, :3] = np.cross(up, look), up, look
    mount[3, :3] = pos+4.*forward-2.*right
    return mats, images, [kn5.Node(1, "M2L_PIT_MARSHAL", 1, matrix=tuple(mount.ravel()), children=marshal)]


def _strip(left, right):
    """Triangles of a painted line between two rows of points along it, right the outer one. Pure."""
    points = np.stack((left, right), axis=1).reshape(-1, 3)
    faces = (2*np.arange(len(left)-1)[:, None]+[0,1,2,1,3,2]).reshape(-1, 3)
    return points, faces


def _line(pit, name, x, out, height, paint):
    """Opaque neon paint at stations x, out metres from the race edge at the given height. Pure."""
    points, faces = _strip(pit.points(x, height, out-LINE_WIDTH/2), pit.points(x, height, out+LINE_WIDTH/2))
    uv = np.tile([[0., 0.], [1., 0.]], (len(x), 1))
    return obj_to_kn5.mesh_nodes("nocol_music_"+name, paint, True, points, uv, faces)


def _mouth_lines(pit, paint):
    """Entry and exit lines from below the race edge strip to the inner working line. Pure."""
    t = np.linspace(0., 1., 65)
    ease = t*t*(3-2*t)
    nodes = []
    for sign, name in ((-1, "pit_entry_line"), (1, "pit_exit_line")):
        x = sign*(ACCESS_END-t*(ACCESS_END-GARAGE_END))
        start = -EDGE_STRIP*pit.rim(x)/2
        out = start + (WORKING_LINES[0]-start)*ease
        order = slice(None, None, -sign)
        nodes.extend(_line(pit, name, x[order], out[order], (.026 + .007*t)[order], paint))
    return nodes


def fittings(pit, first_material, preset=songpresets.SPACE, base_material=0, line_material=None):
    """Fit the preset's models around the shared working lines and solid pit divider.

    line_material: the paint of every pit line and of the garage export's ground markings, by default
    base_material."""
    mats, images, nodes = [], [], []
    if preset.garage:
        mats, images, nodes = _fit(pit, preset.garage, first_material, paint=line_material)
        base_material = first_material
    if preset.marshal:
        crew, swatches, mounts = _marshal(pit, preset.marshal, first_material+len(mats))
        mats.extend(crew)
        images.extend(swatches)
        nodes.extend(mounts)
    if preset.garage:
        parts, swatches, panes = _pitwall(pit, first_material+len(mats))
        mats.extend(parts)
        images.extend(swatches)
        nodes.extend(panes)
    x = np.arange(-GARAGE_END, GARAGE_END+1, 2.)
    ring = np.stack([pit.points(x, y, out) for out, y in
                     ((1.45, -.12), (1.45, .94), (2.05, .94), (2.05, -.12))], axis=1)
    first = 4*np.arange(len(x)-1)[:, None]+np.arange(4)
    following = np.roll(first, -1, axis=1)
    sides = np.stack((first, following, following+4, first+4), axis=-1).reshape(-1, 4)
    end = np.arange(4)
    quads = np.vstack((sides, end[::-1], end+4*(len(x)-1)))
    faces = quads[:, [0,1,2,0,2,3]].reshape(-1, 3)
    # AC looks for every surface key anywhere in the name. With PIT beside WALL in it
    # the mesh would match two surfaces, get neither and let cars through.
    wall = obj_to_kn5.mesh_nodes("1WALL_music_lane_divider", base_material, True,
                                ring.reshape(-1, 3), np.zeros((ring.size//3, 2)), faces[:, ::-1])[0]
    wall.renderable = wall.cast_shadows = int(not preset.garage)
    wall.indices = np.concatenate((wall.indices, wall.indices.reshape(-1, 3)[:, ::-1].ravel()))
    nodes.append(wall)
    if line_material is None:
        line_material = base_material
    for i, out in enumerate(WORKING_LINES):
        nodes.extend(_line(pit, f"working_line_{i}", x, np.full(len(x), out), np.full(len(x), .033),
                           line_material))
    if preset.garage:
        nodes.extend(_mouth_lines(pit, line_material))
    return mats, list(dict(images).items()), nodes
