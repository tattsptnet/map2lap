"""Fit the lamps, tunnel kits and animated turbines to the banked deck."""
from collections import defaultdict
from dataclasses import replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from app import modeldata, modelmesh
from app.paths import ROOT
from track import kn5, obj_to_kn5

# Behind the finish of an open stage: braking from 180 km/h at about 0.8 g.
RUNOUT = 160.


@lru_cache(maxsize=8)
def _model(asset):
    """Load a shipped Blender export from the music assets."""
    return modeldata.load(Path(ROOT, "assets/music", asset + ".glb").read_bytes())


def diffuse_texture(asset, role, name):
    """The embedded diffuse artwork for material role in asset, under its KN5 texture name."""
    model = _model(asset)
    surface = next(m for m in model.materials if m["name"] == role)
    texture = surface["pbrMetallicRoughness"]["baseColorTexture"]["index"]
    return name, model.images[model.document["textures"][texture]["source"]]


@lru_cache(maxsize=8)
def _parts(asset):
    """Read the Blender model in track-local metres, grouped by the exported material names."""
    model = _model(asset)
    pieces = defaultdict(list)
    for part in modelmesh.geometry(model, {"anchor": [0., 0., 0.], "metres_per_unit": 1.}):
        pieces[model.materials[part["material"]]["name"]].append(part)
    result = {}
    for name, group in pieces.items():
        vertices = np.concatenate([p["vertices"] for p in group])
        offsets = np.cumsum([0] + [len(p["vertices"]) for p in group[:-1]])
        faces = np.concatenate([p["faces"] + offset for p, offset in zip(group, offsets)])
        result[name] = vertices, faces
    return result


def _unit(vectors):
    """Unit vectors along the last axis. Pure."""
    return vectors / np.linalg.norm(vectors, axis=-1, keepdims=True)


class Deck:
    """Continuous road frames sampled at the exported deck rows, including the grid and runout."""

    def __init__(self, centre, edge, shoulder_width):
        self.distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(centre, axis=0), axis=1))]
        self.centre = centre
        width = np.linalg.norm(edge, axis=1)
        self.width = width
        self.rim = width + shoulder_width
        # Blender sockets sit beside a 6 m half-deck. Move the mounts out by the
        # width difference and extend only the central span of the roof and ribs.
        self.extra_width = np.round(width-6., 8)
        self.right = _unit(edge)
        self.up = _unit(np.cross(self.right, np.gradient(centre, axis=0)))

    def frame(self, at):
        """Centre, banked right and up axes at distances along the road. Pure."""
        i = np.clip(np.searchsorted(self.distance, at, side="right")-1, 0, len(self.distance)-2)
        t = ((at-self.distance[i])/(self.distance[i+1]-self.distance[i]))[..., None]
        def between(rows):
            return rows[i] + t*(rows[i+1]-rows[i])
        return between(self.centre), _unit(between(self.right)), _unit(between(self.up))


def tunnel_spans(stations, side, finish, clear=True):
    """Inclusive portal indices on gentle stretches, with space for portal frames. Pure."""
    heading = np.unwrap(np.arctan2(side[:, 2], side[:, 0]))
    # Avoid wrapping a blind hairpin. At 100 m radius two successive 18 m ribs turn about ten degrees.
    gentle = np.abs(np.gradient(heading, stations)) < 1/100
    eligible = clear & gentle & (stations >= 160) & (stations <= finish-90)
    boundaries = np.flatnonzero(np.diff(np.r_[False, eligible, False]))
    spans = []
    for first, stop in boundaries.reshape(-1, 2):
        i = first
        if spans:
            i = max(i, np.searchsorted(stations, stations[spans[-1][1]] + 850))
        # Six or more ribs make a distinct interior. Leave open sky between successive tunnels.
        while i + 5 < stop:
            # Nineteen full rib intervals fit under 350 m at the 18 m pitch. A twentieth would reach 360 m.
            end = min(i+19, stop-1)
            spans.append((i, end))
            i = np.searchsorted(stations, stations[end]+850)
    return spans


