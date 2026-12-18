"""Rainforest clearance, placement and the shared Blender cutout sheet."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songstructures


class JungleTest(unittest.TestCase):
    def test_packed_foliage_has_silhouettes_and_roots(self):
        parts = songstructures._parts("jungle")
        self.assertEqual(set(parts), {"fan", "bloom", "fern", "orchid", "ginger", "banyan", "screw", "flame",
                                      "monstera", "bamboo", "rosette", "grass", "canopy", "grove", "ridge"})
        model = songstructures._model("jungle")
        self.assertEqual(len(model.images), 2)
        self.assertEqual(Image.open(io.BytesIO(model.images[0])).getchannel("A").getextrema(), (0, 255))
        for name in ("banyan", "screw", "flame"):
            v = parts[name][0]["pos"]
            # Separate roots, spreading branches and overhead foliage across both axes.
            self.assertGreater(np.ptp(v[v[:, 1] < 0.][:, (0, 2)], axis=0).min(), 4.)
            self.assertGreater(np.ptp(v[v[:, 1] > 15.][:, (0, 2)], axis=0).min(), 12.)
        for role, (verts, faces) in parts.items():
            self.assertLess(verts["pos"][:, 1].min(), 0., role)
            self.assertTrue(((verts["uv"] >= 0.) & (verts["uv"] <= 1.)).all())
            self.assertGreaterEqual(len(faces), 4)

    def test_forest_stays_clear_of_both_sides_of_a_bend(self):
        from track import songjungle
        x, z = np.arange(-920., 920., 10.), np.arange(-810., 820., 10.)
        clearance = abs(np.hypot(x, z[:, None])-240.)
        original = -.1*x+.04*z[:, None]
        y = original.copy()
        materials, images, nodes = songjungle.landscape(x, z, y, clearance, "rain", 4)
        np.testing.assert_array_equal(y[clearance <= 60.], original[clearance <= 60.])
        self.assertGreater(np.max(y-original), 25.)
        for mat in materials:
            Image.open(io.BytesIO(dict(images)[mat.maps[0][2]])).verify()
        self.assertTrue(materials[1].alpha_tested)
        self.assertLessEqual(sum(n.indices.size//3 for n in nodes), 350000)
        self.assertEqual({n.name.split("_")[2] for n in nodes}, set(songstructures._parts("jungle")))
        for n in nodes:
            self.assertTrue(n.name.startswith("nocol_jungle_"))
            self.assertTrue(4 < n.material < 4+len(materials))
            self.assertLessEqual(len(n.vertices), 65535)
            a, b, c = n.vertices["pos"].T
            self.assertTrue(np.all(abs(np.hypot(a, c)-240.) > 45.))
            self.assertTrue(np.isfinite(b).all())

    def test_glades_and_isolated_trunks_on_a_straight(self):
        from track import songjungle
        x, z = np.arange(-720., 721., 10.), np.arange(-1200., 1201., 10.)
        y = .4*x+z[:, None]*.05
        clearance = np.abs(x)+np.zeros_like(y)
        nodes, _ = songjungle._forest(x, z, y, clearance, "river", 2)
        # A driver needs gaps between the groups of colour and a view past distant trees.
        for species in (("orchid", "ginger"), ("grove", "ridge")):
            points = np.concatenate([n.vertices["pos"] for n in nodes if n.name.split("_")[2] in species])
            occupied, _ = np.histogram(points[points[:, 0] > 0., 2], np.arange(-1200., 1201., 50.))
            self.assertGreater(np.count_nonzero(occupied), 3)
            self.assertGreater(np.count_nonzero(occupied == 0), 2)

    def test_crown_casts_a_broader_ground_shadow_than_a_fern(self):
        from track import songjungle
        x = z = np.arange(-100., 110., 10.)
        shade = np.zeros((len(z), len(x)))
        i = np.array([4, 16])
        j = np.array([10, 10])
        songjungle._shade(shade, x, z, i, j, np.array([24., 5.]))
        self.assertGreater(shade[10, 5], shade[10, 17])
        self.assertEqual(shade[10, 10], 0.)


HOMES = {"lodge", "market", "hall", "roundhouse", "granary", "longhouse"}
SECOND_ROW = {"areca", "treefern", "raintree"}


class VillageTest(unittest.TestCase):
    def test_clusters_turn_toward_gaps_and_break_up_identical_frontages(self):
        from track import songjungle
        d = np.arange(0., 1601., 2.)
        zones = [(100., 1100.)]
        seed = next(str(i) for i in range(100) if songjungle.settings(str(i), 1) == ["mixed"])
        free = np.full((len(d), 2), 80.)
        sites = list(songjungle.sites(d, zones, free, seed))
        self.assertEqual(sites, list(songjungle.sites(d, zones, free, seed)))
        for side in (-1, 1):
            bank = [row for row in sites if row[2] == side]
            homes = [row for row in bank if row[1] in HOMES]
            trees = [row for row in bank if row[1].startswith("kapok")]
            self.assertEqual({row[1] for row in homes}, HOMES)
            self.assertGreater(np.ptp([row[3] for row in homes]), 3.)
            self.assertGreater(np.diff([d[row[0]] for row in homes]).max(), 23.)
            self.assertGreaterEqual(len({row[1] for row in trees}), 3)
            for group in (homes, trees):
                self.assertGreater(np.ptp([row[-1] for row in group]), .52)
                self.assertTrue(all(a[1] != b[1] for a, b in zip(group, group[1:])))
            rear = [row for row in bank if row[1] in SECOND_ROW]
            self.assertEqual({row[1] for row in rear}, SECOND_ROW)
            self.assertLess(np.diff([d[row[0]] for row in rear]).max(), 50.)

    def test_matching_verandas_do_not_face_each_other(self):
        from track import songjungle
        d = np.arange(0., 1601., 2.)
        free = np.full((len(d), 2), 80.)
        for seed in range(6):
            sites = list(songjungle.sites(d, [(200., 540.), (1030., 1350.)], free, str(seed)))
            left = [(d[i], role) for i, role, sign, *_ in sites if role in HOMES and sign < 0]
            for i, role, sign, *_ in sites:
                if sign > 0 and role in HOMES:
                    self.assertFalse(any(role == other and abs(at-d[i]) < 10. for at, other in left), role)

    def test_new_blender_silhouettes_have_separate_geometry(self):
        kit = songstructures._parts("rainforest")
        for group in (HOMES, SECOND_ROW, {"kapok", "kapok_wide", "kapok_fork"}):
            self.assertTrue(group <= kit.keys(), group-kit.keys())
            dimensions = set()
            for role in group:
                v, f = kit[role]
                self.assertLess(v["pos"][:, 1].min(), 0.)
                self.assertTrue(((v["uv"] >= 0.) & (v["uv"] <= 1.)).all())
                dimensions.add(tuple(np.ptp(v["pos"], axis=0).round(1)))
            self.assertEqual(len(dimensions), len(group))

    def test_hills_also_have_trees_outside_dense_forest_patches(self):
        from track import songjungle
        x = z = np.arange(-720., 721., 10.)
        y = np.zeros((len(z), len(x)))
        nodes, _ = songjungle._forest(x, z, y, abs(x)+y, "river", 2)
        points = np.concatenate([n.vertices["pos"] for n in nodes
                                 if n.name.split("_")[2] in ("canopy", "grove", "ridge")])
        for sign in (-1, 1):
            a, h, b = points.T
            occupied, _ = np.histogram(b[(a*sign > 80) & (a*sign < 170) & (h > 10)], np.arange(-660., 661., 60.))
            self.assertGreaterEqual(np.count_nonzero(occupied), len(occupied)-2)

    def test_jungle_opens_the_old_shell_and_keeps_both_barriers(self):
        from track import songscenery
        d = np.arange(0., 1601., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        edge = np.array([6., 0., 0.])
        road = np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3)
        mats, textures, nodes = songscenery.scenery(road, 0, circuit=True, world="jungle")
        self.assertFalse(any(n.name.startswith(("1WALL_music_tunnel", "nocol_vault_", "M2L_TURBINE",
                                                "nocol_music_portal")) for n in nodes))
        self.assertEqual(sum(n.name.startswith("1WALL_music_boundary") for n in nodes), 2)
        self.assertNotIn("music_portals.png", dict(textures))

    def test_three_reproducible_settings_favour_houses(self):
        from track import songjungle
        draws = [songjungle.settings(str(i), 12) for i in range(20)]
        self.assertEqual(draws[3], songjungle.settings("3", 12))
        self.assertNotEqual(draws[0], draws[1])
        choices = sum(draws, [])
        self.assertEqual(set(choices), {"village", "forest", "mixed"})
        self.assertGreater(choices.count("village"), choices.count("forest"))

    def test_forest_and_villages_inside_the_previous_runoff_on_a_banked_taper(self):
        from track import songpit, songscenery, songjungle
        d = np.arange(0., 4201., 2.)
        mid = np.column_stack((0*d, .045*d, -d))
        half = np.linspace(4., 15., len(d))
        side = np.array([.995, np.sqrt(1.-.995**2), 0.])
        edge = half[:, None]*side
        pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), True)
        deck = pit.deck
        field = np.column_stack((9.+np.sin(d/48.), 12.+0*d))
        stations, spans = songstructures.tunnel_layout(deck, True, pit, field)
        zones = [(stations[a], stations[b]) for a, b in spans]
        gravel = songjungle.runoff(deck.distance, field, zones, pit)
        np.testing.assert_array_equal(gravel[abs(pit.offset(deck.distance)) <= pit.access_end],
                                      field[abs(pit.offset(deck.distance)) <= pit.access_end])
        self.assertTrue(((gravel > 0) & (gravel <= field)).all())
        self.assertLess(abs(np.diff(gravel, axis=0)).max(), .65)
        walls = songscenery.field_edges(mid, edge, pit.width(deck.distance), gravel)
        seed = next(str(i) for i in range(100) if len(set(songjungle.settings(str(i), len(zones)))) == 3)
        mats, images, nodes = songjungle.roadside(pit, *walls, zones, seed, 7)
        self.assertTrue(nodes)
        self.assertLess(sum(n.indices.size//3 for n in nodes), 650000)
        for n in nodes:
            self.assertLessEqual(len(n.vertices), 65535)
            self.assertIn(mats[n.material-7].maps[0][2], dict(images))
            xyz = n.vertices["pos"]
            x, y, z = xyz.T
            h = y+.045*z-side[1]/side[0]*x
            gap = abs(x)/side[0]-np.interp(-z, d, half)
            self.assertFalse(((gap < 1.8) & (h < 6.)).any(), n.name)
            self.assertTrue((abs(pit.offset(np.interp(-z, d, deck.distance))) > pit.access_end).all())
        def positions(roles):
            points = np.concatenate([n.vertices["pos"] for n in nodes if n.name.split("_")[2] in roles])
            x, y, z = points.T
            return np.interp(-z, d, deck.distance), abs(x)/side[0]-np.interp(-z, d, half)
        homes, inset = positions(HOMES)
        woods, trees = positions(("kapok",))
        self.assertTrue((trees < 0.).any())
        for (a, b), kind in zip(zones, songjungle.settings(seed, len(zones))):
            self.assertEqual(bool(((a < homes) & (homes < b) & (inset < 10.)).any()), kind != "forest")
            self.assertEqual(bool(((a < woods) & (woods < b)).any()), kind != "village")

    def test_packed_blender_modules_and_painted_surfaces(self):
        kit = songstructures._parts("rainforest")
        self.assertTrue({"kapok", "palm", "heliconia", "lodge", "market", "hall"} <= set(kit))
        for key in ("kapok", "palm", "heliconia", "lodge", "market", "hall"):
            v, f = kit[key]
            self.assertGreater(np.ptp(v["pos"], axis=0).min(), 2., key)
            self.assertGreater(len(f), 100)
            self.assertLess(len(f), 3500)
            self.assertTrue(np.isfinite(v["uv"]).all())
        atlas = Image.open(io.BytesIO(songstructures._model("rainforest").images[0]))
        self.assertGreaterEqual(min(atlas.size), 2048)
        self.assertEqual(atlas.getchannel("A").getextrema(), (0, 255))

    def test_streamed_jungle_has_no_tunnel_kits_and_reuses_the_verge(self):
        from track import songliveworld
        from tempfile import TemporaryDirectory
        d = np.arange(0., 3101., 2.)
        rows = np.column_stack((d, 0*d, 0*d, -d, 6.+0*d, 0*d, 0*d, 0*d, 1.+0*d, 0*d))
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            free, opening = songliveworld.stage(path, "jungle", "rain", rows, np.full((len(d), 2), 12.))
            self.assertFalse((path/"live_bay.kn5").exists())
            self.assertTrue((opening > 0).all())
            self.assertLess(opening.min(), .3)
            for line in (path/"live_world.csv").read_text().splitlines()[1:]:
                i, model, *_ = line.split(",")
                self.assertNotIn(model, {"bay", "portal", "fan"})
                self.assertTrue((path/f"live_{model}.kn5").exists())
                if model in HOMES:
                    self.assertLess(opening[int(i)], .3)

    def test_rainforest_floor_has_green_moss_and_copper_leaf_litter(self):
        from track import songground
        colour = np.array(Image.open(io.BytesIO(songground._tiles("jungle")[0])), dtype=int)
        red, green, blue = colour.transpose(2, 0, 1)
        self.assertGreater((green-red > 32).mean(), .04)
        self.assertGreater((red-green > 60).mean(), .005)

    def test_built_jungle_uses_the_same_rim_for_gravel_barrier_and_swarm(self):
        from track import kn5, songtrack
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        song = dict(energy=[.55]*58, duration=58, window_dt=1, song_id="0")
        with TemporaryDirectory() as temp:
            path = songtrack.build_song(song, "Rainforest", temp, design="jungle")
            with ZipFile(path) as archive:
                base = "content/tracks/"+path.stem+"/"
                config = archive.read(base+"extension/ext_config.ini")
                self.assertIn(b"map2lap_fireflies.lua", config)
                self.assertNotIn(b"map2lap_turbines.lua", config)
                swarms = np.loadtxt(io.BytesIO(archive.read(base+"extension/map2lap_fireflies.csv")), delimiter=",")
                model = kn5.read(archive.extract(base+path.stem+".kn5", temp))
            textures = [name for name, _, _ in model["textures"]]
            self.assertEqual(textures.count("music_rainforest.png"), 1)
            self.assertTrue(all(m[2] in textures for mat in model["materials"] for m in mat.maps))
            meshes = {n.name:n for n in model["root"].children}
            self.assertTrue(any(name.startswith("nocol_rainforest_lodge") for name in meshes))
            self.assertFalse(any(name.startswith("1WALL_music_tunnel") for name in meshes))
            for side in ("left", "right"):
                sand = meshes["1GRAVEL_music_sand_"+side].vertices["pos"].reshape(-1, 2, 3)
                boundary = meshes["1WALL_music_boundary_"+side].vertices["pos"][::2]
                np.testing.assert_array_equal(sand[:, 1, (0, 2)], boundary[:, (0, 2)])
                self.assertLess(np.linalg.norm(sand[:, 1]-sand[:, 0], axis=1).min(), 2.1)
                self.assertLess(np.linalg.norm(boundary[:, (0, 2)]-swarms[0, (0, 2)], axis=1).min(), 60.)

    def test_fireflies_move_only_near_their_plants(self):
        import shutil
        import subprocess
        if not shutil.which("luajit"):
            self.skipTest("LuaJIT needed for CSP drawing")
        host = """
