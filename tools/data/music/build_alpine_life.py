"""Build the life beside the Alpine pass: blender -b -P tools/data/music/build_alpine_life.py [-- [--preview DIR] [parts ...]]

Parts (default all), each written to assets/music/<name>.glb in glTF axes, metres, the ground at y = 0:

- alpine_cowgraze, alpine_cowstand, alpine_cowlie: a cow of 1.4 m at the withers, head towards +x, as one smooth skin
  over muscles and bones (a signed distance field), a leather collar and a brass bell. The coat is painted per breed into
  <name>_<coat>.jpg: fleck (Simmental, red and white), braun (Brown Swiss), pinz (Pinzgauer, white back).
- alpine_trough: a hollowed log fed by a wooden spring post.
- alpine_cross: a wayside cross under its small shingle roof.
- alpine_signpost: a hiking post with yellow arrows.
- alpine_chapel: a limed chapel with a shingle roof and an onion turret, its door towards -z.
- alpine_woodpile: split logs stacked between posts.
- alpine_arnica, alpine_daisies, alpine_bells: a patch of meadow flowers 3 m across, heads at the height of the grass.
- alpine_boulder, alpine_boulderflat, alpine_boulders: weathered limestone blocks, sunk 0.4 m into the meadow.

Materials and UVs as in alpine_kit.
"""
from math import cos, pi, sin, tan
from pathlib import Path
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import alpine_kit as kit  # noqa: E402
from alpine_kit import Mesh  # noqa: E402
from build_alpine_pit import MUSIC, PITCH, X, Y, Z, gable_roof, onion, preview, reset, window  # noqa: E402

DEEP = 2.
COATS = ("fleck", "braun", "pinz")
# Metres per cell of the cow's distance field, triangles of the finished skin and pixels of its coat.
CELL, TRIANGLES, COAT = .0125, 4200, 1024


def smin(a, b, k):
    """Smooth union of two distance fields, blended over k metres. Pure."""
    h = np.maximum(k-np.abs(a-b), 0.)/k
    return np.minimum(a, b)-h*h*k*.25


def ball(p, centre, radii):
    """Distance to an ellipsoid (first-order). Pure."""
    q = (p-centre)/radii
    n = np.linalg.norm(q, axis=-1)
    return (n-1.)*n/np.maximum(np.linalg.norm(q/radii, axis=-1), 1e-6)


