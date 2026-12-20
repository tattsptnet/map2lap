"""Build the Alpine pass's village church, mountain inn, haymaking, sheep and what flies above it all:
blender -b -P tools/data/music/build_alpine_village.py [-- [--preview DIR] [parts ...]]

Parts (default all), each written to assets/music/alpine_<name>.glb in glTF axes, metres, fronts towards -z:

- church: a limed village church with a steep shingle roof, a clock tower under a tall spire and a walled churchyard.
- inn: a three-storey mountain inn with painted sign, balconies and a sun terrace with tables and parasols.
- haystack: hay dried on a wooden rack, as farmers stack it on steep meadows. beehouse: a bee house of painted hives.
- tractor: an old tractor with a trailer of hay.
- sheep, sheepgraze, lamb: woolly ones, modelled like build_alpine_life's cows as a distance field; the wool's light and
  shade is painted into alpine_<name>_wool.jpg.
- glider: a paraglider with its pilot. balloon: a hot-air balloon. buzzard: a soaring buzzard.

Materials are songalpinepit.SURFACES and SOLID; UVs are metres along each face.
"""
from math import cos, pi, sin
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpine_kit as kit  # noqa: E402
import build_alpine_life as life  # noqa: E402
from alpine_boxes import cloth, lathe  # noqa: E402
from alpine_kit import Mesh  # noqa: E402
from build_alpine_farm import DEEP, balcony, shell, turned  # noqa: E402
from build_alpine_pit import MUSIC, X, Y, Z, clock, flower_box, gable_roof, preview, reset, window  # noqa: E402


def steep_roof(mesh, x0, x1, half, eave, ridge, rng, over=.5):
    """A steep shingle roof along x from eave height eave at z = +-half up to ridge, with boarded eaves and verges."""
    slope = (ridge-eave)/half
    z, low = half+over, eave-over*slope
    for side in (-1, 1):
        top = [(x0-over, ridge+.12, 0.), (x1+over, ridge+.12, 0.), (x1+over, low+.12, side*z), (x0-over, low+.12, side*z)]
        mesh.quad("shingle", top if side < 0 else [top[0], top[3], top[2], top[1]], offset=rng.uniform(0., 9., 2), grain=X)
        under = [(p[0], p[1]-.14, p[2]) for p in top]
        mesh.quad("greywood", under[::-1] if side < 0 else [under[0], under[1], under[2], under[3]], grain=X)
        mesh.box("larch", ((x0+x1)/2, low+.05, side*(z+.02)), (x1-x0+2*over, .2, .05), grain=0, rng=rng)
        for x in (x0-over-.02, x1+over+.02):
            mesh.beam("larch", (x, ridge+.05, 0.), (x, low+.05, side*z), .05, .24, rng=rng)
    mesh.box("shingle", ((x0+x1)/2, ridge+.16, 0.), (x1-x0+2*over, .1, .4))


def arched(mesh, centre, normal, width, height, pane="glass"):
    """A tall round-headed window in a stone frame in a wall facing normal, centre at its middle."""
    n = kit.unit(normal)
    along = kit.unit(np.cross(Y, n))
    c, r = np.asarray(centre, float), width/2
    low = c-Y*height/2
    spring = low+Y*(height-r)

    def outline(grow):
        return [low-along*(r+grow)-Y*grow, low+along*(r+grow)-Y*grow]+[
            spring+(r+grow)*(cos(t)*along+sin(t)*Y) for t in np.linspace(0., pi, 11)]
    for material, grow, out in (("ashlar", .16, .03), (pane, 0., .05)):
        ring = [p+n*out for p in outline(grow)]
        if np.dot(np.cross(ring[1]-ring[0], ring[2]-ring[0]), n) < 0:
            ring = ring[::-1]
        mesh.face(material, ring, [((p-c) @ along, (p-c) @ Y) for p in ring])
    mesh.box("paint", c+n*.07, (.05, height*.94, .03), np.stack((along, Y, n)), grain=1)
    for y in (-.25, .05, .33):
        mesh.box("paint", c+Y*y*height+n*.07, (width, .04, .03), np.stack((along, Y, n)))


