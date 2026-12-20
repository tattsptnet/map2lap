"""Brake kits keep the recipient's wheel and upright animations and opt in to dynamics."""
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, brake_car
from app import garage, garagephysics
from track import kn5


class GarageBrakesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        self.donor = self.root.parent/"donor"
        brake_car(self.root)
        brake_car(self.donor, True)
        url = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        self.paint = dict(geometry=url, layers=[], brakes=dict(source="donor"))
        self.request = dict(model=self.root.name, front="stock", rear="stock", final="stock", skin="red", paint=self.paint)

    def test_catalogue_and_preview_keep_all_four_mounts(self):
        kits, _ = garage.serve(self.ac, "/api/garage/brakes/sets")
        self.assertEqual(kits["donor"]["torque"], 3100)
        self.assertTrue(kits["donor"]["thermal"])
        self.assertTrue(kits["donor"]["complete"])
        for url in (self.paint["geometry"], "/api/garage/bmw_m3_e30/brakes?source=donor"):
            raw, _ = garage.serve(self.ac, url)
            size, = struct.unpack_from("<I", raw)
            batches = json.loads(raw[4:4+size])
            for kind, key in (("calipers","upright"), ("discs","wheel")):
                corners = {b[key]["corner"] for b in batches if b.get("brake") == kind}
                self.assertEqual(corners, {"LF","RF","LR","RR"})

    def test_visual_set_preserves_stock_data_and_does_not_replace_the_rims(self):
        self.paint["brakes"].update(calipers={"LF":"#FF3300"}, discs={"RR":"#8A8A8A"})
        original = garage.read_data(self.root)
        out = garage.install(self.ac, self.request | dict(exportMode="visual"))
        copy = self.root.parent/out["id"]
        self.assertEqual(garage.read_data(copy), original)
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            parts = {p.name:p for p in model["root"].children}
            self.assertEqual(parts["WHEEL_LF"].children[2].name, "RIM_LF")
            disc = parts["WHEEL_RR"].children[1]
            self.assertEqual(disc.name, "disc")
            self.assertAlmostEqual(np.linalg.norm(disc.vertices["pos"][:,1:], axis=1).max(), .10, places=5)
            self.assertEqual(model["materials"][disc.material].shader, "ksBrakeDisc")
            self.assertIn("8A8A8A", model["materials"][disc.material].name)
            self.assertIn("FF3300", model["materials"][parts["SUSP_LF"].children[0].material].name)
            other = model["materials"][parts["SUSP_RF"].children[0].material]
            self.assertNotEqual(other.maps[0][2], "rim.dds")
            self.assertTrue(any(name == other.maps[0][2] for name,_,_ in model["textures"]))
        self.assertEqual(garage.read_data(self.root), original)

    def test_dark_rotors_keep_their_grooves_without_hiding_paint_on_stock_and_donor(self):
        from PIL import Image
        from io import BytesIO
        disk = Image.new("RGBA",(4,4),(67,67,67,255))
        disk.paste((8,8,8,160),(0,0,2,4))
        raw = BytesIO()
        disk.save(raw,"DDS")
        for root in (self.root,self.donor):
            path = root/(root.name+".kn5")
            model = kn5.read(path)
            model["materials"][2].maps = [("txDiffuse",0,"disc.dds")]
            textures = [(k,b) for k,_,b in model["textures"]]+[("disc.dds",raw.getvalue())]
            kn5.write(path,textures,model["materials"],model["root"])
        self.paint["geometry"] = garage.appearance(self.ac,self.root.name,"red")["geometry"]
        for options in ({},{"source":"donor"}):
            self.paint["brakes"] = dict(discs={"LF":"#FF0000"},**options)
            copy = self.root.parent/garage.install(self.ac,self.request)["id"]
            model = kn5.read(copy/"bmw_m3_e30.kn5")
            disc = next(node for node in model["root"].children if node.name=="WHEEL_LF").children[1]
            material = model["materials"][disc.material]
            self.assertEqual(material.shader,"ksBrakeDisc")
            data = next(b for k,_,b in model["textures"] if k==material.maps[0][2])
            painted = np.asarray(Image.open(BytesIO(data)))
            self.assertGreater(painted[0,3,0],190)
            self.assertLess(painted[0,0,0],painted[0,3,0])
            self.assertEqual(painted[0,0,3],160)

    def test_only_explicit_physics_imports_donor_values_and_keeps_recipient_bindings(self):
        self.paint["rims"] = {"LR":"donor"}
        for mode in (None, "physics"):
            result = garage.install(self.ac, self.request | (dict(exportMode=mode) if mode else {}))
            data = garage.read_data(self.root.parent/result["id"])
            b = garagephysics.ini(data,"brakes")
            self.assertEqual(b.getint("DATA","MAX_TORQUE"), 3100 if mode else 2400)
            self.assertEqual(b.getfloat("DATA","FRONT_SHARE"), .71 if mode else .65)
            self.assertEqual(b.has_section("TEMPS_REAR"), bool(mode))
            self.assertEqual(b.getint("DATA","HANDBRAKE_TORQUE"), 800)
            self.assertEqual(b.get("DISCS_GRAPHICS","DISC_LF"), "disc")

    def test_hub_island_on_the_caliper_material_stays_with_its_own_car(self):
        for root, span in ((self.root,.05),(self.donor,.07)):
            path = root/(root.name+".kn5")
            model = kn5.read(path)
            node = next(n for n in model["root"].children if n.name == "SUSP_LF").children[0]
            hub = node.vertices.copy()
            hub["pos"] = [(0,-span,-span),(0,span,-span),(0,0,span)]
            node.vertices = np.concatenate([node.vertices, hub])
            node.indices = np.r_[node.indices, [3,4,5]]
            kn5.write(path, [(k,v) for k,_,v in model["textures"]], model["materials"], model["root"])
        self.paint["geometry"] = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        raw, _ = garage.serve(self.ac, self.paint["geometry"])
        size, = struct.unpack_from("<I", raw)
        batches = json.loads(raw[4:4+size])
        cal = [b for b in batches if b.get("brake") == "calipers" and b["upright"]["corner"] == "LF"]
        self.assertEqual([b["indices"] for b in cal], [3])
        hub_draw, = [b for b in batches if b["material"]==3 and b.get("details") and b["upright"]["corner"]=="LF"]
        self.assertEqual(hub_draw["details"][0][2], [0,3])
        coat = dict(color="#0055AA",finish="satin",gloss=30,metal=0,flakes=0,clear=20)
        self.paint["brakes"]["calipers"] = {"LF":"#AABBCC"}
        for swap in (True, False):
            if not swap:
                del self.paint["brakes"]["source"]
            copy = self.root.parent/garage.install(self.ac, self.request)["id"]
            model = kn5.read(copy/"bmw_m3_e30.kn5")
            children = next(n for n in model["root"].children if n.name == "SUSP_LF").children
            hub, = [node for node in children if node.material == 3]
            self.assertEqual(len(children), 2)
            self.assertEqual(len(hub.indices), 3)
            self.assertAlmostEqual(np.max(hub.vertices["pos"]), .05)
            self.assertEqual(sum(len(child.indices) for child in children), 6)
            self.paint["layers"] = [dict(coat=coat,ids=[hub_draw["detailStart"]])]
            copy = self.root.parent/garage.install(self.ac,self.request)["id"]
            coloured = kn5.read(copy/"bmw_m3_e30.kn5")
            children = next(n for n in coloured["root"].children if n.name == "SUSP_LF").children
            self.assertEqual(len(children),2)
            self.assertIn("0055AA",coloured["materials"][children[0].material].name)
            self.assertIn("AABBCC",coloured["materials"][children[1].material].name)
            self.paint["layers"] = []

    def test_caliper_welded_to_a_long_suspension_arm_is_not_a_donor(self):
        path = self.donor/"donor.kn5"
        model = kn5.read(path)
        node = next(n for n in model["root"].children if n.name == "SUSP_LR").children[0]
        node.vertices = node.vertices.copy()
        node.vertices["pos"][0,0] = -.28
        kn5.write(path, [(k,v) for k,_,v in model["textures"]], model["materials"], model["root"])
        kits, _ = garage.serve(self.ac, "/api/garage/brakes/sets")
        self.assertNotIn("LR", kits["donor"]["calipers"])
        self.assertFalse(kits["donor"]["complete"])
        with self.assertRaises(ValueError):
            garage.install(self.ac, self.request)

    def test_stock_paint_and_invalid_brake_donors(self):
        self.paint["brakes"] = dict(calipers={"LR":"#EEDD11"})
        out = garage.install(self.ac, self.request)
        model = kn5.read(self.root.parent/out["id"]/"bmw_m3_e30.kn5")
        cal = next(n for n in model["root"].children if n.name == "SUSP_LR").children[0]
        self.assertIn("EEDD11",model["materials"][cal.material].name)
        for value in ({"source":"../donor"}, {"source":out["id"]}, {"source":self.root.name},
                      {"discs":{"XX":"#123456"}}, {"calipers":{"LF":"blue"}}, {"torque":1}):
            self.paint["brakes"] = value
            with self.assertRaises(ValueError):
                garage.install(self.ac,self.request)
        path = self.donor/"donor.kn5"
        model = kn5.read(path)
        model["root"].children.pop()
        kn5.write(path, [], model["materials"], model["root"])
        self.paint["brakes"] = dict(source="donor")
        with self.assertRaises(ValueError):
            garage.install(self.ac,self.request)


if __name__ == "__main__":
    unittest.main()