def bone(p, a, b, ra, rb):
    """Distance to a capsule from a to b whose radius runs from ra to rb. Pure."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.clip((p-a) @ (b-a)/((b-a) @ (b-a)), 0., 1.)
    return np.linalg.norm(p-a-t[..., None]*(b-a), axis=-1)-(ra+(rb-ra)*t)


def head(p, poll, muzzle):
    """The head from poll to muzzle: broad forehead, narrow bridge, square muzzle, ears out to the sides and horns."""
    poll, muzzle = np.asarray(poll, float), np.asarray(muzzle, float)
    along = kit.unit(muzzle-poll)
    up = kit.unit(np.cross(Z, along))             # the forehead's side
    up = up if up[1] > 0 or abs(up[1]) < .3 and up[0] > 0 else -up
    d = bone(p, poll+.04*along, muzzle-.07*along, .118, .076)
    for side in (-1, 1):
        d = smin(d, bone(p, poll+side*.055*Z+.05*along, poll+.2*along+side*.062*Z, .07, .055), .06)
        d = smin(d, ball(p, muzzle-.05*along+side*.028*Z, (.07, .07, .062)), .05)
        # Jaw, brow and eye.
        d = smin(d, bone(p, poll+.1*along-.1*up+side*.03*Z, muzzle-.12*along-.05*up, .065, .045), .05)
        d = smin(d, ball(p, poll+.17*along+.035*up+side*.098*Z, (.03, .03, .022)), .018)
        root = poll+side*.085*Z-.015*along-.02*up
        tip = root+side*.2*Z-.055*up-.03*along
        ear = np.maximum(bone(p, root, tip, .066, .034), np.abs((p-root) @ kit.unit(up+.6*along))-.02)
        d = smin(d, ear, .025)
    return d


def horns(p, poll, muzzle):
    """Distance to both horns alone, which keep their own colour. Pure."""
    poll, along = np.asarray(poll, float), kit.unit(np.asarray(muzzle, float)-poll)
    d = np.full(p.shape[:-1], 9.)
    for side in (-1, 1):
        a = poll+side*.075*Z-.03*along
        b = a+side*.13*Z-.02*along+.03*Y
        c = b+side*.04*Z+.11*Y+.03*along
        d = np.minimum(d, np.minimum(bone(p, a, b, .026, .02), bone(p, b, c, .02, .005)))
    return d


POSES = {"cowgraze": dict(poll=(1.28, .50, .05), muzzle=(1.46, .07, .09)),
         "cowstand": dict(poll=(1.30, 1.43, .03), muzzle=(1.70, 1.17, .08)),
         "cowlie": dict(poll=(1.22, 1.00, .06), muzzle=(1.62, .80, .16))}


def cow(p, pose):
    """Distance to the cow's skin at points p. Pure."""
    poll, muzzle = (np.asarray(POSES[pose][k]) for k in ("poll", "muzzle"))
    lying = pose == "cowlie"
    drop = np.array([0., -.50 if lying else 0., 0.])
    q = p-drop
    d = ball(q, (.02, .96, 0.), (.80, .40, .345))                                   # barrel
    d = smin(d, ball(q, (.50, 1.00, 0.), (.36, .41, .255)), .16)                    # chest
    d = smin(d, ball(q, (-.56, 1.07, 0.), (.36, .29, .265)), .14)                   # rump
    d = smin(d, bone(q, (-.80, 1.27, 0.), (.50, 1.315, 0.), .075, .07), .12)        # back line
    d = smin(d, ball(q, (.50, 1.30, 0.), (.17, .10, .075)), .08)                    # withers
    for side in (-1, 1):
        d = smin(d, ball(q, (-.47, 1.27, side*.205), (.075, .05, .05)), .09)        # hip bones
        d = smin(d, ball(q, (-.86, 1.17, side*.10), (.05, .055, .045)), .08)        # pin bones
        d = smin(d, bone(q, (.48, 1.16, side*.13), (.62, .84, side*.16), .115, .105), .10)   # shoulder
    # Neck from the chest to the poll, the dewlap hanging below it.
    base = np.array([.66, 1.10, 0.])+drop
    middle = (base+poll)/2.+np.array([.03, .03 if pose == "cowgraze" else -.02, 0.])
    d = smin(d, bone(p, base, middle, .225, .155), .12)
    d = smin(d, bone(p, middle, poll, .155, .112), .08)
    flap = np.maximum(bone(p, base+[.06, -.24, 0.], middle+[.0, -.15, 0.], .10, .06), np.abs(p[..., 2])-.028)
    d = smin(d, flap, .07)
    d = smin(d, head(p, poll, muzzle), .05)
    for side in (-1, 1):
        if lying:
            chain = [((.52, .40, side*.20), (.86, .17, side*.21), .115, .075), ((.86, .17, side*.21), (.50, .07, side*.25), .07, .05),
                     ((-.55, .42, side*.22), (-.12, .22, side*.36), .20, .12), ((-.12, .22, side*.36), (-.62, .08, side*.42), .09, .05),
                     ((-.62, .08, side*.42), (-.34, .05, side*.46), .05, .045)]
        else:
            step = .07*side
            chain = [((.50, .82, side*.16), (.50+step*.4, .43, side*.155), .115, .062), ((.50+step*.4, .43, side*.155), (.49+step, .13, side*.15), .054, .041),
                     ((.49+step, .13, side*.15), (.515+step, .05, side*.15), .046, .055),
                     ((-.60, .95, side*.15), (-.49, .70, side*.185), .20, .125), ((-.49, .70, side*.185), (-.73-step*.5, .49, side*.15), .115, .058),
                     ((-.73-step*.5, .49, side*.15), (-.68-step, .13, side*.15), .054, .042), ((-.68-step, .13, side*.15), (-.645-step, .05, side*.15), .046, .055)]
        for a, b, ra, rb in chain:
            d = smin(d, bone(p, a, b, ra, rb), .045)
    if not lying:
        d = smin(d, ball(p, (-.37, .60, 0.), (.19, .145, .135)), .06)               # udder
        for x in (-.44, -.31):
            for side in (-1, 1):
                d = smin(d, bone(p, (x, .48, side*.06), (x, .415, side*.062), .016, .012), .02)
    tail = [(-.88, 1.25, 0.), (-.95, 1.10, .01), (-.95, .62, .03)] if not lying else [(-.88, .75, 0.), (-.98, .50, .05), (-.96, .12, .20)]
    d = smin(d, bone(p, tail[0], tail[1], .032, .022), .04)
    d = smin(d, bone(p, tail[1], tail[2], .02, .016), .02)
    d = smin(d, ball(p, np.asarray(tail[2])-[0., .08, 0.], (.038, .13, .038)), .03)
    d = np.minimum(d, horns(p, poll, muzzle))
    return np.maximum(d, .012-p[..., 1]) if lying else np.maximum(d, -p[..., 1])


