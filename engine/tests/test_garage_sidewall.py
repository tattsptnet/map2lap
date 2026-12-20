"""Outer tyre markings travel with the wheel without changing the source rubber."""
import base64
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

RACE = dict(style="race", stripe="#FFBA12", ink="#FFFFFF", width=12, text="APEX", repeat=3, symbol="bolt")


def tyres(root):
    """Two rubber faces per wheel, mounted under opposite moving hubs."""
    material = kn5.Material("Wheel", "ksTyres", 0, 0, 0, [], [("txDiffuse", 0, "rubber.dds")])
    hubs = []
    for side, corner in ((1, "LF"), (-1, "RF")):
        matrix = np.eye(4)
        matrix[3, :3] = [side*.8, .3, 1]
        v = np.zeros(16, kn5.VERTEX)
        v["pos"] = [(s*.1, r*y, r*z) for s in (side, -side) for r in (.2, .3)
                    for y, z in ((1, 0), (0, 1), (-1, 0), (0, -1))]
        v["normal"][:8, 0], v["normal"][8:, 0] = side, -side
        indices = [offset+n for offset in (0, 8) for i in range(4)
                   for n in (i, i+4, (i+1)%4, (i+1)%4, i+4, (i+1)%4+4)]
        tyre = kn5.Node(2, "Tyre", 1, visible=1, vertices=v, indices=indices, bs_center=(0, 0, 0))
        hubs.append(kn5.Node(1, "WHEEL_"+corner, 1, matrix=matrix.ravel(), children=[tyre]))
    for path in root.glob("*.kn5"):
        kn5.write(path, [], [material], kn5.Node(1, "car", 1, matrix=np.eye(4).ravel(), children=hubs))


class SidewallTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ac = Path(tmp.name)
        self.root = make_e30(self.ac)
        tyres(self.root)
        url = garage.appearance(self.ac, self.root.name, "blue")["geometry"]
        self.request = dict(model=self.root.name, skin="blue", front="stock", rear="stock", final="stock",
                            paint=dict(geometry=url, layers=[], sidewalls={"LF": RACE}))

    def test_decals_only_preserve_rubber_follow_the_selected_wheel_and_face_outwards(self):
        raw, _ = garage.serve(self.ac, self.request["paint"]["geometry"])
        size, = struct.unpack_from("<I", raw)
        wheel = json.loads(raw[4:4+size])[0]["wheel"]
        self.assertEqual(wheel.get("sidewall", {}).get("inner"), 67)
        out = garage.install(self.ac, self.request)
        copy = self.root.parent/out["id"]
        self.assertEqual(garage.read_data(copy), garage.read_data(self.root))
        overlay = garage.appearance(self.ac, copy.name, "blue")["materials"][-1]
        self.assertEqual(overlay["cutoff"], .5)
        self.assertNotIn("kit", overlay)  # A kit material would render the transparent space as solid black.
        for path in copy.glob("*.kn5"):
            model = kn5.read(path)
            left, right = model["root"].children
            stock, marking = left.children
            self.assertEqual(len(right.children), 1)
            self.assertEqual(stock.material, 0)
            self.assertEqual(len(marking.indices), 24)
            self.assertTrue(np.all(marking.vertices["pos"][:, 0] > .1))
            self.assertEqual(model["materials"][marking.material].shader, "ksPerPixelAT")
            texture = Image.open(BytesIO(model["textures"][-1][2]))
            self.assertGreater(np.asarray(texture)[:, :, 3].max(), 0)
            self.assertEqual(texture.getpixel((texture.width//2, texture.height//2))[3], 0)
        self.assertEqual(garage.install(self.ac, self.request), out)
        self.request["paint"]["sidewalls"]["RF"] = RACE
        other = self.root.parent/garage.install(self.ac, self.request)["id"]
        self.assertNotEqual(other, copy)
        model = kn5.read(other/"bmw_m3_e30.kn5")
        l, r = [hub.children[1] for hub in model["root"].children]
        self.assertEqual(l.material, r.material)
        np.testing.assert_allclose(l.vertices["uv"][:, 0], 1-r.vertices["uv"][:, 0], atol=1e-6)
        np.testing.assert_allclose(l.vertices["uv"][:, 1], r.vertices["uv"][:, 1])

    def test_rubber_and_sidewall_survive_together(self):
        coat = dict(color="#2542AD", finish="matte", gloss=8, metal=0, flakes=0, clear=0)
        self.request["paint"]["layers"] = [dict(coat=coat, ids=[0, 1])]
        copy = self.root.parent/garage.install(self.ac, self.request)["id"]
        model = kn5.read(copy/"bmw_m3_e30.kn5")
        rubber, ink = model["root"].children[0].children
        self.assertNotEqual(rubber.material, 0)
        self.assertEqual(model["materials"][rubber.material].shader, "ksTyres")
        self.assertEqual(model["materials"][ink.material].shader, "ksPerPixelAT")

    def test_offset_wheel_pivot_uses_rubber_midplane(self):
        from app import garagesidewall
        material = kn5.Material("Wheel", "ksTyres", 0, 0, 0, [], [])
        v = np.array([[-.84, .2, 0], [-.84, .3, 0], [-.64, .2, 0], [-.64, .3, 0]])
        profiles = garagesidewall.profiles({("LF", False, 0): [(v, None, ())]}, {"LF": np.array([-.87, 0, 0])}, [material])
        self.assertAlmostEqual(profiles["LF"]["centre"], -.74)

    def test_repeated_symbols_start_at_the_top_and_stay_inside_the_sidewall(self):
        from app import garagesidewall
        for n in range(1, 5):
            design = RACE | dict(style="letters", repeat=n, text="", symbol="diamond")
            pixels = np.asarray(garagesidewall.artwork(design, 70))
            half = len(pixels)//2
            alpha = pixels[..., 3]
            for i in range(2*n):
                angle = np.pi*i/n
                ray = np.arange(half)
                hits = alpha[(half-ray*np.cos(angle)).astype(int), (half+ray*np.sin(angle)).astype(int)]
                self.assertEqual(bool(hits.any()), i%2 == 0)
                self.assertFalse(hits[:int(.7*half)].any())
                self.assertFalse(hits[int(.97*half):].any())

    def test_library_has_searchable_motifs_flags_and_credits_in_export(self):
        from app import garagedecals
        raw, mime = garage.serve(self.ac, "/api/garage/decals/catalogue")
        self.assertEqual(mime, "application/json")
        items = json.loads(raw)
        for group in ("Racing", "Speed", "Emblems", "Fantasy", "Shapes", "Flags"):
            self.assertGreaterEqual(sum(i["category"] == group for i in items.values()), 270 if group == "Flags" else 50)
        self.assertEqual(items["flag-at"]["name"], "Austria")
        self.assertEqual(items["game-checkered-flag"]["name"], "Checkered flag")
        for key in items:
            image = garagedecals.image(key)
            self.assertIsNotNone(image.getbbox(), key)
        a = RACE | dict(symbol="flag-at", text="", style="letters", repeat=1)
        b = RACE | dict(symbol="game-checkered-flag", symbolInk="#00FF00", rotation=45, symbolSize=130)
        self.request["paint"]["sidewalls"] = {"LF": a, "RF": b}
        copy = self.root.parent/garage.install(self.ac, self.request)["id"]
        credits = (copy/"map2lap_decals.txt").read_text(encoding="utf-8")
        self.assertIn("Checkered flag", credits)
        self.assertIn(items[b["symbol"]]["author"], credits)
        self.assertIn("Panayiotis Lipiridis", credits)
        model = kn5.read(copy/"bmw_m3_e30.kn5")
        textures = [np.asarray(Image.open(BytesIO(t[2])).convert("RGBA")) for t in model["textures"][-2:]]
        self.assertTrue(any(((img[...,0] > 170) & (img[...,1] < 80) & (img[...,3] > 128)).any() for img in textures))
        self.assertTrue(any(((img[...,0] < 60) & (img[...,1] > 180) & (img[...,3] > 128)).any() for img in textures))

    def test_letter_height_and_spacing_control_the_print_independently(self):
        from app import garagesidewall
        design = RACE | dict(style="letters", repeat=1, text="IIII", symbol="none")

        def dimensions(**change):
            data = garagesidewall.preview({"inner": 70, "design": design | change})
            y, x = np.where(np.asarray(Image.open(BytesIO(data)))[..., 3])
            return np.ptp(np.hypot(x-511.5, y-511.5)), np.ptp(x)

        height, width = dimensions()
        self.assertEqual(dimensions(letterHeight=100, letterSpacing=0), (height, width))
        self.assertGreater(dimensions(letterHeight=140)[0], height*1.35)
        self.assertLess(dimensions(letterHeight=60)[0], height*.65)
        self.assertLess(dimensions(letterSpacing=-10)[1], width)
        spaced, wider = dimensions(letterSpacing=30)
        self.assertAlmostEqual(spaced, height, delta=2)
        self.assertGreater(wider, width)
        self.request["paint"]["sidewalls"] = {"LF": design, "RF": design | dict(letterHeight=125, letterSpacing=30)}
        copy = self.root.parent/garage.install(self.ac, self.request)["id"]
        left, right = kn5.read(copy/"bmw_m3_e30.kn5")["root"].children
        self.assertNotEqual(left.children[1].material, right.children[1].material)

    def test_import_colour_size_rotation_and_position(self):
        from app import garagesidewall
        buf = BytesIO()
        Image.new("RGBA", (16,8), "#35CA77").save(buf, "PNG")
        design = RACE | dict(style="letters", text="", repeat=1, symbol="upload",
                             image="data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode())
        def render(**change):
            data = garagesidewall.preview({"inner": 70, "design": design | change})
            return np.asarray(Image.open(BytesIO(data)))
        small, large = render(symbolSize=60), render(symbolSize=140)
        self.assertLess(small[...,3].sum(), large[...,3].sum())
        self.assertTrue((small[small[...,3]>0, :3] == [53,202,119]).all())
        rotated = render(rotation=90, symbolInk="#112233")
        y, x = np.where(rotated[...,3])
        self.assertGreater(np.ptp(y), np.ptp(x))
        self.assertTrue((rotated[y,x,:3] == [17,34,51]).all())
        for pos, sign in (("before",-1), ("after",1), ("between",0)):
            img = render(text="TEST", position=pos)
            y,x = np.where(img[...,0] == 53)
            self.assertGreater(len(y), 0)
            self.assertEqual(y.mean()>512, sign==0)
            if sign:
                self.assertGreater(sign*(x.mean()-512), 0)
            self.assertTrue((img[...,0] == 255).any())

    def test_reject_bad_designs_and_missing_hubs(self):
        for edit in (dict(repeat=0), dict(repeat=5), dict(width=-1), dict(style="bad"), dict(ink="red"),
                     dict(text="too long"*12), dict(text="a\nb"), dict(symbol="file"), dict(symbol="game-unknown"),
                     dict(symbol="upload", image="data:image/png;base64,AAAA"), dict(symbol="upload"),
                     dict(letterHeight=151), dict(letterHeight=True), dict(letterSpacing=-11), dict(letterSpacing=51),
                     dict(symbolSize=0), dict(rotation=181), dict(symbolInk="red"), dict(position="bad")):
            self.request["paint"]["sidewalls"] = {"LF": RACE | edit}
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                garage.install(self.ac, self.request)
        for corner in ("LR", "none"):
            self.request["paint"]["sidewalls"] = {corner: RACE}
            with self.assertRaises(ValueError):
                garage.install(self.ac, self.request)


if __name__ == "__main__":
    unittest.main()
