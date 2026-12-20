"""Alpine: a photographic summer pass of meadows, limestone, scree and spruce forest under a daylight sky.

relief shapes the terrain that songmars.terrain builds around the road. Meadow knolls lie beside the road, and
limestone massifs rise towards the edge of the grid, where they hide its border below the sky panorama. layers
splits the finished ground into four photo layers: meadow, rock, scree and forest floor. landscape bakes them into
one mask and a large-scale colour map, and finish makes the terrain CSP's classic multilayer ground with an ambientCG
colour and normal map per layer. GrassFX grows on the meadow layer (the mask's red channel, GRASS_FX).
"""
from dataclasses import replace
from functools import lru_cache
import io
from pathlib import Path
import re
import zipfile

import numpy as np
from PIL import Image

from app.paths import ROOT
from scenery import treefx
from track import groundmaterial, kn5, obj_to_kn5, songalpinefarm, songlandscape, songorbit, textures

# Photo layers by mask channel and their repeat in metres. Grass004: a mixed meadow sward, about 3 m across.
# marble_cliff_05: a drone scan of smooth, cracked limestone.
# Ground112: grey scree with stones. Ground048: dark humus and needles under spruce.
LAYERS = {"R": ("Grass004", "alpine_meadow", 3.), "G": ("marble_cliff_05", "alpine_rock", 36.),
          "B": ("Ground112", "alpine_scree", 7.), "A": ("Ground048", "alpine_forest", 4.)}
# Detail photos show what lies near the car; across the valley the baked colour map (_macro) alone must speak, or every
# mountainside becomes the same speckle. So each photo is evened out: (mean RGB or None to keep it, share of its own hue,
# contrast of its grain, contrast of what is larger than an eighth of the tile). Rock and gravel become pale limestone,
# and the lawn a duller alpine meadow.
GRADE = {"R": ((92, 103, 60), .8, .8, .3), "G": ((143, 137, 126), .3, 1.2, .3), "B": ((142, 135, 123), .3, .7, .15),
         "A": ((86, 80, 56), .8, .7, .2)}
SKY = "map2lap_alpine_sky.jpg"
MASK, MACRO = "alpine_mask.png", "alpine_macro.dds"
FACE_MASK, FACE_MACRO = "alpine_face_mask.png", "alpine_face_macro.dds"
# The colour map has about a pixel per metre: 4096 a side, 8192 along one longer than MACRO_LONG metres.
MASK_SIZE, MACRO_SIZE, MACRO_LONG = 2048, 4096, 5000.
# Between the photos' stones and the mountain's large forms lie joints, gullies and boulder fields of 3 to 30 m, which the
# colour map paints: a rock scan looks much the same at any size, so one spread over STRUCTURE_METRES gives them.
# (scan, contrast) of each ground layer.
STRUCTURE_METRES = 900.
STRUCTURES = {"R": ("Ground112", .05), "G": ("marble_cliff_02", .15), "B": ("Ground112", .10), "A": ("Ground112", .05)}
# Grain smaller than a pixel flickers while driving. Every mip level keeps CALM of the contrast plain averaging leaves.
CALM = .9
# AC's meadow light values, tuned by eye on real tracks (obj_to_kn5.VALUES["grass"]). The sun lights the ground.
LIGHT = {"ksAmbient": .41, "ksDiffuse": .27, "ksSpecular": .02, "ksSpecularEXP": 10.}
# Steepest slope (metres per metre) that songmars.terrain keeps: 54 degrees leaves room for limestone faces.
# The dunes of the other planets stop at 34 degrees, where loose sand slides.
STEEPEST = 1.4
# Rock takes over between 38 and 48 degrees: steep alpine meadow still holds its sod up to about 40 degrees, and the
# cliffs proper (CLIFF_ANGLE) are their own mesh.
ROCK_FROM, ROCK_TO = 38., 48.
# Road: an even asphalt scan, two metres wide, laid in random patches so that nothing repeats within the 16 m atlas.
# Larger blotches than ASPHALT_GRAIN metres would come back with every atlas, so they go. ASPHALT_GREY: its mean colour.
ROAD = ("asphalt_pit_lane", 2.)
ASPHALT_GRAIN, ASPHALT_GREY = .12, (92., 91., 88.)
# Tyres polish two tracks TRACK metres either side of each lane's middle a little darker.
TRACK, POLISH = .8, .05
# Dashes in metres (paint, period): the long dashed centre line between the two directions and the shorter lane lines.
# Both periods divide the 16 m atlas, so the dashes continue across its seam. Lines 12 cm wide.
CENTRE_DASH, LANE_DASH, LINE_WIDTH = (6., 16.), (3., 8.), .12
PAINT = (236, 236, 230)
# The road's bumps fade faster than its colour: a few metres away they are finer than a pixel, and what the compression
# leaves of them there is its own grid of blocks.
ROAD_CALM = .5
# AC's asphalt light values (obj_to_kn5.VALUES["asphalt"]).
ASPHALT = {"ksAmbient": .41, "ksDiffuse": .27, "ksSpecular": .04, "ksSpecularEXP": 12.}
# Trees keep TREE_CLEAR metres from the road centre: beyond the barrier and the GRAVEL verge, so no crown hangs into the
# road at speed. A spruce up close stands about every 6 m in the forest layer (FOREST_PITCH).
TREE_CLEAR, FOREST_PITCH = 34., 6.
# The meadow lies LAWN metres under the surface the car drives on beside the road (less would flicker through the shoulder
# in the distance) and falls back to the open ground over VERGE_FALL metres behind the fence.
LAWN, VERGE_FALL = .08, 10.
# Old sycamore maples stand alone on the pastures beside the road, MAPLE_PITCH metres apart or more, at most MAPLE_FAR from
# it, and keep MAPLE_ROOM metres of meadow to themselves.
MAPLE_PITCH, MAPLE_FAR, MAPLE_ROOM = 150., 150., 17.
TREE_BATCH = 1000
# Colour of the crowns from tree to tree: as painted, sunny, deep and bluish, fresh green.
TINTS = ((1., 1., 1.), (1.12, 1.06, .9), (.9, .95, .94), (1.04, 1.1, .96))
# Cliffs: songmars.terrain's 10 m grid cannot hold a rock face, so refine samples it again every 2.5 m (FINE times finer
# while the grid stays under FINE_CELLS cells) and carves cliff bands, buttresses and gullies into the massifs. The
# structure fades in between STRUCTURE metres from the road: within the first, the surface stays the coarse one that
# the runoff banks hang on.
# The carved steps need about 5 m: on 10 m they alias into rows of diamonds. FINE_CELLS gives that to an area of 40 km2
# (an 8.5 km route covers 30); larger ones still fall back to 10 m, as 2.5 million triangles and 12 GB while building
# are about what a player's PC holds.
FINE, FINE_CELLS = 4, 1_600_000
STRUCTURE = (35., 90.)
# Erosion: water cuts furrows down every slope, FURROWS metres apart at the top level and half as far at each further one,
# each FURROW_DEPTH of its spacing deep.
FURROWS, FURROW_DEPTH = 120., .085
# Triangles steeper than CLIFF_ANGLE are cliff: their own mesh, mapped along the face (box projection) with the
# texture of its rock style (STYLES). Below it the ground's planar mapping stretches at most 1.6 times.
# Their border zigzags along the grid's triangles, so nothing may change there: the faces have a colour map and a mask of
# their own (_faces), which start at the border with the ground's colour and layers and turn into cliff further in.
CLIFF_ANGLE = 52.
# Faces are packed into the map by blocks of FACE_BLOCK fine cells, FACE_PAD pixels apart.
FACE_BLOCK, FACE_SIZE, FACE_PAD = 64, 4096, 4
# Rock styles: each region of the massifs weathers its own way, and each style's cliffs wear the scan of a real rock face
# (tools/get_textures.py), enlarged about twice so that its joints read from the road.
#   bands: bedded limestone, cliff bands of 26 to 56 m with grass ledges between them.
#   walls: Dolomite, walls of 90 to 170 m, nearly vertical, broken into towers.
#   slabs: inclined beds, smooth slabs dipping 20 to 35 degrees with short steps across them.
#   crags: crystalline rock without beds, sharp ridges, deep gullies and blocky steps.
STYLES = {"bands": "marble_cliff_06", "walls": "marble_cliff_04", "slabs": "marble_cliff_05", "crags": "marble_cliff_02"}
# Metres per repeat of each scan, its GRADE and its structure's contrast. Scans are enlarged several times: from the road, at
# 100 m and more, their joints must read as joints and not as grain. Their colour is that of the gentler rock around them.
CLIFFS = {"marble_cliff_06": (34., ((143, 136, 124), .35, 1.3, 1.2), .13), "marble_cliff_04": (52., ((144, 138, 126), .35, 1.3, 1.2), .14),
          "marble_cliff_05": (48., ((143, 137, 126), .3, 1.4, 1.1), .12), "marble_cliff_02": (40., ((139, 133, 123), .25, 1.2, 1.), .14)}
# A style covers regions of about STYLE_SIZE metres and hands over to the next within about 40.
STYLE_SIZE = 650.
# Terrain tiles of TILE x TILE fine cells: CSP culls the mountains tile by tile.
TILE = 128
# CSP's GrassFX grows grass on the terrain where the meadow channel exceeds half, and TreeFX draws the trees
# (extension/trees, written by write) as instances of one model per species.
# CSP GrassFX on the meadow: by default it grows only where the surface colour is green enough and not too bright, which
# the sunlit photo meadow is not. So colour plays no part (the thresholds below let every colour through) and the
# multilayer mask decides instead: full grass on the meadow layer (R), none on rock (G) and scree (B), sparse tufts on
# the forest floor (A). The road and the shoulders occlude it where the terrain runs on beneath them. Grass about knee
# high and uncut (SHAPE_SIZE 1.5: CSP's 1.0 is short track grass).
CONFIG = """
[GRASS_FX]
GRASS_MATERIALS = alpine_terrain
OCCLUDING_MATERIALS = song_road, alpine_shoulder, alpine_line, music_pit_asphalt, music_pit_paint
ORIGINAL_GRASS_MATERIALS =
MASK_MAIN_THRESHOLD = -1
MASK_RED_THRESHOLD = 0
MASK_MIN_LUMINANCE = -1
MASK_MAX_LUMINANCE = 1
MASK_BLUR = 1
SHAPE_SIZE = 1.5
SHAPE_TIDY = 0.0
SHAPE_CUT = 0.0

[GRASS_FX_CONFIGURATION_A]
MASK_MAIN_THRESHOLD = 100
MASK_MIN_LUMINANCE = 2
MASK_MAX_LUMINANCE = 3

[GRASS_FX_CONFIGURATION_B]
MASK_MAIN_THRESHOLD = 100
MASK_MIN_LUMINANCE = 2
MASK_MAX_LUMINANCE = 3
SHAPE_SIZE = 1.0

[GRASS_FX_ADJUSTMENT_0]
MATERIALS = alpine_terrain
USE_MULTILAYER_MASK = 1
MASK_R = -10
MASK_G = A, 3
MASK_B = A, 3
MASK_A = B, 0.8

; The mountains cast shadows only at a low sun: by day their shadows end in rings around the camera, which wander over the
; rock like a veil while driving (as make_track_folder.EXT_CONFIG for generated ground).
[SHADER_REPLACEMENT_...]
MATERIALS = alpine_terrain, alpine_cliff_?
CAST_SHADOWS = TERRAIN

[TREES]
LIST_0 = trees/trees.txt
"""


