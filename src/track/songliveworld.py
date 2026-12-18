"""Small reusable scenery models and placements for a local live song drive."""
import io
import json
import tempfile
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image

from track import (kn5, obj_to_kn5, songalien, songaquarium, songdesert, songglacier, songground, songjungle,
                   songocean, songorbit, songpit, songpolar, songportal, songroute, songscenery, songspace, songstructures)


# Foreground families first, skyline last. Dimensions come from the shipped Blender meshes.
LANDMARKS = {
    "alien": ("mycelium", ("lantern", "bell", "chalice", "frond"), ("canopy", "crook")),
    "desert": ("mars", (), ("rock0", "rock1")),
    "ice": ("ice", ("rubble", "serac"), ("front", "arch")),
    "jungle": ("jungle", ("fern", "bamboo", "screw", "bloom"), ("banyan", "flame")),
    "lava": ("lava", ("scoria", "basalt"), ("ridge", "caldera")),
    "ocean": ("ocean", ("coral", "sponge", "kelp", "seagrass", "buoys", "pipes", "cable", "container"), ("spire", "buttress")),
    "space": ("ejecta", ("route1", "route2"), ("route3",)),
}
LIGHTS = {**songscenery.VAULT_LIGHTS, "alien": songscenery.ALIEN_LIGHT,
          "jungle": (1., .64, .28), "space": (.48, .73, 1.), "city": (1., .51, .18), "ocean": (.19, .84, 1.)}


def _write(ext, name, images, materials, nodes):
    """Write one poolable visual assembly. Only the live deck and barriers own collisions."""
    root = kn5.Node(1, "M2L_"+name, 1, matrix=tuple(np.eye(4).ravel()))
    for node in nodes:
        if node.name.startswith(("nocol_", "M2L_TURBINE_", "M2L_RADAR_", "M2L_PLUME_", "M2L_PUMP_",
                                 "M2L_MIRROR_", "M2L_WHEEL_")):
            node.cast_shadows = 0
            root.children.append(node)
    kn5.write(ext/("live_"+name+".kn5"), images, materials, root)


@lru_cache(maxsize=24)
def _sheet(raw):
    """Limit the resident texture cost of each shared roadside model. Pure."""
    # A 20 m object at 30 m covers about 700 pixels on a 1080p cockpit view.
    image = Image.open(io.BytesIO(raw))
    image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    stream = io.BytesIO()
    image.save(stream, "PNG" if "A" in image.getbands() else "JPEG", quality=91)
    return stream.getvalue()


def _landmark(ext, asset, role, design):
    """Pack a Blender plant, outcrop or moving object. Return its footprint radius in metres."""
    vertices, faces = songstructures._parts(asset)[role]
    pos = vertices["pos"]
    name, raw = songstructures.diffuse_texture(asset, role, "live_"+role+".png")
    if design == "ice" and role in ("front", "serac"):
        _, raw = songstructures.diffuse_texture("glacier", "liner", name)
    sheet = _sheet(raw)
    if sheet.startswith(b"\xff\xd8"):
        name = name[:-3]+"jpg"
    gain = {"alien": 1.35, "lava": 1.18, "jungle": .83, "space": .82}.get(design, .76)
    mat = songscenery._light_material("live_"+role, (gain,)*3, name, lit=True)
    if design in ("jungle", "ocean"):
        mat.shader, mat.alpha_tested = "ksPerPixelAT", 1
        mat.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
    nodes = obj_to_kn5.mesh_nodes("nocol_live_"+role, 0, True, pos, vertices["uv"]*[1., -1.], faces,
                                  normals=vertices["normal"])
    _write(ext, role, [(name, sheet)], [mat], nodes)
    return float(np.linalg.norm(pos[:, [0, 2]], axis=1).max())


