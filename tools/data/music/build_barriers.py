"""Rebuild the themed Route barriers with blender -b -P tools/data/music/build_barriers.py.

As in the Mars barrier panels, X follows the road over one 6 m bay (three deck rows), Y = 0 is the
face towards the road and -Y points away from it, Z is height. Nothing crosses Y = 0, where the
invisible boundary collider stands. Each world has two kinds of barrier with three bay variations
and a cap that closes a kind where the other one takes over. Bays join seamlessly at X = 0 and 6.
Emissive parts carry their own role, named after the bay with a _glow suffix.
"""
import sys
import zlib
from math import cos, sin, pi, tau, radians
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from blendkit import (Atlas, Module, bud, fade, ground, instance, label, lighting, loft, mix, ramp,  # noqa: E402
                      sweep, turn, use, wave)

BAY = 6.
(BAMBOO, BARK, VINE, LEAF, MOSS, ADOBE, DRUM, RUST,
 SNOW, ICE, SILVER, BASALT, MAGMA, STEEL, FLESH, CRYSTAL) = range(16)
ATLAS = Atlas(cols=4, size=512, gutter=16, seed=2318)
N, G, M, RNG = ATLAS.N, ATLAS.G, ATLAS.M, ATLAS.rng
noise = ATLAS.noise


