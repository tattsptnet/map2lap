"""Lava tunnel shoulders and the two populations of floating rocks."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import kn5, songlava, songmars, songorbit, songpit, songscenery, songstructures


def slope():
    """A straight with changing lane count, grade and bank. Pure."""
    d = np.arange(0., 1301., 2.)
    mid = np.column_stack((0*d, .05*d, -d))
    bank = .1*np.cos(d/120.)
    edge = (8.75+3.75*np.cos(d/90.))[:, None]*np.column_stack((np.cos(bank), np.sin(bank), 0*d))
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), True)
    return pit, songscenery.field_edges(mid, edge, pit.width(d))


class RiftTest(unittest.TestCase):
    def test_both_ends_flare_into_the_hills_clear_of_the_portal_and_road(self):
        pit, _ = slope()
        deck = pit.deck
        x, z, y, _ = songmars.terrain(deck, "slope")
        nodes = songlava.mantle(pit, x, z, y, "slope", 7)
        self.assertTrue(nodes)
        self.assertTrue(all(n.name.startswith("nocol_lava_mantle") and n.material == 7 for n in nodes))
        self.assertTrue(all(len(n.vertices) <= 65535 for n in nodes))
        p = np.concatenate([n.vertices["pos"] for n in nodes])
        self.assertTrue(np.isfinite(p).all())
        st, spans = songstructures.tunnel_layout(deck, True, pit)
        d = np.interp(-p[:, 2], -deck.centre[:, 2], deck.distance)
        axis, right, up = deck.frame(d)
        side = abs(((p-axis)*right).sum(axis=1))
        height = ((p-axis)*up).sum(axis=1)
        rim = np.interp(d, deck.distance, deck.width)+songscenery.SHOULDER_WIDTH
        self.assertFalse(((side < rim+.5) & (height < 8.)).any())
        for a, b in spans:
            for at, sign in ((st[a], 1), (st[b], -1)):
                ahead = (at-d)*sign
                self.assertTrue(((ahead > 3.) & (side < rim) & (height > 9.)).any())
                for direction in (-1, 1):
                    outer = (ahead > 10.) & (direction*p[:, 0] > rim+15.)
                    self.assertTrue(outer.any())
                    foot = p[outer]
                    i, j = np.searchsorted(x, foot[:, 0]), np.searchsorted(z, foot[:, 2])
                    self.assertTrue((foot[:, 1] < y[j, i]).any())

    @patch.object(songorbit, "_panorama", lambda song: b"sky")
    def test_only_space_has_dust_even_when_driving_a_loop(self):
        pit, walls = slope()
        analysis = dict(energy=[.7]*90, window_dt=1., duration=90.)
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            for kind in ("route", "circuit"):
                for design in ("space", "city", "desert"):
                    songorbit.write(ext, "rift", pit, songscenery.FIELD, *walls, analysis, kind,
                                    "technical" if kind == "circuit" else "100", design=design)
                    sky = json.loads((ext/"map2lap_orbit.json").read_text())
                    self.assertEqual(bool(sky["clouds"]), design == "space")

    @patch.object(songorbit, "_panorama", lambda song: b"sky")
    def test_ice_has_landmarks_but_no_orbiting_or_roadside_rocks(self):
        pit, walls = slope()
        analysis = dict(energy=[.7]*90, window_dt=1., duration=90.)
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            songorbit.write(ext, "rift", pit, 12., *walls, analysis, "route", "100", design="ice")
            sky = json.loads((ext/"map2lap_orbit.json").read_text())
            self.assertEqual({o[0] for o in sky["objects"]}, {"station", "monolith"})
            self.assertFalse((ext/"map2lap_rocks.dds").exists())

    @patch.object(songorbit, "_panorama", lambda song: b"sky")
    def test_each_debris_sky_has_three_unique_rocks_and_preserves_positions(self):
        pit, walls = slope()
        analysis = dict(energy=[.7]*90, window_dt=1., duration=90.)
        surfaces = set()
        shapes = set()
        themes = ["highway", "route"] + [w for w in songmars.LANDSCAPES if w not in ("ice", "ocean", "alpine")]
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            for theme in themes:
                with self.subTest(theme=theme):
                    kind, setting = ("route", "100") if theme in ("route", "highway") else ("circuit", "technical")
                    design = {"route": "space", "highway": "city"}.get(theme, theme)
                    songorbit.write(ext, "rift", pit, songscenery.FIELD, *walls, analysis, kind, setting, design=design)
                    sky = json.loads((ext/"map2lap_orbit.json").read_text())
                    self.assertEqual(sky["rocks"], theme)
                    self.assertEqual(bool(sky["clouds"]), design == "space")
                    self.assertEqual(sky["design"], design)
                    library = kn5.read(ext/"map2lap_orbit.kn5")["root"]
                    props = {n.name: n.vertices for n in library.children if "rock" not in n.name}
                    # Compare names, centres, scales and yaw. Roots and fungi must stay upright.
                    positions = [obj[:6] for obj in sky["objects"]]
                    if theme == "highway":
                        reference = props
                        belt = positions
                    # City leaves the near strip for buildings. The belt is common to all.
                    self.assertEqual(positions[:len(belt)], belt)
                    if theme == "lava":
                        placements = positions
                        self.assertGreater(len(placements), len(belt))
                    if kind == "circuit":
                        self.assertEqual(positions, placements)
                    if theme in ("jungle", "alien"):
                        angles = [abs(obj[6]) for obj in sky["objects"] if obj[0].startswith("rock")]
                        self.assertLess(max(angles), np.pi/10)
                    for name, vertices in props.items():
                        np.testing.assert_array_equal(reference[name], vertices)
                    for n in library.children:
                        if n.name in props:
                            continue
                        vertices = n.vertices
                        self.assertLessEqual(np.linalg.norm(vertices["pos"], axis=1).max(), .50001)
                        self.assertTrue(((vertices["uv"] >= 0) & (vertices["uv"] <= 1)).all())
                        shapes.add(vertices["pos"].tobytes())
                    surface = ext/"map2lap_rocks.dds"
                    surfaces.add(surface.read_bytes())
                    with Image.open(surface) as tex:
                        if theme == "lava":
                            red, _, blue = np.asarray(tex.convert("RGB")).transpose(2, 0, 1)
                            self.assertGreater(((red > 225) & (blue < 110)).mean(), .02)
                            self.assertGreater((red < 85).mean(), .4)
        self.assertEqual(len(shapes), len(themes)*3)
        self.assertEqual(len(surfaces), len(themes))
