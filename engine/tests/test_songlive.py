"""Local song drives stream the same banked road as the installed track."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from app import musictrack, musicsource  # noqa: E402
from track import kn5, songlive, songroute, songsky  # noqa: E402


def recording(seconds=96):
    """Song with alternating quiet and loud parts and a slower melody. Pure."""
    t = np.arange(0, seconds, .1)
    return dict(duration=seconds, bpm=115, window_dt=.1,
                energy=(.45+.28*np.sin(t*.8)+.22*np.sin(t*.16)).tolist())


class LiveRoadTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_highway_is_not_a_live_layout(self):
        with self.assertRaises(ValueError):
            songlive.options(dict(kind="highway"))

    def test_ocean_reef_and_swimmers_per_kilometre(self):
        from track import songliveworld, songocean
        _, near, far = songliveworld.LANDMARKS["ocean"]
        radii = dict.fromkeys((*near, *far, *songocean.SWIMMERS), 12.)
        stations = np.arange(0., 1001., 2.)
        free = np.full((len(stations), 2), 80.)
        sites = list(songliveworld._scatter(radii, "ocean", stations, free, np.ones_like(stations, bool),
                                            np.random.default_rng(42)))
        self.assertGreaterEqual(sum(row[1] in songocean.SWIMMERS for row in sites), 25)
        self.assertGreaterEqual(sum(row[1] in ("kelp", "seagrass") for row in sites), 50)
        self.assertTrue(any(role == "octopus" and side == 0 and height > 45. and sx == sy == sz
                            for _, role, side, _, height, sx, sy, sz, _ in sites))

    def test_playlist_filters_broken_analyses_before_assigning_road_numbers(self):
        library = [dict(id=k, title=k) for k in ("first", "broken", "installed")]
        audio = self.root/"local.ogg"
        audio.write_bytes(b"recording")
        existing = self.root/"content/tracks/map2lap_music_previous"
        marker = existing/musictrack.MARKER
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps(dict(song_id="installed", built=1, kind="route")))
        (existing/(existing.name+".kn5")).touch()
        (existing/"ui").mkdir()
        (existing/"ui/ui_track.json").write_text(json.dumps(dict(map2lap_music_world="ocean")))
        folder = self.root/"drive"
        folder.mkdir()

        def analysis(key):
            if key == "broken":
                raise ValueError("unreadable song")
            return key, recording(24)

        live = dict(song_id="first", title="First", kind="route", design="ocean")
        with mock.patch.object(musicsource, "songs", return_value=library), \
             mock.patch.object(musicsource, "analysis", side_effect=analysis), \
             mock.patch.object(musicsource, "playback", return_value=audio), \
             mock.patch.object(musictrack, "install_mixer"), mock.patch.object(musictrack.random, "shuffle"):
            target, files = musictrack.prepare_live(self.root, folder, live, True)
        playlist = json.loads(next(f for f in files if f.name=="playlist.json").read_bytes())
        self.assertEqual([(s["title"], s["design"]) for s in playlist["songs"]], [("installed", "ocean")])
        self.assertTrue((target.parent/"live_1.csv").is_file())
        self.assertFalse((target.parent/"live_2.csv").exists())
        self.assertFalse((target.parent/"map2lap_moon.lua").exists())

    def test_live_sky_uses_each_recordings_offline_assets(self):
        from track import songorbit
        ext = self.root/"extension"
        ext.mkdir()
        with mock.patch.object(songorbit, "_panorama", side_effect=lambda seed: seed.encode()):
            for index, key in enumerate(("first", "second", "water")):
                musictrack._live_sky(ext, self.root/"cache", key, index, "ocean" if index == 2 else "ice")
        self.assertEqual((ext/"map2lap_nebula.jpg").read_bytes(), b"first")
        self.assertEqual((ext/"live_1_nebula.jpg").read_bytes(), b"second")
        self.assertEqual((ext/"live_1_planets.json").read_bytes(), songsky.planet_json("second"))
        self.assertTrue((ext/"live_2_water.jpg").is_file())
        self.assertFalse((ext/"live_2_nebula.jpg").exists())

    def test_live_orbit_uses_the_same_station_and_monolith_models(self):
        folder = self.root/"sky"
        songlive.start(folder, "route", dict(recording(120), song_id="demo"), design="space")
        ext = folder/"extension"
        objects = json.loads((ext/"live_orbit.json").read_bytes())["objects"]
        self.assertEqual({o[0] for o in objects}, {"station", "monolith"})
        names = {node.name for node in kn5.read(ext/"map2lap_orbit.kn5")["root"].children}
        self.assertTrue({"nocol_orbit_station", "nocol_orbit_station-far", "nocol_orbit_monolith"} <= names)
        for name in ("solar", "runes"):
            self.assertTrue((ext/f"map2lap_{name}.dds").is_file())

    def test_ice_mouth_follows_the_barriers(self):
        folder = self.root/"route"
        songlive.start(folder, "route", recording(62), design="ice")
        plan = np.loadtxt(folder/"extension/live.csv", delimiter=",")
        portals = []
        for line in (folder/"extension/live_world.csv").read_text().splitlines()[1:]:
            station, asset, *data = line.split(",")
            if asset in ("bay", "portal"):
                i = int(station)
                half = np.linalg.norm(plan[i, 4:7])
                self.assertAlmostEqual(float(data[3])*20, half+1.8+plan[i, 14:16].mean(), places=4)
                self.assertEqual(plan[i, 16], 1.)
                if asset == "portal":
                    portals.append(i)
        self.assertTrue(portals)
        ext = folder/"extension"
        model = kn5.read(ext/"live_portal.kn5")["root"]
        self.assertIn("nocol_music_portal_sign", [node.name for node in model.children])
        fan = kn5.read(ext/"live_fan.kn5")["root"].children[0]
        self.assertTrue(any(n.name == "M2L_ROTOR_0" and n.children for n in fan.children))
        fans = [line.split(",") for line in (ext/"live_world.csv").read_text().splitlines() if ",fan," in line]
        self.assertTrue(fans)
        for station in {row[0] for row in fans}:
            pair = [float(row[3]) for row in fans if row[0] == station]
            self.assertEqual(len(pair), 2)
            self.assertAlmostEqual(sum(pair), 0.)
            self.assertGreater(max(pair), 4.5)
        self.assertFalse((ext/"live_lamp.kn5").exists())
        self.assertNotIn(",lamp,", (ext/"live_world.csv").read_text())
        for landmark in ("freighter", "geyser", "station", "lake"):
            kit = kn5.read(ext/("live_"+landmark+".kn5"))
            self.assertTrue(kit["root"].children)
        self.assertIn(",station,", (ext/"live_world.csv").read_text())
        samples = kn5.read(folder/"route.kn5")
        sheets = {mat.name: mat.maps[0][2] for mat in samples["materials"] if mat.maps}
        self.assertNotEqual(sheets["live_icefall"], sheets["live_ground"])
        self.assertIn("map2lap_flurry.lua", (ext/"ext_config.ini").read_text())
        self.assertTrue((ext/"map2lap_flurry.lua").is_file())
        self.assertTrue(any(n.name.startswith("nocol_live_face") for n in model.children))
        self.assertTrue((ext/"live_sign_1.png").is_file())
        self.assertTrue((ext/"live_sign_2.png").is_file())
        self.assertEqual(plan[0, 16], 1.)
        self.assertLess(abs(np.diff(plan[:, 16])).max(), .04)

    def test_lava_mouth_follows_the_shoulders(self):
        songlive.start(self.root, "route", recording(62), design="lava")
        ext = self.root/"extension"
        plan = np.loadtxt(ext/"live.csv", delimiter=",")
        portals = [row.split(",") for row in (ext/"live_world.csv").read_text().splitlines() if ",portal," in row]
        self.assertTrue(portals)
        for row in portals:
            i = int(row[0])
            self.assertAlmostEqual(float(row[5])*7, np.linalg.norm(plan[i, 4:7])+1.8, places=4)
            self.assertEqual(plan[i, 16], 0.)

    def test_shuffle_joins_distinct_plans_and_worlds(self):
        folder = self.root/"route"
        ext = folder/"extension"
        ext.mkdir(parents=True)
        opts = dict(kind="route", design="city", setting="203", lanes=3, mixed_lanes=True,
                    profile="extreme")
        second = recording(45)
        songlive.follow(ext, 1, "ocean", second, opts, {})
        songlive.start(folder, analysis=recording(60), following={"ocean"}, **opts)
        rows = np.loadtxt(ext/"live_1.csv", delimiter=",")
        self.assertTrue((ext/"live_ocean_bay.kn5").exists())
        self.assertTrue((ext/"live_bay.kn5").exists())
        for name in ("bore", "gate"):
            self.assertTrue((ext/f"live_{name}.kn5").exists(), name)
        for name, side in (("garages", 1), ("stand", -1)):
            scene = kn5.read(ext/f"live_{name}.kn5")
            nodes = scene["root"].children
            self.assertTrue(nodes)
            for node in nodes:
                self.assertTrue(node.name.startswith("nocol_"))
                self.assertLess(len(node.vertices), 65536)
                self.assertTrue(np.all(node.vertices["pos"][:, 0]*side >= 0))
        np.testing.assert_allclose(rows[:, :10], songroute.frames(second, 203, True, 3, profile="extreme"), atol=1e-6)
        if shutil.which("luajit"):
            subprocess.run(["luajit", "engine/tests/songlive.lua", str(ext), "shuffle"], cwd=ROOT, check=True)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for radio")
    def test_radio_changes_world_and_grade_after_three_minutes_or_a_new_title(self):
        songlive.start(self.root, "route", recording(90), design="ice", station="fip", lanes=3,
                       mixed_lanes=True, profile="mountain", following=["ocean"])
        ext = self.root/"extension"
        road = np.loadtxt(ext/"live.csv", delimiter=",")
        for i in range(1, 4):
            height = np.loadtxt(ext/f"live_height_{i}.csv", delimiter=",")
            np.testing.assert_allclose(height[:, [0,1,3]], road[:, [0,1,3]])
            self.assertGreater(abs(height[:,2]-road[:,2]).max(), 1.)
        subprocess.run(["luajit", "engine/tests/songlive.lua", str(ext), "radio"], cwd=ROOT, check=True)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for radio")
    def test_radio_locks_on_air_curves_for_the_return_trip(self):
        folder = self.root/"route"
        songlive.start(folder, "route", recording(45), design="ice", station="fip", lanes=3, mixed_lanes=True)
        subprocess.run(["luajit", "engine/tests/songlive.lua", str(folder/"extension"), "radio"], cwd=ROOT, check=True)

    def test_route_uses_every_profile_and_mixed_widths(self):
        song = recording()
        for profile in songroute.PROFILES:
            folder = self.root/profile
            songlive.start(folder, "route", song, setting="245", lanes=4, mixed_lanes=True, profile=profile)
            plan = np.loadtxt(folder/"extension/live.csv", delimiter=",")
            expected = songroute.frames(song, 245, True, 4, profile=profile)
            np.testing.assert_allclose(plan[:, :10], expected, atol=1e-6)
            self.assertGreater(np.ptp(np.linalg.norm(plan[:, 4:7], axis=1)), 1)
            self.assertGreater(np.ptp(plan[:, 5]), .1)

    def test_starter_and_plans_keep_the_installed_runoff(self):
        for world in ("space", "city", "desert"):
            folder = self.root/("route"+world)
            songlive.start(folder, "route", recording(62), design=world)
            plan = np.loadtxt(folder/"extension/live.csv", delimiter=",")
            self.assertEqual(plan.shape[1], 17)
            axis, edge = plan[:, 1:4], plan[:, 4:7]
            expected = 0. if world=="city" else songroute.fields(axis, edge)
            np.testing.assert_allclose(plan[:, 14:16], expected, atol=1e-5)
            nodes = {n.name:n for n in kn5.read(folder/(folder.name+".kn5"))["root"].children}
            self.assertEqual((folder/"extension/map2lap_forcefield.lua").exists(), world=="space")
            for col,side in enumerate(("left", "right")):
                unit = edge/np.linalg.norm(edge, axis=1)[:, None]*(2*col-1)
                outside = axis+(2*col-1)*edge+1.8*unit
                strip = nodes["1ROAD_live_shoulder_"+side].vertices["pos"].reshape(-1, 2, 3)
                np.testing.assert_allclose(strip[:, 1], outside[:49], atol=1e-5)
                rim = outside+plan[:, 14+col,None]*unit
                self.assertEqual("1GRAVEL_live_"+side in nodes, world!="city")
                if world!="city":
                    field = nodes["1GRAVEL_live_"+side].vertices["pos"].reshape(-1, 2, 3)
                    np.testing.assert_array_equal(strip[:, 1], field[:, 0])
                    np.testing.assert_allclose(field[:, 1], rim[:49], atol=1e-5)
                boundary = nodes["1WALL_music_boundary_"+side].vertices["pos"].reshape(-1, 2, 3)
                np.testing.assert_allclose(boundary[:, 0]+[0,.4,0], rim[:49], atol=1e-5)

    def test_only_the_launch_strip_is_static(self):
        song = recording()
        folder = self.root/"route"
        songlive.start(folder, "route", song, lanes=5, mixed_lanes=True)
        plan = np.loadtxt(folder/"extension/live.csv", delimiter=",")
        scene = kn5.read(folder/"route.kn5")
        nodes = {n.name: n for n in scene["root"].children}
        self.assertIn("1WALL_live_back", nodes)
        self.assertIn("1WALL_music_boundary_left", nodes)
        self.assertIn("1ROAD_live_shoulder_left", nodes)
        self.assertIn("M2L_LIVE_SKY", nodes)
        self.assertEqual(nodes["M2L_LIVE_SKY"].children[0].name, "nocol_music_sky")
        self.assertIn("AC_PIT_0", nodes)
        self.assertIn("AC_START_0", nodes)
        road = nodes["1ROAD_live"].vertices["pos"].reshape(-1, 9, 3)
        self.assertEqual(len(road), 49)
        # Five base panels plus one on each side for adding and dropping lanes.
        uv = nodes["1ROAD_live"].vertices["uv"].reshape(-1, 9, 2)
        np.testing.assert_allclose(uv[:, -1, 0]-uv[:, 0, 0], 5/7, atol=1e-6)
        np.testing.assert_allclose(road[:, 4], plan[:49, 1:4], atol=1e-5)
        np.testing.assert_allclose(road[:, -1], plan[:49, 1:4]+plan[:49, 4:7], atol=1e-5)
        self.assertIn("ALLOW_TRACK_SCRIPTS=1", (folder/"data/surfaces.ini").read_text())
        self.assertIn("map2lap_live.lua", (folder/"extension/ext_config.ini").read_text())
        self.assertFalse(any(name.startswith("AC_AB_FINISH") for name in nodes))
        with self.assertRaises(ValueError):
            songlive.start(self.root/"circuit", "circuit", song)

    def test_world_kits_share_the_road_and_load_only_the_chosen_design(self):
        song = recording(48)
        reference = None
        for design, model in (("space", "route1"), ("city", "hotel"), ("ice", "serac"),
                              ("ocean", "coral"), ("alien", "bell"), ("lava", "basalt"),
                              ("jungle", "banyan"), ("desert", "rock0")):
            with self.subTest(design=design):
                folder = self.root/design
                songlive.start(folder, "route", song, design=design)
                ext = folder/"extension"
                world = json.loads((folder/"ui/ui_track.json").read_bytes())["map2lap_music_world"]
                self.assertEqual(world, design)
                plan = np.loadtxt(ext/"live.csv", delimiter=",")
                if reference is None:
                    reference = plan[:, :10]
                np.testing.assert_array_equal(plan[:, :10], reference)
                self.assertTrue(np.all(np.isfinite(plan)))
                self.assertTrue(np.all(plan[:, 12:14] >= 0))
                self.assertTrue((ext/("live_"+model+".kn5")).exists())
                self.assertEqual((ext/"live_hotel.kn5").exists(), design == "city")
                self.assertEqual((ext/"live_coral.kn5").exists(), design == "ocean")
                if design == "ocean":
                    root = kn5.read(folder/(design+".kn5"))["root"]
                    sky = next(node for node in root.children if node.name == "M2L_LIVE_SKY")
                    self.assertEqual(sky.children[0].name, "nocol_aquarium_water")
                files = (ext/"live_world.csv").read_text().splitlines()
                self.assertEqual(files[0].split(",")[0], design)
                assets = {row.split(",")[1] for row in files[1:]}
                if design == "ocean":
                    from track import songocean
                    self.assertTrue(assets & {kit[0] for kit in songocean.PASSAGES})
                    self.assertTrue(assets & songocean.SWIMMERS.keys())
                    for role in songocean.SWIMMERS:
                        self.assertTrue((ext/f"live_{role}.kn5").exists())
                    self.assertTrue((ext/"map2lap_ocean.hlsl").exists())
                    self.assertTrue((ext/"map2lap_flurry.lua").exists())
                if design == "desert":
                    self.assertTrue({"flare", "left_flare"} & assets)
                    self.assertIn("scree", assets)
                    self.assertGreaterEqual(len(assets & {"pipes", "truss", "shade"}), 2)
                    self.assertTrue((ext/"live_pump.kn5").exists())
                if design == "space":
                    self.assertTrue({"orb_carrier", "orb_mirror", "orb_geode"} & assets)
                    self.assertFalse({"bay", "fan", "portal"} & assets)
                    self.assertFalse((ext/"live_bay.kn5").exists())
                    self.assertTrue((plan[:, 16] == 1.).all())
                elif design == "alien":
                    self.assertTrue({"reef", "skull", "relic"} & assets)
                    self.assertFalse({"bay", "fan", "portal"} & assets)
                    self.assertFalse((ext/"live_fan.kn5").exists())
                elif design == "jungle":
                    self.assertIn("fringe", assets)
                    self.assertFalse({"bay", "fan", "portal"} & assets)
                else:
                    self.assertIn("bay", assets)
                portals = [row for row in files[1:] if row.split(",")[1] == "portal"]
                if design in ("ocean", "jungle", "alien", "space"):
                    self.assertFalse(portals)
                else:
                    self.assertGreaterEqual(len(portals), 2)
                    self.assertEqual(len(portals) % 2, 0)
                for row in files[1:]:
                    station, asset, *_ = row.split(",")
                    self.assertIn(int(station), range(len(plan)-1))
                    self.assertTrue((ext/("live_"+asset+".kn5")).is_file())
                if shutil.which("luajit"):
                    subprocess.run(["luajit", "engine/tests/songlive.lua", str(ext)], cwd=ROOT, check=True)
                for path in ext.glob("live_*.kn5"):
                    kit = kn5.read(path)
                    for node in kit["root"].children:
                        if node.name in ("M2L_TURBINE_0", "M2L_RADAR_0", "M2L_PLUME_0", "M2L_PUMP_0",
                                         "M2L_WHEEL_0", "M2L_MIRROR_0"):
                            self.assertTrue(node.children)
                            continue
                        self.assertTrue(node.name.startswith("nocol_"), node.name)
                        self.assertLess(len(node.vertices), 65536)
                        self.assertTrue(np.isfinite(node.vertices["pos"]).all())

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for CSP script")
    def test_stream_and_release(self):
        for seconds in (8, 96):
            folder = self.root/("route"+str(seconds))
            songlive.start(folder, "route", recording(seconds), lanes=3, mixed_lanes=True,
                           profile="extreme")
            subprocess.run(["luajit", "engine/tests/songlive.lua", str(folder/"extension")], cwd=ROOT, check=True)


if __name__ == "__main__":
    unittest.main()