def atlas():
    """Paint sixteen tileable 512 px surfaces. U runs along a stem or wall, V around it."""
    y, x = np.mgrid[0:M, 0:M]/M
    grain = RNG.standard_normal((M, M))
    add = ATLAS.add

    # Bamboo: fibres along the culm, a dark node ring with a pale swelling after it at each repeat.
    edge = np.minimum(x, 1-x)
    node = np.exp(-(edge/.012)**2)
    swell = np.exp(-((x-.045)/.03)**2)
    value = .56+.16*noise(90, 2)+.1*noise(6, 3)+.03*grain-.42*node+.12*swell
    rgb = ramp(value, [(48, 58, 20), (112, 132, 46), (176, 178, 92), (214, 200, 128)])
    add(mix(rgb, ramp(value, [(70, 50, 25), (130, 95, 50)]), np.clip(noise(9, 9)-1., 0, 1)*1.6))
    # Bark: furrows along the trunk with patches of moss.
    furrow = np.exp(-abs(noise(26, 3))*7)
    value = .55+.2*noise(30, 4)+.12*noise(8, 8)+.05*grain-.38*furrow
    rgb = ramp(value, [(28, 20, 14), (82, 60, 40), (132, 104, 74)])
    add(mix(rgb, ramp(value, [(40, 60, 22), (88, 116, 44)]), np.clip(noise(5, 5)-.4, 0, 1)*1.4))
    # Vine and rope: twisted fibres.
    twist = np.sin(tau*(14*x+3*y)+1.3*noise(4, 4))
    value = .5+.16*twist+.14*noise(30, 3)+.05*grain
    add(ramp(value, [(38, 44, 18), (76, 96, 34), (128, 126, 66)]))
    # Leaf: a pale midrib, paired veins and a darker margin.
    rib = np.exp(-((y-.5)/.025)**2)
    vein = np.exp(-12*abs(np.sin(tau*(7*x-2.2*abs(y-.5)))))*(1-rib)
    margin = np.clip((abs(y-.5)-.36)*8, 0, 1)
    value = .55+.08*noise(12, 12)+.25*rib+.1*vein-.25*margin+.02*grain
    add(ramp(value, [(16, 50, 18), (38, 102, 32), (92, 150, 52), (170, 196, 96)]))
    # Stone with moss gathering at the top of each block.
    pits = np.exp(-abs(noise(18, 18))*14)
    value = .52+.18*noise(12, 12)+.12*noise(40, 40)+.07*grain-.22*pits
    rgb = ramp(value, [(54, 54, 50), (104, 100, 92), (150, 144, 132)])
    moss = np.clip((noise(6, 6)+.6*noise(20, 20)+.3*noise(60, 60)+1.3*(x-.62))*1.4, 0, 1)
    add(mix(rgb, ramp(value, [(40, 54, 24), (72, 90, 38), (104, 118, 60)]), moss))
    # Adobe: mud with chopped straw, hairline cracks and faint wind polish.
    straw = np.clip(noise(120, 30)-1.4, 0, 1)*2.
    crack = np.exp(-abs(noise(10, 10)+.3*noise(30, 30))*38)
    value = .55+.05*noise(60, 3)+.14*noise(7, 7)+.1*noise(25, 25)+.06*grain-.35*crack+.25*straw
    add(ramp(value, [(112, 74, 46), (164, 118, 78), (204, 162, 114), (228, 200, 150)]))
    # Drums: four faded paints, one per quarter of U, with hoops and rust.
    paint = np.array([(150, 40, 32), (40, 74, 122), (186, 142, 34), (58, 94, 58)], float)[np.minimum((x*4).astype(int), 3)]
    paint = paint*.75+40
    quarter = (x*4) % 1
    hoop = np.exp(-((quarter-.33)/.012)**2)+np.exp(-((quarter-.66)/.012)**2)
    rust = np.clip(noise(12, 12)+.5*noise(40, 40)-.35, 0, 1)*1.5
    rgb = paint*(1-.35*hoop[..., None])*(.92+.08*grain[..., None]*.5)
    add(mix(rgb, ramp(.5+.2*noise(30, 30), [(70, 34, 18), (140, 72, 32), (170, 104, 56)]), rust))
    # Corrugated sheet: rust running down in streaks, old grey paint in patches.
    value = .5+.18*noise(3, 70)+.1*noise(10, 10)+.05*grain+.25*(y-.5)
    rgb = ramp(value, [(58, 30, 18), (122, 62, 28), (178, 108, 56)])
    # Old paint survives in ragged islands, broken up at several scales.
    flakes = np.clip((noise(3, 4)+.6*noise(11, 13)+.35*noise(45, 45)-.55)*4., 0, 1)
    add(mix(rgb, ramp(value, [(84, 94, 98), (128, 140, 142)]), flakes))
    # Snow: ploughed streaks, wind ripples, blue shadows and sparkle.
    streak = noise(70, 3)+.5*noise(20, 6)
    value = .66+.08*noise(10, 10)+.06*noise(40, 40)+.07*streak+.04*np.sin(tau*(9*y+.7*noise(5, 5)))
    rgb = ramp(value, [(132, 150, 186), (196, 210, 232), (236, 242, 252), (252, 253, 255)])
    rgb[grain > 2.6] = 255
    add(rgb)
    # Ice: blue depth with white cracks.
    crack = np.exp(-abs(noise(8, 8))*24)+.5*np.exp(-abs(noise(20, 20))*30)
    value = .45+.2*noise(6, 6)+.08*noise(30, 30)
    add(mix(ramp(value, [(40, 98, 140), (106, 170, 206), (180, 222, 240)]), np.full((M, M, 3), 245.), crack))
    # Weathered silver wood: grain along the board and a few knots.
    rings = np.sin(tau*(16*y+1.4*noise(3, 2)+.3*noise(20, 4)))
    knot = np.exp(-(((x-.3)/.05)**2+((y-.6)/.08)**2))+np.exp(-(((x-.78)/.04)**2+((y-.25)/.06)**2))
    value = .55+.1*rings+.1*noise(40, 3)+.04*grain-.4*knot
    add(ramp(value, [(70, 68, 64), (128, 124, 116), (176, 172, 164)]))
    # Basalt: dark with fine fractures along the column and bands at the cooling joints.
    fracture = np.exp(-abs(noise(40, 2))*16)+.6*np.exp(-abs(noise(12, 12))*22)
    vesicle = np.clip(noise(90, 90)-1.6, 0, 1)
    value = .5+.18*noise(14, 14)+.1*noise(50, 50)+.07*grain-.35*fracture-.3*vesicle
    add(ramp(value, [(14, 14, 17), (38, 37, 42), (70, 67, 70), (104, 98, 98)]))
    # Magma: a dark crust broken by narrow, white-hot cracks.
    cells = abs(noise(9, 9)+.45*noise(24, 24)+.15*noise(70, 70))
    value = .08+.95*np.exp(-cells*7.)+.04*grain
    add(ramp(value, [(18, 6, 5), (90, 18, 6), (230, 72, 10), (255, 160, 30), (255, 236, 150)]))
    # Steel: brushed along U, heat tint from straw to blue towards the foot.
    value = .5+.06*noise(220, 3)+.1*noise(8, 8)+.03*grain
    rgb = ramp(value, [(26, 28, 34), (56, 60, 68), (96, 98, 106)])
    heat = np.clip(1-y*3.2, 0, 1)
    rgb = mix(rgb, ramp(heat, [(96, 88, 70), (130, 90, 52), (70, 60, 120)]), heat*.7)
    add(rgb)
    # Alien flesh: soft violet folds, fine branching veins and dark pores.
    vein = np.exp(-34*abs(noise(12, 18)+.25*noise(40, 56)))
    fold = np.sin(tau*(5*y+.9*noise(4, 4)+.2*noise(16, 16)))
    pore = np.clip(noise(70, 70)-1.5, 0, 1)
    value = .5+.16*noise(6, 6)+.12*fold+.08*noise(30, 30)+.05*grain-.4*pore
    rgb = ramp(value, [(30, 16, 48), (72, 36, 96), (128, 70, 140), (176, 112, 170)])
    add(rgb+vein[..., None]*np.array([24, 150, 136])*.55)
    # Crystal: brighter towards the tip, with inner streaks.
    value = .25+.62*x+.12*noise(30, 2)+.06*noise(6, 6)
    add(ramp(value, [(16, 40, 70), (30, 130, 150), (110, 230, 220), (220, 255, 250)]))

    return ATLAS.pack("Barriers • bamboo, stone, adobe, snow, basalt and chitin")


# Jungle ------------------------------------------------------------------------------------------

def _post(m, rng, x, y, height, radius, tile=BARK, sides=9):
    lean = rng.uniform(-.035, .035, 2)
    path = [(x+lean[0]*t, y+lean[1]*t, -.3+(height+.3)*t, radius*(1-.12*t)) for t in np.linspace(0, 1, 6)]
    path.append((x+lean[0], y+lean[1], height+.04, radius*.35))
    sweep(m, path, tile, sides, ulen=.9, wobble=.05, rng=rng)
    return x+lean[0], y+lean[1]


