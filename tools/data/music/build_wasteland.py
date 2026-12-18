"""Rebuild the modular Desert library with blender -b -P tools/data/music/build_wasteland.py.

X crosses the deck, Y runs along it from 0 to 18 m, Z points up. Independent
equipment occupies the right socket. The track assembler mirrors it for the left.
Layout translations are only for the Blender contact sheet, removed by export_mars.
"""
from pathlib import Path
from math import cos, sin, tau

import bpy
import numpy as np
from mathutils import Vector

RNG = np.random.default_rng(854)
STEEL, RUST, IVORY, RED, SAND, ROCK, BLACK, STRIPE = range(8)


def atlas():
    """Pack eight swatches with pitted metal, flaking paint, wind streaks and mineral bands."""
    n = 512
    y, x = np.mgrid[0:n, 0:n]/n

    def noise(h, w):
        """Bilinear value noise sampled at pixel centres."""
        data = RNG.standard_normal((h+1, w+1))
        i, j = (x*w).astype(int), (y*h).astype(int)
        a, b = x*w-i, y*h-j
        return sum(data[j+v, i+u]*p*q for u, p in enumerate((1-a, a)) for v, q in enumerate((1-b, b)))

    grain = noise(10, 10)*.09+noise(44, 44)*.085+noise(150, 150)*.07+noise(n, n)*.063
    rust = np.clip((grain+.04*noise(6, 96)-.10)*6., 0, 1)
    colours = [(67, 68, 66), (159, 78, 40), (211, 186, 130), (177, 52, 23),
               (210, 156, 95), (146, 78, 50), (36, 31, 31), (228, 159, 57)]
    tiles = []
    for k, colour in enumerate(colours):
        rgb = np.broadcast_to(np.array(colour, float), (n, n, 3)).copy()
        if k in (ROCK, SAND):
            phase = y*160+noise(5, 6)*1.8
            rgb *= (1+.093*np.sin(phase)+noise(76, 5)*.11+noise(17, 3)*.10)[..., None]
            if k == ROCK:
                # Deep mineral seams run along the bedding rather than down each column.
                rgb *= (1-.21*np.exp(-12*np.sin(.29*phase)**2))[..., None]
        else:
            if k == STRIPE:
                rgb[(x+y)*6%1 < .46] = colours[BLACK]
            rgb += (np.array(colours[RUST])*.7-rgb)*rust[..., None]
            rgb *= (1.+noise(6, 130)*.065)[..., None]
            # Recessed seams and rows of rivets in sheet steel.
            for edge in (.025, .975):
                rgb[abs(y-edge) < .005] *= .48
                rgb[(x*12%1-.5)**2+((y-edge)*12)**2 < .009] *= 1.65
        tiles.append(rgb*(1+grain)[..., None])
    pixels = np.vstack([np.hstack(tiles[:4]), np.hstack(tiles[4:])])
    image = bpy.data.images.new("Ochre and oxide", n*4, n*2, alpha=False)
    rgba = np.ones((2*n, 4*n, 4), dtype='f')
    rgba[:, :, :3] = np.clip(pixels/255., 0, 1)
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    return image


