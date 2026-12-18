"""Circuit landscapes, repeatable song choice and rock tunnels."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songlandscape, songmars, songscenery, songstructures


class PlanetTest(unittest.TestCase):
    def test_adjacent_panels_keep_their_own_artwork(self):
        verts, faces = songstructures._parts("mars")["protection"]
        points = np.stack((verts["pos"], verts["pos"]+[2., 0., 0.]))
        uv = np.stack((verts["uv"], verts["uv"]+[.25, 0.]))
        panel, = songlandscape.instances("panels", 0, points, uv, faces)
        np.testing.assert_allclose(panel.vertices["uv"], uv.reshape(-1, 2))

    def test_each_recording_keeps_its_planet(self):
        names = {songmars.planet(str(i)) for i in range(100)}
        self.assertEqual(names, {"desert", "ice", "lava", "jungle", "ocean", "alien"})
        self.assertEqual(songmars.planet("test"), "desert")
        self.assertEqual(songmars.planet("ice"), "ice")

    def test_modular_oil_works_keeps_the_collision_shell_and_signs(self):
        z = -np.arange(0., 1201., 2)
        mid = np.column_stack((0*z, -.02*z, z))
        bank = np.linspace(-.10, .10, len(z))
        right = np.stack((np.cos(bank), np.sin(bank), 0*z), axis=1)
        edge = right * np.linspace(7.5, 12.5, len(z))[:, None]
        deck = np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3)
        ordinary = songscenery.scenery(deck, 0, circuit=True)[2]
        materials, images, nodes = songscenery.scenery(deck, 0, circuit=True, world="desert")[:3]
        by_name = {n.name: n for n in nodes}
        self.assertTrue(any(n.name.startswith("1WALL_music_tunnel") for n in ordinary))
        for original in ordinary:
            if original.name.startswith(("1WALL_music_tunnel", "nocol_music_portal_sign")):
                new = by_name[original.name]
                np.testing.assert_array_equal(new.vertices["pos"], original.vertices["pos"])
                np.testing.assert_array_equal(new.indices, original.indices)
        for tag in ("arch", "flare", "gate"):
            self.assertTrue(any(n.startswith("nocol_oil_"+tag) for n in by_name), tag)
        self.assertFalse(any(n.name.startswith("nocol_oil_") for n in ordinary))
        self.assertFalse(any(n.startswith("nocol_canyon_") for n in by_name))
        self.assertIn("music_oxide.png", dict(images))
        self.assertNotIn("nocol_music_portal_housing", by_name)
        self.assertNotIn("music_tunnel.png", dict(images))
        for node in nodes:
            if not node.name.startswith("nocol_oil_"):
                continue
            self.assertLessEqual(len(node.vertices), 65535)
            p = node.vertices["pos"]
            self.assertTrue(np.isfinite(p).all())
            angle = np.interp(-p[:, 2], -z, bank)
            x = np.abs(np.cos(angle)*p[:, 0]+np.sin(angle)*(p[:, 1]+.02*p[:, 2]))
            height = -np.sin(angle)*p[:, 0]+np.cos(angle)*(p[:, 1]+.02*p[:, 2])
            width = np.interp(-p[:, 2], -z, np.linalg.norm(edge, axis=1))
            self.assertFalse(((x < width) & (height < 5.)).any(), node.name)
            self.assertTrue(node.renderable)
            self.assertLess(node.material, len(materials))
