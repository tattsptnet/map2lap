"""Generate and play a music track through the local server with an isolated AC folder."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
import server
from track import songtrack


class MusicServerTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.ac = Path(temporary.name)
        self.tracks = self.ac / "content/tracks"
        self.tracks.mkdir(parents=True)
        self.patch(server.settings, "ac_path", return_value=str(self.ac))
        self.patch(server.route_race, "ac_running", return_value=False)
        self.patch(server, "job", new={"state": "idle"})
        self.audio = self.ac / "test.ogg"
        self.audio.write_bytes(b"selected audio")
        self.patch(server.musicsource, "playback", create=True, return_value=self.audio)
        self.song = {"id": "test_night", "title": "Night"}

    def patch(self, obj, name, **options):
        patch = mock.patch.object(obj, name, **options)
        self.addCleanup(patch.stop)
        return patch.start()

    def request(self, method, path, body=b"", content_type="application/json", headers=None):
        handler = object.__new__(server.Handler)
        handler.path = path
        handler.headers = {"Content-Type": content_type, "Content-Length": str(len(body)), "Host": "localhost:8800", **(headers or {})}
        handler.rfile = io.BytesIO(body)
        handler._send = mock.Mock()
        getattr(handler, "do_" + method)()
        return handler._send.call_args.args

    def export(self, analysis, title, output, kind="route", setting=None, mixed_lanes=False, preset="space", lanes=None,
               step=None, say=None, design="auto", profile=None, curviness=None):
        name = "map2lap_music_night"
        archive = Path(output, name + ".zip")
        with ZipFile(archive, "w") as zipfile:
            folder = f"content/tracks/{name}"
            zipfile.writestr(f"{folder}/{name}.kn5", b"song model")
            zipfile.writestr(f"{folder}/ui/ui_track.json", json.dumps({"length": "1234"}))
            zipfile.writestr(f"{folder}/data/surfaces.ini", b"")
            zipfile.writestr(f"{folder}/map.png", b"map image")
            zipfile.writestr(f"{folder}/extension/ext_config.ini", b"[LIGHT_...]\nRANGE=12\n")
        return archive

    def build(self):
        return self.request("POST", "/api/music/build", json.dumps({"song_id": self.song["id"]}).encode())

    def test_groove_salad_preview_uses_map2lap_station_connection(self):
        handler = object.__new__(server.Handler)
        handler.path = "/api/music/radio/groovesalad"
        handler.headers = {"Host": "localhost:8800"}
        handler.wfile = io.BytesIO()
        handler.send_response = mock.Mock()
        handler.send_header = mock.Mock()
        handler.end_headers = mock.Mock()
        handler._send = mock.Mock()
        stream = io.BytesIO(b"mp3 data")
        with mock.patch("urllib.request.urlopen", return_value=stream) as connect:
            handler.do_GET()
        self.assertEqual(handler.wfile.getvalue(), b"mp3 data")
        self.assertTrue(stream.closed)
        self.assertEqual(connect.call_args.args[0].full_url, server.musictrack.STATIONS["groovesalad"][1])
        handler.send_header.assert_any_call("Content-Type", "audio/mpeg")
        self.assertEqual(self.request("GET", "/api/music/radio/missing")[0], 404)

    def test_build_install_map_and_play_the_selected_song(self):
        occupied = self.tracks / "map2lap_music_night"
        occupied.mkdir()
        (occupied / "edits").write_text("mine")
        from app import musicsource
        self.patch(musicsource, "songs", return_value=[self.song])
        self.patch(musicsource, "analysis", return_value=("Night", {"duration": 60}))
        self.patch(songtrack, "build_song", side_effect=self.export, create=True)
        thread = self.patch(server.threading, "Thread")
        code, reply = self.build()
        self.assertEqual(200, code)
        self.assertEqual(self.song["id"], reply["plan"]["music_song_id"])
        self.assertEqual(409, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual("done", server.job["state"], server.job)
        name = server.job["result"]["name"]
        self.assertNotEqual(occupied.name, name)
        self.assertEqual("mine", (occupied / "edits").read_text())
        self.assertEqual(b"song model", (self.tracks / name / (name + ".kn5")).read_bytes())
        self.assertEqual(b"selected audio", (self.tracks / name / "extension/map2lap_song.ogg").read_bytes())
        self.assertEqual(1234, server.job["result"]["length_m"])
        self.assertEqual(name, self.request("GET", "/api/music/songs")[1]["songs"][0]["track"])
        self.assertEqual(b"map image", self.request("GET", "/api/music/map?song_id=test_night")[1])
        # Identical exports are safe to retry. An edited KN5 gets its own successor.
        self.assertEqual(200, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual(name, server.job["result"]["name"])
        # Play appends weather includes to the stage's CSP car lighting.
        server.weather.install_track(self.tracks / name)
        self.assertEqual(200, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual(name, server.job["result"]["name"])
        lights = self.tracks / name / "extension/ext_config.ini"
        lights.write_bytes(lights.read_bytes().replace(b"RANGE=12", b"RANGE=8"))
        self.assertEqual(200, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertNotEqual(name, server.job["result"]["name"])
        self.assertIn(b"RANGE=8", lights.read_bytes())
        name = server.job["result"]["name"]
        model = self.tracks / name / (name + ".kn5")
        model.write_bytes(b"edited")
        self.assertEqual(200, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        successor = server.job["result"]["name"]
        self.assertNotEqual(name, successor)
        self.assertEqual(b"edited", model.read_bytes())
        self.assertEqual(successor, self.request("GET", "/api/music/songs")[1]["songs"][0]["track"])
        play = self.patch(server, "play", return_value=(200, {"ok": True}))
        self.request("POST", "/api/play", json.dumps({"name": name}).encode())
        self.assertEqual(name, play.call_args.args[0])

    def test_each_layout_replaces_the_last_with_its_own_map_line_and_timing(self):
        build = self.real_builds()
        images = set()
        previous = None
        for kind in ("route", "circuit", "route", "route"):
            folder = build(kind=kind)
            result = server.job["result"]
            self.assertEqual(result["kind"], kind)
            self.assertTrue(result["ai_line"], server.job["log"])
            self.assertTrue((folder/"ai/fast_lane.ai").is_file())
            self.assertIn("reused" if kind == previous else "on song deck", "\n".join(server.job["log"]))
            self.assertEqual(result["ab_timing"], kind == "route")
            self.assertEqual(server.mytracks.is_circuit(folder), kind != "route")
            self.assertEqual(list(self.tracks.iterdir()), [folder])
            song, = self.request("GET", "/api/music/songs")[1]["songs"]
            self.assertEqual({k: info["name"] for k, info in song["variants"]["space"].items()}, {kind: folder.name})
            url = "/api/music/map?song_id=test_night&kind="
            if previous and previous != kind:
                self.assertEqual(self.request("GET", url+previous)[0], 404)
            code, image = self.request("GET", url+kind)[:2]
            self.assertEqual(code, 200)
            images.add(image)
            previous = kind
        self.assertEqual(len(images), 2)

    def installed_city(self):
        """Create an existing city track with the files needed for listing and playback."""
        folder = self.tracks/"map2lap_music_night_cyber_space"
        (folder/"data").mkdir(parents=True)
        marker = dict(song_id=self.song["id"], kind="route", preset="cyber_space", built=1)
        (folder/server.musictrack.MARKER).write_text(json.dumps(marker))
        (folder/(folder.name+".kn5")).touch()
        (folder/"map.png").write_bytes(b"map")
        ext = folder/"extension"
        ext.mkdir()
        (ext/"map2lap_neoncity.json").write_text("{}")
        (ext/"map2lap_song.ogg").touch()
        return folder

    def test_only_space_is_available_for_new_music_tracks(self):
        build = self.real_builds()
        for preset in ("cyber_space", "unknown"):
            body = json.dumps(dict(song_id=self.song["id"], preset=preset)).encode()
            self.assertEqual(self.request("POST", "/api/music/build", body)[0], 400)
        folder = build(kind="circuit", preset="space", mixed_lanes=True)
        self.assertEqual(server.job["plan"]["music_preset"], "space")
        catalogue = self.request("GET", "/api/music/songs")[1]
        self.assertEqual(dict(catalogue["presets"]), {"space": "Space"})
        song, = catalogue["songs"]
        layout = song["variants"]["space"]["circuit"]
        self.assertEqual(layout["name"], folder.name)
        self.assertTrue(layout["mixed_lanes"])
        url = f"/api/music/map?song_id=test_night&kind=circuit&preset=space&track={folder.name}"
        self.assertEqual(self.request("GET", url)[0], 200)

    def test_installed_city_keeps_its_map_and_playback_outside_the_generator(self):
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        folder = self.installed_city()
        row, = self.request("GET", "/api/music/tracks")[1]["tracks"]
        self.assertEqual((row["name"], row["preset_label"]), (folder.name, "Cyber Space"))
        url = f"/api/music/map?song_id=test_night&kind=route&preset=cyber_space&track={folder.name}"
        self.assertEqual(self.request("GET", url)[0], 200)
        server.musictrack.prepare_playback(folder)
        config = (folder/"extension/ext_config.ini").read_text()
        self.assertIn("SCRIPT=map2lap_neoncity.lua", config)
        self.assertNotIn("SCRIPT=map2lap_moon.lua", config)
        song, = self.request("GET", "/api/music/songs")[1]["songs"]
        self.assertNotIn("cyber_space", song.get("variants", {}))
        self.assertNotIn("track", song)

    def test_space_loop_has_two_separate_forcefield_edges_and_city_has_streets(self):
        build = self.real_builds()
        space = build(kind="circuit", design="space")
        ext = space/"extension"
        self.assertTrue(json.loads((ext/"map2lap_orbit.json").read_bytes())["clouds"])
        self.assertFalse((ext/"map2lap_neoncity.lua").exists())
        sides = (ext/"map2lap_boundary.csv").read_text().strip().split("\n\n")
        self.assertEqual(len(sides), 2)
        for side in sides:
            rows = side.splitlines()
            self.assertEqual(rows[0], rows[-1])
        city = build(kind="route", design="city")
        ext = city/"extension"
        self.assertEqual(json.loads((ext/"map2lap_orbit.json").read_bytes())["clouds"], [])
        self.assertTrue(json.loads((ext/"map2lap_neoncity.json").read_bytes())["blocks"])
        self.assertFalse((ext/"map2lap_forcefield.lua").exists())
        self.assertIn("music_sodium_glass", (ext/"ext_config.ini").read_text())

    def test_design_choice_reaches_an_open_stage_and_survives_reload(self):
        from track import kn5
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        self.patch(server.musicsource, "analysis", return_value=("Night", dict(
            duration=60, window_dt=1., energy=[.55]*60, bpm=120.)))
        thread = self.patch(server.threading, "Thread")
        def build(design):
            body = json.dumps(dict(song_id=self.song["id"], kind="route", design=design)).encode()
            return self.request("POST", "/api/music/build", body)
        self.assertEqual(build("moon")[0], 400)
        code, reply = build("ocean")
        self.assertEqual(code, 200)
        self.assertEqual(reply["plan"]["music_design"], "ocean")
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual(server.job["state"], "done", server.job)
        info = self.request("GET", "/api/music/songs")[1]["songs"][0]["variants"]["space"]["route"]
        self.assertEqual(info["design"], "ocean")
        folder = self.tracks/info["name"]
        ext = folder/"extension"
        self.assertTrue((ext/"map2lap_swim.lua").is_file())
        self.assertFalse((ext/"map2lap_moon.lua").exists())
        self.assertFalse((ext/"map2lap_forcefield.lua").exists())
        meshes = kn5.walk_meshes(kn5.read(folder/(folder.name+".kn5"))["root"])
        panes = [m for m in meshes if m.name.startswith("nocol_aquarium_pane")]
        self.assertTrue(panes)
        for pane in panes:
            points = pane.vertices["pos"][pane.indices.reshape(-1, 3)]
            self.assertLess(abs(points[:, 0]-points[:, 1]).max(), 50.)

    def test_music_settings_reach_the_installed_road_and_survive_reloading(self):
        import numpy as np
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        # Give Circuit a sequence of alternating low and high accents.
        times = (9, 16, 24, 30, 39, 45, 54, 60, 67, 75, 83, 90, 101, 110)
        notes = [dict(t=t, band=2*(i%2), strength=1., source="harmonic") for i, t in enumerate(times)]
        self.patch(server.musicsource, "analysis", return_value=("Night", dict(
            duration=120, window_dt=1., energy=np.repeat([.4,.95,.6,.77],30), bpm=120., source_onsets=notes)))
        thread = self.patch(server.threading, "Thread")
        def build(kind, setting):
            body = json.dumps(dict(song_id=self.song["id"], kind=kind, setting=setting)).encode()
            return self.request("POST", "/api/music/build", body)[0]
        for setting in ("99", "501", "175.5", "flowing", "balanced"):
            self.assertEqual(build("circuit", setting), 400)
        for value in ("99", "501", "175.5"):
            self.assertEqual(build("route", value), 400)
        lengths = []
        loops = []
        maps = {}
        for kind, setting in (("route","100"), ("route","237"), ("route","500"), ("circuit","100"), ("circuit","150")):
            self.assertEqual(build(kind, setting), 200)
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
            self.assertEqual(server.job["state"], "done", server.job)
            result = server.job["result"]
            info = self.request("GET", "/api/music/songs")[1]["songs"][0][kind+"_info"]
            self.assertEqual((info["setting"], info["length_m"]), (setting, result["length_m"]))
            if kind == "route":
                lengths.append(info["length_m"])
                folder = result["name"]
                maps[folder] = (self.tracks/folder/"map.png").read_bytes()
                reply = self.request("GET", "/api/music/map?song_id=test_night&kind=route&track="+folder)
                self.assertEqual(reply[0], 200)
                self.assertTrue(reply[1] == maps[folder], "Map must come from the requested installation")
            else:
                xy = np.loadtxt(self.tracks/result["name"]/"data/map2lap_route.txt")
                np.testing.assert_array_equal(xy[0], xy[-1])
                loops.append(info["length_m"])
        self.assertAlmostEqual(lengths[1]/lengths[0], 2.37, places=2)
        self.assertAlmostEqual(lengths[2]/lengths[0], 5, places=2)
        self.assertEqual(len(set(maps.values())), 3)
        self.assertEqual(self.request("GET", "/api/music/map?song_id=test_night&kind=circuit&track="+folder)[0], 404)
        self.assertAlmostEqual(loops[1]/loops[0], 1.5, places=2)

    def real_builds(self):
        """Builder for small real stages: call it with the request fields, it returns the installed folder."""
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        self.patch(server.musicsource, "analysis", return_value=("Night", {"duration": 48, "energy": [.6]*48, "window_dt": 1}))
        thread = self.patch(server.threading, "Thread")
        def build(**fields):
            body = json.dumps({"song_id": self.song["id"], **fields}).encode()
            self.assertEqual(self.request("POST", "/api/music/build", body)[0], 200)
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
            self.assertEqual(server.job["state"], "done", server.job)
            return self.tracks/server.job["result"]["name"]
        return build

    def test_curviness_is_validated_and_saved_with_the_route(self):
        import numpy as np
        from track import songroute
        build = self.real_builds()
        for kind, value in (("route", 49), ("route", 151), ("route", 90.5), ("route", "75"),
                            ("circuit", 151), ("highway", 120)):
            body = json.dumps(dict(song_id=self.song["id"], kind=kind, curviness=value)).encode()
            self.assertEqual(self.request("POST", "/api/music/build", body)[0], 400)
        analysis = dict(duration=48, window_dt=1, energy=([.2]*3+[.8]*3)*8)
        server.musicsource.analysis.return_value = ("Night", analysis)
        folder = build(curviness=75)
        self.assertEqual(server.job["plan"]["music_curviness"], 75)
        info = self.request("GET", "/api/music/songs")[1]["songs"][0]["route_info"]
        self.assertEqual(info["curviness"], 75)
        xy = np.loadtxt(folder/"data/map2lap_route.txt")
        expected = songroute.frames(analysis, 230, curviness=75)
        np.testing.assert_allclose(xy, expected[:, [1, 3]], atol=.00051)
        path = folder/"ui/ui_track.json"
        data = json.loads(path.read_bytes())
        del data["map2lap_music_curviness"]
        path.write_text(json.dumps(data))
        self.assertEqual(server.musictrack.layout_info(folder, "route")["curviness"], 100)

    def test_circuit_curviness_survives_reloading(self):
        build = self.real_builds()
        build(kind="circuit", curviness=132)
        self.assertEqual(server.job["plan"]["music_curviness"], 132)
        info = self.request("GET", "/api/music/songs")[1]["songs"][0]["circuit_info"]
        self.assertEqual(info["curviness"], 132)
        self.assertNotIn("profile", info)

    def test_route_profile_is_validated_built_and_remembered(self):
        from track import kn5
        build = self.real_builds()
        for kind, profile in (("route", "invalid"), ("route", []), ("circuit", "alpine"), ("highway", "extreme")):
            body = json.dumps(dict(song_id=self.song["id"], kind=kind, profile=profile)).encode()
            self.assertEqual(self.request("POST", "/api/music/build", body)[0], 400)
        folder = build(kind="route", profile="downhill")
        self.assertEqual(server.job["plan"]["music_profile"], "downhill")
        info = self.request("GET", "/api/music/songs")[1]["songs"][0]["route_info"]
        self.assertEqual(info["profile"], "downhill")
        nodes = {n.name: n for n in kn5.read(folder/(folder.name+".kn5"))["root"].children}
        self.assertLess(nodes["AC_AB_FINISH_L"].matrix[13], -10.)
        path = folder/"ui/ui_track.json"
        data = json.loads(path.read_bytes())
        data["map2lap_music_profile"] = "unknown"
        path.write_text(json.dumps(data))
        self.assertEqual(server.musictrack.layout_info(folder, "route")["profile"], "mountain")
        del data["map2lap_music_profile"]
        path.write_text(json.dumps(data))
        self.assertEqual(server.musictrack.layout_info(folder, "route")["profile"], "mountain")

    def test_ai_line_can_be_disabled_and_enabled_again_for_the_same_road(self):
        from track import ailinestate, fastlane
        build = self.real_builds()
        invalid = json.dumps({"song_id": self.song["id"], "generate_ai_line": "false"}).encode()
        self.assertEqual(self.request("POST", "/api/music/build", invalid)[0], 400)
        first = build()
        expected = (first/fastlane.FILE).read_bytes()
        with mock.patch.object(fastlane, "regenerate") as generate:
            without = build(generate_ai_line=False)
            generate.assert_not_called()
        self.assertFalse(server.job["result"]["ai_line"])
        self.assertFalse((without/fastlane.FILE).exists())
        self.assertFalse((without/ailinestate.FILE).exists())
        self.assertFalse(self.request("GET", "/api/music/songs")[1]["songs"][0]["route_info"]["generate_ai_line"])
        again = build(generate_ai_line=True)
        self.assertEqual((again/fastlane.FILE).read_bytes(), expected)
        self.assertEqual(ailinestate.inspect(again/(again.name+".kn5"), False)["status"], "ready")
        self.assertEqual(list(self.tracks.iterdir()), [again])

    def test_a_changed_stage_replaces_its_previous_version_after_a_drive(self):
        build = self.real_builds()
        circuit, cyber = build(kind="circuit"), self.installed_city()
        used = []
        for setting in ("100", "110", "120", "130"):
            folder = build(setting=setting)
            self.assertFalse(circuit.exists())
            # AC keeps personal bests by folder name: a new road never takes the name of an earlier one.
            self.assertNotIn(folder.name, used)
            used.append(folder.name)
            self.assertEqual({p.name for p in self.tracks.iterdir()}, {cyber.name, folder.name})
            # Play refreshes our scripts and adds the weather include.
            config = folder/"extension/ext_config.ini"
            config.write_bytes(config.read_bytes().replace(b"[SCRIPT_...]\nSCRIPT=map2lap_songfinish.lua\n", b""))
            (folder/"extension/map2lap_soundtrack.lua").write_text("-- an earlier release")
            server.musictrack.prepare_playback(folder)
            server.weather.install_track(folder)

    def test_regeneration_keeps_only_the_last_layout_of_each_song_even_on_retry(self):
        build = self.real_builds()
        other = build()
        self.song = {"id": "second", "title": "Second"}
        with mock.patch.object(server.musictrack, "remove", return_value=False):
            route = build(design="ice")
            loop = build(kind="circuit", design="space")
        self.assertTrue(route.is_dir())
        self.assertEqual(loop, build(kind="circuit", design="space"))
        self.assertEqual(set(self.tracks.iterdir()), {other, loop})
        lap = build(kind="circuit", setting="175", lanes=6, mixed_lanes=True)
        self.assertEqual(set(self.tracks.iterdir()), {other, lap})
        row, = self.request("GET", "/api/music/songs")[1]["songs"]
        self.assertEqual(list(row["variants"]["space"]), ["circuit"])
        self.assertEqual(row["circuit_info"]["lanes"], 6)
        next_route = build()
        self.assertNotEqual(next_route.name, route.name)
        self.assertEqual(set(self.tracks.iterdir()), {other, next_route})

    def test_a_version_in_use_stays_and_goes_with_the_next_build(self):
        build = self.real_builds()
        first = build(setting="100")
        rename = Path.rename
        def locked(path, target):
            if path == first:
                raise PermissionError("open in another program")
            return rename(path, target)
        with mock.patch.object(Path, "rename", locked):
            second = build(setting="110")
        self.assertTrue((first/(first.name+".kn5")).is_file())
        third = build(setting="120")
        self.assertEqual([p.name for p in self.tracks.iterdir()], [third.name])
        self.assertNotEqual(second.name, third.name)

    def legacy_layouts(self, build):
        """Simulate a library from when each layout kept its own installation."""
        with mock.patch.object(server.musictrack, "remove", return_value=False):
            return build(), build(kind="circuit")

    def test_delete_removes_the_installed_stage_and_its_build_result(self):
        build = self.real_builds()
        route = build()
        self.assertEqual(self.request("POST", "/api/delete", json.dumps({"name": route.name}).encode())[0], 200)
        self.assertEqual(list(self.tracks.iterdir()), [])
        song, = self.request("GET", "/api/music/songs")[1]["songs"]
        self.assertNotIn("variants", song)
        self.assertIsNone(self.request("GET", "/api/status")[1].get("result"))
        other = self.tracks/"monza"
        other.mkdir()
        self.assertEqual(self.request("POST", "/api/delete", b'{"name":"monza"}')[0], 404)
        self.assertTrue(other.is_dir())

    def imported_song(self):
        """Put the test song into an isolated import library; returns its folder."""
        self.song = {"id": "upload-night", "title": "Night"}
        self.patch(server.musicsource, "IMPORTS", new=self.ac/"imports")
        folder = self.ac/"imports/upload-night"
        folder.mkdir(parents=True)
        (folder/"title").write_text("Night")
        (folder/"track.json").write_text("{}")
        return folder

    def delete(self, folder, **choices):
        return self.request("POST", "/api/delete", json.dumps({"name": folder.name, **choices}).encode())

    def test_delete_takes_the_other_tracks_and_the_song_file_only_when_chosen(self):
        song = self.imported_song()
        build = self.real_builds()
        route, circuit = self.legacy_layouts(build)
        cyber = self.installed_city()
        self.song = {"id": "upload-other", "title": "Other"}
        other = build()
        self.assertEqual(self.delete(route)[0], 200)
        self.assertTrue(song.is_dir())
        self.assertEqual({p.name for p in self.tracks.iterdir()}, {circuit.name, cyber.name, other.name})
        self.assertEqual(self.delete(circuit, song_tracks=True, song_file=True)[0], 200)
        self.assertFalse(song.exists())
        self.assertEqual([p.name for p in self.tracks.iterdir()], [other.name])

    def test_the_song_file_can_go_while_its_other_tracks_stay(self):
        song = self.imported_song()
        build = self.real_builds()
        route, circuit = self.legacy_layouts(build)
        rows = self.request("GET", "/api/music/tracks")[1]["tracks"]
        self.assertEqual([row["song_file"] for row in rows], [True, True])
        self.assertEqual(self.delete(route, song_file=True)[0], 200)
        self.assertFalse(song.exists())
        row, = self.request("GET", "/api/music/tracks")[1]["tracks"]
        self.assertEqual((row["name"], row["title"], row["song_file"]), (circuit.name, "Night", False))

    def test_deleting_a_song_file_also_drops_its_shuffle_copy(self):
        self.imported_song()
        track = self.tracks/"map2lap_music_night"
        marker = track/server.musictrack.MARKER
        marker.parent.mkdir(parents=True)
        marker.write_text(json.dumps({"song_id": self.song["id"]}))
        (track/(track.name + ".kn5")).touch()
        cache = self.ac/"cache/map2lap_music"
        cache.mkdir(parents=True)
        recording = cache/server.musictrack._shuffle_file(self.song["id"])
        recording.write_bytes(b"selected audio")
        self.assertEqual(self.delete(track, song_file=True)[0], 200)
        self.assertFalse(recording.exists())

    def test_a_locked_track_keeps_the_song_file(self):
        song = self.imported_song()
        build = self.real_builds()
        route, circuit = self.legacy_layouts(build)
        rename = Path.rename
        def locked(path, target):
            if path == circuit:
                raise PermissionError("open in another program")
            return rename(path, target)
        with mock.patch.object(Path, "rename", locked):
            code, reply = self.delete(route, song_tracks=True, song_file=True)
        self.assertEqual((code, reply["deleted"]), (409, True))
        self.assertEqual([p.name for p in self.tracks.iterdir()], [circuit.name])
        self.assertTrue(song.is_dir())

    def test_highway_is_read_only_for_existing_installs(self):
        build = self.real_builds()
        body = json.dumps(dict(song_id=self.song["id"], kind="highway")).encode()
        self.assertEqual(self.request("POST", "/api/music/build", body)[0], 400)
        folder = self.tracks/"map2lap_music_night_highway"
        (folder/"data").mkdir(parents=True)
        (folder/"ui").mkdir()
        (folder/(folder.name+".kn5")).touch()
        (folder/server.musictrack.MARKER).write_text(json.dumps(dict(song_id=self.song["id"], kind="highway", built=1, files={})))
        (folder/"ui/ui_track.json").write_text(json.dumps(dict(length="2345", map2lap_music_setting="150")))
        row, = self.request("GET", "/api/music/tracks")[1]["tracks"]
        self.assertEqual((row["kind"], row["setting"], row["preset_label"]), ("highway", "150", "City"))
        build(kind="route")
        self.assertTrue(folder.is_dir(), "A retired layout cannot be regenerated")

    def test_my_tracks_lists_every_installed_stage_with_its_best_time(self):
        build = self.real_builds()
        route = build(setting="130")
        (route/"map.png").write_bytes(b"edited route")
        server.job.update(state="idle", result=None)
        changed = build(kind="circuit")
        (changed/"map.png").write_bytes(b"own map")
        circuit = build(kind="circuit", setting="technical")
        self.patch(server.personalbest, "fastest_by_track", return_value={circuit.name: ("ks_car", 61234)})
        self.patch(server, "car_name", return_value="Fast car")
        code, reply = self.request("GET", "/api/music/tracks")
        self.assertEqual(code, 200)
        rows = {row["name"]: row for row in reply["tracks"]}
        # Newest first. The version changed by hand stays and can be deleted here too.
        self.assertEqual([row["name"] for row in reply["tracks"]], [circuit.name, changed.name, route.name])
        row = rows[circuit.name]
        self.assertEqual((row["title"], row["song_id"], row["kind"], row["preset"], row["preset_label"], row["setting"]),
                         ("Night", "test_night", "circuit", "space", "Desert", "100"))
        self.assertEqual(row["kn5_bytes"], (circuit/(circuit.name+".kn5")).stat().st_size)
        self.assertEqual(row["best_lap"], {"car": "Fast car", "time_ms": 61234})
        self.assertEqual((rows[route.name]["setting"], rows[route.name].get("best_lap")), ("130", None))
        # The music workspace shows the same facts for its chosen track.
        variant = self.request("GET", "/api/music/songs")[1]["songs"][0]["variants"]["space"]["circuit"]
        self.assertEqual([variant[k] for k in ("name", "built", "kn5_bytes", "best_lap")],
                         [row[k] for k in ("name", "built", "kn5_bytes", "best_lap")])
        # A song whose recording is gone keeps its track.
        self.patch(server.musicsource, "songs", return_value=[])
        self.assertEqual(len(self.request("GET", "/api/music/tracks")[1]["tracks"]), 3)

    def test_unknown_song_ac_running_and_stop_before_install(self):
        from app import musicsource
        self.patch(musicsource, "songs", return_value=[self.song])
        self.patch(musicsource, "analysis", return_value=("Night", {}))
        self.patch(songtrack, "build_song", side_effect=self.export, create=True)
        thread = self.patch(server.threading, "Thread")
        self.assertEqual(404, self.request("POST", "/api/music/build", b'{"song_id":"other"}')[0])
        with mock.patch.object(server.route_race, "ac_running", return_value=True):
            self.assertEqual(409, self.build()[0])
        self.assertEqual(200, self.build()[0])
        self.assertEqual(200, self.request("POST", "/api/stop", b"{}")[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual("stopped", server.job["state"])
        self.assertEqual([], list(self.tracks.iterdir()))

    def test_a_build_reports_its_steps_and_logs_what_it_made(self):
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        self.patch(server.musicsource, "analysis", return_value=("Night", {"duration": 48, "bpm": 127.98, "energy": [.6]*48, "window_dt": 1}))
        thread = self.patch(server.threading, "Thread")
        seen = []
        real = server._music_step
        self.patch(server, "_music_step", side_effect=lambda phase: (real(phase), seen.append(dict(server.job["progress"])))[0])
        plan = self.build()[1]["plan"]
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual(server.job["state"], "done", server.job)
        self.assertEqual([p["phase"] for p in seen], plan["phases"])
        self.assertEqual(plan["phases"][-2:], ["ai_line", "install"])
        self.assertEqual([(p["step"], p["steps"]) for p in seen], [(i, 5) for i in range(1, 6)])
        log = "\n".join(server.job["log"])
        self.assertIn("Song: Night, 0:48, 128 BPM", log)
        self.assertIn("Route, stage length 230%, Space", log)
        self.assertIn("20 starts and 20 pit boxes", log)
        self.assertIn("content/tracks/" + server.job["result"]["name"], log)

    def test_stop_takes_effect_at_the_next_step(self):
        self.patch(server.musicsource, "songs", side_effect=lambda: [dict(self.song)])
        self.patch(server.musicsource, "analysis", return_value=("Night", {"duration": 48, "energy": [.6]*48, "window_dt": 1}))
        thread = self.patch(server.threading, "Thread")
        real = server._music_step
        def stop_in_scenery(phase):
            real(phase)
            if phase == "song_scenery":
                server.job["state"] = "stopping"
        self.patch(server, "_music_step", side_effect=stop_in_scenery)
        self.build()
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual((server.job["state"], server.job["progress"]["phase"]), ("stopped", "song_scenery"))
        self.assertEqual(server.job["log"][-1], "Stopped.")
        self.assertEqual([], list(self.tracks.iterdir()))

    def test_ac_opens_during_generation_leaves_no_partial_install(self):
        from app import musicsource
        self.patch(musicsource, "songs", return_value=[self.song])
        self.patch(musicsource, "analysis", return_value=("Night", {}))
        self.patch(songtrack, "build_song", side_effect=self.export)
        thread = self.patch(server.threading, "Thread")
        self.assertEqual(200, self.build()[0])
        thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        previous = self.tracks/server.job["result"]["name"]
        self.assertEqual(200, self.request("POST", "/api/music/build", b'{"song_id":"test_night","kind":"circuit"}')[0])
        with mock.patch.object(server.route_race, "ac_running", return_value=True):
            thread.call_args.kwargs["target"](*thread.call_args.kwargs["args"])
        self.assertEqual("error", server.job["state"])
        self.assertIn("Assetto Corsa", server.job["error"])
        self.assertEqual([previous], list(self.tracks.iterdir()))
        self.assertTrue((previous / (previous.name+".kn5")).is_file())

    def test_upload_size_origin_and_filename(self):
        from app import musicsource
        upload = self.patch(musicsource, "upload", return_value=self.song)
        path, mime = "/api/music/upload?name=Night%20drive.mp3", "application/octet-stream"
        self.assertEqual((200, {"song": dict(self.song, planet="desert")}), self.request("POST", path, b"song", mime))
        upload.assert_called_once_with("Night drive.mp3", b"song")
        self.assertEqual(413, self.request("POST", path, b"", mime, {"Content-Length": str(musicsource.MAX_UPLOAD_BYTES + 1)})[0])
        self.assertEqual(403, self.request("POST", path, b"song", "text/plain")[0])
        upload.assert_called_once()


if __name__ == "__main__":
    unittest.main()