def noise(p, scale, seed):
    """Smooth 3D value noise in -1..1. Pure."""
    q = p/scale+40.
    i = np.floor(q).astype(int)
    f = q-i
    f = f*f*(3.-2.*f)
    lattice = np.random.default_rng(seed).uniform(-1., 1., (96, 96, 96))
    total = 0.
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                w = np.where(a, f[..., 0], 1-f[..., 0])*np.where(b, f[..., 1], 1-f[..., 1])*np.where(c, f[..., 2], 1-f[..., 2])
                total = total+w*lattice[(i[..., 0]+a) % 96, (i[..., 1]+b) % 96, (i[..., 2]+c) % 96]
    return total


def ramp(x, low, high):
    """0 below low, 1 above high, smooth between. Pure."""
    t = np.clip((x-low)/(high-low), 0., 1.)
    return t*t*(3.-2.*t)


def coat(p, n, pose, breed):
    """The coat's colour (0..1 RGB) at skin points p with normals n. Pure."""
    poll, muzzle = (np.asarray(POSES[pose][k]) for k in ("poll", "muzzle"))
    lying = pose == "cowlie"
    along = kit.unit(muzzle-poll)
    face = (p-poll) @ along                                     # metres from the poll towards the muzzle
    onhead = ramp(face, -.06, .02)*(np.linalg.norm(p-(poll+muzzle)/2., axis=-1) < .42)
    y = p[..., 1]+(.50 if lying else 0.)
    body = p[..., 0]
    patches = noise(p, .34, 5)+.45*noise(p, .13, 6)+.12*noise(p, .035, 7)
    hair = 1.+.07*noise(p*[.35, 1., 1.], .012, 8)+.06*noise(p, .05, 9)
    white, cream = np.array([.80, .77, .69]), np.array([.74, .68, .58])

    def mix(a, b, t):
        return a*(1.-t[..., None])+b*t[..., None]
    if breed == "fleck":
        red = np.array([.43, .19, .075])
        base = mix(white*np.ones_like(p), red, ramp(patches+.42-.9*ramp(-y, -.72, -.45), -.04, .04))
        base = mix(base, white, onhead)
        base = mix(base, red, onhead*ramp(.045-np.abs(face-.17)+.03*patches, 0., .02)*ramp(np.abs(p[..., 2]-poll[2]), .05, .08)*.8)
    elif breed == "braun":
        brown, dark = np.array([.40, .30, .21]), np.array([.17, .125, .09])
        base = mix(brown*np.ones_like(p), dark, np.clip(ramp(body, .35, 1.1)*.75+.5*ramp(-y, -.60, -.2)+.15*patches, 0., 1.))
        base = mix(base, cream, .55*ramp(-n[..., 1], .3, .9)*ramp(y, .45, .6))
    else:
        chestnut = np.array([.30, .10, .05])
        stripe = np.maximum(ramp(y+.05*patches, 1.24, 1.30)*(body < .62), ramp(-body+.04*patches, .74, .82))
        belly = ramp(-y+.05*patches, -.66, -.58)*ramp(np.abs(p[..., 2]), .33, .2)*ramp(y, .5, .56)
        base = mix(chestnut*np.ones_like(p), white, np.clip(np.maximum(stripe, belly), 0., 1.)*(1.-onhead))
    # Muzzle, its pale ring, eyes, udder, hooves and horns.
    tip = np.linalg.norm(muzzle-poll)
    nose = ramp(face, tip-.075, tip-.045)*(onhead > .5)
    if breed == "braun":
        base = mix(base, cream*1.1, ramp(face, tip-.15, tip-.10)*(onhead > .5))
    base = mix(base, np.array([.50, .29, .25]) if breed == "fleck" else np.array([.10, .08, .075]), nose)
    up = kit.unit(np.cross(Z, along))
    up = up if up[1] > 0 or abs(up[1]) < .3 and up[0] > 0 else -up
    for side in (-1, 1):
        eye = np.linalg.norm(p-(poll+.17*along+.038*up+side*.112*Z), axis=-1)
        base = mix(base, np.array([.025, .018, .015]), 1.-ramp(eye, .020, .028))
        nostril = np.linalg.norm(p-(muzzle+.005*along+.02*up+side*.035*Z), axis=-1)
        base = mix(base, np.array([.05, .03, .03]), 1.-ramp(nostril, .012, .022))
    if not lying:
        udder = np.linalg.norm((p-[-.37, .53, 0.])/[.21, .14, .15], axis=-1)
        base = mix(base, np.array([.62, .42, .36]), 1.-ramp(udder, .95, 1.12))
        base = mix(base, np.array([.07, .055, .045]), ramp(-p[..., 1], -.075, -.06))
        base = base*(1.-.25*ramp(-p[..., 1], -.32, -.1)[..., None])                 # muddy feet
    horn = horns(p, poll, muzzle)
    base = mix(base, mix(np.array([.66, .58, .44])*np.ones_like(p), np.array([.12, .10, .08]), ramp(p[..., 1]-poll[1], .06, .14)),
               1.-ramp(horn, .002, .008))
    return np.clip(base*hair[..., None], 0., 1.)


