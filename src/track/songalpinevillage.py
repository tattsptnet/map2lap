"""The village, the inn and the cable car of the Alpine pass, and what flies above it.

settle chooses their places on the finished grid, levels a plot under each building, as people do on a slope, and returns
the ground with their placement rows (songalpinefarm.write). tools/data/music/build_alpine_village.py models them; cabin,
tower and station are the Editor's Library models of a four-seat gondola (assets/cableways). map2lap_alpineair.lua moves
the cabins and flyers along the ways in plan["air"].
"""
import numpy as np

from track import songalpinefarm as farm, songorbit, songpit

# Metres from the road for the church and the inn's middle; the inn's terrace reaches 20 m towards the road.
CHURCH_BAND, INN_BAND = (85., 230.), (64., 92.)
# Houses stand this far from the church's middle.
HOUSES = (33., 74.)
# A plot's slope runs out over this many metres.
BLEND = 11.
# The cable: rope height on a tower and in a station above its foot, half the gauge and sag (metres per squared metre of
# span, about 2 % of a 200 m span).
TOWER, STATION, GAUGE, SAG = 11.11, 5.02, 2.35, .00009
LENGTH, RISE, SPAN = (380., 1150.), (60., 480.), 520.
# At a mountain's foot the rope pulls up from its tower, whose wheels then hold it down: its slope grows by at most this.
HOLLOW = .3
# The rope's least height: a cabin hangs 3.1 m below it. Over the road cars, and the eyes of their drivers, want more.
CLEAR, OVER_ROAD, ROAD = 6.2, 8.2, 24.
PITCH, CABINS, SPEED = 6., 62., 5.


def level(x, z, y, px, pz, radius, height=None):
    """y with the ground within radius of px, pz at one height, by default its mean there, easing out over BLEND. Pure."""
    far = np.hypot(x[None, :]-px, z[:, None]-pz)
    inside = far < radius
    if height is None:
        height = y[inside].mean()
    t = np.clip((radius+BLEND-far)/BLEND, 0., 1.)
    share = t*t*(3.-2.*t)
    return y*(1.-share)+height*share


def _away(x, z, clearance, px, pz, step=8.):
    """The level direction from the nearest road to px, pz, None midway between two roads. Pure."""
    g = np.array([farm.height(x, z, clearance, px+step, pz)-farm.height(x, z, clearance, px-step, pz), 0.,
                  farm.height(x, z, clearance, px, pz+step)-farm.height(x, z, clearance, px, pz-step)])
    return g/np.linalg.norm(g) if np.linalg.norm(g) > step else None


def _rope(s, height, gaps=None):
    """Heights of the sagging rope over supports at s, sampled at gaps (default s). Pure."""
    gaps = s if gaps is None else gaps
    k = np.clip(np.searchsorted(s, gaps, "right")-1, 0, len(s)-2)
    span = s[k+1]-s[k]
    t = (gaps-s[k])/span
    return height[k]*(1.-t)+height[k+1]*t-4.*SAG*span**2*t*(1.-t)


def supports(s, ground, need, allowed):
    """Fewest towers that carry the rope over need: indices into s from the valley station to the top, or None.

    s: metres along the line. ground, need: its height and the rope's least one at each. allowed: where a tower may
    stand. Pure."""
    posts = np.r_[0, np.flatnonzero(allowed), len(s)-1]
    posts = np.unique(posts)
    tops = ground[posts]+TOWER
    tops[0], tops[-1] = ground[0]+STATION, ground[-1]+STATION
    best, before = np.full(len(posts), np.inf), np.zeros(len(posts), int)
    best[0] = 0.
    for b in range(1, len(posts)):
        for a in range(b-1, -1, -1):
            span = s[posts[b]]-s[posts[a]]
            if span > SPAN:
                break
            if not np.isfinite(best[a]) or best[a]+1. >= best[b]:
                continue
            at = np.arange(posts[a]+1, posts[b])
            t = (s[at]-s[posts[a]])/span
            if np.all(tops[a]*(1.-t)+tops[b]*t-4.*SAG*span**2*t*(1.-t) >= need[at]):
                best[b], before[b] = best[a]+1., a
    if not np.isfinite(best[-1]):
        return None
    chain = [len(posts)-1]
    while chain[-1]:
        chain.append(before[chain[-1]])
    chain = np.array(chain[::-1])
    grade = np.diff(tops[chain])/np.diff(s[posts[chain]])
    if len(grade) > 1 and np.max(np.diff(grade)) > HOLLOW:
        return None
    return posts[chain], tops[chain]