def _shops(ext):
    """Package the City frontages in their original local curb coordinates."""
    sizes, shops, towers = {}, [], []
    colours = {"neon": (3., 2.8, 3.2), "windows": (.94, .94, 1.), "concrete": (.39, .44, .62), "metal": (.27, .3, .46)}
    for asset in ("shophouses", "tenements", "towers"):
        model = songstructures._model(asset)
        image = _sheet(model.images[0])
        sheet = "live_"+asset+(".jpg" if image.startswith(b"\xff\xd8") else ".png")
        materials = [songscenery._light_material("live_"+m["name"], colours[m["name"]], sheet, lit=True)
                     for m in model.materials]
        for instance in model.instances:
            name = model.document["nodes"][instance.node]["name"]
            (towers if asset == "towers" else shops).append(name)
            nodes = []
            for index in instance.primitives:
                part = model.primitives[index]
                nodes.extend(obj_to_kn5.mesh_nodes(f"nocol_{name}_{index}", part.material, True,
                                                  part.positions, part.uvs*[1., -1.], part.indices, normals=part.normals))
            points = np.concatenate([n.vertices["pos"] for n in nodes])
            sizes[name] = float(np.ptp(points[:, 0])), float(points[:, 2].max())
            _write(ext, name, [(sheet, image)], materials, nodes)
    return sizes, shops, towers


def _portal(deck, asset, roles):
    """Fit the end face and its glowing fittings at the centre of a reference bay."""
    if asset == "portal":
        tags = {tag: tag for tag in songstructures._parts(asset)}
    else:
        trim, glow = "trim", "glow"
        tags = {"face": "cliff", "gate": "arch", "cap": trim, "bolt": "arch", "beacon": glow,
                "bud": "sprout", "hood": "cliff", "foliage": "foliage"}
    parts = songstructures._parts(asset)
    finishes = {k: ("nocol_live_"+k, roles[v]) for k, v in tags.items() if k in parts}
    return songstructures._place(deck, asset, np.array([9.]), np.ones(1), 1., finishes)


def _white():
    """Neutral texture for solid-colour materials. Pure."""
    white = io.BytesIO()
    Image.new("RGB", (4, 4), "white").save(white, "PNG")
    return "music_light.png", white.getvalue()


def _bay(ext, design, bay="bay", portal="portal"):
    """Build a single straight tunnel bay from the same kits as an installed track."""
    if design == "ocean":
        # Aquarium ribs sit around a 42 m reference tube with 32 m between supports.
        axis = np.array([[0., 0., 16.], [0., 0., -16.]])
        mats, images, nodes = songaquarium.tube(axis-[21, 0, 0], axis+[21, 0, 0], 0, closed=False)
        _write(ext, bay, images, mats, nodes)
        return
    images, mats = [_white()], []
    roles = {"glass": 0}
    mats.append(songscenery._light_material("live_bulb", tuple(2*c for c in LIGHTS[design])))
    # Both kits are authored for a 12 m road. The straight assembly is centred at the origin.
    deck = songstructures.Deck(np.array([[0., 0., 9.], [0., 0., -9.]]), np.array([[6., 0., 0.]]*2), 0.)
    if design in songscenery.VAULT_LIGHTS:
        songscenery._vault_paint(design, 0, mats, images, roles, live=True)
        if design == "ice":
            nodes, front, rear = songglacier.kit(deck, roles)
        elif design == "desert":
            # Downsample the shared atlas for the small streamed assemblies.
            name = songdesert.SHEET.replace(".png", ".jpg")
            images = [(name, _sheet(raw)) if key == songdesert.SHEET else (key, raw) for key, raw in images]
            mats[roles["oxide"]].maps = [("txDiffuse", 0, name)]

            def oil(role, at=0., sign=1):
                return songdesert.module(deck, role, np.array([at]), np.array([sign]), 1., roles)

            nodes = oil("arch")+oil("glass")
            front = oil("gate", 9.)
            for key in songdesert.CROWNS:
                _write(ext, key, images, mats, oil(key, 9.))
            for key in (*songdesert.ROOFS, *songdesert.EQUIPMENT):
                _write(ext, key, images, mats, oil(key))
                if key in songdesert.EQUIPMENT:
                    _write(ext, "left_"+key, images, mats, oil(key, sign=-1))
            _write(ext, "pump", images, mats, [songdesert.pump(roles["oxide"])])
        else:
            asset = "vault_"+design
            finishes = {k: ("nocol_live_"+k, v) for k, v in roles.items() if k != "foliage"}
            nodes = songstructures._place(deck, asset, np.array([0.]), np.ones(1), 1., finishes)
    else:
        asset = "portal"
        images.append(songstructures.diffuse_texture("tunnel", "panel", "music_tunnel.png"))
        colours = {"graphite": (.04, .05, .09), "ceramic": (.38, .48, .58), "housing": (.21, .24, .33),
                   "accent_left": (3.4, .065, 1.55), "accent_right": (.08, 2.4, 3.8), "panel": (.87, .92, 1.1)}
        for name, colour in colours.items():
            roles[name] = len(mats)
            mat = "music_tunnel.png" if name == "panel" else "music_light.png"
            mats.append(songscenery._light_material("live_"+name, colour, mat, lit=True))
        finishes = {k: ("nocol_live_"+k, v) for k, v in roles.items()}
        nodes = songstructures._place(deck, "tunnel_lit", np.array([0., 6., 12.]), np.ones(3), 1., finishes)
    _write(ext, bay, images, mats, nodes)
    if design not in ("ice", "desert"):
        front = _portal(deck, asset, roles)
    # The screen is 1.25 m ahead of the frame, just clear of its closed back.
    centre, right, up = deck.frame(np.array([9.-1.25]))
    uv = np.array([[0., 1.], [1., 1.], [1., 0.], [0., 0.]])
    front.extend(songportal.screens(centre, right, up, uv, len(mats)))
    mats.append(songscenery._light_material("music_portals", (1.7, 1.7, 1.85)))
    _write(ext, portal, images, mats, front)
    if design == "ice":
        rear.extend(songportal.screens(centre, right, up, uv, len(mats)-1))
        _write(ext, "exit", images, mats, rear)
        _write(ext, "fan", [_white()], mats, songglacier.fans(deck, np.array([9.]), roles, single=True))
        return

    # Pack one rigid unit using the same Blender pivot and finish as an installed tunnel.
    # The four ribs place its single bearing midway along this reference deck.
    world = design if design in songscenery.VAULT_LIGHTS else None
    if not world:
        roles.update(magenta=roles["accent_left"], cyan=roles["accent_right"], rotor=len(mats))
        mats.append(songscenery._light_material("music_rotor", (.32, .39, .52), lit=True))
    fan = songstructures._fans(deck, np.array([0., 6., 12., 18.]), [(0, 3)], roles, False, world)
    _write(ext, "extractor" if bay == "bore" else "fan", images, mats, fan)


