"""Reef life and diving equipment for build_runoff.py, in metres with Blender Z up."""
from math import cos, sin, pi, tau

import numpy as np

from blendkit import Atlas, bud, lathe, ramp, sweep, turn


# Four bands per tile. The marine sheet travels only with the Ocean KN5.
ORANGE, ROSE, GOLD, VIOLET = range(4)
IVORY, SHELL, LAGOON, MINT = range(4, 8)
REEF, PORES, INK, FOAM = range(8, 12)
HEMP, STEEL, RED, YELLOW = range(12, 16)


def atlas():
    """Paint the reef, pearlescent shells, glazed floats, twisted hemp and marine finishes."""
    sheet = Atlas(cols=2, seed=2816)
    y, x = np.mgrid[0:sheet.M, 0:sheet.M]/sheet.M
    u = x*4 % 1.
    palettes = (
        ((173, 35, 18), (255, 134, 43)), ((140, 16, 62), (255, 117, 132)),
        ((170, 72, 12), (255, 211, 82)), ((56, 23, 102), (187, 105, 229)),
        ((186, 152, 108), (255, 248, 212)), ((192, 88, 59), (255, 222, 189)),
        ((5, 65, 87), (52, 226, 212)), ((29, 151, 156), (154, 252, 208)),
        ((20, 44, 64), (82, 148, 135)), ((122, 34, 30), (255, 166, 57)),
        ((6, 14, 30), (56, 73, 84)), ((175, 201, 202), (252, 255, 248)),
        ((101, 57, 28), (241, 193, 111)), ((43, 62, 80), (189, 217, 229)),
        ((161, 17, 15), (255, 82, 21)), ((193, 100, 8), (255, 224, 29)))
    for tile in range(4):
        grain = sheet.rng.normal(0., .045, x.shape)
        flecks = sheet.noise(105, 118)
        soft = sheet.noise(13, 26)
        porous = .55+.12*soft+.1*flecks-.55*np.clip(2*(flecks-1.), 0, 1)
        if tile == 0:
            value = porous+.25*u
        elif tile == 1:
            rings = .09*np.cos(110*u+soft)
            glaze = .24+.64*np.sin(pi*u)+.2*np.sin(tau*(y*2+u*.3))
            value = np.where(x < .5, .52+.15*soft+rings+.26*u, glaze)
        elif tile == 2:
            value = np.where(x < .5, porous+.16*u, .55+.25*np.sin(tau*y*2))
        else:
            braid = .57+.23*np.cos(tau*(u*11+y*3))+.09*np.cos(tau*(u*44+y*12))
            paint = .7+.16*np.cos(tau*y*2)-.35*np.clip(flecks-1.6, 0, 1)
            value = np.where(x < .25, braid, paint)
        sheet.add(np.hstack([ramp(v, palettes[4*tile+i]) for i, v in enumerate(np.hsplit(value+grain, 4))]))
    sheet.pack("Ocean • reef, nacre, rope and enamel")
    return sheet


def band(colour):
    """UV rectangle for a colour with an inset against bleeding. Pure."""
    u = (colour % 4)/4
    return (u+.01, u+.24, .01, .99)


