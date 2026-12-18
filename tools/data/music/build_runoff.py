"""Rebuild the Route runoff props with blender -b -P tools/data/music/build_runoff.py.

Each prop stands at its own origin on the ground (Z = 0 is the gravel), Z is up and +Y faces the
road, as in the barrier library. Three classes per world:
  flat  - at most 12 cm high, no collision: cars drive over them.
  wall  - for the last metre in front of the barrier, where a car meets the boundary collider first.
  fly   - knocked away by a car (the animation is not part of this library).
Emissive parts carry their own role with a _glow suffix. The gallery shows each world's runoff in
front of its barrier kinds, linked from song-barriers.blend when that file exists.
"""
import sys
import zlib
from math import cos, sin, pi, tau, radians
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
import runoff_ocean  # noqa: E402
from blendkit import (Atlas, Module, bud, ground, label, lathe, lighting, loft, mix, ramp, sweep,  # noqa: E402
                      turn, use)

(LITTER, ROOT, BANANA, MOSSROCK, CLAY, PLANK, BAMBOO, BONE,
 CACTUS, RUBBER, PAINT, FLUID, SNOWICE, ROCK, MAGMA, ALIEN) = range(16)
ATLAS = Atlas(cols=4, size=512, gutter=16, seed=7713)
LOW, HIGH = (0., 1., 0., .48), (0., 1., .52, 1.)
# PAINT bands: cone orange, red, olive, rusty metal. ROCK bands: sandstone, granite, basalt, pumice.
# ALIEN bands: violet moss, spotted cap, pale stem, glow.
CONE, RED, OLIVE, METAL = range(4)
SANDSTONE, GRANITE, BASALT, PUMICE = range(4)
MOSS, CAP, STEM, GLOW = range(4)
TEAL = (.76, .86, 0., 1.)


def band(q):
    """One quarter of a tile along U. Pure."""
    return q/4+.01, (q+1)/4-.01, 0., 1.