def skin(pose):
    """The cow as (vertices, quads) of its distance field, then decimated and unwrapped: a Blender object."""
    import openvdb
    low, high = np.array([-1.15, -.04, -.62]), np.array([1.85, 1.72, .62])
    axes = [np.arange(a, b, CELL) for a, b in zip(low, high)]
    field = np.empty([len(a) for a in axes], np.float32)
    for k in range(0, len(axes[0]), 24):
        p = np.stack(np.meshgrid(axes[0][k:k+24], axes[1], axes[2], indexing="ij"), axis=-1)
        field[k:k+24] = cow(p, pose)
    grid = openvdb.FloatGrid(CELL*4)
    grid.copyFromArray(np.clip(field, -CELL*4, CELL*4))
    points, quads = grid.convertToQuads(0.)
    points = points*CELL+low
    data = bpy.data.meshes.new(pose)
    blender = np.column_stack((points[:, 0], -points[:, 2], points[:, 1]))
    data.from_pydata(blender.tolist(), [], quads[:, ::-1].tolist())
    data.validate()
    obj = bpy.data.objects.new(f"alpine_{pose} {pose}", data)
    bpy.context.scene.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    less = obj.modifiers.new("less", "DECIMATE")
    less.ratio = TRIANGLES/(2.*len(quads))
    bpy.ops.object.modifier_apply(modifier=less.name)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.mesh.quads_convert_to_tris()
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=.006)
    bpy.ops.object.mode_set(mode="OBJECT")
    obj.data.polygons.foreach_set("use_smooth", [True]*len(obj.data.polygons))
    return obj


