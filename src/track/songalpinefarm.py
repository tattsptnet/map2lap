"""Farms, chapels, herds and flowers on the Alpine meadows, the pasture fence and the marker posts along the road.

tools/data/music/build_alpine_farm.py models the buildings and the fence, build_alpine_life.py the cows and what stands
around them; the posts, hay bales and benches are the Editor's Library models (assets/road-markers ...). Each is stored once in extension/map2lap_alpine.kn5, and
map2lap_alpine.lua shows instances of it at the places in map2lap_alpine.json: rows of the model, its position, its
side (+x) and its look (+z), which points away from the road, since every front faces -z.
"""
import json
from pathlib import Path
from typing import NamedTuple

import numpy as np

from app import modeldata
from app.paths import ROOT
from track import kn5, obj_to_kn5, songorbit, songscenery, songwear


class Site(NamedTuple):
    """radius: the footprint's. band: metres from the road. gap: metres to the next site of the kind. count: at most."""
    radius: float
    band: tuple
    gap: float
    count: int


SITES = {"farmhouse": Site(12., (46., 95.), 420., 12), "barn": Site(10.5, (44., 180.), 300., 18),
         "hut": Site(5.5, (60., 320.), 170., 30), "chapel": Site(5.5, (45., 130.), 1100., 3)}
# What songalpinevillage places, on plots it levels: the radius of each.
VILLAGE = {"church": 19., "inn": 20., "terminal": 17., "tower": 4.}
ROOM = {**{model: site.radius for model, site in SITES.items()}, **VILLAGE}
# The walls reach 2 m into the ground: the meadow under a footprint may fall this far.
FALL = 1.9
# A fence bay is the model's length. It stands on the line that stops the cars (songscenery.field_edges), so the limit
# of the drivable verge is visible, and leaves the pit, its access roads and the grandstand open.
BAY = 8.
PIT_CLEAR, STAND_CLEAR = 12., 62.

# Library models: delineators, with snow poles on the upper part of the pass, and the split gneiss stones of the
# Grossglockner road.
MARKERS = {"post": "road-markers/at-delineator", "snowpost": "road-markers/at-snow-delineator",
           "stone": "road-markers/at-glockner-stone", "mossstone": "road-markers/at-glockner-stone-moss"}
CABLEWAY = {"cabin": "cableways/rossbach-cabin", "tower": "cableways/rossbach-tower",
            "terminal": "cableways/rossbach-upper-terminal"}
LIBRARY = {**MARKERS, **CABLEWAY, "bale": "hay-bales/at-round-hay-bale", "bench": "park-benches/park-bench-rustic"}
# Our own small models, and the cows: each pose is one mesh, each breed a painted coat for it.
PROPS = ("trough", "cross", "signpost", "woodpile", "boulder", "boulderflat", "boulders", "arnica", "daisies", "bells",
         "haystack", "beehouse", "tractor")
# In the air (map2lap_alpineair.lua), and the sheep, each with its painted wool.
FLYERS, SHEEP = ("glider", "balloon", "buzzard"), ("sheep", "sheepgraze", "lamb")
POSES, BREEDS = {"graze": .58, "stand": .24, "lie": .18}, ("fleck", "braun", "pinz")
COWS = {f"cow{pose}{breed}": (pose, breed) for pose in POSES for breed in BREEDS}
MODELS = (*SITES, "church", "inn", "fence", *PROPS, *LIBRARY, *COWS, *SHEEP, *FLYERS)
# A herd of HERD cows keeps within HERD_RADIUS of its middle. Cows need COW metres each, about a body length, and ground
# no steeper than 16 degrees to lie and graze on at ease. Beyond FIELD metres from the road the fence is behind them.
HERD, HERD_RADIUS, HERD_GAP, COW, FIELD, EASY = (6, 13), 26., 330., 2.6, 41., .29
# Austrian posts stand 33 m apart and closer in bends, where a driver sees fewer of them at once.
POST_GAP, BEND_GAP = 33., 16.
# Bends tighter than TIGHT metres carry stones STONE_GAP apart along their outer edge instead of posts.
TIGHT, STONE_GAP = 120., 3.5
# Metres beyond the paved shoulder, and the share of the climb above which the snow poles begin.
VERGE, SNOW = .5, .5