def cableway(x, z, y, clearance, weights, rows, rng, pit=None):
    """The cable car's line: (feet, rope heights) of its supports, valley first, or None where no slope suits it.

    It starts on a meadow near the road and climbs to a shoulder of the mountain, over the road where it can. rows: the
    buildings to keep away from. Pure."""
    from track import songalpine
    meadow = weights[0]
    # The lie of the land over a building's length, not its every step.
    dz, dx = np.gradient(songalpine._blur(y, max(1, int(round(18./max(x[1]-x[0], z[1]-z[0]))))), z, x)
    slope = np.hypot(dx, dz)
    houses = np.array([[r[1], r[3]] for r in rows]) if rows else np.empty((0, 2))
    starts = np.flatnonzero((meadow > .6) & (clearance > 62.) & (clearance < 170.) & (slope < .45))
    if not len(starts):
        return None
    found = []
    for cell in rng.choice(starts, min(len(starts), 420), replace=False):
        j, i = divmod(int(cell), len(x))
        for angle in rng.uniform(0., 2*np.pi, 14):
            d = np.array([np.cos(angle), np.sin(angle)])
            far = np.arange(LENGTH[0], LENGTH[1], 40.)
            px, pz = x[i]+far*d[0], z[j]+far*d[1]
            ok = (px > x[0]+60.) & (px < x[-1]-60.) & (pz > z[0]+60.) & (pz < z[-1]-60.)
            if not ok.any():
                continue
            px, pz, far = px[ok], pz[ok], far[ok]
            rise = farm.height(x, z, y, px, pz)-y[j, i]
            ok = ((rise > RISE[0]) & (rise < RISE[1]) & (rise/far > .12) & (rise/far < .62)
                  & (farm.height(x, z, slope, px, pz) < .6)
                  & (farm.height(x, z, clearance, px, pz) > 60.))
            for k in np.flatnonzero(ok)[-2:]:
                line = np.linspace(0., far[k], 24)
                near = farm.height(x, z, clearance, x[i]+line*d[0], z[j]+line*d[1])
                # One that crosses the road is the one to remember; else the closer, the better seen.
                found.append((-(250. if near.min() < 8. else 0.)+.5*near.mean()-400.*rise[k]/far[k]+.6*clearance[j, i], x[i], z[j], d, far[k]))
    for _, ax, az, d, length in sorted(found, key=lambda f: f[0])[:160]:
        s = np.linspace(0., length, int(length/PITCH)+1)
        px, pz = ax+s*d[0], az+s*d[1]
        ground, near = farm.height(x, z, y, px, pz), farm.height(x, z, clearance, px, pz)
        if len(houses):
            gap = np.min(np.hypot(px[:, None]-houses[:, 0], pz[:, None]-houses[:, 1]), axis=0)
            if gap.min() < 24. or np.hypot(houses[:, 0]-ax, houses[:, 1]-az).min() < 42.:
                continue
        over = near < 16.
        if over.any():
            if pit is not None:
                deck = pit.deck
                beside = [np.hypot(deck.centre[:, 0]-a, deck.centre[:, 2]-b).argmin() for a, b in zip(px[over], pz[over])]
                if np.abs(pit.offset(deck.distance[beside])).min() < songpit.ACCESS_END+90.:
                    continue
        edge = np.minimum(s, length-s)
        need = ground+np.where(over, OVER_ROAD, np.minimum(CLEAR, 3.9+edge*.12))
        # The road rides on its bed: the ground beside it may lie a little lower than the deck.
        need += 1.5*over
        firm = farm.height(x, z, slope, px, pz) < .8
        chain = supports(s, ground, need, (near > ROAD) & firm & (edge > 24.))
        if chain is not None:
            return np.column_stack((px[chain[0]], ground[chain[0]], pz[chain[0]])), chain[1]
    return None


def ropes(feet, heights):
    """Both strands between the stations as evenly spaced points: (up, down), each from the valley to the top, and five
    metres on into the stations, where the cabins change sides unseen. Pure."""
    along = feet[-1]-feet[0]
    length = np.hypot(along[0], along[2])
    d = np.array([along[0], along[2]])/length
    s = np.hypot(feet[:, 0]-feet[0, 0], feet[:, 2]-feet[0, 2])
    fine = np.linspace(0., length, 2000)
    rise = _rope(s, heights, fine)
    fine, rise = np.r_[-5., fine, length+5.], np.r_[rise[0], rise, rise[-1]]
    way = np.r_[0., np.cumsum(np.hypot(np.diff(fine), np.diff(rise)))]
    even = np.linspace(0., way[-1], int(way[-1]/PITCH)+1)
    at, high = np.interp(even, way, fine), np.interp(even, way, rise)
    side = np.array([-d[1], d[0]])*GAUGE
    return tuple(np.column_stack((feet[0, 0]+at*d[0]+sign*side[0], high, feet[0, 2]+at*d[1]+sign*side[1]))
                 for sign in (1., -1.))


