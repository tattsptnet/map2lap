"""The Editor tab's view of a kn5: kn5.scan finds what kn5.read finds, trackview hands out the visible meshes' bytes. The
server hands out only the page's own files."""
import json
import os
import struct
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.abspath(os.path.join(ENGINE, "..", "src")))

import server  # noqa: E402
from app import mytracks, settings, trackview  # noqa: E402
from track import kn5  # noqa: E402

IDENTITY = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0)
START = (1.0, 0, 0, 0, 0, 1.0, 0, 0, 0, 0, 1.0, 0, 5.0, 6.0, 7.0, 1.0)


def mesh(name, n, material=0, renderable=1):
    v = np.zeros(n, kn5.VERTEX)
    v["pos"][:, 0] = np.arange(n)
    return kn5.Node(2, name, 1, vertices=v, indices=np.arange(n, dtype="<u2"), material=material, lod_out=100.0,
                    bs_center=(1.0, 2.0, 3.0), bs_radius=4.0, renderable=renderable)


class TrackViewTest(unittest.TestCase):
    def test_the_installed_view_names_what_a_material_glows_with(self):
        from app import raceview
        def glowing(value):
            return SimpleNamespace(name="m", shader="ksPerPixel", maps=[], alpha_tested=False, blend=0,
                                   props=[("ksEmissive", 0., (0., 0.), value, (0., 0., 0., 0.))])
        self.assertEqual([.08, 2.4, 3.8], raceview.material(glowing((.08, 2.4, 3.8)))["emissive"])
        self.assertNotIn("emissive", raceview.material(glowing((0., 0., 0.))))

    def test_a_song_sky_is_shown_only_with_all_its_files(self):
        from app import raceview
        folder = Path(self.ac, "song_sky")
        folder.mkdir()
        self.assertIsNone(raceview.sky(folder))
        for file in raceview.SKY_IMAGES:
            (folder / file).write_bytes(b"")
        (folder / "map2lap_planets.json").write_text('{"planets": [{"kind": "ice"}]}')
        (folder / "map2lap_orbit.json").write_text('{"design": "ice", "music": {"steady": true}}')
        sky = raceview.sky(folder)
        self.assertEqual("map2lap_planet_ice.png", raceview.SKY_IMAGES[sky["images"]["ice"]])
        self.assertEqual(([{"kind": "ice"}], True, 1.), (sky["planets"], sky["polar"], sky["energy"]))

    def test_song_rotors_follow_their_mounts_in_the_preview(self):
        # A published song track has a Map2Lap track's name and settings, without the song's marker.
        for name, file, settings in (("map2lap_music_fans", mytracks.MUSIC_FILE, "{}"),
                                     ("m2l_fans", mytracks.FILE, '{"song": true}')):
            with self.subTest(name):
                self._check_song_rotors(name, file, settings)

    def _check_song_rotors(self, name, file, settings):
        from app import raceview
        folder = Path(self.ac, "content/tracks", name)
        (folder/"data").mkdir(parents=True)
        (folder/file).write_text(settings)
        # A local rotor hub two metres along X, in a mount facing along world Z.
        mount = (0., 0., 1., 0., 0., 1., 0., 0., -1., 0., 0., 0., 10., 6., 500., 1.)
        hub = (*IDENTITY[:12], 2., 0., 0., 1.)
        blade = mesh("blade", 3)
        blade.vertices["normal"][:, 0] = 1.
        rotor = kn5.Node(1, "rotor", 1, matrix=hub, children=[blade])
        fan = kn5.Node(1, "fan", 1, matrix=mount, children=[rotor])
        root = kn5.Node(1, "root", 1, matrix=IDENTITY, children=[mesh("deck", 3), fan])
        kn5.write(folder/(name+".kn5"), [], kn5.scan(self.path)["materials"], root)
        data, _ = raceview.asset(self.ac, name, None, None, None)
        np.testing.assert_allclose(data["meshes"][1]["center"], [7, 8, 503])
        raw, _ = raceview.asset(self.ac, name, "mesh", "1", data["revision"])
        batch, _ = raceview.asset(self.ac, name, "meshes", "0,1", data["revision"])
        self.assertTrue(batch.endswith(raw))
        vertices = np.frombuffer(raw, kn5.VERTEX, 3)
        np.testing.assert_allclose(vertices["pos"][1], [10, 6, 503])
        np.testing.assert_allclose(vertices["normal"][1], [0, 0, 1])

    def test_installed_song_is_viewable_without_edit_files_or_a_recording(self):
        from app import raceview, musicsource
        name = "map2lap_music_test"
        folder = Path(self.path).parent.rename(Path(self.path).parent.with_name(name))
        (folder / "t.kn5").rename(folder / (name+".kn5"))
        (folder / mytracks.FILE).unlink()
        with self.assertRaises(trackview.NotOurs):
            raceview.asset(self.ac, name, None, None, None)
        marker = folder / mytracks.MUSIC_FILE
        marker.write_text(json.dumps(dict(song_id="missing", kind="route", built=1)))
        (folder / "data/map2lap_route.txt").write_text("0 0\n0 600\n")
        with self.assertRaises(trackview.NotOurs):
            trackview.index(self.ac, name)
        data, _ = raceview.asset(self.ac, name, None, None, None)
        self.assertEqual(len(data["meshes"]), 2)
        self.assertIsNone(data.get("song"))
        mesh, _ = raceview.asset(self.ac, name, "mesh", "0", data["revision"])
        self.assertTrue(mesh)
        notes = dict(duration=20, window_dt=10, energy=[0., 1.],
                     sections=[dict(start_t=0, mean_energy=0.), dict(start_t=10, mean_energy=1.)])
        analysis = dict(notes, energy=[1., 0.], notes=notes)
        with mock.patch.object(musicsource, "analysis", return_value=("Test", analysis)):
            for kind, at in (("route", 240.), ("highway", 360.), ("circuit", 360.)):
                marker.write_text(json.dumps(dict(song_id="test", kind=kind, built=1)))
                data, _ = raceview.asset(self.ac, name, None, None, None)
                self.assertEqual(data["song"]["sections"][1]["metre"], at)
                self.assertEqual(data["song"]["sections"][1]["time"], 10.)
                self.assertEqual(data["song"]["points"][0][2], 0. if kind == "route" else 1.)
                self.assertEqual(data["song"]["points"][-1][:2], [600., 20.])

    def test_parallel_editor_requests_share_one_metadata_read_until_replaced(self):
        info = Path(self.path).parent / mytracks.FILE
        info.write_text('{"official":0}', encoding="utf-8")
        real_load, reads = json.load, []

        def count(file, *args, **kwargs):
            if Path(file.name) == info:
                reads.append(file.name)
            return real_load(file, *args, **kwargs)

        start = threading.Barrier(6)

        def request(_):
            start.wait(timeout=5)
            return trackview.kn5_path(self.ac, self.name)

        with mock.patch.object(json, "load", side_effect=count):
            with ThreadPoolExecutor(max_workers=6) as pool:
                self.assertEqual(list(pool.map(request, range(6))), [self.path] * 6)
            index = trackview.index(self.ac, self.name)
            trackview.mesh_bytes(self.ac, self.name, 0, index["revision"])
            self.assertEqual(len(reads), 1)

            old = info.stat()
            replacement = info.with_suffix(".tmp")
            replacement.write_text('{"official":1}', encoding="utf-8")
            os.utime(replacement, ns=(old.st_atime_ns, old.st_mtime_ns))
            replacement.replace(info)
            with self.assertRaises(trackview.NotOurs):
                trackview.kn5_path(self.ac, self.name)
            self.assertEqual(len(reads), 2)

            info.write_text('{"official":false}', encoding="utf-8")
            self.assertEqual(trackview.kn5_path(self.ac, self.name), self.path)
            self.assertEqual(len(reads), 3)

    def test_plain_source_mesh_names_are_checked_once_for_thousands_of_part_requests(self):
        from app import tracknative
        visits = []

        class Name(str):
            def startswith(self, prefix, *args):
                visits.append(str(self))
                return super().startswith(prefix, *args)

        with mock.patch.object(trackview, "_scan", return_value={"meshes": [{"name": Name("nocol_props")}, {"name": Name("1ROAD_ground_0_0")}]}):
            for _ in range(10):
                self.assertEqual({"paints": [], "tiles": []}, tracknative.inherited(self.ac, self.name, self.path))
        self.assertEqual(2, len(visits), "Each mesh's provenance flag is independent of which part was requested")

    def test_provenance_presence_and_validation_remain_live_after_a_plain_source_was_cached(self):
        from pathlib import Path
        from app import trackdetail, tracknative, trackpaint
        self.assertEqual([], tracknative.inherited(self.ac, self.name, self.path)["paints"])
        record = {"schema": 1, "paints": [], "tiles": [], "kn5_sha256": trackdetail._kn5_digest(self.path),
                  "kn5_size": os.stat(self.path).st_size}
        file = Path(self.path).parent / tracknative.SOURCE_FILE
        file.write_text(json.dumps({**record, "digest": trackpaint._digest(record)}), encoding="utf-8")
        self.assertEqual(record["kn5_sha256"], tracknative.inherited(self.ac, self.name, self.path)["kn5_sha256"])
        file.write_text(json.dumps({**record, "digest": "corrupt"}), encoding="utf-8")
        with self.assertRaises(tracknative.Stale) as stale:
            tracknative.inherited(self.ac, self.name, self.path)
        self.assertIn("provenance has changed", stale.exception.detail)
        file.unlink()
        self.assertEqual([], tracknative.inherited(self.ac, self.name, self.path)["paints"])

    def test_a_rebuilt_source_cannot_reuse_the_cached_absence_of_regional_meshes(self):
        from app import tracknative
        self.assertEqual([], tracknative.inherited(self.ac, self.name, self.path)["paints"])
        kn5.write(self.path, [], [], kn5.Node(1, "map2lap", 1, matrix=IDENTITY,
                  children=[mesh(tracknative.PREFIX + "0", 3)]))
        with self.assertRaises(tracknative.Stale) as stale:
            tracknative.inherited(self.ac, self.name, self.path)
        self.assertIn("provenance is missing", stale.exception.detail)

    def test_stale_model_mesh_revision_is_rejected_before_an_index_can_be_reused_or_removed(self):
        from app import trackedits
        vertices = np.zeros(3, kn5.VERTEX)
        faces = np.array([[0, 1, 2]], dtype="<u2")
        for meshes in ([], [{"model": {"instance": "new"}, "data": (vertices, faces)}]):
            with self.subTest(meshes=len(meshes)), mock.patch.object(trackedits, "context", return_value=("unused", {"meshes": meshes, "draft": 2}, {})):
                with self.assertRaises(trackview.ModelsChanged):
                    trackview.mesh_bytes("unused", "test", 0, "source", draft=1)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac, self.name = tmp.name, "t"
        root = os.path.join(self.ac, "content", "tracks", self.name)
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(root, mytracks.FILE), "w", encoding="utf-8") as f:
            json.dump({}, f)
        materials = [kn5.Material("trees", "ksPerPixelAT", 0, 1, 0, [("ksAmbient", 0.4, (0, 0), (0, 0, 0), (0, 0, 0, 0)),
                                                                     ("ksDiffuse", 0.3, (0, 0), (0, 0, 0), (0, 0, 0, 0)),
                                                                     ("ksAlphaRef", 0.5, (0, 0), (0, 0, 0), (0, 0, 0, 0))],
                                  [("txDiffuse", 0, "a.png")])]
        tree = kn5.Node(1, "map2lap", 1, matrix=IDENTITY)
        tree.children = [mesh("1ROAD_x", 3), mesh("1WALL_col", 4, renderable=0), mesh("nocol_y", 5),
                         kn5.Node(1, "AC_START_0", 1, matrix=START)]
        self.path = os.path.join(root, self.name + ".kn5")
        kn5.write(self.path, [("a.png", b"PNGDATA"), ("b.dds", b"DDS")], materials, tree)

    def test_facade_normal_is_linear_in_editor_and_spectator_indices(self):
        from app import raceview
        material = kn5.Material("stu_house", "ksPerPixelNM", 0, 0, 0, [],
                                [("txDiffuse", 0, "colour.dds"), ("txNormal", 1, "relief.dds")])
        root = kn5.Node(1, "map2lap", 1, matrix=IDENTITY)
        root.children = [mesh("nocol_bld", 3)]
        kn5.write(self.path, [("colour.dds", b"diffuse"), ("relief.dds", b"normal")], [material], root)
        path, scan, revision = trackview.scan_file(Path(self.path))
        for index in (trackview.index(self.ac, self.name), raceview.index(path, scan, revision)):
            self.assertEqual(index["materials"][0]["normal_texture"], "relief.dds")
            self.assertTrue(index["textures"][1]["linear"])
            self.assertFalse(index["textures"][0].get("linear", False))
        self.assertEqual(trackview.scanned_texture_bytes(path, scan, 1, revision), b"normal")

    def test_marked_multimap_reads_its_shared_albedo_and_tint(self):
        maps = [("txDiffuse", 0, "paint.dds"), ("txNormal", 1, "brick_n.dds"),
                ("txMaps", 2, "matte.dds"), ("txDetail", 3, "brick.dds")]
        paint = (.5, .25, .75)
        bare = kn5.Material("stu", "ksPerPixelMultiMap", 0, 0, 0, [], maps)
        self.assertEqual(trackview._material(bare)["texture"], "paint.dds")
        bare.props.append(("m2lFacadeTint", 0., (0., 0.), paint, (0., 0., 0., 0.)))
        result = trackview._material(bare)
        self.assertEqual(result["texture"], "brick.dds")
        self.assertEqual(result["normal_texture"], "brick_n.dds")
        self.assertEqual(result["facade_tint"], list(paint))

    def test_scan_finds_what_read_finds(self):
        read, scan = kn5.read(self.path), kn5.scan(self.path)
        self.assertEqual([t[0] for t in read["textures"]], [t[0] for t in scan["textures"]])
        self.assertEqual(read["materials"], scan["materials"])
        whole = [n for n, _d in kn5.walk(read["root"]) if n.cls == 2]
        self.assertEqual([n.name for n in whole], [m["name"] for m in scan["meshes"]])
        with open(self.path, "rb") as f:
            for n, m in zip(whole, scan["meshes"]):
                f.seek(m["offset"])
                self.assertEqual(n.vertices.tobytes(), f.read(m["vertices"] * kn5.VERTEX.itemsize))
                self.assertEqual(len(n.indices), struct.unpack("<i", f.read(4))[0])
                self.assertEqual(n.indices.tobytes(), f.read(m["indices"] * 2))

    def test_dual_layer_index_keeps_both_colour_images_and_the_linear_keep_mask(self):
        material = kn5.Material("ground_0_0", "ksPerPixel_dual_layer", 0, 0, 0,
                                [("uvMult", 128., (0, 0), (0, 0, 0), (0, 0, 0, 0))],
                                [("txDiffuse", 0, "detail.dds"), ("txLayer1", 1, "base.dds"),
                                 ("txLayer1_Mask", 2, "keep.dds")])
        kn5.write(self.path, [("detail.dds", b"detail"), ("base.dds", b"base"), ("keep.dds", b"mask")],
                  [material], kn5.Node(1, "map2lap", 1, matrix=IDENTITY, children=[mesh("1ROAD_ground_0_0", 3)]))
        got = trackview.index(self.ac, self.name)
        self.assertEqual("detail.dds", got["materials"][0]["texture"])
        self.assertEqual({"base": "base.dds", "mask": "keep.dds", "scale": 128.}, got["materials"][0]["dual_layer"])
        self.assertEqual([False, False, True], [bool(t.get("linear")) for t in got["textures"]])
        self.assertEqual(["detail.dds", "base.dds", "keep.dds"], [t["name"] for t in got["textures"]])

    def test_world_colour_index_exposes_the_actual_photo_and_its_world_scale(self):
        from track import groundmaterial
        material = kn5.Material("asphalt", "ksMultilayer", 0, 0, 0,
                                [("multR", .5, (0, 0), (0, 0, 0), (0, 0, 0, 0))],
                                [("txDiffuse", 0, groundmaterial.WHITE), ("txMask", 1, groundmaterial.MASK),
                                 ("txDetailR", 2, "photo.dds")])
        got = trackview._material(material)
        self.assertEqual("photo.dds", got["texture"])
        self.assertEqual([.5, .5], got["world_scale"])

    def test_generated_classic_ground_shows_its_tile_image_with_its_own_light(self):
        from track import groundmaterial
        tile = kn5.Material("ground_0_0", "ksPerPixel", 0, 0, 0, [("ksSpecular", .02, (0, 0), (0, 0, 0), (0, 0, 0, 0))],
                            [("txDiffuse", 0, "ground_0_0.dds")])
        got = trackview._material(groundmaterial.ground(tile))
        self.assertEqual("ground_0_0.dds", got["texture"])
        self.assertEqual(.02, got["specular"])
        self.assertNotIn("pbr", got)
        self.assertNotIn("splat", got)

    def test_painted_classic_ground_shows_its_photos_and_its_tile_image_at_its_scale(self):
        from track import groundmaterial
        tile = kn5.Material("ground_0_0", "ksMultilayer_objsp", 0, 0, 0,
                            [("m2lMaskExtent", 1., (1.125, 1.125), (0, 0, 0), (0, 0, 0, 0)),
                             ("m2lBaseScale", groundmaterial.UV_SCALE, (0, 0), (0, 0, 0), (0, 0, 0, 0))], [])
        material = groundmaterial.classic(tile, groundmaterial.WHITE, "mask.dds",
                                          {"R": ("grass.dds", None, (144., 72.), False),
                                           "A": ("ground_0_0.png", None, (groundmaterial.UV_SCALE * 1.125,) * 2, False)})
        got = trackview._material(material)
        self.assertEqual("ground_0_0.png", got["texture"])
        splat = got["splat"]
        self.assertEqual({"name": "ground_0_0.png"}, splat["base"])
        self.assertEqual({"name": "mask.dds", "linear": True}, splat["mask"])
        self.assertEqual([{"name": "grass.dds", "scale": [128., 64.], "channel": 0, "variation": False}], splat["images"])
        self.assertEqual([1.125, 1.125], splat["mask_extent"])
        self.assertEqual([groundmaterial.UV_SCALE] * 2, splat["base_scale"])
        self.assertNotIn("pbr", splat)

    def test_index_leaves_out_invisible_meshes_and_finds_the_start(self):
        got = trackview.index(self.ac, self.name)
        self.assertEqual(["1ROAD_x", "nocol_y"], [m["name"] for m in got["meshes"]])
        self.assertEqual([0, 2], [m["i"] for m in got["meshes"]])     # (the file's numbers: what mesh_bytes asks for)
        self.assertEqual((5.0, 6.0, 7.0), got["start"]["pos"])
        self.assertEqual((0.0, 0.0, 1.0), got["start"]["forward"])
        self.assertEqual({"name": "trees", "shader": "ksPerPixelAT", "texture": "a.png", "alpha_ref": 0.5, "blend": False}, {
            k: v for k, v in got["materials"][0].items() if k not in ("bright", "ambient", "diffuse", "specular", "specular_exp")})
        self.assertAlmostEqual(0.7, got["materials"][0]["bright"], places=5)
        json.dumps(got)     # (goes to the page)

    def test_the_route_and_its_anchor(self):
        root = os.path.join(self.ac, "content", "tracks", self.name)
        self.assertEqual((None, []), trackview._route(root))
        with open(os.path.join(root, "data", "map2lap_route.txt"), "w", encoding="utf-8") as f:
            f.write("anchor 42.5 9.25\n1.5 -2.5\n3.0 4.0\n")
        self.assertEqual(([42.5, 9.25], [[1.5, -2.5], [3.0, 4.0]]), trackview._route(root))
        got = trackview.index(self.ac, self.name)
        self.assertEqual([42.5, 9.25], got["anchor"])

    def test_a_mesh_and_a_texture_come_as_in_the_file(self):
        revision = trackview.index(self.ac, self.name)["revision"]
        b = trackview.mesh_bytes(self.ac, self.name, 2, revision)
        self.assertEqual(5 * kn5.VERTEX.itemsize + 4 + 5 * 2, len(b))
        self.assertEqual([0.0, 1.0, 2.0, 3.0, 4.0], np.frombuffer(b, kn5.VERTEX, 5)["pos"][:, 0].tolist())
        self.assertEqual(("b.dds", b"DDS"), trackview.texture_bytes(self.ac, self.name, 1, revision))

    def test_a_bc7_tile_image_comes_as_in_the_file_only_a_bc7_mask_is_unpacked(self):
        from PIL import Image
        from track import textures
        tile = textures.dds_mipmaps(Image.new("RGB", (8, 8), (200, 200, 200)), bc7=True)
        weights = np.zeros((8, 8, 4), np.uint8)
        weights[..., 3] = 255
        mask = textures.bc7_weights(textures.dds_weights(Image.fromarray(weights)))
        material = kn5.Material("ground_0_0", "ksMultilayer_objsp", 0, 0, 0, [],
                                [("txDiffuse", 0, "white.dds"), ("txMask", 1, "mask.dds"), ("txDetailA", 2, "tile.dds")])
        kn5.write(self.path, [("tile.dds", tile), ("mask.dds", mask)], [material],
                  kn5.Node(1, "map2lap", 1, matrix=IDENTITY, children=[mesh("1ROAD_ground_0_0", 3)]))
        revision = trackview.index(self.ac, self.name)["revision"]
        self.assertEqual(("tile.dds", tile), trackview.texture_bytes(self.ac, self.name, 0, revision))
        self.assertEqual(textures.browser_weights(mask), trackview.texture_bytes(self.ac, self.name, 1, revision)[1])

    def test_numbers_from_an_older_file_are_refused(self):
        revision = trackview.index(self.ac, self.name)["revision"]
        with open(self.path, "ab") as f:        # (a build replaced it: mesh 2 could be anything now)
            f.write(b"more")
        with self.assertRaises(trackview.Unreadable):
            trackview.mesh_bytes(self.ac, self.name, 2, revision)
        with self.assertRaises(trackview.Unreadable):
            trackview.texture_bytes(self.ac, self.name, 1, revision)

    def test_a_file_changing_while_it_is_read_is_refused(self):
        revision = trackview.index(self.ac, self.name)["revision"]
        real, seen = os.fstat, []

        def changed(fd):
            seen.append(fd)
            st = real(fd)
            return mock.Mock(st_mtime_ns=st.st_mtime_ns + 1, st_size=st.st_size)
        with mock.patch("app.trackview.os.fstat", changed), self.assertRaises(trackview.Unreadable):
            trackview.mesh_bytes(self.ac, self.name, 2, revision)
        self.assertTrue(seen)

    def test_a_file_cut_off_by_a_build_is_unreadable_not_a_crash(self):
        size = os.path.getsize(self.path)
        for keep in (3, 40, size // 2, size - 1):
            with open(self.path, "r+b") as f:
                f.truncate(keep)
            with self.assertRaises(trackview.Unreadable, msg=keep):
                trackview.index(self.ac, self.name)

    def test_only_map2lap_tracks(self):
        os.remove(os.path.join(self.ac, "content", "tracks", self.name, mytracks.FILE))
        with self.assertRaises(trackview.NotOurs):
            trackview.index(self.ac, self.name)


class EditorRequestsTest(TrackViewTest):
    """What the page gets over HTTP: an unreadable or changed file is an answer, not a dropped connection."""

    def setUp(self):
        super().setUp()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_address[1]}/api/editor/{self.name}"
        patch = mock.patch.object(server.settings, "ac_path", return_value=self.ac)
        patch.start()
        self.addCleanup(patch.stop)

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url + path) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def test_view_only_layout_combines_its_installed_models_and_checks_revisions(self):
        root = Path(self.ac, "content/tracks/ks_brands_hatch")
        (root/"indy/data").mkdir(parents=True)
        (root/"indy/data/surfaces.ini").touch()
        (root/"ui/indy").mkdir(parents=True)
        (root/"ui/indy/ui_track.json").write_text('{"name":"Indy"}')
        (root/"models_indy.ini").write_text("[MODEL_0]\nFILE=a.kn5\n[MODEL_1]\nFILE=b.kn5\nPOSITION=10,0,0\n")
        (root/"a.kn5").write_bytes(Path(self.path).read_bytes())
        mat = kn5.Material("finish", "ksPerPixel", 0, 0, 0, [], [("txDiffuse", 0, "finish.png")])
        kn5.write(root/"b.kn5", [("finish.png", b"second")], [mat],
                  kn5.Node(1, "root", 1, matrix=IDENTITY, children=[mesh("finish", 3)]))
        self.url = self.url.split("/api/")[0]+"/api/kunos/view/ks_brands_hatch~"
        self.assertEqual(self.get("gp/index")[0], 404)
        code, raw = self.get("indy/index")
        self.assertEqual(code, 200)
        data = json.loads(raw)
        self.assertEqual([m["name"] for m in data["meshes"]], ["1ROAD_x", "nocol_y", "finish"])
        self.assertEqual(data["meshes"][-1]["material"], 1)
        self.assertEqual(data["start"]["pos"], [5., 6., 7.])
        rev = data["revision"]
        i, j = (m["i"] for m in data["meshes"][1:])
        parts = [self.get(f"indy/mesh/{n}?r={rev}")[1] for n in (i, j)]
        self.assertEqual(self.get(f"indy/meshes/{i},{j}?r={rev}"), (200, b"".join(parts)))
        self.assertEqual(np.frombuffer(parts[1], kn5.VERTEX, 3)["pos"][0,0], 10.)
        self.assertEqual(self.get(f"indy/texture/2?r={rev}"), (200, b"second"))
        with (root/"b.kn5").open("ab") as f:
            f.write(b"changed")
        self.assertEqual(self.get(f"indy/mesh/{i}?r={rev}")[0], 409)

    def test_an_apply_running_tells_its_progress_and_none_once_done(self):
        from app import trackedits
        told, release = threading.Event(), threading.Event()

        def paint(_ac, _name, _body, progress):
            progress("masks", 120, 300)
            told.set()
            release.wait(5)
            return {"paint": "a" * 64}
        with mock.patch.object(trackedits, "paint", side_effect=paint):
            request = urllib.request.Request(self.url + "/paint", data=b"{}", headers={"Content-Type": "application/json"})
            answer = {}
            thread = threading.Thread(target=lambda: answer.update(json.loads(urllib.request.urlopen(request).read())))
            thread.start()
            self.assertTrue(told.wait(5))
            self.assertEqual((200, {"phase": "masks", "done": 120, "total": 300}), (lambda r: (r[0], json.loads(r[1])))(self.get("/paint-progress")))
            release.set()
            thread.join(5)
        self.assertEqual("a" * 64, answer["paint"])
        self.assertEqual({}, json.loads(self.get("/paint-progress")[1]))

    def test_race_view_reads_the_published_track_without_opening_it_for_editing(self):
        with open(os.path.join(os.path.dirname(self.path), mytracks.FILE), "w") as f:
            json.dump({"official": {"id": "test", "version": 1}}, f)
        self.assertEqual(404, self.get("/index")[0])
        self.url = self.url.replace("/api/editor/", "/api/multiplayer/track/")
        code, body = self.get("/index")
        self.assertEqual(200, code)
        data = json.loads(body)
        self.assertEqual(["1ROAD_x", "nocol_y"], [m["name"] for m in data["meshes"]])
        self.assertEqual([5, 6, 7], data["start"]["pos"])
        revision = data["revision"]
        self.assertEqual(b"PNGDATA", self.get(f"/texture/0?r={revision}")[1])
        self.assertEqual(200, self.get(f"/mesh/0?r={revision}")[0])
        self.assertEqual(409, self.get("/mesh/0?r=old")[0])

    def test_published_parking_uses_the_installed_bank_and_both_placement_formats(self):
        from app import modeldata
        from track import groundmaterial
        folder = Path(self.path).parent / "extension"
        bank = folder / "map2lap_cars/models.kn5"
        bank.parent.mkdir(parents=True)
        image = groundmaterial.WHITE
        material = kn5.Material("paint", "ksPerPixel", 0, 0, 0, [], [("txDiffuse", 0, image)])
        root = kn5.Node(1, "parked_models", 1, matrix=IDENTITY, children=[mesh("nocol_m2lcar_2_0", 3)])
        kn5.write(bank, groundmaterial.textures(), [material], root)
        (folder / "map2lap_parked_cars.lua").write_text(
            "local placements = [[\n2 0 0 -1 0 1 0 1 0 0 10 20 30\n2 1 0 0 0 1 0 0 0 1 5 6 7 1\n]]\n")
        self.url = self.url.replace("/api/editor/", "/api/multiplayer/track/")
        data = json.loads(self.get("/index")[1])
        a, b = data["models"]
        self.assertEqual(a["asset"], b["asset"])
        self.assertEqual([0, 0, -1, 0, 0, 1, 0, 0, 1, 0, 0, 0, 10, 20, 30, 1], data["model_matrices"][a["id"]])
        self.assertEqual([5, 6, 7, 1], data["model_matrices"][b["id"]][-4:])
        url = data["model_assets"][a["asset"]]["url"].removeprefix(f"/api/multiplayer/track/{self.name}")
        with mock.patch.object(kn5, "scan", wraps=kn5.scan) as scans:
            status, raw = self.get(url)
            self.assertEqual(200, status)
            self.assertEqual(1, len(modeldata.load(raw).primitives))
            self.assertEqual(200, self.get(f"/mesh/0?r={data['revision']}")[0])
            self.assertEqual(200, self.get(url)[0])
            self.assertEqual(1, scans.call_count, "parking requests evicted the scanned track or bank")
        self.assertEqual(409, self.get(url.split("?")[0] + "?r=old")[0])

    def test_published_ground_region_reads_its_colour_channels_even_with_unused_alpha(self):
        from track import groundmaterial
        source = kn5.Material("m2l_ground_region_3_0", "", 0, 0, 0,
                              [("m2lGroundPass", 3., (0, 0), (0, 0, 0), (0, 0, 0, 0))], [])
        def index(layers):
            material = groundmaterial.classic(source, "white.png", "mask.dds", layers)
            root = kn5.Node(1, "map2lap", 1, matrix=IDENTITY, children=[mesh("nocol_ground_m2l_region_3_0", 3)])
            kn5.write(self.path, [], [material], root)
            return json.loads(self.get("/index")[1])["materials"][0]["splat"]
        self.url = self.url.replace("/api/editor/", "/api/multiplayer/track/")
        layers = {"R": ("road.dds", None, (8., 4.), False)}
        splat = index(layers)
        self.assertEqual("road.dds", splat["images"][0]["name"])
        self.assertEqual([8., 4.], splat["images"][0]["scale"])
        self.assertEqual("mask.dds", splat["mask"]["name"])
        layers["A"] = ("gravel.dds", None, (5., 7.), True)
        splat = index(layers)
        self.assertEqual("gravel.dds", splat["base"]["name"])
        self.assertEqual([5., 7.], splat["base_scale"])
        self.assertTrue(splat["base_variation"])

    def test_race_mesh_batch_uses_installed_parts_in_order(self):
        (Path(self.path).parent / mytracks.FILE).write_text('{"official":{"id":"test","version":1}}')
        self.url = self.url.replace("/api/editor/", "/api/multiplayer/track/")
        index = json.loads(self.get("/index")[1])
        revision = index["revision"]
        parts = [self.get(f"/mesh/{i}?r={revision}")[1] for i in (2, 0)]
        self.assertEqual((200, b"".join(parts)), self.get(f"/meshes/2,0?r={revision}"))
        self.assertEqual(trackview.BATCH_PARTS, index["mesh_batch"])
        self.assertEqual(409, self.get("/meshes/2,0?r=old")[0])
        self.assertEqual(404, self.get(f"/meshes/2,99?r={revision}")[0])
        self.assertEqual(400, self.get(f"/meshes/2,2?r={revision}")[0])
        with mock.patch.object(trackview, "BATCH_BYTES", sum(map(len, parts)) - 1):
            self.assertEqual(400, self.get(f"/meshes/2,0?r={revision}")[0])

    def test_mesh_batch_matches_individual_responses_in_requested_order(self):
        index = json.loads(self.get("/index")[1])
        revision = index["revision"]
        expected = b"".join(self.get(f"/mesh/{i}?r={revision}")[1] for i in [2, 0])
        self.assertEqual((200, expected), self.get(f"/meshes/2,0?r={revision}"))
        self.assertGreaterEqual(index["mesh_batch"], 2)
        self.assertEqual(409, self.get("/meshes/2,0?r=old")[0])
        self.assertEqual(404, self.get(f"/meshes/2,99?r={revision}")[0])
        self.assertEqual(400, self.get(f"/meshes/0,0?r={revision}")[0])

    def test_a_mesh_with_its_revision(self):
        code, body = self.get("/index")
        self.assertEqual(200, code)
        code, body = self.get(f"/mesh/2?r={json.loads(body)['revision']}")
        self.assertEqual((200, 5 * kn5.VERTEX.itemsize + 4 + 5 * 2), (code, len(body)))

    def test_a_changed_file_and_a_cut_off_one_answer_409(self):
        revision = json.loads(self.get("/index")[1])["revision"]
        with open(self.path, "r+b") as f:
            f.truncate(40)
        self.assertEqual(409, self.get("/index")[0])
        self.assertEqual(409, self.get(f"/mesh/2?r={revision}")[0])
        self.assertIn("error", json.loads(self.get("/index")[1]))

    def test_a_mesh_number_not_there_answers_404(self):
        revision = json.loads(self.get("/index")[1])["revision"]
        self.assertEqual(404, self.get(f"/mesh/99?r={revision}")[0])

    def test_a_mesh_without_a_revision_is_no_request(self):
        self.assertEqual(404, self.get("/mesh/2")[0])