def _smooth(t):
    """Quintic ease from 0 to 1 over t in 0..1, clipped outside. Pure."""
    t = np.clip(t, 0., 1.)
    return t*t*t*(t*(6.*t-15.)+10.)


def _noise(x, z, wavelength, rng):
    """Value noise in 0..1 on the grid with world axes x and z, one lattice cell per wavelength metres. Pure given rng."""
    u = (x-x[0])/wavelength
    v = (z-z[0])/wavelength
    lattice = rng.random((int(v[-1])+3, int(u[-1])+3))
    i, j = u.astype(int), v.astype(int)
    a, b = _smooth(u-i), _smooth(v-j)[:, None]
    top = lattice[j][:, i]*(1.-a)+lattice[j][:, i+1]*a
    bottom = lattice[j+1][:, i]*(1.-a)+lattice[j+1][:, i+1]*a
    return top*(1.-b)+bottom*b


def _ridged(x, z, wavelength, rng, octaves=4):
    """Sharp-crested ridges in 0..1: folded noise, each octave weighted by the crest below it. Pure given rng."""
    total, weight, amplitude, norm = 0., 1., 1., 0.
    for k in range(octaves):
        crest = (1.-abs(2.*_noise(x, z, wavelength/2**k, rng)-1.))**2
        total = total+crest*weight*amplitude
        norm += amplitude
        weight = np.clip(crest*1.6, 0., 1.)
        amplitude *= .5
    return total/norm


def relief(x, z, clearance, seed):
    """Near relief and the massifs around the pass, in metres above the local ground: (relief, ridge). Pure.

    Meadow knolls and shallow gullies of up to about ten metres give the open ground beside the road its shape.
    Limestone ridges climb from 120 m beyond the road and stand 150 to 480 m high at the edge of the grid. Their saddles
    vary, so the sky panorama's distant peaks show between them."""
    rng = songorbit._random(seed, "alpine/relief")
    knolls = 9.*(_noise(x, z, 260., rng)-.5)+5.*(_noise(x, z, 95., rng)-.5)+2.*(_noise(x, z, 37., rng)-.5)
    massif = _ridged(x, z, 900., rng)
    saddles = .55+.45*_noise(x, z, 2100., rng)
    rise = _smooth((clearance-120.)/520.)
    # A gentle foot slope before the cliffs: valley floors are rarely flat in the Alps.
    foot = 40.*_smooth((clearance-90.)/400.)
    return knolls, rise*(foot+saddles*(110.+380.*massif))


def _linear(x, z, y, xf, zf):
    """y of the grid x, z at the points xf, zf, linear on each of the grid's two triangles per cell as songmars meshes
    them (the corners (0, 0), (1, 0), (0, 1) and (1, 0), (1, 1), (0, 1)), so it reproduces that surface exactly. Pure."""
    i = np.clip(np.searchsorted(x, xf, "right")-1, 0, len(x)-2)
    j = np.clip(np.searchsorted(z, zf, "right")-1, 0, len(z)-2)
    a = ((xf-x[i])/(x[i+1]-x[i]))[None, :]
    b = ((zf-z[j])/(z[j+1]-z[j]))[:, None]
    i, j = i[None, :], j[:, None]
    y00, y01, y10, y11 = y[j, i], y[j, i+1], y[j+1, i], y[j+1, i+1]
    first = y00+a*(y01-y00)+b*(y10-y00)
    second = y11+(1.-a)*(y10-y11)+(1.-b)*(y01-y11)
    return np.where(a+b <= 1., first, second)


def _blur(field, radius):
    """Box blur by radius samples along both axes, three passes (near Gaussian), edges held. Pure."""
    out = field
    for _ in range(3):
        for axis in (0, 1):
            pad = [(radius+1, radius) if a == axis else (0, 0) for a in (0, 1)]
            c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis)
            n = c.shape[axis]
            out = (np.take(c, range(2*radius+1, n), axis=axis)-np.take(c, range(0, n-2*radius-1), axis=axis))/(2*radius+1)
    return out


def _noise_at(u, v, wavelength, rng):
    """Value noise in 0..1 at arbitrary points u, v (same shape), one lattice cell per wavelength. Pure given rng."""
    s, t = (u-u.min())/wavelength, (v-v.min())/wavelength
    lattice = rng.random((int(t.max())+3, int(s.max())+3))
    i, j = s.astype(int), t.astype(int)
    a, b = _smooth(s-i), _smooth(t-j)
    return ((lattice[j, i]*(1.-a)+lattice[j, i+1]*a)*(1.-b)+(lattice[j+1, i]*(1.-a)+lattice[j+1, i+1]*a)*b)


def _cells(u, v, size, spread, rng):
    """A value per Voronoi cell of about size metres, normal with spread, blended with the neighbouring cell's over
    the last metre and a half before their border: sharp-edged blocks that never tear the surface. Pure given rng."""
    s, t = (u-u.min())/size, (v-v.min())/size
    ci, cj = s.astype(int), t.astype(int)
    shape = (int(t.max())+3, int(s.max())+3)
    jitter = rng.uniform(.1, .9, shape+(2,))
    value = rng.normal(0., spread, shape)
    best, second = np.full(u.shape, np.inf), np.full(u.shape, np.inf)
    first_value, second_value = np.zeros(u.shape), np.zeros(u.shape)
    for dj in (-1, 0, 1):
        for di in (-1, 0, 1):
            pi, pj = np.clip(ci+di, 0, shape[1]-1), np.clip(cj+dj, 0, shape[0]-1)
            d = np.hypot(s-pi-jitter[pj, pi, 0], t-pj-jitter[pj, pi, 1])*size
            here = value[pj, pi]
            nearer = d < best
            closer = ~nearer & (d < second)
            second_value = np.where(nearer, first_value, np.where(closer, here, second_value))
            second = np.where(nearer, best, np.where(closer, d, second))
            first_value = np.where(nearer, here, first_value)
            best = np.where(nearer, d, best)
    blend = .5*(1.-_smooth((second-best)/2./1.5))
    return first_value*(1.-blend)+second_value*blend


def _waves(u, v, side_u, side_v, rng):
    """Cosine and sine of stripes one lattice cell apart that run square to the unit field side, joined smoothly where
    it turns. u, v: position in cells. Pure given rng.

    Every cell holds a stripe pattern of its own phase around a random point; the sixteen nearest are blended."""
    u, v = u-u.min()+1., v-v.min()+1.
    i, j = u.astype(int), v.astype(int)
    points = rng.random((int(j.max())+4, int(i.max())+4, 2))
    total_c, total_s = np.zeros_like(u), np.zeros_like(u)
    for dj in range(-1, 3):
        for di in range(-1, 3):
            point = points[j+dj, i+di]
            du, dv = i+di-.5+point[..., 0]-u, j+dj-.5+point[..., 1]-v
            weight = np.maximum(np.exp(-2.*(du*du+dv*dv))-.0111, 0.)
            phase = 2.*np.pi*(du*side_u+dv*side_v)
            total_c += weight*np.cos(phase)
            total_s += weight*np.sin(phase)
    length = np.maximum(np.hypot(total_c, total_s), 1e-6)
    return total_c/length, total_s/length


def furrows(xf, zf, base, seed):
    """What running water carves into the surface base[z, x]: (metres to add, crest). Pure.

    crest runs from -1 in the gullies to 1 on the ribs between them, 0 on flat ground. Each level's own slopes turn the
    next finer one, so small gullies drain into the large ones like the branches of a tree."""
    rng = songorbit._random(seed, "alpine/furrows")
    X, Z = np.meshgrid(xf, zf)
    pitch = max(xf[1]-xf[0], zf[1]-zf[0])
    gz, gx = np.gradient(_blur(base, max(1, int(round(14./pitch)))), zf, xf)
    steep = np.hypot(gx, gz)
    # Meadow holds its sod on gentle ground: furrows begin at about 10 degrees and are full from 30.
    gate = _smooth((steep-.17)/.42)
    cut, crest, share, spacing, weight = np.zeros_like(base), np.zeros_like(base), 0., FURROWS, 1.
    while spacing >= max(6.*pitch, 14.):
        length = np.maximum(np.hypot(gx, gz), 1e-6)
        side_x, side_z = -gz/length, gx/length
        c, s = _waves(X/spacing, Z/spacing, side_x, side_z, rng)
        depth = FURROW_DEPTH*spacing*gate
        cut += depth*c
        slope = 2.*np.pi/spacing*depth*s
        gx, gz = gx+slope*side_x, gz+slope*side_z
        crest += weight*c
        share += weight
        spacing, weight = spacing/2., weight*.7
    return cut, crest/max(share, 1e-6)*gate


def _fine_step(cells):
    """How many times finer than its 10 m grid a terrain of cells cells is carved. Pure."""
    return next(k for k in range(FINE, 0, -1) if cells*k*k <= FINE_CELLS or k == 1)


