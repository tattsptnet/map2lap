"""Volcanic Circuit basin with broken basalt, incandescent flows and collapsed vents."""
import io

import numpy as np
from PIL import Image

from track import songlandscape, songorbit, songscenery, songstructures


def _basin(x, z, y, clearance, seed):
    """Cut channels into y beyond the pit walls and retain the noise fields for the ground map."""
    rng = songorbit._random(seed, "lava")
    shape = (2048, 2048)

    def noise(n):
        return songlandscape.resize(rng.standard_normal((n, n), dtype="f"), shape)

    # Incandescent seams split and rejoin around islands of cooling rock. Use the same
    # low frequencies to sculpt the floor so the bright channels follow depressions.
    seams = noise(14)+.46*noise(32)+.18*noise(68)
    shelf = noise(36)
    # Keep a full cell behind the widest pit wall even on a coarse mountain grid.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    shoulder = np.clip((clearance-margin)/65., 0., 1.)
    relief = 14.*np.minimum(1., abs(songlandscape.resize(seams, y.shape)))+4.*songlandscape.resize(shelf, y.shape)
    y += shoulder*(relief-10.)
    return seams, shelf, shoulder, rng


def _spill(x, z, glow, nodes, sheet):
    """Project hot pixels on the lower slopes onto their surroundings in the ground glow map."""
    atlas = np.asarray(Image.open(io.BytesIO(sheet)))
    shape = glow.shape
    for node in nodes:
        u, v = node.vertices["uv"].T
        red = atlas[(v*len(atlas)).astype(int), ((u % 1.)*atlas.shape[1]).astype(int), 0]
        streams = node.vertices["pos"][(v > .68) & (v < .90) & (red > 220)]
        i = (streams[:, 0]-x[0])/np.ptp(x)*(shape[1]-1)
        j = (streams[:, 2]-z[0])/np.ptp(z)*(shape[0]-1)
        # A core a few metres across and a softer red penumbra on the dark surrounding stone.
        for col, row in zip(i, j):
            rows = slice(max(0, int(row)-9), min(shape[0], int(row)+10))
            cols = slice(max(0, int(col)-9), min(shape[1], int(col)+10))
            patch = glow[rows, cols]
            dz, dx = np.ogrid[rows, cols]
            radius = (dz-row)**2+(dx-col)**2
            np.maximum(patch, .44*np.exp(-radius/7.)+.39*np.exp(-radius/28.), out=patch)


def _texture(x, z, y, field, glow):
    """Bake the terrain slope, cooling seams and reflected light from molten channels."""
    seams, shelf, shoulder, rng = field
    shape = seams.shape

    def noise(n):
        return songlandscape.resize(rng.standard_normal((n, n), dtype="f"), shape)

    dz, dx = np.gradient(y, z, x)
    shade = songlandscape.resize(.4+.26*dx-.33*dz, shape)
    grain = rng.standard_normal(shape, dtype="f")
    fragments = noise(258)+.55*noise(578)+.29*grain
    shade = shade+.11*shelf+.068*fragments+.043*grain
    seams += .075*noise(138)+.025*fragments
    cracks = np.minimum(abs(seams)*7., 1.1+abs(shelf+.17*fragments)*9.)
    heat = np.maximum(glow, 1.-cracks*.49+.084*fragments)
    heat *= np.clip(songlandscape.resize(shoulder, shape)*3., 0., 1.)
    stone = ((12, 10, 18), (30, 26, 37), (50, 47, 60), (79, 81, 92), (131, 123, 123))
    lava = ((0, 0, 0), (111, 4, 1), (228, 15, 2), (255, 67, 1), (255, 200, 39))
    pixels = np.empty((*shape, 3), dtype="uint8")
    stops = np.linspace(0., 1., len(stone))
    for k, (rock, melt) in enumerate(zip(zip(*stone), zip(*lava))):
        values = np.interp(shade, stops, rock)*(1.-heat)+np.interp(heat, stops, melt)
        pixels[:, :, k] = np.clip(values, 0., 255.)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=93, subsampling=0)
    return stream.getvalue()