def church():
    """The church: nave along x with the apse at +x, the tower before its west gable (-x, later the front)."""
    rng = np.random.default_rng(1953)
    mesh = Mesh()
    hx, hz, wall, ridge = 8.5, 4.6, 7., 13.2
    mesh.box("plaster", (0., (wall-DEEP)/2, 0.), (2*hx, wall+DEEP, 2*hz), rng=rng)
    mesh.box("ashlar", (0., (.7-DEEP)/2, 0.), (2*hx+.16, .7+DEEP, 2*hz+.16), rng=rng)
    for side in (-1, 1):
        points = [(side*hx, wall, -hz), (side*hx, wall, hz), (side*hx, ridge, 0.)]
        mesh.quad("plaster", points if side < 0 else points[::-1], grain=Z)
        mesh.box("paint", (0., wall-.18, side*(hz+.08)), (2*hx+.2, .22, .2))
        for x in (-5.2, -1.7, 1.8, 5.3):
            arched(mesh, (x, 3.9, side*(hz+.01)), side*Z, 1.1, 3.6)
        for x in (-7., -3.45, .05, 3.55, 7.1):
            mesh.box("plaster", (x, 2.2, side*(hz+.3)), (.6, 5.2, .7), rng=rng)
            mesh.box("ashlar", (x, 4.88, side*(hz+.32)), (.74, .14, .86), rng=rng)
    steep_roof(mesh, -hx, hx, hz, wall, ridge, rng)
    # The apse: half an octagon under its own cone of shingles.
    corners = [np.array((hx+3.2*sin(t), 0., -3.2*cos(t))) for t in np.linspace(0., pi, 6)]
    peak = np.array((hx, 10., 0.))
    for a, b in zip(corners, corners[1:]):
        mesh.quad("plaster", [b-Y*DEEP, a-Y*DEEP, a+Y*6., b+Y*6.], grain=kit.unit(a-b))
        out = kit.unit(np.cross(Y, a-b))
        out = out if out[0] > -.01 else -out
        ea, eb = a*[1., 0., 1.]+kit.unit(a-[hx, 0., 0.])*.45+Y*5.8, b*[1., 0., 1.]+kit.unit(b-[hx, 0., 0.])*.45+Y*5.8
        mesh.quad("shingle", [eb, ea, peak], grain=kit.unit(a-b))
        if abs(out[0]) > .5:
            arched(mesh, (a+b)/2+Y*3.6+out*.01, out, .8, 2.6)
    # The tower: plastered, with corner stones, a clock on each side, bell windows and a spire that turns from square to
    # eight sides.
    tx, w, high = -hx-1.6, 4.8, 18.5
    mesh.box("plaster", (tx, (high-DEEP)/2, 0.), (w, high+DEEP, w), rng=rng)
    mesh.box("ashlar", (tx, (1.-DEEP)/2, 0.), (w+.2, 1.+DEEP, w+.2), rng=rng)
    for dx in (-1, 1):
        for dz in (-1, 1):
            for k in range(26):
                size = (.7, .5) if k % 2 else (.5, .7)
                mesh.box("ashlar", (tx+dx*(w/2-size[0]/2+.03), 1.35+.66*k, dz*(w/2-size[1]/2+.03)), (size[0], .56, size[1]), rng=rng)
    for y in (6.8, 12.6, high-.15):
        mesh.box("paint", (tx, y, 0.), (w+.24, .24, w+.24))
    for n in (-X, Z, -Z, X):
        front = np.array((tx, 0., 0.))+n*(w/2)
        if n is not X and n[0] < .5:
            clock(mesh, front+Y*11.2+n*.02, n, rng)
            arched(mesh, front+Y*8.6+n*.01, n, .7, 1.8)
        for side in (-.75, .75):
            arched(mesh, front+Y*15.4+np.cross(Y, n)*side+n*.01, n, .95, 2.9, "iron")
    base, tip = [], np.array((tx, 33., 0.))
    for k in range(8):
        t = pi/8+k*pi/4
        base.append((np.array((cos(t), 0., sin(t))), 2.35))
    lower = [np.array((tx, high, 0.))+3.0*np.array((np.sign(d[0]), 0., np.sign(d[2]))) for d, _ in base]
    upper = [np.array((tx, high+3.2, 0.))+d*r for d, r in base]
    for k in range(8):
        a, b = k, (k+1) % 8
        for quad in ([lower[b], lower[a], upper[a], upper[b]], [upper[b], upper[a], tip]):
            p = [quad[0]]+[q for q, before in zip(quad[1:], quad) if np.linalg.norm(q-before) > 1e-6]
            if len(p) > 2 and np.linalg.norm(p[0]-p[-1]) > 1e-6:
                mesh.quad("shingle", p, offset=rng.uniform(0., 9., 2), grain=kit.unit(upper[a]-upper[b]))
    mesh.box("greywood", (tx, high-.02, 0.), (6., .06, 6.))
    mesh.blob("gold", tip+Y*.1, .32)
    mesh.box("gold", tip+Y*1.1, (.09, 1.7, .09), grain=1)
    mesh.box("gold", tip+Y*1.35, (.09, .09, .9))
    # The door in the tower's front, in a stone frame on three steps.
    door = np.array((tx-w/2, 0., 0.))
    arched(mesh, door+Y*1.75-X*.04, -X, 1.9, 3.3, "larch")
    for k in range(3):
        mesh.box("ashlar", door+np.array((-.35-.35*k, .28-.2*k, 0.)), (.9, .3, 3.2+.5*k), rng=rng)
    # The churchyard: a rubble wall under shingles with a gate before the tower, iron crosses in rows.
    x0, x1, zw = tx-7., hx+6., 9.5
    for a, b in (((x0, -zw), (x1, -zw)), ((x0, zw), (x1, zw)), ((x1, -zw), (x1, zw)), ((x0, -zw), (x0, -1.4)), ((x0, 1.4), (x0, zw))):
        a, b = np.array((a[0], 0., a[1])), np.array((b[0], 0., b[1]))
        axes = np.stack((kit.unit(b-a), Y, np.cross(kit.unit(b-a), Y)))
        size = np.linalg.norm(b-a)
        mesh.box("rubble", (a+b)/2-Y*.4, (size+.5, 2.8, .5), axes, rng=rng)
        mesh.box("shingle", (a+b)/2+Y*1.05, (size+.7, .1, .8), axes)
    for side in (-1, 1):
        mesh.box("ashlar", (x0, .4, side*1.65), (.65, 3.2, .65), rng=rng)
        mesh.blob("limestone", (x0, 2.2, side*1.65), .3)
        for row in range(2):
            for k in range(7):
                p = np.array((-6.+2.1*k+rng.normal(0., .1), 0., side*(6.3+1.7*row)+rng.normal(0., .08)))
                if k == 3 and row == 1:
                    continue
                mesh.box("ashlar", p+Y*.1, (.3, .7, .7), rng=rng)
                mesh.box("iron", p+Y*1., (.05, 1.2, .05), grain=1)
                mesh.box("iron", p+Y*1.25, (.05, .05, .62))
                lathe(mesh, "gold", p+Y*1.25-X*.03, -X, [(.1, 0.), (.07, .02), (0., .02)], 10, smooth=False)
                mesh.blob("geranium" if k % 2 else "clover", p+np.array((-.4, .35, 0.)), .22, (1., .5, 1.4), rng)
    return turned(mesh)


