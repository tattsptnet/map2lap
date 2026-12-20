"""What fills the Alpine pit boxes and stands around them, for build_alpine_pit.py: walls, benches and tools, wheels,
shelves, a compressor, oil drums, a car under its cover; flags, barrels of geraniums and benches at the piers; the crew's
stands on the pit wall; and the markings painted on the ground.

Coordinates are the pit village's: x along the lane, y up, z metres right of the race edge, so a box opens towards -z.
Materials are keys of songalpinepit.SURFACES and SOLID.
"""
from math import cos, pi, sin

import numpy as np

import alpine_kit as kit

X, Y, Z = np.eye(3)


def lathe(mesh, material, centre, axis, profile, sides=16, smooth=True):
    """The surface of profile ((radius, way along axis), ...) turned about axis, facing away from the axis when the way
    grows."""
    axis = kit.unit(axis)
    side = kit.unit(np.cross(axis, Y if abs(axis[1]) < .9 else X))
    other = np.cross(axis, side)
    c = np.asarray(centre, float)
    turns = [2.*pi*k/sides for k in range(sides+1)]
    ring = [cos(t)*side+sin(t)*other for t in turns]
    way = 0.
    for (r0, h0), (r1, h1) in zip(profile, profile[1:]):
        step = float(np.hypot(r1-r0, h1-h0))
        for k in range(sides):
            corners = [c+r0*ring[k]+h0*axis, c+r0*ring[k+1]+h0*axis, c+r1*ring[k+1]+h1*axis, c+r1*ring[k]+h1*axis]
            uv = [(way, turns[k]*r0), (way, turns[k+1]*r0), (way+step, turns[k+1]*r1), (way+step, turns[k]*r1)]
            keep = [0, 1, 2, 3] if min(r0, r1) > 1e-6 else [0, 2, 3] if r0 <= 1e-6 else [0, 1, 2]
            mesh.face(material, [corners[i] for i in keep], [uv[i] for i in keep], smooth=smooth)
        way += step


def wheel(mesh, centre, axis, rim="steel"):
    """A racing wheel of 66 cm: a tyre with its shoulders, a dished rim and five spokes, seen from +axis."""
    axis = kit.unit(axis)
    lathe(mesh, "rubber", centre, axis,
          [(.215, -.11), (.29, -.125), (.325, -.1), (.332, 0.), (.325, .1), (.29, .125), (.215, .11)], 20)
    lathe(mesh, rim, centre, axis, [(.222, .115), (.205, .105), (.19, -.06), (.19, -.1)], 20)
    lathe(mesh, "iron", centre, axis, [(.19, -.02), (0., -.02)], 20, smooth=False)
    c = np.asarray(centre, float)
    side = kit.unit(np.cross(axis, Y if abs(axis[1]) < .9 else X))
    for k in range(5):
        t = 2.*pi*k/5.+.3
        d = cos(t)*side+sin(t)*np.cross(axis, side)
        mesh.box(rim, c+d*.105+axis*.045, (.19, .045, .03), np.stack((d, np.cross(axis, d), axis)))
    lathe(mesh, rim, c, axis, [(.05, .04), (.05, .075), (0., .075)], 10, smooth=False)


def tyre_stack(mesh, x, z, count, rng, cover=False):
    """count wheels lying on one another, under a red and white cover or not."""
    for k in range(count):
        wheel(mesh, (x+rng.normal(0., .012), .125+.25*k, z+rng.normal(0., .012)), Y, "steel" if k % 2 else "paint")
    if cover:
        top = .25*count+.02
        for k, (a, b) in enumerate(zip(np.linspace(top, .3, 6), np.linspace(top, .3, 6)[1:])):
            lathe(mesh, "red" if k % 2 else "paint", (x, 0., z), Y, [(.352, b), (.35, a)], 18)
        lathe(mesh, "red", (x, 0., z), Y, [(.35, top), (.12, top+.03), (0., top+.035)], 18)


def tyre_rack(mesh, x, z, rng, columns=4):
    """Two tiers of wheels on an iron frame, their faces to the lane."""
    half = columns*.36
    for y in (.16, .98):
        for dz in (-.13, .13):
            mesh.box("iron", (x, y, z+dz), (2.*half, .05, .05))
        for k in range(columns):
            wheel(mesh, (x-half+.36+.72*k, y+.36, z), -Z, "steel" if (k+int(y)) % 2 else "gold")
    for dx in (-half, half):
        for dz in (-.2, .2):
            mesh.box("iron", (x+dx, .85, z+dz), (.05, 1.7, .05), grain=1)
        for y in (.16, .98, 1.68):
            mesh.box("iron", (x+dx, y, z), (.05, .05, .4))


