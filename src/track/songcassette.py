"""Textures for the Space deck in the language of the Blender models: enamel cassettes like the tunnel's.

The road, its shoulders and its glowing bottom share the tunnel's panels: chamfered 45° corners, a pressed lighter
outline, a short dash and slanted ticks as a panel ID. The palette is sampled from the tunnel, pit lane and pit wall
exports (tools/data/music/*.blend). Coordinates are metres: x across (left to right), y along the driving direction,
which runs up the image. Everything is drawn supersampled and box-filtered, so edges stay clean at a distance.
"""
import functools
import io

import numpy as np
from PIL import Image

SUPERSAMPLE = 2
# The tunnel's enamel cassette (mean of its panel texture) and its pressed outline, sRGB.
RACE_ASPHALT = np.array([41., 42., 63.])
CARBON = np.array([22., 25., 39.])
NIGHT_GRAPHITE = np.array([38., 40., 57.])
INSET_ENAMEL = np.array([83., 96., 127.])
CASSETTE = np.array([51., 59., 88.])
CASSETTE_RIM = np.array([86., 104., 146.])


def _grid(width_px, height_px, width_m, length_m):
    """Supersampled metre coordinates of pixel centres; y grows up the image. Pure."""
    xs = ((np.arange(width_px*SUPERSAMPLE)+.5)/(width_px*SUPERSAMPLE)*width_m).astype(np.float32)
    ys = ((height_px*SUPERSAMPLE - np.arange(height_px*SUPERSAMPLE) - .5)/(height_px*SUPERSAMPLE)*length_m).astype(np.float32)
    y, x = np.meshgrid(ys, xs, indexing="ij")
    return x, y