class Part:
    """One selectable, textured module with a local mounting origin."""

    def __init__(self):
        self.v, self.f, self.uv = [], [], []

    def face(self, points, tile):
        """Add a flat polygon in one padded atlas cell."""
        self.f.append(tuple(range(len(self.v), len(self.v)+len(points))))
        self.v.extend(points)
        if len(points) == 4:
            coords = ((0, 0), (1, 0), (1, 1), (0, 1))
        else:
            coords = [(.5+.5*cos(tau*i/len(points)), .5+.5*sin(tau*i/len(points))) for i in range(len(points))]
        self.uv.extend([((tile%4+.012+.976*u)/4, (tile//4+.012+.976*v)/2) for u, v in coords])

    def rod(self, a, b, r, tile=STEEL, sides=8):
        """Tube or rectangular bar between two sockets."""
        a, b = Vector(a), Vector(b)
        w = (b-a).normalized()
        u = w.cross(Vector((0, 0, 1)) if abs(w.z)<.99 else Vector((0, 1, 0))).normalized()
        v = w.cross(u)
        if isinstance(r, tuple):
            ring = [i*r[0]*u/2+j*r[1]*v/2 for i, j in ((-1,-1),(1,-1),(1,1),(-1,1))]
        else:
            ring = [r*(cos(tau*i/sides)*u+sin(tau*i/sides)*v) for i in range(sides)]
        for p, q in zip(ring, ring[1:]+ring[:1]):
            self.face([a+p, a+q, b+q, b+p], tile)
        self.face([a+p for p in reversed(ring)], tile)
        self.face([b+p for p in ring], tile)

    def box(self, x, y, z, w, d, h, tile=STEEL):
        self.rod((x,y,z-h/2), (x,y,z+h/2), (w,d), tile)

    def save(self, role, location=(0, 0, 0)):
        """Store an editable mesh and its export role."""
        mesh = bpy.data.meshes.new(role)
        mesh.from_pydata(self.v, [], self.f)
        mesh.update()
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            uv.data[loop.index].uv = self.uv[loop.vertex_index]
        obj = bpy.data.objects.new(role, mesh)
        obj["module"] = True
        obj.location = location
        bpy.context.scene.collection.objects.link(obj)
        mat = bpy.data.materials.new(role)
        mat.use_nodes = True
        tex = mat.node_tree.nodes.new("ShaderNodeTexImage")
        tex.image = IMAGE
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        mesh.materials.append(mat)


def bridges():
    """Shoulder frames, three different overhead crossings and a suspended portal sign."""
    frame, lens, flag = Part(), Part(), Part()
    for side in (-1, 1):
        x = side*7.7
        frame.box(x, 9, 3.8, .38, .56, 9.6, RUST)
        frame.box(x, 9, .8, .7, .85, 2.2, STRIPE)
        frame.rod((x,9,5.1), (side*4.85,9,8.1), (.31,.26))
        frame.rod((x,0,4.7), (x,18,4.7), .23, IVORY)
        frame.rod((x,0,5.3), (x,18,5.3), .16, RUST)
        # Bundled conduits trace the bottom of the collision lining between uprights.
        for h in (.48, .98):
            frame.rod((x,0,h), (x,18,h), .24, RUST)
        for h in (4.7, 5.3):
            frame.rod((x,8.7,h), (x,9.3,h), .31, STEEL)
        frame.box(side*2.35,9,7.88,1.8,1,.42)
        lens.box(side*2.35,9,7.62,1.55,.8,.14,IVORY)
        flag.box(x,0,4,.58,.68,10,RED)
        flag.box(x,0,1.6,.72,.86,2.1,STRIPE)
        flag.rod((x,0,4.4), (side*3.1,0,8.55), (.35,.38), RUST)
        flag.rod((side*2.6,-1,7.1), (side*2.6,0,8.7), (.22,.22))
    frame.box(0,9,8.16,16,.48,.36)
    flag.box(0,0,8.6,16.3,.83,.68,STEEL)
    flag.box(0,-.96,6.65,6.4,.34,1.53)
    frame.save("arch")
    flag.save("gate")
    lens.save("glass")
    truss, pipes, shade = Part(), Part(), Part()
    for h in (8.5, 10.2):
        truss.box(0,9,h,16.4,.56,.26,RUST)
    for i in range(10):
        truss.rod((-8+i*1.6,9,8.5+i%2*1.7), (-6.4+i*1.6,9,10.2-i%2*1.7), (.18,.18), IVORY)
    for y, h, r, colour in ((8.6,9,.62,RUST),(10,8.85,.49,IVORY),(7.5,8.7,.35,BLACK)):
        pipes.rod((-9,y,h), (9,y,h), r, colour, 12)
        for x in (-7.6,-3,3,7.6):
            pipes.rod((x-.1,y,h), (x+.1,y,h), r+.1, STEEL, 12)
    for i in range(17):
        shade.box(0,4+i*.58,8.52,16+.4*sin(i),.48,.13, (IVORY, RUST, RUST, STEEL)[i%4])
    for x in (-7.6,7.6,-3,3):
        shade.box(x,8.6,8.35,.2,10.5,.23)
    truss.save("truss")
    pipes.save("pipes", (0,18,0))
    shade.save("shade", (0,-18,0))


def crowns():
    """Distinct silhouettes over the same six-metre sign backing plate."""
    header, crane, vents = Part(), Part(), Part()
    for i, z in enumerate((9.4,10.6)):
        header.rod((-8,0,z), (8,0,z), .58, IVORY if i else RED, 12)
        for x in (-7.7,-4,4,7.7):
            header.rod((x-.14,0,z), (x+.14,0,z), .71, STEEL, 12)
    for side in (-1,1):
        for i in range(3):
            x = side*(7.6-i*1.25)
            height = 10.1+i*1.9+(1.8 if side>0 else 0)
            vents.rod((x,0,8.8),(x,0,height),.51,RUST,12)
            vents.rod((x,0,height-.53),(x,0,height),.59,BLACK,12)
            vents.rod((x,0,height-.85),(x,0,height-.66),.53,IVORY,12)
        vents.box(side*6,0,9.55,4.6,1.3,.64,STRIPE)
    crane.box(-6.3,0,12.4,.74,.72,8.1,RUST)
    crane.rod((-8,0,10.2),(7.7,0,13.4),(.45,.6),IVORY)
    crane.rod((-6.3,0,16.3),(7.7,0,13.4),.088,BLACK)
    crane.rod((-6.3,0,16.3),(-8,0,9),.088,BLACK)
    for i in range(9):
        x = i*1.55-6.2
        crane.rod((x,0,8.85),(x-1,0,10.2+(x+7)*.204),(.18,.21),RED)
    for i, (name, obj) in enumerate(zip(("header","crane","vents"),(header,crane,vents))):
        obj.save(name, (0, (i-1)*18, 0))


def plant():
    """Four interchangeable installations with galleries, flanges, pipes and ladders."""
    for k, (role, radius, height, paint) in enumerate((
            ("tank",2.32,8,IVORY), ("column",1.14,25,RUST), ("flare",.42,19,BLACK), ("still",1.61,14,RED))):
        m = Part()
        x = 10.15
        m.rod((x,9,-2), (x,9,height), radius, paint, 16)
        for h in np.arange(.7,height,3.2):
            m.rod((x,9,h), (x,9,h+.18), radius+.12, STEEL, 16)
        for h in (height*.53, height-.4):
            m.rod((x,9,h), (x,9,h+.17), radius+.6, STEEL, 16)
            for i in range(12):
                a, b = tau*i/12, tau*(i+1)/12
                u, v = x+(radius+.55)*cos(a),9+(radius+.55)*sin(a)
                m.rod((u,v,h), (u,v,h+1.1), .044, IVORY, 5)
                m.rod((u,v,h+1.1), (x+(radius+.55)*cos(b),9+(radius+.55)*sin(b),h+1.1), .045, RED, 5)
        for dx in (-.31,.31):
            m.rod((x+dx,8.34-radius,0), (x+dx,8.34-radius,height+1), .065, STEEL, 6)
        for h in np.arange(.2,height+1,.48):
            m.box(x,8.34-radius,h,.65,.08,.07,IVORY)
        for i in range(3):
            y = 10.4+radius+i*.52
            m.rod((x,y,-1), (x,y,height*.6-i), .19, (RED,IVORY,STEEL)[i])
            m.rod((x,y,height*.6-i), (x,9,height*.6-i), .19, (RED,IVORY,STEEL)[i])
        if role=="flare":
            m.rod((x,9,height), (x,9,height+1), .68, RED, 12)
        m.save(role, (0,18*(k-1),0))


def pump():
    """A walking beam with a curved horsehead, eccentric drive and two connecting rods."""
    base, beam, crank, link = Part(), Part(), Part(), Part()
    base.box(0,0,-1.7,11,4,3.6,ROCK)
    base.box(0,0,.26,10,3.1,.42,STEEL)
    for side in (-1,1):
        for x in (-2,2):
            base.rod((x,side*1.15,.42), (0,side*.54,5.7), (.29,.33), RUST)
        base.box(0,side*.93,2.6,2.64,.15,.25)
        base.box(-4.15,side*.45,1.45,2,.75,2.1,RED)
        crank.rod((-5.08,side*.95,2.3), (-3.2,side*.95,2.3), (.45,.33), RED)
        crank.rod((-5.08,side*.77,2.3), (-5.08,side*1.13,2.3), .64, RUST, 12)
        link.rod((-3.2,side*1.23,2.3), (-3.2,side*1.23,5.7), .105, IVORY)
    base.rod((0,-1,5.7),(0,1,5.7),.38,STEEL)
    base.rod((4.55,0,.3),(4.55,0,2.5),.36,RED)
    base.rod((4.55,0,2.4),(4.55,0,5.7),.085,IVORY)
    base.rod((4.55,0,2.32),(4.55,0,2.55),.48,STEEL)
    crank.rod((-3.2,-1.34,2.3),(-3.2,1.34,2.3),.15,STEEL)
    beam.box(.24,0,5.7,7.6,.63,.54,RUST)
    beam.box(.24,0,6.02,7.6,.86,.12,IVORY)
    beam.rod((-3.2,-1.37,5.7),(-3.2,1.37,5.7),.24)
    # The cable runs up the tangent of an arc centred on the beam bearing.
    for i in range(-5,6):
        beam.box(4.05-.016*i*i,0,5.7+i*.365,1.05,1.1,.38,RED)
    for role, part in zip(("pump","beam","crank","link"),(base,beam,crank,link)):
        part.save(role, (-16,5,0))


def outcrop(m, x, y, w, h, n, tile):
    """Undercut, furrowed sandstone with a broken cap and a buried skirt."""
    shape = RNG.uniform(.68,1.08,n)
    crest = RNG.uniform(.96,1.04,n)
    last = None
    for z, r in ((-.36,1.2),(.08,1.15),(.23,.89),(.6,.81),(.66,.7),(.78,.8),(.96,.75),(1,.57)):
        width = shape*r*w*RNG.uniform(.94,1.04,n)
        row = [(x+width[i]*cos(tau*i/n)+.13*z*w, y+width[i]*.66*sin(tau*i/n),
                z*crest[i]*h) for i in range(n)]
        if last:
            for i in range(n):
                m.face([last[i-1],last[i],row[i],row[i-1]], tile)
        last = row
    for i in range(n):
        m.face([row[i-1],row[i],(x,y,h)], tile)


def desert():
    """Clustered escarpment, desert pavement, thorn scrub and a stranded wheel assembly."""
    rock, rubble, scrap, brush = Part(), Part(), Part(), Part()
    for x,y,w,h in ((0,0,13,16),(-11,1,6,12),(9,2,7,19),(13,-1,4,10),(-5,-6,5,6)):
        outcrop(rock,x,y,w,h,18,ROCK)
    butte, ridge = Part(), Part()
    for x,y,w,h in ((0,0,8,24),(-6,2,4,19),(5,-1,6,8)):
        outcrop(butte,x,y,w,h,16,ROCK)
    for i, h in enumerate((5,8,9,13,12,11,6)):
        outcrop(ridge,i*5-15,2*sin(i),7,h,12,ROCK)
    butte.save("butte", (-38,-5,0))
    ridge.save("ridgeback", (-38,-22,0))
    for i in range(6):
        outcrop(rubble, RNG.uniform(-2,2), RNG.uniform(-1,1), 1.52/(1+i*.36), 1.15/(1+i*.52), 7, ROCK)
    for x in (-1.6,1.6):
        scrap.rod((x,-1,-.38),(x,1,-.38),.39,BLACK)
        scrap.rod((x,-.85,.28),(x,-.41,.28),.63,BLACK,12)
        scrap.rod((x,-.88,.28),(x,-.39,.28),.31,RUST)
    scrap.box(0,0,.22,4.45,1.44,.45,RUST)
    scrap.box(.3,0,.63,2.12,1.4,.43,BLACK)
    scrap.box(.3,0,.92,2.4,1.61,.14,IVORY)
    for x in (-.72,1.31):
        scrap.box(x,-.71,.66,.15,.15,.51,RED)
    for i in range(24):
        x,y,h = RNG.uniform(-1.3,1.3), RNG.uniform(-.75,.75), RNG.uniform(.28,1.54)
        brush.rod((0,0,-.64),(x,y,h),.048,ROCK,4)
        brush.rod((x*.7,y*.7,h*.7),(x+.27,y,h+.18),.028,IVORY,4)
    for k, (name, obj) in enumerate(zip(("mesa","scree","wreck","thorn"),(rock,rubble,scrap,brush))):
        obj.save(name, (-42,25,0) if not k else (-16, -k*5, 0))


bpy.ops.wm.read_factory_settings(use_empty=True)
IMAGE = atlas()
bridges()
crowns()
plant()
pump()
desert()
for area in bpy.context.screen.areas:
    if area.type == "VIEW_3D":
        view = area.spaces.active
        view.shading.color_type = "TEXTURE"
        view.region_3d.view_location = (-12, 8, 6)
        view.region_3d.view_distance = 83
bpy.ops.wm.save_as_mainfile(filepath=str(Path(__file__).with_name("song-wasteland.blend")), compress=True)
