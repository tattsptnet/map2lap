"""Metre-scaled loose surfaces and terrain detail for Circuit planets."""
from dataclasses import replace
from functools import lru_cache
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from app.paths import ROOT
from track import groundmaterial

# One texel per 8 mm grain at the track and per 19 mm pebble on the hills.
RUNOFF_TILE, BANK_TILE = 16., 38.
SIZE = 2048
# Source aggregate, base colour and inclusions (shells, embers, leaf litter ...).
BEDS = {
    "ocean": ("Gravel043", (177, 188, 165), (72, 81, 87)),
    "desert": ("Gravel043", (197, 138, 82), (41, 31, 18)),
    "ice": ("Gravel043", (188, 218, 237), (-122, -89, -47)),
    "lava": ("Gravel043", (67, 55, 59), (179, 46, 5)),
    "jungle": ("Ground037", (49, 102, 54), (77, -31, -23)),
    "alien": ("Ground037", (92, 63, 117), (44, 104, 108)),
}


def _field(rng, n):
    """Periodic n-cell relief with wrapped bicubic filter support. Pure given the random stream."""
    grid = rng.standard_normal((n, n), dtype="f")
    image = Image.fromarray(np.pad(grid, 2, mode="wrap"))
    return np.asarray(image.resize((SIZE, SIZE), Image.Resampling.BICUBIC, box=(2, 2, n+2, n+2)))


def _aggregate(key, rng):
    """Read the bundled ambientCG colour map, with a granular fallback for source checkouts."""
    file = Path(ROOT, "assets/textures", key, key+"_2K-JPG_Color.jpg")
    if not file.exists():
        return _field(rng, 700)*22 + rng.standard_normal((SIZE, SIZE), dtype="f")*10
    with Image.open(file) as image:
        grey = np.asarray(image.convert("L").resize((SIZE, SIZE)), dtype="f")
    return (grey-grey.mean())*(22./grey.std())


def _relief(world, grain, rng):
    """Height shading and mineral or organic flecks on the loose bed. Pure given the random stream."""
    warp = _field(rng, 7)
    noise = _field(rng, 38)
    value = grain+warp*9+noise*5
    if world in ("desert", "ocean"):
        # Whole wave periods across the tile keep wind and tidal ripples seamless.
        t = np.arange(SIZE, dtype="f")*(2*np.pi/SIZE)
        phase = 37*t[:, None]+9*t+warp*3+noise*.36
        value += 13*np.sin(phase)+5*np.sin(2*phase)
        if world == "ocean":
            return value, np.exp(-5*abs(_field(rng, 14)+.12*noise))
        # Sheltered pockets collect coarse pavement. Wind scours ripples into the exposed sand.
        pavement = np.clip(.25+.52*warp+.21*noise, 0., 1.)
        value = value*(.45+.55*pavement)+11*np.sin(phase)*(1.-pavement)
        return value-23*pavement, np.clip(grain/43.-.35, 0, 1)*pavement
    if world == "ice":
        # Long ripples of wind-packed snow interrupted by blue fissures. Whole
        # wave periods keep the crests continuous over the 16 m runoff tile.
        t = np.arange(SIZE, dtype="f")*(2*np.pi/SIZE)
        phase = 13*t[:, None]+3*t+warp*2.7+noise*.32
        ridges = np.sin(phase)+.43*np.sin(2*phase+.3*warp)
        cracks = abs(_field(rng, 6)+.14*noise+.022*_field(rng, 130))
        powder = 15*ridges+10*warp+.82*grain+12*np.cos(3*phase+.7*noise)
        powder += 29*np.exp(-42*abs(cracks-.16))
        return powder, np.exp(-6*cracks)+.57*np.exp(-41*cracks)
    if world == "alien":
        veins = abs(_field(rng, 8)+noise*.16+grain*.001)
        # Fine branching filaments beside a raised lip of violet soil.
        rim = np.exp(-36*abs(veins-.18))
        fine = np.exp(-28*abs(noise+.38*warp))
        return value+19*rim, np.exp(-13*veins)+.46*fine
    if world == "lava":
        return value, np.clip((grain-30)/30+warp*.45-.38, 0, 1)
    return value, np.clip(.25-warp*.6+grain*.007, 0, 1)


