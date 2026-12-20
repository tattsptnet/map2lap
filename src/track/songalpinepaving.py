"""The Alpine pit lane's paving: one picture from the pit wall to the back walls of the boxes, four boxes long.

From the wall outwards: the asphalt of the fast lane with its wheel tracks, repairs and the tyre marks of every car that
turned into its box; a granite gutter between the two painted working lines; an apron of cobbles laid in arcs, as in any
old Alpine town; a kerb of granite and the oil-stained concrete of the boxes. floor paints it, lay puts it on the pit
lane's mesh, whose shape AC drives on and which stays as it is."""
from functools import lru_cache
import io

import numpy as np
from PIL import Image

from track import kn5, songalpine, songpit, songscenery

# The picture covers the pit's full width (songpit.PitLane.width) and four boxes, after which it repeats.
WIDTH, LENGTH = 23.5, 4*songpit.BAY
SIZE = (4096, 2048)                     # rows along the lane, columns across: 107 and 87 pixels a metre
NAMES = ("alpine_pit_floor.dds", "alpine_pit_floor_nm.dds")
# Metres right of the race edge where each paving ends; the gutter lies just inside the painted lines.
GUTTER = (songpit.WORKING_LINES[0]+songpit.LINE_WIDTH/2, songpit.WORKING_LINES[1]-songpit.LINE_WIDTH/2)
KERB = (14.15, 14.4)
# The middle of the fast lane, between the pit wall and the first line, and where the cars stop (songpit.PitLane.bays).
DRIVEN, STALL = 5.8, 12.
# The lane is older and paler than the road. Cobbles: their photo is four metres wide.
LANE_GREY, COBBLES, CONCRETE = (70., 69.5, 67.5), ("PavingStones151", 4.), ("Concrete034", 4.8)
CONCRETE_GREY = (106., 100., 89.)
LIGHT = {"ksAmbient": .41, "ksDiffuse": .28, "ksSpecular": .06, "ksSpecularEXP": 14.}


def _tiled(source, suffix, metres, wide=1.):
    """A photo map of source over the whole picture, its tile metres long and wide times as broad. Pure."""
    rows, columns = int(round(SIZE[0]/LENGTH*metres)), int(round(SIZE[1]/WIDTH*metres*wide))
    # A whole number of tiles along the lane, so that the picture wraps.
    rows = SIZE[0]//max(1, round(SIZE[0]/rows))
    tile = np.asarray(Image.fromarray(songalpine._photo_tile(source, suffix, 2048).astype("uint8"))
                      .resize((columns, rows), Image.Resampling.LANCZOS), "f")
    return tile[np.arange(SIZE[0]) % rows][:, np.arange(SIZE[1]) % columns]


def _clouds(rng, metres):
    """Soft noise of about metres size with deviation 1, which wraps. Pure."""
    v, u = np.fft.fftfreq(SIZE[0])[:, None]*SIZE[0]/LENGTH, np.fft.rfftfreq(SIZE[1])[None, :]*SIZE[1]/WIDTH
    field = np.fft.irfft2(np.fft.rfft2(rng.standard_normal(SIZE))*np.exp(-(metres*np.hypot(u, v))**2), SIZE)
    return (field/field.std()).astype("f")


def _near(along, at):
    """Signed metres from at to each along, the short way round the picture. Pure."""
    return (along-at+LENGTH/2) % LENGTH-LENGTH/2


def _line(distance, half, soft=.012):
    """1 within half a line's width of distance 0, soft at its edges. Pure."""
    return np.clip((half+soft-abs(distance))/(2*soft), 0., 1.)


