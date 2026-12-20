"""Circuit tunnel kits, rotating assemblies and the common collision surface."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from scenery import lamps
from track import songmars, songscenery, songstructures


class VaultTest(unittest.TestCase):
    def test_original_ceiling_lights_and_luminous_strips_in_every_vault(self):
        for world, tint in songscenery.VAULT_LIGHTS.items():
            with self.subTest(world=world):
                colour = ", ".join(map(str, tint))
                expected = lamps.config(["music_lamp_glass"], colour=colour, spot=150, range_m=27)
                self.assertEqual(songscenery.tunnel_lighting(world), expected)
                mats, images, roles = [], [], {}
                songscenery._vault_paint(world, 0, mats, images, roles)
                if world in ("ice", "lava"):
                    # Glacier caves and lava tubes replace the vault (test_songlavatube).
                    self.assertIn("liner", roles)
                    self.assertIn("cliff", roles)
                    continue
                if world == "desert":
                    expected = (3.4, 1.28, .18)
                    strip = mats[roles["amber"]]
                else:
                    surfaces = songstructures._model("vault_"+world).materials
                    glow = next(m for m in surfaces if m["name"] == "glow")
                    expected = np.array(glow["pbrMetallicRoughness"]["baseColorFactor"][:3])*2.45
                    strip = mats[roles["glow"]]
                self.assertEqual(strip.maps[0][2], "music_light.png")
                np.testing.assert_allclose(next(p[3] for p in strip.props if p[0] == "ksEmissive"), expected)
        self.assertEqual(songscenery.tunnel_lighting(None), songscenery.LIGHTING)
        self.assertEqual(songscenery.tunnel_lighting("ocean"), "")

    def test_fan_and_ribs_keep_their_colour_under_white_headlights(self):
        for world in songscenery.VAULT_LIGHTS:
            with self.subTest(world=world):
                mats, images, roles = [], [], {}
                songscenery._vault_paint(world, 0, mats, images, roles)
                finishes = ("arch", "trim", "liner")
                if world == "desert":
                    finishes = ("arch", "bronze")
                for role in (("liner",) if world in ("ice", "lava") else finishes):
                    material = mats[roles[role]]
                    props = {key: value for key, value, *_ in material.props}
                    self.assertLessEqual(props["ksSpecular"], .04)
                    self.assertLessEqual(props["ksDiffuse"], .15)
                    if role != "liner":
                        sheet = material.maps[0][2]
                        with Image.open(io.BytesIO(dict(images)[sheet])) as image:
                            rgb = np.asarray(image).mean(axis=(0, 1))
                            self.assertLess(rgb.max(), 160)
                            self.assertGreater(np.ptp(rgb), .1*rgb.max())

    def test_six_rotors_have_different_blades_and_clear_the_duct(self):
        blades = set()
        for world in songmars.LANDSCAPES.keys() - {"alpine"}:     # (a mountain pass under the open sky, without vaults)
            parts = songstructures._parts("vault_"+world)
            self.assertTrue({"fan_case", "fan_rim", "fan_rotor", "fan_tip", "fan_light"} <= set(parts))
            for role in ("fan_rotor", "fan_tip"):
                pos = parts[role][0]["pos"]
                radius = np.hypot(pos[:, 0], pos[:, 1]-6.43).max()
                self.assertLess(radius, .67)
                self.assertGreater(radius, .53)
            blades.add(len(parts["fan_rotor"][1]))
            if world != "desert":
                self.assertLessEqual(sum(len(f) for v, f in parts.values()), 40000)
        self.assertEqual(len(blades), 6)

    def test_banked_desert_works_keep_the_wall_signs_and_fans(self):
        d = np.arange(0., 801., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        right = np.array([.995, np.sqrt(1.-.995**2), 0.])
        edge = np.linspace(5., 12.5, len(d))[:, None]*right
        road = np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3)
        ordinary = songscenery.scenery(road, 0, circuit=True)[2]
        world = "desert"
        mats, images, nodes = songscenery.scenery(road, 0, circuit=True, world=world)[:3]
        by_name = {n.name: n for n in nodes}
        for original in ordinary:
            if original.name.startswith(("1WALL_music_tunnel", "nocol_music_portal_sign")):
                new = by_name[original.name]
                np.testing.assert_array_equal(new.vertices["pos"], original.vertices["pos"])
                np.testing.assert_array_equal(new.indices, original.indices)
        self.assertIn("nocol_music_tunnel_lit_lamps", by_name)
        self.assertNotIn("nocol_music_tunnel", by_name)
        self.assertNotIn("music_tunnel.png", dict(images))
        fan = by_name["M2L_TURBINE_0"]
        rotor, = [c for c in fan.children if c.name == "M2L_ROTOR_0"]
        self.assertEqual(len(rotor.children), 2)
        self.assertTrue(all(c.name.endswith(("fan_rotor", "fan_tip")) for c in rotor.children))
        self.assertTrue(any(c.name.endswith("fan_case") for c in fan.children))

    def test_glacier_bore_follows_both_walls_without_moving_the_road(self):
        d = np.arange(0., 801., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        right = np.array([.995, np.sqrt(1.-.995**2), 0.])
        half = np.linspace(4., 15., len(d))
        edge = half[:, None]*right
        road = np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3)
        field = np.column_stack((7.+2.*np.sin(d/75), 12.+0*d))
        args = dict(circuit=True, field=field)
        _, old, stock = songscenery.scenery(road, 0, **args)
        mats, images, nodes = songscenery.scenery(road, 0, world="ice", **args)
        self.assertNotEqual(dict(images)["music_portals.png"], dict(old)["music_portals.png"])
        parts = {n.name:n for n in nodes}
        self.assertIn("nocol_music_tunnel_lit_lamps", parts)
        fan = parts["M2L_TURBINE_0"]
        mounts = np.array([parts[f"M2L_TURBINE_{i}"].matrix[12:15] for i in range(4)]).reshape(2, 2, 3)
        np.testing.assert_allclose(mounts[:, 0, 2], mounts[:, 1, 2])
        np.testing.assert_allclose(mounts.mean(axis=1)[:, :2], 0., atol=1e-6)
        gap = (mounts[:, 1]-mounts[:, 0])@right
        self.assertGreater(gap[0], 9.)
        self.assertGreater(gap[1], gap[0])
        self.assertIn("nocol_music_fan_0_grille", [n.name for n in fan.children])
        rotor = next(n for n in fan.children if n.name == "M2L_ROTOR_0")
        blades = next(n for n in rotor.children if n.name.endswith("_fan_rotor"))
        self.assertLessEqual(np.linalg.norm(blades.vertices["pos"][:, :2], axis=1).max(), .76)
        for tag in ("socket", "trim"):
            self.assertIn("nocol_glacier_"+tag, parts)
        self.assertNotIn("nocol_glacier_mast", parts)
        self.assertNotIn("lens", songstructures._parts("glacier"))
        for n in stock:
            if n.name.startswith(("1ROAD_", "1WALL_music_boundary", "nocol_music_portal_sign")):
                np.testing.assert_array_equal(n.vertices["pos"], parts[n.name].vertices["pos"])
        for key in ("1WALL_music_tunnel", "nocol_glacier_liner", "nocol_glacier_face_entry"):
            self.assertIn(key, parts)
            p = np.concatenate([n.vertices["pos"] for n in nodes if n.name.startswith(key)])
            h = p @ [-right[1], right[0], 0.]
            for side, sign in enumerate((-1, 1)):
                x = sign*(p@right)
                gap = x-np.interp(-p[:, 2], d, half+1.8+field[:, side])
                low = (x>0) & (h<2.)
                self.assertGreaterEqual(gap[low].min(), -.02, key)
                self.assertLess(gap[low].min(), 1.6, key)
        self.assertEqual(len(songstructures._model("glacier").images), 1)
        self.assertLess(sum(len(f) for v, f in songstructures._parts("glacier").values()), 20000)