def _leaf(m, rng, at, size=1.):
    """A leaf sprouting from at, turned away from the road."""
    start = len(m.vertices)
    yaw, pitch, roll = rng.uniform(-pi+.3, -.3), rng.uniform(-.9, .9), rng.uniform(-.6, .6)
    centre = np.asarray(at)+turn(yaw) @ np.array((.07*size, 0., 0.))
    bud(m, centre, (.08*size, .038*size, .006), LEAF, turn(yaw, pitch, roll), 6, 4)
    m.behind(start)


def _liana(m, rng, start, end, z, y, leaves=11):
    """A vine wound round a rail from start to end, with a hanging tail and leaves."""
    turns = (end-start)/.38
    path = []
    for t in np.linspace(0., 1., max(8, int(turns*6))):
        a = tau*turns*t
        path.append((start+(end-start)*t, y+.075*cos(a), z+.075*sin(a), .017))
    drop = rng.uniform(.4, .9)
    tail = [(end+.05*s, y+.07+.03*s, z-drop*s, .016*(1-.6*s)) for s in np.linspace(.12, 1., 5)]
    sweep(m, path+tail, VINE, 5)
    for k in range(leaves):
        i = rng.integers(0, len(path))
        _leaf(m, rng, np.array(path[i][:3])+(0., -.03, 0.), rng.uniform(1.5, 2.2))


def _fern(m, rng, base, reach, fronds=7, away=1.):
    """Arching flat fronds radiating from base, none bending over the road face."""
    for i in range(fronds):
        a = rng.uniform(0, tau)
        direction = np.array((cos(a), -abs(sin(a))*away+sin(a)*(1-away), 0.))
        length = reach*rng.uniform(.7, 1.15)
        path = []
        for t in np.linspace(0., 1., 7):
            p = np.asarray(base)+direction*length*t+(0., 0., length*(.55*sin(pi*t*.85)-.2*t*t))
            path.append((*p, .06*(1-t)+.006))
        sweep(m, path, LEAF, 4, flat=.12, rect=(0., 1., .2, .8))


def jungle_fence(m, g, rng, k):
    """Bark posts, two lashed bamboo rails, a palisade of culms and a vine or two."""
    tops = []
    for x0 in (0., 3.):
        h = rng.uniform(1.35, 1.7)
        tops.append((*_post(m, rng, x0, -.28, h, .13), h))
    rails = (rng.uniform(.45, .55), rng.uniform(1.05, 1.17))
    for z in rails:
        xs = np.linspace(-.02, BAY+.02, 13)
        sweep(m, [(x, -.12, z-.035*sin(pi*x/3)**2, .055) for x in xs], BAMBOO, 8, ulen=.5)
        for x0, y0, _ in tops:
            ring = [(x0+.17*cos(a), y0+.17*sin(a), z+.02*sin(2*a), .016) for a in np.linspace(.3, tau-.1, 10)]
            sweep(m, ring, VINE, 5)
    x = .1
    while x < BAY-.08:
        if min(abs(x-0.), abs(x-3.), abs(x-BAY)) > .17 and rng.random() > .04*k:
            h = rng.uniform(1., 1.45) if rng.random() > .1 else rng.uniform(.55, .85)
            r = rng.uniform(.036, .05)
            lean = rng.uniform(-.03, .03, 2)
            y = -.27+rng.uniform(-.025, .025)
            sweep(m, [(x, y, -.2, r), (x+lean[0]*.5, y+lean[1]*.5, h*.5, r), (x+lean[0], y+lean[1], h, r*.92)],
                  BAMBOO, 6, ulen=.38, rect=(0., 1., rng.uniform(0, .5), 1.))
        x += rng.uniform(.11, .15)
    for _ in range(2+(k == 1)):
        start = rng.uniform(.2, 3.4)
        _liana(m, rng, start, min(start+rng.uniform(1.2, 2.4), BAY-.3), rails[1], -.12)


def jungle_fence_cap(m, g, rng):
    """A thick bound post that closes the fence."""
    x0, y0 = _post(m, rng, .35, -.3, 2.05, .2, sides=12)
    for z in (.5, 1.12, 1.72):
        sweep(m, [(x0+.23*cos(a), y0+.23*sin(a), z+.03*sin(a), .022) for a in np.linspace(0., tau-.25, 12)], VINE, 5)
    for _ in range(9):
        _leaf(m, rng, (x0+rng.uniform(-.2, .2), y0+rng.uniform(-.25, -.05), 2.0+rng.uniform(-.1, .1)), 1.6)
    path = [(x0+.21*cos(a), y0+.21*sin(a), 2.0-.25*a, .018) for a in np.linspace(0., 6.5, 26)]
    sweep(m, path, VINE, 5)