def refine(x, z, y, clearance, seed, trace=None):
    """The terrain again on a grid FINE times finer, with cliff bands, buttresses and gullies carved into the massifs:
    (xf, zf, yf, clearance on it). Pure.

    Limestone weathers in steps: hard beds stand as cliffs, soft ones as grassy or scree ledges. On slopes steeper than
    about 25 degrees each band of 26 to 56 m height becomes a riser at 70 to 85 degrees and a ledge of about 12. The bands
    wander and dip, buttresses shift them block by block and gullies cut down the fall line. Within STRUCTURE[0] m of
    the road the surface is the coarse one (linear on its triangles). trace: a dict that receives the furrows' "crest" field."""
    cells = (len(x)-1)*(len(z)-1)
    step = _fine_step(cells)
    xf = np.linspace(x[0], x[-1], (len(x)-1)*step+1)
    zf = np.linspace(z[0], z[-1], (len(z)-1)*step+1)
    # Carved twice as fine and averaged: a step only a cell or two wide that slants across the grid would become a
    # staircase, whose teeth the sun draws as a zigzag on the wall.
    x2, z2 = np.linspace(x[0], x[-1], 2*len(xf)-1), np.linspace(z[0], z[-1], 2*len(zf)-1)
    base, clear = _linear(x, z, y, x2, z2), _linear(x, z, clearance, x2, z2)
    near = _smooth((clear-STRUCTURE[0])/(STRUCTURE[1]-STRUCTURE[0]))
    cut, crest = furrows(x2, z2, base, seed)
    carved = base+near*cut
    if trace is not None:
        trace["crest"] = _halved(near*crest)
    added = _halved(near*cut+_structure(x2, z2, carved, clear, seed))
    return xf, zf, _linear(x, z, y, xf, zf)+added, _linear(x, z, clearance, xf, zf)


def _halved(field):
    """Every second sample of field along both axes, each the 1-2-1 mean of its neighbourhood, edges held. Pure."""
    for _ in range(2):
        wide = np.pad(field, ((1, 1), (0, 0)), mode="edge")
        field = ((wide[:-2]+2.*wide[1:-1]+wide[2:])/4.)[::2].T
    return field


def styles(xf, zf, seed):
    """Weights of each rock style (STYLES, in order) on the grid xf, zf, summing to 1: shape (styles, z, x). Pure.

    Each style has a smooth random field; the strongest wins its region. Borders stay about 40 m wide: two styles'
    steps blended over more cancel out into a plain slope."""
    rng = songorbit._random(seed, "alpine/styles")
    fields = np.stack([_noise(xf, zf, STYLE_SIZE, rng) for _ in STYLES])
    weights = np.exp(40.*(fields-fields.max(axis=0)))
    return weights/weights.sum(axis=0)


def _terrace(base, band, level, riser, ledge, least=0., rng=None):
    """Height stepped into bands of band metres: a ledge rising ledge of the band, then a riser over riser of the band's
    run. level shifts the bands. least: the height base climbs over the narrowest riser the grid can hold (_structure).
    rng: each band gets its own thickness, .5 to 1.6 of band; None: all the same.
    Returns (height, how much steeper than the slope it stands here, 0..1). Pure."""
    t = (base+level)/band
    if rng is not None:
        # Bed k reaches from edges[k] to edges[k+1], in bands: t counts beds from here on.
        edges = np.floor(t.min())-2.+np.r_[0., np.cumsum(rng.uniform(.5, 1.6, int(np.ptp(t)/.5)+8))]
        count = np.arange(len(edges), dtype=float)
        t = np.interp(t, edges, count)
        least = least/np.diff(edges)[np.clip(t.astype(int), 0, len(edges)-2)]
    riser = np.clip(np.maximum(riser, least/band), 0., .7)
    f = t-np.floor(t)
    s = np.clip((f-(1.-riser))/riser, 0., 1.)
    stepped = np.floor(t)+ledge*f+(1.-ledge)*_smooth(s)
    if rng is not None:
        stepped = np.interp(stepped, count, edges)
    stepped = stepped*band-level
    return stepped, np.clip((1.-ledge)*30.*s*s*(1.-s)**2/riser/2., 0., 1.)


def _bands(X, Z, base, rng, least=0.):
    """Bedded limestone: cliff bands of 13 to 90 m, thick and thin ones in turn, that wander along the mountain. The furrows in base already push the
    cliffs out into buttresses and back into gullies. Pure given rng."""
    band = 26.+30.*_noise_at(X, Z, 520., rng)
    level = band*(1.4*(_noise_at(X, Z, 320., rng)-.5)+.5*(_noise_at(X, Z, 90., rng)-.5)+.16*(_noise_at(X, Z, 50., rng)-.5))
    stepped, face = _terrace(base, band, level, .10+.12*_noise_at(X, Z, 240., rng), .32, least, rng)
    # A band thins out into the slope and another sets in: unbroken parallel lines would look like a contour map.
    patch = _smooth((_noise_at(X, Z, 190., rng)-.22)/.4)
    return base+patch*(stepped-base), face*patch


def _walls(X, Z, base, rng, least=0.):
    """Dolomite: walls of 90 to 170 m on short ledges; towers of about 80 m shift each wall's foot. Pure given rng."""
    band = 90.+80.*_noise_at(X, Z, 700., rng)
    level = band*((_noise_at(X, Z, 420., rng)-.5)+.3*(_noise_at(X, Z, 85., rng)-.5)+.06*(_noise_at(X, Z, 45., rng)-.5))
    return _terrace(base, band, level, .15+.10*_noise_at(X, Z, 300., rng), .10, least)


def _slabs(X, Z, base, rng, least=0.):
    """Inclined beds: within a band of 50 to 100 m the ground lies in its bedding plane (no ledge of its own), so a flank
    facing the dip is one smooth slab after another and a flank facing away steps in scarps. Pure given rng.

    Folding gave the whole massif one dip. If it turned from place to place, the plane's height would change by the
    distance from the origin and crowd the steps into a comb."""
    heading, dip = rng.uniform(0., 2.*np.pi), np.tan(np.radians(rng.uniform(18., 27.)))
    tilt = ((X-X.mean())*np.cos(heading)+(Z-Z.mean())*np.sin(heading))*dip
    band = 75.
    level = band*(1.1*(_noise_at(X, Z, 380., rng)-.5)+.3*(_noise_at(X, Z, 110., rng)-.5)+.08*(_noise_at(X, Z, 50., rng)-.5))
    stepped, face = _terrace(base+tilt, band, level, .12, .0, least)
    # Whole slabs have slid off in places: steps in patches, never one even staircase over a mountain side.
    patch = _smooth((_noise_at(X, Z, 230., rng)-.3)/.3)
    return base+patch*(stepped-tilt-base), face*patch


def _crags(X, Z, base, rng, least=0.):
    """Crystalline rock: no beds, but sharp ridges and towers, and blocks stepping a few metres against each other where
    the rock broke along joints. Pure given rng."""
    crest = (1.-np.abs(2.*_noise_at(X, Z, 150., rng)-1.))**2+.4*(1.-np.abs(2.*_noise_at(X, Z, 70., rng)-1.))**2
    blocks = _cells(X, Z, 16., 1.3, rng)+_cells(X, Z, 38., 2.6, rng)
    height = base+24.*(crest-.55)+blocks
    face = np.clip(np.abs(blocks)/5., 0., 1.)
    return height, face


ROCK_STYLES = {"bands": _bands, "walls": _walls, "slabs": _slabs, "crags": _crags}
# The base slope (degrees) from which each style breaks the ground, over how many degrees it takes over, and how much
# of its region stays steep meadow (a threshold on a 0..1 field: bands leave about half, Dolomite walls none).
STYLE_SLOPE = {"bands": (18., 14., .35), "walls": (8., 12., -.25), "slabs": (15., 12., .15), "crags": (20., 14., .2)}


# RISER: the narrowest cliff in metres, seen from above: two cells of the 5 m grid that a long road gets (_fine_step).
RISER, LEDGE_FURROWS = 10., .3


def _structure(xf, zf, base, clearance, seed):
    """Height added to base on the fine grid: each rock style's cliffs blended by styles, then roughness.
    Pure."""
    rng = songorbit._random(seed, "alpine/cliffs")
    X, Z = np.meshgrid(xf, zf)
    pitch = max(xf[1]-xf[0], zf[1]-zf[0])
    smooth = _blur(base, max(1, int(round(12./pitch))))
    gz, gx = np.gradient(smooth, zf, xf)
    angle = np.degrees(np.arctan(np.hypot(gx, gz)))
    # A riser makes every metre of base five to eight metres of wall: furrows only a few cells wide would crown it with a
    # comb of spikes. So the steps follow the ground without them, and no riser is narrower than RISER metres.
    broad = _blur(base, max(1, int(round(RISER/pitch))))
    least = RISER*np.hypot(gx, gz)
    # Not every mountainside is rock: whole flanks stay steep meadow between those that break into cliffs, as many as
    # the style leaves (STYLE_SLOPE).
    meadow = _noise_at(X, Z, 520., rng)
    near = _smooth((clearance-STRUCTURE[0])/(STRUCTURE[1]-STRUCTURE[0]))
    weights = styles(xf, zf, seed)
    delta, face, strength = np.zeros_like(base), np.zeros_like(base), np.zeros_like(base)
    for weight, (name, shape) in zip(weights, ROCK_STYLES.items()):
        here = weight > .01
        if not here.any():
            continue
        # Each style from its own slope on: Dolomite walls rise straight out of gentle scree and meadow.
        low, span, green = STYLE_SLOPE[name]
        gate = weight*_smooth((angle-low)/span)*_smooth((meadow-green)/.22)
        height, steep = shape(X, Z, broad, songorbit._random(seed, "alpine/style/"+name), least)
        # Ledges lie flat in the furrows' way too: they keep LEDGE_FURROWS of the small ones that broad leaves out.
        delta += np.where(here, gate*(height-base+LEDGE_FURROWS*(base-broad)), 0.)
        face += np.where(here, gate*steep, 0.)
        strength += np.where(here, gate, 0.)
    delta, face, strength = delta*near, face*near, strength*near
    rough = 2.*(_noise_at(X, Z, 34., rng)-.5)+.5*(_noise_at(X, Z, 13., rng)-.5)
    # On the risers the face itself undulates: a few metres of height move an 80 degree face by a metre.
    faces = 4.*(_noise_at(X, Z, 12., rng)-.5)*face*strength
    return delta+strength*rough+faces


