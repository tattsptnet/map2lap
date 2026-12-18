"""Overhead details on open sections of a song Highway."""
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import songfrontages, songpit, songscenery, songstructures


class OverheadTest(unittest.TestCase):
    def test_billboard_is_the_front_of_the_case_on_both_sides(self):
        model = songstructures._model("overhead")
        for instance in model.instances:
            name = model.document["nodes"][instance.node]["name"]
            if name not in ("market", "express"):
                continue
            parts = [model.primitives[i] for i in instance.primitives]
            signs = [p for p in parts if model.materials[p.material]["name"] == "neon"]
            case = np.vstack([p.positions[p.indices] for p in parts if model.materials[p.material]["name"] != "neon"])
            # Only the back of the lightbox should span the entire illuminated area.
            backs = case[(np.ptp(case[:, :, 0], axis=1) > 8) & (np.ptp(case[:, :, 1], axis=1) > 1)]
            for side in (-1, 1):
                with self.subTest(bridge=name, side=side):
                    # The advertisement is the wide, vertical neon panel above the road.
                    faces = np.vstack([p.positions[p.indices] for p in signs])
                    panels = faces[(np.ptp(faces[:, :, 0], axis=1) > 8) &
                                   (faces[:, :, 2]*side > 0).all(axis=1)]
                    self.assertEqual(len(panels), 2)
                    self.assertEqual(np.count_nonzero((backs[:, :, 2]*side > 0).all(axis=1)), 2)
                    for corner in np.unique(panels.reshape(-1, 3), axis=0):
                        # A detached decal over a solid front z-fights at the far end of the rise.
                        self.assertTrue(np.any(np.linalg.norm(case-corner, axis=2) < 1e-5),
                                        f"detached billboard corner {corner}")

    def test_authored_spans_have_clearance_and_lit_adverts_on_both_faces(self):
        model = songstructures._model("overhead")
        self.assertEqual(len(model.images), 1)
        names = set()
        for instance in model.instances:
            name = model.document["nodes"][instance.node]["name"]
            names.add(name)
            parts = [model.primitives[i] for i in instance.primitives]
            p = np.vstack([part.positions for part in parts])
            self.assertLess(len(p), 65536)
            self.assertGreaterEqual(p[:, 1].min(), 6.)
            np.testing.assert_allclose([p[:, 0].min(),p[:, 0].max()], [-8.,8.], atol=.15)
            if name in ("market", "express"):
                light = np.vstack([part.normals for part in parts if model.materials[part.material]["name"]=="neon"])
                for side in (-1, 1):
                    self.assertTrue(np.any(light[:, 2]*side > .99))
        self.assertEqual(names, {"market", "express", "bundle", "crossing"})

    def test_wires_and_walkways_follow_banked_walls_away_from_tunnels_and_pits(self):
        z = np.arange(0., 5201., 2.)
        mid = np.column_stack((38*np.sin(z/167), 4*np.cos(z/90), -z))
        right = np.column_stack((10+4*np.sin(z/142), 1.8*np.cos(z/91), 0*z))
        pit = songpit.PitLane(np.stack((mid-right, mid, mid+right), axis=1), True)
        distance = pit.deck.distance
        left, right = songscenery.field_edges(mid, right, pit.width(distance), None)
        analysis = dict(duration=100, window_dt=1., energy=[.03]*50+[.98]*50)
        shops = [dict(name="shop", width=6., depth=10.), dict(name="flat", width=15., depth=12., residential=True)]
        def arrange(seed):
            blocks = songfrontages.streets(left, right, pit, shops, seed, analysis, overhead=True)
            return [b for b in blocks if b.get("overhead")]
        spans = arrange(85)
        self.assertEqual(spans, arrange(85))
        self.assertNotEqual(spans, arrange(86))
        stations, tunnels = songstructures.tunnel_layout(pit.deck, True, pit, None)
        lamps = songstructures.sodium_stations((stations,tunnels))
        seen = set()
        for b in spans:
            variant = b["variant"].removeprefix("nocol_soi_")
            seen.add(variant)
            a, c = np.array(b["pos"])+np.array([[-8.],[8.]])*b["forward"]
            i = np.argmin(abs(z+b["pos"][2]))
            at = distance[i]
            self.assertGreater(abs(pit.offset(at)), pit.access_end)
            for first,last in tunnels:
                self.assertFalse(stations[first]-3. <= at <= stations[last]+3.)
            if variant=="bundle":
                self.assertGreater(np.linalg.norm(c-a), 7.)
                self.assertLess(np.linalg.norm(c-a), 25.)
            else:
                self.assertLess(a[0], left[i,0]-.85)
                self.assertGreater(c[0], right[i,0]+.85)
                self.assertGreaterEqual(np.min(abs(lamps-np.interp(-b["pos"][2], z, distance))), 1.999)
                # The attachment lies behind the wall. The height over each
                # edge of the road must still match the authored clearance.
                for wall in (left, right):
                    edge = np.interp(wall[i,0], [a[0],c[0]], [a[1],c[1]])
                    self.assertAlmostEqual(edge, wall[i,1], delta=.09)
        self.assertEqual(seen, {"bundle","crossing","express","market"})