script = {}
io.relative = function(s) return s end
io.load = function() return '12,1,16\\n400,0,20\\n' end
function vec3(x,y,z) return {x=x,y=y,z=z} end
local sim = {cameraPosition=vec3(0,0,0), cameraSide=vec3(1,0,0), cameraUp=vec3(0,1,0)}
ac = {getSim=function() return sim end}
local draws = {}
local function noop() end
render={DepthMode={},BlendMode={},CullMode={},setDepthMode=noop,setBlendMode=noop,setCullMode=noop}
function render.shaderedQuad(q)
  assert(q.p1.x>9 and q.p1.x<15 and q.p1.y>1)
  draws[#draws+1]=q.p1.x
end
dofile(arg[1])
script.frameBegin(.01,.01)
script.draw3D()
local n=#draws
assert(n>1 and n<=12)
script.frameBegin(.2,.2)
script.draw3D()
assert(draws[n+1] and draws[1]~=draws[n+1])
sim.cameraPosition.x=-500
local last=#draws
script.draw3D()
assert(#draws==last)
"""
        subprocess.run(["luajit", "-", str(Path(songstructures.__file__).with_name("map2lap_fireflies.lua"))],
                       input=host, text=True, check=True)

    def test_shuffle_can_load_the_next_tunnel_kit_after_an_open_jungle(self):
        from track import songliveworld
        from tempfile import TemporaryDirectory
        d = np.arange(0., 801., 2.)
        rows = np.column_stack((d, 0*d, 0*d, -d, 6.+0*d, 0*d, 0*d, 0*d, 1.+0*d, 0*d))
        with TemporaryDirectory() as tmp:
            ext, kits = Path(tmp), {}
            for design in ("jungle", "lava"):
                songliveworld.stage(ext, design, "shuffle", rows, np.full((len(d), 2), 12.), stem=design, kits=kits)
            self.assertTrue((ext/"live_jungle_lodge.kn5").is_file())
            self.assertFalse((ext/"live_jungle_portal.kn5").exists())
            self.assertTrue((ext/"live_lava_portal.kn5").is_file())

    def test_suspension_bridge_and_landscape_share_the_close_bark(self):
        def bark(asset, role):
            _, raw = songstructures.diffuse_texture(asset, role, "")
            atlas = Image.open(io.BytesIO(raw))
            self.assertEqual(atlas.width, 2048)
            return np.array(atlas)[8:504, 1544:2040, :3]
        np.testing.assert_array_equal(bark("rainforest", "palm"), bark("canopy", "tree"))
        np.testing.assert_array_equal(bark("rainforest", "palm"), bark("jungle", "banyan"))

    def test_broad_leaves_clear_a_flared_barrier(self):
        from track import songjungle
        d = np.arange(0., 1201., 2.)
        free = np.full((len(d), 2), 50.)
        closest = dict.fromkeys(("heliconia", "thicket", "palm"), np.inf)
        for _, name, sign, offset, _, scale, height, _, yaw in songjungle.sites(d, [(200., 530.)], free, "rain"):
            if name in closest:
                x, y, z = songstructures._parts("rainforest")[name][0]["pos"].T
                across = sign*(x*np.cos(yaw)+z*np.sin(yaw))
                along = z*np.cos(yaw)-x*np.sin(yaw)
                # A bank can flare 2 m over five on the approach. Reserve
                # the 24 cm barrier cap even if the bend opens towards the leaves.
                gap = offset+scale*(across-.4*abs(along))
                closest[name] = min(closest[name], gap[y*height < 6.].min())
        for role, gap in closest.items():
            self.assertTrue(np.isfinite(gap), role)
            self.assertGreater(gap, .24, role)
