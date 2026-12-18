"""Bangkok tunnel buildings fit the Highway's existing portal ribs."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import songscenery, songstructures


class UnderpassTest(unittest.TestCase):
    def test_only_highway_dresses_existing_tunnels(self):
        z = -np.arange(0., 1801., 2.)
        mid = np.column_stack((0*z, 0*z, z))
        side = np.array([7.5, 0., 0.])
        road = np.stack((mid-side, mid, mid+side), axis=1).reshape(-1, 3)
        mats, textures, highway = songscenery.scenery(road, 0, circuit=True, field=None)
        circuit = songscenery.scenery(road, 0, circuit=True)[2]
        prefix = "nocol_music_underpass_"
        self.assertTrue(any(n.name.startswith(prefix) for n in highway))
        self.assertFalse(any(n.name.startswith(prefix) for n in circuit))
        self.assertEqual(sum(name=="music_underpass.dds" for name, _ in textures), 1)
        self.assertTrue(any(m.name == "music_underpass_neon" for m in mats))
        for mesh in (n for n in highway if n.name.startswith(prefix)):
            self.assertLessEqual(len(mesh.vertices), 65535)
            self.assertTrue(np.isfinite(mesh.vertices["pos"]).all())
            self.assertFalse(mesh.cast_shadows)
        for nodes in (highway, circuit):
            walls = [n for n in nodes if n.name.startswith("1WALL_music_tunnel")]
            self.assertTrue(walls)
            if nodes is highway:
                original = {n.name:n for n in walls}
            else:
                for n in walls:
                    np.testing.assert_array_equal(n.vertices["pos"], original[n.name].vertices["pos"])

    def test_wings_and_roof_follow_every_bay_with_open_banked_bore(self):
        from track import songunderpass
        z = -np.arange(0., 600., 2.)
        mid = np.column_stack((0*z, 0*z, z))
        angle = np.deg2rad(15)*np.sin(z/74)
        width = 10+5*np.cos(z/88)
        side = np.column_stack((np.cos(angle), np.sin(angle), 0*z))*width[:, None]
        deck = songstructures.Deck(mid, side, songscenery.SHOULDER_WIDTH)
        stations = np.arange(0., 600., 18.)
        spans = [(1, 6), (11, 30)]
        nodes = songunderpass.build(deck, (stations, spans), 2)[2]
        self.assertEqual(songunderpass.build(deck, (stations, []), 2), ([], [], []))
        p = np.vstack([n.vertices["pos"] for n in nodes])
        road, right, up = deck.frame(-p[:, 2])
        local_x = ((p-road)*right).sum(1)
        local_y = ((p-road)*up).sum(1)
        w = np.interp(-p[:, 2], deck.distance, width)
        self.assertFalse(np.any((abs(local_x) <= w) & (local_y < 5.5) & (local_y > -.5)))
        for a,b in spans:
            for start in stations[a:b]:
                inside = (-p[:, 2] >= start-.01) & (-p[:, 2] <= start+18.01)
                bay = p[inside]
                self.assertGreater(bay[:, 1].max(), 14.)
                for sign in (-1, 1):
                    edge = bay[local_y[inside] < 5.]
                    self.assertGreater((edge[:, 0]*sign).max(), np.interp(start+9, deck.distance, width)+7.)
            for end in (stations[a], stations[b]):
                facade = p[abs(-p[:, 2]-end) < 5]
                self.assertGreater(facade[:, 1].max(), 29.)

    def test_last_shop_ends_close_to_the_wings(self):
        from track import songfrontages, songpit
        z = -np.arange(0., 2801., 2.)
        mid = np.column_stack((0*z, 0*z, z))
        side = np.array([7.5, 0., 0.])
        pit = songpit.PitLane(np.stack((mid-side, mid, mid+side), axis=1), True)
        stations, spans = songstructures.tunnel_layout(pit.deck, True, pit, None)
        left, right = mid-[9.3,0.,0.], mid+[9.3,0.,0.]
        analysis = dict(duration=120, window_dt=1., energy=[.8]*120)
        models = [dict(name="shop", width=5., depth=12.), dict(name="flat", width=5., depth=12., residential=True)]
        blocks = songfrontages.streets(left, right, pit, models, 85, analysis)
        a,b = spans[1]
        for sign in (-1, 1):
            at = np.array([-o["pos"][2] for o in blocks if o["pos"][0]*sign > 0])
            self.assertFalse(np.any((at > stations[a]-4.1) & (at < stations[b]+4.1)))
            for end in (stations[a], stations[b]):
                self.assertLess(np.min(abs(at-end))-2.5, 9.)

    def test_outer_columns_stop_below_the_level_walkway(self):
        from track import songunderpass
        z = -np.arange(0., 80., 2.)
        mid = np.column_stack((0*z, 0*z, z))
        bank = np.deg2rad(15.)
        for direction in (1, -1):
            side = np.array([np.cos(bank), direction*np.sin(bank), 0.])*15
            deck = songstructures.Deck(mid, mid+side, songscenery.SHOULDER_WIDTH)
            # At the outer corners an extension of the road bank would lift the pipe
            # supports through the walkway, several metres above the high edge.
            xyz = np.array([[20., 8.1, 0.], [20., 9., 0.], [-20., 8.1, 0.], [-20., 9., 0.]])
            points = songunderpass._fit(deck, xyz, 18., 36., 0)
            self.assertTrue(np.all(points[::2, 1] < points[1::2, 1]))
            self.assertAlmostEqual(points[1, 1], points[3, 1])

    def test_distinct_portals_and_roofs_keep_the_same_bore(self):
        from track import songunderpass
        z = -np.arange(0., 1400., 2.)
        mid = np.column_stack((0*z, 0*z, z))
        deck = songstructures.Deck(mid, mid+[6., 0., 0.], songscenery.SHOULDER_WIDTH)
        stations = np.arange(0., 1400., 18.)
        spans = [(1, 13), (22, 34), (43, 55)]
        nodes = songunderpass.build(deck, (stations, spans), 0)[2]
        sizes = {m.name:len(m.indices) for m in nodes}
        self.assertEqual(len({sizes[f"nocol_music_underpass_{i}_0_concrete"] for i in range(3)}), 3)
        roofs = [sizes[f"nocol_music_underpass_0_{i}_concrete"] for i in range(1,11)]
        self.assertGreaterEqual(len(set(roofs)), 3)
        self.assertFalse(any(a==b==c for a,b,c in zip(roofs, roofs[1:], roofs[2:])))
        for i in range(3):
            self.assertNotEqual(sizes[f"nocol_music_underpass_{i}_0_concrete"],
                                sizes[f"nocol_music_underpass_{i}_11_concrete"])