def _room(rows, width):
    """Free width beside each lane edge up to the nearest other road or tight bend. Pure."""
    plan = rows[:, [1, 3]]
    forward = np.cross(rows[:, 7:10], rows[:, 4:7])
    yaw = np.arctan2(forward[:, 0], -forward[:, 2])
    # A 96 m bank needs candidate centrelines out to twice that distance. Sample
    # every other chord and keep a full chord in reserve for the unsampled points.
    reach = 96.
    cells = songroute._Cells(2*(reach+width.max()))
    for key, point in zip(cells.keys(plan[::2]), plan[::2]):
        cells.cells[key].append(point)
    radii = np.concatenate([songroute._inscribed(plan[i:i+32], yaw[i:i+32], cells.near(plan[i:i+32]))
                            for i in range(0, len(rows), 32)])
    return np.clip(radii-width[:, None]-2, 0., reach)


def _bays(stations, rows, free, design, field, seed=""):
    """Tunnel placements as sample index, name, side, offset, rise, scale XYZ and yaw. Pure."""
    ribs = np.linspace(0., stations[-1], int(np.ceil(stations[-1]/18))+1)
    ix = np.searchsorted(stations, ribs)
    # Leave the permanent 96 m grid and one full taper clear at the entry.
    clear = (free[ix].min(axis=1) > 6.) & (ribs >= 96.+96.+6.) & (ribs <= stations[-1]-96.-6.)
    windows = songstructures.tunnel_spans(ribs, rows[ix, 4:7], stations[-1], clear)
    spans = [(ribs[a], ribs[b]) for a, b in windows]
    pitch = 18.
    covered = np.zeros(len(rows), dtype=bool)
    opening = np.ones(len(rows))
    placements = []
    if design == "ocean":
        for role, at in songocean.passages(songocean.runs(ribs, windows), seed):
            placements.append((np.searchsorted(stations, at), role, 0, 0., 0., 1., 1., 1., 0.))
        # The glass continues between passages, even through the tightest bends.
        spans = [(0., stations[-1])]
        pitch = 32.
    if design in ("jungle", "alien", "space"):
        for a, b in spans:
            covered |= (stations >= a-6.) & (stations <= b+6.)
        if design == "jungle":
            return placements, covered, songjungle.opening(stations, spans), spans
        if design == "space":
            for at, role, sign, gap, lift, size, yaw, phase in songspace.sites(spans, seed):
                i = np.searchsorted(stations, at)
                if sign and free[i, int(sign>0)] < 2*gap:
                    # Keep the whole cluster within the bank reserved after a radio join.
                    if free[i, int(sign<0)] >= 2*gap:
                        sign = -sign
                    else:
                        sign, lift = 0, gap+10.
                placements.append((i, "orb_"+role, sign, gap, lift, size, size, size, yaw, phase))
            return placements, covered, opening, spans
        for role, at, height, yaw, side, offset, lift in songalien.sites(spans, seed, stations[-1]):
            i = np.searchsorted(stations, at)
            if side:
                # The live bank ends at its free width. Allow for the moving
                # tentacles and the steepest hill in map2lap_live.lua's banks.
                room = free[i, int(side > 0)]
                reach = songalien.SHOAL_RADIUS*height
                if room < 2*reach+4.:
                    continue
                offset = min(offset, room-reach)
                far = offset+reach
                lift += far*max(0., far/room-.28)
            # Live refits the two sockets to the current barriers after any radio join.
            scale = height if side else 1.
            placements.append((i, role, side, offset, lift, scale, height, scale, yaw))
        return placements, covered, opening, spans
    half = np.linalg.norm(rows[:, 4:7], axis=1)
    if design == "ice":
        widths = (half+songscenery.SHOULDER_WIDTH+field.mean(axis=1))/songglacier.RADIUS
    elif design == "ocean":
        widths = (half+4.)/21.
    else:
        widths = (half+songscenery.SHOULDER_WIDTH)/7.
    for number, (a, b) in enumerate(spans):
        covered |= (stations >= a-6.) & (stations <= b+6.)
        if design != "ocean":
            if design != "ice":
                # Close the gravel over one 96 m section ahead of each shoulder-mounted portal.
                t = np.clip((np.maximum(a-stations, stations-b)-6.)/96., 0., 1.)
                opening = np.minimum(opening, t*t*(3-2*t))
            for side, at in enumerate((a, b)):
                i = np.searchsorted(stations, at)
                scale = widths[i]
                placements.append((i, "portal", 0, 0., 0., scale, 1., 1., 0., number*2+side+1))
                if design == "desert":
                    placements.append((i, songdesert.crown(seed, number), 0, 0., 0., scale, 1., 1., 0.))
        # Shorter chords on the glass tube follow hairpins without cutting through the road.
        cuts = np.linspace(a, b, int(np.ceil((b-a)/(12. if design == "ocean" else pitch)))+1)
        if design == "desert":
            works = songdesert.works(seed, number, len(cuts)-1)
        for rib, (start, end) in enumerate(zip(cuts[:-1], cuts[1:])):
            i = np.searchsorted(stations, (start+end)/2)
            # Leave clearance for the rigid shell on the outside of a bend and overlap the next rib.
            scale = widths[i]
            placements.append((i, "bay", 0, 0., 0., scale, 1., (end-start+3.)/pitch, 0.))
            if design == "desert":
                roof, left, right = works[rib]
                for key in (roof, "left_"+left if left else "", right):
                    if key:
                        placements.append((i, key, 0, 0., 0., scale, 1., 1., 0.))
            if design != "ocean" and rib%4 == 1 and rib+2 < len(cuts):
                offset = songglacier.fan_offset(half[i]) if design == "ice" else 0.
                for side in (-offset, offset) if offset else (0.,):
                    placements.append((i, "fan", 0, side, 0., 1., 1., 1., 0.))
    return placements, covered, opening, spans