def parasol(mesh, x, y, z, colours, rng):
    """A parasol 3 m wide in eight panels on a larch pole."""
    mesh.log("paint", (x, y, z), (x, y+2.75, z), .03, 8)
    tip = np.array((x, y+2.8, z))
    rim = [np.array((x+1.5*cos(t), y+2.25, z+1.5*sin(t))) for t in np.linspace(0., 2*pi, 9)]
    for k in range(8):
        colour = colours[k % len(colours)]
        a, b = rim[k], rim[k+1]
        for p in ([b, a, tip], [a-Y*.02, b-Y*.02, tip-Y*.02]):
            mesh.face(colour, p, [(0, 0), (1, 0), (.5, 1)])
        for p in ([a, b, b-Y*.2, a-Y*.2], [b, a, a-Y*.2, b-Y*.2]):
            mesh.face(colour, [q+(q-tip)*[1, 0, 1]*.002*(k % 2) for q in p], [(0, 0), (1, 0), (1, .2), (0, .2)])


def table(mesh, x, y, z, rng):
    """A larch beer table along z with its two benches, glasses and a menu on it."""
    mesh.box("larch", (x, y+.74, z), (.75, .05, 2.1), grain=2, rng=rng)
    for dz in (-.75, .75):
        mesh.box("larch", (x, y+.36, z+dz), (.6, .72, .07), grain=1, rng=rng)
    for dx in (-.72, .72):
        mesh.box("larch", (x+dx, y+.44, z), (.28, .04, 2.1), grain=2, rng=rng)
        for dz in (-.75, .75):
            mesh.box("larch", (x+dx, y+.21, z+dz), (.24, .42, .06), grain=1, rng=rng)
    for k in range(4):
        lathe(mesh, ("yellow", "paint", "brass", "red")[k], (x+rng.uniform(-.28, .28), y+.765, z-.8+.5*k), Y,
              [(.035, 0.), (.04, .13), (0., .13)], 8)


