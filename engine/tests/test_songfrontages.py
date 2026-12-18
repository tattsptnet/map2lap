"""City streets on a closed song deck."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import kn5, songcity, songline, songpit, songscenery, songtrack


class CityStreetsTest(unittest.TestCase):
    def test_twisted_triangles_follow_the_lane_between_deck_rows(self):
        # A two-metre step on a 30 m road changing bank by .08 degrees per metre.
        rows = np.array([[[x,x*s,z] for x in (-15,0,15)] for s,z in ((0,0),(.0028,-2))])
        uv = np.array([[x,v] for v in (0,.125) for x in (0,.5,1.)])
        pos, tex, faces = songtrack._race_surface(rows.reshape(-1,3), uv)
        diagonal = pos[faces[::2,1:]].mean(axis=1)
        self.assertLess(np.max(abs(diagonal[:,1]-.0014*diagonal[:,0])), .003)
        np.testing.assert_allclose(tex[:,0], pos[:,0]/30+.5)
        meshes = {"1ROAD_deck_music/0": (None,pos,tex,faces[:7]),
                  "1ROAD_deck_music_1/1": (None,pos,tex,faces[7:])}
        np.testing.assert_array_equal(songline._deck(meshes), rows)

    def test_wall_meets_shoulder_and_shops_clear_the_pits(self):
        analysis = dict(duration=96., window_dt=1., energy=[.31]*32+[.96]*32+[.4]*32, bpm=125.)
        with tempfile.TemporaryDirectory() as temp:
            path = songtrack.build_song(analysis, "Night", temp, kind="circuit", design="city", setting="300", lanes=4, mixed_lanes=True)
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            ext = folder/"extension"
            model = kn5.read(folder/(path.stem+".kn5"))
            nodes = {n.name: n for n in model["root"].children}
            self.assertFalse(any(n.startswith(("1GRAVEL", "nocol_mars_")) for n in nodes))
            road = songline._deck({n.name+"/0": (None,n.vertices["pos"],None,n.indices.reshape(-1,3))
                                   for n in nodes.values() if n.name.startswith("1ROAD_deck_music")})
            pit = songpit.PitLane(road.astype(float), True)
            for side in ("left", "right"):
                # Split meshes share a row. Its outer edge has the same longitudinal UV in both.
                strip = np.concatenate([n.vertices for n in nodes.values()
                                        if n.name.startswith("1ROAD_deck_music_shoulder_"+side)])
                outer = strip[strip["uv"][:, 0] == 1.]
                _, order = np.unique(-outer["uv"][:, 1], return_index=True)
                shoulder = outer["pos"][order]
                collider = nodes["1WALL_music_boundary_"+side]
                edge = collider.vertices["pos"][::2] + [0., .4, 0.]
                np.testing.assert_allclose(edge, shoulder, atol=.001)
                wall = nodes["nocol_music_concrete_"+side]
                self.assertTrue(wall.renderable)
                np.testing.assert_allclose(wall.vertices["pos"][::2], collider.vertices["pos"][::2], atol=.001)
                np.testing.assert_allclose(shoulder[0], shoulder[-1], atol=.001)
            self.assertTrue(any(n.startswith("1WALL_music_tunnel") for n in nodes))
            config = (ext/"ext_config.ini").read_text()
            self.assertTrue(json.loads((ext/"map2lap_roadwear.json").read_text())["wet"])
            self.assertTrue((ext/"map2lap_wet.hlsl").is_file())
            lights = np.array(json.loads((ext/"map2lap_wet.json").read_text()))
            self.assertEqual(lights.shape[1], 6)
            self.assertTrue(np.isfinite(lights).all())
            # The first sodium reflection must line up with a bulb in the actual road export.
            glass = nodes["nocol_music_sodium_glass_left"].vertices["pos"]
            self.assertLess(np.linalg.norm(glass[:,None]-lights[None,:,:3],axis=2).min(), .6)
            self.assertTrue(np.any(lights[:,5] > lights[:,3]))
            self.assertIn("SCRIPT=map2lap_neoncity.lua", config)
            self.assertIn("MATERIALS = music_sodium_glass", config)
            self.assertNotIn("map2lap_forcefield.lua", config)
            self.assertFalse((ext/"map2lap_boundary.csv").exists())
            self.assertTrue((ext/"map2lap_shops.hlsl").is_file())
            data = json.loads((ext/"map2lap_neoncity.json").read_bytes())
            library = kn5.read(ext/"map2lap_neoncity.kn5")["root"].children
            names = {m.name for m in library}
            self.assertEqual(len(names), 18)
            self.assertEqual({b["variant"] for b in data["blocks"] if not b.get("overhead")},
                             names - {"nocol_soi_"+v for v in ("bundle", "crossing", "market", "express")})
            overhead = {b["variant"] for b in data["blocks"] if b.get("overhead")}
            self.assertTrue(overhead <= names)
            self.assertIn("nocol_soi_bundle", overhead)
            self.assertIn("nocol_soi_crossing", overhead)
            self.assertTrue(overhead & {"nocol_soi_market", "nocol_soi_express"})
            self.assertTrue(all(n.startswith("nocol_") for n in names))
            skyline = kn5.read(ext/"map2lap_skyline.kn5")
            far = {m.name: m for m in kn5.walk_meshes(skyline["root"])}
            groups = data["skyline"]
            ids = [i for g in groups for i in g["blocks"]]
            self.assertEqual(sorted(ids), list(range(1, len(data["blocks"])+1)))
            self.assertLess(len(far), len(data["blocks"])/4)
            self.assertTrue(far)
            for group in groups:
                if "mesh" not in group:
                    self.assertTrue(all(data["blocks"][i-1].get("overhead") for i in group["blocks"]))
                    continue
                mesh = far[group["mesh"]]
                self.assertTrue(mesh.name.startswith("nocol_"))
                self.assertLessEqual(len(mesh.vertices), 65535)
                self.assertLess(int(mesh.indices.max()), len(mesh.vertices))
                distance = np.linalg.norm(mesh.vertices["pos"]-group["pos"], axis=1)
                self.assertLessEqual(distance.max(), group["radius"]+.01)
            towers = [b for b in data["blocks"] if "radius" in b]
            if towers:
                self.assertTrue(all(1 <= b["paint"] <= 6 for b in towers))
                self.assertTrue(all(a["paint"] != b["paint"] for a,b in zip(towers,towers[1:])))
            for block in data["blocks"]:
                nearest = np.argmin(np.linalg.norm(road[:, 1]-block["pos"], axis=1))
                self.assertGreater(abs(pit.offset(pit.deck.distance[nearest])), pit.access_end)
            self.assertTrue((ext/"map2lap_orbit.json").exists())

    def test_footprints_clear_mixed_widths_and_each_other(self):
        from track import songfrontages
        z = np.arange(0., 1801., 2.)
        mid = np.column_stack((6*np.sin(z/88), .018*z, -z))
        right = np.column_stack((7+np.sin(z/100), .2*np.sin(z/50), 0*z))
        pit = songpit.PitLane(np.stack((mid-right, mid, mid+right), axis=1), True)
        left, right = songscenery.field_edges(mid, right, pit.width(pit.deck.distance), None)
        analysis = dict(duration=60, window_dt=1., energy=[.1]*30+[1.]*30)
        models = [dict(name="shop", width=5., depth=12.), dict(name="flats", width=14., depth=9., residential=True)]
        args = left, right, pit, models, 85, analysis
        blocks = songfrontages.streets(*args)
        self.assertEqual(blocks, songfrontages.streets(*args))
        space = songcity.Footprints()
        for a,b,c,d in zip(left[:-1],right[:-1],right[1:],left[1:]):
            space.add(np.array([a,b,c,d])[:,[0,2]])
        shops = [0,0]
        for b in blocks:
            is_shop = b["variant"] == "shop"
            if is_shop:
                shops[int(b["pos"][2] < -900)] += 1
            model = models[0 if is_shop else 1]
            p = np.array(b["pos"])
            side = np.array(b["forward"])*model["width"]/2
            rear = np.array(b["outward"])*model["depth"]
            poly = np.array([p-side,p+side,p+side+rear,p-side+rear])[:,[0,2]]
            self.assertFalse(space.overlaps(poly))
            space.add(poly)
        self.assertGreater(shops[1], shops[0])
        self.assertGreater(shops[0], 0)

    def test_inside_bend_does_not_skip_whole_shop_bays(self):
        # The backs of 12 m deep shops turn into one another on the inside of a bend.
        theta = np.linspace(0., 2., 121)
        radial = np.column_stack((np.sin(theta), 0*theta, np.cos(theta)))
        pit = songpit.PitLane(np.stack((83*radial, 90*radial, 97*radial), axis=1), True)
        shop = dict(name="shop", width=6., depth=12.)
        blocks = songcity.frontages(83*radial, 97*radial, pit, [shop], 85,
                                    choose=lambda rng, at, previous: shop,
                                    clear=lambda at, radius: True)
        inner = np.array([b["pos"] for b in blocks if np.linalg.norm(b["pos"]) < 90.])
        self.assertLess(np.linalg.norm(np.diff(inner, axis=0), axis=1).max(), 9.)

    def test_sodium_masts_stand_plumb_behind_both_walls(self):
        z = -np.arange(0., 1801., 2.)
        centre = np.column_stack((0*z, 0*z, z))
        bank = np.deg2rad(12)
        right = np.array([np.cos(bank), np.sin(bank), 0])
        deck = np.stack((centre-7.5*right, centre, centre+7.5*right), axis=1)
        materials, _, meshes = songscenery.scenery(deck.reshape(-1, 3), 0, circuit=True, field=None)
        self.assertFalse(any(n.name.startswith(("1WALL_music_arch", "nocol_music_lamp_")) for n in meshes))
        heads = [n for n in meshes if n.name.startswith("nocol_music_sodium_glass")]
        self.assertTrue(heads)
        for node in heads:
            self.assertEqual(materials[node.material].name, "music_sodium_glass")
        steel = np.vstack([n.vertices["pos"] for n in meshes if n.name.startswith("nocol_music_sodium_mast")])
        rim = 7.5+songscenery.SHOULDER_WIDTH
        for sign in (-1, 1):
            points = steel[steel[:, 0]*sign > 0]
            below_arm = points[:, 1] < sign*rim*right[1]+6.
            setback = sign*points[below_arm, 0] - rim*right[0]
            self.assertGreater(setback.min(), .24)
            self.assertLess(setback.max(), .85)
            self.assertLess((sign*points[:, 0]).min(), 7.5*right[0])