def _stone_course(m, rng, z, height, depth, y, lengths):
    x = 0.
    while x < BAY-.05:
        length = min(rng.uniform(*lengths), BAY-x)
        if BAY-x-length < .3:
            length = BAY-x
        # Irregular rubble: each block a little lower, deeper or proud of its course.
        h = height*rng.uniform(.8, 1.)
        start = len(m.vertices)
        bud(m, (x+length/2, y+rng.uniform(-.05, .04), z+h/2+rng.uniform(0., height-h)),
            (length/2+.02, depth*rng.uniform(.85, 1.1), h/2+.03), MOSS,
            turn(rng.uniform(-.08, .08), rng.uniform(-.06, .06), rng.uniform(-.05, .05)), 10, 6, power=.4,
            rough=.09, rng=rng, rect=(0., 1., rng.uniform(0, .5), 1.))
        m.behind(start)
        x += length


def jungle_wall(m, g, rng, k):
    """Dry stone courses with flat coping, moss pads and ferns."""
    courses = 3 if k != 1 else 2
    total = rng.uniform(.85, 1.05)
    heights = rng.dirichlet(np.ones(courses)*6)*total
    z = -.18
    for height in heights:
        _stone_course(m, rng, z, height, .27, -.33, (.42, .9))
        z += height
    _stone_course(m, rng, z, .13, .34, -.36, (.7, 1.2))
    top = z+.13
    for _ in range(rng.integers(3, 6)):
        x = rng.uniform(.4, BAY-.4)
        bud(m, (x, -.38, top+.01), (rng.uniform(.2, .4), rng.uniform(.14, .24), .045), LEAF,
            turn(rng.uniform(-.3, .3)), 8, 4, rough=.15, rng=rng)
    _fern(m, rng, (rng.uniform(.8, 5.2), -.08, -.05), .6, 7, away=1.)
    if k != 0:
        _fern(m, rng, (rng.uniform(.8, 5.2), -.4, top), .5, 6, away=.6)


def jungle_wall_cap(m, g, rng):
    """A taller pier of big blocks with moss and a fern on its top."""
    z = -.18
    for i, height in enumerate((.42, .38, .36, .3)):
        bud(m, (.55, -.42, z+height/2), (.52-.03*i, .4-.02*i, height/2+.02), MOSS, turn(rng.uniform(-.06, .06)),
            10, 5, power=.3, rough=.05, rng=rng)
        z += height
    bud(m, (.55, -.42, z+.02), (.42, .3, .06), LEAF, None, 8, 4, rough=.15, rng=rng)
    _fern(m, rng, (.55, -.42, z+.03), .55, 7, away=.5)


# Desert ------------------------------------------------------------------------------------------

def desert_adobe(m, g, rng, k):
    """A wind-polished mud wall with grooves, sand drifts on both sides, a breach in one variation."""
    xs = np.linspace(0., BAY, 25)
    height, lean = wave(rng, .14), wave(rng, .04)
    gap = rng.uniform(2., 4.)
    groove = rng.uniform(0., tau)

    def dip(x):
        return .42*np.exp(-((x-gap)/.45)**2) if k == 2 else 0.

    def profile(x):
        h = 1.05+height(x)-dip(x)
        front, back = -.4+lean(x), -1.05+lean(x)
        ring = [(back+.04, -.22), (front-.02, -.22)]
        for z in np.linspace(-.1, h-.2, 6):
            carve = .03*(.5+.5*sin(z*21+groove*fade(x)+x*.6))
            ring.append((front-.07*z/h-carve, z))
        # The rounded crown starts exactly at the top of both faces.
        face, rear = ring[-1][0], back+.06*(h-.2)/h
        centre, half = (face+rear)/2, (face-rear)/2
        for a in np.linspace(.15, pi-.15, 7):
            ring.append((centre+half*cos(a), h-.2+.2*sin(a)))
        for z in np.linspace(h-.2, -.1, 5):
            ring.append((back+.06*z/h, z))
        return ring[::-1]
    loft(m, xs, profile, ADOBE, 1.5, 1.2)
    near, far = wave(rng, .1), wave(rng, .18)
    loft(m, xs, lambda x: [(0., -.12), (-.42, -.12), (-.44, .22+near(x)), (-.3, .18+.8*near(x)), (-.14, .06)],
         ADOBE, 1.5, None, (0., 1., .55, .95))
    loft(m, xs, lambda x: [(-1.0, -.12), (-1.0, .45+far(x)), (-1.25, .32+far(x)), (-1.6, .1), (-1.9, -.12)],
         ADOBE, 1.5, None, (0., 1., .55, .95))
    if k == 2:
        for _ in range(4):
            bud(m, (gap+rng.uniform(-.6, .6), rng.uniform(-.55, -.25), rng.uniform(.0, .1)),
                rng.uniform(.08, .17, 3), ADOBE, turn(rng.uniform(-pi, pi), rng.uniform(-.4, .4)), 7, 4,
                power=.5, rough=.12, rng=rng)


def desert_adobe_cap(m, g, rng):
    """A rounded mud pillar standing in its own drift."""
    bud(m, (.55, -.72, .55), (.52, .46, .95), ADOBE, None, 14, 9, power=.55, rough=.04, rng=rng)
    bud(m, (.6, -.7, -.05), (.85, .62, .3), ADOBE, None, 12, 5, rough=.08, rng=rng, rect=(0., 1., .55, .95))


