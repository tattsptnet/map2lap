"""Lava Circuits replace the vault by a basalt lava tube whose meshes the magma script animates."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songscenery, songstructures


def _road():
    """A gently banked 800 m straight with a widening deck. Pure."""
    d = np.arange(0., 801., 2.)
    mid = np.column_stack((0*d, 0*d, -d))
    right = np.array([.995, np.sqrt(1.-.995**2), 0.])
    edge = np.linspace(5., 12.5, len(d))[:, None]*right
    return np.stack((mid-edge, mid, mid+edge), axis=1).reshape(-1, 3), right


class LavaTubeTest(unittest.TestCase):
    def test_tube_replaces_the_vault_with_magma_named_meshes(self):
        road, _ = _road()
        mats, images, nodes = songscenery.scenery(road, 0, circuit=True, world="lava")[:3]
        names = {n.name for n in nodes}
        for role in ("liner", "cliff", "drip", "socket", "face_entry", "face_exit", "lip_entry", "lip_exit"):
            self.assertIn("nocol_lava_tube_"+role, names)
        # map2lap_magma.lua redraws every visible tube mesh: all match its name pattern.
        self.assertFalse(any(n.startswith("nocol_vault_lava") for n in names))
        self.assertIn("nocol_music_tunnel_lit_lamps", names)
        self.assertIn("1WALL_music_tunnel", names)
        sheets = dict(images)
        for sheet in ("tube", "rock", "drip"):
            self.assertIn(f"music_lavatube_{sheet}.png", sheets)

    def test_rock_never_reaches_inside_the_barrier_at_driving_height(self):
        # A car on the deck must meet the barrier first; the tube wall stands behind it.
        road, right = _road()
        nodes = songscenery.scenery(road, 0, circuit=True, world="lava")[2]
        centre = road.reshape(-1, 3, 3)[:, 1]
        half = np.linalg.norm(road.reshape(-1, 3, 3)[:, 2]-centre, axis=1)
        for node in nodes:
            if not node.name.startswith("1WALL_music_tunnel"):
                continue
            pos = node.vertices["pos"]
            at = np.clip(np.round(-pos[:, 2]/2.).astype(int), 0, len(centre)-1)
            offset = pos-centre[at]
            lateral = np.abs(offset @ right)
            height = offset @ np.cross(np.array([0., 0., -1.]), right)
            low = abs(height) < 4.
            barrier = half[at]+songscenery.SHOULDER_WIDTH
            self.assertTrue(np.all(lateral[low] >= barrier[low]-.05), node.name)

    def test_bays_weld_without_a_seam(self):
        # Rows at Y = 0 and Y = 18 m of the Blender bay are identical, so bent bays close up.
        verts, _ = songstructures._parts("lavatube")["liner"]
        pos = verts["pos"]
        front = pos[np.isclose(pos[:, 2], 0., atol=1e-3)]
        back = pos[np.isclose(pos[:, 2], -18., atol=1e-3)]
        self.assertEqual(len(front), len(back))
        order = np.lexsort((front[:, 1], front[:, 0])), np.lexsort((back[:, 1], back[:, 0]))
        np.testing.assert_allclose(front[order[0], :2], back[order[1], :2], atol=1e-3)


if __name__ == "__main__":
    unittest.main()