def tools(mesh, x, y, z, rng, width=2.2):
    """A board of tools on the back wall: spanners in order of size, hammers, a saw and a coil of rope."""
    mesh.box("greywood", (x, y, z), (width, 1.05, .03), rng=rng)
    front = z-.03
    for k in range(9):
        length, at = .16+.026*k, x+width/2-.16-.105*k
        mesh.box("steel", (at, y+.4-length/2., front), (.022, length, .012), grain=1)
        for end in (0., -length):
            lathe(mesh, "steel", (at, y+.4+end, front+.008), -Z, [(.028, 0.), (.028, .014), (.012, .014)], 8, smooth=False)
    for k in range(3):
        at = x-.1-.18*k
        mesh.box("larch", (at, y+.2, front), (.028, .36, .022), grain=1, rng=rng)
        mesh.box("iron", (at, y+.39, front-.01), (.13-.02*k, .045, .045))
    mesh.face("steel", [(x-.75, y+.36, front), (x-.72, y+.2, front), (x-.98, y-.2, front), (x-1.02, y-.17, front)][::-1],
              [(0, 0), (.1, 0), (.1, .5), (0, .5)])
    mesh.box("larch", (x-.72, y+.32, front-.005), (.12, .16, .03), rng=rng)
    lathe(mesh, "canvas", (x+.3, y-.28, front), -Z, [(.17, 0.), (.19, .03), (.17, .06), (.1, .06), (.09, 0.)], 16)
    for k in range(5):
        mesh.box("red" if k % 2 else "yellow", (x-.35-.1*k, y-.28, front), (.03, .2, .025), grain=1)


def workbench(mesh, x, z, rng, width=2.6):
    """A larch bench with drawers and a vice, on it a red box of tools, an oil can, a lamp and a wheel hub."""
    mesh.box("larch", (x, .9, z), (width, .09, .8), grain=0, rng=rng)
    for dx in (-1, 1):
        for dz in (-1, 1):
            mesh.box("larch", (x+dx*(width/2-.08), .43, z+dz*.32), (.1, .86, .1), grain=1, rng=rng)
    mesh.box("larch", (x, .22, z), (width-.1, .05, .7), grain=0, rng=rng)
    for k in range(3):
        at = x-width/4+.02+.0*k
        mesh.box("green", (at, .75-.17*k, z-.02), (width/2-.2, .155, .72))
        mesh.box("brass", (at, .75-.17*k, z-.395), (.14, .025, .03))
    # The vice: base, two jaws and the spindle with its bar.
    vx = x+width/2-.35
    mesh.box("iron", (vx, .98, z-.22), (.16, .08, .2))
    for dz, depth in ((-.36, .05), (-.24, .12)):
        mesh.box("iron", (vx, 1.07, z+dz), (.18, .12, depth))
    mesh.log("steel", (vx, 1.04, z-.36), (vx, 1.04, z-.56), .016, 8)
    mesh.log("steel", (vx-.1, 1.04, z-.54), (vx+.1, 1.04, z-.54), .009, 6)
    mesh.box("red", (x-.2, 1.04, z+.1), (.48, .2, .24))
    mesh.box("steel", (x-.2, 1.17, z+.1), (.3, .03, .03))
    lathe(mesh, "brass", (x-.75, .945, z-.05), Y, [(.065, 0.), (.065, .13), (.015, .2), (.01, .33)], 10)
    for k in range(3):
        lathe(mesh, ("steel", "red", "yellow")[k], (x-1.05+.17*k, .945, z+.22), Y, [(.06, 0.), (.06, .2), (.03, .22), (.03, .25), (0., .25)], 10)
    wheelhub = (x+.35, .97, z-.1)
    lathe(mesh, "steel", wheelhub, Y, [(.14, -.02), (.14, .0), (.06, .02), (.06, .1), (0., .1)], 14, smooth=False)