def _drum(m, rng, base, axis=(0., 0., 1.), colour=None):
    """A dented 200 litre drum with two rolling hoops and rolled rims."""
    axis = np.asarray(axis, float)/np.linalg.norm(axis)
    colour = rng.integers(0, 4) if colour is None else colour
    profile = ((0., .28), (.025, .29), (.29, .29), (.3, .302), (.31, .29), (.57, .29), (.58, .302), (.59, .29),
               (.855, .29), (.88, .28))
    dents = rng.normal(0., .025, 3)
    path = [(*(np.asarray(base)+axis*s), r) for s, r in profile]
    sweep(m, path, DRUM, 12, rect=(colour/4+.01, (colour+1)/4-.01, 0., 1.),
          wobble=abs(dents[0])+.005, rng=rng)


def _drums(m, rng, layout):
    for kind, x in layout:
        if kind == "stand":
            _drum(m, rng, (x, -.34, -.02))
        elif kind == "lie":
            yaw = rng.uniform(-.2, .2)
            _drum(m, rng, (x-.44*cos(yaw), -.36-.44*sin(yaw), .29), (cos(yaw), sin(yaw), 0.))
        else:
            for dx in (-.3, .3):
                _drum(m, rng, (x+dx, -.34, -.02))
            _drum(m, rng, (x+rng.uniform(-.05, .05), -.36, .86))


def desert_drums(m, g, rng, k):
    """Corrugated sheets on rusty pipe posts, with stacked and fallen oil drums in front."""
    for x0 in (0., 3.):
        sweep(m, [(x0+.01, -.58, -.3, .045), (x0+.01, -.58, 1.62, .045)], RUST, 7)
        h = rng.uniform(1.2, 1.45)
        lean = rng.uniform(-.06, .03)
        dents = [(rng.uniform(x0+.3, x0+2.7), rng.uniform(.2, 1.1), rng.uniform(-.06, .06)) for _ in range(3)]
        ragged = rng.uniform(0., tau)

        def profile(x):
            corr = .035*sin(tau*(x-x0)/.2)
            top = h+.04*sin(x*5.1+ragged)
            ring = []
            for z in (-.05, top*.5, top):
                dent = sum(d*np.exp(-((x-dx)**2+(z-dz)**2)/.12) for dx, dz, d in dents)
                ring.append((-.48+corr+dent-lean*z, z))
            return ring+[(y-.012, z) for y, z in ring[::-1]]
        loft(m, np.arange(x0, x0+3.04, .2/6), profile, RUST, 1., 1.4)
    _drums(m, rng, ((("pyramid", 1.5), ("stand", 4.4)), (("stand", .9), ("stand", 1.5), ("lie", 4.2)),
                    (("lie", 2.1), ("pyramid", 4.6)))[k])


def desert_drums_cap(m, g, rng):
    """A tall stack of drums that closes the sheets."""
    _drums(m, rng, (("pyramid", .75),))
    _drum(m, rng, (.75, -.36, 1.74))


# Ice ---------------------------------------------------------------------------------------------

def _chunk(m, rng, at, size):
    bud(m, at, size*rng.uniform(.7, 1.3, 3), ICE, turn(*rng.uniform(-pi, pi, 3)), 6, 4, power=.95, rough=.18,
        rng=rng)


def ice_bank(m, g, rng, k):
    """A ploughed snow bank with a steep road face and broken ice in it."""
    xs = np.linspace(0., BAY, 25)
    height, bulge = wave(rng, .22), wave(rng, .15)
    phase = rng.uniform(0., tau)

    def profile(x):
        h = 1.15+height(x)
        ring = [(-.05, -.15)]
        for t in np.linspace(.1, 1., 7):
            lump = fade(x)*(.05*sin(x*2.7+t*9+phase)+.03*sin(x*5.3-t*4)+.02*sin(t*14+phase+x))
            ring.append((-.06-.55*t**1.6-max(lump, -.01), h*.88*t))
        for y, f in ((-.75, 1.), (-.9, 1.02), (-1.05, .97), (-1.35, .72), (-1.62, .36)):
            ring.append((y+bulge(x)*(y > -1.2), h*f+.06*fade(x)*sin(x*3.1+y*7+phase)))
        return ring+[(-1.85, -.15)]
    loft(m, np.linspace(0., BAY, 37), profile, SNOW, 2., 1.5)
    for _ in range(4+2*k):
        x = rng.uniform(.4, BAY-.4)
        s = rng.uniform(.14, .32)
        _chunk(m, rng, (x, rng.uniform(-1.2, -.25-s), rng.uniform(.1, 1.)), s)


def ice_bank_cap(m, g, rng):
    """The rounded end of the bank with a few blocks of ice."""
    bud(m, (.7, -.95, .1), (.95, .88, 1.2), SNOW, None, 14, 8, rough=.06, rng=rng)
    for _ in range(3):
        _chunk(m, rng, (rng.uniform(.3, 1.1), rng.uniform(-1.1, -.55), rng.uniform(.3, .9)), rng.uniform(.2, .34))