@lru_cache(maxsize=1)
def floor():
    """The paving as JPEG colour and DirectX normal map bytes. Rows run against the lane's direction. Pure."""
    rng = np.random.default_rng(1935)
    along = (LENGTH*(1.-(np.arange(SIZE[0])+.5)/SIZE[0])).astype("f")[:, None]
    out = (WIDTH*(np.arange(SIZE[1])+.5)/SIZE[1]).astype("f")[None, :]
    large, small = _clouds(rng, 3.), _clouds(rng, .5)
    height = np.zeros(SIZE, "f")                       # metres, of what is drawn rather than photographed

    # Asphalt, under everything up to the gutter.
    square = SIZE[0]/LENGTH
    asphalt, asphalt_normal = (np.asarray(Image.fromarray(np.clip(part, 0., 255.).astype("uint8")).resize(
        (SIZE[1], SIZE[0]), Image.Resampling.LANCZOS), "f")
        for part in songalpine._asphalt((SIZE[0], int(WIDTH*square)), int(square)))
    colour = asphalt*(np.array(LANE_GREY, "f")/asphalt.mean(axis=(0, 1)))*(1.+.045*large+.03*small)[..., None]
    normal = asphalt_normal/127.5-1.
    shade = np.ones(SIZE, "f")
    # Repairs: cut rectangles of newer, darker asphalt inside a bitumen seam.
    for a, b, c, d, tone in ((3.1, 8.6, 2.5, 4.4, .80), (15.2, 17.6, 4.9, 9.2, .86), (27.4, 34.5, 6.3, 8.9, .76)):
        inside = (along > a) & (along < b) & (out > c) & (out < d)
        shade = np.where(inside, shade*tone, shade)
        edge = np.maximum(abs(along-(a+b)/2)-(b-a)/2, abs(out-(c+d)/2)-(d-c)/2)
        seam = _line(edge, .022)
        shade *= 1.-.5*seam
        height += .003*seam
    # The paver's joints, sealed, and cracks that wander from one to the next.
    for joint in (_line(out-5.62+.01*np.sin(along*2.), .012), _line(_near(along, 11.9)+.015*np.sin(out*3.), .014),
                  _line(_near(along, 24.6)+.015*np.sin(out*4.), .014)):
        shade *= 1.-.42*joint*(out < GUTTER[0])
    for start, side, length in ((1.5, 7.4, 8.), (12.2, 3.3, 10.), (20.5, 8.1, 3.6), (25., 4., 6.5), (33., 3.2, 5.)):
        steps = np.cumsum(rng.normal(0., .05, 60))
        path = side+steps-np.linspace(0., steps[-1], 60)*.4
        s = _near(along, start)
        crack = _line(out-np.interp(s, np.linspace(0., length, 60), path).astype("f"), .011)*(s > 0.)*(s < length)
        shade *= 1.-.45*crack
        height -= .002*crack
    # Rubber: the two tracks everyone drives in, and from them a pair of marks into every box.
    for side in (-.8, .8):
        shade *= 1.-.17*np.exp(-.5*((out-DRIVEN-side)/.24)**2)*(1.+.25*large).clip(.4, 1.6)
    for box in range(4):
        middle = (box+.5)*songpit.BAY
        for leaves, strength in ((False, rng.uniform(.28, .5)), (True, rng.uniform(.38, .62))):
            # In over 11 m to the stop, out again over 9 m: lateral way on a smooth step.
            length = 9. if leaves else 11.
            s = _near(along, middle)*(1. if leaves else -1.)-.6
            t = np.clip(s/length, 0., 1.)
            swing = t*t*(3.-2.*t)
            path = STALL+(DRIVEN-STALL)*swing
            slope = np.hypot(1., 6.*t*(1.-t)*(STALL-DRIVEN)/length)
            # Wheel spin is blackest where the car starts and gone after a few metres.
            fade = np.exp(-s/(3.2 if leaves else 5.5))*(s > 0.)*np.clip((length-s)/2., 0., 1.)
            for side in (-.78, .78):
                tread = np.clip((.115-abs(out-path-side)/slope)/.03, 0., 1.)
                shade *= 1.-strength*fade*tread*(1.+.3*small).clip(.5, 1.4)
    colour *= shade[..., None]

    # Cobbles: the apron the cars stop on.
    source, metres = COBBLES
    stones = _tiled(source, "Color", metres)
    # Granite, not the photo's ochre: half of its colour goes, and what shines white at noon.
    stones = .76*(.5*stones+.5*stones.mean(axis=2, keepdims=True))*(1.+.05*large)[..., None]
    stone_normal = _tiled(source, "NormalDX", metres)/127.5-1.
    dark = 1.-.45*(1.-shade)                           # rubber sticks to stone less than to asphalt
    apron = (out > GUTTER[1]) & (out <= KERB[0])
    colour = np.where(apron[..., None], stones*dark[..., None], colour)
    normal = np.where(apron[..., None], stone_normal, normal)

    # Concrete slabs: the floor of the boxes, a saw cut between two boxes and across the middle of each.
    source, metres = CONCRETE
    slab = _tiled(source, "Color", metres, 1.2)
    grain = slab.mean(axis=2)/slab.mean()
    slab = np.array(CONCRETE_GREY, "f")*(1.+1.5*(grain-1.)+.07*large+.035*small)[..., None]
    inside = out > KERB[1]
    cut = np.maximum(_line((along+songpit.BAY/4) % (songpit.BAY/2)-songpit.BAY/4, .008), _line(out-18.5, .008))
    slab *= (1.-.55*cut)[..., None]
    colour = np.where(inside[..., None], slab, colour)
    normal = np.where(inside[..., None], _tiled(source, "NormalDX", metres, 1.2)/127.5-1., normal)
    height -= .004*cut*inside

    # Granite: the gutter, dished towards its middle, and the kerb before the boxes, in blocks with open joints.
    for (a, b), pitch, tone, dish in ((GUTTER, .5, (98., 96., 92.), .03), (KERB, 1.2, (116., 113., 107.), 0.)):
        strip = (out >= a) & (out <= b)
        block = np.floor(along/pitch).astype(int)
        each = rng.normal(1., .07, int(LENGTH/pitch)+2)[block]
        joint = np.maximum(_line((along+pitch/2) % pitch-pitch/2, .006), _line(np.minimum(out-a, b-out), .006))
        speck = 1.+.9*(asphalt.mean(axis=2)/asphalt.mean()-1.)
        wet = 1.-.35*np.exp(-.5*((out-(a+b)/2)/.07)**2)*(dish > 0.)
        stone = np.array(tone, "f")*(each*speck*(1.-.6*joint)*wet)[..., None]
        colour = np.where(strip[..., None], stone, colour)
        normal = np.where(strip[..., None], .5*normal, normal)
        height -= strip*(.005*joint+dish*(1.-(2*(out-a)/(b-a)-1.)**2))

    # Oil where engines stand, in the stall and here and there in a box, with a few drops around it.
    for box in range(4):
        middle = (box+.5)*songpit.BAY
        spots = [(middle+rng.normal(1.4, .25), STALL+rng.normal(0., .25), rng.uniform(.12, .3), rng.uniform(.3, .55))]
        spots += [(middle+rng.uniform(-3.4, 3.4), rng.uniform(15., 21.5), rng.uniform(.08, .45), rng.uniform(.12, .42))
                  for _ in range(7)]
        spots += [(middle+rng.normal(1.2, .8), STALL+rng.normal(0., .6), rng.uniform(.02, .05), .5) for _ in range(14)]
        for s, o, radius, strength in spots:
            reach = np.hypot(_near(along, s), out-o)/radius+.22*small
            colour *= (1.-strength*np.clip(1.5-reach, 0., 1.))[..., None]
    # Dust and moss gather at the foot of the pit wall and of the box's back wall.
    for edge, reach in ((1.9, .5), (22.6, .5)):
        dirt = np.exp(-((out-edge)/reach)**2)*(.28+.1*small).clip(0., .5)
        colour = colour*(1.-dirt[..., None])+np.array([70., 70., 50.], "f")*dirt[..., None]

    across = (np.roll(height, -1, 1)-np.roll(height, 1, 1))*SIZE[1]/WIDTH/2.
    down = (np.roll(height, -1, 0)-np.roll(height, 1, 0))*SIZE[0]/LENGTH/2.
    tilt = np.clip(normal[..., :2]-np.stack((across, down), axis=-1), -.9, .9)
    up = np.sqrt(np.clip(1.-(tilt**2).sum(axis=2, keepdims=True), .05, 1.))
    result = []
    for values in (colour, (np.concatenate((tilt, up), axis=2)+1.)*127.5):
        stream = io.BytesIO()
        Image.fromarray(np.clip(values, 0., 255.).astype("uint8")).save(stream, "JPEG", quality=94, subsampling=0)
        result.append(stream.getvalue())
    return tuple(result)