def trolley(mesh, x, z, colour, rng):
    """A mechanic's cabinet on castors with six drawers, spanners left on its top."""
    mesh.box(colour, (x, .56, z), (.78, .8, .48))
    mesh.box("iron", (x, .97, z), (.82, .03, .52))
    for k in range(6):
        y = .24+.125*k
        mesh.box(colour, (x, y, z-.245), (.7, .105, .02))
        mesh.box("steel", (x, y+.035, z-.265), (.6, .018, .02))
    for dx in (-.32, .32):
        for dz in (-.18, .18):
            lathe(mesh, "rubber", (x+dx-.02, .07, z+dz), X, [(0., 0.), (.07, 0.), (.07, .04), (0., .04)], 10, smooth=False)
    mesh.log("steel", (x+.46, .86, z-.18), (x+.46, .86, z+.18), .014, 6)
    for k in range(4):
        t = rng.uniform(-.5, .5)
        mesh.box("steel", (x-.25+.16*k, .992, z+rng.uniform(-.08, .08)), (.022, .012, .22),
                 np.stack((np.array([cos(t), 0., sin(t)]), Y, np.array([-sin(t), 0., cos(t)]))))


def shelves(mesh, x, z, rng, width=2.3):
    """Larch shelves with canisters, crates, paint tins and folded cloths."""
    for dx in (-width/2, 0., width/2):
        mesh.box("larch", (x+dx, 1.1, z), (.05, 2.2, .46), grain=1, rng=rng)
    for level in range(4):
        y = .12+.62*level
        mesh.box("larch", (x, y, z), (width, .04, .46), grain=0, rng=rng)
        at = x-width/2+.12
        while at < x+width/2-.2:
            kind = rng.integers(0, 4)
            if abs(at-x) < .12:
                at += .12
                continue
            if kind == 0:
                w, h = .24, .34
                mesh.box(str(rng.choice(["green", "red", "iron"])), (at+w/2, y+.02+h/2, z-.02), (w-.03, h, .16))
                mesh.log("iron", (at+w/2-.05, y+h+.05, z-.02), (at+w/2+.05, y+h+.05, z-.02), .012, 6)
            elif kind == 1:
                w, h = .36, .26
                mesh.box("greywood", (at+w/2, y+.02+h/2, z-.02), (w-.03, h, .34), rng=rng)
                mesh.box("larch", (at+w/2, y+.02+h/2, z-.195), (w-.03, .05, .02), rng=rng)
            elif kind == 2:
                w, h = .2, .2
                for tier in range(rng.integers(1, 3)):
                    lathe(mesh, str(rng.choice(["steel", "paint", "blue", "yellow"])), (at+w/2, y+.02+tier*h, z-.04), Y,
                          [(.085, 0.), (.085, .18), (.07, .185), (0., .185)], 12)
            else:
                w = .34
                for tier in range(3):
                    mesh.box(("canvas", "blue", "canvas")[tier], (at+w/2, y+.05+.055*tier, z-.02), (w-.05, .05, .3))
            at += w+rng.uniform(.0, .08)


def compressor(mesh, x, z):
    """A red compressor on its tank, with motor, belt guard, gauge and a coil of yellow hose."""
    tank = [(0., -.6), (.16, -.57), (.24, -.48), (.25, -.4), (.25, .4), (.24, .48), (.16, .57), (0., .6)]
    lathe(mesh, "red", (x, .42, z), X, tank, 18)
    for dx in (-.4, .4):
        mesh.box("iron", (x+dx, .1, z), (.06, .2, .36))
    mesh.box("iron", (x, .69, z), (.8, .04, .34))
    lathe(mesh, "steel", (x-.28, .84, z), X, [(0., -.16), (.12, -.16), (.13, .12), (.08, .18), (0., .18)], 14)
    for k in range(4):
        mesh.box("iron", (x+.24, .78+.055*k, z), (.22, .03, .24))
    lathe(mesh, "iron", (x, .86, z-.16), -Z, [(.18, 0.), (.18, .06), (0., .07)], 18)
    lathe(mesh, "paint", (x+.42, .75, z-.12), -Z, [(.045, 0.), (.045, .03), (0., .03)], 12, smooth=False)
    for k in range(3):
        lathe(mesh, "yellow", (x+.85, .06+.035*k, z), Y, [(.2, -.016), (.232, 0.), (.2, .016), (.17, 0.), (.2, -.016)], 18)