def _board(m, rng, x, y, bottom, top, width=.09, thick=.022, point=True):
    """A vertical slat swept upwards, optionally with a pointed top."""
    r = thick*.5/cos(pi/4)
    flat = width/thick
    lean = rng.uniform(-.02, .02, 2)
    path = [(x, y, bottom, r), (x+lean[0], y+lean[1], top-.06, r)]
    path.append((x+lean[0]*1.03, y+lean[1]*1.03, top, r*(.25 if point else 1.)))
    o = rng.uniform(0., .6)
    sweep(m, path, SILVER, 4, flat=flat, rect=(0., 1., o, o+.35))


def ice_fence(m, g, rng, k):
    """A slatted wooden storm fence half buried in drifted snow."""
    for x0 in (0., 3.):
        path = [(x0, -.35, -.3, .09), (x0, -.35, 1.65, .09)]
        sweep(m, path, SILVER, 4, ulen=1.)
        bud(m, (x0, -.35, 1.68), (.1, .1, .05), SNOW, None, 8, 4)
    xs = np.linspace(-.02, BAY+.02, 9)
    for z in (.35, 1.2):
        loft(m, xs, lambda x, z=z: [(-.246, z-.05), (-.246, z+.05), (-.286, z+.05), (-.286, z-.05)], SILVER, 1.5)
    loft(m, xs, lambda x: [(-.24, 1.25), (-.25, 1.28), (-.27, 1.29), (-.29, 1.28), (-.295, 1.25)], SNOW, 1.5)
    x = .08
    while x < BAY-.05:
        if min(abs(x), abs(x-3.), abs(x-BAY)) > .1 and rng.random() > .03+.03*k:
            _board(m, rng, x, -.235, -.1, rng.uniform(1.36, 1.5))
        x += .15
    near, far = wave(rng, .12), wave(rng, .16)
    xs = np.linspace(0., BAY, 25)
    loft(m, xs, lambda x: [(-.02, -.12), (-.12, .1+.5*(.3+near(x))), (-.2, .3+near(x)), (-.3, .32+near(x)),
                           (-.4, .42+far(x)), (-.62, .28+far(x)), (-.95, -.12)], SNOW, 2., 1.5)


def ice_fence_cap(m, g, rng):
    """A doubled end post with a diagonal brace, capped with snow."""
    for x0 in (.1, .42):
        sweep(m, [(x0, -.35, -.3, .1), (x0, -.35, 1.72, .1)], SILVER, 4, ulen=1.)
        bud(m, (x0, -.35, 1.76), (.12, .12, .06), SNOW, None, 8, 4)
    sweep(m, [(.42, -.48, .1, .045), (1.3, -.48, 1.4, .045)], SILVER, 4, flat=2.)
    bud(m, (.4, -.5, .05), (.85, .42, .42), SNOW, None, 12, 5, rough=.08, rng=rng)


# Lava --------------------------------------------------------------------------------------------

def _column(m, rng, x, y, radius, height, sides=6):
    """A basalt prism with a cooling joint and a slanted fracture top."""
    spin = rng.uniform(0., tau)
    tilt = rng.normal(0., .25, 2)
    joint = rng.uniform(.3, .7)*height
    rows = []
    for z, scale in ((-.3, 1.), (joint-.035, 1.), (joint, .92), (joint+.035, 1.), (height, 1.)):
        ring = []
        for j in range(sides):
            a = spin+tau*j/sides
            dx, dy = radius*scale*cos(a), radius*scale*sin(a)
            ring.append((x+dx, y+dy, z+(tilt[0]*dx+tilt[1]*dy if z == height else 0.)))
        rows.append(ring)
    m.grid(rows, BASALT, .9, None, (0., 1., rng.uniform(0., .5), 1.))


def lava_basalt(m, g, rng, k):
    """Two staggered ranks of basalt columns standing in glowing magma."""
    for y, start, heights in ((-.34, .27, (.85, 1.35)), (-.82, .53, (1.1, 1.75))):
        x = start
        while x < BAY-.25:
            r = rng.uniform(.21, .29)
            h = rng.uniform(*heights) if rng.random() > .08*(k+1) else rng.uniform(.4, .65)
            _column(m, rng, x, y+rng.uniform(-.04, .04), r, h)
            x += rng.uniform(.47, .55)
    top = wave(rng, .1)
    xs = np.linspace(0., BAY, 13)
    loft(g, xs, lambda x: [(-.12, -.2), (-.12, .28+top(x)), (-.58, .36+top(x)), (-1.08, .3+top(x)), (-1.08, -.2)],
         MAGMA, 1.5, 1.)
    for _ in range(2):
        x = rng.uniform(.3, BAY-1.6)
        path = [(x+s*1.3, -.06-.03*sin(s*9), -.01, .035) for s in np.linspace(0., 1., 8)]
        sweep(g, path, MAGMA, 4, flat=.25)


def lava_basalt_cap(m, g, rng):
    """A tall cluster of columns over a glowing pool."""
    for x, y, h in ((.35, -.4, 2.1), (.78, -.52, 2.6), (.5, -.85, 2.3), (.95, -.95, 1.8)):
        _column(m, rng, x, y, rng.uniform(.24, .3), h)
    bud(g, (.65, -.65, -.1), (.8, .55, .38), MAGMA, None, 12, 5, rough=.1, rng=rng)


I_BEAM = ((-.1, -.1), (.1, -.1), (.1, -.075), (.008, -.075), (.008, .075), (.1, .075), (.1, .1), (-.1, .1),
          (-.1, .075), (-.008, .075), (-.008, -.075), (-.1, -.075))


