"""Song rainforests, with close roadside growth and villages among the kapoks."""
import io

import numpy as np
from PIL import Image

from track import songlandscape, songorbit, songroute, songscenery, songstructures


def _hills(x, z, y, clearance, seed):
    """Raise the far slopes of y into rounded hills overlooking the racing corridor."""
    rng = songorbit._random(seed, "rainforest")
    # Keep one full terrain diagonal clear even on a long song with coarser ground cells.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    t = np.clip((clearance-margin)/280., 0., 1.)
    relief = np.full_like(y, -38.)
    # Large rounded ridges, then smaller uneven shoulders where the canopy breaks the skyline.
    for size, height in ((176., 91.), (75., 32.), (30., 9.)):
        shape = np.ceil(np.array([np.ptp(z), np.ptp(x)])/size).astype(int)
        field = songlandscape.resize(rng.standard_normal(shape), y.shape)
        relief += height*(1.+np.tanh(field))*.5
    y += t*t*(3.-2.*t)*relief
    # Two low, curving shelves lift the understory above the barriers and separate
    # the small flowers from the forest behind them. Each rises over several cells.
    distance = clearance-margin
    for start, height in ((0., 3.), (45., 4.)):
        t = np.clip((distance-start)/(31.+7.*np.sin(x/69.+z[:, None]/51.)), 0., 1.)
        y += height*t*t*(3.-2.*t)


def _forest_floor(x, z, y, clearance, shade, seed):
    """Ground map over the entire basin, from shaded track margins to moss and tree shadows. Pure."""
    rng = songorbit._random(seed, "moss")
    shape = (2048, 2048)
    dz, dx = np.gradient(y, z, x)
    slope = np.hypot(dx, dz)
    light = songlandscape.resize((.18*dx-.29*dz-.17*slope)/np.hypot(1., slope), shape)
    humus = songlandscape.resize(rng.standard_normal((72, 81)), shape)
    moss = songlandscape.resize(rng.standard_normal((354, 337)), shape)
    grain = rng.standard_normal(shape, dtype="f")
    # The grassy verge stays behind the loose gravel, even where the pits widen the road.
    grass = np.clip((songlandscape.resize(clearance, shape)-34.+3.*humus+moss)/20., 0., 1.)
    value = .56+light+.076*humus+.073*moss+.067*grain-.29*songlandscape.resize(shade, shape)
    colours = np.array([[9, 36, 39], [12, 64, 53], [37, 98, 54], [84, 138, 49], [143, 174, 77]])
    pixels = np.empty((*shape, 3), dtype="uint8")
    for channel, (ramp, loam) in enumerate(zip(colours.T, (49., 78., 40.))):
        gravel = loam+7.*humus+8.*moss+10.*grain
        tint = np.interp(value, np.linspace(0., 1., len(ramp)), ramp)
        pixels[:, :, channel] = np.clip(gravel+grass*(tint-gravel), 0., 255.)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=91)
    return stream.getvalue()


def _plant(role, x, z, y, i, j, scales, rng, material):
    """Rotate each plant about its collar on the terrain, extending only physical roots."""
    vertices, faces = songstructures._parts("jungle")[role]
    a, b, c = vertices["pos"].T
    angle = rng.uniform(-np.pi, np.pi, scales.shape)
    cos, sin = np.cos(angle)*scales, np.sin(angle)*scales
    height = scales*rng.uniform(.83, 1.17, scales.shape)
    points = np.stack((x[i, None]+cos*a-sin*c, y[j, i, None]+height*b,
                       z[j, None]+sin*a+cos*c), axis=2).astype("f")
    # Broad transparent cards put the stem at their centre, buried at a grid vertex.
    # Dropping their outer corners to the slope stretches the crown down a cliff.
    if role in ("banyan", "flame", "screw", "bamboo", "fan", "bloom", "canopy"):
        songlandscape.embed(points, b < 0., x, z, y, depth=.2)
    return songlandscape.instances("jungle_"+role, material, points, vertices["uv"], faces)