def atlas():
    """Paint the sixteen runoff surfaces. U runs along a stem, leaf or profile, V across or around it."""
    noise, add = ATLAS.noise, ATLAS.add
    M = ATLAS.M
    y, x = np.mgrid[0:M, 0:M]/M
    grain = ATLAS.rng.standard_normal((M, M))
    q, xb = np.minimum((x*4).astype(int), 3), (x*4) % 1
    lower = y < .5

    # Leaf litter: overlapping blotches of brown, orange and olive with dark gaps.
    rgb = np.zeros((M, M, 3))+(40, 28, 16)
    palette = np.array([(122, 74, 34), (166, 98, 38), (98, 92, 40), (78, 50, 26)], float)
    for k in range(3):
        n = noise(16+7*k, 16+7*k)
        pick = palette[np.clip(((noise(5, 5)+1.5)*1.4).astype(int), 0, 3)]
        rgb = mix(rgb, pick*(.85+.15*n[..., None]), np.clip((n-.2)*5, 0, 1))
    add(rgb*(.92+.05*grain[..., None]))
    # Root and husk bark, redder than the barrier posts.
    furrow = np.exp(-abs(noise(26, 3))*7)
    value = .55+.2*noise(30, 4)+.12*noise(8, 8)+.05*grain-.38*furrow
    add(ramp(value, [(36, 20, 14), (96, 58, 38), (146, 104, 72)]))
    # Banana and fern leaf: pale midrib, fine cross veins, dried torn margins.
    rib = np.exp(-((y-.5)/.03)**2)
    veins = .5+.5*np.sin(tau*(64*x+.3*noise(4, 4)))
    dry = np.clip((abs(y-.5)-.38)*9+.4*noise(10, 30), 0, 1)
    value = .5+.08*noise(12, 12)+.08*veins+.3*rib+.03*grain
    rgb = ramp(value, [(18, 56, 20), (40, 110, 36), (96, 160, 58), (190, 210, 120)])
    add(mix(rgb, ramp(value, [(110, 90, 40), (170, 140, 70)]), dry))
    # Mossy rock.
    pits = np.exp(-abs(noise(18, 18))*14)
    value = .52+.18*noise(12, 12)+.12*noise(40, 40)+.07*grain-.22*pits
    rgb = ramp(value, [(54, 54, 50), (104, 100, 92), (150, 144, 132)])
    moss = np.clip((noise(6, 6)+.6*noise(20, 20)+.3*noise(60, 60)+1.3*(x-.55))*1.4, 0, 1)
    add(mix(rgb, ramp(value, [(40, 54, 24), (72, 90, 38), (104, 118, 60)]), moss))
    # Laterite clay: red with streaks and pores.
    pore = np.clip(noise(80, 80)-1.4, 0, 1)
    value = .55+.14*noise(8, 8)+.08*noise(3, 40)+.06*grain-.4*pore
    add(ramp(value, [(70, 38, 26), (124, 70, 44), (162, 108, 74)]))
    # Planks: four boards across V with dark gaps, grain along U and nail heads.
    plank, local = np.minimum((y*4).astype(int), 3), (y*4) % 1
    grainlines = np.sin(tau*(22*local+1.2*noise(3, 2)+.3*noise(20, 4)))
    nail = np.exp(-(((x % .5)-.06)**2+(local-.5)**2)/.0004)
    value = .55+.08*grainlines+.08*noise(40, 3)+.04*grain+.06*(plank % 2)-.5*(local < .05)
    add(ramp(value, [(60, 40, 22), (126, 90, 54), (176, 136, 88)])*(1-.6*nail[..., None]))
    # Bamboo, as on the barriers.
    edge = np.minimum(x, 1-x)
    value = .56+.16*noise(90, 2)+.1*noise(6, 3)+.03*grain-.42*np.exp(-(edge/.012)**2)
    add(ramp(value, [(48, 58, 20), (112, 132, 46), (176, 178, 92), (214, 200, 128)]))
    # Bone: ivory with hairline cracks and pits.
    crack = np.exp(-abs(noise(10, 10)+.3*noise(30, 30))*40)
    value = .62+.1*noise(8, 8)+.06*noise(40, 40)+.03*grain-.35*crack-.3*pore
    add(ramp(value, [(110, 96, 74), (196, 184, 152), (234, 226, 200)]))
    # Cactus: twelve ribs around, pale areoles on the ridges every tenth of the stem.
    ridge = np.cos(tau*12*y)
    areole = (abs((x*10) % 1-.5) < .06)*(ridge > .85)
    value = .5+.18*ridge+.08*noise(10, 10)+.03*grain
    add(mix(ramp(value, [(28, 62, 32), (58, 108, 54), (104, 150, 86)]), np.full((M, M, 3), 220.), areole))
    # Rubber: dark tread blocks with dust.
    blocks = ((x*40) % 1 < .55) ^ ((y*6) % 1 < .5)
    value = .35+.1*blocks+.06*noise(20, 20)+.03*grain
    rgb = ramp(value, [(14, 14, 16), (40, 40, 44), (70, 68, 66)])
    add(mix(rgb, np.full((M, M, 3), 120.), np.clip(noise(6, 6)-.6, 0, 1)))
    # Paint bands: reflective cone orange, chipped red, olive drab and rusty metal.
    stripe = ((xb > .42) & (xb < .55)) | ((xb > .68) & (xb < .8))
    paint = np.array([(232, 92, 22), (164, 32, 26), (86, 92, 52), (120, 64, 34)], float)[q]
    paint = np.where(((q == 0) & stripe)[..., None], 236., paint)
    chips = np.clip((noise(30, 30)+.5*noise(90, 90)-1.)*3, 0, 1)*(q > 0)
    rust = np.clip(noise(8, 8)+.5*noise(30, 30), 0, 1)*(q == 3)
    rgb = mix(paint*(.9+.06*grain[..., None]), np.full((M, M, 3), 140.), chips)
    add(mix(rgb, ramp(.5+.2*noise(30, 30), [(70, 34, 18), (140, 72, 32), (170, 104, 56)]), rust))
    # Fluids: oil with a thin rainbow sheen in the lower half, muddy water in the upper half.
    sheen = noise(6, 6)
    hue = np.stack([np.sin(tau*(sheen*1.5+o)) for o in (0., .33, .66)], -1)*.5+.5
    oil = 12+50*hue*np.clip(noise(4, 4)-.2, 0, 1)[..., None]
    water = ramp(.5+.2*noise(8, 8)+.25*np.clip(noise(3, 12), 0, 1), [(24, 34, 40), (56, 74, 84), (120, 140, 150)])
    add(np.where(lower[..., None], oil, water))
    # Snow below, ice above.
    streak = noise(70, 3)+.5*noise(20, 6)
    snow = ramp(.66+.08*noise(10, 10)+.06*noise(40, 40)+.07*streak,
                [(132, 150, 186), (196, 210, 232), (236, 242, 252), (252, 253, 255)])
    icecrack = np.exp(-abs(noise(8, 8))*24)+.5*np.exp(-abs(noise(20, 20))*30)
    ice = mix(ramp(.45+.2*noise(6, 6)+.08*noise(30, 30), [(40, 98, 140), (106, 170, 206), (180, 222, 240)]),
              np.full((M, M, 3), 245.), icecrack)
    add(np.where(lower[..., None], snow, ice))
    # Rock bands: layered sandstone, speckled granite, vesicular basalt, porous pumice.
    strata = np.sin(tau*(9*xb+.6*noise(3, 6)))
    speck = np.clip(grain*.8, -1.5, 1.5)
    vesicle = np.clip(noise(90, 90)-1.3, 0, 1)
    value = .5+.12*noise(12, 12)+.06*noise(40, 40)
    rgb = np.select([q[..., None] == k for k in range(4)], [
        ramp(value+.05*strata+.06*ATLAS.noise(30, 30), [(140, 92, 58), (190, 140, 96), (220, 182, 136)]),
        ramp(value+.18*speck, [(70, 70, 72), (132, 130, 128), (196, 194, 190)]),
        ramp(value-.4*vesicle, [(14, 14, 17), (40, 38, 42), (80, 76, 78)]),
        ramp(value-.5*vesicle+.05*grain, [(62, 60, 58), (104, 100, 96), (146, 142, 134)])])
    add(rgb)
    # Magma: a dark crust broken by narrow, white-hot cracks.
    cells = abs(noise(9, 9)+.45*noise(24, 24)+.15*noise(70, 70))
    value = .08+.95*np.exp(-cells*7.)+.04*grain
    add(ramp(value, [(18, 6, 5), (90, 18, 6), (230, 72, 10), (255, 160, 30), (255, 236, 150)]))
    # Alien bands: violet moss with teal specks, a teal cap with pale spots, a pale stem, glow.
    specks = np.clip(noise(120, 120)-1.2, 0, 1)
    spots = np.clip((noise(14, 14)-.7)*5, 0, 1)
    value = .5+.15*noise(10, 10)+.08*noise(40, 40)+.04*grain
    rgb = np.select([q[..., None] == k for k in range(4)], [
        ramp(value, [(36, 18, 58), (80, 40, 108), (132, 76, 150)])+specks[..., None]*(30, 170, 150),
        mix(ramp(value, [(16, 70, 84), (34, 132, 140), (70, 190, 180)]), np.full((M, M, 3), 226.), spots),
        ramp(value+.08*np.sin(tau*12*xb), [(120, 96, 140), (186, 164, 196), (226, 212, 230)]),
        ramp(value+.4*xb, [(30, 150, 160), (110, 236, 226), (230, 255, 250)])])
    add(rgb)
    return ATLAS.pack("Runoff • litter, rock, rubber, snow, magma and spores")


# Shared shapes -----------------------------------------------------------------------------------

def disc(m, centre, radius, thickness, tile, rng, rect=(0., 1., 0., 1.), jag=.25, sides=18):
    """An irregular flat slab lying on the ground: puddles, stains, crusts."""
    p = rng.uniform(0., tau, 2)
    lathe(m, centre, [(radius, 0.), (radius, thickness)], tile, None, sides, rect,
          lambda a: 1.+jag*(.6*sin(3*a+p[0])+.4*sin(5*a+p[1])))


def rock(m, rng, centre, radii, tile=ROCK, rect=band(GRANITE), power=.8, rough=.2, rows=6, sides=10):
    bud(m, centre, radii, tile, turn(rng.uniform(-pi, pi), rng.uniform(-.15, .15)), sides, rows, power, rough, rng,
        rect)


def ribbon(m, base, heading, length, width, lift, droop, tile, rect=(0., 1., 0., 1.), segments=7):
    """A flat leaf or frond: rises by lift, then falls by droop over its length."""
    direction = np.array((cos(heading), sin(heading), 0.))
    path = []
    for t in np.linspace(0., 1., segments):
        p = np.asarray(base)+direction*length*t+(0., 0., lift*sin(pi*t*.9)-droop*t*t)
        path.append((*p, width*(.35+sin(pi*min(t*1.15, 1.))*.65)+.005))
    sweep(m, path, tile, 4, flat=.08, rect=rect)