def material(name):
    """The paving's KN5 material under name: (material, [(image name, bytes), ...]). Pure."""
    props = [(key, value, (0., 0.), (0., 0., 0.), (0., 0., 0., 0.)) for key, value in LIGHT.items()]
    return (kn5.Material(name, "ksPerPixelNM", 0, 0, 0, props, [("txDiffuse", 0, NAMES[0]), ("txNormal", 1, NAMES[1])]),
            [(label, songalpine.mipped(data, bc7=True)) for label, data in zip(NAMES, floor())])


def lay(nodes, pit):
    """Map the picture onto the pit lane's meshes among nodes (1PIT_music_lane, songscenery._shoulders), which carry
    metres across / SHOULDER_WIDTH and metres along the deck / 3.6. At both mouths it moves with the painted line, so the
    cars drive on asphalt up to it."""
    for node in nodes:
        if not node.name.startswith("1PIT_music_lane"):
            continue
        uv = node.vertices["uv"].astype(float)
        out, x = uv[:, 0]*songscenery.SHOULDER_WIDTH, pit.offset(-uv[:, 1]*3.6)
        t = np.clip((songpit.ACCESS_END-abs(x))/(songpit.ACCESS_END-songpit.GARAGE_END), 0., 1.)
        shift = songpit.WORKING_LINES[0]*(1.-t*t*(3.-2.*t))
        node.vertices["uv"] = np.column_stack(((out+shift)/WIDTH, -x/LENGTH))