def inn():
    """The inn: two limed storeys and a boarded one under a broad roof, its gable and terrace towards the road."""
    rng = np.random.default_rng(1957)
    mesh = Mesh()
    hx, hz, stone, top = 10.5, 8., 6., 8.9
    mesh.box("plaster", (0., (stone-DEEP)/2, 0.), (2*hx, stone+DEEP, 2*hz), rng=rng)
    mesh.box("rubble", (0., (.5-DEEP)/2, 0.), (2*hx+.14, DEEP+.5, 2*hz+.14), rng=rng)
    shell(mesh, hx, hz, stone, top, rng)
    gable_roof(mesh, -hx, hx, -hz, hz, top, rng, eave=1.7, gables=(2.4, 1.4))
    for y, spread in ((4.45, (-6.2, -3.7, -1.25, 1.25, 3.7, 6.2)), (7.5, (-5.6, -3.4, -1.1, 1.1, 3.4, 5.6)), (10.4, (-1.3, 1.3))):
        for z in spread:
            window(mesh, (-hx-.01, y, z), -X, rng, flowers=False)
    for z in (-6.2, -3.6, 3.6, 6.2):
        window(mesh, (-hx-.01, 1.75, z), -X, rng, width=1.5, height=1.4, flowers=True)
    for y in (1.75, 4.45, 7.3):
        for x in (-8.2, -5., -1.7, 1.7, 5., 8.2):
            for side in (-1, 1):
                window(mesh, (x, y, side*(hz+.01)), side*Z, rng, flowers=y > 4. and side < 0, shutters=y < 7.)
    balcony(mesh, -hx, 3.15, hz-.2, rng)
    balcony(mesh, -hx, 6.1, hz-.2, rng)
    balcony(mesh, -hx, 9.1, 3., rng)
    # The entrance between carved posts, the painted name above the first balcony's door and a hanging sign.
    mesh.box("ashlar", (-hx-.05, 1.3, 0.), (.16, 2.8, 2.5), rng=rng)
    for side in (-1, 1):
        mesh.box("green", (-hx-.15, 1.15, side*.5), (.08, 2.3, .96), grain=1, rng=rng)
        mesh.box("glass", (-hx-.2, 1.5, side*.5), (.02, 1., .55))
    mesh.box("green", (-hx-1.3, 2.72, 0.), (.06, .7, 7.6), grain=2, rng=rng)
    kit.text(mesh, "paint", "GASTHOF ALPENBLICK", (-hx-1.335, 2.56, 0.), Z, Y, .42)
    mesh.box("iron", (-hx-1.1, 5.2, -hz-.5), (.06, .06, 1.6), grain=2)
    mesh.box("iron", (-hx-1.1, 4.95, -hz-1.), (.03, .5, .03), grain=1)
    lathe(mesh, "gold", (-hx-1.13, 4.35, -hz-1.), -X, [(.42, 0.), (.42, .05), (.34, .05)], 20, smooth=False)
    mesh.box("green", (-hx-1.1, 4.35, -hz-1.), (.04, .6, .6))
    # Chimneys.
    for x, z in ((3., 2.4), (6.5, -2.)):
        mesh.box("rubble", (x, 12.6, z), (1., 3.6, 1.), rng=rng)
        mesh.box("ashlar", (x, 14.45, z), (1.25, .12, 1.25), rng=rng)
    # The terrace: planks on a rubble base, a railing with geraniums, tables and parasols, steps at one side.
    x0, x1, zt = -hx-9.5, -hx, 9.
    mesh.box("rubble", ((x0+x1)/2, (.1-DEEP)/2, 0.), (x1-x0, .1+DEEP, 2*zt), rng=rng)
    for x in np.arange(x0+.1, x1, .2):
        mesh.box("greywood", (x, .13, 0.), (.185, .06, 2*zt+.1), grain=2, rng=rng)
    for z0, z1, x in ((-zt, zt, x0+.08),):
        for z in np.arange(z0, z1+.1, 1.5):
            mesh.box("larch", (x, .68, z), (.1, 1.05, .1), grain=1, rng=rng)
        for y in (.5, .85, 1.18):
            mesh.box("larch", (x, y, 0.), (.06, .12, z1-z0), grain=2, rng=rng)
    for side in (-1, 1):
        for x in np.arange(x0, x1-2.4, 1.5):
            mesh.box("larch", (x, .68, side*zt), (.1, 1.05, .1), grain=1, rng=rng)
        for y in (.5, .85, 1.18):
            mesh.box("larch", ((x0+x1-2.4)/2, y, side*zt), (x1-2.4-x0, .12, .06), grain=0, rng=rng)
        for k in range(3):
            mesh.box("ashlar", (x1-1.2, .0-.22*k, side*(zt+.25+.35*k)), (2.2, .24, .6), rng=rng)
    for z in np.arange(-zt+1.5, zt, 3.):
        flower_box(mesh, (x0-.05, 1.05, z), Z, -X, 2.4, rng)
    for k, (x, z) in enumerate((x, z) for x in (x0+2.1, x0+5.6) for z in (-6.6, -3.2, 3.2, 6.6)):
        table(mesh, x, .16, z, rng)
        if k % 3 != 2:
            parasol(mesh, x+1.15, .16, z, (("red", "paint"), ("green", "paint"), ("yellow", "paint"))[k % 3], rng)
    mesh.log("paint", (x0+.8, .1, 0.), (x0+.8, 9.5, 0.), .05, 10)
    mesh.blob("gold", (x0+.8, 9.6, 0.), .12)
    cloth(mesh, (x0+.8, 9.3, 0.), Z, -Y, 2.6, 1.7, ("red", "paint", "red"), rng, .16)
    return turned(mesh)


def haystack():
    """A hay rack: hay hung over a pole with cross pegs, shaggy, wider below and held off the ground."""
    rng = np.random.default_rng(1961)
    mesh = Mesh()
    mesh.log("greywood", (0., -.4, 0.), (.03, 2.25, .02), .045, 7, rng=rng)
    for y, t in ((.45, .3), (.95, 1.7), (1.45, 2.9)):
        d = np.array((cos(t), .05, sin(t)))*.72
        mesh.log("greywood", (0., y, 0.)-d, (0., y, 0.)+d, .022, 6, rng=rng)
    rings = []
    for y, r in ((.3, .52), (.28, .74), (.5, .8), (.85, .74), (1.2, .62), (1.55, .47), (1.85, .3), (2.05, .1)):
        rings.append([np.array((r*(1.+rng.uniform(-.13, .13))*cos(t), y+rng.uniform(-.07, .07), r*(1.+rng.uniform(-.13, .13))*sin(t)))
                      for t in np.linspace(0., 2*pi, 15)[:-1]])
    for low, high in zip(rings, rings[1:]):
        for k in range(14):
            n = (k+1) % 14
            mesh.face("hay", [low[n], low[k], high[k], high[n]], [(k*.16+.16, 0), (k*.16, 0), (k*.16, .35), (k*.16+.16, .35)], smooth=True)
    # Wisps that stand off the bulk break its outline.
    for _ in range(90):
        t, y = rng.uniform(0., 2*pi), rng.uniform(.3, 1.8)
        r = np.interp(y, [.3, .6, 1.2, 1.8], [.72, .8, .62, .33])
        foot = np.array((r*cos(t), y, r*sin(t)))
        out, along = np.array((cos(t), -.9, sin(t))), np.array((-sin(t), 0., cos(t)))
        a, b, tip = foot-along*.05, foot+along*.05, foot+out*rng.uniform(.14, .3)
        for p in ([a, b, tip], [b, a, tip]):
            mesh.face("hay", p, [(0, 0), (.1, 0), (.05, .3)])
    return mesh


