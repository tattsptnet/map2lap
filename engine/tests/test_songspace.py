"""Open orbital passages over the Space force field."""
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import songscenery, songstructures


class SpaceTest(unittest.TestCase):
    def test_passages_shuffle_without_repeating_and_fit_short_runs(self):
        from track import songspace
        spans = [(1000*i, 1000*i+92) for i in range(9)]

        def sequence(seed):
            sites = list(songspace.sites(spans, seed))
            self.assertTrue(all(any(a <= at <= b for a, b in spans) for at, *_ in sites))
            return [role for _, role, *_ in sites if role in ("carrier", "geode", "mirror")]

        order = sequence("orion")
        self.assertEqual(order, sequence("orion"))
        self.assertNotEqual(order, sequence("andromeda"))
        self.assertEqual(len(order), 9)
        for i in range(0, 9, 3):
            self.assertEqual(set(order[i:i+3]), {"carrier", "geode", "mirror"})
        self.assertTrue(all(a != b for a, b in zip(order, order[1:])))

    def test_all_modules_clear_banked_variable_width_deck_and_keep_the_sky_open(self):
        d = np.arange(0., 4001., 2.)
        centre = np.column_stack((0*d, 0*d, -d))
        right = np.array([.98, np.sqrt(1-.98**2), 0.])
        edge = np.linspace(4., 15., len(d))[:, None]*right
        vertices = np.stack((centre-edge, centre, centre+edge), axis=1).reshape(-1, 3)
        mats, images, nodes = songscenery.scenery(vertices, 0, field=(9., 12.), world="space", seed="orion")
        self.assertNotIn("music_tunnel.png", dict(images))
        self.assertEqual([name for name, _ in images].count("music_orbital.png"), 1)
        self.assertFalse(any(n.name.startswith(("1WALL_music_tunnel", "nocol_music_portal", "M2L_TURBINE")) for n in nodes))
        self.assertTrue(any(n.name.startswith("1WALL_music_boundary") for n in nodes))
        up = np.cross(right, [0., 0., -1.])
        roles = set()

        def check(node, parent):
            if node.cls == 1:
                for child in node.children:
                    check(child, np.reshape(node.matrix, (4, 4)) @ parent)
                return
            self.assertTrue(node.name.startswith("nocol_"))
            self.assertLessEqual(len(node.vertices), 65535)
            self.assertLess(node.material, len(mats))
            p = node.vertices["pos"] @ parent[:3, :3]+parent[3, :3]
            x = p @ right
            rim = np.interp(-p[:, 2], d, np.linalg.norm(edge, axis=1))+1.8+np.where(x<0, 9., 12.)
            self.assertTrue(np.all((abs(x)>rim) | (abs(p @ up)>6)), node.name)

        for n in nodes:
            if n.name.startswith("M2L_ORBITAL_"):
                roles.add(n.name.split("_")[2])
                check(n, np.eye(4))
        self.assertEqual(roles, {"wheel", "carrier", "cradle", "geode", "debris", "mirror"})
        self.assertEqual(songscenery.tunnel_lighting("space"), "")

    def test_close_return_keeps_the_asteroid_out_of_both_roads(self):
        from track import songspace
        d = np.arange(0., 801., 2.)
        mid = np.column_stack((d*0, d*0, -d))
        centre = np.vstack([mid, mid[::-1]+[45.,0,0], mid-[45.,0,0]])
        deck = songstructures.Deck(centre, np.tile([6.,0.,0.], (len(centre),1)), 1.8)
        layout = (np.array([200., 540.]), [(0, 1)])
        nodes = songspace.build(deck, layout, 12., "orion", 0)
        lode = next(n for n in nodes if n.name.startswith("M2L_ORBITAL_geode"))
        matrix = np.array(lode.matrix).reshape(4,4)
        vertices = lode.children[0].vertices["pos"] @ matrix[:3,:3]+matrix[3,:3]
        for x in (-45., 0., 45.):
            self.assertTrue(np.all((abs(vertices[:,0]-x)>19.8) | (vertices[:,1]>6.)))

    def test_each_nozzle_has_one_visible_plasma_surface(self):
        from track import songspace
        hull, plasma = songspace.assembly("carrier", 0)
        for mesh, expected in ((hull, 0), (plasma, 1)):
            triangles = mesh.vertices["pos"][mesh.indices.reshape(-1, 3)]
            a, b, c = triangles.transpose(1, 0, 2)
            front = np.cross(b-a, c-a)[:, 2] > 1e-6
            # Only the exhaust assembly protrudes beyond the cargo block at 22 m.
            faces = triangles[front & (triangles[:, :, 2].max(axis=1) > 22.)]
            edges = np.roll(faces, -1, axis=1)-faces
            for x, y, radius in [(-6, 0, 3), (6, 0, 3), (0, 1.9, 2.5), (0, -2.8, 1.7)]:
                # Sample the core and its outer glow away from triangle edges.
                for fraction in (.12, .48, .74):
                    ray = [x+fraction*radius, y+.037*radius, 0]
                    inside = np.cross(edges, ray-faces)[:, :, 2] >= 0
                    self.assertEqual(inside.all(axis=1).sum(), expected, (mesh.name, ray))

    def test_plasma_has_a_cyan_ring_separated_from_the_core_on_both_atlases(self):
        from track import songspace
        import io
        _, texture = songstructures.diffuse_texture("orbital", "carrier", songspace.SHEET)
        for source in (io.BytesIO(texture), ROOT/"src/track/map2lap_plasma.png"):
            with Image.open(source) as image:
                # Lens tile 14, sampled from its centre out to the nozzle lip.
                line = np.asarray(image.convert("RGB"), dtype=float)[image.height//8]
                core, gap, ring = line[(image.width*np.array([.625, .625+.121*.69, .625+.121*.86])).astype(int)]
                self.assertGreater(core[2], 180)
                self.assertLess(gap[2], 65)
                self.assertGreater(ring[2], 145)
                self.assertGreater(ring[1], ring[0]+70)

    def test_hexagonal_frames_leave_the_optical_surface_open(self):
        from track import songspace
        mount, = songspace.assembly("mirror", 0)
        frame, glass = (next(m for m in mount.children if m.name == "nocol_orbital_mirror"+suffix)
                        for suffix in ("", "_face"))
        # Cast parallel rays through the facet centres and just inside each of their corners.
        corners = glass.vertices["pos"].reshape(-1, 6, 3)
        self.assertEqual(len(corners), 19)
        self.assertTrue(np.all(corners[:,:,2] == 0))
        centre = corners.mean(axis=1, keepdims=True)
        probes = np.concatenate((centre, centre+.99*(corners-centre)), axis=1).reshape(-1,3)
        triangles = frame.vertices["pos"][frame.indices.reshape(-1,3)]
        a, b, c = triangles.transpose(1,0,2)
        front = np.cross(b-a,c-a)[:,2] > 1e-6
        # The front of a solid plate can win the depth test from far away even when recessed.
        faces = triangles[front & (triangles[:,:,2].min(axis=1) > -1.)]
        edges = np.roll(faces, -1, axis=1)-faces
        for p in probes:
            inside = np.cross(edges, p-faces)[:,:,2] >= -1e-6
            self.assertFalse(inside.all(axis=1).any(), p)

    @unittest.skipUnless(shutil.which("luajit"), "CSP uses LuaJIT")
    def test_nearest_mirror_uses_a_reflected_eye_and_one_bounded_capture(self):
        subprocess.run(["luajit", "engine/tests/songmirror.lua"], cwd=ROOT, check=True)

    @unittest.skipUnless(shutil.which("luajit"), "CSP uses LuaJIT")
    def test_music_drives_running_lights_and_pause_freezes_bearings(self):
        subprocess.run(["luajit", "-"], cwd=ROOT, check=True, text=True, input="""
script,sim={},{}
local level={active=true,energy=0}
sim.timeHours,sim.isLinearColorSpaceActive=22,true
local rotation,lights={},{}
function vec3(x,y,z) return {x=x,y=y,z=z} end
rgb=vec3
ac={onRelease=function()end,StructItem={key=function(s)return s end,float=function()end,boolean=function()end},SharedNamespace={},
 connect=function(s)assert(s[1]=='Map2LapSpaceEnergy');return level end,
 findNodes=function(n)return {setRotation=function(_,axis,a)rotation[n]={axis,a} end} end,
 findMeshes=function(n)return {setMaterialProperty=function(_,k,v)assert(k=='ksEmissive');lights[n]=v.x end} end}
dofile('src/track/map2lap_orbital.lua')
script.frameBegin(.1,.1)
local first=rotation['M2L_WHEEL_?'][2]
local plasma=lights.nocol_orbital_carrier_lit
assert(plasma==2.6,'retain the night emission')
assert(rotation['M2L_MIRROR_?'][1].y==1 and rotation['M2L_WHEEL_?'][1].z==1)
local low=lights.nocol_orbital_pulse_0
sim.isPaused=true
script.frameBegin(.3,.3)
assert(rotation['M2L_WHEEL_?'][2]==first)
sim.isPaused=false
level.energy=1
for i=1,10 do script.frameBegin(.05,.05) end
assert(rotation['M2L_WHEEL_?'][2]>first)
assert(lights.nocol_orbital_pulse_0>low and lights.nocol_orbital_pulse_0~=lights.nocol_orbital_pulse_1)
sim.timeHours=12
script.frameBegin(.05,.05)
local day=lights.nocol_orbital_carrier_lit
assert(day>plasma and day<=8*plasma,'retain colour in the midday rings')
""")


if __name__ == "__main__":
    unittest.main()