def height(x, z, y, px, pz):
    """The ground's height at px, pz by bilinear interpolation on the grid y[z, x]. Pure."""
    i = np.clip(np.searchsorted(x, px)-1, 0, len(x)-2)
    j = np.clip(np.searchsorted(z, pz)-1, 0, len(z)-2)
    a, b = (px-x[i])/(x[i+1]-x[i]), (pz-z[j])/(z[j+1]-z[j])
    return (y[j, i]*(1-a)+y[j, i+1]*a)*(1-b)+(y[j+1, i]*(1-a)+y[j+1, i+1]*a)*b


def _row(model, position, side, look):
    """One placement as the Lua script reads it. Pure."""
    return [model, *np.round(np.concatenate((position, side, look)).astype(float), 5).tolist()]


def homes(x, z, y, clearance, meadow, seed, settled=()):
    """Placement rows of the buildings on gentle meadow, each facing the road; a barn joins every farmhouse where the
    ground allows. settled: rows of what already stands (songalpinevillage.settle). Pure.

    x, z, y, clearance: the terrain grid with each vertex's distance from the road. meadow: its meadow layer, 0..1."""
    rng = songorbit._random(seed, "alpine/homes")
    ring = np.stack([np.r_[0., np.cos(np.arange(12)*np.pi/6)], np.r_[0., np.sin(np.arange(12)*np.pi/6)]])
    rows, taken = [], [(r[1], r[3], ROOM[r[0]]) for r in settled if r[0] in ROOM]

    def build(model, px, pz, look=None, behind=0.):
        site = SITES[model]
        r = site.radius
        if not (x[0]+60. < px < x[-1]-60. and z[0]+60. < pz < z[-1]-60.):
            return None
        sx, sz = px+r*ring[0], pz+r*ring[1]
        ground = height(x, z, y, sx, sz)
        if (np.ptp(ground) > FALL or height(x, z, clearance, sx, sz).min() < site.band[0]-r-2. or
                height(x, z, meadow, sx, sz).min() < .5 or
                any(np.hypot(px-a, pz-b) < r+s+2. for a, b, s in taken)):
            return None
        if look is None:
            step = 8.
            away = np.array([height(x, z, clearance, px+step, pz)-height(x, z, clearance, px-step, pz), 0.,
                             height(x, z, clearance, px, pz+step)-height(x, z, clearance, px, pz-step)])
            if np.linalg.norm(away) < step:        # midway between two roads
                return None
            # Old farms stand a little askew to the road.
            turn = rng.uniform(-.2, .2)
            away /= np.linalg.norm(away)
            look = np.array([away[0]*np.cos(turn)-away[2]*np.sin(turn), 0.,
                             away[0]*np.sin(turn)+away[2]*np.cos(turn)])
        side = np.cross([0., 1., 0.], look)
        # The floor sits just above the middle of the slope.
        rows.append(_row(model, (px, ground.min()+.6*np.ptp(ground), pz), side, look))
        taken.append((px, pz, r))
        return side, look

    for model, site in SITES.items():
        cells = np.flatnonzero((clearance > site.band[0]) & (clearance < site.band[1]) & (meadow > .6))
        chosen = []
        for cell in rng.permutation(cells)[:6000]:
            if len(chosen) == site.count:
                break
            j, i = divmod(int(cell), len(x))
            px, pz = float(x[i]), float(z[j])
            if any(np.hypot(px-a, pz-b) < site.gap for a, b in chosen):
                continue
            axes = build(model, px, pz)
            if axes is None:
                continue
            chosen.append((px, pz))
            if model == "farmhouse":
                side, look = axes
                for hand in rng.permutation([-1., 1.]):
                    spot = np.array([px, 0., pz])+hand*25.*side+4.*look
                    if build("barn", spot[0], spot[2], look):
                        break
    return rows


