"""tools/publish_track.py: an installed track packed as an official track, as My tracks → Official installs it."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "src")]

import publish_track as pt  # noqa: E402
from app import official  # noqa: E402


def _track(root, name="schulterndorf_grafenstein", cars=False):
    """A small installed track as a build and a Play leave it."""
    t = Path(root, name)
    for d in ("ai", "data/map2lap_editor", "data/map2lap_models/assets", "data/map2lap_paints", "extension/trees", "ui"):
        (t / d).mkdir(parents=True, exist_ok=True)
    (t / f"{name}.kn5").write_bytes(b"kn5" * 1000)
    (t / "map2lap_dnf.kn5").write_bytes(b"dnf")
    (t / "models.ini").write_text(f"[MODEL_0]\nFILE={name}.kn5\n[MODEL_1]\nFILE=map2lap_dnf.kn5\n")
    (t / "ai/fast_lane.ai").write_bytes(b"ai")
    (t / "data/surfaces.ini").write_text("[SURFACE_0]\nKEY=ROAD\n")
    (t / "data/ai_hints.ini.backup").write_text("")
    (t / "data/map2lap_objects.json").write_text("{}")
    (t / "data/map2lap_editor/0_0.zip").write_bytes(b"editor")
    (t / "extension/ext_config.ini").write_text("[ABOUT]\n")
    (t / "extension/trees/trees.txt").write_text("tree")
    (t / "ui/ui_track.json").write_text(json.dumps({"name": "Schulterndorf – Grafenstein", "author": "Map2Lap"}))
    (t / "data/map2lap.json").write_text(json.dumps({
        "title": "Schulterndorf – Grafenstein", "points": [[46.6, 14.4], [46.7, 14.5]], "area": None,
        "length_m": 2639.0, "tiles": 24, "edits": {"base": "x"}}))
    if cars:
        (t / "extension/map2lap_cars").mkdir()
        (t / "extension/map2lap_cars/LICENSE.txt").write_text("ProbablyNotG")
    return t


class StageTest(unittest.TestCase):
    def test_stages_the_official_folder_without_editor_or_play_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _track(tmp)
            out = pt.stage(src, Path(tmp, "stage"), "schulterndorf", 1, "Schulterndorf")
            self.assertEqual(out.name, "m2l_schulterndorf")
            files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
            self.assertIn("m2l_schulterndorf.kn5", files)
            self.assertEqual((out / "m2l_schulterndorf.kn5").read_bytes(), b"kn5" * 1000)
            for gone in ("schulterndorf_grafenstein.kn5", "map2lap_dnf.kn5", "models.ini", "data/map2lap_objects.json",
                         "data/map2lap_editor/0_0.zip", "data/ai_hints.ini.backup"):
                self.assertNotIn(gone, files)
            self.assertFalse((out / "data/map2lap_models").exists() or (out / "data/map2lap_paints").exists())
            info = json.loads((out / "data/map2lap.json").read_text())
            self.assertEqual(info["official"], {"id": "schulterndorf", "version": 1})
            self.assertNotIn("edits", info)
            self.assertEqual(info["title"], "Schulterndorf")
            self.assertEqual(json.loads((out / "ui/ui_track.json").read_text())["name"], "Schulterndorf")
            self.assertTrue(src.joinpath("schulterndorf_grafenstein.kn5").is_file())     # the source stays as it was

    def test_attribution_names_the_parked_cars_only_when_the_track_has_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            plain = pt.stage(_track(tmp, "a"), Path(tmp, "s1"), "a", 1, "A")
            cars = pt.stage(_track(tmp, "b", cars=True), Path(tmp, "s2"), "b", 1, "B")
            self.assertIn("OpenStreetMap", (plain / "ATTRIBUTION.txt").read_text())
            self.assertNotIn("ProbablyNotG", (plain / "ATTRIBUTION.txt").read_text())
            self.assertIn("ProbablyNotG", (cars / "ATTRIBUTION.txt").read_text())


class RefusalTest(unittest.TestCase):
    def test_finds_personal_paths_in_text_and_utf16_binaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = _track(tmp)
            self.assertEqual(pt.personal(t, [b"/srv/checkout"]), [])
            (t / "extension/ext_config.ini").write_text("PATH=/home/someone/ac\n")
            (t / "ai/fast_lane.ai").write_bytes(b"\0" + "C:\\Users\\Julie\\x".encode("utf-16-le"))
            (t / "data/surfaces.ini").write_text("x=/srv/checkout/cache\n")
            found = pt.personal(t, [b"/srv/checkout"])
            self.assertEqual(sorted(found), ["ai/fast_lane.ai", "data/surfaces.ini", "extension/ext_config.ini"])

    def test_refuses_imported_models_and_materials_not_shipped_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = _track(tmp)
            shipped = Path(tmp, "assets/library")
            (shipped / "objects/lib1").mkdir(parents=True)
            (shipped / "materials/mat1").mkdir(parents=True)
            models, paints = t / "data/map2lap_models/assets", t / "data/map2lap_paints"

            def asset(folder, record):
                folder.mkdir(parents=True)
                (folder / "asset.json").write_text(json.dumps(record))
            asset(models / "a1", {"name": "Parked car", "builtin": {"name": "p1"}, "library": "zzz"})
            asset(models / "a2", {"name": "Shipped bench", "library": "lib1"})
            asset(paints / "grass" / "k1", {"name": "Shipped grass", "library": "mat1"})
            self.assertEqual(pt.imported(t, Path(tmp)), [])
            asset(models / "a3", {"name": "My house", "library": "own1"})
            asset(paints / "grass" / "k2", {"name": "My photo", "library": "own2"})
            self.assertEqual(sorted(pt.imported(t, Path(tmp))), ["material My photo", "model My house"])


def _song(root, kind="circuit", name="map2lap_music_night_circuit", ai=True):
    """A small installed song track as a music build leaves it: no data/map2lap.json, the recording in its extension."""
    t = Path(root, name)
    for d in ("ai", "data", "extension/map2lap_shuffle", "ui"):
        (t / d).mkdir(parents=True, exist_ok=True)
    (t / f"{name}.kn5").write_bytes(b"kn5" * 1000)
    if ai:
        (t / "ai/fast_lane.ai").write_bytes(b"ai")
    (t / "data/map2lap_music.json").write_text(json.dumps({"song_id": "catalog-1", "built": 1797616526.8, "kind": kind,
                                                           "preset": "space"}))
    (t / "extension/map2lap_song.ogg").write_bytes(b"OggS")
    (t / "extension/map2lap_soundtrack.lua").write_text("-- song")
    (t / "extension/map2lap_moon.lua").write_text("-- sky")
    (t / "extension/map2lap_orbit.json").write_text(json.dumps({"objects": [], "music": {"energy": [.1, .9, .4], "energy_dt": .05,
                                                                                         "bass": [0, 1, 0], "bass_dt": .02}}))
    (t / "extension/map2lap_shuffle/playlist.json").write_text("{}")
    (t / "extension/ext_config.ini").write_bytes(b"[SCRIPT_...]\r\nSCRIPT=map2lap_soundtrack.lua\r\n\r\n"
                                                 b"[SCRIPT_...]\r\nSCRIPT=map2lap_moon.lua\r\n")
    (t / "ui/ui_track.json").write_text(json.dumps({"name": "Night · Ocean", "author": "Map2Lap", "version": "0.8.0",
                                                    "length": "6850", "pitboxes": "20"}))
    return t


class SongTest(unittest.TestCase):
    """A song track goes online as the track alone: no recording, and nothing that looks for one."""

    def test_packing_an_older_city_upgrades_the_wet_pass_without_changing_the_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _song(tmp)
            ext = src/"extension"
            (ext/"map2lap_roadwear.json").write_text('{"wet":true}')
            (ext/"map2lap_wet.json").write_text('[[2,6,9,1,0.5,0.1]]')
            (ext/"map2lap_roadwear.lua").write_text("old")
            (ext/"map2lap_wet.hlsl").write_text("old")
            out = pt.stage(src, Path(tmp, "stage"), "night", 2, "Night")/"extension"
            self.assertTrue((out/"map2lap_glints.png").is_file())
            self.assertIn("txGlints", (out/"map2lap_roadwear.lua").read_text())
            self.assertIn("txGlints", (out/"map2lap_wet.hlsl").read_text())
            self.assertEqual((ext/"map2lap_roadwear.lua").read_text(), "old")
            self.assertFalse((ext/"map2lap_glints.png").exists())

    def test_the_package_has_neither_the_recording_nor_its_player(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = _song(tmp)
            out = pt.stage(src, Path(tmp, "stage"), "night", 1, "Night")
            files = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
            for gone in ("extension/map2lap_song.ogg", "extension/map2lap_soundtrack.lua", "data/map2lap_music.json",
                         "extension/map2lap_shuffle/playlist.json"):
                self.assertNotIn(gone, files)
            config = (out / "extension/ext_config.ini").read_text()
            self.assertNotIn("soundtrack", config)
            self.assertEqual(config.count("[SCRIPT_...]"), 2)
            self.assertIn("SCRIPT=map2lap_moon.lua", config)
            self.assertTrue((src / "extension/map2lap_song.ogg").is_file())      # the source stays as it was

    def test_the_lights_stay_fully_on_without_the_music(self):
        with tempfile.TemporaryDirectory() as tmp:
            ext = pt.stage(_song(tmp), Path(tmp, "stage"), "night", 1, "Night") / "extension"
            self.assertIn("SCRIPT=" + pt.STEADY_LIGHT, (ext / "ext_config.ini").read_text())
            orbit = json.loads((ext / "map2lap_orbit.json").read_text())
            self.assertEqual(orbit["objects"], [])
            self.assertEqual(orbit["music"], {"steady": True, "energy": [1, 1], "energy_dt": 1, "bass": [1, 1], "bass_dt": 1})
            for name in (pt.STEADY_LIGHT, "map2lap_moon.lua"):      # (an older build's sky script knows no steady light)
                self.assertEqual((ext / name).read_bytes(), (ROOT / "src/track" / name).read_bytes())

    def test_the_manifest_is_one_the_site_takes(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pt.stage(_song(tmp), Path(tmp, "stage"), "night", 1, "Night")
            info = pt.track_json(out, "night", 1)
            self.assertEqual((info["kind"], info["length_m"], info["tiles"], info["pitboxes"], info["title"]),
                             ("circuit", 6850.0, 1, 20, "Night"))     # (the site refuses fewer than one tile)

    def test_my_tracks_lists_it_as_a_map2lap_track(self):
        with tempfile.TemporaryDirectory() as tmp:
            pt.stage(_song(tmp, kind="route"), Path(tmp, "content/tracks"), "night", 1, "Night")
            (track,) = pt.mytracks.listing(tmp)
            self.assertEqual((track["name"], track["kind"], track["official"]), ("m2l_night", "route", {"id": "night", "version": 1}))
            self.assertTrue(track["song"])

    def test_names_no_map_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = pt.stage(_song(tmp), Path(tmp, "stage"), "night", 1, "Night")
            self.assertNotIn("OpenStreetMap", (out / "ATTRIBUTION.txt").read_text())

    def test_refuses_what_the_race_server_cannot_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(pt.song_refusals(_song(tmp)), [])
            self.assertIn("AI line", pt.song_refusals(_song(tmp, name="map2lap_music_b", ai=False))[0])
            self.assertIn("Highway", pt.song_refusals(_song(tmp, kind="highway", name="map2lap_music_c"))[0])
            self.assertEqual(pt.song_refusals(_track(tmp)), [])


class PackTest(unittest.TestCase):
    def test_parts_install_through_the_apps_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = pt.stage(_track(tmp), Path(tmp, "stage"), "schulterndorf", 1, "Schulterndorf")
            parts = pt.pack(staged, Path(tmp, "release"), part_bytes=1500)
            self.assertGreater(len(parts), 1)
            self.assertEqual([p.name for p in parts], sorted(p.name for p in parts))
            self.assertTrue(all(p.name.startswith("m2l_schulterndorf.zip.") for p in parts))
            self.assertTrue(all(p.stat().st_size <= 1500 for p in parts))
            urls = {official.DOWNLOADS + "schulterndorf-v1/" + p.name: p for p in parts}
            entry = {"id": "schulterndorf", "folder": "m2l_schulterndorf", "version": 1, "kind": "route",
                     "title": "Schulterndorf",
                     "parts": [{"url": u, "size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                               for u, p in urls.items()]}
            self.assertEqual(official.parse_catalog({"schema": 1, "tracks": [entry]}), [entry])
            ac = Path(tmp, "ac")
            (ac / "content/tracks").mkdir(parents=True)
            official.install(str(ac), entry, fetch=lambda url: io.BytesIO(urls[url].read_bytes()),
                             work=str(Path(tmp, "work")))
            installed = ac / "content/tracks/m2l_schulterndorf"
            self.assertEqual((installed / "m2l_schulterndorf.kn5").read_bytes(), b"kn5" * 1000)

    def test_a_small_track_is_one_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = pt.stage(_track(tmp), Path(tmp, "stage"), "x", 1, "X")
            self.assertEqual([p.name for p in pt.pack(staged, Path(tmp, "release"))], ["m2l_x.zip"])

    def test_track_json_says_what_the_site_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            staged = pt.stage(_track(tmp), Path(tmp, "stage"), "schulterndorf", 2, "Schulterndorf")
            (staged / "ui/ui_track.json").write_text('{"pitboxes":"7"}')
            info = pt.track_json(staged, "schulterndorf", 2, "Short and narrow")
            self.assertEqual(info, {"schema": 1, "id": "schulterndorf", "folder": "m2l_schulterndorf", "version": 2,
                                    "title": "Schulterndorf", "kind": "route", "length_m": 2639.0, "tiles": 24,
                                    "pitboxes": 7, "kn5_bytes": 3000, "description": "Short and narrow"})

    def test_ids_follow_the_catalogs_alphabet(self):
        self.assertEqual(pt.check_id("schulterndorf_grafenstein"), "schulterndorf_grafenstein")
        for bad in ("Schulterndorf", "a-b", "", "x" * 65):
            with self.assertRaises(ValueError):
                pt.check_id(bad)


if __name__ == "__main__":
    unittest.main()