def tyre(m, centre, rotation, major=.3, minor=.11, sides=10):
    path = [tuple(np.asarray(centre)+rotation @ np.array((major*cos(a), major*sin(a), 0.)))+(minor,)
            for a in np.linspace(0., tau*.985, 28)]
    sweep(m, path, RUBBER, sides)


def cone(m, centre, height=.7):
    """A traffic cone on a square rubber base."""
    x, y, z = centre
    bud(m, (x, y, z+.015), (.2, .2, .022), RUBBER, None, 12, 4, power=.15)
    profile = [(.16, z+.03), (.15, z+.08)]+[(.15-.11*t, z+.08+(height-.1)*t) for t in (.33, .66, 1.)]
    lathe(m, (x, y, 0.), profile+[(.02, z+height)], PAINT, None, 14, band(CONE))


def drum(m, centre, rotation, colour=RED):
    profile = ((.28, 0.), (.29, .025), (.29, .29), (.302, .3), (.29, .31), (.29, .57), (.302, .58), (.29, .59),
               (.29, .855), (.28, .88))
    lathe(m, centre, profile, PAINT, rotation, 14, band(colour))


def crystal(m, rng, base, length, radius, tilt=.4):
    up = np.array((rng.uniform(-tilt, tilt), rng.uniform(-tilt, tilt), 1.))
    up /= np.linalg.norm(up)
    path = [(*(np.asarray(base)-up*.05), radius), (*(np.asarray(base)+up*length*.75), radius*1.05),
            (*(np.asarray(base)+up*length), .004)]
    sweep(m, path, ALIEN, 6, rect=band(GLOW), wobble=.06, rng=rng)


# Jungle ------------------------------------------------------------------------------------------

def jungle_leaves(m, g, rng, k):
    """A drift of fallen leaves on a low mound."""
    bud(m, (0., 0., -.02), (.85, .6, .07), LITTER, None, 14, 5, rough=.15, rng=rng)
    for _ in range(16):
        a, r = rng.uniform(0, tau), rng.uniform(0., .8)
        o = rng.uniform(0., .7)
        bud(m, (r*cos(a), .7*r*sin(a), .04+rng.uniform(0., .025)), (rng.uniform(.08, .14), .045, .006), LITTER,
            turn(rng.uniform(-pi, pi), rng.uniform(-.2, .2)), 6, 4, rect=(o, o+.3, o, o+.3))


def jungle_roots(m, g, rng, k):
    """Surface roots snaking over the ground from one buried stump."""
    bud(m, (0., 0., -.02), (.22, .2, .1), ROOT, None, 10, 4, rough=.2, rng=rng)
    for i in range(5):
        a = tau*i/5+rng.uniform(-.3, .3)
        path, p = [], np.zeros(3)
        for t in np.linspace(0., 1., 9):
            a += rng.uniform(-.35, .35)
            p = p+(cos(a)*.2, sin(a)*.16, 0.)
            path.append((p[0], p[1], .025+.02*sin(t*7+i), .065*(1-t)+.015))
        sweep(m, path, ROOT, 6, ulen=.8)


def jungle_puddle(m, g, rng, k):
    """A muddy puddle with a clay rim."""
    disc(m, (0., 0., -.005), 1.0, .018, CLAY, rng, jag=.3)
    disc(m, (0., 0., -.005), .8, .024, FLUID, rng, HIGH, jag=.3)


def jungle_bamboo(m, g, rng, k):
    """Three fallen bamboo culms, one of them snapped."""
    for i in range(3):
        a = rng.uniform(-.25, .25)
        length = rng.uniform(2.2, 3.) if i < 2 else 1.2
        r = rng.uniform(.04, .05)
        x0, y0 = rng.uniform(-.3, .3)-length/2*cos(a), (i-1)*.3-length/2*sin(a)
        sweep(m, [(x0+length*t*cos(a), y0+length*t*sin(a), r+.002, r) for t in np.linspace(0., 1., 6)], BAMBOO, 7,
              ulen=.38)


def jungle_ferns(m, g, rng, k):
    """A fern bush of arching fronds around a dark heart."""
    bud(m, (0., 0., .05), (.25, .22, .15), ROOT, None, 10, 5, rough=.2, rng=rng)
    for i in range(16):
        heading = tau*i/16+rng.uniform(-.15, .15)
        ribbon(m, (0., 0., .1), heading, rng.uniform(.7, 1.05), rng.uniform(.08, .12), rng.uniform(.45, .8),
               rng.uniform(.5, .9), BANANA, (0., 1., .2, .8))


def jungle_banana(m, g, rng, k):
    """A banana plant: a leaning pseudostem with broad drooping leaves."""
    lean = rng.uniform(-.08, .08, 2)
    top = np.array((lean[0]*1.8, lean[1]*1.8, 1.85))
    sweep(m, [(lean[0]*1.8*t, lean[1]*1.8*t, -.05+1.9*t, .14-.05*t) for t in np.linspace(0., 1., 6)], BANANA, 10,
          rect=(0., 1., 0., .25))
    for i in range(7):
        heading = tau*i/7+rng.uniform(-.2, .2)
        ribbon(m, top, heading, rng.uniform(1.4, 1.9), rng.uniform(.22, .3), rng.uniform(.3, .55),
               rng.uniform(.9, 1.4), BANANA, segments=9)


def jungle_boulder(m, g, rng, k):
    """A mossy boulder with up to three smaller stones."""
    a = rng.uniform(.6, 1.)
    rock(m, rng, (0., 0., .6*a*.6), (a, a*rng.uniform(.6, .85), a*rng.uniform(.55, .8)), MOSSROCK, (0., 1., 0., 1.),
         rng.uniform(.6, .9), .2, 8, 12)
    for _ in range(rng.integers(1, 4)):
        s = rng.uniform(.18, .35)
        rock(m, rng, (rng.choice((-1, 1))*rng.uniform(a+.1, a+.5), rng.uniform(-.1, .4), s*.4), (s, s*.85, s*.7),
             MOSSROCK, (0., 1., 0., 1.), .7, .25)