def life(x, z, y, clearance, weights, homes, seed):
    """Placement rows of the herds with their troughs, hay bales, woodpiles, wayside crosses with a bench, signposts,
    boulders and patches of flowers. Pure.

    weights: songalpine.layers (meadow, rock, scree, forest). homes: rows of the buildings, which stay free."""
    rng = songorbit._random(seed, "alpine/life")
    meadow, rock, scree, _ = weights
    dz, dx = np.gradient(y, z, x)
    slope = np.hypot(dx, dz)
    taken = [(r[1], r[3], ROOM[r[0]]+1.5) for r in homes if r[0] in ROOM]
    rows = []

    def free(px, pz, room):
        return (x[0]+20. < px < x[-1]-20. and z[0]+20. < pz < z[-1]-20. and
                all((px-a)**2+(pz-b)**2 > (room+c)**2 for a, b, c in taken))

    def put(model, px, pz, look, room, sink=0.):
        """Place model, its +z along look (an angle or a direction)."""
        if np.ndim(look) == 0:
            look = np.array([np.sin(look), 0., np.cos(look)])
        rows.append(_row(model, (px, float(height(x, z, y, px, pz))-sink, pz), np.cross([0., 1., 0.], look), look))
        taken.append((px, pz, room))

    def spots(where, count, gap, room):
        """Up to count free grid points of the mask where, gap metres apart."""
        cells, chosen = np.flatnonzero(where), []
        for cell in rng.permutation(cells)[:4000]:
            if len(chosen) == count:
                break
            j, i = divmod(int(cell), len(x))
            px, pz = float(x[i]), float(z[j])
            if free(px, pz, room) and all(np.hypot(px-a, pz-b) > gap for a, b in chosen):
                chosen.append((px, pz))
        return chosen

    def away(px, pz):
        """The direction from the nearest road to px, pz."""
        g = np.array([height(x, z, clearance, px+8., pz)-height(x, z, clearance, px-8., pz), 0.,
                      height(x, z, clearance, px, pz+8.)-height(x, z, clearance, px, pz-8.)])
        return g/np.linalg.norm(g) if np.linalg.norm(g) > 1. else np.array([0., 0., 1.])

    pasture = (meadow > .7) & (slope < EASY)
    for cx, cz in spots(pasture & (clearance > FIELD+14.) & (clearance < 105.), 10, HERD_GAP, 8.):
        breed = rng.choice(BREEDS, p=(.45, .3, .25))
        # A grazing herd moves one way; a few cows look elsewhere. The model's head points along +x.
        heading = rng.uniform(0., 2.*np.pi)
        wanted, tries = rng.integers(*HERD), 0
        while wanted and tries < 160:
            tries += 1
            turn, far = rng.uniform(0., 2.*np.pi), HERD_RADIUS*rng.random()**.7
            px, pz = cx+far*np.cos(turn), cz+far*np.sin(turn)
            if not free(px, pz, COW/2.) or height(x, z, clearance, px, pz) < FIELD or height(x, z, slope, px, pz) > EASY \
                    or height(x, z, meadow, px, pz) < .6:
                continue
            pose = rng.choice(list(POSES), p=list(POSES.values()))
            coat = breed if rng.random() < .8 else rng.choice(BREEDS)
            put(f"cow{pose}{coat}", px, pz, heading+rng.normal(0., .8), COW/2.)
            wanted -= 1
        for _ in range(40):
            turn = rng.uniform(0., 2.*np.pi)
            px, pz = cx+(HERD_RADIUS+3.)*np.cos(turn), cz+(HERD_RADIUS+3.)*np.sin(turn)
            if free(px, pz, 2.5) and height(x, z, clearance, px, pz) > FIELD and height(x, z, slope, px, pz) < EASY:
                put("trough", px, pz, away(px, pz), 2.5)
                break
    # Bales lie in loose rows on the mown ground beside the barns, wood against the weather near the huts.
    for model, hx, _, hz, *axes in homes:
        side, look = np.reshape(axes, (2, 3))
        if model == "barn":
            for row in range(3):
                for k in range(4):
                    spot = np.array([hx, 0., hz])+(18.+13.*k+rng.uniform(-3., 3.))*side+(13.*row-12.+rng.uniform(-3., 3.))*look
                    inside = x[0]+20. < spot[0] < x[-1]-20. and z[0]+20. < spot[2] < z[-1]-20.
                    if inside and free(spot[0], spot[2], 1.2) and height(x, z, clearance, spot[0], spot[2]) > FIELD \
                            and height(x, z, slope, spot[0], spot[2]) < EASY and height(x, z, meadow, spot[0], spot[2]) > .6:
                        put("bale", spot[0], spot[2], rng.uniform(0., 2.*np.pi), 1.2, .05)
        elif model == "hut":
            spot = np.array([hx, 0., hz])+rng.choice([-1., 1.])*9.5*side
            if free(spot[0], spot[2], 2.):
                put("woodpile", spot[0], spot[2], look, 2., .1)
    beside = pasture & (clearance > FIELD-5.) & (clearance < FIELD+6.)
    for px, pz in spots(beside, 5, 600., 3.):
        out = away(px, pz)
        put("cross", px, pz, out, 1.5)
        along = np.cross([0., 1., 0.], out)
        bx, bz = px+2.6*along[0], pz+2.6*along[2]
        # One sits with the back to the mountain: the bench's seat looks down to the road.
        put("bench", bx, bz, -out, 1.2, .03)
    for px, pz in spots(beside, 8, 380., 2.):
        put("signpost", px, pz, rng.uniform(0., 2.*np.pi), 1.)
    # Haymaking: racks in rows across a slope near the road, the tractor beside the first of them.
    for k, (cx, cz) in enumerate(spots((meadow > .75) & (slope < .42) & (clearance > FIELD+12.) & (clearance < 110.), 5, 420., 9.)):
        out = away(cx, cz)
        along = np.cross([0., 1., 0.], out)
        for row in range(3):
            for column in range(6):
                spot = (np.array([cx, 0., cz])+(8.5*(column-2.5)+rng.normal(0., .7))*along+(8.*(row-1)+rng.normal(0., .7))*out)
                if free(spot[0], spot[2], 1.) and height(x, z, clearance, spot[0], spot[2]) > FIELD+2. and \
                        height(x, z, slope, spot[0], spot[2]) < .5 and height(x, z, meadow, spot[0], spot[2]) > .6:
                    put("haystack", spot[0], spot[2], rng.uniform(0., 2.*np.pi), 1., .05)
        if k < 2:
            for hand in (-1., 1.):
                spot = np.array([cx, 0., cz])+hand*30.*along
                if free(spot[0], spot[2], 4.) and height(x, z, slope, spot[0], spot[2]) < .2 and \
                        height(x, z, clearance, spot[0], spot[2]) > FIELD+4.:
                    put("tractor", spot[0], spot[2], along*rng.choice([-1., 1.]), 4.)
                    break
    if not any(r[0] == "tractor" for r in rows):
        for px, pz in spots((meadow > .7) & (slope < .16) & (clearance > FIELD+5.) & (clearance < 110.), 1, 1., 4.):
            put("tractor", px, pz, np.cross([0., 1., 0.], away(px, pz)), 4.)
    for px, pz in spots(pasture & (clearance > FIELD+3.) & (clearance < FIELD+22.), 3, 700., 3.5):
        put("beehouse", px, pz, away(px, pz), 3.5, .1)
    # Sheep also climb where cows do not: a flock keeps close, its lambs among it.
    for cx, cz in spots((meadow > .6) & (slope < .62) & (clearance > FIELD+9.) & (clearance < 95.), 8, 340., 8.):
        heading = rng.uniform(0., 2.*np.pi)
        for _ in range(int(rng.integers(12, 24))):
            turn, far = rng.uniform(0., 2.*np.pi), 13.*rng.random()**.6
            px, pz = cx+far*np.cos(turn), cz+far*np.sin(turn)
            if free(px, pz, .65) and height(x, z, clearance, px, pz) > FIELD and height(x, z, slope, px, pz) < .7:
                put(str(rng.choice(SHEEP, p=(.3, .48, .22))), px, pz, heading+rng.normal(0., .9), .65, .02)
    # Blocks lie where they came to rest: most on the meadow under scree and cliffs.
    pitch = max(x[1]-x[0], z[1]-z[0])
    from track import songalpine
    below = songalpine._blur(rock+scree, max(1, int(round(22./pitch))))
    fallen = (meadow > .5) & (slope < .7) & (clearance > FIELD) & (clearance < 330.)
    for where, count in ((fallen & (below > .12), 110), (fallen & (clearance < 110.), 24)):
        for px, pz in spots(where, count, 9., 2.4):
            put(str(rng.choice(["boulder", "boulderflat", "boulders"], p=(.3, .35, .35))), px, pz,
                rng.uniform(0., 2.*np.pi), 2.4, .4)
    # Flowers grow in drifts of one kind along the verge and into the pasture.
    drifts = spots((meadow > .75) & (slope < .5) & (clearance > 14.) & (clearance < 75.), 90, 24., .5)
    for px, pz in drifts:
        kind = str(rng.choice(["arnica", "daisies", "bells"]))
        for _ in range(rng.integers(3, 7)):
            qx, qz = px+rng.normal(0., 4.), pz+rng.normal(0., 4.)
            if free(qx, qz, .6) and height(x, z, clearance, qx, qz) > 13. and height(x, z, meadow, qx, qz) > .6:
                put(kind, qx, qz, rng.uniform(0., 2.*np.pi), .6)
    return rows