def steep_faces(xf, zf, yf):
    """The grid's triangles: (vertex indices, face normals pointing up, whether each is cliff, its cell). Pure."""
    X, Z = np.meshgrid(xf, zf)
    points = np.stack((X, yf, Z), axis=-1).reshape(-1, 3)
    rows, cols = len(zf), len(xf)
    base = np.arange(rows*cols).reshape(rows, cols)[:-1, :-1]
    t = (base[..., None, None]+np.array([[0, 1, cols], [1, cols+1, cols]])).reshape(-1, 3)[:, ::-1]
    face = np.cross(points[t[:, 1]]-points[t[:, 0]], points[t[:, 2]]-points[t[:, 0]])
    face *= np.where(face[:, 1:2] < 0., -1., 1.)
    steep = face[:, 1] < np.cos(np.radians(CLIFF_ANGLE))*np.linalg.norm(face, axis=1)
    return t, face, steep, np.repeat(np.arange((rows-1)*(cols-1)), 2)


def inside(shape, t, steep):
    """How far into a cliff each grid vertex lies: 0 wherever a gentler triangle touches it, more than half from the next
    vertex on, 1 from about three. Pure."""
    gentle = np.bincount(t[~steep].ravel(), minlength=shape[0]*shape[1]).reshape(shape) > 0
    core = (~gentle).astype("f")
    return core*(.6+.4*_smooth((_blur(core, 1)-.35)/.6))


def meshes(xf, zf, yf, ground, cliffs, rock, clearance, seed):
    """The refined terrain's KN5 nodes, tile by tile, and the layout of its cliff faces: (nodes, faces). Pure.

    The ground has the planar mapping of the multilayer material; cliff faces (steeper than CLIFF_ANGLE) are mapped along
    the face into the shared map that _faces paints, then split finely and carved (songalpinecliffs). The ground's normals
    come from the height field, and the cliffs' turn into them at the border, so light runs on across it.
    cliffs: the cliff material index per rock texture; rock: the texture of each grid vertex's style (names); clearance:
    each grid vertex's metres to the road."""
    from track import songalpinecliffs
    X, Z = np.meshgrid(xf, zf)
    gz, gx = np.gradient(yf, zf, xf)
    normal = np.stack((-gx, np.ones_like(yf), -gz), axis=-1)
    normal = (normal/np.linalg.norm(normal, axis=-1, keepdims=True)).reshape(-1, 3)
    points = np.stack((X, yf, Z), axis=-1).reshape(-1, 3)
    uv = np.column_stack(((points[:, 0]-xf[0])/np.ptp(xf), -(points[:, 2]-zf[0])/np.ptp(zf)))
    t, face, steep, cell = steep_faces(xf, zf, yf)
    row, col = cell//(len(xf)-1), cell % (len(xf)-1)
    tile = row//TILE*(len(xf)//TILE+1)+col//TILE
    nodes = []

    def add(name, index, chosen, p, uv, n, triangles):
        order = np.argsort(tile[chosen], kind="stable")
        sorted_tiles, triangles = tile[chosen][order], triangles[order]
        for part in np.split(triangles, np.flatnonzero(np.diff(sorted_tiles))+1):
            if len(part):
                used, local = np.unique(part.ravel(), return_inverse=True)
                nodes.extend(obj_to_kn5.mesh_nodes(name, index, True, p[used], uv[used], local.reshape(-1, 3), normals=n[used]))
    add("nocol_alpine_terrain", ground, ~steep, points, uv, normal, t[~steep])
    block = row//FACE_BLOCK*(len(xf)//FACE_BLOCK+1)+col//FACE_BLOCK
    faces = _pack(points, t[steep], face[steep], block[steep])
    carved = songalpinecliffs.carve(points, t[steep], normal, inside(yf.shape, t, steep).ravel(), clearance.ravel(), seed)
    parent, count = carved["parent"], len(carved["points"])
    corners = faces["triangles"][parent]
    face_uv = np.einsum("nck,nkd->ncd", carved["share"], faces["uv"][corners]).reshape(-1, 2)
    # One vertex per point and chart of the map: charts lie apart in it.
    keys, first, triangles = np.unique((faces["chart"][corners[:, :1]]*count+carved["triangles"]).ravel(), return_index=True,
                                       return_inverse=True)
    triangles, at = triangles.reshape(-1, 3), keys % count
    style = rock.ravel()[t[steep][:, 0]][parent]
    for name, index in cliffs.items():
        here = style == name
        if here.any():
            add("nocol_alpine_cliff", index, np.flatnonzero(steep)[parent[here]], carved["points"][at], face_uv[first],
                carved["normal"][at], triangles[here])
    faces["style"] = np.zeros(len(points), "i1")
    for k, name in enumerate(cliffs):
        faces["style"][rock.ravel() == name] = k
    return nodes, faces


def _pack(points, t, face, block):
    """Lay the cliff triangles t over points flat into one square map of FACE_SIZE pixels. Pure.

    Each face takes the vertical plane across its main horizontal direction; u runs to the right as seen from outside (up x
    outward) and rows run down, so the scan stands upright and never mirrors. The faces of one block that look the same way
    lie in one rectangle; rectangles stand on shelves. Returns vertex (the point of each map vertex), chart (its rectangle), pixel, uv, triangles and scale (pixels per metre, at most 1)."""
    x_facing = np.abs(face[:, 0]) >= np.abs(face[:, 2])
    side = np.where(x_facing, np.where(face[:, 0] > 0, 0, 1), np.where(face[:, 2] > 0, 2, 3))
    charts, chart = np.unique(block*4+side, return_inverse=True)
    n = len(points)
    keys, triangles = np.unique((np.repeat(chart, 3)*n+t.ravel()), return_inverse=True)
    vertex, own = keys % n, keys//n
    q, way = points[vertex], charts[own] % 4
    across = np.select([way == 0, way == 1, way == 2], [-q[:, 2], q[:, 2], q[:, 0]], -q[:, 0])
    left, right, top, foot = (np.full(len(charts), v) for v in (np.inf, -np.inf, -np.inf, np.inf))
    np.minimum.at(left, own, across)
    np.maximum.at(right, own, across)
    np.maximum.at(top, own, q[:, 1])
    np.minimum.at(foot, own, q[:, 1])
    scale = 1.
    while len(charts):
        wide = np.ceil((right-left)*scale).astype(int)+2*FACE_PAD
        high = np.ceil((top-foot)*scale).astype(int)+2*FACE_PAD
        place = _shelves(wide, high)
        if place is not None:
            break
        scale *= .94
    else:
        place = np.zeros((0, 2))
    pixel = np.column_stack(((across-left[own])*scale, (top[own]-q[:, 1])*scale))+place[own]+FACE_PAD
    return {"vertex": vertex, "chart": own, "pixel": pixel, "uv": pixel/FACE_SIZE*[1., -1.],
            "triangles": triangles.reshape(-1, 3), "scale": scale}


def _shelves(wide, high):
    """The corner (column, row) of each rectangle on shelves of a FACE_SIZE square, tallest first; None if they do not fit. Pure."""
    place, x, y, shelf = np.zeros((len(wide), 2)), 0, 0, 0
    for k in np.argsort(-high, kind="stable"):
        if x+wide[k] > FACE_SIZE:
            x, y, shelf = 0, y+shelf, 0
        shelf = max(shelf, high[k])
        if y+shelf > FACE_SIZE:
            return None
        place[k] = x, y
        x += wide[k]
    return place


def _field(shape, size, rng):
    """Smooth noise of unit variance on an image that wraps, its features size = (rows, columns) pixels. Pure given rng."""
    v, u = np.fft.fftfreq(shape[0])[:, None], np.fft.rfftfreq(shape[1])[None, :]
    keep = np.exp(-2.*((np.pi*v*size[0]/2.)**2+(np.pi*u*size[1]/2.)**2))
    keep[0, 0] = 0.
    field = np.fft.irfft2(np.fft.rfft2(rng.standard_normal(shape))*keep, shape)
    return (field/field.std()).astype("f")


def cliff_material(source, scale):
    """The cliff faces' multilayer material for the rock scan source: the scan with CSP's tiling fix, and the ground's rock,
    scree and meadow, mixed and coloured by the map of all faces (_faces) with scale pixels per metre. Returns (material,
    images). Pure."""
    name = "alpine_cliff_"+next(name for name, scan in STYLES.items() if scan == source)
    metres, grade, _ = CLIFFS[source]
    (colour, colour_data), (normal, normal_data) = photo(source, name)
    extent = FACE_SIZE/scale
    channels = {"R": (colour, normal, (extent/metres,)*2, True)}
    for channel, layer in (("G", "G"), ("B", "B"), ("A", "R")):
        ground, label, repeat = LAYERS[layer]
        channels[channel] = (*(f for f, _ in photo(ground, label)), (extent/repeat,)*2, True)
    material = groundmaterial.classic(_material(name, FACE_MACRO), FACE_MACRO, FACE_MASK, channels)
    return material, [(colour, mipped(_graded(colour_data, *grade))), (normal, mipped(normal_data, .5))]


@lru_cache(maxsize=8)
def _relief(source):
    """The scan source as a structure over STRUCTURE_METRES: its light and dark of 3 to 60 m, spread 1 around 0. Pure."""
    grey = _photo_tile(source, "Color", 1024).mean(axis=2)
    fine = _wrapped_blur(grey, .6)-_wrapped_blur(grey, 34.)
    return np.clip(fine/fine.std(), -2.5, 2.5)


def _structure_at(source, u, v):
    """_relief of source at u, v metres (arrays that broadcast), blended between its pixels. Pure."""
    tile = _relief(source)
    u, v = u/STRUCTURE_METRES*len(tile), v/STRUCTURE_METRES*len(tile)
    i, j = np.floor(u).astype(int), np.floor(v).astype(int)
    a, b = (u-i).astype("f"), (v-j).astype("f")
    i, j, k, m = i % len(tile), j % len(tile), (i+1) % len(tile), (j+1) % len(tile)
    return (tile[j, i]*(1-a)+tile[j, k]*a)*(1-b)+(tile[m, i]*(1-a)+tile[m, k]*a)*b