def drums(mesh, x, z, rng):
    """Three oil drums and a pair of chained gas bottles."""
    for k, (dx, dz) in enumerate(((0., 0.), (.62, .04), (.3, -.52))):
        colour = ("blue", "red", "green")[k]
        rings = [(0., 0.), (.29, 0.), (.29, .28), (.3, .3), (.29, .32), (.29, .57), (.3, .59), (.29, .61), (.29, .88),
                 (.275, .88), (.275, .86), (0., .86)]
        lathe(mesh, colour, (x+dx, 0., z+dz), Y, rings, 18)
    for k in range(2):
        at = (x-.62-.26*k, 0., z+.1)
        lathe(mesh, "steel" if k else "yellow", at, Y, [(0., 0.), (.11, 0.), (.11, 1.2), (.08, 1.32), (.035, 1.38)], 14)
        lathe(mesh, "brass", at, Y, [(.035, 1.38), (.04, 1.46), (0., 1.48)], 8)
    mesh.box("iron", (x-.75, .95, z-.03), (.62, .025, .02))


def covered_car(mesh, x, z0, rng, colour="canvas"):
    """A coupe of 4.3 m asleep under a cloth, its nose to the lane at z0: the cloth lies on bonnet, roof and tail and
    falls in folds to the floor."""
    at = np.array([0., .12, .5, 1.2, 1.5, 2.1, 2.6, 3.1, 3.8, 4.2, 4.3])
    high = np.array([.42, .6, .74, .86, .96, 1.24, 1.27, 1.2, .96, .84, .5])
    wide = np.array([.62, .8, .9, .94, .95, .95, .96, .97, .95, .86, .7])
    stations = np.linspace(0., 4.3, 35)
    profile = np.array([(-1.06, 0.), (-1.04, .18), (-1., .42), (-.97, .62), (-.84, .82), (-.66, .94), (-.35, .99), (0., 1.),
                        (.35, .99), (.66, .94), (.84, .82), (.97, .62), (1., .42), (1.04, .18), (1.06, 0.)])
    phase = rng.uniform(0., 6., 3)
    rows = []
    for s in stations:
        h, w = np.interp(s, at, high), np.interp(s, at, wide)
        row = []
        for u, v in profile:
            # The roof is narrower than the body: the cloth leans in above the waist.
            lean = 1.-.24*np.clip((h*v-.8)/.45, 0., 1.)
            fold = .035*(1.-v)*(sin(9.*s+phase[0])+.6*sin(17.*s+phase[1]+3.*u))
            row.append(np.array((x+u*w*lean+np.sign(u)*fold, max(h*v, .02)+.012*sin(5.*s+4.*u+phase[2])*v, z0+s)))
        rows.append(row)
    for i in range(len(rows)-1):
        for k in range(len(profile)-1):
            corners = [rows[i][k], rows[i+1][k], rows[i+1][k+1], rows[i][k+1]]
            mesh.face(colour, corners, [(0, 0), (1, 0), (1, 1), (0, 1)], smooth=True)
    for row, back in ((rows[0], False), (rows[-1], True)):
        for k in range(len(profile)//2):
            quad = [row[k], row[k+1], row[-2-k], row[-1-k]]
            mesh.face(colour, quad[::-1] if back else quad, [(0, 0), (0, 1), (1, 1), (1, 0)])


def stripes(number):
    """The colours of a box's crew, top to bottom: Alpine lands and racing colours. Pure."""
    return (("red", "paint", "red"), ("paint", "green", "paint"), ("paint", "red"), ("blue", "yellow"), ("green", "paint"),
            ("yellow", "red"), ("blue", "paint", "blue"))[number % 7]


def cloth(mesh, corner, along, down, width, drop, colours, rng, wave=.05, cells=12):
    """A flag of horizontal stripes hanging from corner along one edge, in folds, both sides drawn."""
    along, down = kit.unit(along), kit.unit(down)
    out = np.cross(along, down)
    phase = rng.uniform(0., 6.)
    levels = np.linspace(0., 1., 2*len(colours)*2+1)

    def point(s, t):
        return (np.asarray(corner)+along*(s*width*(1.-.05*t))+down*(t*drop*(1.-.06*sin(pi*s)))
                + out*wave*t**.6*sin(7.*s+phase+1.5*t))
    for j in range(len(levels)-1):
        colour = colours[min(int(levels[j]*len(colours)+1e-6), len(colours)-1)]
        for i in range(cells):
            quad = [point(i/cells, levels[j]), point((i+1)/cells, levels[j]), point((i+1)/cells, levels[j+1]),
                    point(i/cells, levels[j+1])]
            uv = [(0, 0), (.1, 0), (.1, .1), (0, .1)]
            mesh.face(colour, quad, uv, smooth=True)
            # The back a hair behind the front, or Blender's weld makes one face of both.
            mesh.face(colour, [p-out*.004 for p in quad[::-1]], uv, smooth=True)


def flagpole(mesh, foot, number, rng):
    """A crew's flag on a pole that leans out over the lane."""
    foot = np.asarray(foot, float)
    tip = foot-Z*1.15+Y*1.35
    mesh.log("paint", foot, tip, .025, 8)
    mesh.blob("gold", tip+kit.unit(tip-foot)*.05, .055)
    a = foot+(tip-foot)*.97
    # The cloth hangs from the pole's upper part.
    cloth(mesh, a, foot-tip, -Y+Z*.02, 1.15, 1.35, stripes(number), rng, .07)


def barrel(mesh, x, z, rng):
    """Half a wine barrel full of geraniums."""
    lathe(mesh, "larch", (x, 0., z), Y, [(.27, 0.), (.33, .22), (.34, .42), (.29, .42), (.29, .36)], 18)
    for r, y in ((.301, .08), (.342, .33)):
        lathe(mesh, "iron", (x, y, z), Y, [(r, 0.), (r+.006, .045)], 18)
    lathe(mesh, "leaf", (x, .38, z), Y, [(.3, 0.), (.16, .1), (0., .14)], 12)
    for k in range(34):
        t, r = rng.uniform(0., 2.*pi), .33*rng.random()**.5
        p = np.array((x+r*cos(t), .5+.2*(1.-(r/.33)**2)+rng.uniform(-.03, .05), z+r*sin(t)))
        mesh.blob("leaf" if k % 3 == 0 else "geranium", p, rng.uniform(.04, .075), (1., .75, 1.), rng)


def milkcan(mesh, x, z):
    """A dented churn."""
    lathe(mesh, "steel", (x, 0., z), Y, [(.0, 0.), (.15, 0.), (.16, .05), (.16, .42), (.09, .54), (.09, .62), (.12, .64),
                                         (.12, .67), (0., .69)], 14)


def seat(mesh, x, z, rng):
    """A plank bench against the wall, its back to it."""
    mesh.box("larch", (x, .45, z), (1.25, .05, .34), grain=0, rng=rng)
    for dx in (-.5, .5):
        mesh.box("larch", (x+dx, .22, z), (.06, .44, .3), grain=1, rng=rng)


def extinguisher(mesh, x, z):
    """A fire extinguisher under its sign on a wall that faces -z."""
    lathe(mesh, "red", (x, .78, z-.1), Y, [(0., 0.), (.075, 0.), (.08, .03), (.08, .4), (.03, .47)], 14)
    lathe(mesh, "iron", (x, 1.25, z-.1), Y, [(.03, 0.), (.03, .06), (0., .07)], 8)
    mesh.box("iron", (x+.05, 1.3, z-.1), (.15, .02, .03))
    mesh.log("iron", (x+.02, 1.25, z-.12), (x+.1, .95, z-.18), .012, 6)
    mesh.box("red", (x, 1.62, z-.012), (.24, .24, .02))
    mesh.box("paint", (x, 1.62, z-.025), (.07, .14, .01))


def pier_side(mesh, px, front, k, rng):
    """What stands before pier k: barrels, stacks of tyres under covers, a bench with a churn. All within 85 cm of the
    pier, clear of the parked cars."""
    z = front-.45
    kind = k % 4
    if kind == 0:
        barrel(mesh, px-.28, z, rng)
        barrel(mesh, px+.46, z+.04, rng)
    elif kind == 1:
        tyre_stack(mesh, px-.1, z+.02, 4, rng, cover=True)
    elif kind == 2:
        seat(mesh, px-.1, z+.2, rng)
        milkcan(mesh, px+.8, z+.2)
    else:
        barrel(mesh, px+.3, z+.04, rng)
        tyre_stack(mesh, px-.42, z+.02, 2, rng)
    extinguisher(mesh, px+.42 if kind != 2 else px-.42, front)


def lamps(mesh, x, ceiling, z0, z1):
    """One wide workshop lamp over the middle of the box: two tubes under an iron tray on two rods."""
    z = (z0+z1)/2
    mesh.box("iron", (x, ceiling-.52, z), (.75, .05, 2.4))
    for dx in (-.2, .2):
        mesh.box("lamp", (x+dx, ceiling-.57, z), (.09, .06, 2.2))
    for dz in (-.8, .8):
        mesh.box("iron", (x, ceiling-.27, z+dz), (.02, .5, .02), grain=1)


def walls(mesh, x, half, high, z0, z1, rng):
    """The box's lining: limewash over a dado of green boards with a larch rail, on both sides and the back wall, which
    reaches into the stone piers so that no daylight shows at its edges."""
    dado = 1.25
    for side in (-1., 1.):
        at = x+side*(half-.02)
        a, b = (at, 0., z0), (at, 0., z1)
        if side > 0:
            a, b = b, a
        # Seen from inside: a run from a to b with its normal towards the middle of the box.
        for material, low, up, inset in (("plaster", dado, high, 0.), ("green", 0., dado, .02)):
            p = [np.array(a)+Y*low-X*side*inset, np.array(b)+Y*low-X*side*inset]
            mesh.quad(material, [p[1], p[0], p[0]+Y*(up-low), p[1]+Y*(up-low)], offset=rng.uniform(0., 30., 2),
                      grain=None if material == "plaster" else Y)
        mesh.box("larch", (at-side*.035, dado+.03, (z0+z1)/2), (.05, .09, z1-z0), grain=2, rng=rng)
    mesh.box("plaster", (x, (dado+high)/2, z1+.04), (2.*half+.3, high-dado, .08), rng=rng)
    mesh.box("green", (x, dado/2, z1+.03), (2.*half+.3, dado, .1), grain=1, rng=rng)
    mesh.box("larch", (x, dado+.03, z1-.035), (2.*half, .09, .05), grain=0, rng=rng)


def furnish(mesh, x, number, z1, rng):
    """One of four workshops along the back and side walls; the middle stays free for the crew, or holds a car under
    its cover. z1: the back wall."""
    kind = (number*3) % 4
    back = z1-.05
    if kind == 0:
        workbench(mesh, x-1.9, back-.42, rng)
        tools(mesh, x-1.9, 1.95, back-.0, rng)
        tyre_rack(mesh, x+1.9, back-.28, rng)
        trolley(mesh, x+.1, back-1.5, "red", rng)
    elif kind == 1:
        shelves(mesh, x-2.6, back-.26, rng)
        compressor(mesh, x+2.6, back-.4)
        tools(mesh, x+2.3, 2.05, back, rng)
        covered_car(mesh, x-.15, z1-6.2, rng, ("canvas", "blue", "canvas")[number % 3])
    elif kind == 2:
        tyre_rack(mesh, x-2.2, back-.28, rng)
        drums(mesh, x+2.9, back-.45, rng)
        workbench(mesh, x+.55, back-.42, rng, 2.)
        trolley(mesh, x-3.4, back-2.1, "blue", rng)
    else:
        workbench(mesh, x+2.1, back-.42, rng)
        tools(mesh, x+2.1, 1.95, back, rng)
        shelves(mesh, x-1.2, back-.26, rng, 1.9)
        tyre_stack(mesh, x-3.1, back-.5, 5, rng)
        tyre_stack(mesh, x-3.55, back-1.25, 3, rng)
        trolley(mesh, x+3.5, back-1.9, "red", rng)
    # The crew's colours hang where the wall is free, high enough to be seen from the lane.
    cloth(mesh, (x+.75, 3.75, back-.02), -X, -Y, 1.5, 1.25, stripes(number), rng, .025)


def number_board(mesh, x, y, z, number):
    """The box's number on a green board hung from the lintel by two chains, readable from the lane."""
    mesh.box("green", (x, y, z), (1.5, .62, .05))
    for dy in (-.31, .31):
        mesh.box("larch", (x, y+dy, z), (1.6, .05, .08))
    for dx in (-.6, .6):
        mesh.box("iron", (x+dx, y+.48, z), (.025, .34, .025), grain=1)
    kit.text(mesh, "paint", f"{number:02d}", (x, y-.2, z-.026), -X, Y, .4)


def flat(mesh, a, b, c, d, height=.02):
    """Paint on the ground over x a..b and z c..d."""
    mesh.quad("paint", [(a, height, d), (b, height, d), (b, height, c), (a, height, c)])


def markings(mesh, bays, pitch, stall, front):
    """White paint: a corner mark at each end of every car's place, the box's number on the floor behind the kerb, and
    BOX and the speed limit on the fast lane before the first box."""
    for k in range(bays):
        x = pitch*(k+.5-bays/2)
        for dx in (-1, 1):
            for dz in (-1, 1):
                ex, ez = x+dx*2.75, stall+dz*1.25
                flat(mesh, *sorted((ex, ex-dx*.7)), *sorted((ez, ez-dz*.1)))
                flat(mesh, *sorted((ex, ex-dx*.1)), *sorted((ez, ez-dz*.7)))
        kit.text(mesh, "paint", f"{k+1}", (x, .014, front+.55), -X, Z, .95)
    for label, at, size in (("BOX", -93., 2.2), ("80", -86., 2.4)):
        kit.text(mesh, "paint", label, (at, .014, 5.8), Z, X, size)


def stand(gable_roof_material="shingle"):
    """A crew's stand on the pit wall: x along it, y up, z across from the wall's middle towards the pit lane. A larch
    frame under a small shingle roof, a desk on the coping with three screens, two stools and a flag."""
    rng = np.random.default_rng(1937)
    mesh = kit.Mesh()
    for dx in (-1.4, 1.4):
        for z, high in ((-.22, 3.), (1.02, 2.7)):
            mesh.box("larch", (dx, (high+(1.04 if z < 0 else 0.))/2, z), (.11, high-(1.04 if z < 0 else 0.), .11), grain=1, rng=rng)
        mesh.box("larch", (dx, .5, .72), (.05, 1., .55), grain=1, rng=rng)
        mesh.beam("larch", (dx, 2.2, -.2), (dx-np.sign(dx)*.55, 2.86, -.2), .08, .08, rng=rng)
    for z, y in ((-.22, 3.), (1.02, 2.7)):
        mesh.box("larch", (0., y, z), (3.3, .13, .12), grain=0, rng=rng)
    top = [(-1.75, 3.2, -.62), (-1.75, 2.72, 1.4), (1.75, 2.72, 1.4), (1.75, 3.2, -.62)]
    mesh.quad(gable_roof_material, top, grain=X)
    mesh.quad("greywood", [(p[0], p[1]-.07, p[2]) for p in top[::-1]], grain=X)
    for z, y in ((-.64, 3.16), (1.42, 2.68)):
        mesh.box("larch", (0., y, z), (3.5, .16, .04), grain=0, rng=rng)
    for dx in (-1.75, 1.75):
        mesh.beam("larch", (dx, 3.17, -.62), (dx, 2.69, 1.4), .04, .16, rng=rng)
    # The desk lies on the coping; its back board keeps the spray of the race road off the screens.
    mesh.box("larch", (0., 1.1, .12), (2.7, .06, .72), grain=0, rng=rng)
    mesh.box("green", (0., 1.42, -.26), (2.7, .66, .04), grain=1, rng=rng)
    for k, dx in enumerate((-.85, 0., .85)):
        tilt = np.stack((X, kit.unit(Y-.22*Z), kit.unit(Z+.22*Y)))
        mesh.box("iron", (dx, 1.46, .0), (.66, .42, .05), tilt)
        mesh.box("screen", np.array((dx, 1.46, .0))+tilt[2]*.028, (.6, .36, .006), tilt)
        mesh.box("iron", (dx, 1.2, -.04), (.06, .16, .06), grain=1)
        mesh.box("iron", (dx, 1.14, .24), (.44, .02, .15))
    for dx in (-.6, .6):
        lathe(mesh, "red", (dx, .74, .8), Y, [(0., -.03), (.17, -.03), (.18, 0.), (.17, .04), (0., .05)], 14)
        mesh.log("steel", (dx, .05, .8), (dx, .72, .8), .03, 8)
        lathe(mesh, "iron", (dx, 0., .8), Y, [(.21, 0.), (.2, .03), (.04, .05)], 14)
    mesh.log("paint", (1.4, 2.7, 1.02), (1.4, 4.4, 1.02), .022, 8)
    cloth(mesh, (1.4, 4.35, 1.02), X, -Y, 1.1, .7, ("red", "paint", "red"), rng, .06)
    print(f"alpine_pitstand: {mesh.count()} corners", flush=True)
    return mesh