def _streets(frontages, stations, free, covered, rng):
    """Fit City frontage rows and a taller second row on the road's free sides."""
    sizes, shops, towers = frontages
    for col, sign in enumerate((-1, 1)):
        for models, offset in ((shops, 3.), (towers, 26.)):
            start = 0.
            while start < stations[-1]:
                name = str(rng.choice(models))
                width, depth = sizes[name]
                end = start+width
                if end >= stations[-1]:
                    break
                lo, mid, hi = np.searchsorted(stations, [start, start+width/2, end])
                # Keep the whole foundation outside the sweeping barrier on the inside of a bend.
                if not covered[lo:hi+1].any() and free[lo:hi+1, col].min() >= offset+depth+width/2:
                    yield mid, name, sign, offset, -.35, 1., 1., 1., sign*np.pi/2
                start = end+rng.uniform(1., 3.)


def _scatter(radius, design, stations, free, covered, rng):
    """Pool the selected world's landmarks and scatter two scales along each edge."""
    _, near, far = LANDMARKS[design]
    if design == "desert":
        far = (*far, *songdesert.CLIFFS)
        available = free.copy()
        available[covered] = 0.
        yield from songdesert.sites(stations, available, rng.integers(2**32))
    moving = ()
    if design == "ocean":
        # The large arms need more room than the banks can offer. Keep the octopus
        # at full size above the glass with one crossing every half kilometre.
        for at in np.arange(rng.uniform(100., 350.), stations[-1], 500.):
            i = np.searchsorted(stations, at)
            if i < len(stations)-1:
                yield i, "octopus", 0, 0., 58., 1., 1., 1., rng.uniform(0., 2*np.pi)
        moving = tuple(role for role in songocean.SWIMMERS if role != "octopus")
        near = (*near, "kelp", "seagrass", "kelp", "seagrass")
    for col, sign in enumerate((-1, 1)):
        # Clusters of small plants beside the bank, one skyline group every few seconds.
        for models, pitch, low, high in ((near, 14. if moving else 17., 7., 27.),
                                         (far, 75., 34., 70.), (moving, 72., 19., 42.)):
            if not models:
                continue
            for distance in np.arange(rng.uniform(0., pitch), stations[-1], pitch):
                i = np.searchsorted(stations, distance)
                if i == len(stations)-1 or covered[i] and design != "ocean":
                    continue
                name = str(rng.choice(models))
                offset = rng.uniform(low, high)
                room = min(offset-2., free[i, col]-offset)
                if room < 2.:
                    continue
                size = min(room, rng.uniform(.26, .65)*offset)
                scale = size/radius[name]
                height = -.35
                if models is moving:
                    # Clear the shelf plus the vertical stroke as well as the fins.
                    height = size*.4+rng.uniform(6., 16.)
                elif design == "space":
                    height = rng.uniform(-.45, .8)*offset
                elif models is far:
                    # Make the distant silhouette visible over the foreground.
                    height = -.07*size
                vertical = scale
                if design == "ice":
                    vertical *= rng.uniform(.68, 1.65)
                    # Sink the buried ring on the downhill side of a steep road.
                    height -= .18*size
                yield i, name, sign, offset, height, scale, vertical, scale, rng.uniform(0., 2*np.pi)