def _beam(m, x, y, top, scale=1.):
    m.grid([[(x+px*scale, y+py*scale, z) for px, py in I_BEAM] for z in (-.3, top)], STEEL, None, .8)


def lava_shield(m, g, rng, k):
    """Dark heat shields between I-beams, with cooling fins on the road face and glowing vents."""
    for x0 in (0., 3.):
        _beam(m, x0, -.34, 1.65)
        bulge = rng.uniform(.008, .022)
        h = rng.uniform(1.3, 1.4)
        xs = np.linspace(x0+.09, x0+2.91, 8)

        def profile(x, bulge=bulge, h=h, x0=x0):
            s = sin(pi*(x-x0)/3.)
            front = [(-.3+bulge*s*sin(pi*z/h), z) for z in np.linspace(.06, h, 4)]
            return front+[(y-.03, z) for y, z in front[::-1]]
        loft(m, xs, profile, STEEL, 1.5, 1.6)
        for x in np.arange(x0+.25, x0+2.8, .2):
            # A 12 mm fin standing 10 cm out of the plate towards the road.
            sweep(m, [(x, -.25, .12, .07), (x, -.25, h-.08, .07)], STEEL, 4, flat=.12, rect=(0., 1., 0., .3))
        for x in np.arange(x0+.35, x0+2.7, .5):
            if rng.random() > .1*k:
                g.grid([[(x+dx, -.27, .12), (x+dx, -.27, .2), (x+dx, -.31, .2), (x+dx, -.31, .12)]
                        for dx in (-.12, .12)], MAGMA, None, None, (.3, .7, .3, .7))
    sweep(m, [(x, -.34, 1.5, .05) for x in np.linspace(-.02, BAY+.02, 13)], STEEL, 8, ulen=1.5)


def lava_shield_cap(m, g, rng):
    """A heavy end beam with a closing plate and a glowing vent."""
    _beam(m, .2, -.38, 2.0, 1.7)
    m.grid([[(x, -.2, -.1), (x, -.2, 1.9), (x, -.56, 1.9), (x, -.56, -.1)] for x in (.36, .42)], STEEL, None, 1.)
    g.grid([[(x, -.19, .2), (x, -.19, .5), (x, -.23, .5), (x, -.23, .2)] for x in (.37, .41)], MAGMA, None, None,
           (.3, .7, .3, .7))


# Alien -------------------------------------------------------------------------------------------

def _growth_profile(x, height, swell, phase):
    h = 1.0+height(x)
    ring = []
    for a in np.linspace(-pi/2, 3*pi/2, 15)[:-1]:
        r = .38+swell(x)+fade(x)*(.05*sin(3*a+x*2.3+phase)+.03*sin(5*a-x*3.1))
        y, z = -.58+r*cos(a), h/2-.1+(h/2+.1)*sin(a)
        ring.append((min(y, -.06), max(z, -.2)))
    return ring


def alien_growth(m, g, rng, k):
    """A fused, swelling organic ridge with bulbous outgrowths and glowing pores."""
    height, swell = wave(rng, .3), wave(rng, .1)
    phase = rng.uniform(0., tau)
    xs = np.linspace(0., BAY, 25)
    loft(m, xs, lambda x: _growth_profile(x, height, swell, phase), FLESH, 1.2, 1.)
    for _ in range(4+k):
        x = rng.uniform(.6, BAY-.6)
        r = rng.uniform(.25, .42)
        bud(m, (x, -.6-rng.uniform(0., .15), .45+height(x)+rng.uniform(-.2, .25)), (r*1.2, r, r*1.1), FLESH,
            turn(rng.uniform(-pi, pi)), 12, 7, rough=.08, rng=rng)
    # Pores glow in the bright crystal teal, sunk halfway into the skin.
    for _ in range(22):
        x = rng.uniform(.3, BAY-.3)
        ring = _growth_profile(x, height, swell, phase)
        y, z = ring[rng.integers(5, 12)]
        s = rng.uniform(.05, .09)
        bud(g, (x, min(y+.01, -.04), z), (s, s, s*.8), CRYSTAL, None, 10, 5, rect=(.45, .6, .2, .8))


def alien_growth_cap(m, g, rng):
    """A great swollen bulb with rings of pores."""
    bud(m, (.75, -.72, .55), (.72, .66, 1.0), FLESH, None, 16, 10, rough=.07, rng=rng)
    for i in range(16):
        a, t = rng.uniform(.2*pi, 1.8*pi), rng.uniform(-.8, .9)
        p = np.array((.75+.71*cos(t)*sin(a), -.72+.65*cos(t)*cos(a), .55+1.0*sin(t)))
        p[1] = min(p[1], -.04)
        bud(g, p, (.08, .08, .07), CRYSTAL, None, 10, 5, rect=(.45, .6, .2, .8))


def _crystal(g, rng, base, length, radius):
    up = np.array((rng.uniform(-.45, .45), -rng.uniform(.15, .6), 1.))
    up /= np.linalg.norm(up)
    path = [(*(np.asarray(base)-up*.15), radius), (*(np.asarray(base)+up*length*.78), radius*1.05),
            (*(np.asarray(base)+up*length), .006)]
    sweep(g, path, CRYSTAL, 6, wobble=.06, rng=rng)