def _sites(x, z, clearance, radius, count, reach, rng):
    """Choose separate footprints within the basin apron, reserving room for walls and garages."""
    border = np.minimum(np.minimum(x-x[0], x[-1]-x), np.minimum(z-z[0], z[-1]-z)[:, None])
    # Beyond the sampled corridor the grid extends distances along its axes. A diagonal
    # can thus overstate the distance by sqrt(2). Reserve 50 m for the pit and road sampling.
    # The close band lies entirely within the directly sampled part of the corridor.
    safe = clearance if reach <= 105. else clearance/np.sqrt(2.)
    room = np.minimum(border, safe-50.)
    cells = np.flatnonzero((room > radius*.54) & (clearance < reach))
    sites = []
    for flat in rng.permutation(cells):
        j, i = np.unravel_index(flat, clearance.shape)
        r = min(room[j, i]-.1, rng.uniform(.54, 1.)*radius)
        # Allow skirts to overlap, keeping summits and stacks visibly separate.
        if any((x[i]-x[a])**2+(z[j]-z[b])**2 < (.78*(r+s))**2 for a, b, s in sites):
            continue
        sites.append((i, j, r))
        if len(sites) == count:
            break
    return sites


def _outcrops(x, z, y, clearance, seed, material, role, count, scale, reach):
    """Rotate and sink the Blender modules down to their surrounding terrain cell floors."""
    vertices, faces = songstructures._parts("lava")[role]
    a, b, c = vertices["pos"].T
    radius = np.hypot(a, c).max()
    rng = songorbit._random(seed, role)
    sites = _sites(x, z, clearance, radius*scale, count, reach, rng)
    if not sites:
        return []
    i, j, r = np.array(sites).T
    i, j = i.astype(int), j.astype(int)
    size = r[:, None]/radius
    angle = rng.uniform(0., 2.*np.pi, size.shape)
    if role == "ridge":
        # Lie along the road with the exposed hot seams facing passing cars.
        gz, gx = np.gradient(clearance, z, x)
        angle = np.arctan2(-gx[j, i], gz[j, i])[:, None]+.13*(angle-np.pi)
    dx, dz = size*np.cos(angle), size*np.sin(angle)
    height = size*rng.uniform(.68, 1.27, size.shape)
    points = np.stack((x[i, None]+dx*a-dz*c, y[j, i, None]+height*b, z[j, None]+dz*a+dx*c), axis=2).astype("f")
    # On a ridge a large cone can span an entire valley. Lower its outer slopes
    # progressively to the cell floor so the buried skirt never becomes a sheer cliff.
    # Smaller rocks need only their buried ring in the last 1% of the unwrap.
    v = vertices["uv"][:, 1]
    lower = v > (.58 if role in ("caldera", "ridge") else .99)
    ix = np.searchsorted(x, points[:, lower, 0])
    iz = np.searchsorted(z, points[:, lower, 2])
    floor = np.minimum.reduce([y[iz+dz, ix+dx] for dz in (-1, 0) for dx in (-1, 0)])
    if role == "caldera":
        taper = np.clip((v[lower]-.58)/(.945-.58), 0., 1.)
        points[:, lower, 1] += taper*np.minimum(0., floor-y[j, i, None])
    elif role == "ridge":
        # Narrow ridges drape across several terrain cells. Seat both ends on the slope.
        taper = np.clip((v[lower]-.58)/(.886-.58), 0., 1.)
        points[:, lower, 1] += taper*(floor-y[j, i, None])
    foot = v > .99
    points[:, foot, 1] = np.minimum(points[:, foot, 1], floor[:, foot[lower]]-.1)
    nodes = songlandscape.instances("lava_"+role, material, points, vertices["uv"], faces)
    if role == "ridge":
        # One wrap every 600 m varies which fork spills down the rock. Use world X
        # to keep the stream continuous wherever a ridge crosses a mesh split.
        for node in nodes:
            u = node.vertices["uv"][:, 0]
            u += node.vertices["pos"][:, 0]/600.
    return nodes


def _room(pit, stations):
    """Available flank width at each rib before the next arm of the lap. Pure."""
    deck = pit.deck
    # Keep a sample interval between the rock skirt and the opposite pit or wall.
    d = deck.distance[::4]
    reserve = deck.width[::4]+songscenery.SHOULDER_WIDTH+songscenery.FIELD+pit.width(d)+np.diff(d).max()
    result = []
    for at, mid in zip(stations, deck.frame(stations)[0]):
        diff = abs(d-at)
        # Within one minimum-radius half turn the local road is part of this tunnel.
        far = (np.minimum(diff, deck.distance[-1]-diff) if pit.circuit else diff) > 110.
        delta = deck.centre[::4]-mid
        result.append(np.min((np.hypot(delta[:, 0], delta[:, 2])-reserve)[far], initial=70.))
    return np.array(result)