def _place(deck, asset, stations, signs, depth_scale, materials, *, collision_only=False):
    """Bend tunnel bays along the road and mirror left City lamps with outward-facing triangles. Pure apart from asset loading."""
    parts = _parts(asset)
    nodes = []
    for role, (verts, faces) in parts.items():
        if collision_only and role != "panel":
            continue
        if role not in materials and (asset == "wasteland" or asset.startswith("vault_")):
            # One file holds the repeating bay and both portal fittings.
            continue
        name, material = materials[role]
        x, y, z = verts["pos"].astype(float).T
        nx, ny, nz = verts["normal"].T
        # Keep each KN5 bounding sphere local for AC's frustum culling and cap temporary arrays.
        for start in range(0, len(stations), 24):
            block = slice(start, start+24)
            sign = signs[block, None]
            at = stations[block, None] - depth_scale*z
            mid, right, up = deck.frame(at)
            back = _unit(np.cross(right, up))
            extra = np.interp(at, deck.distance, deck.extra_width)
            lateral, scale = x, 1.
            if asset == "sodium":
                # Follow the bank to the wall, then stand upright on the ledge between
                # its 24 cm back face and the shopfronts at 85 cm. The shoe is 36 cm wide.
                mid += sign[..., None]*np.interp(at, deck.distance, deck.rim)[..., None]*right
                right = _unit(right*[1., 0., 1.])
                up = np.array([0., 1., 0.])
                back = np.cross(right, up)
                lateral = x + .54
            elif asset == "portal" or role in ("gate", "cap", "bolt", "beacon", "bud"):
                # The sign stays rigid. Stretch the wings between its 3.21 m bezel and the upright sockets.
                lateral = x + extra*np.sign(x)*np.clip((abs(x)-3.21)/(6.-3.21), 0, 1)
                scale += extra*((abs(x)>3.21) & (abs(x)<6.))/(6.-3.21)
            else:
                lateral = lateral + extra*np.clip(x/3., -1, 1)
                scale = scale + extra*(abs(x)<3.)/3.
            lateral = sign*lateral
            height = y
            if role in ("cliff", "face") and asset != "vault_alien":
                # Raise the skyline continuously across bay seams. Leave the bore and sign untouched.
                height = y + np.maximum(y-8.5, 0.)*(.46*np.sin(at/29.)+.28*np.cos(at/11.)+.35)
            points = mid + lateral[..., None]*right + height[..., None]*up
            normals = (sign*nx/scale)[..., None]*right + ny[:, None]*up + (nz/depth_scale)[:, None]*back
            indices = np.where(sign[:, :, None]*depth_scale < 0, faces[:, ::-1], faces)
            indices += (np.arange(len(mid))*len(x))[:, None, None]
            node_name = name if start == 0 else f"{name}_at_{start}"
            batch = obj_to_kn5.mesh_nodes(node_name, material, True, points.reshape(-1, 3),
                                          np.tile(verts["uv"]*[1., -1.], (len(mid), 1)),
                                          indices.reshape(-1, 3), normals=normals.reshape(-1, 3))
            for node in batch:
                node.cast_shadows = 0
            if not collision_only:
                nodes.extend(batch)
            if role == "panel":
                # AC collides with front faces. The continuous shell follows the bank and
                # provides both sides of the barrier without catching tyres on decorative fittings.
                for mesh in batch:
                    triangles = mesh.indices.reshape(-1, 3)
                    nodes.append(replace(mesh, name=mesh.name.replace("nocol_music_tunnel", "1WALL_music_tunnel"),
                                         renderable=0, indices=np.concatenate((triangles, triangles[:, ::-1])).ravel()))
    return nodes


def _fan_sites(deck, stations, spans, circuit):
    """Banked frames for one central fan or a pair above the inner lanes at each mount. Pure."""
    from track import songcourse, songroute
    lane = songcourse.CIRCUIT_LANE if circuit else songroute.LANE
    for first, last in spans:
        # Every fourth rib bay leaves clear sight through the portal and between units.
        for i in range(first+1, last-1, 4):
            at = (stations[i]+stations[i+1])/2
            mid, right, up = deck.frame(at)
            half = np.interp(at, deck.distance, deck.width)
            # Four full lanes at this point in a taper. Ignore roundoff from measuring the banked edge.
            if half >= 2*lane-1e-6:
                offset = half/4*right
                yield mid-offset, right, up
                yield mid+offset, right, up
            else:
                yield mid, right, up


def _fans(deck, stations, spans, materials, circuit, world):
    """Place rigid fan assemblies between roof ribs with a separate bearing for each rotating hub."""
    roles = {"housing": "housing", "accent_left": "magenta", "accent_right": "cyan", "rotor": "rotor"}
    asset = "fan"
    if world:
        asset = "vault_"+world
        trim, glow = ("bronze", "amber") if world == "desert" else ("trim", "glow")
        roles = {"fan_case": "arch", "fan_rim": trim, "fan_rotor": trim, "fan_tip": glow, "fan_light": glow}
    # The Blender rotor shaft runs along local Z, 6.43 m above the road.
    sites = _fan_sites(deck, stations, spans, circuit)
    return fan_assemblies(sites, asset, materials, roles, np.array([0., 6.43, .74]))


