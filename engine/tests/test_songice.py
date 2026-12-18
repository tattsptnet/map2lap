"""The glacier meshes, wind-scoured basin and road clearance of an ice Circuit."""
import io
import json
import tempfile
from zipfile import ZipFile
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songstructures


class IceTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP drawing")
    def test_snow_falls_in_open_air_and_pauses_under_cover(self):
        for mode in ("built", "live"):
            subprocess.run(["luajit", str(Path(__file__).with_name("songice_draw.lua")),
                            str(Path(songstructures.__file__).with_name("map2lap_flurry.lua")), mode], check=True)

    def test_glacier_lights_reflect_on_the_road_and_share_one_ice_sheet(self):
        from track import kn5, songtrack
        song = dict(energy=[.55]*65, duration=65, window_dt=1)
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build_song(song, "Glacier", temp, design="ice")
            with ZipFile(path) as archive:
                def read(name):
                    return archive.read("content/tracks/"+path.stem+"/extension/"+name)
                self.assertIn(b"SCRIPT=map2lap_flurry.lua", read("ext_config.ini"))
                self.assertTrue(json.loads(read("map2lap_roadwear.json"))["wet"])
                self.assertTrue(json.loads(read("map2lap_wet.json")))
                self.assertIn(b"SCRIPT=map2lap_frost.lua", read("ext_config.ini"))
                model = kn5.read(archive.extract("content/tracks/"+path.stem+"/"+path.stem+".kn5", temp))
                names = [name for name, _, _ in model["textures"]]
                self.assertEqual(names.count("music_glacier.jpg"), 1)
                self.assertTrue(all(maps[2] in names for mat in model["materials"] for maps in mat.maps))

    def test_polar_models_have_clear_foundations_and_independent_moving_parts(self):
        from track import songpolar
        parts = songstructures._parts("polar")
        self.assertLess(sum(len(f) for v, f in parts.values()), 45000)
        for tag in ("station", "freighter", "lake", "geyser"):
            self.assertLess(parts[tag][0]["pos"][:, 1].min(), 0.)
        paints, images = songpolar.paint()
        self.assertEqual(paints[2].blend, 1)
        tint = next(v[3] for v in paints[2].props if v[0] == "ksEmissive")
        self.assertGreater(tint[2], 1.)  # preserve blue under the white night-time sky pass
        with Image.open(io.BytesIO(dict(images)[paints[2].maps[0][2]])) as lake:
            alpha = np.asarray(lake.getchannel("A"))
            self.assertEqual(int(alpha[0].max()), 0)
            self.assertGreater(np.mean((alpha>0) & (alpha<255)), .09)
            self.assertEqual(int(alpha[len(alpha)//2, alpha.shape[1]//2]), 255)
        x = z = np.arange(-1000., 1001., 8.)
        clearance = np.broadcast_to(abs(x), (len(z), len(x)))
        y = .095*x+.08*z[:, None]
        before = y.copy()
        nodes, sites = songpolar.basin(x, z, y, clearance, "polar", 8)
        np.testing.assert_array_equal(y[clearance<50.], before[clearance<50.])
        self.assertEqual(len(sites), len(nodes))
        self.assertGreaterEqual(len(sites), 4)
        roles = set()
        for parent in nodes:
            roles.update(n.name.split("_")[1] for n in parent.children)
            self.assertGreater(abs(parent.matrix[12]), 50.)
        self.assertTrue({"station", "freighter", "geyser", "lake", "RADAR", "PLUME"} <= roles)

    def test_blender_ice_uses_smooth_shared_vertices_and_one_packed_sheet(self):
        parts = songstructures._parts("ice")
        self.assertEqual(set(parts), {"arch", "front", "serac", "rubble"})
        self.assertEqual(len(songstructures._model("ice").images), 1)
        for role, (verts, faces) in parts.items():
            self.assertLess(len(verts), len(faces), role)
            self.assertGreater(np.ptp(verts["uv"], axis=0).min(), .35)
            self.assertLess(verts["pos"][:, 1].min(), 0.)
        # Light can pass through the centre of the vault from either side.
        p = parts["arch"][0]["pos"]
        self.assertGreater(p[abs(p[:, 0]) < 5., 1].min(), 15.)

    def test_snow_and_ice_leave_the_bank_and_pit_envelope_free(self):
        from track import songice
        x, z = np.arange(-900., 901., 10.), np.arange(-780., 781., 10.)
        clearance = abs(np.hypot(x, z[:, None])-180.)
        original = .2*x+.12*z[:, None]
        y = original.copy()
        materials, images, nodes = songice.landscape(x, z, y, clearance, "polar", 13)
        np.testing.assert_array_equal(y[clearance <= 60.], original[clearance <= 60.])
        self.assertGreater(np.max(y-original), 25.)
        for mat in materials:
            Image.open(io.BytesIO(dict(images)[mat.maps[0][2]])).verify()
        self.assertLessEqual(sum(n.indices.size//3 for n in nodes), 550000)
        for role in songstructures._parts("ice"):
            self.assertTrue(any(n.name.startswith("nocol_ice_"+role) for n in nodes))
        grounded = set()
        for n in nodes:
            self.assertTrue(n.name.startswith("nocol_ice_"))
            self.assertTrue(13 < n.material < 13+len(materials))
            self.assertLessEqual(len(n.vertices), 65535)
            a, b, c = n.vertices["pos"].T
            self.assertTrue(np.all(abs(np.hypot(a, c)-180.) > 45.))
            u, v = n.vertices["uv"].T
            foot = abs(u-.5) > .49 if n.name.startswith("nocol_ice_arch") else v > .98
            i, j = np.searchsorted(x, a[foot]), np.searchsorted(z, c[foot])
            if len(i):
                grounded.add(n.name.split("_")[2])
            for dx, dz in ((0, 0), (0, -1), (-1, 0), (-1, -1)):
                self.assertTrue((b[foot] < y[j+dz, i+dx]).all())
        self.assertEqual(grounded, set(songstructures._parts("ice")))

    def test_snow_drift_highlights_and_deep_crevasse_shadows(self):
        from track import songground, songice
        x = z = np.linspace(-800, 800, 161)
        y = np.zeros((161, 161))
        clearance = np.abs(x)+y
        mats, images, nodes = songice.landscape(x, z, y, clearance, "polar", 1)
        snow = np.asarray(Image.open(io.BytesIO(dict(images)["music_snow.jpg"])))
        self.assertGreater(np.mean(snow[:,:,0]<65), .05)
        # Multiple blue tones at the foot of the same outcrop break up repeated silhouettes.
        self.assertGreaterEqual(len({n.material for n in nodes if "serac" in n.name}), 3)
        bed = np.asarray(Image.open(io.BytesIO(songground._tiles("ice")[0])))
        self.assertGreater(np.mean(bed[:,:,0]<85), .04)
        self.assertGreater(np.mean(bed[:,:,0]>211), .08)

    def test_ice_runoff_does_not_repeat_at_the_tile_pitch_on_a_straight(self):
        from track import songground
        d = np.arange(0., 600., songground.RUNOFF_TILE)
        points = np.column_stack((d*0, d*0, -d))
        uv = songground.snow_uv(points)
        delta = np.diff(uv, axis=0)
        self.assertGreater(np.std(delta, axis=0).max(), .08)
        self.assertLess(np.linalg.norm(delta, axis=1).max(), 1.4)

    def test_drift_keeps_the_wall_and_buried_toe_fixed(self):
        from track import songice
        d = np.arange(0., 500., 2.)
        rim = np.column_stack((0*d, .045*d, -d))
        toe = rim+[2., -4., 0.]
        bank = songice.drift(rim, toe)
        np.testing.assert_array_equal(bank[:, 0], rim)
        np.testing.assert_array_equal(bank[:, -1], toe)
        self.assertTrue((np.diff(bank[:,:,0], axis=1)>0).all())
        self.assertGreater(np.ptp(bank[:,1,1]-rim[:,1]), .8)

    def test_fractured_ice_follows_the_near_bank_along_a_long_straight(self):
        from track import songice
        x, z = np.arange(-600., 601., 10.), np.arange(-3400., 3401., 10.)
        clearance = np.broadcast_to(abs(x), (len(z), len(x)))
        nodes = songice._glaciers(x, z, np.zeros_like(clearance), clearance, "ridge", 0)
        points = np.concatenate([n.vertices["pos"] for n in nodes])
        a, b, c = points.T
        # A driver passing at 200 km/h sees relief on every few seconds of open bank.
        near = c[(abs(a) < 80.) & (b > 4.)]
        self.assertTrue(np.all(np.histogram(near, np.arange(-3200., 3201., 200.))[0]))
