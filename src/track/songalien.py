"""Alien colonies and open passages over the full banked racing apron."""
import io

import numpy as np
from PIL import Image

from track import songlandscape, songorbit, songscenery, songstructures


# Entry, repeating assembly, optional socket. The Blender wall lines are at ±20 m.
PASSAGES = (("reef", "medusa", "tendrils"), ("skull", "ribs", "horns"), ("relic", "obelisk", "halo"))
RADIUS = 20.
# The outer bell reaches 15 m. Allow another quarter for the trailing filaments.
SHOAL_RADIUS = 19.


def passages(runs, seed):
    """Blender roles, stations, height factors and yaw for the clear intervals in metres. Pure."""
    rng = songorbit._random(seed, "passages")
    drift = songorbit._random(seed, "shoals")
    previous = None
    bag = []
    for start, end in runs:
        if not bag:
            bag = list(rng.permutation(len(PASSAGES)))
            if bag[-1] == previous:
                bag.reverse()
        previous = bag.pop()
        gate, body, extra = PASSAGES[previous]
        # Room for a dozen metres of sculpted depth and a clear view of the next silhouette.
        count = max(2, round((end-start)/rng.uniform(34., 52.)))
        pitch = (end-start)/count
        for i in range(count+1):
            at = start+i*pitch
            if 0 < i < count:
                at += pitch*rng.uniform(-.17, .17)
            height = rng.uniform(.91, 1.24)
            role = gate if i == 0 else body
            # Turn loose shoals within the gap between arches. The fixed fittings
            # keep their sockets aligned with the two edges of the road.
            yaw = drift.uniform(-.48, .48)+(i%2)*np.pi if role == "medusa" else 0.
            yield role, at, height, yaw
            # Horns and tendrils attach only to the head and the flowering arch.
            # The floating rings fit the gaps between obelisks as well.
            if (i == 0 or extra == "halo") and rng.random() < .68:
                yield extra, at, height, 0.


def sites(runs, seed, length):
    """Passage modules and free shoals with side, metres beyond the wall and lift. Pure."""
    rng = songorbit._random(seed, "drift")
    side = rng.choice([-1, 1])

    def bank(at, yaw, side):
        size = rng.uniform(.72, 1.32)
        # Keep a full bell span between the wall and the group centre. Scatter
        # farther up the bank as well, so successive groups do not trace the rail.
        offset = rng.uniform(SHOAL_RADIUS*size+4., 78.)
        lift = rng.uniform(4., 30.)
        return "medusa", at, size, yaw, side, offset, lift

    ends = dict(runs)
    overhead = None
    for role, at, height, yaw in passages(runs, seed):
        if role == "reef":
            # At most one close flyover in a reef, leaving the view ahead open.
            end = ends[at]
            overhead = rng.uniform(at, end) if end-at > 180. else None
        if role == "medusa":
            if overhead is None or at < overhead:
                yield bank(at, yaw, side)
                if rng.random() < .72:
                    side = -side
                continue
            overhead = None
        yield role, at, height, yaw, 0, 0., 0.

    # Looser groups between passages. Leave the start and finish approaches
    # free and bound the extra geometry on long tracks.
    blocks = min(24, int(length/480.))
    for block in range(blocks):
        at = (block+rng.uniform(.22, .78))*length/blocks
        if 200. < at < length-200. and not any(a-80. < at < b+80. for a, b in runs):
            yield bank(at, rng.uniform(-np.pi, np.pi), rng.choice([-1, 1]))


def _above_bank(deck, edges, terrain, station, side, offset, lift, local):
    """Stand the shoal upright above the highest bank cell or neighbouring road under its reach. Pure."""
    mid, right, _ = deck.frame(np.asarray(station))
    rim = np.interp(station, deck.distance, edges[:, int(side > 0)])
    across = songstructures._unit(right*[1., 0., 1.])
    origin = mid+side*(right*rim+across*offset)
    # Allow for bell contraction and the sweep of the longest filaments.
    radius = np.hypot(local[:, 0], local[:, 2]).max()*1.2
    if terrain is not None:
        x, z, y = terrain
        a, b = np.searchsorted(x, origin[0]+np.array([-radius, radius]))
        c, d = np.searchsorted(z, origin[2]+np.array([-radius, radius]))
        origin[1] = max(origin[1], y[c-1:d+1, a-1:b+1].max())
    delta = deck.centre-origin
    near = delta[:, 0]**2+delta[:, 2]**2 < (radius+edges.max())**2
    if near.any():
        crest = deck.centre[near, 1]+abs(deck.right[near, 1])*edges[near].max(axis=1)
        origin[1] = max(origin[1], crest.max())
    origin[1] += lift
    up = np.array([0., 1., 0.])
    return origin+local @ np.stack((across, up, np.cross(across, up)))


