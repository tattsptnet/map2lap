"""Visual tyre bands and the car's own choice of physics compound."""
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode
import struct
import json
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, rim_car
from app import garage, garagephysics, garagesize, garagetread
from track import kn5


class GarageTreadTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        rim_car(self.root)
        text = "[COMPOUND_DEFAULT]\nINDEX=1\n"
        for suffix, name in (("", "Street"), ("_1", "Semislick")):
            for axle in ("FRONT", "REAR"):
                text += f"[{axle}{suffix}]\nNAME={name}\nWIDTH=0.210\nRADIUS=0.28\nRIM_RADIUS=0.2032\nDY0=1.2\n"
        (self.root / "data/tyres.ini").write_text(text)
        self.info = garage.appearance(self.ac, self.root.name, "red")
        self.paint = dict(geometry=self.info["geometry"], layers=[])
        self.request = dict(model=self.root.name, front="stock", rear="stock", final="stock", skin="red", paint=self.paint)

    def install(self):
        return self.root.parent / garage.install(self.ac, self.request)["id"]

    def test_car_compound_zero_changes_only_the_default_in_the_copy(self):
        self.assertEqual(self.info["compound"], 1)
        self.assertEqual([c["name"] for c in self.info["compounds"]], ["Street", "Semislick"])
        self.paint["compound"] = 0
        original = garage.read_data(self.root)["tyres.ini"]
        target = self.install()
        self.assertEqual(garage.read_data(target)["tyres.ini"], original.replace(b"INDEX=1", b"INDEX=0"))
        self.assertEqual(garage.read_data(self.root)["tyres.ini"], original)
        self.assertEqual(garage._main(target).read_bytes(), garage._main(self.root).read_bytes())

    def test_manual_tyre_values_round_trip_on_only_the_fitted_pair_and_bench(self):
        path = self.root / "data/tyres.ini"
        curve = "FZ0=2492\nDX_REF=1.26\nDY_REF=1.23\nLS_EXPX=.9001\nLS_EXPY=.8351"
        path.write_text("[HEADER]\nVERSION=10\n" + path.read_text().replace("DY0=1.2", curve))
        car = self.root / "data/car.ini"
        car.write_text("[HEADER]\nVERSION=1\n" + car.read_text())
        original = path.read_bytes()
        edits = {"F":{"FZ0":3100, "DX_REF":1.52, "LS_EXPY":.8234}, "R":{"DY_REF":1.65, "LS_EXPX":.7345}}
        self.paint["tyreSetup"] = edits
        self.request["exportMode"] = "physics"
        target = self.install()
        tyres = garagephysics.ini(garage.read_data(target), "tyres")
        self.assertEqual(garage._draft(target)["paint"]["tyreSetup"], edits)
        for axle, name in garagesize.AXLES.items():
            for key, value in edits[axle].items():
                self.assertEqual(tyres.getfloat(name+"_1", key), value)
                self.assertNotEqual(tyres.getfloat(name, key), value)
        self.assertEqual(tyres.getfloat("REAR_1","FZ0"), 2492)
        bench = garage.install(self.ac, self.request, bench_model=self.root.name, headless=True)
        fitted = garagephysics.ini(garage.read_data(self.root.parent/bench["id"]), "tyres")
        self.assertEqual(fitted.getfloat("FRONT", "DX_REF"), 1.52)
        self.assertEqual(fitted.getfloat("REAR", "LS_EXPX"), .7345)
        self.assertEqual(path.read_bytes(), original)
        self.request["exportMode"] = "visual"
        visual = self.install()
        self.assertEqual(garage.read_data(visual)["tyres.ini"], original)
        self.assertNotIn("tyreSetup", garage._draft(visual).get("paint", {}))

    def test_manual_values_override_only_selected_donor_fields_after_mass_and_width(self):
        original = self.root / "data/tyres.ini"
        original.write_text("[HEADER]\nVERSION=10\n" + original.read_text())
        donor = self.make_donor()
        (donor/"car.ini").write_text("[BASIC]\nTOTALMASS=1500\n")
        path = donor/"tyres.ini"
        path.write_text(path.read_text().replace("DY0=", "FZ0=3000\nDX_REF=1.4\nLS_EXPX=.9\nLS_EXPY=.8\nDY_REF="))
        self.paint.update(compound={"model":"donor","index":0}, sizes={"F":dict(rim=0,width=15,diameter=0,offset=0)})
        query = urlencode({k:json.dumps(self.paint[k]) for k in ("compound","sizes")})
        base,_ = garage.serve(self.ac, f"/api/garage/{self.root.name}/tyre-values?{query}")
        self.assertNotEqual(base["F"]["FZ0"], 3000)
        self.assertNotEqual(base["F"]["LS_EXPX"], .9)
        self.paint["tyreSetup"] = {"F":{"FZ0":3200,"LS_EXPY":.88},"R":{"DX_REF":1.25}}
        tyres = garagephysics.ini(garage.read_data(self.install()), "tyres")
        for axle, name in garagesize.AXLES.items():
            for key, value in (base[axle] | self.paint["tyreSetup"][axle]).items():
                self.assertEqual(tyres.getfloat(name+"_2", key),value)

    def test_tyre_setup_rejects_unknown_missing_and_invalid_channels(self):
        path = self.root / "data/tyres.ini"
        path.write_text(path.read_text().replace("DY0=1.2", "FZ0=2500\nLS_EXPX=.8"))
        self.paint["compound"] = 0
        for edits in ([], {}, {"L":{"FZ0":2000}}, {"F":{}}, {"F":{"WIDTH":1}}, {"R":{"DX_REF":1}},
                      {"F":{"FZ0":0}}, {"F":{"FZ0":True}}, {"F":{"LS_EXPX":1.2}}, {"F":{"LS_EXPX":float("nan")}}):
            self.paint["tyreSetup"] = edits
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                self.install()

    def test_tread_replaces_the_contact_band_with_a_seam_on_only_one_wheel(self):
        self.make_donor()
        self.paint["treads"] = {"LF": "donor"}
        raw, _ = garage.serve(self.ac, self.info["geometry"])
        length, = struct.unpack_from("<I", raw)
        parts = json.loads(raw[4:4+length])
        self.assertEqual(sum("tread" in p for p in parts), 4)
        target = self.install()
        self.assertEqual(garage.read_data(target)["tyres.ini"], garage.read_data(self.root)["tyres.ini"])
        for path in target.glob("*.kn5"):
            model = kn5.read(path)
            left, right = model["root"].children[:2]
            band = kn5.walk_meshes(left)[0]
            self.assertEqual(len(band.indices), 16*6)
            self.assertEqual(kn5.walk_meshes(right)[0].material, 1)
            material = model["materials"][band.material]
            self.assertEqual(material.shader, "ksTyres")
            self.assertIn("Tread", material.name)
            self.assertTrue({"txDiffuse", "txNormal", "txBlur", "txNormalBlur"} <= {k for k, _, _ in material.maps})
            uv = band.vertices["uv"]
            self.assertAlmostEqual(np.ptp(uv[:, 0]), 1)
            self.assertAlmostEqual(np.ptp(uv[:, 1]), 1)
            self.assertLess(np.ptp(uv[band.indices.reshape(-1,3),1],axis=1).max(), 1)

    def test_preview_reads_the_original_donor_map_and_no_synthetic_tiles(self):
        self.make_donor()
        raw, mime = garage.serve(self.ac, "/api/garage/donor/tread?corner=LF")
        self.assertEqual(mime, "image/png")
        pixels = np.asarray(Image.open(BytesIO(raw)))
        self.assertGreater(pixels[...,0].max(), 70)
        self.assertLess(pixels[...,0].min(), 20)
        self.assertTrue(np.all(pixels[...,0] >= pixels[...,1]))
        with self.assertRaises(ValueError):
            garage.serve(self.ac, "/api/garage/treads/rain")

    def test_tread_combines_with_colour_sidewall_size_and_compound(self):
        self.make_donor()
        self.paint.update(treads={"LF":"donor"}, compound=0,
                          sizes={"F":dict(rim=0, width=20, diameter=10, offset=0)},
                          sidewalls={"LF":dict(style="race", stripe="#FF0000", ink="#FFFFFF", width=10,
                                              text="M2L", repeat=2, symbol="none")})
        raw, _ = garage.serve(self.ac, self.info["geometry"])
        length, = struct.unpack_from("<I", raw)
        part = next(p for p in json.loads(raw[4:4+length]) if "tread" in p and p["wheel"]["corner"] == "LF")
        self.paint["layers"] = [dict(ids=[part["paintStart"]], coat=dict(color="#AA2244", finish="matte",
                                                                      gloss=8, flakes=0, metal=0, clear=0))]
        target = self.install()
        tyres = garagephysics.ini(garage.read_data(target), "tyres")
        self.assertEqual(tyres.getint("COMPOUND_DEFAULT","INDEX"), 0)
        model = kn5.read(garage._main(target))
        meshes = list(kn5.walk_meshes(model["root"].children[0]))
        self.assertTrue(any("M2L_Print" in m.name for m in meshes))
        band = next(m for m in meshes if "Tread" in model["materials"][m.material].name)
        self.assertAlmostEqual(np.ptp(band.vertices["pos"][:,0]), .23)
        mat = model["materials"][band.material]
        images = {key: data for key, _, data in model["textures"]}
        for key, _, name in mat.maps:
            if key in ("txDiffuse", "txBlur"):
                pixels = np.asarray(Image.open(BytesIO(images[name])))
                self.assertGreaterEqual(pixels[...,0].min(), 85)
                self.assertLessEqual(pixels[...,1].max(), 34)

    def test_small_mesh_gaps_in_donor_strip_sample_the_closest_texture(self):
        # UV islands on either side of a gap need valid texels even inside the strip.
        vertices = np.array([(x,y,z,0,0,0,x,z) for x in (0,.49,.51,1) for y,z in ((1,0),(0,1))])
        faces = np.array([[0,1,2],[2,1,3],[4,5,6],[6,5,7]])
        coords, _ = garagetread._mapping(vertices,faces,np.zeros(3),dict(start=0,width=1))
        self.assertTrue(np.isfinite(coords).all())
        self.assertLess(coords[0,127,0],.49)
        self.assertGreater(coords[0,128,0],.51)

    def test_steep_shoulders_on_both_sides_stop_at_the_sidewall_seam(self):
        # The outer rings have the original profile printed around a steep bevel.
        rings = [(-.066,.233), (-.057,.244), (.057,.244), (.067,.234)]
        vertices = np.array([(x,r*y,r*z) for x,r in rings for y,z in [(1,0),(0,1)]] +
                            [(.067,.234,0),(.067,0,.234),(.071,.221,0)])
        faces = np.array([[0,1,2],[1,2,3],[2,3,4],[4,5,3],[4,5,6],[6,7,5],[8,9,10]])
        band = garagetread.band(vertices, faces, np.zeros(3), .247)
        self.assertEqual(band["runs"], [0,18])
        self.assertAlmostEqual(band["width"], .133)

    def make_donor(self):
        root = self.root.parent / "donor"
        rim_car(root, True)
        data = root / "data"
        data.mkdir()
        text = "[HEADER]\nVERSION=10\n"
        for suffix, name in (("", "Street"), ("_1", "Slick Soft")):
            for axle, grip in (("FRONT", 1.65), ("REAR", 1.78)):
                text += (f"[{axle}{suffix}]\nNAME={name}\nWIDTH=0.315\nRADIUS=0.4\nRIM_RADIUS=0.26\n"
                         f"ANGULAR_INERTIA=2.3\nDY0={grip}\nWEAR_CURVE=wear.lut\n"
                         f"[THERMAL_{axle}{suffix}]\nPERFORMANCE_CURVE=temp.lut\n")
        (data / "tyres.ini").write_text(text)
        (data / "wear.lut").write_bytes(b"0|100\n10|95")
        (data / "temp.lut").write_bytes(b"60|0.9\n90|1")
        return data

    def test_foreign_compound_preserves_the_original_car_and_uses_its_own_curves(self):
        donor = self.make_donor()
        (self.root / "data/wear.lut").write_bytes(b"stock")
        raw, _ = garage.serve(self.ac, "/api/garage/tyres/compounds")
        self.assertEqual(raw["donor"]["names"], ["Street", "Slick Soft"])
        self.paint.update(compound={"model":"donor","index":1}, sizes={"F":dict(rim=0,width=15,diameter=0,offset=0)})
        target = self.install()
        files = garage.read_data(target)
        tyres = garagephysics.ini(files,"tyres")
        self.assertEqual(tyres.getint("COMPOUND_DEFAULT","INDEX"), 2)
        self.assertEqual(tyres["FRONT"]["NAME"], "Street")
        self.assertEqual(tyres["FRONT_2"]["NAME"], "Slick Soft")
        self.assertEqual(tyres.getfloat("FRONT_2","DY0"), 1.65)
        self.assertEqual(tyres.getfloat("REAR_2","DY0"), 1.78)
        self.assertAlmostEqual(tyres.getfloat("FRONT_2","WIDTH"), .225)
        self.assertAlmostEqual(tyres.getfloat("REAR_2","WIDTH"), .210)
        self.assertAlmostEqual(tyres.getfloat("REAR_2","RADIUS"), .28)
        self.assertEqual(files["wear.lut"], b"stock")
        for axle in ("FRONT","REAR"):
            self.assertEqual(files[tyres[axle+"_2"]["WEAR_CURVE"]], (donor/"wear.lut").read_bytes())
            self.assertEqual(files[tyres["THERMAL_"+axle+"_2"]["PERFORMANCE_CURVE"]], (donor/"temp.lut").read_bytes())
        self.assertNotIn("FRONT_2", garagephysics.ini(garage.read_data(self.root),"tyres"))
        self.assertNotIn(target.name, garage.serve(self.ac, "/api/garage/tyres/compounds")[0])
        self.assertEqual(self.install(),target)
        (donor/"temp.lut").write_bytes(b"60|0.8\n90|1")
        self.assertNotEqual(self.install(),target)

    def test_donor_load_scales_with_the_exported_mass_without_inventing_grip_or_inertia(self):
        donor = self.make_donor()
        (donor/"car.ini").write_text("[BASIC]\nTOTALMASS=1500\n")
        source = donor/"tyres.ini"
        source.write_text(source.read_text().replace("DY0=1.65", "FZ0=3000\nDY_REF=1.65")
                          .replace("DY0=1.78", "FZ0=3600\nDY_REF=1.78"))
        original = self.root/"data/tyres.ini"
        original.write_text(original.read_text().replace("DY0=1.2", "FZ0=2492\nANGULAR_INERTIA=1.02"))
        self.paint["compound"] = {"model":"donor","index":1}
        for wing, mass in (("stock",1275), ("gt",1280.8)):
            self.request["rear"] = wing
            query = urlencode(dict(rear=wing,compound=json.dumps(self.paint["compound"])))
            preview,_ = garage.serve(self.ac, f"/api/garage/{self.root.name}/tyre-loads?{query}")
            files = garage.read_data(self.install())
            tyres = garagephysics.ini(files,"tyres")
            for axle, load, grip in (("FRONT",3000,1.65), ("REAR",3600,1.78)):
                self.assertEqual(tyres.getfloat(axle,"FZ0"),2492)
                self.assertAlmostEqual(tyres.getfloat(axle+"_2","FZ0"),load*mass/1500)
                self.assertEqual(preview[axle[0]],tyres.getfloat(axle+"_2","FZ0"))
                self.assertEqual(tyres.getfloat(axle+"_2","DY_REF"),grip)
                self.assertEqual(tyres.getfloat(axle+"_2","ANGULAR_INERTIA"),1.02)
        (donor/"car.ini").write_text("[BASIC]\nTOTALMASS=0\n")
        with self.assertRaises(ValueError):
            self.install()
        (donor/"car.ini").unlink()
        with self.assertRaises(ValueError):
            self.install()

    def test_visual_export_keeps_original_physics_with_resized_wheels_and_donor_tread(self):
        donor = self.make_donor()
        self.paint.update(treads={"LF":"donor"}, compound={"model":"donor","index":1},
                          sizes={"F":dict(rim=1, width=20, diameter=10, offset=-5)})
        original = garage.read_data(self.root)
        self.request["exportMode"] = "physics"
        full = self.install()
        self.assertNotEqual(garage.read_data(full)["tyres.ini"], original["tyres.ini"])
        self.request["exportMode"] = "visual"
        (donor/"wear.lut").unlink()
        visual = self.install()
        self.assertNotEqual(full, visual)
        self.assertEqual(garage.read_data(visual), original)
        self.assertEqual(garage._main(visual).read_bytes(), garage._main(full).read_bytes())
        recipe = json.loads((visual/"map2lap_garage.json").read_text())["recipe"]
        self.assertNotIn("compound", recipe)
        self.assertEqual(recipe["sizes"], self.paint["sizes"])
        self.assertEqual(visual, self.install())
        self.paint["sizes"]["F"]["offset"] = 1000
        with self.assertRaises(ValueError):
            self.install()

    def test_width_estimates_load_response_only_for_supported_edited_tyres(self):
        source = self.root/"data/tyres.ini"
        curve = "FZ0=2492\nLS_EXPX=0.9001\nLS_EXPY=0.8351\nDX_REF=1.26\nDY_REF=1.23"
        source.write_text("[HEADER]\nVERSION=10\n" + source.read_text().replace("DY0=1.2", curve)
                          .replace("NAME=Semislick", "NAME=Slick Medium"))
        raw = source.read_bytes()
        original = garagephysics.ini(garage.read_data(self.root), "tyres")
        loads = {}
        for width in (20, -20, 60, 100, 0):
            self.paint["sizes"] = {"F":dict(rim=0, width=width, diameter=0, offset=0)}
            files = garage.read_data(self.install())
            tyres = garagephysics.ini(files,"tyres")
            for section in ("FRONT_1", "REAR", "REAR_1"):
                for key in ("FZ0", "LS_EXPX", "LS_EXPY"):
                    self.assertEqual(tyres[section][key], original[section][key])
            for key in ("DX_REF", "DY_REF"):
                self.assertEqual(tyres["FRONT"][key], original["FRONT"][key])
            loads[width] = [tyres.getfloat("FRONT",k) for k in ("FZ0","LS_EXPX","LS_EXPY")]
            query = urlencode(dict(compound=0,sizes=json.dumps(self.paint["sizes"])))
            preview,_ = garage.serve(self.ac, f"/api/garage/{self.root.name}/tyre-loads?{query}")
            self.assertEqual(preview,{"F":loads[width][0],"R":2492})
            if not width:
                self.assertEqual(files["tyres.ini"], raw)
        for narrow, stock, wide in zip(loads[-20], loads[0], loads[20]):
            self.assertLess(narrow, stock)
            self.assertGreater(wide, stock)
        for wide, wider in zip(loads[60], loads[100]):
            self.assertGreater(wider, wide)
        self.assertEqual(source.read_bytes(), raw)

    def test_narrow_street_tyres_follow_the_full_width_change_on_each_axle(self):
        source = self.root/"data/tyres.ini"
        curve = "FZ0=1587\nLS_EXPX=.4629\nLS_EXPY=.4529\nDX_REF=1.05\nDY_REF=1.05"
        source.write_text("[HEADER]\nVERSION=10\n" + source.read_text().replace("DY0=1.2", curve)
                          .replace("WIDTH=0.210","WIDTH=0.135"))
        raw = source.read_bytes()
        for axle, section, fixed in (("F","FRONT","REAR"), ("R","REAR","FRONT")):
            previous = np.zeros(2)
            for width in range(0,101,5):
                self.paint["sizes"] = {axle:dict(rim=0, width=width, diameter=0, offset=0)}
                data = garage._selection(self.ac,self.request)[2]
                cfg = garagephysics.ini(data,"tyres")
                row = cfg[section]
                self.assertAlmostEqual(float(row["WIDTH"]), (135+width)/1000)
                self.assertEqual(float(cfg[fixed]["FZ0"]),1587)
                self.assertLess(float(row["LS_EXPX"]),1)
                forces = np.array([1600*float(row["D"+axis+"_REF"])*(1600/float(row["FZ0"]))**(
                    float(row["LS_EXP"+axis])-1) for axis in "XY"])
                self.assertTrue(np.all(forces > previous))
                previous = forces
            for width in (125,310):
                self.paint["sizes"][axle]["width"] = width
                row = garagephysics.ini(garage._selection(self.ac,self.request)[2], "tyres")[section]
                self.assertAlmostEqual(float(row["WIDTH"]), (135+width)/1000)
                response = [row[k] for k in ("FZ0","LS_EXPX","LS_EXPY")]
                if width == 125:
                    capped = response
                else:
                    self.assertEqual(response, capped)
        self.assertAlmostEqual(previous[0],1794,delta=1)
        self.assertEqual(source.read_bytes(),raw)

    def test_width_exponents_remain_in_the_open_interval_after_serialization(self):
        source = self.root/"data/tyres.ini"
        curve = "FZ0=4161\nLS_EXPX=.9752\nLS_EXPY=.9291\nDX_REF=1.26\nDY_REF=1.23"
        raw = "[HEADER]\nVERSION=10\n" + source.read_text().replace("DY0=1.2",curve).replace("WIDTH=0.210","WIDTH=0.345")
        for delta, exponent in ((100,".9752"),(-100,".0248")):
            data = {"tyres.ini":raw.replace(".9752",exponent).encode()}
            garagesize.adjust(data, {"R":dict(rim=0,width=delta,diameter=0,offset=0)})
            cfg = garagephysics.ini(data,"tyres")
            self.assertGreater(garagesize._width_limit(cfg,"REAR_1"),0)
            self.assertTrue(0 < np.float32(cfg["REAR_1"]["LS_EXPX"]) < 1)
            self.assertAlmostEqual(cfg.getfloat("REAR_1","WIDTH"),(345+delta)/1000)

    def test_width_uses_the_donor_curve_at_its_own_width_and_combines_with_mass_once(self):
        original = self.root / "data/tyres.ini"
        original.write_text("[HEADER]\nVERSION=10\n" + original.read_text())
        donor = self.make_donor()
        (donor/"car.ini").write_text("[BASIC]\nTOTALMASS=1500\n")
        path = donor/"tyres.ini"
        path.write_text(path.read_text().replace("WIDTH=0.315","WIDTH=0.235")
                        .replace("ANGULAR_INERTIA=", "FZ0=3000\nLS_EXPX=.89\nLS_EXPY=.82\n"
                                                 "DX_REF=1.26\nDY_REF=1.23\nANGULAR_INERTIA="))
        source = self.root/"data/tyres.ini"
        source.write_text("[HEADER]\nVERSION=10\n"+source.read_text())
        self.paint["compound"] = {"model":"donor","index":0}
        for delta in (0,20,25,50):
            if delta:
                self.paint["sizes"] = {"R":dict(rim=0, width=delta, diameter=0, offset=0)}
            tyres = garagephysics.ini(garage.read_data(self.install()), "tyres")
            for section, width in (("FRONT_2",210), ("REAR_2",210+delta)):
                self.assertAlmostEqual(tyres.getfloat(section,"WIDTH"),width/1000)
                self.assertAlmostEqual(tyres.getfloat(section,"FZ0"),2550*(width/235)**(.90109765*.1593/.18),places=4)
                self.assertEqual(tyres.getfloat(section,"DX_REF"),1.26)
                if width==235:
                    self.assertEqual(tyres.getfloat(section,"LS_EXPY"),.82)
                    self.assertEqual(tyres.getfloat(section,"LS_EXPX"),.89)

    def test_donor_requires_an_original_car_a_pair_and_local_curves(self):
        donor = self.make_donor()
        for model, index in (("../donor",1), ("donor",True), ("donor",2), (self.root.name,0)):
            self.paint["compound"] = dict(model=model,index=index)
            with self.assertRaises(ValueError):
                self.install()
        self.paint["compound"] = dict(model="donor",index=1)
        (donor/"temp.lut").unlink()
        with self.assertRaises(ValueError):
            self.install()

    def test_unknown_compounds_and_treads_are_rejected(self):
        for edit in (dict(compound=-1), dict(compound=2), dict(compound=False), dict(treads={"XX":"slick"}),
                     dict(treads={"LF":"other"}), dict(treads={"LF":1})):
            self.paint.update(edit)
            with self.assertRaises(ValueError):
                self.install()
            self.paint.pop(next(iter(edit)))


if __name__ == "__main__":
    unittest.main()