def _drape(pit, role, rows, depth, x, z, y, phase, stations, room, material):
    """Fit the Blender lava flow to the bank, closing its outer edge under each terrain cell."""
    verts, faces = songstructures._parts("ejecta")[role]
    a, b, c = verts["pos"].astype(float).T
    # Negative depth mirrors a portal on departure. Keep the centre of its sign clear.
    at = rows[:, None]-depth*c
    deck = pit.deck
    mid, right, up = deck.frame(at)
    extra = np.interp(at, deck.distance, deck.extra_width)+songscenery.SHOULDER_WIDTH
    # Preserve the inner ten metres around the gate. Shorten the outer slopes on
    # adjacent returns, sharing the same scale along every pair of mating rims.
    flare = np.clip((np.interp(at, stations, room)-extra-10.)/39., .1, 1.)
    side = a+np.sign(a)*np.maximum(0., abs(a)-10.)*(flare-1.)+extra*np.clip(a/3., -1., 1.)
    ridge = .16*np.sin(at/22.+phase)+.13*np.sin(at/9.+a*.19)+.13*np.cos(at/41.-a*.14)
    height = b+np.maximum(b-9., 0.)*ridge
    base = mid+side[..., None]*right
    points = base+height[..., None]*up
    # The last part of the mantle follows the ground, including the downhill side
    # on banked sections. At the gate keep the foot buried below the gravel.
    outer = abs((verts["uv"][:, 0]-.6)/1.2)
    foot = outer > .66
    i = np.searchsorted(x, points[:, foot, 0])
    j = np.searchsorted(z, points[:, foot, 2])
    floor = np.minimum.reduce([y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)])
    weight = np.clip((outer[foot]-.66)/.34, 0., 1.)**2
    points[:, foot, 1] += weight*(floor-base[:, foot, 1])
    points[:, foot, 1] = np.where(outer[foot]>.999, np.minimum(points[:, foot, 1], floor-1.),
                                  points[:, foot, 1])
    # The portal narrows to a fifth of the ridge. Use actual width across it and
    # continue V in metres around the lip, with one repeat over 26 m of rock.
    along = 40.*depth*verts["uv"][:, 1]-rows[:, None]
    uv = np.stack((side+.12*along, along), axis=-1)/26.
    return songlandscape.instances("lava_mantle_"+role+("_exit" if depth < 0 else ""),
                                   material, points, uv, faces[:, ::-1] if depth < 0 else faces)


def mantle(pit, x, z, y, seed, material, *, layout=None):
    """Grow a banked lava ridge over each vault and roll its overhang out past both gates."""
    stations, spans = layout or songstructures.tunnel_layout(pit.deck, pit.circuit, pit)
    if not spans:
        return []
    room = _room(pit, stations)
    phase = songorbit._random(seed, "lava crust").uniform(-np.pi, np.pi)
    start, end = stations[np.asarray(spans)].T
    bays = stations[np.concatenate([np.arange(a, b) for a, b in spans])]
    pitch = (stations[1]-stations[0])/18.
    nodes = []
    for role, rows, depth in (("apron", start, 1.), ("apron", end, -1.), ("mantle", bays, pitch)):
        nodes += _drape(pit, role, rows, depth, x, z, y, phase, stations, room, material)
    return nodes


def landscape(x, z, y, clearance, seed, material):
    """Shape the basin in y and return the ground material first, the maps and the visual nodes."""
    field = _basin(x, z, y, clearance, seed)
    images = []
    for role in ("caldera", "basalt", "ridge"):
        images.append(songstructures.diffuse_texture("lava", role, "music_lava_"+role+".jpg"))
    # Large vents along the skyline, jointed outcrops on the flanks, scattered scoria near the road.
    cones = _outcrops(x, z, y, clearance, seed, material+1, "caldera", 13, 1.16, 510.)
    nodes = _outcrops(x, z, y, clearance, seed, material+2, "basalt", 40, 2., 220.)
    nodes += _outcrops(x, z, y, clearance, seed, material+2, "scoria", 72, 1.4, 97.)
    ridges = _outcrops(x, z, y, clearance, seed, material+3, "ridge", 86, 1.28, 105.)
    glow = np.zeros(field[0].shape, dtype="f")
    _spill(x, z, glow, cones, images[0][1])
    _spill(x, z, glow, ridges, images[2][1])
    images.insert(0, ("music_lava.jpg", _texture(x, z, y, field, glow)))
    colours = ((.88, .75, .73), (1.45, 1.10, .94), (.8, .75, .82), (1.12, .94, .94))
    materials = [songscenery._light_material(name[:-4], colour, name, lit=True)
                 for (name, _), colour in zip(images, colours)]
    return materials, images, cones+nodes+ridges
