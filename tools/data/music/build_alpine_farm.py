"""Build the Alpine pass's farm buildings and pasture fence: blender -b -P tools/data/music/build_alpine_farm.py
[-- [--preview DIR] [parts ...]]

Parts (default all), each written to assets/music/<name>.glb in glTF axes, metres, the ground at y = 0 and the front
towards -z. Walls reach 2 m into the ground, so a building stands on a slope without a gap:

- alpine_farmhouse: limed ground floor, two boarded storeys under one broad shingle roof, balconies with geraniums
  on the gable front, a woodpile and a bench beside the door.
- alpine_barn: a hay barn of larch boards on a rubble base, its ramp and double doors at the front.
- alpine_hut: a small log hut of crossed logs with one window and a stone chimney.
- alpine_fence: 8 m of pasture fence along x, split larch rails on round posts.

Materials and UVs as in alpine_kit.
"""
from math import tan
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpine_kit as kit  # noqa: E402
from alpine_kit import Mesh  # noqa: E402
from build_alpine_pit import MUSIC, PITCH, X, Y, Z, boards, flower_box, gable_roof, preview, reset, window  # noqa: E402

DEEP = 2.


def shell(mesh, half_x, half_z, low, high, rng):
    """Boarded walls around a building from low up to high, with gables at both x ends up to the roof's slope."""
    tall = high-low
    boards(mesh, "larch", (half_x, low, -half_z), (-half_x, low, -half_z), tall, -Z, rng)
    boards(mesh, "larch", (-half_x, low, half_z), (half_x, low, half_z), tall, Z, rng)

    def top(s):
        return tall+(half_z-abs(s-half_z))*tan(PITCH)
    boards(mesh, "larch", (-half_x, low, -half_z), (-half_x, low, half_z), 0., -X, rng, top=top)
    boards(mesh, "larch", (half_x, low, half_z), (half_x, low, -half_z), 0., X, rng, top=top)


def turned(mesh):
    """mesh a quarter turn about y, so that its -x gable looks towards -z, the road. Pure."""
    result = Mesh()
    result.extend(mesh, axes=np.stack((Z, Y, -X)))
    return result


def balcony(mesh, x, y, half_z, rng):
    """A balcony across the -x gable at floor height y: floor on beam heads, board balusters, rail, geraniums."""
    out = x-1.2
    mesh.box("larch", (x-.6, y, 0.), (1.3, .1, 2*half_z), grain=2, rng=rng)
    for z in np.arange(-half_z+.3, half_z, 1.2):
        mesh.box("larch", (x-.55, y-.15, z), (1.4, .2, .16), grain=0, rng=rng)
    for z in np.arange(-half_z+.08, half_z, .16):
        mesh.box("larch", (out, y+.52, z), (.03, .88, .12), grain=1, rng=rng)
    mesh.box("larch", (out, y+1., 0.), (.16, .1, 2*half_z), grain=2, rng=rng)
    for z in np.arange(-half_z+1.4, half_z-.8, 2.6):
        flower_box(mesh, (out-.02, y+1.18, z), Z, -X, 2.2, rng)
    for z in (-half_z+.1, half_z-.1):
        mesh.box("larch", (out, y+.5, z), (.16, 1., .16), grain=1, rng=rng)


def farmhouse():
    """The farmhouse: its gable front, the balconies and the door look towards the road."""
    rng = np.random.default_rng(1801)
    mesh = Mesh()
    hx, hz, ground, top = 8.5, 6.2, 2.9, 7.6
    mesh.box("plaster", (0., (ground-DEEP)/2, 0.), (2*hx, ground+DEEP, 2*hz), rng=rng)
    mesh.box("rubble", (0., -DEEP/2+.25, 0.), (2*hx+.12, DEEP+.5, 2*hz+.12), rng=rng)
    shell(mesh, hx, hz, ground, top, rng)
    gable_roof(mesh, -hx, hx, -hz, hz, top, rng, gables=(2., 1.2))
    for y, spread in ((1.55, (-4., 4.)), (4.4, (-4.2, -1.5, 1.5, 4.2)), (7.0, (-3., 0., 3.))):
        for z in spread:
            window(mesh, (-hx-.01, y, z), -X, rng, flowers=y < 2.)
    for y in (1.55, 4.4):
        for x in (-5.5, -1.8, 1.8, 5.5):
            window(mesh, (x, y, -hz-.01), -Z, rng, flowers=y > 2.)
            if y > 2. or abs(x) > 4.:         # the woodpile stands between the outer ones
                window(mesh, (x, y, hz+.01), Z, rng, flowers=False)
    balcony(mesh, -hx, 3.2, hz-.2, rng)
    balcony(mesh, -hx, 5.85, hz-1.6, rng)
    # The front door in its stone frame, a step, a bench and a woodpile under the eaves.
    mesh.box("ashlar", (-hx-.04, 1.2, 0.), (.14, 2.6, 1.7), rng=rng)
    mesh.box("green", (-hx-.12, 1.1, 0.), (.08, 2.15, 1.2), grain=1, rng=rng)
    mesh.box("ashlar", (-hx-.5, .0, 0.), (1., .3, 2.2), rng=rng)
    mesh.box("larch", (-hx-.45, .5, 2.6), (.45, .07, 2.), grain=2, rng=rng)
    for z in (1.8, 3.4):
        mesh.box("larch", (-hx-.45, .22, z), (.4, .5, .08), rng=rng)
    for row in range(9):
        for k in range(26):
            mesh.log("larch", (-2.6+k*.2+(row % 2)*.1, .1+row*.17, hz+.1), (-2.6+k*.2+(row % 2)*.1, .1+row*.17, hz+.6),
                     .09, 6, rng=rng)
    mesh.box("rubble", (2., 11., 1.4), (.9, 3.4, .9), rng=rng)
    mesh.box("ashlar", (2., 12.75, 1.4), (1.15, .12, 1.15), rng=rng)
    return turned(mesh)


