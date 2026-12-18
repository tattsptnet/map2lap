"""Import of a Kunos layout: a new track under Built that the Editor edits like ours, the Kunos folder only read."""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(ENGINE, "..", "src")))

from app import kunosimport, kunostracks, mytracks, trackview  # noqa: E402
from track import kn5, objectlist  # noqa: E402

IDENTITY = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)


def mesh(name, x):
    v = np.zeros(3, kn5.VERTEX)
    v["pos"] = [(x, 0, 0), (x + 1, 0, 0), (x, 1, 0)]
    return kn5.Node(2, name, 1, vertices=v, indices=np.arange(3, dtype="<u2"), lod_out=100.0,
                    bs_center=(0.0, 0.0, 0.0), bs_radius=1.0)


def write_kn5(path, *children):
    material = kn5.Material("m", "ksPerPixel", 0, 0, 0, [], [("txDiffuse", 0, "t.dds")])
    kn5.write(path, [("t.dds", b"T" * 8)], [material], kn5.Node(1, "root", 1, matrix=IDENTITY, children=list(children)))


def snapshot(folder):
    return sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in Path(folder).rglob("*"))


class KunosImportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.ac = self.dir.name
        k = Path(self.ac, "content/tracks/ks_fake")
        (k / "club/data").mkdir(parents=True)
        (k / "club/ai").mkdir()
        (k / "ui/club").mkdir(parents=True)
        (k / "skins/default").mkdir(parents=True)
        wall = mesh("01WALL555", 300)
        wall.renderable = 0
        write_kn5(k / "ks_fake.kn5", mesh("house", 0), mesh("1ROAD", 5), wall)
        start = kn5.Node(1, "AC_START_0", 1, matrix=(*IDENTITY[:12], 50.0, 0.0, 0.0, 1.0), children=[mesh("AC_START_0", 0)])
        write_kn5(k / "2.kn5", mesh("fence", 20), start)
        (k / "models_club.ini").write_text("[MODEL_0]\nFILE=ks_fake.kn5\nPOSITION=0,0,0\nROTATION=0,0,0\n\n"
                                           "[MODEL_1]\nFILE=2.kn5\nPOSITION=0,0,10\nROTATION=0,0,0\n")
        (k / "club/data/surfaces.ini").write_text("[SURFACE_0]\nKEY=ROAD\nIS_VALID_TRACK=1\n")
        (k / "club/ai/fast_lane.ai").write_bytes(b"lane")
        (k / "club/map.png").write_bytes(b"png")
        (k / "ui/club/ui_track.json").write_text(json.dumps({"name": "Fake Club", "pitboxes": "4", "tags": []}))
        (k / "skins/default/ads.dds").write_bytes(b"ad")
        csp = Path(self.ac, "extension/config/tracks")
        csp.mkdir(parents=True)
        (csp / "ks_fake.ini").write_text("[LIGHTING]\n")
        (csp / "ks_fake__lights.kn5").write_bytes(b"lights")
        self.kunos = k
        for patcher in (mock.patch.dict(kunostracks.LAYOUTS, {"ks_fake": ("club",)}), mock.patch.object(mytracks, "ROOT", self.ac)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def tearDown(self):
        self.dir.cleanup()

    def folder(self, name):
        return Path(self.ac, "content/tracks", name)

    def test_writes_a_track_the_editor_opens(self):
        r = kunosimport.run(self.ac, "ks_fake", "club")
        self.assertEqual(r, {"name": "ks_fake_club", "title": "Fake Club (Map2Lap)"})
        d = self.folder("ks_fake_club")
        for f in ("ks_fake_club.kn5", "data/map2lap_objects.json", "data/surfaces.ini", "ai/fast_lane.ai", "map.png",
                  "ui/ui_track.json", "skins/default/ads.dds", "extension/ext_config.ini", "extension/ks_fake__lights.kn5"):
            self.assertTrue((d / f).is_file(), f)
        info = mytracks.load(str(d))
        self.assertEqual(info["kunos"]["folder"], "ks_fake")
        self.assertEqual(info["kunos"]["layout"], "club")
        self.assertEqual((info["title"], info["kind"]), ("Fake Club (Map2Lap)", "circuit"))
        self.assertEqual(json.loads((d / "ui/ui_track.json").read_text())["name"], "Fake Club (Map2Lap)")
        self.assertEqual(trackview.kn5_path(self.ac, "ks_fake_club"), str(d / "ks_fake_club.kn5"))
        listed = trackview.list_of(str(d / "ks_fake_club.kn5"))
        self.assertEqual(listed["kunos"]["details"], [{"mesh": n, "meshes": [n]} for n in ("house", "fence", "01WALL555")])
        np.testing.assert_allclose(listed["kunos"]["at"][1], [20.5, 0.5, 10.0])

    def test_the_editor_sees_ac_nodes_where_ac_puts_them(self):
        name = kunosimport.run(self.ac, "ks_fake", "club")["name"]
        index = trackview.index(self.ac, name)
        self.assertIsNotNone(index["start"])
        start = next(m for m in index["meshes"] if m["name"] == "AC_START_0")
        i = start["i"]
        np.testing.assert_allclose(start["center"], [50, 0, 10])
        vertices = np.frombuffer(trackview.mesh_bytes(self.ac, name, i, index["revision"]), kn5.VERTEX, 3)
        np.testing.assert_allclose(vertices["pos"][1], [51, 0, 10])

    def test_a_wall_of_its_own_is_shown_to_the_editor_as_collision(self):
        name = kunosimport.run(self.ac, "ks_fake", "club")["name"]
        index = trackview.index(self.ac, name)
        walls = [m for m in index["meshes"] if m["name"] == "01WALL555"]
        self.assertEqual(len(walls), 1)
        self.assertTrue(walls[0]["collision"])
        self.assertNotIn("collision", next(m for m in index["meshes"] if m["name"] == "house"))

    def test_save_after_deleting_an_object_keeps_the_rest_and_the_ac_nodes(self):
        from app import trackcopy, trackedits
        name = kunosimport.run(self.ac, "ks_fake", "club")["name"]
        now = trackedits.load(self.ac, name)
        trackedits.save(self.ac, name, {"base": now["base"], "revision": now["revision"], "id": "x", "object_sorts": [],
                                        "deleted": [{"id": "kunos#1", "position": [0, 0, 0]}]})
        with mock.patch("track.route_race.ac_running", return_value=False):
            trackcopy.save(self.ac, name)
        k = kn5.read(trackview.kn5_path(self.ac, name))
        meshes = {n.name for n in kn5.walk_meshes(k["root"])}
        self.assertNotIn("fence", meshes)
        self.assertLessEqual({"house", "01WALL555", "AC_START_0"}, meshes)
        start = next(c for c in k["root"].children if c.name == "AC_START_0")
        self.assertEqual(start.matrix[12:15], (50.0, 0.0, 10.0))

    def test_trees_in_one_mesh_become_runs_of_triangles_each_its_own_object(self):
        # (Barcelona: the forest mesh E holds 570 trees, their triangles taking turns)
        v = np.zeros(12, kn5.VERTEX)
        v["pos"] = [(100, 0, 0), (101, 0, 0), (100, 1, 0), (200, 0, 0), (201, 0, 0), (200, 1, 0),
                    (100, 0, 1), (101, 0, 1), (100, 1, 1), (200, 0, 1), (201, 0, 1), (200, 1, 1)]
        forest = kn5.Node(2, "E", 1, vertices=v, indices=np.arange(12, dtype="<u2"), lod_out=450.0,
                          bs_center=(150.0, 0.0, 0.0), bs_radius=60.0)
        write_kn5(self.kunos / "2.kn5", mesh("fence", 20), forest)
        name = kunosimport.run(self.ac, "ks_fake", "club")["name"]
        path = trackview.kn5_path(self.ac, name)
        listed = trackview.list_of(path)["kunos"]
        trees = [k for k, d in enumerate(listed["details"]) if d["mesh"] == "E"]
        self.assertEqual(len(trees), 2)
        scan = kn5.scan(path)
        with open(path, "rb") as f:
            for k in trees:
                (number, first, count), = listed["faces"][k]
                vertices, triangles = kn5.mesh_arrays(f, scan["meshes"][number])
                xs = vertices["pos"][triangles[first:first + count].ravel(), 0]
                self.assertEqual((count, round(float(np.ptp(xs)))), (2, 1))   # (one tree's two triangles, whole)
        self.assertTrue(objectlist.well_formed(trackview.list_of(path)))

    def test_surface_keys_are_acs_own_and_the_layouts(self):
        # (AC reads system/data/surfaces.ini before the layout's: Barcelona's own lists no GRASS, its 1.kn5 has 14GRASS7)
        system = Path(self.ac, "system/data")
        system.mkdir(parents=True)
        (system / "surfaces.ini").write_text("[SURFACE_0]\nKEY=ROAD\n[SURFACE_1]\nKEY=ICE\n")
        keys = kunosimport._keys(self.ac, self.kunos / "club/data/surfaces.ini")
        self.assertLessEqual({"ROAD", "GRASS", "KERB", "SAND", "ICE"}, set(keys))

    def test_leaves_the_kunos_folder_untouched(self):
        before = snapshot(self.kunos), snapshot(Path(self.ac, "extension"))
        kunosimport.run(self.ac, "ks_fake", "club")
        self.assertEqual((snapshot(self.kunos), snapshot(Path(self.ac, "extension"))), before)

    def test_a_second_import_gets_its_own_name(self):
        kunosimport.run(self.ac, "ks_fake", "club")
        self.assertEqual(kunosimport.run(self.ac, "ks_fake", "club")["name"], "ks_fake_club_2")

    def test_a_folder_name_with_a_hyphen_gives_an_editor_name(self):
        Path(self.ac, "content/tracks/ks_fake").rename(Path(self.ac, "content/tracks/trento-fake"))
        with mock.patch.dict(kunostracks.LAYOUTS, {"trento-fake": ("club",)}):
            name = kunosimport.run(self.ac, "trento-fake", "club")["name"]
        self.assertEqual(name, "trento_fake_club")
        trackview.index(self.ac, name)

    def test_an_unknown_layout_is_refused(self):
        with self.assertRaises(kunosimport.Refused):
            kunosimport.run(self.ac, "ks_fake", "gp")
        self.assertEqual(sorted(os.listdir(Path(self.ac, "content/tracks"))), ["ks_fake"])

    def test_a_failure_leaves_no_folder(self):
        with mock.patch("track.kunosmerge.merge", side_effect=OSError("disk")), self.assertRaises(OSError):
            kunosimport.run(self.ac, "ks_fake", "club")
        self.assertEqual(sorted(os.listdir(Path(self.ac, "content/tracks"))), ["ks_fake"])

    def test_an_unreadable_source_is_refused_in_plain_words(self):
        with mock.patch("track.kunosmerge.merge", side_effect=PermissionError("locked")), \
                self.assertRaisesRegex(kunosimport.Refused, "Could not read"):
            kunosimport.run(self.ac, "ks_fake", "club")

    def test_listed_as_edited_never_outdated_and_never_hostable(self):
        from app import lobbyfresh
        kunosimport.run(self.ac, "ks_fake", "club")
        with mock.patch.object(mytracks.version, "outdated", return_value=True):
            t = next(t for t in mytracks.listing(self.ac) if t["name"] == "ks_fake_club")
        self.assertEqual((t["edited"], t["outdated"], t["current_copy"]), (True, False, None))
        self.assertEqual((t["points"], t["line"], t["area"]), ([], None, None))      # (the page's map reads points[0]: no line, no crash)
        ui = {"pitboxes": 4}
        self.assertEqual(lobbyfresh.hostable(t, ui, 0, {}), "Saved in the Editor: only fresh builds can be hosted")


class KunosImportServerTest(KunosImportTest.__base__):
    """POST /api/kunos/import: the page imports a layout and gets the new track's name."""

    def setUp(self):
        import threading
        from http.server import ThreadingHTTPServer
        import server
        KunosImportTest.setUp(self)
        for patch in (mock.patch.object(server.settings, "ac_path", return_value=self.ac),
                      mock.patch.object(mytracks, "ROOT", self.ac)):
            patch.start()
            self.addCleanup(patch.stop)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_address[1]}/api/kunos/import"

    def tearDown(self):
        KunosImportTest.tearDown(self)

    def post(self, body):
        import urllib.error
        import urllib.request
        request = urllib.request.Request(self.url, json.dumps(body).encode(), {"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_import_answers_the_new_name(self):
        self.assertEqual(self.post({"track": "ks_fake", "layout": "club"}),
                         (200, {"name": "ks_fake_club", "title": "Fake Club (Map2Lap)"}))

    def test_unknown_layout_is_409(self):
        self.assertEqual(self.post({"track": "ks_fake", "layout": "gp"}), (409, {"error": "This Kunos layout is not installed."}))

    def test_no_request_is_400(self):
        self.assertEqual(self.post(["x"])[0], 400)


if __name__ == "__main__":
    unittest.main()