def alien_crystals(m, g, rng, k):
    """A low chitin ridge sprouting clusters of luminous crystal spikes."""
    top = wave(rng, .1)
    xs = np.linspace(0., BAY, 13)
    loft(m, xs, lambda x: [(-.12, -.15), (-.18, .22+top(x)), (-.42, .4+top(x)), (-.7, .3+top(x)), (-.85, -.15)],
         FLESH, 1.5, 1.)
    x = rng.uniform(.45, .8)
    while x < BAY-.45:
        for i in range(rng.integers(3, 6)):
            length = rng.uniform(.6, 1.2) if i else rng.uniform(1.3, 2.0)
            _crystal(g, rng, (x+rng.uniform(-.2, .2), rng.uniform(-.55, -.35), .25), length, rng.uniform(.05, .1))
        x += rng.uniform(1.0, 1.4)


def alien_crystals_cap(m, g, rng):
    """A great crystal cluster on a chitin mound."""
    bud(m, (.7, -.6, .05), (.75, .55, .4), FLESH, None, 12, 5, rough=.1, rng=rng)
    for i in range(7):
        _crystal(g, rng, (.7+rng.uniform(-.3, .3), rng.uniform(-.75, -.45), .3),
                 rng.uniform(2.2, 2.9) if i < 2 else rng.uniform(1., 1.8), rng.uniform(.1, .16))


# Library and gallery -----------------------------------------------------------------------------

KINDS = (("jungle", (("fence", "Holzpfahlzaun mit Lianen"), ("wall", "Bruchsteinmauer mit Moos und Farn"))),
         ("desert", (("adobe", "Lehmmauer mit Sandverwehung"), ("drums", "Ölfässer und Wellblech"))),
         ("ice", (("bank", "Schneewall mit Eisbrocken"), ("fence", "Holz-Schneezaun"))),
         ("lava", (("basalt", "Basaltsäulen mit Glut"), ("shield", "Hitzeschild mit Kühlrippen"))),
         ("alien", (("growth", "Gewachsene Wülste mit Leuchtporen"), ("crystals", "Kristallzacken"))))
ROW = 16.
SEQUENCE = (0, 1, 2, 1, 0, 2)


def build(world, kind, part, location):
    """Build one bay or cap and its glow role. Return the module objects."""
    role = f"{world}_{kind}_{part}"
    rng = np.random.default_rng(zlib.crc32(role.encode()))
    m, g = Module(), Module()
    builder = globals()[f"{world}_{kind}"+("_cap" if part == "cap" else "")]
    builder(m, g, rng) if part == "cap" else builder(m, g, rng, part-1)
    objects = [m.save(role, location)]
    if g.faces:
        objects.append(g.save(role+"_glow", location, glow=True))
    return objects


GROUNDS = {"jungle": (.16, .2, .08), "desert": (.62, .48, .3), "ice": (.82, .86, .92), "lava": (.08, .07, .07),
           "alien": (.16, .09, .2)}


def library():
    """Each world in a row: kind A in its bay order, both caps at the change, then kind B."""
    counts = {}
    for w, (world, kinds) in enumerate(KINDS):
        y = -w*ROW
        x = 0.
        for side, (kind, name) in enumerate(kinds):
            modules = {part: build(world, kind, part, (0, 0, 0)) for part in (1, 2, 3, "cap")}
            for part, objs in modules.items():
                counts[f"{world}_{kind}_{part}"] = sum(len(o.data.vertices) for o in objs)
            caps = modules["cap"]
            if side:
                # The exporter resets only the location: mirror a gallery copy, never the module.
                for obj in caps:
                    instance(obj, (x+1.4, y, 0), mirror=True)
                x += 1.4
            label(f"{world.title()} {'AB'[side]}: {name}", (x+(1 if side else 0), y-3.3, 2.))
            used = set()
            for part in SEQUENCE:
                for obj in modules[part+1]:
                    if part in used:
                        instance(obj, (x, y, 0))
                    else:
                        obj.location = (x, y, 0)
                used.add(part)
                x += BAY
            for obj in caps:
                obj.location = (x, y, 0)
            x += 1.4
        ground(f"{world}_verge", y-3.5, y, x+3, GROUNDS[world])
        ground(f"{world}_road", y, y+7, x+3, (.06, .06, .065))
        ground(f"{world}_line", y+.4, y+.55, x+3, (.85, .85, .8), z=-.01)
    return counts


bpy.ops.wm.read_factory_settings(use_empty=True)
COLLECTION = bpy.data.collections.new("Barrier modules")
GALLERY = bpy.data.collections.new("Gallery (not exported)")
for c in (COLLECTION, GALLERY):
    bpy.context.scene.collection.children.link(c)
use(ATLAS, COLLECTION, GALLERY)
atlas()
counts = library()
for role, count in counts.items():
    print(f"{role:24s} {count:6d} vertices")
lighting(GALLERY, (40, 22, 18), (radians(62), 0, radians(180)), (37, -32, 0), (0, -1, -.75), 80)
bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-barriers.blend")), compress=True)