def _habitats(x, z, rng):
    """Planting bands, cluster maps and population limits for the whole song."""
    def patches(metres):
        shape = np.ceil(np.array([np.ptp(z), np.ptp(x)])/metres).astype(int)
        return songlandscape.resize(rng.standard_normal(shape), (len(z), len(x)))

    # Large breaks in the tree line reveal the skyline. Smaller clumps of a single
    # flowering species grow in the light between trunks, with grass in the gaps.
    woods = patches(180.)+.35*patches(58.)
    flowers = patches(37.)
    forest = woods > .08
    fringe = woods > -.58
    glade = woods < .64
    # Material offset, whole-lap cap, density per grid site, distances in metres,
    # maximum scale and suitable patches. Keep detailed branches nearest the car.
    return (
        ("banyan", 1, 45, .012, 92., 158., 1.13, glade),
        ("flame", 1, 51, .013, 84., 155., 1.12, fringe),
        ("screw", 1, 38, .021, 69., 103., 1.22, glade),
        ("fan", 0, 54, .02, 73., 126., 1.16, fringe),
        ("bloom", 0, 46, .018, 78., 141., 1.26, flowers > .35),
        ("bamboo", 1, 150, .12, 72., 152., 1.19, forest & (flowers < 0.)),
        ("monstera", 1, 115, .085, 62., 97., 1.24, fringe),
        ("fern", 0, 138, .084, 62., 92., 1.46, glade),
        ("rosette", 1, 105, .083, 61., 87., 1.36, glade),
        ("orchid", 0, 300, .59, 60., 88., 1.04, flowers > .95),
        ("ginger", 0, 300, .55, 62., 93., 1.12, flowers < -.92),
        ("grass", 1, 1900, .47, 57., 96., 1.14, flowers < .89),
        # Fill lower slopes above the verge, keeping gaps on distant ridges.
        ("canopy", 1, 980, .225, 77., 177., 1.29, woods > -1.6),
        ("grove", 2, 2400, .11, 156., 520., 1.13, forest),
        ("ridge", 2, 1550, .072, 146., 392., 1.39, forest & (flowers < .47)),
    )


def _shade(shade, x, z, i, j, radius):
    """Project soft crown shadows at grid sites (j, i), in metres on the terrain."""
    # Keep sub-cell plants faint so a tuft never shades an entire terrain cell.
    dx, dz = x[1]-x[0], z[1]-z[0]
    opacity = np.minimum(1., radius/min(dx, dz))
    reach = int(np.ceil(radius.max()/min(dx, dz)))
    for a in range(-reach, reach+1):
        for b in range(-reach, reach+1):
            t = ((a*dx)**2+(b*dz)**2)/radius**2
            mask = t < 1.
            rows, cols = j[mask]+b, i[mask]+a
            shadow = opacity[mask]*(1.-t[mask])**2
            shade[rows, cols] = np.maximum(shade[rows, cols], shadow)


def _forest(x, z, y, clearance, seed, material):
    """Plant understory, emergent flowers, the canopy and distant forest. Return meshes and shade."""
    rng = songorbit._random(seed, "groves")
    edge = np.minimum(np.minimum(x-x[0], x[-1]-x), np.minimum(z-z[0], z[-1]-z)[:, None])
    occupied = np.zeros_like(y, dtype=bool)
    shade = np.zeros_like(y, dtype="f")
    nodes = []
    habitats = _habitats(x, z, rng)
    for role, offset, count, density, low, high, size, habitat in habitats:
        v = songstructures._parts("jungle")[role][0]["pos"]
        radius = np.hypot(v[:, 0], v[:, 2]).max()*size
        # The widest crown reaches about 50 m. Its centre and the 50 m pit reserve still
        # fit inside the 130 m radial samples of songmars._corridor.
        sites = np.flatnonzero((edge > radius) & (clearance > max(low, radius+50.)) &
                               (clearance < high) & habitat & ~occupied)
        number = min(count, int(np.ceil(density*len(sites))))
        if not number:
            continue
        if role in ("banyan", "flame", "screw"):
            j, i = songlandscape._spread(x, z, sites, number, rng)
        else:
            j, i = np.unravel_index(rng.choice(sites, number, replace=False), y.shape)
        occupied[j, i] = True
        scales = rng.uniform(.58, 1., (len(i), 1))*size
        nodes += _plant(role, x, z, y, i, j, scales, rng, material+offset)
        _shade(shade, x, z, i, j, scales[:, 0]*radius/size)
    return nodes, shade