def paint(obj, pose):
    """The coats of obj, painted texel by texel over its UVs: {breed: image array}."""
    data = obj.data
    v = np.array([x.co[:] for x in data.vertices])
    v = np.column_stack((v[:, 0], v[:, 2], -v[:, 1]))
    tri = np.array([p.vertices[:] for p in data.polygons])
    uv = np.array([x.uv[:] for x in data.uv_layers[0].data]).reshape(-1, 3, 2)*COAT
    where = np.full((COAT, COAT, 3), np.nan)
    for corners, flat in zip(v[tri], uv):
        a, b = np.floor(flat.min(axis=0)-1.5).astype(int).clip(0), np.ceil(flat.max(axis=0)+1.5).astype(int).clip(None, COAT)
        gx, gy = np.meshgrid(np.arange(a[0], b[0])+.5, np.arange(a[1], b[1])+.5)
        e, f = flat[1]-flat[0], flat[2]-flat[0]
        area = e[0]*f[1]-e[1]*f[0]
        if abs(area) < 1e-9 or not gx.size:
            continue
        s = ((gx-flat[0, 0])*f[1]-(gy-flat[0, 1])*f[0])/area
        t = (e[0]*(gy-flat[0, 1])-e[1]*(gx-flat[0, 0]))/area
        inside = (s > -.6/max(np.abs(e).max(), 1.)) & (t > -.6/max(np.abs(f).max(), 1.)) & (s+t < 1.+1./max(np.abs(e).max(), np.abs(f).max(), 1.))
        spot = corners[0]+s[..., None]*(corners[1]-corners[0])+t[..., None]*(corners[2]-corners[0])
        where[gy[inside].astype(int), gx[inside].astype(int)] = spot[inside]
    known = ~np.isnan(where[..., 0])
    p = where[known]
    step = .006
    n = np.stack([cow(p+step*axis, pose)-cow(p-step*axis, pose) for axis in (X, Y, Z)], axis=-1)
    n /= np.maximum(np.linalg.norm(n, axis=-1, keepdims=True), 1e-6)
    # Ambient occlusion out of the field itself: how much nearer the skin is than it would be in the open.
    open_ = sum(np.clip(cow(p+reach*n, pose)/reach, 0., 1.) for reach in (.04, .10, .22))/3.
    result = {}
    for breed in COATS:
        colour = coat(p, n, pose, breed)*(.45+.55*open_)[:, None]
        image = np.zeros((COAT, COAT, 3))
        image[known] = colour
        filled = known.copy()
        for _ in range(8):                                      # bleed over the island borders for the mipmaps
            for axis, shift in ((0, 1), (0, -1), (1, 1), (1, -1)):
                near, colours = np.roll(filled, shift, axis), np.roll(image, shift, axis)
                take = near & ~filled
                image[take] = colours[take]
                filled |= take
        image[~filled] = colour.mean(axis=0)
        # Linear light to sRGB, rows top down.
        result[breed] = (np.clip(image, 0., 1.)**(1./2.2)*255.).astype(np.uint8)[::-1]
    return result


def save(pixels, path):
    """Write an sRGB uint8 array as JPEG through Blender."""
    h, w = pixels.shape[:2]
    image = bpy.data.images.new("coat", w, h)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., :3] = pixels[::-1]/255.
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw, image.file_format = str(path), "JPEG"
    image.save(quality=90)
    bpy.data.images.remove(image)


def bell(pose):
    """The collar around the neck and its brass bell."""
    mesh = Mesh()
    poll = np.asarray(POSES[pose]["poll"])
    base = np.array([.66, .60 if pose == "cowlie" else 1.10, 0.])
    middle = (base+poll)/2.+np.array([.03, .03 if pose == "cowgraze" else -.02, 0.])
    axis = kit.unit(poll-base)
    side, down = Z, kit.unit(np.cross(Z, axis))
    down = down if down[1] < 0 else -down
    # The strap lies on the skin: each corner goes out from the neck's middle until the distance field clears it.
    reach = np.arange(.08, .42, .004)
    ring = []
    for t in np.linspace(0., 2*pi, 25):
        ray = cos(t)*side+sin(t)*down
        inside = cow(middle+reach[:, None]*ray, pose) < .012
        ring.append(middle+reach[np.argmin(inside)]*ray)
    for a, b in zip(ring, ring[1:]):
        mesh.beam("leather", a, b, .012, .045, up=axis)
    hang = ring[6]+.01*down
    for k in range(10):
        a, b = 2*pi*k/10, 2*pi*(k+1)/10
        low = [hang+np.array([.062*cos(t), -.15, .075*sin(t)]) for t in (a, b)]
        high = [hang+np.array([.038*cos(t), 0., .045*sin(t)]) for t in (a, b)]
        mesh.quad("brass", [low[1], low[0], high[0], high[1]], smooth=True)
        mesh.quad("brass", [hang, high[1], high[0]], smooth=True)
    return mesh


