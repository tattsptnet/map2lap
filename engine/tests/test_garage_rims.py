"""Fit just the rotating rims to an existing set of tyres."""
from copy import deepcopy
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30, rim_car
from app import garage
from track import kn5


class GarageRimsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        rim_car(self.root)
        self.donor = self.root.parent / "donor"
        rim_car(self.donor, True)
        self.texture = kn5.read(self.donor / "donor.kn5")["textures"][0][2]
        url = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        self.paint = dict(geometry=url, layers=[], rims={"LF": "donor", "LR": "donor"})
        self.request = dict(model=self.root.name, front="stock", rear="stock", final="stock", skin="red", paint=self.paint)

    def test_preview_fits_the_stock_beads_on_each_axle(self):
        raw, _ = garage.serve(self.ac, "/api/garage/bmw_m3_e30/rims?LF=donor&LR=donor")
        size, = struct.unpack_from("<I", raw)
        batches = json.loads(raw[4:4+size])
        self.assertEqual(len(batches), 2)
        offset = 4+size
        for batch in batches:
            corner = batch["wheel"]["corner"]
            width, radius = {"LF": (.18, .2), "LR": (.23, .22)}[corner]
            pts = np.frombuffer(raw, "<f4", count=batch["vertices"]*8, offset=offset).reshape(-1, 8)[:, :3]
            offset += batch["vertices"]*32 + batch["indices"]*4
            self.assertEqual(len(pts), 32)
            self.assertAlmostEqual(np.ptp(pts[:, 0]), width, places=6)
            self.assertAlmostEqual(pts[:, 0].mean(), -1.01, places=6)
            np.testing.assert_allclose(np.linalg.norm((pts-batch["wheel"]["pivot"])[:, 1:], axis=1), radius, atol=1e-6)
            self.assertEqual(garage.serve(self.ac, batch["finish"]["map"])[0], self.texture)
            self.assertEqual(batch["finish"]["baseColor"], "#FF6347")

    def test_recessed_donor_centre_clears_the_disc_without_moving_beads_or_caps_off_the_hub(self):
        rim_car(self.donor, True, cap=True)
        path = self.donor / "donor.kn5"
        model = kn5.read(path)
        for wheel in model["root"].children[:2]:
            for state in wheel.children[2:]:
                mesh = state.children[0]
                mesh.vertices = mesh.vertices.copy()
                mesh.vertices["pos"][32:,0] -= .18 if wheel.name=="WHEEL_LF" else -.18
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        target = self.root / "bmw_m3_e30.kn5"
        stock = kn5.read(target)
        for wheel in stock["root"].children[:2]:
            disc = wheel.children[1]
            disc.vertices = disc.vertices.copy()
            disc.vertices["pos"][:,0] += .045 if wheel.name=="WHEEL_LF" else -.045
        kn5.write(target, [("rim.dds", self.texture)], stock["materials"], stock["root"])
        self.paint.update(geometry=garage.appearance(self.ac, self.root.name, "red")["geometry"],
                          rims=dict.fromkeys(("LF","RF"),"donor"),
                          caps=dict.fromkeys(("LF","RF"),dict(color="#121212", symbol="none", diameter=60)))
        raw,_ = garage.serve(self.ac, "/api/garage/bmw_m3_e30/rims?LF=donor&RF=donor")
        length, = struct.unpack_from("<I",raw)
        offset = 4+length
        preview = {}
        for batch in json.loads(raw[4:offset]):
            points = np.frombuffer(raw,"<f4",count=batch["vertices"]*8,offset=offset).reshape(-1,8)
            preview[batch["wheel"]["corner"]] = -points[:,0]
            offset += batch["vertices"]*32 + batch["indices"]*4
        caps = garage.cap_preview(self.ac,self.request)
        result = self.root.parent / garage.install(self.ac,self.request)["id"]
        fitted = kn5.read(result/target.name)
        for i,(corner,sign) in enumerate((("LF",1),("RF",-1))):
            wheel = fitted["root"].children[i]
            disc = wheel.children[1]
            np.testing.assert_array_equal(disc.vertices,stock["root"].children[i].children[1].vertices)
            face = wheel.children[2].children[0]
            x = face.vertices["pos"][:,0]+.01
            np.testing.assert_allclose(x+sign,preview[corner],atol=1e-6)
            np.testing.assert_allclose(x,wheel.children[3].children[0].vertices["pos"][:,0]+.01,atol=1e-6)
            np.testing.assert_allclose([x[:32].min(),x[:32].max()],[-.08,.1],atol=1e-6)
            self.assertGreater((sign*x[32:]).min(),(sign*disc.vertices["pos"][:,0]).max())
            self.assertGreater(-sign*caps[corner]["centre"][0]-1,(sign*x[32:]).max()-.003)

    def test_separate_disc_and_upright_hub_can_both_set_the_mounting_depth(self):
        from app import garagerims
        rim_car(self.donor, True, cap=True)
        model = kn5.read(self.root / "bmw_m3_e30.kn5")
        donor = garagerims._mounts(kn5.read(self.donor / "donor.kn5"))
        for wheel, prefix, sign in zip(model["root"].children[:2], ("DISC_", "SUSP_"), (1,-1)):
            parent = deepcopy(wheel)
            parent.name = prefix+wheel.name[-2:]
            disc = wheel.children.pop(1)
            disc.name = "centre"
            disc.vertices = disc.vertices.copy()
            disc.vertices["pos"][:,1:] *= .6
            disc.vertices["pos"][:,0] += .045*sign
            parent.children = [disc]
            model["root"].children.append(parent)
        model["materials"][2].blend = 1
        targets = garagerims._mounts(model)
        for corner in ("LF","RF"):
            source, target = donor[corner,False], targets[corner,False]
            mesh = source.meshes[0][0]
            mesh.vertices = mesh.vertices.copy()
            mesh.vertices["pos"][32:,0] *= .1
            transform = garagerims._mapping(source,target)
            self.assertIsNotNone(garagerims._hub_fit(source,target,transform),corner)

    def test_install_preserves_tyre_brakes_physics_and_unselected_wheels(self):
        before = [garage._contents(p, "red") for p in (self.root, self.donor)]
        out = garage.install(self.ac, self.request)
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        self.assertEqual(before, [garage._contents(p, "red") for p in (self.root, self.donor)])
        self.assertEqual(garage.install(self.ac, self.request), out)
        for path in copy.glob("*.kn5"):
            stock = kn5.read(self.root / path.name)
            fitted = kn5.read(path)
            imgs = {k: b for k, _, b in fitted["textures"]}
            self.assertEqual(imgs["rim.dds"], stock["textures"][0][2])
            for wheel, source in zip(fitted["root"].children, stock["root"].children, strict=True):
                for i, (new, old) in enumerate(zip(kn5.walk_meshes(wheel), kn5.walk_meshes(source), strict=True)):
                    if i < 2 or "_R" in wheel.name:
                        np.testing.assert_array_equal(new.vertices, old.vertices)
                        self.assertEqual(new.material, old.material)
                    else:
                        self.assertEqual(len(new.vertices), 32)
                        np.testing.assert_allclose(np.ptp(new.vertices["pos"], axis=0), np.ptp(old.vertices["pos"], axis=0), atol=1e-6)
                        self.assertEqual(imgs[fitted["materials"][new.material].maps[0][2]], self.texture)

    def test_separate_barrel_is_part_of_the_rim_and_never_part_of_the_tyre(self):
        path = self.donor / "donor.kn5"
        model = kn5.read(path)
        wheel = model["root"].children[0]
        sharp = wheel.children[2]
        barrel = deepcopy(sharp.children[0])
        barrel.name = "barrel"
        barrel.vertices["pos"][:, 0] += .04
        wheel.children.append(barrel)
        sharp.children[0].vertices = sharp.children[0].vertices.copy()
        sharp.children[0].vertices["pos"][:, 0] *= .1
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        wheel = kn5.read(copy / "bmw_m3_e30.kn5")["root"].children[0]
        spokes, barrel = kn5.walk_meshes(wheel.children[2])
        self.assertAlmostEqual(np.ptp(spokes.vertices["pos"][:, 0]), .018)
        self.assertAlmostEqual(np.ptp(barrel.vertices["pos"][:, 0]), .18)

    def test_width_and_radius_distinguish_the_barrel_from_a_disc_with_the_same_material(self):
        path = self.root / "bmw_m3_e30.kn5"
        model = kn5.read(path)
        wheel = model["root"].children[0]
        sharp = wheel.children[2]
        barrel = deepcopy(sharp.children[0])
        barrel.material = 2
        barrel.name = "inner"
        wheel.children.append(barrel)
        face = sharp.children[0]
        face.vertices = face.vertices.copy()
        face.vertices["pos"][:, 0] *= .2
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        self.paint["geometry"] = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        raw, _ = garage.serve(self.ac, self.paint["geometry"])
        size, = struct.unpack_from("<I", raw)
        batches = [b for b in json.loads(raw[4:4+size]) if b["wheel"]["corner"] == "LF" and b["material"] == 2]
        self.assertEqual([b.get("rim", False) for b in batches], [False, True])
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        result = kn5.read(copy / path.name)["root"].children[0]
        self.assertEqual(len(result.children), 4)
        np.testing.assert_array_equal(result.children[1].vertices, wheel.children[1].vertices)
        self.assertAlmostEqual(np.ptp(result.children[2].children[0].vertices["pos"][:, 0]), .18)

    def test_ring_on_a_shared_tyre_shader_and_small_hardware_on_a_disc_material(self):
        path = self.donor / "donor.kn5"
        model = kn5.read(path)
        wheel = model["root"].children[0]
        sharp = wheel.children[2]
        face = sharp.children[0]
        barrel = deepcopy(face)
        barrel.material = 1
        face.vertices = face.vertices.copy()
        face.vertices["pos"][:, 0] *= .2
        valve = deepcopy(wheel.children[1])
        valve.vertices["pos"] *= .1
        valve.vertices["pos"] += (.12, .23, 0)
        sharp.children.extend([barrel, valve])
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        raw, _ = garage.serve(self.ac, garage.appearance(self.ac, "donor", "red")["geometry"])
        size, = struct.unpack_from("<I", raw)
        batches = [b for b in json.loads(raw[4:4+size]) if b["wheel"]["corner"] == "LF" and b["material"] == 1]
        self.assertEqual([b.get("rim", False) for b in batches], [False, True])
        self.assertEqual([b["paint"][0][1] for b in batches], ["tyres", "rims"])
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        fitted = kn5.read(copy / "bmw_m3_e30.kn5")["root"].children[0]
        self.assertEqual(len(fitted.children[2].children), 3)
        self.assertAlmostEqual(np.ptp(fitted.children[2].children[1].vertices["pos"][:, 0]), .18)

    def test_mixed_brake_rim_group_is_rejected(self):
        path = self.donor / "donor.kn5"
        model = kn5.read(path)
        wheel = model["root"].children[0]
        wheel.children[2].children.append(wheel.children.pop(1))
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        with self.assertRaisesRegex(ValueError, "shares"):
            garage.install(self.ac, self.request)

    def test_rim_aliases_keep_existing_rubber_region_ids_and_allow_repainting(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            model["materials"][0].name = "CAR_Cerchione"
            kn5.write(path, [("rim.dds", model["textures"][0][2])], model["materials"], model["root"])
        self.paint["geometry"] = garage.appearance(self.ac, self.root.name, "red")["geometry"]
        raw, _ = garage.serve(self.ac, self.paint["geometry"])
        size, = struct.unpack_from("<I", raw)
        batches = json.loads(raw[4:4+size])
        rubber, rim = [b for b in batches if b.get("paint") and b["wheel"]["corner"] == "LF"]
        self.assertEqual(rubber["paintStart"], 0)
        self.assertEqual(rim["paintStart"], 4)
        coat = dict(color="#CA1325", finish="gloss", gloss=80, metal=0, clear=60, flakes=0, cover=True)
        self.paint["layers"] = [dict(ids=[4], coat=coat)]
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            wheel = model["root"].children[0]
            self.assertEqual(wheel.children[0].material, 1)
            for state in wheel.children[2:]:
                mat = model["materials"][state.children[0].material]
                self.assertEqual(garage.garagecoats.read_coat(mat.name), coat)

    def test_narrow_face_is_not_stretched_across_an_entire_tyre(self):
        path = self.donor / "donor.kn5"
        model = kn5.read(path)
        face = model["root"].children[0].children[2].children[0]
        face.vertices = face.vertices.copy()
        face.vertices["pos"][:, 0] *= .25
        kn5.write(path, [("rim.dds", self.texture)], model["materials"], model["root"])
        with self.assertRaisesRegex(ValueError, "barrel"):
            garage.install(self.ac, self.request)

    def test_shared_rim_images_are_part_of_the_export_recipe(self):
        folder = self.donor / "texture"
        folder.mkdir()
        original = garage.install(self.ac, self.request)["id"]
        image = kn5.read(self.root / "bmw_m3_e30.kn5")["textures"][0][2]
        (folder / "rim.dds").write_bytes(image)
        changed = garage.install(self.ac, self.request)["id"]
        self.assertNotEqual(original, changed)
        model = kn5.read(self.root.parent / changed / "bmw_m3_e30.kn5")
        self.assertEqual(model["textures"][-1][2], image)

    def test_inseparable_distant_brakes_stay_stock_and_do_not_block_the_main_model(self):
        path = self.root / "bmw_m3_e30_LOD_B.kn5"
        model = kn5.read(path)
        wheel = model["root"].children[0]
        wheel.children[2].children.append(wheel.children.pop(1))
        kn5.write(path, [("rim.dds", model["textures"][0][2])], model["materials"], model["root"])
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        self.assertEqual((copy / path.name).read_bytes(), path.read_bytes())
        sharp = kn5.read(copy / "bmw_m3_e30.kn5")["root"].children[0].children[2]
        self.assertEqual(len(sharp.children[0].vertices), 32)

    def test_alpha_test_with_zero_cutoff_discards_the_clear_rectangle_of_a_badge(self):
        material = kn5.Material("Details", "ksPerPixelAT_NM", 0, 1, 0, [("ksAlphaRef", 0.)], [])
        self.assertAlmostEqual(garage._finish(self.root, "", {}, material)["cutoff"], .5)
        material.props = [("ksAlphaRef", .3)]
        self.assertAlmostEqual(garage._finish(self.root, "", {}, material)["cutoff"], .3)
        material.alpha_tested = 0
        self.assertEqual(garage._finish(self.root, "", {}, material)["cutoff"], 0)

    def test_fitted_centre_can_have_its_own_paint_on_one_wheel(self):
        rim_car(self.donor, True, cap=True)
        raw, _ = garage.serve(self.ac, "/api/garage/bmw_m3_e30/rims?LF=donor&LR=donor")
        size, = struct.unpack_from("<I", raw)
        batches = json.loads(raw[4:4+size])
        for batch in batches:
            self.assertEqual(len(batch["counts"]), 2)
            self.assertEqual(sum(batch["counts"]), batch["indices"])
            self.assertEqual(batch["start"], 0)
        coat = dict(color="#CA1325", finish="gloss", gloss=80, metal=0, clear=60, flakes=0, cover=True)
        self.paint["rimPaint"] = {"LF": dict(revision=batches[0]["revision"], layers=[dict(ids=[1], coat=coat)])}
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            left, right, rear, _ = model["root"].children
            face, cap = left.children[2].children
            self.assertIsNone(garage.garagecoats.read_coat(model["materials"][face.material].name))
            self.assertEqual(garage.garagecoats.read_coat(model["materials"][cap.material].name), coat)
            self.assertLess(np.ptp(cap.vertices["pos"][:, 1]), .1)
            self.assertEqual(len(rear.children[2].children), 1)
            self.assertEqual(len(right.children[2].children), 1)
        self.paint["rimPaint"]["LF"]["layers"][0]["ids"] = [999]
        with self.assertRaises(ValueError):
            garage.install(self.ac, self.request)
        self.paint["rimPaint"]["LF"]["revision"] = "old"
        self.paint["rimPaint"]["LF"]["layers"][0]["ids"] = [0]
        with self.assertRaises(ValueError):
            garage.install(self.ac, self.request)

    def test_replacement_caps_attach_only_to_the_chosen_hubs_and_reuse_a_brand(self):
        import base64
        from io import BytesIO
        from PIL import Image
        card = self.root / "ui/ui_car.json"
        card.write_text(json.dumps({"name": "Test vehicle", "brand": "Test motors"}))
        Image.new("RGBA", (128, 128), "red").save(self.root / "ui/badge.png")
        brands, _ = garage.serve(self.ac, "/api/garage/decals/brands")
        brand, = brands["items"]
        self.assertEqual(brand["name"], "Test motors")
        self.paint["caps"] = {"LF": dict(color="#121212", symbol="upload", image=brand["image"], diameter=68),
                              "RF": dict(color="#337788", symbol="none", diameter=60, matchRim=True)}
        result = garage.cap_preview(self.ac, self.request)
        self.assertEqual(set(result), {"LF", "RF"})
        img = Image.open(BytesIO(base64.b64decode(result["LF"]["image"].split(",")[1])))
        self.assertEqual(img.getpixel((128, 128))[:3], (255, 0, 0))
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        draft,_ = garage.serve(self.ac,"/api/garage/"+copy.name+"/draft")
        self.assertEqual(draft["paint"]["caps"],self.paint["caps"])
        self.assertEqual(draft["paint"]["rims"],self.paint["rims"])
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            for i, wheel in enumerate(model["root"].children):
                caps = [m for m in kn5.walk_meshes(wheel) if m.name.startswith("M2L_Cap")]
                self.assertEqual(len(caps), int(i < 2))
                if caps:
                    self.assertAlmostEqual(np.ptp(caps[0].vertices["pos"][:, 1]), (.068, .06)[i])
                    self.assertGreater(caps[0].vertices["pos"][0, 0]*(1 if i == 0 else -1), 0)
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))

    def test_auto_cap_uses_the_centre_ring_even_with_grouped_or_welded_fasteners(self):
        from app import garagecaps, garagerims
        model = kn5.read(self.root / "bmw_m3_e30.kn5")
        mount = garagerims._mounts(model)["LF", False]
        face, frame = mount.meshes[0]
        ring = deepcopy(face)
        ring.vertices["pos"][:, 1:] *= .027/.2
        ring.vertices["pos"][:, 0] = .091
        mount.meshes.append((ring, frame))
        # Dense bolt circles can share a material and even a mesh with the hub.
        bolts = deepcopy(ring)
        bolts.vertices["pos"][:, 1:] *= .009/.027
        bolts.vertices["pos"][:, 0] = .095
        blocks = []
        for y, z in ((.043, 0), (0, .043), (-.043, 0), (0, -.043)):
            block = bolts.vertices.copy()
            block["pos"][:, 1:] += [y, z]
            blocks.append(block)
        bolts.indices = np.concatenate([bolts.indices+i*len(bolts.vertices) for i in range(len(blocks))])
        bolts.vertices = np.concatenate(blocks)
        mount.meshes.append((bolts, frame))
        for joined in (False, True):
            with self.subTest(joined=joined):
                if joined:
                    mount.meshes.pop()
                    ring.indices = np.r_[ring.indices, bolts.indices+len(ring.vertices)]
                    ring.vertices = np.concatenate([ring.vertices, bolts.vertices])
                _, radius, _ = garagecaps._seat(mount, mount, 1, 0)
                self.assertAlmostEqual(radius, .027, delta=.001)

    def test_domed_hub_keeps_its_curvature_and_seats_at_the_lip(self):
        from app import garagecaps, garagerims
        model = kn5.read(self.root / "bmw_m3_e30.kn5")
        mount = garagerims._mounts(model)["LF", False]
        face, frame = mount.meshes[0]
        ring = deepcopy(face)
        ring.vertices["pos"][:, 1:] *= .03/.2
        ring.vertices["pos"][:, 0] = .09
        ring.vertices["pos"][0] = [.096, 0, 0]
        mount.meshes.append((ring, frame))
        seat = garagecaps._seat(mount, mount, 1, 60)
        disc = garagecaps._disc("LF", *seat, np.eye(4), 0)
        x = disc.vertices["pos"][:, 0] - frame[3, 0]
        self.assertAlmostEqual(x.max(), .096, delta=.001)
        self.assertAlmostEqual(x.min(), .09, delta=.001)

    def test_cap_profile_and_finish_survive_on_both_sides_in_the_car_copy(self):
        from app import garagecoats
        coat = dict(color="#06704F", finish="gloss", gloss=91, metal=12, clear=100, flakes=0)
        self.paint["caps"] = dict.fromkeys(("LF", "RF"), dict(color=coat["color"], coat=coat, symbol="none", diameter=60))
        copy = self.root.parent / garage.install(self.ac, self.request)["id"]
        model = kn5.read(copy / "bmw_m3_e30.kn5")
        for wheel, sign in zip(model["root"].children, (1, -1)):
            cap, = [m for m in kn5.walk_meshes(wheel) if m.name.startswith("M2L_Cap")]
            self.assertGreater(np.ptp(cap.vertices["pos"][:, 0]), .001)
            self.assertTrue((sign*cap.vertices["normal"][:, 0] > 0).all())
            self.assertGreater(np.ptp(cap.vertices["normal"][:, 1]), .2)
            mat = model["materials"][cap.material]
            self.assertEqual(garagecoats.read_coat(mat.name), coat)
            props = {k:v for k, v, *_ in mat.props}
            self.assertAlmostEqual(props["ksSpecularEXP"], garagecoats._values(coat)["ksSpecularEXP"], places=4)

    def test_rectangular_logo_fits_the_round_face_using_all_visible_corners(self):
        from app import garagecaps
        from PIL import Image
        logo = Image.new("RGBA", (103, 126), "red")
        logo.putpixel((0, 0), (0, 0, 0, 0))
        cap = garagecaps.artwork(dict(color="#06704F", symbol="upload", image=garagecaps._png(logo)))
        y, x = np.where(np.asarray(cap)[:, :, 0] > 128)
        self.assertLess(np.hypot(y-127.5, x-127.5).max(), 128)
        self.assertGreater(np.hypot(y-127.5, x-127.5).max(), 118)

    def test_bad_sources_cannot_replace_the_tyre(self):
        for choice in ({"LF":"../donor"}, {"XX":"donor"}, {"RF": self.root.name}, {"LF": 2}):
            self.paint["rims"] = choice
            with self.assertRaises(ValueError):
                garage.install(self.ac, self.request)
        self.assertFalse(list(self.root.parent.glob("m2l_*")))


if __name__ == "__main__":
    unittest.main()