def _lamp(ext, design):
    """Alternate roadside lamps, leaving the lit tunnel bays to supply their own lights."""
    asset = "sodium" if design == "city" else "lamp"
    mats, nodes = [], []
    for role, (v, f) in songstructures._parts(asset).items():
        xyz = v["pos"].copy()
        if asset == "lamp":
            xyz[:, 0] -= 6.7  # local origin at the foot of the 6 m mast
        light = role in ("glass", "accent")
        tint = tuple(c*3 for c in LIGHTS[design]) if light else (.19, .23, .36)
        mats.append(songscenery._light_material("live_lamp_"+role, tint, lit=not light))
        nodes.extend(obj_to_kn5.mesh_nodes("nocol_lamp_"+role, len(mats)-1, True, xyz,
                                          v["uv"]*[1., -1.], f, normals=v["normal"]))
    _write(ext, "lamp", [_white()], mats, nodes)


def _lamps(design, stations, covered):
    """Lamp placements on the open stretches. Pure."""
    # About four mast heights per pool of light, with equal spacing over the lap seam.
    n = max(1, round(stations[-1]/(36 if design == "city" else 24)))
    for k, i in enumerate(np.searchsorted(stations, (np.arange(n)+.5)*stations[-1]/n)):
        if not covered[i]:
            yield i, "lamp", (-1 if k%2 else 1), .65, -.1, 1., 1., 1., (np.pi if k%2 else 0.)


def _ocean_kit(ext, radii):
    """Stage local, reusable schools and their UV-indexed poses for all recordings."""
    for kit in songocean.PASSAGES:
        for role in kit:
            _landmark(ext, "oceanpass", role, "ocean")
    with (ext/"live_swim.csv").open("w", encoding="ascii") as output:
        for role in songocean.SWIMMERS:
            paths = {}
            rng = songorbit._random("live", role)
            nodes = songocean.school(role, "live_"+role, np.zeros(3), rng, 0, paths)
            path = paths[nodes[0].name]
            for fish in path["fish"]:
                print(role, path["omega"], path["beat"], path["phase"], path["radius"], *fish, sep=",", file=output)
            name, raw = songstructures.diffuse_texture("ocean", role, "live_"+role+".jpg")
            paint = songscenery._light_material("live_"+role, (.93, .90, .95), name, lit=True)
            _write(ext, role, [(name, _sheet(raw))], [paint], nodes)
            radii[role] = nodes[0].bs_radius