def barn():
    """The hay barn: a rubble base, boards above, double doors up a ramp in the long front."""
    rng = np.random.default_rng(1803)
    mesh = Mesh()
    hx, hz, base, top = 7., 4.6, 1.3, 4.9
    mesh.box("rubble", (0., (base-DEEP)/2, 0.), (2*hx, base+DEEP, 2*hz), rng=rng)
    shell(mesh, hx, hz, base, top, rng)
    gable_roof(mesh, -hx, hx, -hz, hz, top, rng, gables=(1.1, 1.1))
    for side in (-1, 1):
        c = np.array((side*.95, base+1.45, -hz-.07))
        mesh.box("greywood", c, (1.86, 2.9, .07), grain=1, rng=rng)
        for y in (-1.1, 1.1):
            mesh.box("larch", c+Y*y-Z*.06, (1.8, .16, .05), rng=rng)
        mesh.beam("larch", c-Y*1.05-X*.8*side-Z*.06, c+Y*1.05+X*.8*side-Z*.06, .05, .15, rng=rng)
    # The earth ramp, boarded over with planks.
    mesh.quad("greywood", [(1.9, base, -hz), (1.9, -.3, -hz-4.2), (-1.9, -.3, -hz-4.2), (-1.9, base, -hz)], grain=X)
    for side in (-1, 1):
        points = [(side*1.9, -DEEP, -hz), (side*1.9, base, -hz), (side*1.9, -.3, -hz-4.2), (side*1.9, -DEEP, -hz-4.2)]
        mesh.quad("rubble", points if side < 0 else points[::-1], grain=Z)
    return mesh


def hut():
    """The log hut: crossed round logs on a rubble base under a broad shingle roof."""
    rng = np.random.default_rng(1807)
    mesh = Mesh()
    hx, hz, base, r = 3.2, 2.6, .5, .14
    mesh.box("rubble", (0., (base-DEEP)/2, 0.), (2*hx+.3, base+DEEP, 2*hz+.3), rng=rng)
    top = base
    for k in range(10):
        y = base+r+k*2*r*.96
        for side in (-1, 1):
            mesh.log("larch", (-hx-.35, y, side*hz), (hx+.35, y, side*hz), r, 10, rng=rng)
            if k < 9:                         # the topmost would break through the eaves
                mesh.log("larch", (side*hx, y+r*.96, -hz-.35), (side*hx, y+r*.96, hz+.35), r, 10, rng=rng)
        top = y+r
    # Gables of boards above the logs.
    for side in (-1, 1):
        a, b = (-hz, hz) if side < 0 else (hz, -hz)
        boards(mesh, "larch", (side*hx, top-.2, a), (side*hx, top-.2, b), 0., side*X, rng,
               top=lambda s: .22+(hz-abs(s-hz))*tan(PITCH))
    gable_roof(mesh, -hx, hx, -hz, hz, top, rng, eave=1., gables=(.8, .8), guards=False)
    mesh.box("larch", (-1.2, base+1., -hz-r-.02), (1., 2., .08), grain=1, rng=rng)
    window(mesh, (1.2, base+1.35, -hz-r-.02), -Z, rng, width=.7, height=.8)
    mesh.box("rubble", (hx-.8, 4.2, .9), (.65, 2.4, .65), rng=rng)
    return mesh


def fence():
    """8 m of pasture fence along x from 0: four posts, three split rails lapped past each next post, weathered."""
    rng = np.random.default_rng(1811)
    mesh = Mesh()
    for x in (0., 2., 4., 6.):
        mesh.log("greywood", (x, -.6, 0.), (x+rng.uniform(-.03, .03), 1.2, rng.uniform(-.03, .03)), .065, 8, rng=rng)
    for k, y in enumerate((.38, .72, 1.04)):
        for x in (0., 2., 4., 6.):
            side = .085 if (k+int(x/2)) % 2 else -.085
            mesh.beam("greywood", (x-.16, y+rng.uniform(-.03, .03), side), (x+2.16, y+rng.uniform(-.03, .03), side),
                      .05, .11, rng=rng)
    return mesh


def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    folder = None
    if "--preview" in args:
        folder = Path(args[args.index("--preview")+1])
        args = [a for a in args if a not in ("--preview", str(folder))]
        folder.mkdir(parents=True, exist_ok=True)
    builders = {"alpine_farmhouse": farmhouse, "alpine_barn": barn, "alpine_hut": hut, "alpine_fence": fence}
    views = {"alpine_farmhouse": ((-15., 5., -21.), (0., 4.5, 0.)), "alpine_barn": ((-12., 4., -15.), (0., 3., 0.)),
             "alpine_hut": ((-6., 2.5, -9.), (0., 2., 0.)), "alpine_fence": ((-1., 1.6, -4.), (2., .6, 0.))}
    for name in args or builders:
        reset()
        mesh = builders[name]()
        objs = kit.objects(mesh, name)
        kit.export(MUSIC/(name+".glb"), objs)
        print(f"Written {MUSIC/(name+'.glb')}: {sum(len(o.data.vertices) for o in objs)} vertices", flush=True)
        if folder:
            preview(objs, folder/(name+".png"), *views[name])


if __name__ == "__main__":
    main()