def _png(rgb):
    """Box-filter the supersampled float image to its size and encode it. Pure."""
    h, w, c = rgb.shape
    small = rgb.reshape(h//SUPERSAMPLE, SUPERSAMPLE, w//SUPERSAMPLE, SUPERSAMPLE, c).mean(axis=(1, 3))
    stream = io.BytesIO()
    Image.fromarray(np.uint8(np.clip(small, 0, 255))).save(stream, "PNG")
    return stream.getvalue()


def _blend(rgb, mask, colour, amount=1.):
    """rgb with colour painted over it where mask (0..1). Pure."""
    m = (np.clip(mask, 0, 1)*amount)[..., None].astype(np.float32)
    return rgb*(1-m) + m*np.asarray(colour, np.float32)


def _chamfer(x, y, x0, x1, y0, y1, cut):
    """Distance inside a rectangle with 45° corner cuts (negative outside). Pure."""
    dx0, dx1, dy0, dy1 = x-x0, x1-x, y-y0, y1-y
    k = np.float32(np.sqrt(.5))
    return np.minimum.reduce([dx0, dx1, dy0, dy1, (dx0+dy0-cut)*k, (dx1+dy0-cut)*k, (dx0+dy1-cut)*k, (dx1+dy1-cut)*k])


def _hash(i, j):
    """A repeatable 0..1 per integer cell. Pure."""
    v = np.sin(i*127.1 + j*311.7)*43758.5453
    return v - np.floor(v)


def _streaks(x, y, rng, amount):
    """Faint streaks along the road, nothing finer than a few centimetres across or a metre along. Pure."""
    columns = x.shape[1]//SUPERSAMPLE
    across = rng.normal(0, 1, columns+6)
    across = np.convolve(across, np.ones(6)/6, "same")[:columns]
    streak = np.repeat(across, SUPERSAMPLE)[None, :].astype(np.float32)
    return amount*(streak + .35*np.sin(2*np.pi*y/7.3 + 3*streak))


def _ticks(x, y, x0, y0, count=8, pitch=.11, width=.045, height=.26, slant=.35):
    """Slanted barcode ticks, the ID in the corner of a tunnel cassette. Pure."""
    u = x - x0 - slant*(y-y0)
    return (y >= y0) & (y <= y0+height) & (u >= 0) & (u <= count*pitch) & ((u % pitch) < width)


def lane_lights(x, y, panels, lane):
    """Neon RGB at atlas columns x and rows y in metres, for installed and live roads. Pure."""
    centre = panels//2 * lane
    # Leave a dark gap between the two 12 cm strokes so the pair reads as
    # a boundary even on the coarser live texture. Both strokes are continuous.
    # A five-metre dash fits between the transverse joints of each 8 m cassette.
    dash = (abs(y % 8 - 4) < 2.5)[:, None]
    light = np.zeros((len(y), len(x), 3), np.float32)
    for sign, colour in ((-1, (173, 41, 216)), (1, (31, 169, 215))):
        across = sign*(x-centre)
        d = abs(across-.15)
        pair = .88*np.exp(-(d/.07)**2) + .32*np.exp(-d/.14)
        lines = np.zeros_like(x)
        edge = centre if sign < 0 else panels*lane-centre
        for at in np.arange(lane, edge, lane):
            d = abs(across-at)
            lines += .50*np.exp(-(d/.055)**2) + .34*np.exp(-d/.23)
        reflection = .75*np.exp(-abs(across-(edge-.08))/.42)
        light += (pair + reflection + dash*lines)[..., None]*np.asarray(colour, np.float32)
    return light


@functools.lru_cache(maxsize=8)
def road(panels=3, lane=4., length=16.):
    """A road atlas of that many four-metre lanes, each a row of 8 m enamel cassettes. PNG bytes. Pure.

    It tiles every length metres along the road, like songtrack._neon_panels. A small dark diamond sits where two
    cassette corners meet at a divider."""
    rng = np.random.default_rng(7)
    # 64 pixels per metre keep the 3 cm outline sharp; wide roads stay below 2048 pixels.
    per_metre = min(64, 2048//int(panels*lane))
    w, h = int(panels*lane*per_metre), int(length*per_metre)
    x, y = _grid(w, h, panels*lane, length)
    i, j = np.floor(x/lane), np.floor(y/8.)
    lx, ly = x-i*lane, y-j*8.
    shade = (_hash(i, j)-.5)*4 + lx/lane*7 + _streaks(x, y, rng, 1.6)
    rgb = RACE_ASPHALT.astype(np.float32) - [6, 4, 6] + shade[..., None]*np.array([1., 1., 1.4], np.float32)
    inside = _chamfer(lx, ly, 0, lane, 0, 8., .45)
    rgb = _blend(rgb, (inside >= .028) & (inside < .07), CASSETTE_RIM, .55)
    rgb = _blend(rgb, inside < .028, CARBON)
    rgb = _blend(rgb, (lx > .35) & (lx < .85) & (ly > .42) & (ly < .47), INSET_ENAMEL+25, .9)
    rgb = _blend(rgb, _ticks(lx, ly, lane-1.35, .32), INSET_ENAMEL+10, .8)
    return _png(rgb + lane_lights(x[0], y[:, 0], panels, lane))


@functools.lru_cache(maxsize=1)
def shoulder(width=1.8, length=3.6):
    """One enamel cassette plate of the shoulder, with a few mica flecks left of the old stardust. PNG bytes. Pure.

    u runs from the road to the outer edge, one tile every length metres."""
    rng = np.random.default_rng(617)
    w, h = 256, 512
    x, y = _grid(w, h, width, length)
    rgb = CASSETTE.astype(np.float32) - 6 + (x/width*14)[..., None]*np.array([1., 1.2, 1.5], np.float32)
    rgb = rgb + _streaks(x, y, rng, 1.2)[..., None]
    inside = _chamfer(x, y, 0, width, 0, length, .3)
    rgb = _blend(rgb, (inside >= .02) & (inside < .06), CASSETTE_RIM, .85)
    rgb = _blend(rgb, inside < .02, CARBON + 10)
    rgb = _blend(rgb, (x > .25) & (x < .6) & (y > .3) & (y < .34), [97, 140, 168], .9)
    rgb = _blend(rgb, _ticks(x, y, width-.95, .22, count=6, height=.2), CASSETTE-20, .9)
    for colour, count in (([133, 166, 203], 520), ([158, 123, 190], 320), ([211, 217, 229], 120)):
        ys, xs = rng.integers(0, h*SUPERSAMPLE, count), rng.integers(0, w*SUPERSAMPLE, count)
        for dy in range(SUPERSAMPLE):
            for dx in range(SUPERSAMPLE):
                at = ((ys//SUPERSAMPLE)*SUPERSAMPLE+dy, (xs//SUPERSAMPLE)*SUPERSAMPLE+dx)
                rgb[at] = .55*np.asarray(colour) + .45*rgb[at]
    return _png(rgb)


# How long one tile of the glowing bottom is along the road: two cassettes, one per 6 m tunnel bay.
UNDERSIDE_TILE = 12.


@functools.lru_cache(maxsize=1)
def underside(bay=6.):
    """The glowing bottom of a Space deck: one lit cassette per 6 m bay between dark ribs. PNG bytes. Pure.

    The cassettes take turns in the neon edges' magenta and cyan; the tile holds two bays, so the turns run on along
    the deck. Two lighter light guides per bay, like the tunnel's vault luminaires."""
    w, h = 256, int(UNDERSIDE_TILE*32)
    x, y = _grid(w, h, 1., UNDERSIDE_TILE)
    ly = y - np.floor(y/bay)*bay
    magenta = (np.floor(y/bay) % 2 == 0)[..., None]
    accent = np.where(magenta, np.float32([255, 60, 190]), np.float32([50, 215, 255]))
    # The emissive multiplies this: dimmer than full colour, so a cassette does not bloom into one blot.
    rgb = accent*.62
    # Measured across a typical 15.6 m deck, so the corner cuts stay near 45°.
    inside = _chamfer(x*15.6, ly, .5, 15.1, .3, bay-.3, .7)
    rib = inside < 0
    rgb = _blend(rgb, (inside >= 0) & (inside < .1), accent*.85 + 255*.15, .5)
    guide = (abs(ly - bay/3) < .07) | (abs(ly - 2*bay/3) < .07)
    rgb = _blend(rgb, guide & ~rib, accent*.6 + 255*.4, .6)
    return _png(_blend(rgb, rib, NIGHT_GRAPHITE*.18))