def jungle_termites(m, g, rng, k):
    """A termite mound of fused clay spires: one tall chimney or a ridge of lower ones."""
    w = rng.uniform(.6, .95)
    bud(m, (0., 0., .05), (w, w*.8, .3), CLAY, None, 14, 6, rough=.3, rng=rng)
    tall = rng.uniform(1.1, 2.2)
    spires = [(0., 0., tall, .3+.05*tall)]
    for _ in range(rng.integers(2, 6)):
        spires.append((rng.uniform(-w*.6, w*.6), rng.uniform(-w*.4, w*.4), tall*rng.uniform(.3, .75),
                       rng.uniform(.15, .26)))
    # Fused, knobbly chimneys: each one swells and pinches irregularly on the way up.
    for x, y, h, r in spires:
        path = [(x+.07*sin(t*5+x*9), y+.06*cos(t*4+y*7), -.05+h*t, r*(1-.8*t)*(1+.18*sin(t*13+x*5))+.03)
                for t in np.linspace(0., 1., 11)]
        sweep(m, path, CLAY, 11, wobble=.16, rng=rng)


def jungle_bundle(m, g, rng, k):
    """A tied bundle of bamboo poles standing on end."""
    for i in range(7):
        a, r = tau*i/6, .1 if i else 0.
        lean = rng.uniform(-.05, .05, 2)
        h = rng.uniform(1.1, 1.4)
        sweep(m, [(r*cos(a)+lean[0]*t, r*sin(a)+lean[1]*t, h*t, .045) for t in (0., .5, 1.)], BAMBOO, 7, ulen=.38)
    for z in (.3, .9):
        sweep(m, [(.17*cos(a), .17*sin(a), z, .018) for a in np.linspace(0., tau*.97, 14)], ROOT, 5)


def jungle_coconuts(m, g, rng, k):
    for _ in range(rng.integers(2, 5)):
        bud(m, (rng.uniform(-.25, .25), rng.uniform(-.2, .2), .13), (.14, .12, .13), ROOT,
            turn(rng.uniform(-pi, pi), rng.uniform(-.5, .5)), 10, 6, rough=.06, rng=rng)


def jungle_crate(m, g, rng, k):
    """One crate, a crate on a crate, or two side by side."""
    places = (((0., 0., 0.),), ((0., 0., 0.), (.05, -.03, .56)), ((-.35, 0., 0.), (.35, .05, 0.)))[k]
    for x, y, z in places:
        s, yaw = rng.uniform(.8, 1.1), rng.uniform(-.3, .3)
        bud(m, (x, y, z+.27*s), (.32*s, .32*s, .27*s), PLANK, turn(yaw), 12, 6, power=.07)
        r = turn(yaw)
        for sx in (-1, 1):
            for sy in (-1, 1):
                c = np.array((x, y, z+.27*s))+r @ np.array((sx*.3*s, sy*.3*s, 0.))
                bud(m, c, (.035, .035, .28*s), PLANK, r, 4, 4, power=.1, rect=(0., 1., .5, .75))


# Desert ------------------------------------------------------------------------------------------

def desert_oil(m, g, rng, k):
    disc(m, (0., 0., -.004), rng.uniform(.5, .85), .01, FLUID, rng, LOW, .4)
    for _ in range(rng.integers(1, 4)):
        a = rng.uniform(0., tau)
        disc(m, (.9*cos(a), .6*sin(a), -.004), rng.uniform(.15, .35), .01, FLUID, rng, LOW, .4)


def desert_scrap(m, g, rng, k):
    """A bent sheet of corrugated iron lying in the sand."""
    def profile(x):
        top = [(y, .02+.025*sin(tau*y/.16)+.06*(x/.65)**2) for y in np.linspace(-.42, .42, 22)]
        return top+[(y, z-.008) for y, z in top[::-1]]
    loft(m, np.linspace(-.65, .65, 9), profile, PAINT, None, None, band(METAL))


def desert_bones(m, g, rng, k):
    """A bleached cattle skull and scattered ribs."""
    bud(m, (0., 0., .055), (.12, .09, .055), BONE, None, 10, 6)
    bud(m, (.17, 0., .045), (.13, .055, .045), BONE, None, 8, 5)
    for s in (-1, 1):
        sweep(m, [(-.02, s*(.08+.22*t), .06+.04*sin(t*2.5), .025*(1-t)+.004) for t in np.linspace(0., 1., 6)], BONE, 6)
    for i in range(4):
        a = rng.uniform(-pi, pi)
        x0, y0 = rng.uniform(-.8, -.3), rng.uniform(-.4, .4)
        sweep(m, [(x0+.35*cos(a+t), y0+.35*sin(a+t), .02, .02) for t in np.linspace(0., 1.6, 7)], BONE, 5)


def desert_boulders(m, g, rng, k):
    """Wind-rounded sandstone: one block, a block with a neighbour, or a scatter."""
    for i in range((1, 2, 3)[k]):
        a = rng.uniform(.5, 1.)*(1. if i == 0 else .55)
        x = 0. if i == 0 else rng.choice((-1, 1))*rng.uniform(.9, 1.3)
        rock(m, rng, (x, rng.uniform(-.1, .3)*(i > 0), a*.42), (a, a*rng.uniform(.6, .8), a*rng.uniform(.5, .75)),
             ROCK, band(SANDSTONE), rng.uniform(.5, .8), .16, 8, 12)


def _arm(m, side, z0, out, rise):
    """One saguaro arm: out sideways from the trunk, then up."""
    path = [(side*out*sin(a), 0., z0+.15*sin(a), .14) for a in np.linspace(0., pi/2, 5)]
    path += [(side*out, 0., z0+.15+rise*j/3, .14) for j in (1, 2, 3)]+[(side*out, 0., z0+.18+rise, .04)]
    sweep(m, path, CACTUS, 10, ulen=.6)


def desert_cactus(m, g, rng, k):
    """Variant 0: a saguaro with two or three arms, 1: a young armless one, 2: a group of barrel cacti,
    3: a saguaro with a single arm. Each turned and of random height."""
    yaw = turn(rng.uniform(-pi, pi))
    if k != 2:
        h = rng.uniform(1.2, 1.8) if k == 1 else rng.uniform(2.2, 3.1)
        sweep(m, [(0., 0., -.05+h*t, .22-.03*t*t) for t in np.linspace(0., 1., 8)]+[(0., 0., h+.03, .05)], CACTUS,
              12, ulen=.6)
        if k == 0:
            # Two or three arms, alternating sides, set well clear of the trunk.
            side = rng.choice((-1, 1))
            for z0 in np.sort(rng.uniform(.8, h-1., rng.integers(2, 4))):
                _arm(m, side, z0, rng.uniform(.5, .7), rng.uniform(.5, h-z0-.15))
                side = -side
        if k == 3:
            z0 = rng.uniform(.9, h-1.1)
            _arm(m, rng.choice((-1, 1)), z0, rng.uniform(.5, .7), rng.uniform(.5, h-z0-.15))
    for _ in range((1, 1, 4, 1)[k]):
        s = rng.uniform(.16, .3)
        x, y = rng.uniform(-.5, .5, 2) if k == 2 else (.65, .35)
        bud(m, (x, y, s*.85), (s, s, s*rng.uniform(1., 1.4)), CACTUS, None, 12, 6)
    v = np.asarray(m.vertices)
    m.vertices[:] = map(tuple, v @ yaw.T)