def flyers(x, z, y, clearance, seed):
    """The circles of paragliders, balloons and buzzards: more of them on longer roads. Pure."""
    rng = songorbit._random(seed, "alpine/flyers")
    result = []
    size = np.hypot(x[-1]-x[0], z[-1]-z[0])
    turn = np.linspace(0., 2*np.pi, 25)
    kinds = (("glider", 3, (110., 420.), (45., 80.), (45., 110.), 9.5, .42, 5., 420.),
             ("balloon", 2, (150., 600.), (90., 150.), (90., 170.), 1.2, 0., 4., 900.),
             ("buzzard", 4, (25., 95.), (16., 30.), (20., 38.), 8.5, .5, 2., 260.))
    for model, count, band, radius, above, speed, bank, bob, gap in kinds:
        cells, chosen = np.flatnonzero((clearance > band[0]) & (clearance < band[1])), []
        wanted = int(np.clip(round(count*size/3500.), min(count, 2), 3*count))
        for cell in rng.permutation(cells)[:3000]:
            if len(chosen) == wanted:
                break
            j, i = divmod(int(cell), len(x))
            r = rng.uniform(*radius)
            px, pz = x[i]+r*np.cos(turn), z[j]+r*np.sin(turn)
            if not (x[0] < px.min() and px.max() < x[-1] and z[0] < pz.min() and pz.max() < z[-1]):
                continue
            if any(np.hypot(x[i]-a, z[j]-b) < gap for a, b in chosen):
                continue
            chosen.append((x[i], z[j]))
            top = farm.height(x, z, y, px, pz).max()
            result.append(dict(model=model, x=round(float(x[i]), 2), y=round(float(top+rng.uniform(*above)+bob), 2),
                               z=round(float(z[j]), 2), r=round(float(r), 2), speed=speed, bank=bank, bob=bob,
                               turn=int(rng.choice((-1, 1))), phase=round(float(rng.uniform(0., 2*np.pi)), 3)))
    return result