def beehouse():
    """A bee house: three rows of hives with fronts in three colours under a shingle roof."""
    rng = np.random.default_rng(1963)
    mesh = Mesh()
    hx, depth = 2.6, 1.7
    mesh.box("rubble", (0., -.55, 0.), (2*hx, 1.5, depth), rng=rng)
    for side in (-1, 1):
        mesh.box("larch", (side*hx, 1.4, 0.), (.07, 2.4, depth), grain=1, rng=rng)
    mesh.box("larch", (0., 1.4, depth/2), (2*hx, 2.4, .06), grain=1, rng=rng)
    for row in range(3):
        mesh.box("larch", (0., .28+.72*row, -.15), (2*hx, .06, depth-.3), grain=0, rng=rng)
        for k in range(9):
            x = -hx+.36+k*.56
            colour = ("yellow", "blue", "paint", "green", "red")[(k*2+row) % 5]
            mesh.box(colour, (x, .61+.72*row, -.32), (.5, .56, .6))
            mesh.box("iron", (x, .41+.72*row, -.63), (.26, .035, .02))
            mesh.box("larch", (x, .37+.72*row, -.68), (.4, .025, .14), rng=rng)
    roof = [(-hx-.4, 3., -1.45), (hx+.4, 3., -1.45), (hx+.4, 2.5, 1.2), (-hx-.4, 2.5, 1.2)]
    mesh.quad("shingle", roof[::-1], grain=X)
    mesh.quad("greywood", [(p[0], p[1]-.1, p[2]) for p in roof], grain=X)
    mesh.box("larch", (0., 2.93, -1.46), (2*hx+.8, .17, .04), grain=0, rng=rng)
    return mesh


def farm_wheel(mesh, x, y, z, radius, width, rim):
    """A tractor wheel on an axle along x, with lugs."""
    r = radius
    lathe(mesh, "rubber", (x, y, z), X, [(.6*r, -width/2), (.9*r, -width/2), (r, -.4*width), (r, .4*width), (.9*r, width/2), (.6*r, width/2)], 20)
    for s in (-1, 1):
        lathe(mesh, rim, (x, y, z), s*X, [(.61*r, width/2-.02), (.55*r, .1*width), (.2*r, .1*width), (.2*r, .35*width), (0., .35*width)], 20, smooth=False)
        for k in range(18):
            t = 2*pi*(k+.25*s)/18
            d = np.array((0., cos(t), sin(t)))
            along = np.cross(X, d)
            lug = kit.unit(X*s+along*.8)
            mesh.box("rubber", (np.array((x, y, z))+d*(r+.01)+X*s*width*.22), (width*.52, .05, .05),
                     np.stack((lug, d, np.cross(lug, d))))