def clear(trees, rows):
    """trees (treefx.placement dicts) without those whose foot or lower branches reach into a building, a herd or anything else of rows.
    Pure."""
    if not trees or not rows:
        return trees
    feet = np.array([[t["pos"][0], t["pos"][2]] for t in trees])
    keep = np.ones(len(trees), bool)
    for model, px, _, pz, *_ in rows:
        room = ROOM[model]+4. if model in ROOM else 4.
        keep &= np.hypot(feet[:, 0]-px, feet[:, 1]-pz) > room
    return [t for t, k in zip(trees, keep) if k]


def fences(pit, left, right, ground):
    """Placement rows of the fence bays along both edges of the verge. Pure.

    ground: (x, z, y) of the finished terrain."""
    rows, deck = [], pit.deck
    for sign, line in ((-1, left), (1, right)):
        distance = np.r_[0., np.cumsum(np.linalg.norm(np.diff(line[:, [0, 2]], axis=0), axis=1))]
        ends = np.linspace(0., distance[-1], max(2, round(distance[-1]/BAY)+1))
        points = np.column_stack([np.interp(ends, distance, line[:, k]) for k in range(3)])
        points[:, 1] = height(*ground, points[:, 0], points[:, 2])
        away = np.array([abs(pit.offset(s)) for s in np.interp(ends, distance, deck.distance)])
        open_ = away > (pit.access_end+PIT_CLEAR if sign > 0 else STAND_CLEAR)
        for k in np.flatnonzero(open_[:-1] & open_[1:]):
            side = (points[k+1]-points[k])/BAY
            if abs(side[1]) > .6:                  # a step in the terrain, not a pasture
                continue
            look = np.cross(side, [0., 1., 0.])
            rows.append(_row("fence", points[k], side, look/np.linalg.norm(look)))
    return rows


