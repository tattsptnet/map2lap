"""Garage preview, physics and installed copy must describe the same car."""
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30
from app import garage, garagephysics as physics, garageparts
from track import kn5


class GarageTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        self.data = garage.read_data(self.root)
        self.choice = dict(model="bmw_m3_e30", skin="red", front="club", rear="gt", final="short")

    def test_suspension_separates_stock_values_from_setup_availability(self):
        path = self.root/"data"
        original = (path/"suspensions.ini").read_text()
        (path/"suspensions.ini").write_text(original.replace("[REAR]",
            "STATIC_CAMBER=-1.65\nTOE_OUT=-0.00015\nROD_LENGTH=0.15\n[REAR]")+
            "STATIC_CAMBER=-2\nSPRING_RATE=nan\n[ARB]\nFRONT=12000\nREAR=0\n")
        adjustable = "MIN=-2\nMAX=0\nSTEP=1\n"
        (path/"setup.ini").write_text("//// alignment\n[CAMBER_LF]\n"+adjustable+"[CAMBER_RF]\n"+adjustable+
            "[TOE_OUT_LF]\n"+adjustable+"[CAMBER_LR]\nMIN=2\nMAX=2\nSTEP=1\n[ARB_REAR]\n"+adjustable)
        data = garage.read_data(self.root)
        values = garage.appearance(self.ac, self.root.name, "red")["suspension"]
        front, rear = values["front"], values["rear"]
        self.assertEqual(front["type"], "STRUT")
        self.assertEqual(front["values"]["STATIC_CAMBER"], -1.65)
        self.assertEqual(front["values"]["TOE_OUT"], -.00015)
        self.assertEqual(front["values"]["ROD_LENGTH"], .15)
        self.assertEqual(front["setup"], {"STATIC_CAMBER":"both", "TOE_OUT":"left"})
        self.assertEqual(rear["setup"], {"ARB":"both"})
        self.assertEqual(rear["values"]["ARB"], 0)
        self.assertNotIn("SPRING_RATE", rear["values"])
        self.assertEqual(garage.read_data(self.root), data)
        (path/"setup.ini").write_text("broken")
        self.assertEqual(garage.appearance(self.ac, self.root.name, "red")["suspension"]["front"]["setup"], {})
        (path/"suspensions.ini").unlink()
        self.assertNotIn("suspension", garage.appearance(self.ac, self.root.name, "red"))

    def test_central_heave_controls_are_separate_from_wheel_settings(self):
        path = self.root/"data"
        with (path/"suspensions.ini").open("a") as f:
            f.write("[HEAVE_FRONT]\nROD_LENGTH=0\nSPRING_RATE=80000\n")
        (path/"setup.ini").write_text("[ROD_LENGTH_HF]\nMIN=-200\nMAX=200\nSTEP=10\n")
        values = garage.appearance(self.ac, self.root.name, "red")["suspension"]
        self.assertEqual(values["front"]["values"]["HEAVE_SPRING_RATE"], 80000)
        self.assertEqual(values["front"]["setup"], {"HEAVE_ROD_LENGTH":"both"})
        self.assertNotIn("HEAVE_ROD_LENGTH", values["rear"]["values"])

    def test_stock_is_identity_and_changes_are_relative_to_stock(self):
        stock, info = physics.tune(self.data, "stock", "stock", "stock")
        self.assertEqual(self.data, stock)
        self.assertEqual(info["mass"], 1275)
        self.assertEqual(info["frontPercent"], 50)
        self.assertEqual(info["downforce"], 0)
        self.assertAlmostEqual(info["speeds"][0], 7250 * math.tau * .30445 * .06 / (3.72 * 3.15))
        for front, rear in (("club", "stock"), ("stock", "gt")):
            tuned, result = physics.tune(self.data, front, rear, "short")
            self.assertGreater(result["mass"], 1275)
            self.assertEqual(result["frontPercent"] > 50, front == "club")
            self.assertGreater(result["downforce"], 0)
            self.assertGreater(result["drag"], 0)
            self.assertLess(result["speeds"][1], info["speeds"][1])
            self.assertIn(b"[WING_1]", tuned["aero.ini"])
            self.assertNotEqual(tuned["car.ini"], stock["car.ini"])
            self.assertNotEqual(tuned["suspensions.ini"], stock["suspensions.ini"])
            self.assertEqual(self.data, stock)

    def test_csp_speed_estimate_and_theoretical_limit_remain_distinct(self):
        for ratio, first, last in (("stock", 70.373, 261.787), ("short", 59.430, 221.080), ("long", 75.657, 281.443)):
            _, info = physics.tune(self.data, "stock", "stock", ratio)
            self.assertAlmostEqual(info["acSpeeds"][0], first, delta=.01)
            self.assertAlmostEqual(info["acSpeeds"][-1], last, delta=.01)
            self.assertLess(info["acSpeeds"][0], info["speeds"][0])

    def test_race_gt_reference_matches_the_area_weighted_coefficients_read_by_csp(self):
        _, info = physics.tune(self.data, "race", "gt", "long")
        # ac.getCarPhysics(0).wings[3:5] on the rolling E30. CSP factors area into each reading.
        q = .5 * 1.2 * (150 / 3.6)**2
        self.assertAlmostEqual(info["downforce"], q * (.158340 + .328328))
        self.assertAlmostEqual(info["drag"], q * (.034104 + .072072))
        self.assertEqual(info["mass"], 1284)

    def test_ac_wing_fields_and_displayed_forces_match_the_written_lookup_tables(self):
        for front in physics.FRONT:
            for rear in physics.REAR:
                tuned, result = physics.tune(self.data, front, rear, "stock")
                ini = physics.ini(tuned, "aero")
                for axis, key in (("CL", "downforce"), ("CD", "drag")):
                    force = 0
                    for i in range(1, len(ini.sections()) - 1):
                        wing = ini[f"WING_{i}"]
                        for end in ("FRONT", "REAR", "LEFT", "RIGHT"):
                            self.assertIn(f"ZONE_{end}_{axis}", wing)
                        self.assertIn("YAW_CL_GAIN", wing)
                        curve = dict(line.split("|") for line in tuned[wing[f"LUT_AOA_{axis}"]].decode().splitlines())
                        area = float(wing["CHORD"]) * float(wing["SPAN"])
                        force += .5 * 1.2 * (result["reference"] / 3.6)**2 * area * float(curve["0"]) * float(wing[axis+"_GAIN"])
                    self.assertAlmostEqual(result[key], force)

    def test_showroom_lists_only_installed_changes_and_groups_donors(self):
        copy = garage.install(self.ac, self.choice)["id"]
        path = self.root.parent / copy / "map2lap_garage.json"
        receipt = json.loads(path.read_bytes())
        axle = {"F":{"source":"coupe"}, "R":{"source":"coupe"}}
        receipt["recipe"].update(engine={"source":"turbo"}, transmission={"source":"manual"},
                                 springs=axle, bars=axle, rims={"LF":"one","RF":"two"},
                                 treads={"LF":"sport"}, compound={"model":"sport","index":1},
                                 brakes={"source":"gt"}, paint=[{"ids":[42]}])
        path.write_text(json.dumps(receipt))
        desc = garage.appearance(self.ac, copy, "")
        self.assertEqual(desc["changes"], {"Engine":["turbo"],"Transmission":["manual"],
                         "Suspension":["coupe"],"Tyres":["sport"],"Rims":["one","two"],
                         "Brakes":["gt"],"Aero":[],"Paint":[]})
        self.assertNotIn("changes", garage.appearance(self.ac, self.root.name, "red"))

    def test_export_is_new_and_matches_preview(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        out = garage.install(self.ac, self.choice)
        copy = self.root.parent / out["id"]
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})
        self.assertEqual([p.name for p in (copy / "skins").iterdir()], ["red"])
        self.assertTrue((copy / "sfx" / (copy.name + ".bank")).exists())
        self.assertIn("cars/" + copy.name + "/", (copy / "sfx/GUIDs.txt").read_text())
        self.assertEqual(garage.read_data(copy), physics.tune(self.data, "club", "gt", "short")[0])
        for path in copy.glob("*.kn5"):
            model = kn5.read(path, bind_pose=True)
            self.assertEqual(model["end"], model["size"])
            meshes = [m.name for m in kn5.walk_meshes(model["root"])]
            self.assertTrue(any("club" in m for m in meshes))
            self.assertTrue(any("gt" in m for m in meshes))
        self.assertEqual(out["name"], json.loads((copy/"ui/ui_car.json").read_text(encoding="utf-8"))["name"])
        self.assertEqual(out, garage.install(self.ac, self.choice))

    def test_visual_kit_keeps_stock_data_specs_and_gear_ratio(self):
        request = self.choice | {"exportMode":"visual"}
        out = garage.install(self.ac, request)
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), self.data)
        self.assertIn("Visuals only", out["name"])
        self.assertEqual(json.loads((copy/"ui/ui_car.json").read_text())["specs"],
                         json.loads((self.root/"ui/ui_car.json").read_text())["specs"])
        full = garage.install(self.ac, self.choice | {"exportMode":"physics"})
        self.assertEqual(full, garage.install(self.ac, self.choice))
        self.assertNotEqual(full["id"], out["id"])
        self.assertEqual(garage.install(self.ac, request | {"final":"long"}), out)
        for path in copy.glob("*.kn5"):
            self.assertEqual(path.read_bytes(), (self.root.parent/full["id"]/path.name).read_bytes())

    def test_save_updates_only_this_id_and_save_as_always_creates_a_copy(self):
        first = garage.install(self.ac, self.choice)
        name = first["id"]
        url = f"/api/garage/{name}/draft"
        draft = garage.serve(self.ac, url)[0]
        changed = self.choice | dict(front="race")
        request = changed | dict(replace=name, revision=draft["revision"])
        updated = garage.install(self.ac, request)
        self.assertEqual(updated["id"], name)
        self.assertEqual(updated["draft"], garage.serve(self.ac, url)[0])
        self.assertEqual(first["source"], self.root.name)
        self.assertEqual(first["revision"], draft["revision"])
        self.assertEqual(updated["revision"], updated["draft"]["revision"])
        self.assertNotEqual(updated["draft"]["revision"], draft["revision"])
        self.assertEqual(updated["name"], first["name"])
        self.assertEqual(updated["name"], "BMW M3 E30 · Custom 01")
        folder = self.root.parent/name
        self.assertEqual(garage.serve(self.ac, url)[0]["front"], "race")
        self.assertEqual(garage.read_data(folder), physics.tune(self.data, "race", "gt", "short")[0])
        self.assertTrue((folder/"sfx"/(name+".bank")).exists())
        with self.assertRaises(garage.InstallConflict):
            garage.install(self.ac, request)
        again = garage.install(self.ac, self.choice)
        self.assertNotEqual(again["id"], name)
        self.assertEqual(garage.install(self.ac, self.choice), again)
        copy = garage.install(self.ac, self.choice | dict(saveAs=True))
        self.assertNotIn(copy["id"], (name,again["id"]))
        self.assertEqual(again["name"], "BMW M3 E30 · Custom 02")
        self.assertEqual(copy["name"], "BMW M3 E30 · Custom 03")
        self.assertEqual(garage.serve(self.ac, url)[0]["front"], "race")
        self.assertEqual(garage.read_data(self.root), self.data)

    def test_old_builds_get_short_display_names_without_mutating_the_car(self):
        first = garage.install(self.ac, self.choice)
        folder = self.root.parent/first["id"]
        path = folder/"map2lap_garage.json"
        receipt = json.loads(path.read_text())
        receipt.pop("number", None)
        path.write_text(json.dumps(receipt))
        card = folder/"ui/ui_car.json"
        old = "BMW M3 E30 · Club / GT / 3.73 / Gloss #123456 / Springs / red"
        card.write_text(json.dumps({"name": old}))
        before = path.read_bytes()
        titles = garage.build_titles(self.root.parent)
        self.assertEqual(titles[first["id"]], "BMW M3 E30 · Custom 01")
        self.assertEqual(json.loads(card.read_text())["name"], old)
        second = garage.install(self.ac, self.choice | dict(saveAs=True))
        self.assertEqual(second["name"], "BMW M3 E30 · Custom 02")
        self.assertEqual(path.read_bytes(), before)

    def test_save_rejects_foreign_or_changed_target_and_rolls_back_a_failed_publish(self):
        name = garage.install(self.ac, self.choice)["id"]
        folder = self.root.parent/name
        draft = garage.serve(self.ac, f"/api/garage/{name}/draft")[0]
        request = self.choice | dict(front="race", replace=name, revision=draft["revision"])
        for target in (self.root.name, "../"+name, "m2l_e30_0000000000"):
            with self.assertRaises(garage.InstallConflict):
                garage.install(self.ac, request | dict(replace=target))
        rename = Path.rename
        def locked(stage, target):
            if target == folder and stage.name == name and stage.parent.name.startswith(".m2l-garage-"):
                raise PermissionError("locked")
            return rename(stage, target)
        with patch.object(Path, "rename", locked), self.assertRaises(PermissionError):
            garage.install(self.ac, request)
        self.assertEqual(garage.serve(self.ac, f"/api/garage/{name}/draft")[0], draft)
        extra = folder/"custom.ini"
        extra.write_text("external")
        with self.assertRaises(garage.InstallConflict):
            garage.install(self.ac, request)
        self.assertEqual(extra.read_text(), "external")

    def test_delete_owns_only_the_selected_export(self):
        before = garage._contents(self.root, self.choice["skin"])
        first = garage.install(self.ac, self.choice)
        other = garage.install(self.ac, {**self.choice, "front": "race"})
        self.assertEqual(garage.delete(self.ac, first["id"]), {"deleted": True})
        self.assertFalse((self.root.parent/first["id"]).exists())
        self.assertTrue((self.root.parent/other["id"]/"map2lap_garage.json").is_file())
        self.assertEqual(before, garage._contents(self.root, self.choice["skin"]))
        self.assertEqual(garage.install(self.ac, self.choice), first)

    def test_delete_refuses_originals_foreign_folders_and_edited_copies(self):
        fake = self.root.parent/"m2l_paint_123456789a"
        fake.mkdir()
        (fake/"map2lap_garage.json").write_text("{}")
        for model in (self.root.name, fake.name, "../"+self.root.name, "", ".", "m2l_e30_0000000000"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                garage.delete(self.ac, model)
        self.assertTrue(self.root.is_dir())
        self.assertTrue(fake.is_dir())
        out = garage.install(self.ac, self.choice)
        copy = self.root.parent/out["id"]
        extra = copy/"skins"/"handmade"
        extra.mkdir()
        with self.assertRaises(garage.InstallConflict):
            garage.delete(self.ac, out["id"])
        extra.rmdir()
        manual = copy/"bmw_m3_e30.kn5"
        manual.write_bytes(b"edited")
        with self.assertRaises(garage.InstallConflict):
            garage.delete(self.ac, out["id"])
        self.assertEqual(manual.read_bytes(), b"edited")

    def test_delete_never_follows_a_redirected_export(self):
        alias = self.root.parent/"m2l_e30_123456789a"
        out = garage.install(self.ac, self.choice)
        copy = self.root.parent/out["id"]
        try:
            alias.symlink_to(copy, target_is_directory=True)
        except OSError:
            self.skipTest("directory symlinks unavailable")
        with self.assertRaises(ValueError):
            garage.delete(self.ac, alias.name)
        self.assertTrue((copy/"map2lap_garage.json").is_file())

    def test_existing_copy_with_missing_geometry_cannot_be_reported_as_ready(self):
        out = garage.install(self.ac, self.choice)
        copy = self.root.parent / out["id"]
        main = copy / "bmw_m3_e30.kn5"
        main.write_bytes(b"edited outside the garage")
        with self.assertRaises(ValueError):
            garage.install(self.ac, self.choice)
        self.assertEqual(main.read_bytes(), b"edited outside the garage")

    def test_reopening_a_copy_keeps_the_kit_meshes_and_graphite_finish(self):
        import numpy as np
        out = garage.install(self.ac, self.choice)
        main = self.root.parent / out["id"] / "bmw_m3_e30.kn5"
        meshes = {m.name: m for m in kn5.walk_meshes(kn5.read(main)["root"])}
        manifest = garage.appearance(self.ac, out["id"], "red")
        for key in ("club", "gt"):
            for expected in garageparts.part_meshes(key, 0):
                actual = meshes[expected.name]
                np.testing.assert_allclose(actual.vertices["pos"], expected.vertices["pos"], atol=1e-6)
                np.testing.assert_array_equal(actual.indices, expected.indices)
            graphite = next(m for m in manifest["materials"] if m["name"] == f"M2L_{key}_Graphite")
            self.assertAlmostEqual(graphite["kit"]["metalness"], .18)
            self.assertAlmostEqual(graphite["kit"]["roughness"], .34)

    def test_packed_car_preserves_original_data_and_cleans_failed_staging(self):
        import acd
        import shutil
        acd.write_file(self.data, self.root / "data.acd")
        shutil.rmtree(self.root / "data")
        original = (self.root / "data.acd").read_bytes()
        (self.root / "sfx/bmw_m3_e30.bank").unlink()
        with self.assertRaises(OSError):
            garage.install(self.ac, self.choice)
        self.assertEqual(list(self.root.parent.iterdir()), [self.root])
        (self.root / "sfx/bmw_m3_e30.bank").write_bytes(b"sound")
        out = garage.install(self.ac, self.choice)
        self.assertEqual((self.root / "data.acd").read_bytes(), original)
        self.assertEqual(acd.read_file(self.root.parent / out["id"] / "data.acd"),
                         physics.tune(self.data, "club", "gt", "short")[0])

    def test_invalid_or_incompatible_selections_create_nothing(self):
        for edit in (dict(model="other"), dict(front="gt"), dict(rear="../test"), dict(skin=".."), dict(final=3.99),
                     dict(exportMode="unknown"), dict(exportMode="visual", rear="../test")):
            with self.assertRaises(ValueError):
                garage.install(self.ac, self.choice | edit)
        self.assertEqual(list(self.root.parent.iterdir()), [self.root])

    def test_opaque_placeholder_takes_its_shade_from_the_material(self):
        mat = kn5.Material("Frame", "ksPerPixelReflection", 0, 0, 0,
                           [("ksAmbient", .025), ("ksDiffuse", .025)], [("txDiffuse", 0, "NULL.dds")])
        textures = {"null.dds": ("main", "v1")}
        self.assertEqual(garage._finish(self.root, "", textures, mat)["stockTint"], "#0d0d0d")
        mat.props = [("ksAmbient", .01), ("ksDiffuse", .005), ("ksSpecular", 0.)]
        self.assertTrue(garage._finish(self.root, "", textures, mat)["mattePlaceholder"])
        self.assertEqual(garage._finish(self.root, "", textures, mat)["stockTint"], "#040404")
        self.assertNotIn("stockTint", garage._finish(self.root, "red", {"null.dds": ("skin", "v2")}, mat))
        mat.blend = 1
        self.assertNotIn("stockTint", garage._finish(self.root, "", textures, mat))

    def test_opaque_detail_mask_is_not_a_cutout_but_alpha_test_shaders_still_are(self):
        mat = kn5.Material("Leather", "ksPerPixelMultiMap_NMDetail", 0, 1, 0,
                           [("ksAlphaRef", 0.), ("useDetail", 1.)],
                           [("txDiffuse", 0, "int.dds"), ("txDetail", 3, "grain.dds")])
        textures = {name: ("main", "v1") for name in ("int.dds", "grain.dds")}
        for mat.shader in ("ksPerPixelMultiMap", "ksPerPixelMultiMap_NMDetail"):
            self.assertEqual(garage._finish(self.root, "", textures, mat)["cutoff"], 0)
        mat.shader = "ksPerPixelMultiMap_AT_NMDetail"
        self.assertEqual(garage._finish(self.root, "", textures, mat)["cutoff"], .5)
        mat.shader = "ksPerPixelMultiMap"
        mat.props[0] = ("ksAlphaRef", .3)
        self.assertEqual(garage._finish(self.root, "", textures, mat)["cutoff"], .3)

    def test_car_paint_retains_both_the_livery_mask_and_per_skin_detail(self):
        main = self.root / "bmw_m3_e30.kn5"
        model = kn5.read(main)
        paint = model["materials"][0]
        paint.name = "Carpaint"
        paint.maps = [("txDiffuse", 0, "body.dds"), ("txDetail", 3, "metal_detail.dds")]
        paint.props = [(name, value, (0, 0), (0, 0, 0), (0, 0, 0, 0))
                       for name, value in (("useDetail", 1), ("detailUVMultiplier", 20))]
        kn5.write(main, [("body.dds", b"mask")], [paint], model["root"])
        (self.root / "skins/red/metal_detail.dds").write_bytes(b"paint")
        desc = garage.appearance(self.ac, self.root.name, "red")["materials"][0]
        self.assertEqual(garage.serve(self.ac, desc["map"])[0], b"mask")
        self.assertEqual(garage.serve(self.ac, desc["detail"])[0], b"paint")
        self.assertEqual(desc["repeat"], 20)

    def test_showroom_uses_high_detail_and_each_part_is_loadable(self):
        manifest = garage.appearance(self.ac, self.root.name, "blue")
        raw, _ = garage.serve(self.ac, manifest["geometry"])
        size = struct.unpack_from("<I", raw)[0]
        self.assertAlmostEqual(abs(struct.unpack_from("<f", raw, size + 4)[0]), 1)
        for key in ("club", "race", "sport", "gt"):
            part = garageparts.part_meshes(key, 0)
            self.assertTrue(part)
            self.assertTrue(all(0 < len(mesh.vertices) <= 65535 for mesh in part))


if __name__ == "__main__":
    unittest.main()