def desert_wreck(m, g, rng, k):
    """A tyre leaning on its rim, a loose wheel rim and a bent exhaust with its silencer."""
    tilt = turn(0., radians(68))
    tyre(m, (0., 0., .3), tilt)
    lathe(m, (0., 0., .3), [(.21, -.07), (.2, -.03), (.06, 0.), (.2, .03), (.21, .07)], PAINT, tilt, 14, band(METAL))
    lathe(m, (.8, .2, .02), [(.2, 0.), (.21, .04), (.06, .06), (.2, .08), (.21, .12)], PAINT, None, 14, band(METAL))
    path = [(-.9+.6*t, .3*sin(t*2.5), .05+.25*t*t, .035) for t in np.linspace(0., 1., 7)]
    sweep(m, path, PAINT, 8, rect=band(METAL))
    bud(m, (-1.05, -.05, .1), (.22, .12, .1), PAINT, turn(.3), 10, 5, power=.5, rect=band(METAL))


def desert_drum(m, g, rng, k):
    """An oil drum toppled and half buried in a drift; each variant in another paint."""
    drum(m, (0., 0., .1), turn(rng.uniform(-pi, pi), radians(rng.uniform(60, 80))), (RED, OLIVE, METAL)[k])
    bud(m, (.15, .05, -.08), (rng.uniform(.6, .85), .55, rng.uniform(.2, .3)), ROCK, None, 12, 5, rough=.1, rng=rng,
        rect=band(SANDSTONE))


def desert_tumbleweed(m, g, rng, k):
    """A ball of dry, tangled twigs."""
    for i in range(26):
        axis = rng.normal(size=3)
        axis /= np.linalg.norm(axis)
        a = np.cross(axis, rng.normal(size=3))
        a /= np.linalg.norm(a)
        b = np.cross(axis, a)
        r = .42 if i < 18 else .28
        start = rng.uniform(0., tau)
        path = [(*((0., 0., .42)+r*(cos(t)*a+sin(t)*b)), .012) for t in np.linspace(start, start+rng.uniform(2., 4.), 9)]
        sweep(m, path, ROOT, 4)


def desert_cone(m, g, rng, k):
    """A cone; the third variant lies knocked over."""
    if k < 2:
        cone(m, (0., 0., 0.), (.7, .5)[k])
        return
    cone(m, (0., 0., 0.))
    v = np.asarray(m.vertices)
    m.vertices[:] = map(tuple, (v-(0., 0., .2)) @ turn(rng.uniform(-pi, pi), radians(74)).T+(0., 0., .2))


def desert_jerrycan(m, g, rng, k):
    paint = band((RED, OLIVE, METAL)[k])
    bud(m, (0., 0., .24), (.17, .065, .23), PAINT, None, 12, 7, power=.18, rect=paint)
    for x in (-.07, 0., .07):
        sweep(m, [(x, -.025, .46, .012), (x, -.025, .52, .012)], PAINT, 6, rect=paint)
    sweep(m, [(-.09, 0., .52, .014), (.09, 0., .52, .014)], PAINT, 6, rect=paint)
    sweep(m, [(.12, 0., .46, .025), (.15, 0., .53, .022)], PAINT, 8, rect=band(METAL))


def desert_tyres(m, g, rng, k):
    """Two, three or four tyres stacked; the top one slips off."""
    n = (2, 3, 4)[k]
    for j in range(n):
        slip = j == n-1 and rng.random() < .6
        tyre(m, (rng.uniform(-.05, .05)+.12*slip, rng.uniform(-.05, .05), .11+.22*j+.03*slip),
             turn(0., .25 if slip else 0.))


# Ice ---------------------------------------------------------------------------------------------

def ice_slabs(m, g, rng, k):
    for _ in range(3):
        bud(m, (rng.uniform(-.4, .4), rng.uniform(-.3, .3), .03), (rng.uniform(.35, .55), rng.uniform(.25, .4), .03),
            SNOWICE, turn(rng.uniform(-pi, pi), rng.uniform(-.1, .1), rng.uniform(-.1, .1)), 8, 4, power=.5,
            rough=.12, rng=rng, rect=HIGH)


def ice_puddle(m, g, rng, k):
    disc(m, (0., 0., -.005), 1.0, .014, SNOWICE, rng, LOW, .3)
    disc(m, (0., 0., -.005), .78, .02, SNOWICE, rng, HIGH, .3)


def ice_clods(m, g, rng, k):
    for _ in range(6):
        bud(m, (rng.uniform(-.8, .8), rng.uniform(-.5, .5), .02), (rng.uniform(.15, .3), rng.uniform(.12, .25),
            rng.uniform(.05, .08)), SNOWICE, turn(rng.uniform(-pi, pi)), 8, 4, rough=.2, rng=rng, rect=LOW)


def _chunk(m, rng, at, size):
    bud(m, at, size*rng.uniform(.7, 1.3, 3), SNOWICE, turn(*rng.uniform(-pi, pi, 3)), 6, 4, power=.95, rough=.18,
        rng=rng, rect=HIGH)


def ice_snowpile(m, g, rng, k):
    """Overlapping heaps of ploughed snow with ice chunks; never one dome."""
    w = rng.uniform(.8, 1.3)
    heaps = [(0., 0., w, w*.72, rng.uniform(.45, .75))]
    for _ in range(rng.integers(2, 5)):
        heaps.append((rng.uniform(-w, w)*.7, rng.uniform(-.1, .4), w*rng.uniform(.4, .7), w*rng.uniform(.35, .55),
                      rng.uniform(.3, .55)))
    for x, y, a, b, c in heaps:
        bud(m, (x, y, .02), (a, b, c), SNOWICE, turn(rng.uniform(-pi, pi)), 12, 6, rough=.25, rng=rng, rect=LOW)
    for _ in range(rng.integers(1, 5)):
        _chunk(m, rng, (rng.uniform(-w, w)*.8, rng.uniform(.2, .6), rng.uniform(.2, .55)), rng.uniform(.15, .3))


