"""Snowfields, icefalls and eroded arches for a glaciated Circuit."""
import io

import numpy as np
from PIL import Image

from track import songlandscape, songorbit, songpolar, songscenery, songstructures


def _ridges(x, z, clearance, seed):
    """Relief of fractured ice shelves, leaving the full road corridor undisturbed. Pure."""
    rng = songorbit._random(seed, "shelves")
    # Keep even a full diagonal terrain cell outside the pits on long, coarsely sampled laps.
    margin = max(60., 45.+np.hypot(x[1]-x[0], z[1]-z[0]))
    weight = np.clip((clearance-margin)/320., 0., 1.)
    # Broad divides break into smaller ribs. Stop once a rib spans only a few terrain cells.
    relief = np.zeros_like(clearance)
    for size, height in ((205., 94.), (86., 37.), (42., 15.), (21., 6.)):
        shape = np.ceil([np.ptp(z)/size, np.ptp(x)/size]).astype(int)
        field = songlandscape.resize(rng.standard_normal(shape), relief.shape)
        relief += height*np.exp(-abs(field))
    # Steep, fluted faces alternate with broad shelves along the ice flow.
    angle = rng.uniform(-np.pi, np.pi)
    across = x*np.cos(angle)+z[:, None]*np.sin(angle)
    along = z[:, None]*np.cos(angle)-x*np.sin(angle)
    shear = across/52.+.65*np.sin(along/92.)+relief/73.
    ribs = 29.*np.abs(np.sin(shear))**.45+12.*np.cos(2.*shear+along/36.)
    return weight**2*(3.-2.*weight)*(relief+ribs)


def _snow(x, z, y, seed):
    """Paint the shaded slopes, blue fractures and wind streaks of a song's basin. Pure."""
    rng = songorbit._random(seed, "spindrift")
    dz, dx = np.gradient(y, z, x)
    slope = np.hypot(dx, dz)
    # Snow clings to the gently sloping shelves. Steep scarps expose darker blue ice.
    exposure = (.46*dx-.51*dz-.36*slope)/np.hypot(1., slope)
    # Snow collects on benches. Eroded flanks expose tilted sediment layers,
    # whose shadows continue across tile boundaries and large elevation changes.
    strata = y/4.+x/31.+z[:, None]/48.
    cut = np.clip((slope-.24)*2, 0, 1)
    light = .73+exposure+cut*(.063*np.sin(strata)+.048*np.cos(2.4*strata))
    # Basin-scale occlusion at the foot of the ridges.
    soft = songlandscape.resize(songlandscape.resize(y, (max(2,len(z)//6), max(2,len(x)//6))), y.shape)
    light -= np.clip((soft-y)/74., 0, .23)
    shape = (2048, 2048)
    shade = songlandscape.resize(light, shape).copy()
    folds = songlandscape.resize(rng.standard_normal((21, 28)), shape)
    wind = songlandscape.resize(rng.standard_normal((96, 43)), shape)
    grain = songlandscape.resize(rng.standard_normal((520, 152)), shape)
    cracks = abs(folds+.18*wind+.03*grain)
    shade -= .43*np.exp(-36.*cracks)+.17*np.exp(-5.*cracks)
    shade += .13*np.exp(-45.*abs(cracks-.085))
    shade += .053*np.sin(21.*folds+1.8*wind+.51*grain)
    shade += .045*wind+.035*grain+.022*rng.standard_normal(shape, dtype="f")
    palette = np.array([[9, 21, 54], [28, 54, 100], [48, 96, 142], [82, 150, 181],
                        [161, 197, 221], [208, 227, 250], [248, 254, 255]])
    pixels = np.empty((*shape, 3), dtype="uint8")
    for channel, ramp in enumerate(palette.T):
        pixels[:, :, channel] = np.interp(shade, np.linspace(0., 1., len(ramp)), ramp)
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream, "JPEG", quality=91)
    return stream.getvalue()


def drift(rim, toe):
    """Fold a varying snow lip behind the wall, inside the existing bank footprint. Pure."""
    x, y, z = rim.T
    wind = .52+.25*np.sin(x/11.+z/15.)+.18*np.sin(z/6.-x/5.)+.08*np.cos(x/2.+z/3.)
    # One to two metres of wind-packed snow crest just behind the metre-high rail.
    rise = .34+1.85*wind**2
    bank = rim[:, None]+(toe-rim)[:, None]*np.array([.32, .64])[:, None]
    bank[:, 0, 1] = y+rise
    bank[:, 1, 1] = y+rise*(.57+.32*np.cos(x/8.-z/7.))
    return np.concatenate((rim[:, None], bank, toe[:, None]), axis=1)


def _glaciers(x, z, y, clearance, seed, material):
    """Place the glacier fronts on the skyline and calved ice beside the track."""
    rng = songorbit._random(seed, "icefall")
    nodes = []
    # Cap repetitions for the whole lap. A tall front is about 60 m high at unit scale.
    for role, count, low, high, size in (("arch", 10, 170., 315., 1.15), ("front", 44, 217., 475., 1.9),
                                         ("serac", 122, 80., 191., 1.85), ("rubble", 162, 55., 93., 1.83)):
        # The vault unwraps from foot to foot along U. The towers unwrap upwards from the base.
        foot = None
        if role == "arch":
            u = songstructures._parts("ice")[role][0]["uv"][:, 0]
            foot = abs(u-.5) > .49
        nodes += songlandscape.scatter(x, z, y, clearance, rng, "ice", role, material, count, low,
                                       high, size, face_road=role == "arch", foot=foot, variants=3)
    return nodes


def landscape(x, z, y, clearance, seed, material, *, outposts=False):
    """Carve the ice basin into y and return the snow and glacier materials, images and meshes."""
    y += _ridges(x, z, clearance, seed)
    materials = [songscenery._light_material("music_ice_snow", (.31, .35, .43), "music_snow.jpg", lit=True)]
    for name, tint, sheet in (("glacier", (.32, .43, .52), "music_ice.png"),
                              ("blue", (.25, .39, .56), "music_glacier.jpg"),
                              ("frost", (.44, .53, .59), "music_glacier.jpg")):
        materials.append(songscenery._light_material("music_ice_"+name, tint, sheet, lit=True))
    nodes, sheets = [], []
    available = clearance
    if outposts:
        nodes, sites = songpolar.basin(x, z, y, clearance, seed, material+len(materials))
        paint, sheets = songpolar.paint()
        materials.extend(paint)
        # Keep the largest foreground serac and its shadow off each platform.
        available = clearance.copy()
        for a, b, r in sites:
            available[np.hypot(x-a, z[:, None]-b) < r+48.] = 0.
    images = [("music_snow.jpg", _snow(x, z, y, seed)),
              songstructures.diffuse_texture("ice", "arch", "music_ice.png"),
              songstructures.diffuse_texture("glacier", "liner", "music_glacier.jpg")]
    nodes.extend(_glaciers(x, z, y, available, seed, material+1))
    return materials, images+sheets, nodes