def tractor():
    """An old red tractor, its nose towards -z, with a two-wheeled trailer of hay behind it."""
    rng = np.random.default_rng(1967)
    mesh = Mesh()
    for side in (-1, 1):
        farm_wheel(mesh, side*.78, .68, .55, .68, .32, "paint")
        farm_wheel(mesh, side*.62, .36, -1.45, .36, .17, "paint")
        # Mudguards over the rear wheels.
        arc = [np.array((side*.78, .68+.76*sin(t), .55+.76*cos(t))) for t in np.linspace(.25, 2.5, 9)]
        for a, b in zip(arc, arc[1:]):
            axes = np.stack((X, kit.unit(np.cross(b-a, X)), kit.unit(b-a)))
            mesh.box("red", (a+b)/2, (.42, .025, np.linalg.norm(b-a)+.01), axes)
        mesh.box("red", (side*.58, 1.05, .55), (.02, .6, 1.1))
        lathe(mesh, "lamp_off", (side*.36, 1.12, -1.78), -Z, [(.04, -.1), (.1, 0.), (.1, .03), (0., .04)], 12)
    mesh.box("iron", (0., .62, -.35), (.42, .42, 2.5))
    mesh.box("iron", (0., .4, -1.45), (1.2, .1, .12))
    # The bonnet: a rounded box in three runs, its grille in front.
    profile = [(-.3, .78), (-.31, 1.1), (-.22, 1.27), (0., 1.32), (.22, 1.27), (.31, 1.1), (.3, .78)]
    for (za, sa), (zb, sb) in (((-1.75, .92), (-1.2, 1.)), ((-1.2, 1.), (-.25, 1.04))):
        for (x0, y0), (x1, y1) in zip(profile, profile[1:]):
            mesh.face("red", [(x0*sa, y0, za), (x1*sa, y1, za), (x1*sb, y1, zb), (x0*sb, y0, zb)][::-1],
                      [(0, 0), (.2, 0), (.2, .6), (0, .6)], smooth=True)
    mesh.face("red", [(x*.92, y, -1.75) for x, y in profile], [(x, y) for x, y in profile])
    for k in range(7):
        mesh.box("iron", (0., .84+.06*k, -1.765), (.42, .03, .02))
    mesh.box("iron", (0., 1.06, -.24), (.6, .5, .04))
    mesh.log("iron", (.2, 1.3, -1.), (.2, 2., -1.), .035, 8)
    mesh.log("iron", (0., 1.15, -.2), (0., 1.42, .12), .02, 6)
    lathe(mesh, "iron", (0., 1.43, .13), kit.unit((0., .75, .65)), [(.2, -.012), (.215, 0.), (.2, .012), (.185, 0.), (.2, -.012)], 18)
    mesh.box("iron", (0., 1.05, .62), (.46, .06, .42))
    mesh.box("iron", (0., 1.25, .84), (.46, .36, .05))
    for side in (-1, 1):
        mesh.box("iron", (side*.42, .62, -.05), (.34, .03, .7))
    # The trailer: a boarded bed on two wheels, hay heaped above its sides.
    mesh.log("iron", (0., .55, .95), (0., .6, 2.2), .04, 8)
    mesh.box("greywood", (0., .82, 3.75), (1.9, .08, 3.4), grain=2, rng=rng)
    for side in (-1, 1):
        farm_wheel(mesh, side*.85, .4, 3.8, .4, .2, "steel")
        for y in (.98, 1.16):
            mesh.box("greywood", (side*.95, y, 3.75), (.04, .15, 3.4), grain=2, rng=rng)
        for z in (2.1, 3.2, 4.3, 5.4):
            mesh.box("larch", (side*.99, 1.15, z), (.06, .8, .08), grain=1, rng=rng)
    rows = []
    for z in np.linspace(2.05, 5.45, 12):
        end = 1.-abs((z-3.75)/1.7)**5
        rows.append([np.array((x*(1.+.05*rng.normal()), .95+(h*(.35+.65*end))*(1.+rng.uniform(-.1, .1)), z+rng.uniform(-.06, .06)))
                     for x, h in ((-.92, .1), (-1.02, .5), (-.8, .95), (-.4, 1.2), (0., 1.28), (.4, 1.2), (.8, .95), (1.02, .5), (.92, .1))])
    for a, b in zip(rows, rows[1:]):
        for k in range(8):
            mesh.face("hay", [a[k], b[k], b[k+1], a[k+1]], [(0, 0), (.3, 0), (.3, .3), (0, .3)], smooth=True)
    for row, back in ((rows[0], False), (rows[-1], True)):
        mesh.face("hay", row if not back else row[::-1], [(p[0], p[1]) for p in (row if not back else row[::-1])])
    return mesh


# ---------------------------------------------------------------- sheep

SHEEP = {"sheep": (1., (.60, .84), (.80, .70)), "sheepgraze": (1., (.64, .40), (.74, .16)), "lamb": (.62, (.56, .84), (.74, .74))}


def sheep(p, pose):
    """Distance to a sheep's skin at points p; the woolly part and the bare head and legs apart: (wool, bare). Pure."""
    scale, poll, muzzle = SHEEP[pose]
    q = p/scale
    poll, muzzle = np.array((*poll, 0.)), np.array((*muzzle, 0.))
    curls = .016*life.noise(q, .055, 21)+.011*life.noise(q, .026, 22)+.02*life.noise(q, .16, 23)
    wool = life.ball(q, (-.02, .62, 0.), (.53, .27, .25))
    wool = life.smin(wool, life.ball(q, (.34, .66, 0.), (.24, .25, .2)), .12)
    wool = life.smin(wool, life.ball(q, (-.4, .64, 0.), (.22, .25, .21)), .1)
    neck = poll-(muzzle-poll)*.12
    wool = life.smin(wool, life.bone(q, (.42, .72, 0.), neck, .16, .1), .1)
    wool = life.smin(wool, life.ball(q, poll+[0., .02, 0.], (.075, .06, .07)), .05)
    wool = life.smin(wool, life.bone(q, (-.57, .7, 0.), (-.64, .5, 0.), .05, .035), .05)
    bare = life.bone(q, poll, muzzle, .075, .048)
    along = kit.unit(muzzle-poll)
    for side in (-1, 1):
        root = poll+along*.02+np.array((0., .02, side*.06))
        bare = life.smin(bare, np.maximum(life.ball(q, root+[-.01, -.02, side*.08], (.032, .02, .085)), -1.), .02)
        for x in (.3, -.38):
            bare = np.minimum(bare, life.smin(life.bone(q, (x, .48, side*.12), (x+.01, .24, side*.12), .06, .034),
                                              life.bone(q, (x+.01, .24, side*.12), (x, .03, side*.12), .03, .032), .03))
    return (wool+curls)*scale, bare*scale


