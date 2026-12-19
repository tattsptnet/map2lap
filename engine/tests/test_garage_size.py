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

    def test_rolling_radius_changes_gearing_preview_and_export(self):
        before = garage.preview(self.ac, self.request)
        self.paint["sizes"] = {"R":dict(rim=0, width=0, diameter=30, offset=0)}
        self.assertAlmostEqual(garage.preview(self.ac, self.request)["speeds"][0], before["speeds"][0]*1.05)
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        self.assertEqual(float(garagephysics.ini(garage.read_data(copy), "tyres")["REAR"]["RADIUS"]), .315)

    def test_invalid_or_asymmetric_size_is_rejected(self):
        for key, rim in (("LF",1), ("R",8), ("R",True), ("R",1.3)):
            self.paint["sizes"] = {key:dict(rim=rim, width=0, diameter=0, offset=0)}
            with self.assertRaises(ValueError):
                garage.install(self.ac, self.request)


if __name__ == "__main__":
    unittest.main()