def markers(pit, left, right):
    """Placement rows of the marker posts and the edge stones on both verges. Pure.

    left, right: the outer edges of the verge (songscenery.field_edges). The pit apron and the start gate stay free."""
    deck, rows = pit.deck, []
    distance = deck.distance
    bend = songwear.curvature(distance, deck.centre, deck.right)
    snow = deck.centre[:, 1].min()+SNOW*np.ptp(deck.centre[:, 1])
    for sign, rim in ((-1, left), (1, right)):
        edge = songscenery.runoff_edge(pit, sign)
        strip = rim-edge
        foot = edge+strip*(VERGE/np.maximum(np.linalg.norm(strip, axis=1), VERGE))[:, None]
        at, index = 5., 0
        while at < distance[-1]-5.:
            i = int(np.searchsorted(distance, at))
            # The outer edge of a bend lies opposite to the side it turns to.
            stone = abs(bend[i]) > 1/TIGHT and np.sign(bend[i]) == -sign
            offset = abs(pit.offset(distance[i]))
            at += STONE_GAP if stone else BEND_GAP if abs(bend[i]) > 1/300. else POST_GAP
            if offset < (pit.access_end+5. if sign > 0 else 25.):
                continue
            index += 1
            forward = deck.centre[min(i+1, len(distance)-1)]-deck.centre[max(i-1, 0)]
            forward = np.array([forward[0], 0., forward[2]])/np.hypot(forward[0], forward[2])
            # The red reflector (+z) meets the traffic that keeps to this side; the other direction sees white.
            look = -sign*forward
            if stone:
                # Hand-set stones: none stands quite like its neighbour.
                turn = .35*np.sin(index*2.4)
                look = look*np.cos(turn)+np.cross([0., 1., 0.], look)*np.sin(turn)
                model = "mossstone" if index % 3 == 0 else "stone"
            else:
                model = "snowpost" if deck.centre[i, 1] > snow else "post"
            rows.append(_row(model, foot[i]-[0., .04, 0.], np.cross([0., 1., 0.], look), look))
    return rows