def bead(m, p, radii, colour, sides=8, rows=5, **kwargs):
    bud(m, p, radii, colour//4, sides=sides, rows=rows, rect=band(colour), **kwargs)


def tube(m, path, colour, sides=6):
    sweep(m, path, colour//4, sides, rect=band(colour))


def profile(m, p, rings, colour, sides=18, **kwargs):
    lathe(m, p, rings, colour//4, sides=sides, rect=band(colour), **kwargs)


def radial(angle):
    """Horizontal unit vector for angle. Pure."""
    return np.array([cos(angle), sin(angle), 0.])


def stars(m, g, rng, k):
    """Ochre stars with continuous five-lobed backs and rows of pale ossicles."""
    for j in range(2+k):
        a = tau*j/(2+k)
        centre = .32*radial(a)
        r = rng.uniform(.16, .25)
        h = .32*r
        phase = rng.uniform(0., tau)

        def lobes(t):
            return .36+.64*(.5+.5*cos(5*(t-phase)))**2.5

        rings = [(r*s, h*z) for s, z in ((.89, -.03), (.98, .04), (1., .17), (.96, .29),
                                            (.8, .48), (.58, .69), (.38, .82), (.2, .95), (.08, 1.))]
        profile(m, centre, rings, (ORANGE, VIOLET, GOLD, ROSE)[(j+k)%4], 60, shape=lobes)
        for i in range(5):
            arm = radial(phase+tau*i/5)
            for s, z in ((.19, .94), (.37, .82), (.56, .7), (.74, .55), (.88, .37)):
                p = centre+r*s*arm+[0., 0., h*z]
                bead(m, p, (r*.041, r*.041, r*.035), IVORY, 4, 2)


def scallops(m, g, rng, k):
    """Convex valves with a narrow hinge, flared ears, radial ribs and scalloped lips."""
    for j in range(3+k):
        a = tau*j/(3+k)
        p = .20*radial(a)
        radius = rng.uniform(.21, .29)
        rings = []
        # Six intervals across each rib retain the relief. Eleven rings keep even
        # a group of five valves in one 21,845-triangle KN5 batch.
        for t in np.linspace(.035, 1., 11):
            row = []
            for side in (1, -1):
                for b in np.linspace(-1., 1., 91)[::side]:
                    rib = cos(15*pi*b)
                    d = radius*t*(1.+.015*rib)
                    z = .012+.052*sin(pi*t)**.8+.006*t*rib
                    offset = d*radial(a+.98*b)+[0., 0., z if side==1 else -.004]
                    row.append(p+offset)
            rings.append(row)
        colour = (IVORY, SHELL, ROSE)[(j+k)%3]
        m.grid(rings, colour//4, rect=band(colour))
        bead(m, p, (.026, .085, .014), colour, rotation=turn(a), power=.38)


def rope(m, g, rng, k):
    """A laid mooring line with three strands, wound in a widening spiral."""
    # The strands rotate together around the centreline. Sample the outer turns
    # more often so the lay stays rounded all the way to the loose end.
    turns = 4+k
    # Space samples by strand length, not by angle. Five to six samples per twist
    # before spline subdivision leave room for all three strands in a single mesh.
    twists = np.linspace(0., 2*turns+.75*turns**2, 36*turns+1)
    t = (np.sqrt(4+3*twists)-2)/1.5
    r = .085+.068*t
    for j in range(3):
        path = []
        for a, radius, twist in zip(t, r, twists):
            roll = tau*(j/3+twist)
            p = (radius+.015*cos(roll))*radial(tau*a)
            path.append((p[0], p[1], .026+.015*sin(roll), .014))
        tube(m, path, HEMP, 4)


def plinth(m, rng):
    """Porous reef foothold and its outlying pebbles."""
    bead(m, (0., 0., .025), (.48, .41, .18), REEF, 15, 8, rough=.15, rng=rng)
    for a in np.arange(7)*tau/7:
        p = .43*radial(a)
        bead(m, p, (.15, .12, rng.uniform(.09, .2)), REEF, rough=.18, rng=rng)


def coral(m, g, rng, k):
    """Staghorn thicket with tapering forks and calcium-white growth tips."""
    plinth(m, rng)

    def branch(p, axis, size, depth):
        end = p+size*axis
        mid = p+size*(.52*axis+.14*radial(rng.uniform(0., tau)))
        r = .021+depth*.013
        tube(m, [(*p, r), (*mid, r*.88), (*end, r*.67)], (GOLD, ROSE, ORANGE)[k])
        if depth:
            for side in (-1, 1):
                fork = axis*.5+side*.52*radial(rng.uniform(0., tau))+[0., 0., .42]
                branch(end-.02*axis, fork, size*rng.uniform(.57, .81), depth-1)
        else:
            tube(m, [(*end, .015), (*(end+axis*.035), .012), (*(end+axis*.05), .004)], IVORY)

    for i in range(7+k):
        a = tau*i/(7+k)
        branch(.14*radial(a)+[0., 0., .095], .48*radial(a)+[0., 0., rng.uniform(.82, 1.28)],
               rng.uniform(.32, .43), 2)


def sponges(m, g, rng, k):
    """Colonies with rolled, undulating rims and deep hollow throats."""
    plinth(m, rng)
    for j in range(6+k):
        a = tau*j/(5+k)
        h = rng.uniform(.46, .95) if j else 1.1
        radius = rng.uniform(.095, .15)
        axis = radial(a) if j else np.zeros(3)
        rows = []
        for t, w in ((0., .65), (.18, .86), (.4, 1.), (.67, .92), (.84, .93), (.96, 1.05),
                     (.99, 1.04), (1., .94), (.99, .80), (.95, .75), (.8, .67), (.42, .61)):
            p = (.23+.2*t*t)*axis+[0., 0., .06+t*h]
            row = []
            for b in np.arange(48)*tau/48:
                lip = .024*t**3*sin(3*b+a)
                r = radius*w*(1+.05*sin(5*b+a)+.02*sin(11*b+3*t))
                row.append(p+r*radial(b)+[0., 0., lip])
            rows.append(row)
        colour = (PORES, VIOLET, GOLD)[k]
        m.grid(rows, colour//4, rect=band(colour))
        bead(m, p, (radius*.63, radius*.63, .02), INK)


def anemone(m, g, rng, k):
    """Concentric crowns of curling tentacles with luminous bulb tips."""
    plinth(m, rng)
    profile(m, (0., 0., .08), [(.18, 0.), (.15, .2), (.22, .31), (.34, .38), (.31, .42),
                               (.15, .4), (.06, .46), (.035, .4)], (ROSE, VIOLET, LAGOON)[k], 30,
            shape=lambda a: 1.+.04*sin(20*a))
    for j, count in enumerate((10, 15, 20)):
        for i in range(count):
            a = tau*(i+.33*j)/count
            h = rng.uniform(.24, .44)
            path = []
            for t in np.linspace(0., 1., 7):
                reach = .11+.091*j+(.04+.1*j)*t+.04*sin(tau*t+a)
                p = reach*radial(a+.19*t)+[0., 0., .46+h*t+.035*sin(4*t+i)]
                path.append((*p, .033-.014*t))
            tube(m, path, (ORANGE, LAGOON, VIOLET)[k], 5)
            bead(g, p, (.026, .026, .032), (GOLD, MINT, ROSE)[k], 5, 3)


def hoop(m, p, radius, thickness, colour, rotation=None):
    """Round lashing or lifting eye around p."""
    rot = np.eye(3) if rotation is None else rotation
    tube(m, [(*(p+rot @ (radius*radial(t))), thickness) for t in np.linspace(0., tau, 33)], colour)


def buoy(m, g, rng, k):
    """Painted navigation can with bumper, lifting eyes and a guarded beacon."""
    colour = (RED, YELLOW, LAGOON)[k]
    centre = np.zeros(3)
    profile(m, centre, [(.17, 0.), (.21, .025), (.245, .12), (.245, .24), (.23, .28),
                        (.13, .33), (.09, .68), (.105, .69), (.105, .73)], colour, 24)
    profile(m, centre, [(.124, .39), (.11, .52)], FOAM, 24)
    hoop(m, [0., 0., .19], .245, .019, INK)
    for s in (-1, 1):
        hoop(m, [s*.18, 0., .32], .044, .011, STEEL, turn(roll=pi/2))
    profile(g, centre, [(.068, .73), (.068, .84), (.057, .86)], (RED, GOLD, MINT)[k])
    for a in np.arange(6)*tau/6:
        p = .085*radial(a)
        tube(m, [(*p[:2], .72, .007), (*p[:2], .87, .007)], STEEL, 4)
    profile(m, centre, [(.1, .86), (.1, .875), (.082, .886), (.044, .896), (.008, .899)], INK)


def float_net(m, g, rng, k):
    """A glazed fishing float inside a diamond net, with knots on the crossings."""
    r = (.19, .24, .28)[k]
    p = np.array([0., 0., r])
    bead(m, p, (r, r, r), (LAGOON, MINT, VIOLET)[k], 20, 11)
    for j in range(8):
        for direction in (-1, 1):
            path = []
            # Three spline spans between knots, with a knot at every crossing.
            for i, t in enumerate(np.linspace(-1.25, 1.25, 22)):
                a = tau*j/8+direction*pi*i/24
                point = p+(r+.006)*(cos(t)*radial(a)+[0., 0., sin(t)])
                path.append((*point, .007))
                if direction==1 and i%3==0:
                    bead(m, point, (.013, .013, .014), HEMP, 4, 3)
            tube(m, path, HEMP, 4)
    hoop(m, [0., 0., 2*r], .061, .012, HEMP, turn(roll=pi/2))
    hoop(m, [0., 0., 1.95*r], .32*r, .013, HEMP)


def tank(m, g, rng, k):
    """Enamelled dive cylinder with a rubber boot, steel valve, handwheel and hose."""
    h = (.64, .75, .58)[k]
    centre = np.zeros(3)
    profile(m, centre, [(.09, .02), (.109, .08), (.109, h-.09), (.105, h-.055),
                        (.09, h-.03), (.065, h-.01), (.035, h)], (YELLOW, RED, FOAM)[k], 24)
    profile(m, centre, [(.105, 0.), (.116, .012), (.116, .083), (.111, .09)], INK)
    for z in (.16, h-.16):
        profile(m, centre, [(.11, z), (.115, z+.005), (.115, z+.045), (.11, z+.05)], INK)
        bead(m, (0., .115, z+.025), (.027, .009, .018), STEEL, power=.3)
    profile(m, centre, [(.035, h), (.035, h+.02), (.022, h+.025), (.022, h+.076)], STEEL)
    tube(m, [(-.055, 0., h+.06, .017), (.075, 0., h+.06, .017)], STEEL)
    profile(m, (.067, 0., h+.06), [(.039, 0.), (.039, .035)], INK, rotation=turn(pitch=pi/2),
            shape=lambda a: 1.+.12*sin(10*a))
    tube(m, [(-.04, 0., h+.06, .011), (-.11, 0., h+.057, .011), (-.16, 0., h+.03, .011),
             (-.19, 0., h-.04, .011), (-.2, .01, h*.65, .011), (-.18, .05, .29, .011),
             (-.13, .11, .23, .011), (-.055, .15, .20, .011), (.025, .15, .21, .011),
             (.095, .12, .26, .011), (.12, .06, .34, .011)], INK)
    bead(m, (.12, .06, .34), (.027, .027, .042), STEEL)


BUILDERS = {"stars": stars, "scallops": scallops, "rope": rope, "coral": coral, "sponges": sponges,
            "anemone": anemone, "buoy": buoy, "float": float_net, "tank": tank}