def trough():
    """A hollowed log on two sleepers, fed by a spring post."""
    rng = np.random.default_rng(1821)
    mesh = Mesh()
    for x in (-1., 1.):
        mesh.box("greywood", (x, .06, 0.), (.25, .5, .8), grain=2, rng=rng)
    for side in (-1, 1):
        mesh.box("greywood", (0., .46, side*.28), (3., .42, .09), grain=0, rng=rng)
        mesh.box("greywood", (side*1.46, .46, 0.), (.09, .42, .5), grain=1, rng=rng)
    mesh.box("greywood", (0., .29, 0.), (2.9, .08, .5), grain=0, rng=rng)
    mesh.box("water", (0., .58, 0.), (2.84, .02, .48))
    mesh.log("larch", (1.7, -.5, 0.), (1.7, 1.45, 0.), .12, 12, rng=rng)
    mesh.log("larch", (1.85, 1.12, 0.), (1.1, 1.02, 0.), .04, 8, rng=rng)
    mesh.log("water", (1.12, 1.01, 0.), (1.09, .58, 0.), .012, 6)
    return mesh


def cross():
    """The wayside cross: a larch post with its crossbeam under two boards of shingles, flowers at its foot."""
    rng = np.random.default_rng(1823)
    mesh = Mesh()
    mesh.box("larch", (0., 1.2, 0.), (.16, 3.6, .13), grain=1, rng=rng)
    mesh.box("larch", (0., 2.25, 0.), (1.2, .14, .12), grain=0, rng=rng)
    for side in (-1, 1):
        a, b = np.array([0., 3.16, 0.]), np.array([side*.95, 2.45, 0.])
        along = kit.unit(b-a)
        mesh.box("shingle", (a+b)/2., (np.linalg.norm(b-a)+.1, .05, .62), np.stack((along, np.cross(Z, along), Z)), grain=0, rng=rng)
        mesh.box("larch", (side*.11, 2.25, -.09), (.05, .3, .04), grain=1, rng=rng)
    # A simple carved relief in lighter wood.
    mesh.box("greywood", (0., 2.05, -.09), (.1, .62, .05), grain=1, rng=rng)
    mesh.box("greywood", (0., 2.27, -.09), (.72, .06, .05), grain=0, rng=rng)
    mesh.box("ashlar", (0., -.05, 0.), (.8, .5, .7), rng=rng)
    for _ in range(26):
        x, z = rng.uniform(-.34, .34), rng.uniform(-.42, -.2)
        mesh.blob("leaf", (x, .24, z), .07, rng=rng)
        mesh.blob("geranium" if rng.random() < .6 else "paint", (x, .31+rng.uniform(0, .05), z), .04, rng=rng)
    return mesh


def signpost():
    """A hiking signpost: yellow arrows to three sides on a round larch post."""
    rng = np.random.default_rng(1825)
    mesh = Mesh()
    mesh.log("greywood", (0., -.6, 0.), (0., 2.6, 0.), .06, 10, rng=rng)
    for y, turn, length in ((2.4, .25, .75), (2.2, 2.9, .85), (2.0, .55, .7), (1.8, 4.4, .75)):
        a = np.array([cos(turn), 0., sin(turn)])
        n = np.cross(a, Y)
        for sign in (-1, 1):
            o = np.array([0., y, 0.])+sign*n*.075
            corners = [o-.08*a-.08*Y, o+length*a-.08*Y, o+(length+.11)*a, o+length*a+.08*Y, o-.08*a+.08*Y]
            mesh.quad("yellow", corners if sign > 0 else corners[::-1], grain=a)
            for k in range(2):
                line = o+sign*n*.004+(.03-.055*k)*Y
                c = [line+.02*a-.014*Y, line+(length-.12-.15*k)*a-.014*Y, line+(length-.12-.15*k)*a+.014*Y, line+.02*a+.014*Y]
                mesh.quad("iron", c if sign > 0 else c[::-1], grain=a)
    return mesh