def landscape(x, z, y, clearance, seed, material):
    """Sculpt y and return the jungle's KN5 materials, packed textures and scenery."""
    _hills(x, z, y, clearance, seed)
    nodes, shade = _forest(x, z, y, clearance, seed, material+1)
    images = [("music_moss.jpg", _forest_floor(x, z, y, clearance, shade, seed)),
              songstructures.diffuse_texture("jungle", "fan", "music_jungle.png"),
              songstructures.diffuse_texture("jungle", "banyan", "music_forest.png")]
    materials = [songscenery._light_material("music_jungle_floor", (.41, .56, .42), images[0][0], lit=True)]
    # Keep the summit trees cooler than the sunlit palms in the foreground.
    for name, sheet, light in (("leaves", 1, (.47, .55, .44)), ("forest", 2, (.34, .47, .42)),
                               ("ridge", 2, (.26, .32, .43))):
        leaves = songscenery._light_material("music_jungle_"+name, light, images[sheet][0], lit=True)
        leaves.shader, leaves.alpha_tested = "ksPerPixelAT", 1
        leaves.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
        materials.append(leaves)
    return materials, images, nodes


def stretches(layout):
    """Start and end metres of each eligible span in the original full-width layout. Pure."""
    stations, spans = layout
    return [(stations[a], stations[b]) for a, b in spans]


def settings(seed, count):
    """Draw count village and forest scenes from the song seed. Pure."""
    # Four in five contain homes. The mixed draw adds a closing canopy over the village.
    return songorbit._random(seed, "villages").choice(
        ["village", "mixed", "forest"], count, p=[.5, .3, .2]).tolist()


def opening(distance, zones, pit=None):
    """Fraction of the original gravel left along distance, with the pit apron held open. Pure."""
    width = np.ones_like(distance, dtype=float)
    for start, end in zones:
        # A 96 m approach matches Live's gravel taper. Keep the last sixth (2 m
        # on a full field) to recover beyond the shoulder before the village rail.
        t = np.clip(np.maximum(start-distance, distance-end)/96., 0., 1.)
        width = np.minimum(width, t)
    if pit is not None:
        # The first eligible rib can be only 22 m beyond pit access. Finish the
        # taper inside that stretch instead of narrowing the pit exit.
        width = np.maximum(width, np.clip(1.-(abs(pit.offset(distance))-pit.access_end)/96., 0., 1.))
    return (1.+5.*width*width*(3.-2.*width))/6.


def runoff(distance, field, zones, pit):
    """Gravel on both sides of the installed Jungle road, in metres. Pure."""
    return np.broadcast_to(field, (len(distance), 2))*opening(distance, zones, pit)[:, None]


# Half widths of the eaves in metres, including the end caps of the rafters.
_HOMES = {"lodge": 5., "market": 4.7, "hall": 5.8, "longhouse": 7.1, "roundhouse": 5.3, "granary": 3.7}
_KAPOKS = ("kapok", "kapok_wide", "kapok_fork")
# Crown radii of the freely turning trees behind the verge, in metres.
_BACK_ROW = {"raintree": 17., "areca": 12., "treefern": 8.}
_DEPTH = {**_BACK_ROW, **dict.fromkeys(_KAPOKS, 21.), "fringe": 4., "heliconia": 7.}


def _village(a, b, sign, opposite, rng):
    """Group two to four verandas around a clearing between stations a and b."""
    at = a+rng.uniform(4., 9.)
    recent = []
    while at < b:
        count = rng.integers(2, 5)
        for j in range(count):
            # Most roofs extend five metres from the centre. Exclude matching
            # houses across a longhouse width, allowing for station rounding.
            facing = {name for station, name in opposite if abs(at+5.-station) < 15.}
            role = str(rng.choice([name for name in _HOMES if name not in recent and name not in facing]))
            recent = [*recent[-1:], role]
            size = rng.uniform(.81, 1.07)
            half = _HOMES[role]*size
            at += half
            if at+half > b-3.:
                return
            # The end houses face the shared clearing. Set the middle houses
            # back by a veranda depth and keep the near roof corners off the rail.
            turn = sign*(2*j/(count-1)-1)*rng.uniform(.13, .39)
            setback = rng.uniform(3.8, 6.2) if 0 < j < count-1 else rng.uniform(.95, 2.8)
            yield at, role, max(setback, .85+half*abs(np.sin(turn))), size, turn
            # Allow for station rounding and a slightly shorter inside bend.
            at += half+rng.uniform(4., 7.)
        # A break about one house wide separates neighbouring clusters.
        at += rng.uniform(9., 17.)