def ice_pole(m, g, rng, k):
    """An orange snow pole with a reflector, half drifted in and leaning."""
    h = rng.uniform(1.6, 2.1)
    lean = rng.uniform(-.12, .12, 2)
    top = (lean[0]*h, lean[1]*h, h)
    sweep(m, [(0., 0., -.1, .028), (*top, .025)], PAINT, 8, rect=band(CONE))
    bud(m, (top[0]*.9, top[1]*.9+.03, h*.9), (.03, .012, .06), PAINT, None, 6, 4, power=.3, rect=(.6/4, .66/4, .4, .6))
    w = rng.uniform(.35, .6)
    bud(m, (0., 0., -.05), (w, w*.8, rng.uniform(.18, .32)), SNOWICE, None, 10, 5, rough=.15, rng=rng, rect=LOW)


def ice_rock(m, g, rng, k):
    """A granite rock, or two, under a snow cap."""
    for i in range((1, 2, 1)[k]):
        a = rng.uniform(.55, .95)*(1. if i == 0 else .6)
        x = 0. if i == 0 else rng.choice((-1, 1))*(a+.7)
        c = a*rng.uniform(.6, .85)
        rock(m, rng, (x, 0., c*.6), (a, a*rng.uniform(.65, .9), c), ROCK, band(GRANITE), rng.uniform(.6, .85), .2, 7, 11)
        bud(m, (x+.05, -.05, c*1.5), (a*.8, a*.62, .16), SNOWICE, None, 10, 5, rough=.15, rng=rng, rect=LOW)


def ice_chunks(m, g, rng, k):
    for _ in range(rng.integers(2, 5)):
        s = rng.uniform(.14, .3)
        bud(m, (rng.uniform(-.4, .4), rng.uniform(-.3, .3), s*.7), (s, s*.85, s*.75), SNOWICE,
            turn(rng.uniform(-pi, pi)), 9, 6, rough=.25, rng=rng, rect=LOW)


def ice_icicles(m, g, rng, k):
    """A broken block of ice with spikes standing up from it."""
    bud(m, (0., 0., .12), (.35, .28, .15), SNOWICE, turn(rng.uniform(-pi, pi)), 8, 5, power=.6, rough=.15, rng=rng,
        rect=HIGH)
    for _ in range(6):
        x, y = rng.uniform(-.22, .22), rng.uniform(-.16, .16)
        h = rng.uniform(.3, .8)
        sweep(m, [(x, y, .15, rng.uniform(.035, .06)), (x+rng.uniform(-.1, .1), y+rng.uniform(-.1, .1), .15+h, .004)],
              SNOWICE, 6, rect=HIGH)


def ice_cone(m, g, rng, k):
    cone(m, (0., 0., 0.))
    bud(m, (0., 0., .7), (.05, .05, .03), SNOWICE, None, 8, 4, rect=LOW)
    bud(m, (0., 0., 0.), (.3, .28, .07), SNOWICE, None, 12, 4, rough=.2, rng=rng, rect=LOW)


# Lava --------------------------------------------------------------------------------------------

def _crack(g, rng, start, heading, length, z, width=.05):
    path, p = [], np.asarray(start, float)
    for t in np.linspace(0., 1., 8):
        heading += rng.uniform(-.5, .5)
        path.append((p[0], p[1], z, width*(1-.6*t)+.008))
        p = p+(cos(heading)*length/7, sin(heading)*length/7)
    sweep(g, path, MAGMA, 4, flat=.25)


def lava_crack(m, g, rng, k):
    """A crust of basalt split by a glowing, branching crack."""
    disc(m, (0., 0., -.01), .95, .05, ROCK, rng, band(BASALT), .15, 24)
    _crack(g, rng, (-.8, 0.), rng.uniform(-.3, .3), 1.6, .042, .06)
    _crack(g, rng, (0., 0.), rng.uniform(1., 2.), .6, .042)


def lava_slag(m, g, rng, k):
    for _ in range(5):
        bud(m, (rng.uniform(-.6, .6), rng.uniform(-.4, .4), .02), (rng.uniform(.2, .35), rng.uniform(.15, .28),
            rng.uniform(.04, .07)), ROCK, turn(rng.uniform(-pi, pi)), 9, 4, rough=.3, rng=rng, rect=band(BASALT))
    for _ in range(4):
        bud(g, (rng.uniform(-.5, .5), rng.uniform(-.35, .35), .05), (.04, .035, .02), MAGMA, None, 6, 4)


def lava_ash(m, g, rng, k):
    bud(m, (0., 0., -.02), (.95, .7, .09), ROCK, None, 14, 5, rough=.12, rng=rng, rect=band(PUMICE))
    for _ in range(3):
        bud(m, (rng.uniform(-.9, .9), rng.uniform(-.6, .6), -.01), (.25, .2, .05), ROCK, None, 10, 4, rough=.2,
            rng=rng, rect=band(PUMICE))


def lava_boulder(m, g, rng, k):
    """A split basalt boulder glowing in its cleft."""
    a, gap = rng.uniform(.75, 1.25), rng.uniform(.2, .3)
    for side in (-1, 1):
        bud(m, (side*gap*a, 0., .4*a), (.38*a*rng.uniform(.8, 1.2), .62*a, .55*a*rng.uniform(.8, 1.2)), ROCK,
            turn(side*rng.uniform(.05, .2)), 7, 6, power=.85, rough=.22, rng=rng, rect=band(BASALT))
    g.grid([[(x, y*a, z*a) for y, z in ((-.45, .05), (.45, .05), (.4, .75), (-.4, .75))] for x in (-.04, .04)],
           MAGMA, None, None)
    v = np.asarray(m.vertices+g.vertices)
    yaw = turn(rng.uniform(-pi, pi))
    m.vertices[:], g.vertices[:] = map(tuple, v[:len(m.vertices)] @ yaw.T), map(tuple, v[len(m.vertices):] @ yaw.T)


def lava_vent(m, g, rng, k):
    """A small cinder cone with glowing heat in its crater."""
    a, h = rng.uniform(.75, 1.2), rng.uniform(.7, 1.3)
    p = rng.uniform(0., tau, 2)
    lathe(m, (0., 0., 0.), [(.95*a, -.05), (.75*a, .22*h), (.4*a, .62*h), (.26*a, .7*h), (.2*a, .56*h),
                            (.12*a, .48*h)], ROCK, None, 16, band(BASALT),
          lambda t: 1.+.1*sin(3*t+p[0])+.06*sin(7*t+p[1]))
    lathe(g, (0., 0., 0.), [(.2*a, .47*h), (.2*a, .53*h)], MAGMA, None, 12)