def placements(pit, left, right, plan):
    """Every instance of the pass: the buildings, herds and the rest that songalpine.landscape left in plan, the
    fences and the posts."""
    return plan["homes"]+fences(pit, left, right, plan["ground"])+markers(pit, left, right)


def _marker(model, root, materials, images):
    """Add a Library model with its own small colour sheet to root, materials and images."""
    from track import songalpinepit
    source = modeldata.load(Path(ROOT, "assets", LIBRARY[model]+".glb").read_bytes())
    sheet = f"alpine_{model}.png"
    images[sheet] = source.images[0]
    index = len(materials)
    materials.append(kn5.Material("alpine_"+model, "ksPerPixel", 0, 0, 0, songalpinepit._props(),
                                  [("txDiffuse", 0, sheet)]))
    for instance in source.instances:
        turn, shift = instance.transform[:3, :3], instance.transform[:3, 3]
        for k in instance.primitives:
            part = source.primitives[k]
            # Hard edges (smooth False): these sheets shade plastic and split rock by face.
            nodes = obj_to_kn5.mesh_nodes(f"nocol_alpine_{model}_{k}", index, False, part.positions @ turn.T+shift,
                                          part.uvs*[1., -1.], np.asarray(part.indices).reshape(-1, 3))
            for node in nodes:
                node.cast_shadows = 1
            root.children += nodes


def write(ext, rows, air=None):
    """Write the model bank and the placements for map2lap_alpine.lua into the extension folder ext. air: the ways of
    songalpinevillage.settle for map2lap_alpineair.lua, whose ropes join the bank."""
    from track import songalpinepit
    shop = songalpinepit._Shop("alpine_farm", 0)
    root = kn5.Node(1, "alpine", 1, matrix=tuple(np.eye(4).ravel()))
    for model in (*SITES, "church", "inn", "fence", *PROPS, *COWS, *SHEEP, *FLYERS):
        pose, breed = COWS.get(model, (None, None))
        for _, key, p, n, uv, triangles in songalpinepit._parts("alpine_cow"+pose if pose else "alpine_"+model):
            coat = f"alpine_cow{pose}_{breed}.jpg" if pose else f"alpine_{model}_wool.jpg"
            index = shop.get(key) if key != "cow" else shop.picture(model, Path(ROOT, "assets/music", coat).read_bytes())
            root.children += songalpinepit._mesh(f"nocol_alpine_{model}_{key}", index, p, uv, triangles, n)
    if air is not None:
        if air["up"]:
            from track import songalpinevillage
            nodes = obj_to_kn5.mesh_nodes("nocol_alpine_cable_iron", shop.get("iron"), True, *songalpinevillage.strands(air))
            for node in nodes:
                node.cast_shadows = 0
            root.children += nodes
        (ext/"map2lap_alpineair.json").write_text(json.dumps(air, separators=(",", ":"), allow_nan=False))
    materials, images = list(shop.materials), dict(shop.images)
    for model in LIBRARY:
        _marker(model, root, materials, images)
    kn5.write(ext/"map2lap_alpine.kn5", list(images.items()), materials, root)
    (ext/"map2lap_alpine.json").write_text(json.dumps(rows, separators=(",", ":"), allow_nan=False))