def chapel():
    """A limed chapel of 5 x 8 m, its door towards -z, a ridge turret with an onion dome."""
    rng = np.random.default_rng(1827)
    mesh = Mesh()
    hx, hz, top = 4., 2.5, 3.5
    mesh.box("plaster", (0., (top-DEEP)/2, 0.), (2*hx, top+DEEP, 2*hz), rng=rng)
    mesh.box("rubble", (0., -DEEP/2+.2, 0.), (2*hx+.1, DEEP+.4, 2*hz+.1), rng=rng)
    for side in (-1, 1):
        points = [(side*hx, top, -hz), (side*hx, top, hz), (side*hx, top+hz*tan(PITCH), 0.)]
        mesh.quad("plaster", points if side < 0 else points[::-1], grain=Z)
    gable_roof(mesh, -hx, hx, -hz, hz, top, rng, eave=.55, gables=(.45, .45), guards=False)
    for x in (-1.6, 1.2):
        for side in (-1, 1):
            window(mesh, (x, 2., side*(hz+.01)), side*Z, rng, width=.6, height=1.2, shutters=False, flowers=False)
    mesh.box("ashlar", (-hx-.03, 1.15, 0.), (.12, 2.6, 1.5), rng=rng)
    mesh.box("larch", (-hx-.1, 1.05, 0.), (.08, 2.2, 1.1), grain=1, rng=rng)
    mesh.box("ashlar", (-hx-.5, -.05, 0.), (1., .3, 1.9), rng=rng)
    ridge = top+hz*tan(PITCH)
    mesh.box("plaster", (-hx+1.1, ridge+.7, 0.), (1.3, 2.4, 1.3), rng=rng)
    for n in (X, -X, Z, -Z):
        mesh.box("iron", np.array([-hx+1.1, ridge+1.2, 0.])+.645*n, np.where(np.abs(n) > 0, .04, .4)+np.array([0., .4, 0.]))
    mesh.box("larch", (-hx+1.1, ridge+1.95, 0.), (1.5, .12, 1.5), rng=rng)
    onion(mesh, (-hx+1.1, ridge+2., 0.), .85, rng)
    result = Mesh()
    result.extend(mesh, axes=np.stack((Z, Y, -X)))
    return result


def woodpile():
    """Split logs stacked between four posts under a strip of boards."""
    rng = np.random.default_rng(1829)
    mesh = Mesh()
    for x in (-1.9, 1.9):
        mesh.box("greywood", (x, .6, 0.), (.1, 2., .12), grain=1, rng=rng)
    for row in range(9):
        for k in range(22):
            r = rng.uniform(.07, .088)
            at = (-1.74+k*.166+(row % 2)*.07, .09+row*.145)
            if at[0] > 1.8:
                continue
            mesh.log("larch", (*at, -.45+rng.uniform(-.04, .04)), (*at, .45+rng.uniform(-.04, .04)), r, 7, rng=rng)
    mesh.box("greywood", (0., 1.5, 0.), (4.3, .05, 1.25), np.stack((X, kit.unit((0., 1., .12)), kit.unit((0., -.12, 1.)))), grain=0, rng=rng)
    return mesh


def boulder(radii, seed, centre=(0., 0., 0.), mesh=None):
    """A limestone block: a ball cut by random planes, roughened, each face mapped in metres along its main plane."""
    import bmesh
    rng = np.random.default_rng(seed)
    mesh = mesh or Mesh()
    ball_ = bmesh.new()
    bmesh.ops.create_icosphere(ball_, subdivisions=4, radius=1.)
    v = np.array([x.co[:] for x in ball_.verts])
    f = [[x.index for x in face.verts] for face in ball_.faces]
    ball_.free()
    for _ in range(15):
        n = kit.unit(rng.normal(size=3))
        over = v @ n-rng.uniform(.62, .88)
        v = v-np.maximum(over, 0.)[:, None]*n*.93
    v = v*radii
    v *= 1.+.035*noise(v, .5*max(radii), seed)[:, None]+.018*noise(v, .16*max(radii), seed+1)[:, None]
    v = v+np.asarray(centre)+[0., .42*radii[1], 0.]
    for face in f:
        p = v[face]
        n = np.cross(p[1]-p[0], p[2]-p[0])
        k = int(np.abs(n).argmax())
        uv = p[:, [2, 1]] if k == 0 else p[:, [0, 2]] if k == 1 else p[:, [0, 1]]
        mesh.face("limestone", p, uv, smooth=True)
    return mesh


def boulders():
    """A group of five blocks fallen together."""
    mesh = Mesh()
    for k, (radii, at) in enumerate((((1.3, .9, 1.), (0., 0., 0.)), ((.7, .6, .8), (1.7, 0., .6)), ((.5, .35, .45), (-1.4, 0., .9)),
                                     ((.35, .3, .4), (.8, 0., -1.2)), ((.28, .2, .25), (2.2, 0., -.5)))):
        boulder(np.array(radii), 1840+k, at, mesh)
    return mesh