def fan_assemblies(sites, asset, materials, roles, pivot, origin=0.):
    """Mount a Blender fan at each road frame with its rotating parts local to the shaft."""
    nodes = []
    for number, (mid, right, up) in enumerate(sites):
        matrix = np.eye(4)
        matrix[:3, :3] = right, up, _unit(np.cross(right, up))
        matrix[3, :3] = mid
        mount = kn5.Node(1, f"M2L_TURBINE_{number}", 1, matrix=tuple(matrix.ravel()))
        bearing = np.eye(4)
        bearing[3, :3] = pivot-origin
        rotor = kn5.Node(1, f"M2L_ROTOR_{number}", 1, matrix=tuple(bearing.ravel()))
        mount.children.append(rotor)
        for role, finish in roles.items():
            verts, faces = _parts(asset)[role]
            rotating = role in ("rotor", "fan_rotor", "fan_tip")
            points = verts["pos"]-(pivot if rotating else origin)
            meshes = obj_to_kn5.mesh_nodes(f"nocol_music_fan_{number}_{role}", materials[finish],
                                           True, points, verts["uv"]*[1., -1.], faces, normals=verts["normal"])
            for mesh in meshes:
                mesh.cast_shadows = 0
            (rotor if rotating else mount).children.extend(meshes)
        nodes.append(mount)
    return nodes


def _lamp_stations(stations, closure, spacing):
    """Space lamps between deck ends and fixed portal ribs. Pure."""
    paired = np.flatnonzero(closure > 0)
    anchors = np.unique(np.r_[0, paired, len(stations)-1])
    pieces = []
    for a, b in zip(anchors, anchors[1:]):
        # Even intervals leave equal gaps to the portals.
        intervals = int(np.ceil((stations[b]-stations[a])/spacing))
        pieces.append(np.linspace(stations[a], stations[b], intervals, endpoint=False))
    at = np.concatenate([*pieces, stations[-1:]])
    return at, np.interp(at, stations, closure)


def _open_road(deck, stations, field):
    """Where a tunnel and its portal frames have room: gravel on both sides for two ribs around. Pure.

    The shell reaches 0.3 m past the shoulder and its portals close over the whole road. In a hairpin, or where
    another leg of the road runs close by, the field has shrunk and the sky stays open."""
    least = np.min(np.broadcast_to(field, (len(deck.centre), 2)), axis=1)
    roomy = np.interp(stations, deck.distance, least) > 3.
    padded = np.pad(roomy, 2, constant_values=True)
    return np.lib.stride_tricks.sliding_window_view(padded, 5).all(axis=1)


def tunnel_layout(deck, circuit=False, pit=None, field=12.):
    """Rib stations and inclusive tunnel spans shared by the shell, lamps and guardrails. Pure."""
    # Leave space for the whole mounting flange inside both terminal ends of the deck.
    stations = np.linspace(2., deck.distance[-1]-2., int(np.ceil(deck.distance[-1]/18))+1)
    # Reserve one approach rib plus its mounting foot beyond both pit mouths.
    clear = True if pit is None else abs(pit.offset(stations)) > pit.access_end+22.
    if field is not None:  # City has no variable runoff. Its walls follow the shoulder through the shell.
        clear = clear & _open_road(deck, stations, field)
    finish = deck.distance[-2] if circuit else deck.distance[-1]-RUNOUT
    spans = tunnel_spans(stations, deck.frame(stations)[1], finish, clear)
    return stations, spans


def _closure(stations, spans):
    """Fraction of a closed roof at each rib, including the approach arches. Pure."""
    closure = np.zeros(len(stations))
    indices = np.arange(len(stations))
    for first, last in spans:
        separation = np.maximum(first-indices, indices-last)
        # Keep the first row beyond each portal clear of City lamp arms.
        closure = np.maximum(closure, np.clip(1-separation/2, 0, 1))
    return closure