def flock(name):
    """A sheep as a Blender object with its painted skin: the distance field's surface, decimated, unwrapped and
    coloured texel by texel."""
    def field(p, _):
        wool, bare = sheep(p, name)
        return np.maximum(np.minimum(wool, bare), -p[..., 1])

    def colour(p, n, _, breed):
        wool, bare = sheep(p, name)
        scale = SHEEP[name][0]
        fleece = np.array([.53, .485, .40])*(1.+.16*life.noise(p/scale, .05, 22)+.10*life.noise(p/scale, .02, 24))[..., None]
        fleece = fleece*(1.-.3*life.ramp(-n[..., 1], .1, .9))[..., None]
        face = np.array([.24, .19, .15])*(1.+.1*life.noise(p/scale, .03, 25))[..., None]
        _, poll, muzzle = SHEEP[name]
        poll, muzzle = np.array((*poll, 0.)), np.array((*muzzle, 0.))
        along = kit.unit(muzzle-poll)
        q = p/scale
        dark = life.ramp((q-poll) @ along, np.linalg.norm(muzzle-poll)+.01, np.linalg.norm(muzzle-poll)+.04)
        for side in (-1, 1):
            up = np.array((-along[1], along[0], 0.))
            eye = np.linalg.norm(q-(poll+along*.09+up*.03+np.array((0., 0., side*.062))), axis=-1)
            dark = np.maximum(dark, 1.-life.ramp(eye, .013, .02))
        dark = np.maximum(dark, life.ramp(-q[..., 1], -.05, -.03))
        face = face*(1.-.85*dark)[..., None]
        return np.where((wool < bare+.004)[..., None], fleece, face)
    before = life.cow, life.coat, life.COATS, life.TRIANGLES, life.COAT
    life.cow, life.coat, life.COATS, life.TRIANGLES, life.COAT = field, colour, ("wool",), 3000, 512
    try:
        obj = life.skin(name)
        pixels = life.paint(obj, name)["wool"]
    finally:
        life.cow, life.coat, life.COATS, life.TRIANGLES, life.COAT = before
    life.save(pixels, MUSIC/f"alpine_{name}_wool.jpg")
    obj.name = f"alpine_{name} wool"
    obj.data.materials.append(bpy.data.materials.new("cow"))
    return [obj]


# ---------------------------------------------------------------- in the air

def glider():
    """A paraglider flying towards +z: an arched canopy of 11 m in two colours, its lines and the pilot in the seat,
    whose middle is the origin."""
    rng = np.random.default_rng(1971)
    mesh = Mesh()
    cells, span, arch = 24, 11., 7.2
    ribs = []
    for k in range(cells+1):
        t = (k/cells-.5)*2.
        angle = t*.82
        centre = np.array((arch*sin(angle)*span/(2*arch*sin(.82)), arch*cos(angle)+.1, 0.))
        out = np.array((sin(angle), cos(angle), 0.))
        chord = 2.5*(1.-.62*t*t)
        # Airfoil stations: share of the chord from the nose, thickness above and below.
        ribs.append([centre+Z*(chord*(.35-s))+out*(h*chord) for s, h in
                     ((0., .0), (.05, .07), (.2, .12), (.45, .10), (.75, .045), (1., 0.), (.6, -.015), (.2, -.03), (.04, -.025))])
    for k, (a, b) in enumerate(zip(ribs, ribs[1:])):
        colour = ("yellow", "red")[int(k in (3, 4, 5, 18, 19, 20))] if 2 < k < 21 else "blue"
        for i in range(9):
            j = (i+1) % 9
            mesh.face(colour, [a[i], a[j], b[j], b[i]][::-1], [(0, 0), (.3, 0), (.3, .4), (0, .4)], smooth=True)
    for k in range(1, cells, 2):
        for i in (1, 4):
            mesh.beam("iron", ribs[k][i], (np.sign(k-cells/2+.1)*.22, .75, .05), .012, .012)
    # The pilot: harness, legs stretched forward, body, arms up to the brakes, helmet.
    mesh.blob("blue", (0., .0, -.12), .34, (.8, .8, 1.15), rng, .06)
    for side in (-1, 1):
        mesh.log("iron", (side*.12, -.05, .1), (side*.13, -.08, .62), .085, 8)
        mesh.log("iron", (side*.13, -.08, .62), (side*.12, -.28, 1.), .06, 8)
        mesh.blob("leather", (side*.12, -.3, 1.06), .1, (.8, .7, 1.3))
        mesh.log("red", (side*.2, .42, .0), (side*.34, .78, .14), .055, 8)
    mesh.log("red", (0., .1, -.05), (0., .52, .02), .19, 10)
    mesh.blob("paint", (0., .72, .04), .145)
    return mesh