def _samples(triangles, pixel):
    """Points spread over each triangle less than a pixel apart: (triangle index, its corners' shares). Pure."""
    corners = pixel[triangles]
    longest = np.max([np.linalg.norm(corners[:, k]-corners[:, k-1], axis=1) for k in range(3)], axis=0)
    steps = np.ceil(longest*1.1).astype(int)+1
    index, shares = [], []
    for n in np.unique(steps):
        a, b = np.meshgrid(np.arange(n+1), np.arange(n+1))
        a, b = a[a+b <= n]/n, b[a+b <= n]/n
        here = np.flatnonzero(steps == n)
        index.append(np.repeat(here, len(a)))
        shares.append(np.tile(np.column_stack((a, b, 1.-a-b)), (len(here), 1)))
    return np.concatenate(index), np.concatenate(shares).astype("f")


def _spread(total, weight):
    """total/weight where a pixel has weight; the others take the mean of what lies nearest (an image pyramid). Pure."""
    if len(weight) == 1 or (weight > 0).all():
        return total/np.maximum(weight, 1e-9)

    def halved(a):
        return a.reshape(len(a)//2, 2, -1, 2).sum(axis=(1, 3))
    coarse = _spread(halved(total), halved(weight))
    return np.where(weight > 0, total/np.maximum(weight, 1e-9), coarse.repeat(2, axis=0).repeat(2, axis=1))


def _faces(xf, zf, yf, faces, sources, deep, tones, ground, rng):
    """The colour map and the layer mask of all cliff faces: (colour DDS, mask PNG). Pure given rng.

    faces: meshes' layout; sources: the scan of each style number in it. deep: inside's field. tones: _tones' fields.
    ground: the terrain's own (colour, mask) pixels, which the faces wear at their border."""
    index, share = _samples(faces["triangles"], faces["pixel"])
    corners, shares = faces["triangles"][index].T, share.T

    def at(values):
        values = values.astype("f")
        return sum(values[c]*w for c, w in zip(corners, shares))

    def grid(field):
        return at(field.ravel()[faces["vertex"]])
    X, Z = np.meshgrid(xf, zf)
    x, z, y, depth = grid(X), grid(Z), grid(yf), grid(deep)
    # The first quarter of the way in keeps the ground's look, so pixels on the border do not mix in the cliff's.
    depth = np.clip((depth-.15)/.85, 0., 1.)
    level = y+grid(tones["fold"])
    beds = np.interp(level, tones["steps"], tones["beds"])
    style = faces["style"][faces["vertex"][faces["triangles"][index, 0]]]
    # Where a wall turns a corner its mapping switches from one plane to the other: painted from both, blended by how far
    # the face looks along each, joints and stripes run around it.
    gz, gx = np.gradient(_blur(yf, 2), zf, xf)
    along_x, along_z = np.abs(grid(gx))+1e-4, np.abs(grid(gz))+1e-4
    turned = along_z**3/(along_x**3+along_z**3)
    rough = np.zeros(len(index), "f")
    for k, source in enumerate(sources):
        here = style == k
        if here.any():
            seen = (1.-turned[here])*_structure_at(source, z[here], -y[here])+turned[here]*_structure_at(source, x[here], -y[here])
            rough[here] = CLIFFS[source][2]*seen
    # Water paints dark stripes a few metres wide down the face, in groups.
    stripes = (1.-turned)*_noise_at(z, y*.07, 5., rng)+turned*_noise_at(x, y*.07, 5., rng)
    wet = np.clip(stripes*1.6-.85, 0., 1.)*_smooth((_noise_at(x+z, y*.4, 60., rng)-.45)/.3)
    tone = (.78+.07*beds+.05*grid(tones["broad"])-.16*wet)*grid(tones["shade"])*(1.+rough)
    warm = .015*grid(tones["broad"])+.012*beds-.01*wet
    cliff = np.stack((tone*(1.+warm), tone, tone*(1.-1.2*warm)), axis=-1)
    own = []
    for image in ground:
        h, w = image.shape[:2]
        row, column = ((v-v0)/span*n-.5 for v, v0, span, n in ((z, zf[0], np.ptp(zf), h), (x, xf[0], np.ptp(xf), w)))
        own.append(image[np.clip(np.rint(row), 0, h-1).astype(int), np.clip(np.rint(column), 0, w-1).astype(int)]/255.)
    colour = own[0]*(1.-depth[:, None])+cliff*depth[:, None]
    meadow, rock, scree, forest = own[1].T
    mask = np.stack((depth, *((1.-depth)*w for w in (rock, scree, meadow+forest))), axis=-1)
    pixel = np.clip(np.stack([at(faces["pixel"][:, k]) for k in (0, 1)], axis=-1).astype(int), 0, FACE_SIZE-1)
    flat = pixel[:, 1]*FACE_SIZE+pixel[:, 0]
    weight = np.bincount(flat, minlength=FACE_SIZE**2).reshape(FACE_SIZE, FACE_SIZE).astype("f")

    def bake(values, small=1):
        total = np.bincount(flat, values, FACE_SIZE**2).reshape(FACE_SIZE, FACE_SIZE).astype("f")
        if small == 1:
            return _spread(total, weight)
        total, share = (a.reshape(FACE_SIZE//small, small, -1, small).sum(axis=(1, 3)) for a in (total, weight))
        return _spread(total, share)
    painted = np.stack([np.clip(bake(colour[:, k])*255., 0., 255.).astype("uint8") for k in range(3)], axis=-1)
    layers = np.stack([np.round(bake(mask[:, k], 2)*255.).astype("uint8") for k in range(4)], axis=-1)
    stream = io.BytesIO()
    Image.fromarray(layers, "RGBA").save(stream, "PNG")
    return textures.dds_mipmaps(Image.fromarray(painted), smallest=1), stream.getvalue()


def layers(x, z, y, clearance, seed, crest=None):
    """Weights of meadow, rock, scree and forest floor at each grid vertex, summing to 1: shape (4, z, x). Pure.

    Rock covers faces steeper than ROCK_FROM..ROCK_TO and the highest crests. Scree collects on the steep slopes below
    them. Spruce forest grows in patches on moderate slopes from 70 m beyond the road up to the tree line. Everything
    else is meadow. crest: furrows' field; debris fills the gullies and grass holds on the ribs."""
    rng = songorbit._random(seed, "alpine/ground")
    # The slope over a few metres: a single step in a meadow is no rock face.
    dz, dx = np.gradient(_blur(y, max(1, int(round(4./(x[1]-x[0]))))), z, x)
    angle = np.degrees(np.arctan(np.hypot(dx, dz)))
    crest = np.zeros_like(y) if crest is None else crest
    valley = np.median(y[clearance < 80.]) if (clearance < 80.).any() else y.min()
    above = y-valley
    jitter = _noise(x, z, 70., rng)-.5
    rock = np.maximum(_smooth((angle+8.*jitter-ROCK_FROM)/(ROCK_TO-ROCK_FROM)),
                      .8*_smooth((above-420.-60.*jitter)/120.))
    # Every cliff, however small, stands in rock that reaches some metres beyond it: no bare face cut into a lawn.
    gz, gx = np.gradient(y, z, x)
    cliff = (np.hypot(gx, gz) > np.tan(np.radians(CLIFF_ANGLE-4.))).astype("f")
    rock = np.maximum(rock, _smooth(2.2*_blur(cliff, max(1, int(round(3./(x[1]-x[0])))))))
    # Scree fans under the cliffs: steep but not yet bare, broken up into tongues.
    fans = _smooth((_noise(x, z, 120., rng)-.35)/.3)
    scree = (1.-rock)*_smooth((angle-26.-9.*crest)/8.)*fans
    scree = np.maximum(scree, (1.-rock)*.7*_smooth((above-260.-60.*crest)/80.))
    # Forest patches between 70 m from the road and a tree line about 280 m above it.
    patches = _smooth((_noise(x, z, 330., rng)+.35*_noise(x, z, 110., rng)-.645)/.06)
    belt = _smooth((clearance-70.)/40.)*_smooth((280.-above)/60.)*_smooth((36.-angle)/6.)
    forest = (1.-rock-scree)*patches*belt
    meadow = 1.-rock-scree-forest
    return np.stack((meadow, rock, scree, forest)).clip(0., 1.)


def _mask(weights, rng):
    """Bake the four weights into the RGBA mask's pixels, with ragged borders at metre scale. Pure given rng."""
    size = (MASK_SIZE, MASK_SIZE)
    fields = np.stack([songlandscape.resize(w, size) for w in weights]).clip(1e-4, 1.)
    # Tufts and stones break every border. Two scales of noise per layer, multiplied in before normalising.
    for k in range(4):
        coarse = songlandscape.resize(rng.standard_normal((160, 160)).astype("f"), size)
        fine = songlandscape.resize(rng.standard_normal((640, 640)).astype("f"), size)
        fields[k] *= np.exp(.5*coarse+.3*fine)
    fields /= fields.sum(axis=0)
    return np.round(fields.transpose(1, 2, 0)*255.).astype("uint8")


def _occlusion(y, pitch):
    """How far each vertex lies below its surroundings at three ranges, -1 (on a crest) to 1 (in a hollow). Pure."""
    total = np.zeros_like(y)
    for reach, depth, weight in ((8., 2.5, .3), (28., 8., .35), (90., 24., .35)):
        total += weight*np.clip((_blur(y, max(1, int(round(reach/2./pitch))))-y)/depth, -1., 1.)
    return total


def _tones(x, z, y, weights, rng, crest):
    """What colours the mountains, per grid vertex: a dict of colour (RGB), shade (light ambient occlusion), broad (soft
    patches), fold (metres to add to the height) and the beds' random profile (steps, beds). Pure given rng.

    Beds and water stains lie on rock; debris chutes on scree; dry ribs, lush gullies and broad soft patches on the meadow;
    dark shade under the forest. crest: furrows' field."""
    shape, pitch = y.shape, max(x[1]-x[0], z[1]-z[0])
    X, Z = np.meshgrid(x, z)
    meadow, rock, scree, forest = weights

    def noise(metres):
        return 2.*_noise_at(X, Z, metres, rng)-1.
    hollow = _occlusion(y, pitch)
    shade = 1.-.26*np.clip(hollow, 0., 1.)+.06*np.clip(-hollow, 0., 1.)
    gz, gx = np.gradient(_blur(y, max(1, int(round(10./pitch)))), z, x)
    steep = np.maximum(np.hypot(gx, gz), 1e-6)
    streaks = _waves(X/18., Z/18., -gz/steep, gx/steep, rng)[0]*_smooth(steep/.5)*_noise_at(X, Z, 45., rng)
    # Beds: one random profile over the height, warped like folded strata.
    fold = 16.*noise(420.)+4.*noise(90.)
    level = y+fold
    steps = np.arange(level.min()-20., level.max()+20., 1.)
    profile = np.zeros_like(steps)
    for thick, weight in ((4., .5), (12., .7), (34., .6)):
        knots = np.arange(steps[0], steps[-1]+thick, thick)
        profile += weight*np.interp(steps, knots, rng.uniform(-1., 1., len(knots)))
    beds = np.interp(level, steps, profile)
    broad, mid = noise(240.), noise(70.)
    dry = np.clip(.45*broad+.25*mid+.5*crest, -1., 1.)
    ones = np.ones(shape)

    def colour(tone, warm=0.):
        return np.stack((tone*(1.+warm), tone*ones, tone*(1.-1.2*warm)))
    stone = colour(.78+.08*beds+.05*broad-.07*np.clip(streaks, 0., 1.), .012*noise(160.)+.01*beds)
    debris = colour(.80+.07*streaks-.07*crest+.04*mid, .02+.01*broad)
    grass = colour(.84+.10*dry+.04*mid, .10*dry+.02*noise(35.))
    needles = colour(.80+.08*mid)
    mixed = meadow*grass+rock*stone+scree*debris+forest*needles
    return {"colour": mixed*shade, "shade": shade, "broad": broad, "fold": fold, "steps": steps, "beds": profile}


def _macro(x, z, colour, weights):
    """The mountains' own colour, baked over the whole terrain and multiplied with the detail photos: RGB pixels. Pure.

    colour: _tones' vertex colours. Each layer's structure (STRUCTURES) fills in what is finer than the terrain grid."""
    size = tuple(MACRO_SIZE*(2 if np.ptp(axis) > MACRO_LONG else 1) for axis in (z, x))
    u, v = np.linspace(0., np.ptp(x), size[1])[None, :], np.linspace(0., np.ptp(z), size[0])[:, None]
    structure = np.ones(size, "f")
    for weight, (source, contrast) in zip(weights, STRUCTURES.values()):
        structure += contrast*songlandscape.resize(weight, size).clip(0., 1.)*_structure_at(source, u, v)
    return np.stack([np.clip(songlandscape.resize(channel, size)*structure*255., 0., 255.).astype("uint8")
                     for channel in colour], axis=-1)


def mipped(data, strength=1., bc7=False, calm=CALM):
    """A photo map (image bytes) as BC1 DDS (BC7 with bc7: BC1's ends turn plain grey asphalt blue and orange) whose smaller levels grow calm: each keeps calm of the contrast that averaging
    leaves, so no grain flickers in the distance. strength: the contrast of the first level. Pure."""
    image = Image.open(io.BytesIO(data)).convert("RGB")
    # Sides that halve down to one pixel: a three-lane road is 1536 wide.
    sides = tuple(1 << (n-1).bit_length() for n in image.size)
    values = np.asarray(image if sides == image.size else image.resize(sides, Image.Resampling.BICUBIC), "f")
    mean, (height, width), levels = values.mean(axis=(0, 1)), values.shape[:2], []
    while True:
        level = Image.fromarray(np.clip(mean+strength*calm**len(levels)*(values-mean)+.5, 0., 255.).astype("uint8"))
        if bc7:
            levels.append(textures._bc7_level(np.asarray(level.convert("RGBA")), textures._bc7_params()))
        else:
            stream = io.BytesIO()
            level.save(stream, "DDS", pixel_format="DXT1")
            levels.append(stream.getvalue()[128:])
        if values.shape[:2] == (1, 1):
            if bc7:
                return textures._bc7_header(width, height, len(levels))+b"".join(levels)
            return textures._dds_file(levels, width, height, "DXT1")
        values = textures._halved(values)


def _material(name, texture):
    """A daylight KN5 material with LIGHT values and no glow. Pure."""
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in LIGHT.items()]
    return kn5.Material(name, "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, texture)])


@lru_cache(maxsize=16)
def photo(source, name, size="2K"):
    """The colour and DirectX normal map of source as files, under the KN5 names of their finished DDS (mipped): ((name,
    bytes), ...)."""
    folder = Path(ROOT, "assets/textures", source)
    result = []
    for suffix, label in (("Color", ".dds"), ("NormalDX", "_nm.dds")):
        file = folder/f"{source}_{size}-JPG_{suffix}.jpg"
        if not file.is_file():
            raise FileNotFoundError(f"{file} is missing: run tools/get_textures.py")
        result.append((name+label, file.read_bytes()))
    return tuple(result)


def raised_verge(xf, zf, yf, pit, left, right):
    """The ground yf with the meadow beside the road lifted to the height the car drives on there. Pure.

    The grass strip between the shoulder and the fence (songmars._runoff; left, right: songscenery.field_edges) carries on
    from the road's cross slope and ends at the fence, while songmars.terrain keeps half a metre under the lowest corner
    of every cell. The fence stands on the terrain: a metre lower, it was out of sight behind the end of that strip. The
    lifted ground stays LAWN metres under that plane, deeper below the paving, and falls back to yf behind the fence. A
    triangle whose corners all lie under a plane stays under it, so no grass comes through the asphalt. Where
    two legs of the road pass each other, the lower one limits the ground."""
    deck, distance = pit.deck, pit.deck.distance
    pitch = max(xf[1]-xf[0], zf[1]-zf[0])
    rise = np.gradient(deck.centre, axis=0)
    level = np.hypot(rise[:, 0], rise[:, 2])
    forward, grade = rise[:, [0, 2]]/level[:, None], rise[:, 1]/level
    flat = np.hypot(deck.right[:, 0], deck.right[:, 2])
    across, bank = deck.right[:, [0, 2]]/flat[:, None], deck.right[:, 1]/flat
    rims = np.stack([np.linalg.norm((r-deck.centre)[:, [0, 2]], axis=1) for r in (left, right)])
    paved = np.stack((deck.rim, deck.rim+pit.width(distance)))
    span = 1.6*np.maximum(np.r_[np.diff(distance), 0.], np.r_[0., np.diff(distance)])
    reach = int(np.ceil((rims.max()+1.+VERGE_FALL)/min(xf[1]-xf[0], zf[1]-zf[0])))+1
    dz, dx = np.mgrid[-reach:reach+1, -reach:reach+1].reshape(2, -1)
    best = np.full(yf.size, np.inf)
    lift, limit = yf.ravel().copy(), np.full(yf.size, np.inf)
    for start in range(0, len(distance), 256):
        rows = slice(start, start+256)
        cx, cy, cz = (c[:, None] for c in deck.centre[rows].T)
        ix, iz = np.searchsorted(xf, cx)+dx, np.searchsorted(zf, cz)+dz
        ok = (ix >= 0) & (ix < len(xf)) & (iz >= 0) & (iz < len(zf))
        ix, iz = ix.clip(0, len(xf)-1), iz.clip(0, len(zf)-1)
        ox, oz = xf[ix]-cx, zf[iz]-cz
        s = ox*forward[rows, :1]+oz*forward[rows, 1:]
        t = ox*across[rows, :1]+oz*across[rows, 1:]
        side = (t > 0).astype(int)
        row = np.arange(len(distance))[rows][:, None]
        beyond = np.abs(t)-rims[side, row]
        inside = paved[side, row]-np.abs(t)
        ok &= (np.abs(s) <= np.maximum(span[row], pitch*.75)) & (beyond < 1.+VERGE_FALL)
        plane = cy+s*grade[row]+t*bank[row]-np.clip(LAWN+.17*inside, LAWN, .5)
        index = (iz*len(xf)+ix)[ok]
        score = (10.*np.maximum(beyond, 0.)+np.abs(s))[ok]
        blend = 1.-_smooth((beyond[ok]-1.)/VERGE_FALL)
        target = yf.ravel()[index]+blend*np.maximum(plane[ok]-yf.ravel()[index], 0.)
        order = np.lexsort((score, index))
        first = order[np.unique(index[order], return_index=True)[1]]
        closer = first[score[first] < best[index[first]]]
        best[index[closer]], lift[index[closer]] = score[closer], target[closer]
        near = inside[ok] > -1.5*pitch
        np.minimum.at(limit, index[near], plane[ok][near])
    return np.minimum(lift, limit).reshape(yf.shape)


def landscape(x, z, y, clearance, seed, material, plan=None, verge=None):
    """The finished ground: the coarse grid refined with cliffs, its mask and colour map, and its meshes.

    x, z, y, clearance: songmars.terrain's grid, which relief already shaped. material: the KN5 index of the ground
    material; the cliff material follows it. verge: (pit, left, right) of the road to lift the meadow to (raised_verge). plan: a dict that receives the tree placements ("trees") for write.
    Returns paint (ground, cliff), images and the terrain's mesh nodes as props."""
    rng = songorbit._random(seed, "alpine/bake")
    trace = {}
    xf, zf, yf, cf = refine(x, z, y, clearance, seed, trace)
    if verge is not None:
        yf = raised_verge(xf, zf, yf, *verge)
    weights = layers(xf, zf, yf, cf, seed, trace["crest"])
    if plan is not None:
        from track import songalpinevillage
        yf, settled, plan["air"] = songalpinevillage.settle(xf, zf, yf, cf, weights, seed, verge and verge[0])
        homes = settled+songalpinefarm.homes(xf, zf, yf, cf, weights[0], seed, settled)
        homes = homes+songalpinefarm.life(xf, zf, yf, cf, weights, homes, seed)
        plan["homes"], plan["ground"] = homes, (xf, zf, yf)
        plan["trees"] = songalpinevillage.cut(songalpinefarm.clear(trees(xf, zf, yf, cf, weights, seed), homes), plan["air"])
    tones = _tones(xf, zf, yf, weights, rng, trace["crest"])
    macro, mask = _macro(xf, zf, tones["colour"], weights), _mask(weights, rng)
    sources = list(dict.fromkeys(STYLES.values()))
    rock = np.array(list(STYLES.values()))[styles(xf, zf, seed).argmax(axis=0)]
    nodes, faces = meshes(xf, zf, yf, material, {source: material+1+k for k, source in enumerate(sources)}, rock, cf, seed)
    t, _, steep, _ = steep_faces(xf, zf, yf)
    face_macro, face_mask = _faces(xf, zf, yf, faces, sources, inside(yf.shape, t, steep), tones, (macro, mask), rng)
    stream = io.BytesIO()
    Image.fromarray(mask, "RGBA").save(stream, "PNG")
    images = [(MACRO, textures.dds_mipmaps(Image.fromarray(macro), smallest=1)), (MASK, stream.getvalue()),
              (FACE_MACRO, face_macro), (FACE_MASK, face_mask)]
    paint = [_material("alpine", MACRO)]
    for source in sources:
        cliff, cliff_images = cliff_material(source, faces["scale"])
        paint.append(cliff)
        images += cliff_images
    return paint, images, nodes


@lru_cache(maxsize=32)
def _graded(data, mean, hue, grain=1., broad=1.):
    """A tiling photo brought to the mean colour (None: its own): JPEG bytes. Pure.

    hue: share of its own colour differences kept. grain, broad: contrast of its details and of everything larger than
    about an eighth of the tile, whose repeat would show from afar."""
    values = np.asarray(Image.open(io.BytesIO(data)).convert("RGB"), "f")
    own = values.mean(axis=(0, 1))
    grey = values.mean(axis=2, keepdims=True)
    ratio = (grey+hue*(values-own-(grey-grey.mean())))/grey.mean() if mean is not None else values/own
    low = np.stack([_wrapped_blur(ratio[..., k], max(values.shape[:2])/16.) for k in range(3)], axis=-1)
    centre = ratio.mean(axis=(0, 1))
    ratio = centre+broad*(low-centre)+grain*(ratio-low)
    stream = io.BytesIO()
    target = own if mean is None else np.array(mean, "f")
    Image.fromarray(np.clip(ratio*target, 0., 255.).astype("uint8")).save(stream, "JPEG", quality=92)
    return stream.getvalue()


def _wrapped_blur(field, sigma):
    """Gaussian blur by sigma pixels, or by a (down, across) pair, of an image that wraps. Pure."""
    down, over = np.broadcast_to(sigma, 2)
    v, u = np.fft.fftfreq(field.shape[0])[:, None]*down, np.fft.rfftfreq(field.shape[1])[None, :]*over
    return np.fft.irfft2(np.fft.rfft2(field)*np.exp(-2.*np.pi**2*(u*u+v*v)), field.shape).astype("f")


def finish(base, dx, dz):
    """The terrain as multilayer photo ground, with its images: (material, images). The verge wears it as well.

    base: the landscape's ground material. dx, dz: the terrain's extent in metres (its UV spans 0..1)."""
    images = list(groundmaterial.textures())
    channels = {}
    for channel, (source, name, metres) in LAYERS.items():
        (colour, colour_data), (normal, normal_data) = photo(source, name)
        if channel in GRADE:
            colour_data = _graded(colour_data, *GRADE[channel])
        images += [(colour, mipped(colour_data)), (normal, mipped(normal_data))]
        channels[channel] = (colour, normal, (dx/metres, dz/metres), True)
    return groundmaterial.classic(replace(base, name="alpine_terrain"), MACRO, MASK, channels), images


def _photo_tile(source, suffix, side):
    """A photo map of source as an array of side pixels square, or of a (rows, columns) pair. Pure."""
    file = Path(ROOT, "assets/textures", source, f"{source}_2K-JPG_{suffix}.jpg")
    if not file.is_file():
        raise FileNotFoundError(f"{file} is missing: run tools/get_textures.py")
    with Image.open(file) as image:
        return np.asarray(image.convert("RGB").resize(tuple(int(n) for n in np.broadcast_to(side, 2)[::-1]), Image.Resampling.LANCZOS), dtype="f")


@lru_cache(maxsize=8)
def _asphalt(shape, per_metre):
    """Colour and normal map of plain asphalt over shape (rows, columns), which wraps at its edges: float arrays. Pure.
    per_metre: pixels per metre, or a pair of them (along the rows, across the columns).

    Patches about a metre wide from random places of the scan overlap in both directions. Dividing by the root of the
    summed squared weights keeps the grain as strong where they overlap as inside one."""
    source, metres = ROAD
    per_metre = tuple(np.broadcast_to(per_metre, 2).tolist())
    side = tuple(int(round(n*metres)) for n in per_metre)
    sigma = tuple(ASPHALT_GRAIN*n for n in per_metre)
    colour, normal = (_photo_tile(source, suffix, side) for suffix in ("Color", "NormalDX"))
    grey = colour.mean(axis=2)
    grain = (grey-_wrapped_blur(grey, sigma))/grey.mean()
    bumps = np.stack([normal[..., k]-_wrapped_blur(normal[..., k], sigma) for k in (0, 1)], axis=-1)/127.5
    detail = np.concatenate((grain[..., None], bumps), axis=2)
    rng = np.random.default_rng(1907)
    cells = [max(1, int(round(n/scale/2.))) for n, scale in zip(shape, per_metre)]
    position = [np.arange(n)*c/n for n, c in zip(shape, cells)]
    rows, columns = (np.arange(n) for n in shape)
    total, power = np.zeros((*shape, 3), "f"), np.zeros(shape, "f")
    for a in (0., .5):
        for b in (0., .5):
            v, u = position[0]+a, position[1]+b
            i, j = v.astype(int) % cells[0], u.astype(int) % cells[1]
            shift = [rng.integers(0, n, cells) for n in side]
            weight = np.outer(np.sin(np.pi*(v % 1.))**2, np.sin(np.pi*(u % 1.))**2).astype("f")
            at = np.ix_(i, j)
            total += weight[..., None]*detail[(rows[:, None]+shift[0][at]) % side[0], (columns[None, :]+shift[1][at]) % side[1]]
            power += weight*weight
    total /= np.sqrt(power)[..., None]
    surface = np.clip(1.+.65*total[..., :1], .3, 2.)*np.array(ASPHALT_GREY, "f")
    tilt = .5*total[..., 1:]
    up = np.sqrt(np.clip(1.-(tilt**2).sum(axis=2, keepdims=True), .05, 1.))
    return surface, (np.concatenate((tilt, up), axis=2)+1.)*127.5


def _dashes(rows, per_metre, dash):
    """Whether each atlas row lies on paint of a dashed line, dash = (paint, period) in metres. Pure."""
    metres = (np.arange(rows)+.5)/per_metre
    return (metres % dash[1]) < dash[0]


@lru_cache(maxsize=8)
def road(panels, lane=4., length=16.):
    """The Alpine deck atlas: asphalt with white lines, as PNG colour and DirectX normal map bytes. Pure.

    Painted at power-of-two sides: stretched to them afterwards every few columns came out blurred, and JPEG's blocks
    left a grid in the normal map. Same layout as songtrack._neon_panels: panels lanes of lane metres side by side, repeating every length metres.
    The direction seam (panels // 2) carries the long dashed centre line, the other inner seams shorter lane lines.
    The road's edge lines are separate strips (songscenery), since a lane seam becomes the edge where the road narrows."""
    scale = min(128, 4096//int(panels*lane))
    shape = tuple(1 << (int(metres*scale)-1).bit_length() for metres in (length, panels*lane))
    along, per_metre = shape[0]/length, shape[1]/(panels*lane)
    colour, normal = _asphalt(shape, (along, per_metre))
    across = (np.arange(shape[1])+.5)/per_metre
    # The tyres' tracks run the whole length, so they never betray the atlas.
    tracks = sum(np.exp(-.5*((across % lane-lane/2-side*TRACK)/.3)**2) for side in (-1, 1))
    colour = colour*(1.-POLISH*tracks)[None, :, None]
    paint = np.zeros(shape, "f")
    for seam in np.arange(1, panels)*lane:
        dash = CENTRE_DASH if seam == panels//2*lane else LANE_DASH
        line = np.clip((LINE_WIDTH/2-abs(across-seam))*per_metre+.5, 0., 1.)
        paint = np.maximum(paint, line[None, :]*_dashes(shape[0], along, dash)[:, None])
    # Worn paint: the asphalt's own grain shows through, more where tyres cross.
    grain = colour.mean(axis=2)/255.
    cover = paint*np.clip(.72+.5*grain, 0., 1.)
    colour = colour*(1.-cover[..., None])+np.array(PAINT, "f")*cover[..., None]
    normal = normal*(1.-paint[..., None])+np.array([128., 128., 255.], "f")*paint[..., None]
    result = []
    for values in (colour, normal):
        stream = io.BytesIO()
        Image.fromarray(np.clip(values, 0., 255.).astype("uint8")).save(stream, "PNG", compress_level=1)
        result.append(stream.getvalue())
    return tuple(result)


def lay_flat(nodes):
    """Let the road and the pit lane among the KN5 nodes cast no shadow.

    They lie on the ground, so there is nothing for them to shade but themselves: in daylight AC's shadow maps drew that as
    curved stripes over the whole asphalt."""
    for node in nodes:
        if node.name.startswith(("1ROAD_deck_music", "1PIT_music_lane")):
            node.cast_shadows = 0


def edge_inset(uv, strips, panels, lane=4.):
    """The deck's texture coordinates with each row's two outer ones moved inward past half a painted line. Pure.

    The road's edge often runs along a lane seam. Half of that seam's dashes would lie beside the raised edge line and
    show next to it as a second line. uv: rows of strips points across the road; panels, lane: the atlas (road)."""
    result = np.array(uv, float).reshape(-1, strips, 2)
    inset = 1.2*LINE_WIDTH/2/(panels*lane)
    result[:, 0, 0] += inset
    result[:, -1, 0] -= inset
    return result.reshape(-1, 2)


def road_material(panels):
    """The Alpine deck's KN5 material "song_road" with its atlas: (material, [(name, bytes), ...]). Pure."""
    colour, normal = road(panels)
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in ASPHALT.items()]
    material = kn5.Material("song_road", "ksPerPixelNM", 0, 0, 0, props,
                            [("txDiffuse", 0, "song_road.dds"), ("txNormal", 1, "song_road_nm.dds")])
    return material, [("song_road.dds", mipped(colour, bc7=True)), ("song_road_nm.dds", mipped(normal, bc7=True, calm=ROAD_CALM))]


def paint_material():
    """White road paint for the edge lines: (material, (name, bytes)). Pure."""
    stream = io.BytesIO()
    Image.new("RGB", (4, 4), PAINT).save(stream, "PNG")
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in
             {"ksAmbient": .45, "ksDiffuse": .31, "ksSpecular": .10, "ksSpecularEXP": 30.}.items()]
    return kn5.Material("alpine_line", "ksPerPixel", 0, 0, 0, props, [("txDiffuse", 0, "alpine_line.png")]), \
        ("alpine_line.png", stream.getvalue())


def shoulder_material():
    """The paved shoulder: the deck's asphalt without lines, its texture 1.8 m across and 3.6 m long like the
    shoulder's UVs (songscenery._shoulders): (material, (name, bytes)). Pure."""
    per_metre = 128
    colour, _ = _asphalt((int(3.6*per_metre), int(1.8*per_metre)), per_metre)
    stream = io.BytesIO()
    Image.fromarray(np.clip(colour, 0., 255.).astype("uint8")).save(stream, "PNG")
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in ASPHALT.items()]
    return kn5.Material("alpine_shoulder", "ksPerPixel", 0, 0, 0, props,
                        [("txDiffuse", 0, "alpine_shoulder.dds")]), ("alpine_shoulder.dds", mipped(stream.getvalue(), bc7=True))


# The neon deck's self-lit materials and what they are made of on the pass: the pit's own paving (songalpinepaving) or a
# plain colour. White paint as on any mountain circuit, the access rails of weathered wood.
DAYLIGHT = {"music_pit_asphalt": None, "music_pit_paint": PAINT, "music_grid_magenta": PAINT, "music_grid_cyan": PAINT,
            "music_rail_graphite": (84, 78, 70), "music_rail_ceramic": (142, 128, 110)}


def daylight(materials):
    """materials with every neon one in DAYLIGHT replaced by a matt one of the same name, and the images they need:
    (materials, {name: bytes}). Pure."""
    from track import songalpinepaving
    result, images = [], {}
    for material in materials:
        if material.name not in DAYLIGHT:
            result.append(material)
            continue
        if DAYLIGHT[material.name] is None:
            paved, pictures = songalpinepaving.material(material.name)
            result.append(paved)
            images.update(pictures)
            continue
        name, stream = f"alpine_{material.name}.png", io.BytesIO()
        Image.new("RGB", (4, 4), DAYLIGHT[material.name]).save(stream, "PNG")
        result.append(replace(paint_material()[0], name=material.name, maps=[("txDiffuse", 0, name)]))
        images[name] = stream.getvalue()
    return result, images


def trees(x, z, y, clearance, weights, seed):
    """TreeFX placements: tall firs in the forest layer with young ones along its edge, old broad trees and single young
    firs on the meadows and alpenrose shrubs near the tree line. Each a treefx.placement dict, the foot just under the local ground. Pure.

    x, z, y, clearance: the terrain grid (songmars.terrain). weights: its layers (layers)."""
    rng = songorbit._random(seed, "alpine/trees")
    meadow, rock, scree, forest = weights
    # Candidate feet on a jittered FOREST_PITCH lattice over the whole grid.
    u = np.arange(x[0], x[-1], FOREST_PITCH)
    v = np.arange(z[0], z[-1], FOREST_PITCH)
    px = (u[None, :]+rng.uniform(0., FOREST_PITCH, (len(v), len(u)))).ravel()
    pz = (v[:, None]+rng.uniform(0., FOREST_PITCH, (len(v), len(u)))).ravel()
    keep = (px > x[0]) & (px < x[-1]) & (pz > z[0]) & (pz < z[-1])
    px, pz = px[keep], pz[keep]
    i, j = np.searchsorted(x, px), np.searchsorted(z, pz)
    a, b = (px-x[i-1])/(x[i]-x[i-1]), (pz-z[j-1])/(z[j]-z[j-1])

    def sample(grid):
        return ((grid[j-1, i-1]*(1-a)+grid[j-1, i]*a)*(1-b)+(grid[j, i-1]*(1-a)+grid[j, i]*a)*b)

    corners = [y[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)]
    ground = np.minimum.reduce(corners)
    # No tree clings to a step steeper than about 45 degrees.
    firm = np.maximum.reduce(corners)-ground < 1.3*max(x[1]-x[0], z[1]-z[0])
    foot = np.maximum(sample(y)-.3, ground)
    clear = np.minimum.reduce([clearance[j+dz, i+dx] for dz in (-1, 0) for dx in (-1, 0)]) > TREE_CLEAR
    clear &= firm
    roll = rng.random(len(px))
    dense, open_, bare = sample(forest), sample(meadow), sample(rock)+sample(scree)
    valley = np.median(y[clearance < 80.]) if (clearance < 80.).any() else y.min()
    above = foot-valley
    stands = clear & (bare < .4) & (roll < dense**1.5)
    # One meadow candidate in 60 carries a lone young fir: pasture trees, more towards the tree line.
    lone = clear & ~stands & (bare < .3) & (roll < open_*(.012+.03*np.clip(above/250., 0., 1.)))
    # Alpenrose on open ground just below and above the tree line.
    shrub = clear & ~stands & ~lone & (bare < .5) & (rng.random(len(px)) < .05*np.clip((above-170.)/120., 0., 1.))
    # The old broad trees first choose their places, each the next best at random, on ground that is flat enough to graze.
    flat = np.maximum.reduce(corners)-ground < .35*max(x[1]-x[0], z[1]-z[0])
    maples = []
    for k in rng.permutation(np.flatnonzero(clear & flat & (open_ > .9) & (sample(clearance) < MAPLE_FAR))):
        if all(np.hypot(px[k]-px[m], pz[k]-pz[m]) > MAPLE_PITCH for m in maples):
            maples.append(k)
    free = np.ones(len(px), bool)
    for m in maples:
        free &= np.hypot(px-px[m], pz-pz[m]) > MAPLE_ROOM
    choice = rng.random(len(px))
    own = {name: np.divide(*treefx.size(name)[::-1]) for name in treefx.ALPINE_TREES}
    result = []
    for m in maples:
        name, low, high = ("alpine_ash", 10., 14.) if rng.random() < .35 else ("alpine_maple", 13., 19.)
        result.append(treefx.placement(name, (px[m], foot[m], pz[m]), rng.uniform(0., 360.), rng.uniform(low, high),
                                       own[name]*rng.uniform(.94, 1.08)))
    for k in np.flatnonzero((stands | lone | shrub) & free):
        if shrub[k]:
            name, height, ratio = "alpenrose_shrub", rng.uniform(.6, 1.1), 1.6
        else:
            # Light reaches the ground at the forest's edge: there young firs close the gap under the tall crowns.
            young = lone[k] or choice[k] < (.75 if dense[k] < .8 else .22)
            name, low, high = ((("alpine_spruce", 8., 16.) if rng.random() < .55 else ("alpine_spruceb", 6., 13.)) if young else
                               ("alpine_fir", 21., 33.) if rng.random() < .68 else ("alpine_firb", 16., 26.))
            height, ratio = rng.uniform(low, high), own[name]*rng.uniform(.9, 1.12)
        # Trees thin out and shrink near the tree line.
        height *= np.clip(1.15-above[k]/600., .55, 1.)
        result.append(treefx.placement(name, (px[k], foot[k], pz[k]), rng.uniform(0., 360.), height, ratio))
    return result


def _batched(placements):
    """placements dealt out in turn to numbered copies of their model (<model>_g<k>), at most TREE_BATCH to each. Pure.

    CSP uploads TreeFX instances 1,000 at a time but draws the total count on every upload (app/seasons.py). Each
    copy wears one of TINTS, so neighbours differ in their green."""
    totals, counts, result = {}, {}, []
    for t in placements:
        totals[t["model"]] = totals.get(t["model"], 0)+1
    for t in placements:
        name = t["model"]
        files = max(-(-totals[name]//TREE_BATCH), len(TINTS) if name in treefx.ALPINE_TREES else 1)
        k = counts.get(name, 0)
        counts[name] = k+1
        result.append(dict(t, model=name if k % files == 0 else f"{name}_g{k % files}"))
    return result


def _tinted(raw, name, k):
    """The tree file raw of model name with its atlas in the colour TINTS[k] under its own texture names. Pure.

    CSP caches textures by filename, so the names change with the colour; they keep their length, which the mesh files
    store beside them."""
    if not k:
        return raw
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw)) as source, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename.endswith("_d.png"):
                atlas = np.asarray(Image.open(io.BytesIO(data)).convert("RGBA"), "f").copy()
                atlas[..., :3] *= TINTS[k]
                stream = io.BytesIO()
                Image.fromarray(atlas.clip(0., 255.).astype("uint8"), "RGBA").save(stream, "PNG")
                data = stream.getvalue()
            elif not info.filename.endswith(".png"):
                data = re.sub(rb"(m2l_%b_f\d+_)summer" % name.encode(), rb"\g<1>tint_%d" % k, data)
            filename = re.sub(r"(_f\d+_)summer", rf"\g<1>tint_{k}", info.filename)
            target.writestr(zipfile.ZipInfo(filename, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()


def write(ext, plan):
    """Write the sky panorama for map2lap_alpinesky.lua into the extension folder ext and the trees of plan
    (landscape) into ext/trees for TreeFX. Returns a line for the build log."""
    for source, name in (("alpine_sky.jpg", SKY), ("alpine_sky_mask.png", "map2lap_alpine_range.png")):
        Path(ext, name).write_bytes(Path(ROOT, "assets/music", source).read_bytes())
    placements = plan.get("trees", [])
    folder = Path(ext, "trees")
    folder.mkdir(parents=True, exist_ok=True)
    batched = _batched(placements)
    for model in treefx.write_models(str(folder), [t["model"] for t in placements]):
        name, raw = model[:-4], treefx.without_spots((folder/model).read_bytes())
        (folder/model).write_bytes(raw)
        tints = {}
        for copy in {t["model"] for t in batched if t["model"].startswith(name+"_g")}:
            k = int(copy.rsplit("_g", 1)[1]) % len(TINTS) if name in treefx.ALPINE_TREES else 0
            if k not in tints:
                tints[k] = _tinted(raw, name, k)
            (folder/(copy+".bin")).write_bytes(tints[k])
    treefx.write_text(str(folder), {"trees": {str(k): t for k, t in enumerate(batched)}})
    kinds = {}
    for t in placements:
        kinds[t["model"]] = kinds.get(t["model"], 0)+1
    return "Alpine: " + ", ".join(f"{n} {name}" for name, n in sorted(kinds.items()))