def crossings(deck, layout, edges, seed, material, *, terrain=None, pit=None):
    """Fit sockets to both actual wall lines and float loose shoals above the surrounding hills."""
    stations, spans = layout
    runs = [(stations[a], stations[b]) for a, b in spans]
    nodes = []
    for i, (role, station, height, yaw, side, offset, lift) in enumerate(sites(runs, seed, deck.distance[-1])):
        if side and pit is not None and abs(pit.offset(station)) < pit.access_end+35.:
            continue
        verts, faces = songstructures._parts("mycelium")[role]
        x, y, z = verts["pos"].astype(float).T
        if yaw:
            c, s = np.cos(yaw), np.sin(yaw)
            x, z = c*x+s*z, c*z-s*x
        if side:
            points = _above_bank(deck, edges, terrain, station, side, offset, lift,
                                 np.column_stack((x, y, z))*height)
        else:
            at = station-z
            mid, right, up = deck.frame(at)
            left, outer = (np.interp(at, deck.distance, edge) for edge in edges.T)
            # Keep the skull and its eye sockets centred between asymmetric banks.
            across = (outer-left)*.5+x*(outer+left)/(2*RADIUS)
            points = mid+right*across[:, None]+up*(height*y[:, None])
        nodes += songlandscape.instances(f"alien_{role}_{i}", material, points[None], verts["uv"], faces)
    return nodes


def _mycelium(x, z, y, clearance, seed):
    """Raise violet hummocks in y and trace luminous hyphae over the basin and both banks."""
    rng = songorbit._random(seed, "mycelium")
    shape = (2048, 2048)

    def noise(size):
        return songlandscape.resize(rng.standard_normal((size, size), dtype="f"), shape)

    # Smooth growth mounds taper to zero behind the pit and outside its adjoining grid cells.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    weight = np.clip((clearance-margin)/145., 0., 1.)
    clumps = noise(26)+.45*noise(49)
    y += weight**2*(3.-2.*weight)*21.*np.exp(-songlandscape.resize(clumps, y.shape)**2)
    dz, dx = np.gradient(y, z, x)
    shade = songlandscape.resize(.51+.29*dx-.41*dz, shape)
    grain = noise(364)+.48*rng.standard_normal(shape, dtype="f")
    streak = noise(98)+.24*grain
    shade = shade+.13*clumps+.065*streak+.04*grain
    # Fine threads gather into brighter strands. Keep these out of the racing runoff.
    strands = abs(clumps+.17*streak)
    growth = songlandscape.resize(np.clip((clearance-35.)/46., 0., 1.), shape)
    light = (.93*np.exp(-29.*strands)+.38*np.exp(-5.*strands))*growth
    # Broad patches of turquoise and amber follow the finer filaments.
    warm = np.clip(.5+noise(13)+.18*streak, 0., 1.)
    shade += .07*np.sin(21*clumps+streak)*growth
    palette = np.array([[14, 8, 33], [34, 18, 60], [65, 31, 99], [111, 53, 141], [174, 84, 175]])
    pixels = np.empty((*shape, 3), dtype="uint8")
    for channel, ramp in enumerate(palette.T):
        base = np.interp(shade, np.linspace(0., 1., len(ramp)), ramp)
        cool, hot = (25, 173, 180)[channel], (226, 95, 14)[channel]
        pixels[:, :, channel] = np.clip(base+light*(cool+(hot-cool)*warm), 0., 255.)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=92)
    return stream.getvalue()


def landscape(x, z, y, clearance, seed, material):
    """Sculpt y and return the violet ground, luminous Blender assemblies and two textures."""
    materials = [songscenery._light_material("music_alien_soil", (.58, .54, .71), "music_hyphae.jpg", lit=True),
                 songscenery._light_material("music_alien_gills", (1.3, 1.4, 1.5), "music_gills.png", lit=True)]
    images = [("music_hyphae.jpg", _mycelium(x, z, y, clearance, seed)),
              songstructures.diffuse_texture("mycelium", "canopy", "music_gills.png")]
    rng = songorbit._random(seed, "groves")
    nodes = []
    # Reserve most of the triangle budget for the understory. Long sight lines
    # through breaks in the tallest colonies reveal the skyline across the lap.
    for role, count, low, high, size in (("canopy", 38, 125., 385., 2.65), ("bell", 39, 81., 185., 2.04),
                                         ("crook", 31, 94., 198., 2.13), ("chalice", 38, 74., 130., 1.46),
                                         ("frond", 62, 55., 93., 1.46), ("lantern", 142, 55., 82., 1.72)):
        nodes += songlandscape.scatter(x, z, y, clearance, rng, "mycelium", role, material+1,
                                       count, low, high, size, world="alien")
    return materials, images, nodes
