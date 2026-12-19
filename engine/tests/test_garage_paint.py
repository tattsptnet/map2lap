"""A coat follows the selected showroom triangles into a separate AC car."""
from io import BytesIO
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from garage_fixture import make_e30
from app import garage
from track import kn5

BLUE = dict(color="#185AD9", finish="metallic", gloss=80, metal=65, flakes=35, clear=70)
RED = dict(color="#C12436", finish="matte", gloss=8, metal=0, flakes=0, clear=0)


def paint_request(ac, car, *layers):
    """Use the same geometry URL and region indices as the browser."""
    url = garage.appearance(ac, car, "red")["geometry"]
    paint = dict(geometry=url, layers=[dict(coat=coat, ids=ids) for coat, ids in layers])
    return dict(model=car, skin="red", front="stock", rear="stock", final="stock", paint=paint)


def panels(root):
    """Two disconnected doors in one paint mesh, with an independent pane of glass."""
    props = [(k, v, (0, 0), (0, 0, 0), (0, 0, 0, 0))
             for k, v in (("useDetail", 1), ("ksSpecular", 1), ("ksSpecularEXP", 50),
                          ("detailUVMultiplier", 20), ("fresnelMaxLevel", .5))]
    mats = [kn5.Material("shell", "ksPerPixelMultiMap_damage_dirt", 0, 0, 0, props,
                         [("txDiffuse", 0, "livery.dds"), ("txDetail", 3, "metal_detail.dds")]),
            kn5.Material("glass", "ksPerPixelReflection", 1, 0, 0, [], [])]
    for name in (root.name, root.name+"_LOD_B"):
        v = np.zeros(8, kn5.VERTEX)
        v["pos"] = [(x, y, z) for x in (-1, 1) for y in (0, 1) for z in (-1, 1)]
        v["normal"][:, 0] = 1
        faces = [0, 1, 2, 4, 5, 6, 2, 1, 3, 6, 5, 7]
        body = kn5.Node(2, "one", 1, visible=1, vertices=v, indices=faces, bs_center=(0, 0, 0))
        glass = kn5.Node(2, "window", 1, visible=1, vertices=v, indices=[0, 1, 4], material=1, bs_center=(0, 0, 0))
        scene = kn5.Node(1, "car", 1, matrix=np.eye(4).ravel(), children=[body, glass])
        kn5.write(root / (name+".kn5"), [("livery.dds", b"alpha and decals")], mats, scene)


class GaragePaintTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        panels(self.root)

    def test_paint_keeps_alpha_tested_spring_windings(self):
        from app import garagecoats
        spring = kn5.Material("Spring", "ksPerPixelAT_NM", 0, 1, 0, [], [("txDiffuse", 0, "coil.dds")])
        raw = BytesIO()
        winding = Image.new("RGBA", (4, 4), "black")
        winding.putpixel((1, 0), (90, 90, 90, 255))
        winding.putpixel((0, 1), (255, 255, 255, 0))
        winding.save(raw, "DDS")
        painted, images = garagecoats.material(spring, 0, RED | dict(cover=True), lambda _: raw.getvalue())
        self.assertTrue(painted.alpha_tested)
        with Image.open(BytesIO(images[0][1])) as image:
            self.assertEqual(image.getpixel((0, 1))[3], 0)
            # Shading can represent the windings even on opaque areas of the atlas.
            self.assertEqual(image.getpixel((1, 0)), (193, 36, 54, 255))
            self.assertLess(image.getpixel((0, 0))[0], image.getpixel((1, 0))[0])
            self.assertGreaterEqual(image.getpixel((0, 0))[0], 193//2)

    def test_suspension_colour_isolates_selected_rigid_mesh_on_shared_atlas(self):
        from garage_fixture import suspension_colour
        suspension_colour(self.root)
        request = paint_request(self.ac,self.root.name)
        raw,_ = garage.serve(self.ac,request["paint"]["geometry"])
        size, = struct.unpack_from("<I",raw)
        batches = json.loads(raw[4:4+size])
        zones = [(b["paintStart"]+i,row[3]) for b in batches for i,row in enumerate(b.get("paint",[]))
                 if row[1]=="suspension"]
        self.assertEqual([name for _,name in zones],["Springs","Springs","Dampers"])
        request["paint"]["layers"] = [dict(coat=BLUE | dict(cover=True),ids=[zones[0][0]])]
        out = garage.install(self.ac,request | dict(exportMode="visual"))
        for path in (self.root.parent/out["id"]).glob("*.kn5"):
            model = kn5.read(path,bind_pose=True)
            painted = [m.name for m in kn5.walk_meshes(model["root"]) if model["materials"][m.material].name.startswith("M2LP_")]
            self.assertEqual(painted,["GEO_SPRING_LF"])

    def test_selectable_surfaces_skip_glass_and_use_the_existing_piece_order(self):
        raw, _ = garage.serve(self.ac, garage.appearance(self.ac, self.root.name, "red")["geometry"])
        size, = struct.unpack_from("<I", raw)
        body, glass = json.loads(raw[4:4+size])
        self.assertEqual(body["paint"], [[0, "body", [0, 6]], [1, "body", [6, 6]]])
        self.assertFalse(glass.get("paint"))

    def test_rubber_appends_after_existing_regions_and_colours_both_rolling_maps(self):
        for path in self.root.glob("*.kn5"):
            model = kn5.read(path)
            tyre = kn5.Material("EXT_Wheel", "ksTyres", 0, 0, 0, [],
                                [("txDiffuse", 0, "rubber.dds"), ("txNormal", 1, "normal.dds"),
                                 ("txBlur", 3, "rolling.dds"), ("txNormalBlur", 4, "normal_blur.dds")])
            tree = model["root"]
            for corner, x in (("LF", 1), ("RF", -1)):
                matrix = np.eye(4)
                matrix[3, 0] = x
                v = np.zeros(3, kn5.VERTEX)
                v["pos"] = [(0, 0, .3), (0, .3, 0), (0, 0, -.3)]
                tread = kn5.Node(2, "rubber", 1, visible=1, vertices=v, indices=[0, 1, 2],
                                 material=2, bs_center=(0, 0, 0))
                tree.children.insert(0, kn5.Node(1, "WHEEL_"+corner, 1, matrix=matrix.ravel(), children=[tread]))
            textures = [(n, b) for n, _, b in model["textures"]]
            for filename, grey in (("rubber.dds", 40), ("rolling.dds", 55)):
                data = BytesIO()
                Image.new("RGBA", (4, 4), (grey, grey, grey, 140)).save(data, "DDS")
                textures.append((filename, data.getvalue()))
            kn5.write(path, textures, model["materials"]+[tyre], tree)
        raw, _ = garage.serve(self.ac, garage.appearance(self.ac, self.root.name, "red")["geometry"])
        size, = struct.unpack_from("<I", raw)
        right, left, body, _ = json.loads(raw[4:4+size])
        self.assertEqual(right.get("paint"), [[0, "tyres", [0, 3]]])
        self.assertEqual([b["paintStart"] for b in (body, right, left)], [0, 2, 3])
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [3])))
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            right, left, body, _ = model["root"].children
            self.assertEqual(right.children[0].material, 2)
            self.assertEqual(body.material, 0)
            painted = model["materials"][left.children[0].material]
            self.assertEqual(painted.shader, "ksTyres")
            maps = {k: v for k, _, v in painted.maps}
            self.assertEqual(maps["txNormal"], "normal.dds")
            self.assertEqual(maps["txNormalBlur"], "normal_blur.dds")
            textures = {k: v for k, _, v in model["textures"]}
            for slot in ("txDiffuse", "txBlur"):
                r, g, b, a = Image.open(BytesIO(textures[maps[slot]])).getpixel((0, 0))
                self.assertGreater(r, 120)
                self.assertGreater(r, max(g, b))
                self.assertEqual(a, 140)

    def test_initial_colour_follows_the_skin_detail_beneath_the_livery(self):
        for skin, colour in (("red", "#A81228"), ("blue", "#185AD9")):
            Image.new("RGBA", (4, 4), colour+"00").save(self.root / "skins" / skin / "metal_detail.dds")
            panel, glass = garage.appearance(self.ac, self.root.name, skin)["materials"]
            self.assertEqual(panel.get("baseColor"), colour)
            self.assertNotIn("baseColor", glass)

    def test_stock_sound_bank_and_events_can_use_different_case(self):
        sfx = self.root / "sfx"
        (sfx / "bmw_m3_e30.bank").rename(sfx / "BMW_M3_E30.bank")
        (sfx / "GUIDs.txt").write_text("{1} bank:/BMW_M3_E30\n{2} event:/cars/bmw_M3_e30/engine_ext\n"
                                      "{3} event:/cars/bmw_m3_e30_gra/engine_ext\n")
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [0])))
        copied = self.root.parent / out["id"] / "sfx"
        self.assertTrue((copied / (out["id"]+".bank")).is_file())
        self.assertEqual((copied / "GUIDs.txt").read_text(),
                         "{1} bank:/"+out["id"]+"\n{2} event:/cars/"+out["id"]+"/engine_ext\n")

    def test_explicit_cover_replaces_an_opaque_skin_and_keeps_its_original_texture(self):
        from app import garagepaint
        mat = kn5.Material("EXT_Skin", "ksPerPixelMultiMap_damage_dirt", 0, 0, 0, [],
                           [("txDiffuse", 0, "skin.dds"), ("txDetail", 3, "Carbon.dds")])
        self.assertEqual(garagepaint.material_kind(mat), "body")
        coat = RED | {"cover": True}
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (coat, [0])))
        copy = self.root.parent / out["id"]
        materials = garage.appearance(self.ac, copy.name, "red")["materials"]
        surface, = [m for m in materials if m.get("coat") == coat]
        self.assertNotIn("livery.dds", surface["map"])
        self.assertIn("livery.dds", materials[0]["map"])

    def test_one_piece_keeps_livery_glass_geometry_and_physics_on_both_levels(self):
        before = garage._contents(self.root, "red")
        request = paint_request(self.ac, self.root.name, (BLUE, [1]))
        out = garage.install(self.ac, request)
        copy = self.root.parent / out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        self.assertEqual(garage._contents(self.root, "red"), before)
        for file in copy.glob("*.kn5"):
            model = kn5.read(file)
            self.assertEqual(model["end"], model["size"])
            meshes = kn5.walk_meshes(model["root"])
            self.assertEqual(sum(m.indices.size for m in meshes), 15)
            self.assertEqual(next(m.material for m in meshes if m.name == "window"), 1)
            changed, = [m for m in meshes if m.material > 1]
            self.assertTrue(np.all(changed.vertices["pos"][changed.indices, 0] == 1))
            self.assertTrue(np.all(next(m for m in meshes if m.material == 0).vertices["pos"][:, 0] == -1))
            mat = model["materials"][changed.material]
            maps = {k: v for k, _, v in mat.maps}
            self.assertEqual(maps["txDiffuse"], "livery.dds")
            pixels = {k: v for k, _, v in model["textures"]}
            self.assertEqual(pixels["livery.dds"], b"alpha and decals")
            colour = np.array(Image.open(BytesIO(pixels[maps["txDetail"]])))
            np.testing.assert_allclose(colour.mean(axis=(0, 1))[:3], (24, 90, 217), atol=3)
            self.assertGreater(colour[:, :, 2].std(), 0)
        manifest = garage.appearance(self.ac, out["id"], "red")
        self.assertIn(BLUE, [m.get("coat") for m in manifest["materials"]])
        self.assertEqual(out, garage.install(self.ac, request))
        self.assertNotEqual(out["id"], garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [1])))["id"])

    def test_paint_and_aero_export_together_and_selected_colours_are_independent(self):
        req = paint_request(self.ac, self.root.name, (RED, [0]), (BLUE, [1])) | {"rear": "gt"}
        copy = self.root.parent / garage.install(self.ac, req)["id"]
        model = kn5.read(copy / "bmw_m3_e30.kn5")
        self.assertTrue(any("M2L_gt" in m.name for m in kn5.walk_meshes(model["root"])))
        coatings = garage.appearance(self.ac, copy.name, "red")["materials"]
        self.assertCountEqual([c["coat"] for c in coatings if "coat" in c], [RED, BLUE])
        shine = {c["coat"]["finish"]: dict((p[0], p[1]) for p in m.props)["ksSpecularEXP"]
                 for c, m in zip(coatings, model["materials"]) if "coat" in c}
        self.assertLess(shine["matte"], shine["metallic"])

    def test_paint_keeps_the_animated_shift_boot_byte_for_byte(self):
        path = self.root / "bmw_m3_e30.kn5"
        model = kn5.read(path)
        head = b"".join(kn5.header_bytes([(n, b) for n, _, b in model["textures"]], model["materials"]))
        tree = model["root"]
        boot = (struct.pack("<ii", 3, 4) + b"boot" + struct.pack("<i4Bi", 0, 1, 1, 1, 0, 1)
                + struct.pack("<i", 4) + b"bone" + np.eye(4, dtype="<f4").tobytes()
                + struct.pack("<i", 1) + bytes(44) + struct.pack("<8f", 1, 0, 0, 0, 0, -1, -1, -1)
                + struct.pack("<iiiff", 0, 1, 0, 0, 100))
        path.write_bytes(head + b"".join(kn5.node_bytes(tree, children=3))
                         + b"".join(b"".join(kn5.node_bytes(c)) for c in tree.children) + boot)
        out = garage.install(self.ac, paint_request(self.ac, self.root.name, (RED, [1])))
        changed = (self.root.parent / out["id"] / path.name).read_bytes()
        self.assertIn(boot, changed)
        self.assertNotEqual(path.read_bytes(), changed)

    def test_paint_only_car_does_not_need_an_e30_kit_or_e30_gear_ratios(self):
        custom = self.root.rename(self.root.parent / "other_car")
        (custom / "sfx/bmw_m3_e30.bank").rename(custom / "sfx/other_car.bank")
        (custom / "sfx/GUIDs.txt").write_text("{2} event:/cars/other_car/engine_ext\n")
        (custom / "data/drivetrain.ini").write_bytes(b"custom drivetrain")
        req = paint_request(self.ac, custom.name, (RED, [0, 1]))
        out = garage.install(self.ac, req)
        copy = custom.parent/out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(custom))
        self.assertIn("cars/"+copy.name+"/", (copy / "sfx/GUIDs.txt").read_text())
        self.assertEqual(json.loads((copy/"ui/ui_car.json").read_text(encoding="utf-8"))["parent"], custom.name)
        self.assertTrue((copy / "sfx" / (copy.name+".bank")).is_file())
        with self.assertRaises(ValueError):
            garage.install(self.ac, req | {"front": "race"})

    def test_bad_values_and_stale_or_overlapping_masks_cannot_publish(self):
        for coat, ids in ((RED | {"color": "../file"}, [0]), (RED | {"gloss": 101}, [0]),
                          (RED | {"metal": True}, [0]), (BLUE, [-1]), (BLUE, [2]), (BLUE, [0, 0])):
            with self.subTest(coat=coat, ids=ids), self.assertRaises(ValueError):
                garage.install(self.ac, paint_request(self.ac, self.root.name, (coat, ids)))
        bad = paint_request(self.ac, self.root.name, (RED, [0]))
        bad["paint"]["geometry"] += "stale"
        with self.assertRaises(ValueError):
            garage.install(self.ac, bad)
        self.assertEqual(list(self.root.parent.iterdir()), [self.root])


if __name__ == "__main__":
    unittest.main()