def flowers(kinds, seed):
    """A patch of flowers thinning out from its middle. kinds: (material, share, radius of the head in metres)."""
    rng = np.random.default_rng(seed)
    mesh = Mesh()
    for _ in range(130):
        pick = rng.random()*sum(share for _, share, _ in kinds)
        for material, share, size in kinds:
            pick -= share
            if pick <= 0.:
                break
        away, turn = 1.5*rng.random()**.6, rng.uniform(0., 2*pi)
        head = np.array([away*cos(turn), rng.uniform(.2, .36), away*sin(turn)])
        n = kit.unit((rng.uniform(-.5, .5), 1., rng.uniform(-.5, .5)))
        a = kit.unit(np.cross(n, X))
        b = np.cross(n, a)
        rim = [head+size*rng.uniform(.85, 1.15)*(cos(t)*a+sin(t)*b)+.25*size*n for t in np.arange(6)*pi/3]
        for k in range(6):
            corners = [head, rim[k], rim[(k+1) % 6]]
            mesh.quad(material, corners)
            mesh.quad(material, corners[::-1])
        if material == "paint":
            mesh.quad("arnica", [head+.012*n+.3*size*(cos(t)*a+sin(t)*b) for t in -np.arange(5)*2*pi/5])
        foot = head*[1., 0., 1.]-.05*Y
        mesh.quad("leaf", [foot-.006*a, foot+.006*a, head])
        mesh.quad("leaf", [foot+.006*a, foot-.006*a, head])
    return mesh


def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    folder = None
    if "--preview" in args:
        folder = Path(args[args.index("--preview")+1])
        args = [a for a in args if a not in ("--preview", str(folder))]
        folder.mkdir(parents=True, exist_ok=True)
    builders = {"alpine_trough": trough, "alpine_cross": cross, "alpine_signpost": signpost, "alpine_chapel": chapel,
                "alpine_woodpile": woodpile, "alpine_boulder": lambda: boulder(np.array([1.5, 1.2, 1.2]), 1831),
                "alpine_boulderflat": lambda: boulder(np.array([1.7, .6, 1.1]), 1833), "alpine_boulders": boulders,
                "alpine_arnica": lambda: flowers((("arnica", 3., .035), ("paint", .6, .026)), 1851),
                "alpine_daisies": lambda: flowers((("paint", 3., .028), ("clover", 1., .02)), 1852),
                "alpine_bells": lambda: flowers((("bell", 2., .024), ("clover", 1.2, .022), ("arnica", .7, .026)), 1853)}
    for name in args or [*("alpine_"+pose for pose in POSES), *builders]:
        reset()
        pose = name.removeprefix("alpine_")
        if pose in POSES:
            obj = skin(pose)
            coats = paint(obj, pose)
            for breed, pixels in coats.items():
                save(pixels, MUSIC/f"{name}_{breed}.jpg")
            objs = [obj, *kit.objects(bell(pose), name)]
            material = bpy.data.materials.new("cow")
            obj.data.materials.append(material)
        else:
            objs = kit.objects(builders[name](), name)
        kit.export(MUSIC/(name+".glb"), objs)
        print(f"Written {MUSIC/(name+'.glb')}: {sum(len(o.data.vertices) for o in objs)} vertices", flush=True)
        if not folder:
            continue
        if pose in POSES:
            material.use_nodes = True
            nodes = material.node_tree.nodes
            texture = nodes.new("ShaderNodeTexImage")
            material.node_tree.links.new(texture.outputs[0], nodes["Principled BSDF"].inputs["Base Color"])
            nodes["Principled BSDF"].inputs["Roughness"].default_value = .85
            for breed in COATS:
                texture.image = bpy.data.images.load(str(MUSIC/f"{name}_{breed}.jpg"))
                preview(objs, folder/f"{name}_{breed}.png", (2.6, 1.7, -3.4), (.25, .75, 0.), lens=45.)
        else:
            size = max(max(abs(c) for c in corner) for o in objs for corner in o.bound_box)
            preview(objs, folder/(name+".png"), (-1.6*size, 1.1*size+.5, -2.2*size), (0., .42*size, 0.), lens=40.)


if __name__ == "__main__":
    main()
