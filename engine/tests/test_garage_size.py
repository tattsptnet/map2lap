"""One wheel size per axle, including a fitted rim and every tyre compound."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, rim_car
from app import garage, garagephysics
from track import kn5


class GarageSizeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        rim_car(self.root)
        rim_car(self.root.parent / "donor", True)
        front = "WIDTH=0.210\nRADIUS=0.28\nRIM_RADIUS=0.2032\nDY0=1.2\n"
        (self.root / "data/tyres.ini").write_text(
            "[FRONT]\n"+front+"[FRONT_1]\n"+front+"[REAR]\nWIDTH=0.260\nRADIUS=0.30\nRIM_RADIUS=0.2286\n")
        geometry = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        self.paint = dict(geometry=geometry, layers=[], sizes={"F":dict(rim=1, width=20, diameter=0, offset=-5)})
        self.request = dict(model=self.root.name, front="stock", rear="stock", final="stock", skin="red", paint=self.paint)

    def test_sizes_come_from_physics_and_both_beads(self):
        raw, _ = garage.serve(self.ac, self.paint["geometry"])
        length, = struct.unpack_from("<I", raw)
        wheels = {d["wheel"]["corner"]: d["wheel"] for d in json.loads(raw[4:4+length])}
        self.assertEqual(wheels["LF"]["size"]["rim"], 15)
        self.assertEqual(wheels["LF"]["size"]["track"], 1416)
        self.assertEqual(wheels["RR"]["size"]["width"], 260)
        self.assertAlmostEqual(wheels["RF"]["size"]["lip"], .2, places=5)

    def test_size_alone_or_with_a_donor_resizes_both_sides_and_blur(self):
        for designs in ({}, {"LF":"donor"}):
            if designs:
                self.paint["rims"] = designs
            copy = self.root.parent / garage.install(self.ac, self.request)["id"]
            tyres = garagephysics.ini(garage.read_data(copy), "tyres")
            for section in ("FRONT", "FRONT_1"):
                self.assertAlmostEqual(float(tyres[section]["RIM_RADIUS"]), .2159)
                self.assertEqual(float(tyres[section]["WIDTH"]), .23)
                self.assertEqual(tyres[section]["RADIUS"], "0.28")
                self.assertEqual(tyres[section]["DY0"], "1.2")
            self.assertEqual(tyres["REAR"]["WIDTH"], "0.260")
            for path in copy.glob("*.kn5"):
                source = kn5.read(self.root / path.name)
                for wheel, stock in zip(kn5.read(path)["root"].children, source["root"].children, strict=True):
                    tyre, disc, sharp, blur = kn5.walk_meshes(wheel)
                    np.testing.assert_array_equal(disc.vertices, stock.children[1].vertices)
                    if wheel.name.endswith("F"):
                        self.assertAlmostEqual(np.ptp(tyre.vertices["pos"][:,0]), .23)
                        self.assertAlmostEqual(tyre.vertices["pos"][:,0].mean(), .005 if wheel.name.endswith("LF") else -.005)
                        self.assertAlmostEqual(tyre.vertices["pos"][:,1].max(), .28)
                        for rim in (sharp, blur):
                            self.assertAlmostEqual(rim.vertices["pos"][:,1].max(), .2127)
                            self.assertAlmostEqual(np.ptp(rim.vertices["pos"][:,0]), .18*.23/.21)
                    else:
                        np.testing.assert_array_equal(tyre.vertices, stock.children[0].vertices)

    def test_offset_keeps_the_hub_and_cap_at_the_brake_on_both_sides(self):
        rim_car(self.root, cap=True)
        rim_car(self.root.parent / "donor", True, cap=True)
        self.paint["geometry"] = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        self.paint["rims"] = {"RF": "donor"}
        self.paint["caps"] = {c: dict(symbol="none", color="#804020", diameter=60) for c in ("LF", "RF")}
        def meshes(offset, width):
            self.paint["sizes"]["F"] = dict(rim=0, width=width, diameter=0, offset=offset)
            copy = self.root.parent / garage.install(self.ac, self.request)["id"]
            model = kn5.read(copy / "bmw_m3_e30.kn5")
            return [list(kn5.walk_meshes(w)) for w in model["root"].children[:2]]
        stock = meshes(0, 0)
        for offset in (-60, 60):
            for side, before, after in zip((1, -1), stock, meshes(offset, 20), strict=True):
                tyre, disc, sharp, blur, cap = after
                np.testing.assert_array_equal(disc.vertices, before[1].vertices)
                np.testing.assert_allclose(cap.vertices["pos"], before[4].vertices["pos"], atol=1e-6)
                self.assertAlmostEqual(tyre.vertices["pos"][:, 0].mean(), -side*offset/1000)
                for rim, original in zip((sharp, blur), before[2:4], strict=True):
                    v = rim.vertices["pos"]
                    centre = np.linalg.norm(v[:, 1:], axis=1) < .1
                    self.assertTrue(centre.any())
                    np.testing.assert_allclose(v[centre], original.vertices["pos"][centre], atol=1e-6)
                    self.assertAlmostEqual(np.ptp(v[~centre, 0]), .18*.23/.21)

    def test_offset_and_width_exports_distinguish_fixed_hubs_from_old_copies(self):
        for width, offset in ((0, 30), (20, 0), (0, 0)):
            self.paint["sizes"]["F"].update(width=width, offset=offset)
            installed = garage.install(self.ac, self.request)
            receipt = self.root.parent / installed["id"] / "map2lap_garage.json"
            recipe = json.loads(receipt.read_text(encoding="utf-8"))["recipe"]
            self.assertEqual(recipe.get("fixedHub", False), bool(width or offset))
            self.assertEqual(garage.install(self.ac, self.request), installed)

    def test_offset_changes_track_once_and_preserves_anchors_and_graphics(self):
        path = self.root/"data/suspensions.ini"
        path.write_text("[BASIC]\nWHEELBASE=2.565\nCG_LOCATION=0.5\n"
                        "[FRONT]\nTYPE=STRUT\nTRACK=1.416 ; stock\nHUB_MASS=40\nRIM_OFFSET=0.029\n"
                        "STRUT_CAR=0.2,0.3,0\nSTRUT_TYRE=0.1,-0.1,0\nWBCAR_STEER=0.45,0.1,0\n"
                        "[REAR]\nTYPE=AXLE\nTRACK=1.430\nWBTYRE_BOTTOM=0.15,0,0\n"
                        "[GRAPHICS_OFFSETS]\nWHEEL_LF=-0.02\nSUSP_LF=0.001\nWHEEL_RF=0.02\nSUSP_RF=0\n")
        stock = garage.read_data(self.root)
        self.paint["sizes"] = {a:dict(width=0, diameter=0, rim=0, offset=o) for a,o in (("F",10),("R",-15))}
        files = garage.read_data(self.root.parent / garage.install(self.ac, self.request)["id"])
        susp = garagephysics.ini(files,"suspensions")
        self.assertAlmostEqual(susp.getfloat("FRONT","TRACK"),1.396)
        self.assertAlmostEqual(susp.getfloat("REAR","TRACK"),1.460)
        self.assertEqual(susp.getfloat("FRONT","HUB_MASS"),40)
        self.assertEqual(susp.getfloat("FRONT","RIM_OFFSET"),.029)
        for key,x in (("STRUT_CAR",.19),("STRUT_TYRE",.09),("WBCAR_STEER",.44)):
            self.assertAlmostEqual(garagephysics._xyz(susp["FRONT"][key])[0], x)
        self.assertEqual(susp["REAR"]["WBTYRE_BOTTOM"],"0.15,0,0")
        for key,value in (("WHEEL_LF",-.01),("WHEEL_RF",.01),("SUSP_LF",.011),("SUSP_RF",-.01),
                          ("WHEEL_LR",-.015),("SUSP_RR",.015)):
            self.assertAlmostEqual(susp.getfloat("GRAPHICS_OFFSETS",key),value)
        self.assertEqual(stock["tyres.ini"],files["tyres.ini"])
        self.assertEqual(stock["car.ini"],files["car.ini"])
        self.assertEqual(garage.read_data(self.root),stock)

    def test_missing_track_disables_offset_and_rejects_an_old_edit(self):
        path = self.root/"data/suspensions.ini"
        path.write_text("[FRONT]\nTYPE=DWB\n[REAR]\nTYPE=AXLE\nTRACK=1.43\n")
        raw, _ = garage.serve(self.ac, self.paint["geometry"])
        length, = struct.unpack_from("<I", raw)
        wheels = {d["wheel"]["corner"]: d["wheel"] for d in json.loads(raw[4:4+length])}
        self.assertNotIn("track", wheels["LF"]["size"])
        self.assertEqual(wheels["RR"]["size"]["track"], 1430)
        with self.assertRaises(ValueError):
            garage.install(self.ac, self.request)

    def test_size_respects_ac_grip_mass_and_thermal_coefficients(self):
        path = self.root/"data/tyres.ini"
        path.write_text(path.read_text().replace("DY0=1.2", "DX_REF=1.21\nDY_REF=1.24\nRATE=290000\nANGULAR_INERTIA=1.07")
                        + "[THERMAL_FRONT]\nFRICTION_K=0.07\n")
        self.paint["sizes"]["F"]["offset"] = 0
        self.paint["rims"] = {"LF":"donor"}
        stock = garage.read_data(self.root)
        files = garage.read_data(self.root.parent / garage.install(self.ac, self.request)["id"])
        self.assertEqual(files["suspensions.ini"],stock["suspensions.ini"])
        self.assertEqual(files["car.ini"],stock["car.ini"])
        for section in ("FRONT","FRONT_1","THERMAL_FRONT"):
            before = garagephysics.ini(stock,"tyres")[section]
            after = garagephysics.ini(files,"tyres")[section]
            for key in before.keys() - {"width","rim_radius"}:
                self.assertEqual(before[key],after[key])

    def test_rolling_radius_changes_gearing_preview_and_export(self):
        before = garage.preview(self.ac, self.request)
        self.paint["sizes"] = {"R":dict(rim=0, width=0, diameter=30, offset=0)}
        self.assertAlmostEqual(garage.preview(self.ac, self.request)["speeds"][0], before["speeds"][0]*1.05)
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        self.assertEqual(float(garagephysics.ini(garage.read_data(copy), "tyres")["REAR"]["RADIUS"]), .315)

    def test_445_mm_per_axle_in_both_export_modes(self):
        for mode in ("physics", "visual"):
            self.request["exportMode"] = mode
            self.paint["sizes"] = {a:dict(width=445-w, diameter=0, rim=0, offset=0)
                                   for a,w in (("F",210), ("R",260))}
            copy = self.root.parent / garage.install(self.ac, self.request)["id"]
            tyres = garagephysics.ini(garage.read_data(copy), "tyres")
            for section, original in (("FRONT",.210), ("FRONT_1",.210), ("REAR",.260)):
                self.assertAlmostEqual(tyres.getfloat(section,"WIDTH"), .445 if mode=="physics" else original)
            for wheel in kn5.read(copy/"bmw_m3_e30.kn5")["root"].children[:2]:
                tyre, _, rim, _ = kn5.walk_meshes(wheel)
                self.assertAlmostEqual(np.ptp(tyre.vertices["pos"][:,0]), .445)
                self.assertAlmostEqual(np.ptp(rim.vertices["pos"][:,0]), .18*.445/.21)
            for axle in ("F", "R"):
                self.paint["sizes"][axle]["width"] += 1
                with self.assertRaisesRegex(ValueError, "445"):
                    garage.install(self.ac, self.request)
                self.paint["sizes"][axle]["width"] -= 1

    def test_wide_original_stops_at_445_even_within_the_previous_100_mm_range(self):
        path = self.root/"data/tyres.ini"
        path.write_text(path.read_text().replace("WIDTH=0.260","WIDTH=0.432"))
        self.paint["sizes"] = {"R":dict(width=13, diameter=0, rim=0, offset=0)}
        garage.install(self.ac, self.request)
        self.paint["sizes"]["R"]["width"] = 14
        with self.assertRaisesRegex(ValueError, "445"):
            garage.install(self.ac, self.request)

    def test_wider_alternative_compound_also_stops_at_445(self):
        path = self.root/"data/tyres.ini"
        path.write_text(path.read_text().replace("WIDTH=0.210","NAME=Street\nWIDTH=0.210")
                        .replace("WIDTH=0.210","WIDTH=0.230",1)
                        + "[REAR_1]\nWIDTH=0.260\nRADIUS=0.30\nRIM_RADIUS=0.2286\n")
        self.paint.update(compound=1, sizes={"F":dict(width=235, diameter=0, rim=0, offset=0)})
        tyres = garagephysics.ini(garage._selection(self.ac, self.request)[2], "tyres")
        for section in ("FRONT", "FRONT_1"):
            self.assertAlmostEqual(tyres.getfloat(section,"WIDTH"), .445)

    def test_invalid_or_asymmetric_size_is_rejected(self):
        for key, rim in (("LF",1), ("R",8), ("R",True), ("R",1.3)):
            self.paint["sizes"] = {key:dict(rim=rim, width=0, diameter=0, offset=0)}
            with self.assertRaises(ValueError):
                garage.install(self.ac, self.request)


if __name__ == "__main__":
    unittest.main()