def lava_tongue(m, g, rng, k):
    """A frozen ropy lava flow over a faint glow."""
    disc(g, (0., 0., -.02), .7, .03, MAGMA, rng, jag=.4)
    for i in range(5):
        y0 = (i-2)*.22+rng.uniform(-.05, .05)
        r = rng.uniform(.12, .2)
        path = [(-1.2+2.4*t, y0+.12*sin(t*5+i), r*.75, r*(1-.3*t)) for t in np.linspace(0., 1., 9)]
        sweep(m, path, ROCK, 8, ulen=.8, rect=band(BASALT), wobble=.1, rng=rng)


def lava_pumice(m, g, rng, k):
    for _ in range(4):
        s = rng.uniform(.12, .22)
        rock(m, rng, (rng.uniform(-.35, .35), rng.uniform(-.25, .25), s*.6), (s, s*.8, s*.7), ROCK, band(PUMICE),
             .8, .3)


def lava_ember(m, g, rng, k):
    """Glowing ember stones."""
    for _ in range(rng.integers(1, 4)):
        s = rng.uniform(.1, .24)
        bud(g, (rng.uniform(-.3, .3), rng.uniform(-.2, .2), s*.75), (s, s*.9, s*.8), MAGMA, turn(rng.uniform(-pi, pi)),
            9, 6, power=.85, rough=.25, rng=rng)


# Alien -------------------------------------------------------------------------------------------

def alien_moss(m, g, rng, k):
    bud(m, (0., 0., -.02), (.95, .7, .07), ALIEN, None, 14, 5, rough=.15, rng=rng, rect=band(MOSS))
    for _ in range(14):
        a, r = rng.uniform(0, tau), rng.uniform(0., .8)
        s = rng.uniform(.03, .05)
        bud(g, (r*cos(a), .7*r*sin(a), .045), (s, s, s*.6), ALIEN, None, 8, 4, rect=TEAL)


def alien_shards(m, g, rng, k):
    """Crystal shards half sunk in the ground."""
    for _ in range(6):
        base = (rng.uniform(-.5, .5), rng.uniform(-.35, .35), 0.)
        heading = rng.uniform(-pi, pi)
        length = rng.uniform(.18, .35)
        tip = np.asarray(base)+length*np.array((cos(heading)*.94, sin(heading)*.94, .3))
        sweep(g, [(*base, .035), (*(np.asarray(base)*.3+tip*.7), .038), (*tip, .004)], ALIEN, 5, rect=TEAL)


def alien_mushrooms(m, g, rng, k):
    """A group of tall mushrooms with glowing gills."""
    tall = rng.uniform(.9, 1.7)
    group = [(0., 0., tall)]+[(rng.uniform(-.5, .5), rng.uniform(-.4, .45), tall*rng.uniform(.25, .7))
                              for _ in range(rng.integers(1, 6))]
    for x, y, h in group:
        r = h*rng.uniform(.26, .38)
        bend = rng.uniform(-.12, .12, 2)
        sweep(m, [(x+bend[0]*t*t, y+bend[1]*t*t, -.03+h*t, r*.22*(1.15-.3*t)) for t in np.linspace(0., 1., 6)],
              ALIEN, 8, rect=band(STEM))
        top = (x+bend[0], y+bend[1], h)
        lathe(m, top, [(r*1.02, -.05), (r, -.02), (r*.9, .07*h), (r*.6, .14*h), (.02, .17*h)], ALIEN, None, 16,
              band(CAP))
        lathe(g, top, [(r*.92, -.055), (r*.3, -.035)], ALIEN, None, 16, band(GLOW))


def alien_pods(m, g, rng, k):
    """Glowing spore pods on short stalks."""
    bud(m, (0., 0., -.02), (.6, .5, .12), ALIEN, None, 12, 5, rough=.2, rng=rng, rect=band(MOSS))
    for i in range(4):
        a = tau*i/4+rng.uniform(-.3, .3)
        base = np.array((.28*cos(a), .22*sin(a), .05))
        h = rng.uniform(.25, .55)
        tip = base+(rng.uniform(-.1, .1), rng.uniform(-.1, .1), h)
        sweep(m, [(*base, .035), (*tip, .03)], ALIEN, 6, rect=band(STEM))
        s = rng.uniform(.12, .18)
        bud(g, tip+(0., 0., s*1.1), (s, s, s*1.4), ALIEN, None, 10, 6, rect=TEAL)


def alien_ribs(m, g, rng, k):
    """Giant ribs arching out of the ground beside a buried spine."""
    n = rng.integers(2, 5)
    for i in range(n):
        x0 = (i-(n-1)/2)*.55
        h = rng.uniform(.9, 1.7)
        path = [(x0+.1*sin(t*3), .55*cos(t*pi*.8), h*sin(t*pi*.8), .08*(1-.6*t)+.02) for t in np.linspace(0., 1., 9)]
        sweep(m, path, BONE, 8)
    for i in range(n+2):
        bud(m, ((i-(n+1)/2)*.3, .6, .04), (.12, .1, .08), BONE, None, 8, 5, rough=.1, rng=rng)


def alien_bubbles(m, g, rng, k):
    sweep(m, [(0., 0., -.02, .04), (0., 0., .25, .03)], ALIEN, 6, rect=band(STEM))
    for i in range(rng.integers(2, 5)):
        s = rng.uniform(.14, .22) if i == 0 else rng.uniform(.08, .14)
        bud(g, (rng.uniform(-.2, .2)*(i > 0), rng.uniform(-.15, .15)*(i > 0), .25+s*rng.uniform(.8, 1.1)),
            (s, s, s*.9), ALIEN, None, 12, 7, rect=TEAL)


def alien_crystal(m, g, rng, k):
    bud(m, (0., 0., .03), (.22, .18, .1), ALIEN, None, 10, 4, rough=.2, rng=rng, rect=band(STEM))
    for i in range(5):
        crystal(g, rng, (rng.uniform(-.1, .1), rng.uniform(-.08, .08), .08), rng.uniform(.3, .7) if i else .8,
                rng.uniform(.04, .07))


# Library and gallery -----------------------------------------------------------------------------

