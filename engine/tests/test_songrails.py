"""Modelled song guardrails stay on the shoulder and join the tunnel shell at its portals."""
import io
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import songpit, songpresets, songscenery


def positions(nodes, prefix):
    """All exported vertices of one family of meshes. Pure."""
    parts = [n.vertices["pos"] for n in nodes if n.name.startswith(prefix)]
    return np.concatenate(parts) if parts else np.empty((0, 3))


class SongRailsTest(unittest.TestCase):
    def test_merge_frames_have_one_unbroken_hologram_without_posts(self):
        d = np.arange(0., 201., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        for sign, side in ((-1, "left"), (1, "right")):
            edge = (6-sign*d[:, None]/100)*[1., 0., 0.]
            rows = np.stack((mid-edge, mid, mid+edge), axis=1)
            for preset in songpresets.PRESETS.values():
                mats, images, nodes = songscenery.scenery(rows.reshape(-1, 3), 0, base_lanes=3, preset=preset)
                rails = [n for n in nodes if n.name.startswith("nocol_music_merge_rail_"+side)]
                screens = [n for n in rails if n.transparent]
                self.assertEqual(len(screens), 1)
                screen = screens[0]
                material = mats[screen.material]
                self.assertTrue(material.blend and not screen.cast_shadows)
                tint = next(p[3] for p in material.props if p[0] == "ksEmissive")
                self.assertGreater(sign*(tint[2]-tint[0]), 0.)
                alpha = Image.open(io.BytesIO(dict(images)[material.maps[0][2]])).getchannel("A")
                low, high = alpha.getextrema()
                self.assertLess(low, 128)
                self.assertGreater(high, 200)
                np.testing.assert_allclose(np.ptp(screen.vertices["uv"], axis=0), [1., 1.])
                # The complete clear opening is occupied by a screen on every metre chord.
                pane = screen.vertices["pos"]
                np.testing.assert_allclose(np.unique(-pane[:, 2]), np.arange(201.))
                flat = pane[(-pane[:, 2] > 28.) & (-pane[:, 2] < 172.)]
                np.testing.assert_allclose([flat[:, 1].min(), flat[:, 1].max()], [.397, .665], atol=.002)
                for n in rails:
                    if n.transparent:
                        continue
                    faces = n.vertices["pos"][n.indices.reshape(-1, 3)]
                    y = faces[(faces[:, :, 2].min(axis=1) > -172.) & (faces[:, :, 2].max(axis=1) < -28.), :, 1]
                    self.assertTrue(((y.max(axis=1) <= .398) | (y.min(axis=1) >= .664)).all())
                    self.assertGreaterEqual(y.min(), .239)

    def test_merge_rails_join_the_actual_portals_and_leave_the_tunnel_clear(self):
        d = np.arange(0., 901., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        right = np.array([.96, .28, 0.])
        up = np.array([-.28, .96, 0.])
        # Centre each taper on a portal, between two road samples.
        from track import songstructures
        deck = songstructures.Deck(mid, np.tile(6*right, (len(d), 1)), songscenery.SHOULDER_WIDTH)
        stations, spans = songstructures.tunnel_layout(deck)
        entry, exit_at = stations[list(spans[0])]
        for sign, side in ((-1, "left"), (1, "right")):
            width = 6 - sign*2*(np.clip((d-entry+60)/120, 0, 1)-np.clip((d-exit_at+60)/120, 0, 1))
            edge = width[:, None]*right
            rows = np.stack((mid-edge, mid, mid+edge), axis=1)
            nodes = songscenery.scenery(rows.reshape(-1, 3), 0, base_lanes=3)[2]
            shell = positions(nodes, "1WALL_music_tunnel")
            start, end = -shell[:, 2].max(), -shell[:, 2].min()
            rail = positions(nodes, "nocol_music_merge_rail_"+side)
            self.assertGreater(len(rail), 0)
            self.assertFalse(((-rail[:, 2] > start+.001) & (-rail[:, 2] < end-.001)).any())
            # The frame follows the outside of the shoulder all the way to the portal.
            outside = songscenery.SHOULDER_WIDTH-songscenery.RIM_WIDTH
            across = sign*(rail @ right)-np.interp(-rail[:, 2], d, width)
            self.assertGreater(across.min(), outside-.4)
            self.assertLess(across.max(), outside)
            np.testing.assert_allclose([across.min(), across.max()], [1.372, 1.568], atol=.002)
            for at in (start, end):
                tip = rail[np.abs(-rail[:, 2]-at) < .001]
                self.assertGreater(len(tip), 0)
                self.assertGreater((tip @ up).max(), .8)
                # The tunnel's lower wall panel is 1.37–1.48 m beyond the painted edge.
                self.assertAlmostEqual((sign*(tip @ right)).min()-np.interp(at, d, width), 1.37, delta=.08)

    def test_a_change_just_before_the_portal_keeps_a_long_approach(self):
        d = np.arange(0., 901., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        # The first tunnel starts near 160 m, almost at the start of the widening.
        edge = (6+2*np.clip((d-158)/120, 0, 1))[:, None]*[1., 0., 0.]
        rows = np.stack((mid-edge, mid, mid+edge), axis=1)
        nodes = songscenery.scenery(rows.reshape(-1, 3), 0, base_lanes=3)[2]
        entrance = -positions(nodes, "1WALL_music_tunnel")[:, 2].max()
        rail = positions(nodes, "nocol_music_merge_rail_left")
        distance = entrance+rail[:, 2]
        self.assertAlmostEqual(distance.max(), 28., places=3)
        self.assertAlmostEqual(distance.min(), 0., places=3)
        self.assertLess(rail[distance > 14., 1].max(), .45)
        self.assertAlmostEqual(rail[distance < .01, 1].max(), .855, places=3)

    def test_pit_panels_stay_on_the_banked_shoulder_across_the_lap_seam(self):
        angle = np.linspace(0., 2*np.pi, 721)
        radial = np.column_stack((np.cos(angle), 0*angle, -np.sin(angle)))
        mid = 175*radial
        edge = 7.5*(.96*radial + [0., .28, 0.])
        rows = np.stack((mid-edge, mid, mid+edge), axis=1)
        pit = songpit.PitLane(rows, True)
        nodes = songscenery.scenery(rows.reshape(-1, 3), 0, circuit=True, pit=pit)[2]
        for name, sign in (("entry", -1), ("exit", 1)):
            rail = positions(nodes, "nocol_music_pit_rail_"+name)
            self.assertGreater(len(rail), 0)
            x, y, z = rail.T
            at = np.arctan2(-z, x)*pit.deck.distance[-1]/(2*np.pi)
            np.testing.assert_allclose([min(sign*at), max(sign*at)], [songpit.GARAGE_END, songpit.ACCESS_END], atol=.01)
            outward = np.hypot(x, z)-175
            shoulder = .96*outward+.28*y-7.5-pit.width(pit.station(at))
            outside = songscenery.SHOULDER_WIDTH-songscenery.RIM_WIDTH
            self.assertGreater(shoulder.min(), outside-.40)
            self.assertLess(shoulder.max(), outside+.01)
            np.testing.assert_allclose((-.28*outward+.96*y).max(), .855, atol=.01)

    def test_pit_rails_follow_the_outside_of_both_access_roads(self):
        d = np.arange(0., 1201., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        edge = np.array([6., 0., 0.])
        rows = np.stack((mid-edge, mid, mid+edge), axis=1)
        pit = songpit.PitLane(rows, False)
        for preset in songpresets.PRESETS.values():
            nodes = songscenery.scenery(rows.reshape(-1, 3), 0, pit=pit, preset=preset)[2]
            rail = positions(nodes, "nocol_music_pit_rail")
            self.assertGreater(len(rail), 0)
            for node in nodes:
                if node.name.startswith("nocol_music_pit_rail"):
                    a, b, c = node.vertices["pos"][node.indices.reshape(-1, 3)].transpose(1, 0, 2)
                    self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
            x = pit.offset(-rail[:, 2])
            for sign in (-1, 1):
                at = sign*x[sign*x > 0]
                self.assertAlmostEqual(at.min(), songpit.GARAGE_END, places=3)
                self.assertAlmostEqual(at.max(), songpit.ACCESS_END, places=3)
                top = rail[sign*x > 0, 1]
                for end, direction in ((songpit.GARAGE_END, 1), (songpit.ACCESS_END, -1)):
                    distance = direction*(at-end)
                    self.assertLess(top[distance < .5].max(), .01)
                    self.assertLess(top[distance < 14.].max(), .49)
                    self.assertGreater(top[distance < 14.].max(), .32)
                    self.assertAlmostEqual(top[(distance > 28.) & (distance < 32.)].max(), .855, places=3)
            shoulder = rail[:, 0]-6.-np.interp(-rail[:, 2], d, pit.width(d))
            outside = songscenery.SHOULDER_WIDTH-songscenery.RIM_WIDTH
            self.assertGreater(shoulder.min(), outside-.40)
            self.assertLess(shoulder.max(), outside)
            self.assertGreater(shoulder.max(), outside-.06)
            self.assertLess(np.ptp(shoulder), .5)


if __name__ == "__main__":
    unittest.main()