def _vault(deck, stations, spans, materials, world):
    """Fit the 18 m Circuit kit between ribs, mirroring only the end face on departure."""
    asset = "vault_"+world
    prefix = "nocol_"+asset+"_"
    trim, glow = "trim", "glow"
    start, end = stations[np.asarray(spans)].T
    bays = stations[np.concatenate([np.arange(a, b) for a, b in spans])]
    pitch = (stations[1]-stations[0])/18.
    bay = ("cliff", "liner", "arch", trim, glow, "sprout")
    roles = {tag: (prefix+tag, materials[tag]) for tag in bay if tag in materials}
    roles["glass"] = ("nocol_music_tunnel_lit_lamps", materials["glass"])
    nodes = _place(deck, asset, bays, np.ones_like(bays), pitch, roles)
    for at, direction, label in ((start, 1, "entry"), (end, -1, "exit")):
        nodes += _place(deck, asset, at, np.ones_like(at), direction,
                        {"face": (prefix+"face_"+label, materials["cliff"])})
    portals = np.ravel(np.column_stack((start, end)))
    fittings = {"gate": "arch", "cap": trim, "bolt": "arch", "beacon": glow}
    for tag, finish in (("bud", "sprout"), ("hood", "cliff"), ("foliage", "foliage")):
        if tag in _parts(asset):
            fittings[tag] = finish
    nodes += _place(deck, asset, portals, np.ones_like(portals), 1.,
                    {tag: (prefix+tag, materials[finish]) for tag, finish in fittings.items()})
    return nodes


def structures(deck, materials, layout, *, circuit=False, pit=None, world=None, seed="", effects=None):
    """Fit the Blender fixtures to a deck and its tunnel layout. A tunnel always has its own lights."""
    stations, spans = layout
    bays, lit = [], []
    for first, last in spans:
        rows = np.linspace(stations[first], stations[last], 3*(last-first)+1)[:-1]
        # The middle bay between two ribs is the model with lights in its vault: one pair every 18 m.
        lit.extend(rows[1::3])
        bays.extend(np.delete(rows, np.s_[1::3]))
    nodes = _fans(deck, stations, spans, materials, circuit, world)
    if spans and world == "desert":
        from track import songdesert
        nodes += songdesert.refinery(deck, layout, materials, seed, effects)
    elif spans and world:
        nodes += _vault(deck, stations, spans, materials, world)
    elif spans:
        at = stations[np.asarray(spans).ravel()]
        roles = {"ceramic": "ceramic", "graphite": "graphite", "housing": "housing",
                 "accent_left": "magenta", "accent_right": "cyan"}
        nodes += _place(deck, "portal", at, np.ones_like(at), 1.,
                        {key: ("nocol_music_portal_"+role, materials[role]) for key, role in roles.items()})
    for asset, name, rows in (("tunnel", "nocol_music_tunnel", bays), ("tunnel_lit", "nocol_music_tunnel_lit", lit)):
        if not rows:
            continue
        signs = np.ones(len(rows))
        nodes.extend(_place(deck, asset, np.asarray(rows), signs,
                            (stations[1]-stations[0])/18,
                            {"panel": (name, materials["panel"]),
                             "housing": (name+"_trim", materials["housing"]),
                             "ceramic": (name+"_ceramic", materials["ceramic"]),
                             "graphite": (name+"_graphite", materials["graphite"]),
                             "glass": (name+"_lamps", materials["glass"]),
                             "accent_left": (name+"_left", materials["magenta"]),
                             "accent_right": (name+"_right", materials["cyan"])},
                            collision_only=world is not None))
    if "sodium" in materials:
        nodes += _sodium_lights(deck, materials, layout, pit)
    return nodes


def sodium_stations(layout):
    """City lamp stations outside tunnels, before excluding the grandstand. Pure."""
    stations, spans = layout
    # Four mounting heights between lights keeps the warm pools overlapping.
    at, reach = _lamp_stations(stations, _closure(stations, spans), spacing=36.)
    return at[:-1][reach[:-1] == 0]


def _sodium_lights(deck, materials, layout, pit):
    """Alternate single arms behind the City walls, clear of the grandstand and tunnels."""
    at = sodium_stations(layout)
    side = np.where(np.arange(len(at))%2, 1, -1)
    if pit is not None:
        offset = abs(pit.offset(at))
        side[offset < pit.access_end+2.] = -1
        # The stand occupies the strip behind the left wall opposite the garages.
        half = np.max(np.abs(np.asarray(_model("grandstand").bounds)[:, 0]))
        side[offset < half+1.] = 0
    nodes = []
    for sign, label in ((-1, "left"), (1, "right")):
        selected = at[side == sign]
        roles = {role: (f"nocol_music_sodium_{role}_{label}", materials[key])
                 for role, key in (("mast", "housing"), ("clamp", "graphite"), ("glass", "sodium"))}
        nodes.extend(_place(deck, "sodium", selected, np.full(len(selected), sign), 1., roles))
    return nodes