def _kit(ext, design):
    """Write one set of reusable models and return the footprints used for placement."""
    if design == "space":
        paints, (_, raw) = songspace.paint()
        sheet = _sheet(raw)
        for paint in paints:
            paint.maps = [("txDiffuse", 0, "live_orbital.jpg")]
        for role in songspace.MODELS:
            _write(ext, "orb_"+role, [("live_orbital.jpg", sheet)], paints, songspace.assembly(role, 0))
    elif design == "alien":
        for kit in songalien.PASSAGES:
            for role in kit:
                _landmark(ext, "mycelium", role, design)
    elif design == "jungle":
        for role in songstructures._parts("rainforest"):
            _landmark(ext, "rainforest", role, design)
    else:
        _bay(ext, design)
    if design not in ("ice", "ocean"):
        _lamp(ext, design)
    if design == "city":
        return _shops(ext)
    if design == "ice":
        paints, sheets = songpolar.paint()
        for key in songpolar.MODELS:
            count = 2 if key == "station" else 4 if key == "geyser" else 3
            _write(ext, key, sheets[:count-1], paints[:count], songpolar.assembly(key, 0))
    asset, near, far = LANDMARKS[design]
    radii = {name: _landmark(ext, asset, name, design) for name in near+far}
    if design == "ocean":
        _ocean_kit(ext, radii)
    if design == "desert":
        for role in (*songdesert.VERGE, *songdesert.CLIFFS):
            radii[role] = _landmark(ext, "wasteland", role, design)
    return radii


def stage(ext, design, seed, rows, field, *, stem="live", kits=None):
    """Write a station index and return both free widths for the streamed ground."""
    if kits is None:
        footprints = _kit(ext, design)
    else:
        if design not in kits:
            # Several worlds call their tunnel bay, lamp and portal by the same name.
            with tempfile.TemporaryDirectory(dir=ext) as tmp:
                footprints = _kit(Path(tmp), design)
                for path in Path(tmp).glob("live_*.kn5"):
                    path.replace(ext/("live_"+design+"_"+path.name[5:]))
                if design == "ocean":
                    (Path(tmp)/"live_swim.csv").replace(ext/"live_swim.csv")
                kits[design] = footprints
        footprints = kits[design]
    width = np.linalg.norm(rows[:, 4:7], axis=1)
    # Placements are outside the actual barrier, including the wider outside of a hairpin.
    free = np.maximum(0., _room(rows, width)-songscenery.SHOULDER_WIDTH-field)
    # The next pass starts with the finish's bank width, even on an open Route.
    free[-1] = free[0] = np.minimum(free[0], free[-1])
    stations = rows[:, 0]
    rng = songorbit._random(seed, "live/"+design)
    placements, covered, opening, spans = _bays(stations, rows, free, design, field, seed)
    if design != "ocean":
        if design == "jungle":
            # The area released by the narrower gravel belongs to the streamed bank.
            free += field*(1.-opening[:, None])
            placements.extend(songjungle.sites(stations, spans, free, seed))
        elif spans and design not in ("alien", "space"):
            for index, panel in enumerate(songportal.panels(spans, 0., ice=design == "ice"), 1):
                (ext/f"{stem}_sign_{index}.png").write_bytes(panel)
        if design != "ice":
            placements.extend(_lamps(design, stations, covered))
        # Use the open portions of this drive, excluding its own tunnels.
        deck = songstructures.Deck(rows[:, 1:4], rows[:, 4:7], songscenery.SHOULDER_WIDTH)
        usable = np.flatnonzero(~covered & (stations > songpit.ACCESS_END))
        objects = songorbit._landmarks(deck, usable, seed) if len(usable) else []
        (ext/(stem+"_orbit.json")).write_text(json.dumps(dict(objects=objects, clouds=[], design=design)),
                                              encoding="utf-8")
    if design == "city":
        placements.extend(_streets(footprints, stations, free, covered, rng))
    else:
        if design == "ice":
            placements.extend(songpolar.live_sites(stations, free, covered, rng))
        placements.extend(_scatter(footprints, design, stations, free, covered, rng))
    with (ext/(stem+"_world.csv")).open("w", encoding="ascii") as output:
        print(design, *LIGHTS[design], sep=",", file=output)
        for i, name, *values in sorted(placements):
            print(i, name, *(f"{value:.6g}" for value in values), sep=",", file=output)
    return free, opening