def settle(x, z, y, clearance, weights, seed, pit=None):
    """Found the village, the inn and the cable car: (the ground with their plots, their placement rows, the air plan for
    map2lap_alpineair.lua). Pure.

    x, z, y, clearance: the terrain grid with each vertex's distance from the road. weights: songalpine.layers."""
    rng = songorbit._random(seed, "alpine/village")
    meadow = weights[0]
    pitch = max(x[1]-x[0], z[1]-z[0])
    from track import songalpine
    broad = songalpine._blur(y, max(1, int(round(24./pitch))))
    dz, dx = np.gradient(broad, z, x)
    gentle, green = np.hypot(dx, dz), songalpine._blur(meadow, max(1, int(round(24./pitch))))
    rim = np.zeros(y.shape, bool)
    margin = int(130./pitch)
    rim[margin:-margin, margin:-margin] = True
    rows, taken = [], []

    def spot(band, room):
        """The gentlest of many free places in a band beside the road, or None."""
        cells = np.flatnonzero(rim & (clearance > band[0]) & (clearance < band[1]) & (green > .7) & (gentle < .42))
        if not len(cells):
            return None
        cells = rng.choice(cells, min(len(cells), 1500), replace=False)
        for cell in cells[np.argsort(gentle.ravel()[cells]+.06*rng.random(len(cells)))]:
            j, i = divmod(int(cell), len(x))
            if all(np.hypot(x[i]-a, z[j]-b) > room+c for a, b, c in taken):
                return float(x[i]), float(z[j])
        return None

    def build(model, px, pz, look, ground=None):
        nonlocal y
        radius = farm.ROOM[model]
        y = level(x, z, y, px, pz, radius, ground)
        foot = float(farm.height(x, z, y, px, pz))
        rows.append(farm._row(model, (px, foot, pz), np.cross([0., 1., 0.], look), look))
        taken.append((px, pz, radius))

    place = spot(CHURCH_BAND, 0.)
    if place is not None:
        look = _away(x, z, clearance, *place)
        build("church", *place, np.array([0., 0., 1.]) if look is None else look)
        start, kinds = rng.uniform(0., 2*np.pi), ("farmhouse", "farmhouse", "barn")
        built = 0
        for k in range(60):
            if built == 8:
                break
            turn, far = start+2.4*k, rng.uniform(*HOUSES)
            px, pz = place[0]+far*np.cos(turn), place[1]+far*np.sin(turn)
            model = kinds[built % 3]
            radius = farm.ROOM[model]
            if (not (x[0]+90. < px < x[-1]-90. and z[0]+90. < pz < z[-1]-90.) or
                    farm.height(x, z, clearance, px, pz) < farm.FIELD+radius+BLEND or
                    farm.height(x, z, green, px, pz) < .45 or farm.height(x, z, gentle, px, pz) > .5 or
                    any(np.hypot(px-a, pz-b) < radius+c+3. for a, b, c in taken)):
                continue
            # The fronts look at the church, none quite squarely.
            away = np.array([np.cos(turn), np.sin(turn)])
            t = rng.uniform(-.35, .35)
            build(model, px, pz, np.array([away[0]*np.cos(t)-away[1]*np.sin(t), 0., away[0]*np.sin(t)+away[1]*np.cos(t)]))
            built += 1
    for _ in range(12):
        place = spot(INN_BAND, farm.ROOM["inn"]+12.)
        if place is None:
            break
        look = _away(x, z, clearance, *place)
        if look is not None:
            build("inn", *place, look)
            break
        taken.append((*place, 5.))
    air = dict(up=[], down=[], cabins=0, speed=SPEED, flyers=flyers(x, z, y, clearance, seed))
    line = cableway(x, z, y, clearance, weights, rows, rng, pit)
    if line is not None:
        feet, heights = line
        along = (feet[-1]-feet[0])*[1., 0., 1.]
        along /= np.linalg.norm(along)
        for k, foot in enumerate(feet):
            if k in (0, len(feet)-1):
                # A station's building stretches 30 m behind its entrance, which the rope enters.
                look = along if k == 0 else -along
                middle = foot-15.*look
                y = level(x, z, y, middle[0], middle[2], farm.ROOM["terminal"], foot[1])
                y = level(x, z, y, foot[0], foot[2], 6., foot[1])
                rows.append(farm._row("terminal", foot, np.cross([0., 1., 0.], look), look))
            else:
                rows.append(farm._row("tower", foot-[0., .15, 0.], np.cross([0., 1., 0.], along), along))
        up, down = ropes(feet, heights)
        air.update(up=np.round(up, 3).tolist(), down=np.round(down, 3).tolist(),
                   cabins=int(max(2, round(2*len(up)*PITCH/CABINS))))
        rows.append(farm._row("cable", up[0], [1., 0., 0.], [0., 0., 1.]))
    return y, rows, air


def cut(trees, air):
    """trees without those that stand in the cable's aisle and reach up to its cabins. Pure."""
    if not air["up"] or not trees:
        return trees
    line = (np.array(air["up"])+np.array(air["down"]))/2.
    feet = np.array([t["pos"] for t in trees])
    keep = np.ones(len(trees), bool)
    low, high = line.min(axis=0)-12., line.max(axis=0)+12.
    for k in np.flatnonzero((feet[:, 0] > low[0]) & (feet[:, 0] < high[0]) & (feet[:, 2] > low[2]) & (feet[:, 2] < high[2])):
        keep[k] = np.hypot(line[:, 0]-feet[k, 0], line[:, 2]-feet[k, 2]).min() > 10.
    return [t for t, k in zip(trees, keep) if k]


def strands(air):
    """Both ropes as one mesh around the first point of air["up"]: (points, uv, triangles), three-sided tubes. Pure."""
    origin = np.array(air["up"][0])
    points, faces = [], []
    for rope in (air["up"], air["down"]):
        rope = np.array(rope)-origin
        along = np.gradient(rope, axis=0)
        side = np.column_stack((along[:, 2], 0.*along[:, 0], -along[:, 0]))
        side /= np.linalg.norm(side, axis=1)[:, None]
        # Thicker than the real 3 cm, which would be thinner than a pixel from the road.
        corner = [(0., .05), (.045, -.03), (-.045, -.03)]
        first = sum(len(p) for p in points)
        points.append(np.stack([rope+a*side+[0., b, 0.] for a, b in corner], axis=1).reshape(-1, 3))
        for k in range(len(rope)-1):
            for c in range(3):
                a, b = first+3*k+c, first+3*k+(c+1) % 3
                faces += [(a, b, a+3), (b, b+3, a+3)]
    points = np.concatenate(points)
    return points, np.zeros((len(points), 2)), np.array(faces)