def balloon():
    """A hot-air balloon 17 m wide in red and white gores with a basket; the origin is the basket's floor."""
    rng = np.random.default_rng(1973)
    mesh = Mesh()
    profile = [(1.2, 4.2), (2.4, 5.6), (4.4, 8.), (6.6, 11.), (8.1, 14.2), (8.5, 17.), (7.9, 19.8), (6.2, 22.2), (3.6, 23.9), (0., 24.6)]
    gores = 24
    for k in range(gores):
        t0, t1 = 2*pi*k/gores, 2*pi*(k+1)/gores
        tm = (t0+t1)/2
        for i, ((r0, y0), (r1, y1)) in enumerate(zip(profile, profile[1:])):
            colour = "red" if k % 4 < 2 else "paint"
            if i in (4, 5):
                colour = "blue" if k % 2 else "gold"
            # Each gore bulges between its seams.
            for a, b, ga, gb in ((t0, tm, 1., 1.035), (tm, t1, 1.035, 1.)):
                p = [(r0*ga*cos(a), y0, r0*ga*sin(a)), (r0*gb*cos(b), y0, r0*gb*sin(b)), (r1*gb*cos(b), y1, r1*gb*sin(b)),
                     (r1*ga*cos(a), y1, r1*ga*sin(a))]
                if r1 < .01:
                    p = p[:3]
                mesh.face(colour, p[::-1], [(0, 0), (1, 0), (1, 1), (0, 1)][:len(p)], smooth=True)
    for k in range(8):
        t = 2*pi*k/8
        mesh.beam("iron", (1.2*cos(t), 4.2, 1.2*sin(t)), (.62*np.sign(cos(t)+1e-9), 1.9, .62*np.sign(sin(t)+1e-9)), .02, .02)
    for dx in (-1, 1):
        for dz in (-1, 1):
            mesh.log("iron", (dx*.62, 1.1, dz*.62), (dx*.62, 1.95, dz*.62), .025, 6)
        mesh.box("larch", (dx*.68, .55, 0.), (.07, 1.1, 1.4), grain=2, rng=rng)
        mesh.box("larch", (0., .55, dx*.68), (1.4, 1.1, .07), grain=0, rng=rng)
        mesh.box("leather", (dx*.68, 1.12, 0.), (.12, .08, 1.5))
        mesh.box("leather", (0., 1.12, dx*.68), (1.5, .08, .12))
    mesh.box("larch", (0., .04, 0.), (1.4, .08, 1.4), rng=rng)
    mesh.box("steel", (0., 2.05, 0.), (.5, .2, .3))
    for x, colour in ((-.25, "blue"), (.28, "green")):
        mesh.log(colour, (x, .6, .1), (x, 1.35, .1), .2, 10)
        mesh.blob("brass", (x, 1.58, .1), .1)
    return mesh


def buzzard():
    """A soaring buzzard of 1.3 m span flying towards +z: broad fingered wings held in a shallow V, a fanned tail."""
    mesh = Mesh()
    lathe(mesh, "plumage", (0., 0., -.24), Z, [(0., 0.), (.035, .05), (.07, .2), (.062, .33), (.042, .42), (.04, .48), (.02, .53), (0., .56)], 10)
    mesh.face("gold", [(.012, 0., .3), (-.012, 0., .3), (0., -.015, .345)], [(0, 0), (1, 0), (.5, 1)])

    def vane(points, colour, above=.006):
        p = np.asarray(points, float)
        for q, shift in ((p, 0.), (p[::-1], -above)):
            if np.cross(q[1]-q[0], q[2]-q[0])[1]*(1. if shift == 0. else -1.) < 0:
                q = q[::-1]
            mesh.face(colour, q+Y*shift, [(v[0], v[2]) for v in q])
    for s in (-1, 1):
        def at(x, z):
            return (s*x, .02+.2*x*x+.06*x, z)
        vane([at(.03, .12), at(.25, .17), at(.25, -.1), at(.03, -.1)], "plumage")
        vane([at(.25, .17), at(.45, .12), at(.45, -.12), at(.25, -.1)], "plumage")
        vane([at(.03, -.1), at(.25, -.1), at(.25, -.17), at(.03, -.14)], "leather")
        vane([at(.25, -.1), at(.45, -.12), at(.45, -.17), at(.25, -.17)], "leather")
        # Five fingers spread at the tip.
        for k in range(5):
            z = .11-.052*k
            tip = (.68-.018*abs(k-1.2)**1.6, z*1.75-.02)
            vane([at(.44, z+.02), at(tip[0], tip[1]+.012), at(tip[0], tip[1]-.012), at(.44, z-.032)], "leather")
    tail = [(sin(t)*.27, .0, -.2-cos(t)*.27) for t in np.linspace(-.55, .55, 7)]
    vane([(.03, .0, -.18), *tail[::-1], (-.03, .0, -.18)], "plumage")
    return mesh


def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    folder = None
    if "--preview" in args:
        folder = Path(args[args.index("--preview")+1])
        args = [a for a in args if a not in ("--preview", str(folder))]
        folder.mkdir(parents=True, exist_ok=True)
    builders = {f.__name__: f for f in (church, inn, haystack, beehouse, tractor, glider, balloon, buzzard)}
    for name in args or [*builders, *SHEEP]:
        reset()
        objs = flock(name) if name in SHEEP else kit.objects(builders[name](), "alpine_"+name)
        kit.export(MUSIC/f"alpine_{name}.glb", objs)
        print(f"Written alpine_{name}.glb: {sum(len(o.data.vertices) for o in objs)} vertices", flush=True)
        if folder:
            size = max(max(abs(c) for c in corner) for o in objs for corner in o.bound_box)
            preview(objs, folder/(name+".png"), (-1.6*size, 1.1*size+.5, -2.2*size), (0., .42*size, 0.), lens=40.)


if __name__ == "__main__":
    main()
