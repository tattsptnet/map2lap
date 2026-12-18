"""Wind-carved song landscapes, oil works and walking beams."""
from collections import defaultdict
from functools import lru_cache

import numpy as np

from track import kn5, obj_to_kn5, songlandscape, songorbit, songroute, songstructures

SHEET = "music_oxide.png"
CROWNS = ("header", "crane", "vents")
ROOFS = ("truss", "pipes", "shade")
EQUIPMENT = ("tank", "column", "still", "flare")
VERGE = ("scree", "thorn", "wreck")
CLIFFS = ("mesa", "butte", "ridgeback")
# Local AC pivots of the walking beam, output shaft and connecting rod in build_wasteland.
PIVOTS = {"beam": (0., 5.7, 0.), "crank": (-4.15, 2.3, 0.), "link": (-3.2, 2.3, 0.)}


def sculpt(x, z, y, clearance, seed):
    """Shape dune fields, sandstone shelves and shallow salt pans in y. Return the salt mask."""
    rng = songorbit._random(seed, "desert wind")
    angle, a, b = rng.uniform(0., 2*np.pi, 3)
    u = x*np.cos(angle)+z[:, None]*np.sin(angle)
    v = z[:, None]*np.cos(angle)-x*np.sin(angle)
    # Regions span several hundred metres so a driver can see the transition ahead.
    region = np.sin(u/176.+a)+.62*np.cos(v/123.+b)+.2*np.sin((u+v)/49.)
    salt = np.clip((-region-.55)*2., 0, 1)
    stone = np.clip((region-.24)*1.6, 0, 1)
    # The long windward ramp folds over into a short slip face at the crest.
    wave = (u/142.+.26*np.sin(v/59.+a)+.15*np.cos((u-v)/75.+b)) % 1.
    dune = 19.*np.minimum(wave/.76, (1.-wave)/.24)
    channels = abs(np.sin(u/31.+np.cos(v/27.))+.4*np.cos(v/11.+b))
    shelf = 39.*np.tanh(2.8*region-2.)+13.*np.minimum(1., channels*2.)
    # Retain the broad grade through a pan, including parallel roads at different heights.
    coarse = songlandscape.resize(y, tuple(max(2, n//14) for n in y.shape))
    pan = songlandscape.resize(coarse, y.shape)
    relief = (1.-salt)*(dune*(1.-stone)+stone*shelf)+salt*(pan-y)
    # A full cell diagonal beyond the garage and bank keeps every pinned vertex intact.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    t = np.clip((clearance-margin)/95., 0., 1.)
    y += t*t*(3.-2.*t)*relief
    return salt


def cliffs(x, z, y, clearance, salt, seed, material):
    """Leave open pans between the bulky mesas, narrow buttes and long eroded ridges."""
    # A rock-free core leaves room for the wide pale surfaces to read from the road.
    dry = np.where(salt > .65, 0., clearance)
    rng = songorbit._random(seed, "mesas")
    nodes = []
    for role, size in zip(CLIFFS, (4.5, 3.8, 4.1)):
        foot = songstructures._parts("wasteland")[role][0]["pos"][:, 1] < 0
        nodes += songlandscape.scatter(x, z, y, dry, rng, "wasteland", role, material,
                                       7, 155., 520., size, world="mars", foot=foot)
    return nodes


def crown(seed, number):
    """Choose one of three silhouettes above the common sign. Pure."""
    return CROWNS[(number+int(songorbit._random(seed, "oil field").integers(3)))%3]


def works(seed, number, count):
    """One crossing and two independent side sockets per bay of oil works number. Pure."""
    rng = songorbit._random(seed, f"oil works/{number}")
    # Rotate the main process and roof vocabulary between neighbouring installations.
    style = CROWNS.index(crown(seed, number))
    roofs = ROOFS[style], ROOFS[(style+1)%3]
    side = int(rng.integers(2))
    flare = int(rng.integers(count))
    plan = []
    for i in range(count):
        roof = roofs[i] if i < 2 else str(rng.choice((*roofs, "", ""), p=[.38,.19,.215,.215]))
        slots = ["", ""]
        if i%3 == 0 or rng.random() < .32:
            slots[side] = EQUIPMENT[style]
        if rng.random() < .24:
            slots[1-side] = EQUIPMENT[(style+1)%3]
        if i == flare:
            slots[1-side] = "flare"
        plan.append((roof, *slots))
    return tuple(plan)


def refinery(deck, layout, materials, seed, effects):
    """Fit the selected sockets to the banked deck. Record the tips of the flare stacks."""
    stations, spans = layout
    groups = defaultdict(list)
    for number, (a, b) in enumerate(spans):
        for i, (roof, left, right) in enumerate(works(seed, number, b-a), a):
            for role, sign in (("arch", 1), ("glass", 1), (roof, 1), (left, -1), (right, 1)):
                if role:
                    groups[role].append((stations[i], sign))
                if role == "flare" and effects is not None:
                    at = (stations[i]+stations[i+1])/2
                    mid, across, up = deck.frame(at)
                    x = 10.15+np.interp(at, deck.distance, deck.extra_width)
                    effects.append(("flare", *(mid+sign*x*across+20.*up)))
        for key in ("gate", crown(seed, number)):
            groups[key].extend(((stations[a], 1), (stations[b], 1)))
    nodes = []
    for role, rows in groups.items():
        at, signs = np.asarray(rows).T
        nodes += module(deck, role, at, signs, (stations[1]-stations[0])/18., materials)
    return nodes


def module(deck, role, at, signs, pitch, materials):
    """Mount a Blender part at longitudinal offsets at on deck."""
    name = "nocol_music_tunnel_lit_lamps" if role == "glass" else "nocol_oil_"+role
    slot = materials["glass" if role == "glass" else "oxide"]
    return songstructures._place(deck, "wasteland", at, signs, pitch, {role: (name, slot)})


@lru_cache(maxsize=None)
def radius(role):
    """Maximum footing radius in metres for a roadside module."""
    p = songstructures._parts("wasteland")[role][0]["pos"]
    return np.hypot(p[:, 0], p[:, 2]).max()


def sites(distance, free, seed):
    """Yield upright objects in open groups behind the barrier. Pure apart from model loading."""
    rng = songorbit._random(seed, "dune verge")
    # Leave room to see across the basin between windrows. A pump occupies one 12 m pad.
    for col, sign in enumerate((-1, 1)):
        for start in np.arange(rng.uniform(24., 110.), distance[-1]-55., 107.):
            for j in range(4):
                at = start+j*14.+rng.uniform(-1., 1.)
                role = str(rng.choice(("scree", "thorn", "scree", "thorn", "wreck")))
                if not j and rng.random() < .26:
                    role = "pump"
                i = np.searchsorted(distance, at)
                size = rng.uniform(.72, 1.06) if role in ("pump", "wreck") else rng.uniform(.7, 1.65)
                r = radius(role)*size
                # Allow three metres around the footprint for the sand drift's taper.
                r += 3.
                offset = r+rng.uniform(1.4, 4.)
                lo, hi = np.searchsorted(distance, distance[i]+np.array([-r-2., r+2.]))
                if free[lo:hi, col].min() <= offset+r:
                    continue
                yaw = sign*np.pi/2+rng.uniform(-.48, .48)
                yield i, role, sign, offset, 0., size, size, size, yaw


def pump(material, number=0, matrix=None):
    """Group a pump with three moving bearings local to the same footing."""
    root = kn5.Node(1, f"M2L_PUMP_{number}", 1, matrix=tuple((np.eye(4) if matrix is None else matrix).ravel()))
    for role in ("pump", *PIVOTS):
        v, f = songstructures._parts("wasteland")[role]
        pivot = np.array(PIVOTS.get(role, (0., 0., 0.)))
        nodes = obj_to_kn5.mesh_nodes(f"nocol_oil_{role}_{number}", material, True, v["pos"]-pivot,
                                      v["uv"]*[1., -1.], f, normals=v["normal"])
        for node in nodes:
            node.cast_shadows = 0
        if role in PIVOTS:
            local = np.eye(4)
            local[3, :3] = pivot
            nodes = [kn5.Node(1, f"M2L_{role.upper()}_{number}", 1, matrix=tuple(local.ravel()), children=nodes)]
        root.children.extend(nodes)
    return root


def _drifts(sites, terrain, material):
    """Feather raised pads of wind-packed sand into the local ground beneath the rim."""
    if not sites:
        return []
    x, z, y = terrain
    centres, radii = zip(*sites)
    centres = np.asarray(centres)
    a = np.arange(12)*np.pi/6.
    direction = np.stack((np.cos(a), np.zeros_like(a), -np.sin(a)), axis=1)
    # A flat inner ring supports the whole base. Bury only the outer ring.
    rings = [centres[:, None]+(np.asarray(radii)[:, None, None]+extra)*direction+[0., h, 0.]
             for extra, h in ((0., .02), (1.7, -.75), (3., -2.))]
    points = np.concatenate([centres[:, None], *rings], axis=1)
    songlandscape.embed(points, np.arange(points.shape[1])>24, x, z, y)
    faces = []
    for i in range(12):
        a, b = 1+i, 1+(i+1)%12
        faces.append((0,a,b))
        for _ in range(2):
            faces.extend(((a,a+12,b), (b,a+12,b+12)))
            a, b = a+12, b+12
    nodes = []
    for start in range(0, len(points), 32):
        group = points[start:start+32]
        triangles = np.asarray(faces)+(37*np.arange(len(group)))[:, None, None]
        p = group.reshape(-1, 3)
        uv = (p[:, (0, 2)]-[x[0],z[0]])/[np.ptp(x),-np.ptp(z)]
        nodes += obj_to_kn5.mesh_nodes(f"nocol_mars_drift_{start}", material, True, p, uv, triangles.reshape(-1, 3))
    return nodes


def roadside(pit, left, right, layout, seed, material, terrain, effects, ground_material):
    """Set each windrow on the ground behind the actual left and right barrier lines."""
    deck = pit.deck
    plan = deck.centre[:, (0, 2)]
    along = np.gradient(plan, axis=0)
    # Search beyond a whole pump footprint and its setback on both sides.
    room = songroute._room(plan, np.arctan2(along[:, 0], -along[:, 1]), deck.width.max()+32.)
    rims = np.stack((left, right), axis=1)
    free = room-np.linalg.norm(rims-deck.centre[:, None], axis=2)
    d = deck.distance
    free[abs(pit.offset(d)) <= pit.access_end+18.] = 0.
    stations, spans = layout
    for a, b in spans:
        free[(d >= stations[a]-12.) & (d <= stations[b]+12.)] = 0.
    groups, nodes, pads = defaultdict(list), [], []
    number = 0
    for i, role, sign, offset, _, size, _, _, yaw in sites(d, free, seed):
        rightward = songstructures._unit(deck.right[i]*[1., 0., 1.])
        base = rims[i, int(sign>0)]+sign*offset*rightward
        # The basin can be several metres below a banked road. A windrow
        # keeps debris above the rail and its lower skirt follows the hillside.
        base[1] += .55 if role == "pump" else 1.15
        pads.append((base, radius(role)*size))
        across = rightward*np.cos(yaw)-np.cross(rightward, [0.,1.,0.])*np.sin(yaw)
        matrix = np.eye(4)
        matrix[:3,:3] = np.array([across, [0.,1.,0.], np.cross(across, [0.,1.,0.])])*size
        matrix[3,:3] = base
        if role == "pump":
            nodes.append(pump(material, number, matrix))
            number += 1
        else:
            groups[role].append(matrix)
        if effects is not None and role == "scree":
            effects.append(("sand", *base))
    for role, poses in groups.items():
        v, f = songstructures._parts("wasteland")[role]
        for k in range(0, len(poses), 32):
            transforms = np.asarray(poses[k:k+32])
            points = v["pos"]@transforms[:,:3,:3]+transforms[:,3:4,:3]
            nodes += songlandscape.instances(f"mars_{role}_{k}", material, points, v["uv"], f)
    return nodes+_drifts(pads, terrain, ground_material)