class BuildFilesTest(unittest.TestCase):
    def test_kept_by_default_for_the_editor(self):
        self.assertFalse(settings.DEFAULTS["clean"])

    def test_a_track_has_them_with_its_tiles(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(server, "ROOT", root):
            self.assertFalse(server.has_build_files("t"))
            os.makedirs(os.path.join(root, "out", "tracks", "t", "tiles"))
            self.assertTrue(server.has_build_files("t"))


class WebFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.web = os.path.join(tmp.name, "web")
        os.makedirs(os.path.join(self.web, "sub"))
        for rel in (("index.html",), ("sub", "a.js")):
            open(os.path.join(self.web, *rel), "w").close()
        open(os.path.join(tmp.name, "secret.txt"), "w").close()

    def test_the_page_and_its_parts(self):
        self.assertEqual(os.path.join(self.web, "index.html"), server.web_file("/", self.web))
        self.assertEqual(os.path.join(self.web, "sub", "a.js"), server.web_file("/sub/a.js?x=1", self.web))

    def test_nothing_else(self):
        for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/sub/../../secret.txt", "/none.js", "/sub"):
            self.assertIsNone(server.web_file(path, self.web), path)


class TrackListRequestTest(unittest.TestCase):
    """The track list and the selected track's Editor state over HTTP."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = tmp.name
        for patch in (mock.patch.object(server.settings, "ac_path", return_value=self.ac),
                      mock.patch.object(mytracks, "ROOT", self.ac),
                      mock.patch.object(server.personalbest, "fastest_by_track", return_value={}),
                      mock.patch.object(server, "play_car", return_value=(None, None))):
            patch.start()
            self.addCleanup(patch.stop)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.url = f"http://127.0.0.1:{srv.server_address[1]}/api/tracks"

    def install(self, name, *meshes):
        root = os.path.join(self.ac, "content", "tracks", name)
        os.makedirs(os.path.join(root, "data"))
        with open(os.path.join(root, mytracks.FILE), "w", encoding="utf-8") as f:
            json.dump({"title": name, "track_version": "0.6.5", "points": [[49.29, 19.95], [49.3, 19.96]], "width": 100}, f)
        path = os.path.join(root, name + ".kn5")
        kn5.write(path, [], [], kn5.Node(1, "map2lap", 1, matrix=IDENTITY, children=[mesh(m, 3) for m in ("1ROAD_x", *meshes)]))
        return path

    def listed(self):
        """Check that the list only reads build metadata, then read each track's Editor state twice."""
        import contextlib
        import io
        said = io.StringIO()
        with mock.patch.object(server, "editor_state", wraps=server.editor_state) as check:
            with urllib.request.urlopen(self.url, timeout=10) as r:
                tracks = json.load(r)["tracks"]
            check.assert_not_called()
        self.assertEqual({"fresh", "old"}, {t["name"] for t in tracks})
        for track in tracks:
            self.assertNotIn("draft", track)
            self.assertNotIn("repair", track)
        with contextlib.redirect_stdout(said):
            answers = []
            for _ in range(2):
                states = {}
                for track in tracks:
                    name = track["name"]
                    with urllib.request.urlopen(f"{self.url}/{name}/editor-state", timeout=10) as r:
                        state = json.load(r)
                    states[name] = (state["draft"], state["repair"])
                answers.append(states)
        self.assertEqual(answers[0], answers[1])
        return answers[0], said.getvalue()

    def stale(self):
        """A fresh track and an old one with a valid paint record of an earlier kn5 (another size and hash)."""
        from pathlib import Path
        from app import tracknative, trackpaint
        self.install("fresh")
        old = self.install("old")
        record = {"schema": 1, "paints": [], "tiles": [], "kn5_sha256": "0" * 64, "kn5_size": os.stat(old).st_size + 1}
        (Path(old).parent / tracknative.SOURCE_FILE).write_text(
            json.dumps({**record, "digest": trackpaint._digest(record)}), encoding="utf-8")

    def test_a_track_whose_paint_record_belongs_to_another_kn5_stays_listed_for_a_rebuild(self):
        self.stale()
        tracks, said = self.listed()
        self.assertEqual({"fresh": (0, False), "old": (0, True)}, tracks, "no unsaved change for the Rebuild to ask about")
        self.assertEqual(1, said.count("old"), said)
        self.assertIn("belongs to another KN5", said)

    def test_a_track_with_painted_ground_but_no_paint_record_stays_listed_for_a_rebuild(self):
        from app import tracknative
        self.install("fresh")
        self.install("old", tracknative.PREFIX + "0_0")
        tracks, said = self.listed()
        self.assertEqual({"fresh": (0, False), "old": (0, True)}, tracks)
        self.assertEqual(1, said.count("old"), said)

    def test_the_editor_says_in_plain_words_that_a_rebuild_repairs_such_a_track(self):
        from app import tracknative
        self.stale()
        with self.assertRaises(urllib.error.HTTPError) as answer:
            urllib.request.urlopen(self.url.replace("/api/tracks", "/api/editor/old/index"), timeout=10)
        self.assertEqual(tracknative.REPAIR, json.loads(answer.exception.read())["error"])


if __name__ == "__main__":
    unittest.main()