PROPS = {
    "jungle": {"flat": ("leaves", "roots", "puddle", "bamboo"), "wall": ("ferns", "banana", "boulder", "termites"),
               "fly": ("bundle", "coconuts", "crate")},
    "desert": {"flat": ("oil", "scrap", "bones"), "wall": ("boulders", "cactus", "wreck", "drum"),
               "fly": ("tumbleweed", "cone", "jerrycan", "tyres")},
    "ice": {"flat": ("slabs", "puddle", "clods"), "wall": ("snowpile", "pole", "rock"),
            "fly": ("chunks", "icicles", "cone")},
    "lava": {"flat": ("crack", "slag", "ash"), "wall": ("boulder", "vent", "tongue"), "fly": ("pumice", "ember")},
    "alien": {"flat": ("moss", "shards"), "wall": ("mushrooms", "pods", "ribs"), "fly": ("bubbles", "crystal")},
    "ocean": {"flat": ("stars", "scallops", "rope"), "wall": ("coral", "sponges", "anemone"),
              "fly": ("buoy", "float", "tank")},
}
CLASSES = {"flat": "Flach (drüberfahren)", "wall": "An der Wand", "fly": "Wegfliegend"}
# Gallery depth: the barrier stands at Y = 0, then 7 m of runoff, the shoulder and the road.
PLACE_Y = {"flat": 3.8, "wall": 1.05, "fly": 3.}
BARRIERS = {"jungle": ("fence", "wall"), "desert": ("adobe", "drums"), "ice": ("bank", "fence"),
            "lava": ("basalt", "shield"), "alien": ("growth", "crystals")}
GROUNDS = {"jungle": (.2, .14, .08), "desert": (.62, .48, .3), "ice": (.82, .86, .92), "lava": (.1, .09, .09),
           "alien": (.18, .1, .22), "ocean": (.12, .29, .33)}
ROW, VARIANTS, SPACING, GAP = 22., 3, 2.6, 1.6
# Props with more variants than VARIANTS.
MORE = {"desert_cactus": 4}
# Grown things that may be turned and stretched freely; the rest keep their made shape.
MADE = {"jungle_bundle", "jungle_crate", "desert_scrap", "desert_wreck", "desert_drum", "desert_cone",
        "desert_jerrycan", "desert_tyres", "ice_pole", "ice_cone", "ocean_rope", "ocean_buoy",
        "ocean_float", "ocean_tank"}
# The tallest a flat prop may stand, so cars drive over it.
FLAT_TOP = .12


def stretch(modules, rng, flat):
    """Turn modules together about Z and stretch them by up to a quarter; flat ones never grow taller."""
    r = turn(rng.uniform(-pi, pi))
    scale = np.array((*rng.uniform(.8, 1.25, 2), rng.uniform(.8, 1. if flat else 1.25)))
    for mod in modules:
        if mod.vertices:
            mod.vertices[:] = map(tuple, (np.asarray(mod.vertices)*scale) @ r.T)


def build(world, name, k, kind, location):
    """Build variant k of one prop and its glow role. Return the module objects."""
    base = f"{world}_{name}"
    role = f"{base}_{k+1}"
    rng = np.random.default_rng(zlib.crc32(role.encode()))
    m, g = Module(), Module()
    builder = runoff_ocean.BUILDERS[name] if world == "ocean" else globals()[base]
    builder(m, g, rng, k)
    if base not in MADE:
        stretch((m, g), rng, kind == "flat")
    # Embers and shards are all glow: they have no body role.
    objects = [m.save(role, location)] if m.faces else []
    if g.faces:
        objects.append(g.save(role+"_glow", location, glow=True))
    # Export the same placement rules on both materials, including glow-only props.
    for obj in objects:
        obj.active_material["runoff"] = kind
        obj.active_material["made"] = base in MADE
    return objects


def barrier_backdrop(gallery, world, y, length):
    """Stand bays of both barrier kinds behind the runoff, linked from the barrier library."""
    path = Path(__file__).with_name("song-barriers.blend")
    if world not in BARRIERS or not path.exists():
        return
    names = [f"{world}_{kind}_{k}{glow}" for kind in BARRIERS[world] for k in (1, 2, 3) for glow in ("", "_glow")]
    with bpy.data.libraries.load(str(path), link=True, relative=True) as (source, target):
        target.objects = [n for n in names if n in source.objects]
    linked = {obj.name: obj for obj in target.objects if obj is not None}
    bays = int(np.ceil(length/6.))
    for b in range(bays):
        kind = BARRIERS[world][int(b >= bays/2)]
        for glow in ("", "_glow"):
            source = linked.get(f"{world}_{kind}_{b % 3+1}{glow}")
            if source is not None:
                copy = bpy.data.objects.new(f"{source.name} gallery", source.data)
                copy.location = (b*6., y, 0.)
                gallery.objects.link(copy)


def library(gallery):
    """One row per world: flat props mid-runoff, wall props at the barrier, flying props between."""
    counts = {}
    marine = runoff_ocean.atlas()
    for w, (world, classes) in enumerate(PROPS.items()):
        use(marine if world == "ocean" else ATLAS, COLLECTION, gallery, detail=2)
        y = -w*ROW
        x = 1.5
        for kind, names in classes.items():
            label(CLASSES[kind], (x-1., y-2.2, 2.6), .55)
            for name in names:
                for k in range(MORE.get(f"{world}_{name}", VARIANTS)):
                    objs = build(world, name, k, kind, (x, y+PLACE_Y[kind], 0.))
                    counts[f"{world}_{name}_{k+1}"] = (sum(len(o.data.vertices) for o in objs),
                                                       max((v.co.z for o in objs for v in o.data.vertices), default=-1.))
                    x += SPACING
                x += GAP
            x += 1.5
        label(world.title(), (-1., y-3.2, 3.4), 1.)
        barrier_backdrop(gallery, world, y, x)
        ground(f"{world}_beyond", y-4., y, x+2, tuple(c*.7 for c in GROUNDS[world]))
        ground(f"{world}_runoff", y, y+7., x+2, GROUNDS[world])
        ground(f"{world}_shoulder", y+7., y+8.8, x+2, (.2, .2, .21), z=-.015)
        ground(f"{world}_road", y+8.8, y+15., x+2, (.06, .06, .065))
    return counts


bpy.ops.wm.read_factory_settings(use_empty=True)
COLLECTION = bpy.data.collections.new("Runoff props")
GALLERY = bpy.data.collections.new("Gallery (not exported)")
for c in (COLLECTION, GALLERY):
    bpy.context.scene.collection.children.link(c)
atlas()
counts = library(GALLERY)
for role, (count, top) in counts.items():
    print(f"{role:24s} {count:6d} vertices  {top:5.2f} m")
lighting(GALLERY, (22, 30, 22), (radians(58), 0, radians(180)), (22, -40, 0), (0, -1, -.8), 90)
bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-runoff.blend")), compress=True)