def _avenue(a, b, kind, sign, opposite, rng):
    """Frontages and overhanging trees on one side of a stretch, in metres."""
    if kind != "forest":
        yield from _village(a, b, sign, opposite, rng)
    if kind != "village":
        # The longest bough still reaches across the road at a half-radian turn.
        previous = None
        at = a+rng.uniform(6., 14.)
        while at < b-6.:
            role = str(rng.choice([tree for tree in _KAPOKS if tree != previous]))
            previous = role
            # In mixed villages leave space for the raised floor behind each veranda.
            offset = rng.uniform(13., 16.) if kind == "mixed" else rng.uniform(4., 6.)
            yield at, role, offset, rng.uniform(.96, 1.13), rng.uniform(-.51, .51)
            at += rng.uniform(18., 31.) if kind == "mixed" else rng.uniform(13., 23.)
    for at in np.arange(a+6., b-4., 10.):
        yield at, "fringe", 1., rng.uniform(.6, 1.) if kind != "forest" else 1.18
        if rng.random() < .25:
            yield at, "heliconia", 1.3, rng.uniform(.7, 1.)


def sites(distance, zones, free, seed):
    """Roadside model placements shared by installed and streamed scenery. Pure."""
    rng = songorbit._random(seed, "rainforest edge")
    # Check room along the footprint on both sides, including tight bends.
    kinds = settings(seed, len(zones))
    left_homes = [[] for _ in zones]
    for col, sign in enumerate((-1, 1)):
        def add(at, role, offset, scale, turn=0.):
            # The wide heliconia blades sweep back toward the flaring wall.
            # Allow half a metre extra on top of the gap for the narrow ferns.
            if role == "heliconia":
                offset += .55
            elif role == "thicket":
                # At full turn the low leaves can sweep 4.62 m towards a 40%
                # flare. Leave another 30 cm for the cap on the barrier.
                offset = max(offset, 4.65*scale+.3)
            i = np.searchsorted(distance, at)
            # The houses and verge plants fit within a 12 m radius. The kapok
            # reaches 21 m behind its anchor, with the longer arm over the road.
            depth = _DEPTH.get(role, 12.)
            reach = max(12., depth*scale)
            lo, hi = np.searchsorted(distance, [at-reach, at+reach])
            if i >= len(distance)-1 or free[lo:hi, col].min() < offset+depth*scale:
                return
            height = scale*rng.uniform(.97, 1.17)
            if role in _KAPOKS:
                # Raise the lowest vines above the high side of a banked six-lane road.
                height = max(1.12, height)
            yield i, role, sign, offset, 0., scale, height, scale, turn+(np.pi if sign < 0 else 0.)

        for (start, end), kind, homes in zip(zones, kinds, left_homes):
            opposite = homes if sign > 0 else ()
            for args in _avenue(start, end, kind, sign, opposite, rng):
                for site in add(*args):
                    if sign < 0 and site[1] in _HOMES:
                        homes.append((distance[site[0]], site[1]))
                    yield site
        # Fill the gap between the low hedge and the first hillside trees.
        # Space trunks by about one crown diameter, with a cap for long songs.
        pitch = max(22., distance[-1]/220.)
        for at in np.arange(18., distance[-1]-18., pitch):
            role = str(rng.choice(list(_BACK_ROW)))
            yield from add(at+rng.uniform(-7., 7.), role, rng.uniform(21., 31.),
                           rng.uniform(.83, 1.18), rng.uniform(-np.pi, np.pi))
        # Clusters with occasional gaps, all along the route between villages.
        # Stretch the spacing on extended songs to bound the number of copies.
        pitch = max(13., distance[-1]/400.)
        for at in np.arange(14., distance[-1]-14., pitch):
            at += rng.uniform(-3., 3.)
            inside = any(a-6. < at < b+6. for a, b in zones)
            if rng.random() < .77:
                yield from add(at, "thicket", 16. if inside else 5., rng.uniform(.92, 1.48), rng.uniform(-.16, .16))
            if inside:
                continue
            if rng.random() < .78:
                yield from add(at, "heliconia" if rng.random() < .19 else "fringe", 1.6, rng.uniform(.74, 1.18))
            if rng.random() < .16:
                yield from add(at, "palm", 5., rng.uniform(.8, 1.32), rng.uniform(-.44, .44))