def backdrop(design, seed, root, materials, textures, following=()):
    """Camera-centred sky and a hidden terrain material sample for streamed meshes."""
    sky = kn5.Node(1, "M2L_LIVE_SKY", 1, matrix=root.matrix)
    bounds = np.array([[-1200., -1200., -1200.], [1200., 1200., 1200.]])
    worlds = {design, *following}
    if "ocean" in worlds:
        water, panorama, sky.children = songaquarium.backdrop(bounds, seed, len(materials))
        materials.append(water)
        textures.append(panorama)
    if worlds - {"ocean"}:
        if not any(name == "music_light.png" for name, _ in textures):
            textures.append(_white())
        materials.append(songscenery._light_material("music_midnight", (.008, .012, .032)))
        sky.children.extend(songscenery._sky(bounds, len(materials)-1))
    root.children.append(sky)
    for world in sorted(worlds - {"space"}):
        suffix = "" if world == design else "_"+world
        _ground(world, suffix, root, materials, textures)


def _ground(design, suffix, root, materials, textures):
    """Add a distinct ground material sample for each playable design."""
    if design == "city":
        sheet, colour = textures[0][0], (.24, .26, .31)
    else:
        sheet = "live_ground"+suffix+".jpg"
        textures.append((sheet, songground._tiles(design)[0]))
        colour = (.24, .57, .68) if design == "ocean" else (.78, .78, .86)
    materials.append(songscenery._light_material("live_ground"+suffix, colour, sheet, lit=True))
    # A material sample under the grid. The script hides it and copies its finish onto each bank.
    corners = [[(0., -4., 0.), (1., -4., 0.), (1., -4., -1.), (0., -4., -1.)]]
    root.children.extend(songscenery._quads("nocol_live_ground"+suffix, len(materials)-1, corners))
    if design == "ice":
        sheet = "live_icefall.jpg"
        textures.append((sheet, songground.icefall()))
        materials.append(songscenery._light_material("live_icefall", (.48, .57, .71), sheet, lit=True))
        root.children.extend(songscenery._quads("nocol_live_icefall", len(materials)-1, corners))


def pit_straight(ext):
    """Pack the garage frontage and spectator stand relative to their own rail."""
    # Use the same enclosed tunnel on both sides, even when crossing into the reef.
    _bay(ext, "space", "bore", "gate")
    # Joins land on section boundaries or the half-section after the pits.
    # Number 00 distinguishes a song change. 24 half-sections cover 10 s at 400 km/h.
    for units in range(3, 25):
        for side, panel in enumerate(songportal.panels([(0., units*48.)], 1.)):
            (ext/f"live_join_{units}_{side}.png").write_bytes(panel)
    # The level reference deck is twice the approach so the grid is at z=0.
    # Both kits attach to a road edge at x=0 regardless of the live lane count.
    axis = np.array([[-1., 0., z] for z in (songpit.APPROACH, 0., -songpit.APPROACH)])
    rows = np.stack((axis-[1, 0, 0], axis, axis+[1, 0, 0]), axis=1)
    pit = songpit.PitLane(rows, False)
    mats, images, nodes = songpit._fit(pit, "pitlane", 0)
    # No entry arrows leading drivers into the closed barrier.
    nodes = [node for node in nodes if not node.name.startswith(("nocol_music_garage_paint", "nocol_music_garage_arrows"))]
    edge = songpit.GARAGE_END
    slab = [[(0., 0., edge), (23., 0., edge), (23., 0., -edge), (0., 0., -edge)]]
    nodes.extend(songscenery._quads("nocol_live_apron", len(mats), slab))
    images.append(_white())
    mats.append(songscenery._light_material("live_apron", (.19, .23, .36), lit=True))
    _write(ext, "garages", images, mats, nodes)

    rows[:, :, 0] += 2.
    pit = songpit.PitLane(rows, False)
    mats, images, nodes = songpit.grandstand(pit, rows[:, 0], rows[:, 2], 0)
    _write(ext, "stand", images, mats, nodes)