def _litter(colour, rng):
    """Scatter curled copper leaves on the 16 m moss tile with a shadow and midrib."""
    # Fallen leaves are 10–30 cm long. Keep a leaf length clear of the repeat seam.
    tile = Image.fromarray(np.clip(colour, 0, 255).astype("uint8"))
    draw = ImageDraw.Draw(tile, "RGBA")
    for x, y, angle, length in rng.uniform([42, 42, 0, 14], [SIZE-42, SIZE-42, 2*np.pi, 39], (2400, 4)):
        dx, dy = length*np.cos(angle), length*np.sin(angle)
        tip = (x+dx, y+dy)
        a, b = x+.43*dx, y+.43*dy
        left, right = (a-.21*dy, b+.21*dx), (a+.16*dy, b-.16*dx)
        draw.polygon([(u+2, v+3) for u, v in ((x, y), left, tip, right)], (14, 21, 13, 135))
        draw.polygon([(x, y), left, tip], (204, 111, 32, 217))
        draw.polygon([(x, y), right, tip], (155, 66, 26, 231))
        draw.line([(x, y), tip], (249, 183, 65, 171))
    return np.asarray(tile)


def _jpeg(values):
    """RGB JPEG from an intensity or colour field. Pure."""
    stream = io.BytesIO()
    Image.fromarray(np.clip(values, 0, 255).astype("uint8")).convert("RGB").save(stream, "JPEG", quality=93)
    return stream.getvalue()


@lru_cache(maxsize=len(BEDS))
def _tiles(world):
    """Bake the close colour map and a neutral detail map once per planet."""
    source, base, accent = BEDS[world]
    rng = np.random.default_rng(list(world.encode()))
    grain = _aggregate(source, rng)
    relief, flecks = _relief(world, grain, rng)
    colour = np.stack([c+relief+a*flecks for c, a in zip(base, accent)], axis=-1)
    # A white layer preserves the basin colour. Darken crevices, leaving sunlit peaks intact.
    detail = 227+1.6*relief+32*flecks
    if world == "alien":
        warm = np.clip(.5+_field(rng, 5), 0., 1.)
        for channel, (cool, hot) in enumerate(zip((-32, 63, 23), (143, -39, -133))):
            colour[:, :, channel] += flecks*(cool+(hot-cool)*warm)
    if world == "jungle":
        colour = _litter(colour, rng)
    return _jpeg(colour), _jpeg(detail)


def snow_uv(points):
    """Warp the 16 m Ice runoff projection gently across long straights. Pure."""
    x, _, z = points.T
    # Rotate off both world axes. Keep local compression below a third so
    # the powder grain stays close to the same size as the slope turns.
    u = .8*x+.6*z+2.6*np.sin(z/12.+x/23.)
    v = .6*x-.8*z+3.1*np.cos(x/17.-z/19.)
    return np.column_stack((u, v))/RUNOFF_TILE


@lru_cache(maxsize=1)
def icefall():
    """Wind-packed shelves and shaded gullies across a 200 m live hillside. Pure."""
    rng = np.random.default_rng(1287)
    folds = _field(rng, 6)+.41*_field(rng, 14)+.13*_field(rng, 41)
    detail = _field(rng, 103)
    edge = np.abs(folds+.052*detail)
    # Shade the leading side of each eroded shelf and break its crest into powder.
    relief = np.exp(-2.*edge)+.24*_field(rng, 9)
    light = np.clip(14*(np.roll(relief, 3, 0)-np.roll(relief, -3, 0)), -1., 1.)
    snow = 149.+44.*light+28.*np.tanh(folds)+12.*detail+7.*_field(rng, 412)
    snow -= 53.*np.exp(-7.*edge)
    snow += 17.*np.exp(-25.*abs(edge-.18))+rng.standard_normal(edge.shape, dtype="f")*4.
    return _jpeg(np.stack((snow*.87, snow+12., snow*.78+77.), axis=-1))


def finish(world, base, dx, dz):
    """Separate the gravel from the basin, scaling its detail by the landscape span in metres."""
    close, detail = _tiles(world)
    loose = "music_"+world+"_runoff.jpg"
    stone = "music_"+world+"_detail.jpg"
    layer = (stone, None, (dx/BANK_TILE, dz/BANK_TILE), True)
    terrain = groundmaterial.classic(replace(base, name=base.name+"_terrain"), base.maps[0][2],
                                     groundmaterial.MASK, {"R": layer})
    runoff = replace(base, maps=[("txDiffuse", 0, loose)])
    return terrain, runoff, [(loose, close), (stone, detail), *groundmaterial.textures()]