def roadside(pit, left, right, zones, seed, first, terrain=None):
    """Fit upright Blender modules to the two barrier lines and bury their roots in terrain."""
    deck = pit.deck
    plan = deck.centre[:, (0, 2)]
    along = np.gradient(plan, axis=0)
    # Search an extra 52 m for the full second row of canopy behind the wall.
    room = songroute._room(plan, np.arctan2(along[:, 0], -along[:, 1]), deck.width.max()+52.)
    rims = np.stack((left, right), axis=1)
    free = room-np.linalg.norm(rims-deck.centre[:, None], axis=2)
    # Keep a full kapok crown clear of the grandstand at both pit mouths.
    free[abs(pit.offset(deck.distance)) <= pit.access_end+18.] = 0.
    by_role = {}
    for i, role, sign, offset, _, scale, height, _, yaw in sites(deck.distance, zones, free, seed):
        by_role.setdefault(role, []).append((i, sign, offset, scale, height, yaw))
    nodes = []
    for role, copies in by_role.items():
        nodes.extend(_modules(role, copies, deck, rims, first, terrain))
    image = songstructures.diffuse_texture("rainforest", "lodge", "music_rainforest.png")
    paint = songscenery._light_material("music_rainforest", (.81, .78, .68), image[0], lit=True)
    paint.shader, paint.alpha_tested = "ksPerPixelAT", 1
    paint.props.append(("ksAlphaRef", .4, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)))
    return [paint], [image], nodes


def _modules(role, copies, deck, rims, first, terrain):
    """Place copies of one Blender role upright beside the banked deck."""
    nodes = []
    vertices, faces = songstructures._parts("rainforest")[role]
    x, y, z = vertices["pos"].T
    indices, signs, offsets, sizes, heights, yaw = np.array(sorted(copies)).T
    rows = indices.astype(int)
    # Match the upright Live transform. Turn the model around its anchor,
    # leaving its setback perpendicular to the road on both sides.
    right = songstructures._unit(deck.right[rows]*[1., 0., 1.])
    origin = rims[rows, (signs > 0).astype(int)]+right*(signs*offsets)[:, None]
    across = right*np.cos(yaw[:, None])-np.cross(right, [0., 1., 0.])*np.sin(yaw[:, None])
    back = np.cross(across, [0., 1., 0.])
    # Batch nearby models for culling without a lap-sized array of leaf vertices.
    for start in range(0, len(rows), 32):
        k = slice(start, start+32)
        p = origin[k, None]+sizes[k, None, None]*(across[k, None]*x[:, None]+back[k, None]*z[:, None])
        p[:, :, 1] += heights[k, None]*y
        if terrain is not None and np.any(y < -2.):
            songlandscape.embed(p, y < -2., *terrain)
        nodes += songlandscape.instances(f"rainforest_{role}_{start}", first, p, vertices["uv"], faces)
    return nodes


def fireflies(ext, pit, left, right, seed):
    """Write scattered swarm centres just behind the barriers for the installed track."""
    rng = songorbit._random(seed, "fireflies")
    d = pit.deck.distance
    # Roughly one visible swarm per side in a 60 m view. Their 2 m drift stays off the road.
    rows = np.searchsorted(d, np.arange(0., d[-1], 29.))
    rows = rows[abs(pit.offset(d[rows])) > pit.access_end]
    sign = rng.choice([-1, 1], size=(len(rows), 1))
    edge = np.where(sign < 0, left[rows], right[rows])
    centres = edge+sign*2.4*songstructures._unit(pit.deck.right[rows]*[1., 0., 1.])
    np.savetxt(ext/"map2lap_fireflies.csv", centres, delimiter=",", fmt="%.3f")
