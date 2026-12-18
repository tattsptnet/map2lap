"""Non-colliding scenery between the shoulders and the walls of installed Routes."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import kn5, songpit, songscenery, songstructures


def banked(length=6000):
    """Straight test road with a rise, bank and unequal runoff widths. Pure."""
    d = np.arange(0., length+1., 2.)
    mid = np.column_stack((0*d, .08*d, -d))
    edge = np.broadcast_to([4., .4, .032], mid.shape)
    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
    sides = songscenery.field_edges(mid, edge, pit.width(pit.deck.distance), (7., 12.))
    return pit, sides


class RunoffTest(unittest.TestCase):
    def test_packed_library_keeps_classes_variants_and_glow_only_props(self):
        parts = songstructures._parts("runoff")
        model = songstructures._model("runoff")
        self.assertEqual(len(model.images), 2)
        self.assertEqual(set(parts), {m["name"] for m in model.materials})
        roles = {r.removesuffix("_glow") for r in parts}
        self.assertEqual(len(roles), 166)
        self.assertIn("desert_cactus_4", roles)
        self.assertEqual(roles-set(parts), {f"{base}_{i}" for base in ("lava_ember", "alien_shards") for i in (1, 2, 3)})
        for m in model.materials:
            role = m["name"]
            self.assertIn(m["extras"]["runoff"], ("flat", "wall", "fly"))
            if m["extras"]["runoff"] == "flat":
                self.assertLessEqual(parts[role][0]["pos"][:, 1].max(), .120001, role)

    def test_ocean_models_share_a_marine_atlas_and_leave_room_under_the_glass(self):
        types = {"flat": ("stars", "scallops", "rope"), "wall": ("coral", "sponges", "anemone"),
                 "fly": ("buoy", "float", "tank")}
        parts = songstructures._parts("runoff")
        meta = {m["name"]: m["extras"] for m in songstructures._model("runoff").materials}
        atlas = set()
        for kind, names in types.items():
            for name in names:
                for i in range(1, 4):
                    role = f"ocean_{name}_{i}"
                    self.assertIn(role, parts)
                    self.assertEqual(meta[role]["runoff"], kind)
                    verts, faces = parts[role]
                    self.assertLessEqual(len(verts), 65535)
                    self.assertTrue(np.isfinite(verts["pos"]).all())
                    self.assertLess(verts["pos"][:, 1].min(), .02)
                    if kind == "wall":
                        self.assertLess(np.linalg.norm(verts["pos"][:, (0, 2)], axis=1).max(), 1.)
                    atlas.add(songstructures.diffuse_texture("runoff", role, "")[1])
        self.assertEqual(len(atlas), 1)
        self.assertNotIn(songstructures.diffuse_texture("runoff", "desert_cone_1", "")[1], atlas)

    def test_ocean_route_keeps_the_glass_and_streams_props_without_themed_barriers(self):
        from app import musictrack
        from track import songtrack
        with tempfile.TemporaryDirectory() as temp:
            song = dict(energy=[.55]*12, duration=12., window_dt=1., song_id="test")
            archive = songtrack.build_song(song, "Glass", temp, kind="route", design="ocean")
            folder, _ = musictrack.unpack(archive, temp)
            ext = folder/"extension"
            config = (ext/"ext_config.ini").read_bytes()
            self.assertIn(b"SCRIPT=map2lap_ocean.lua", config)
            self.assertNotIn(b"SCRIPT=map2lap_barriers.lua", config)
            self.assertEqual(config.count(b"SCRIPT=map2lap_runoff.lua"), 1)
            plan = json.loads((ext/"map2lap_runoff.json").read_bytes())
            self.assertTrue(plan and all(r[0].startswith("ocean_") for r in plan))

    def test_banked_placements_and_world_library(self):
        from track import songrunoff
        pit, sides = banked()
        deck = pit.deck
        meta = {m["name"].removesuffix("_glow"): m["extras"] for m in songstructures._model("runoff").materials}
        for world in ("jungle", "desert", "ice", "lava", "alien", "ocean"):
            with self.subTest(world=world), tempfile.TemporaryDirectory() as temp:
                ext = Path(temp)
                songrunoff.write(ext, pit, *sides, "song", world)
                bank = kn5.read(ext/"map2lap_runoff.kn5")
                roles = {r for r in songstructures._parts("runoff") if r.startswith(world+"_")}
                self.assertCountEqual([n.name for n in bank["root"].children],
                                      ["nocol_runoff_"+(r if r.endswith("_glow") else r+"_body") for r in roles])
                self.assertEqual([t[0] for t in bank["textures"]], ["music_runoff.png"])
                for node in bank["root"].children:
                    material = bank["materials"][node.material]
                    glow = next(p[3] for p in material.props if p[0] == "ksEmissive")
                    self.assertEqual(min(glow)>1., node.name.endswith("_glow"))
                plan = json.loads((ext/"map2lap_runoff.json").read_bytes())
                seen = set()
                for role, x, y, z, *axes in plan:
                    self.assertTrue(role.startswith(world+"_"))
                    kind = meta[role]["runoff"]
                    sign = np.sign(x)
                    seen.add((sign, kind))
                    at = np.dot([x, y, z], deck.centre[1]/deck.distance[1])
                    self.assertGreater(abs(pit.offset(at)), pit.access_end)
                    mid, right, up = deck.frame(at)
                    offset = [x, y, z]-mid
                    self.assertAlmostEqual(offset@up, 0., places=4)
                    across = sign*(offset@right)-deck.width[0]-songscenery.SHOULDER_WIDTH
                    width = 7. if sign < 0 else 12.
                    if kind == "wall":
                        self.assertTrue(0 < width-across <= 1.000001)  # Positions round to micrometres.
                    elif kind == "flat":
                        self.assertAlmostEqual(across, width/2, places=4)
                    else:
                        self.assertTrue(width/2 < across < width-1.)
                    self.assertEqual(len(axes), 8 if kind == "fly" else 6)
                    np.testing.assert_allclose(axes[:3], up, atol=1e-5)
                    look = np.array(axes[3:6])
                    self.assertAlmostEqual(look@up, 0., places=5)
                    self.assertAlmostEqual(np.linalg.norm(look), 1., places=5)
                    if meta[role]["made"]:
                        np.testing.assert_allclose(look, sign*right, atol=1e-5)
                self.assertEqual(seen, {(s, k) for s in (-1, 1) for k in ("flat", "fly", "wall")})

    def test_repeatable_and_no_flying_props_when_there_is_no_room(self):
        from track import songrunoff
        pit, (left, right) = banked(1800)
        deck = pit.deck
        narrow = deck.centre-(deck.width+songscenery.SHOULDER_WIDTH+1.5)[:, None]*deck.right
        def plan(seed):
            return songrunoff.placements(pit, narrow, right, seed, "desert")
        rows = plan("a")
        self.assertEqual(rows, plan("a"))
        self.assertNotEqual(rows, plan("b"))
        self.assertFalse(any(len(p)>10 and p[1]<0 for p in rows))
        self.assertTrue(any(len(p)>10 and p[1]>0 for p in rows))

    def test_thin_oil_follows_the_gravel_as_the_bank_changes(self):
        from track import songrunoff
        d = np.arange(0., 600., 2.)
        mid = np.column_stack((0*d, 0*d, -d))
        bank = .1*np.sin(d/40.)
        edge = 4*np.column_stack((np.cos(bank), np.sin(bank), 0*d))
        pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
        rim = songscenery.field_edges(mid, edge)[1]
        gravel = (songscenery.runoff_edge(pit, 1)+rim)/2
        props = [("desert_oil_1", ("flat", False, 1., .005))]
        for _, x, y, z, *axes in songrunoff._side(pit, rim, 1, props, np.random.default_rng(42)):
            i = round(-z/2)
            np.testing.assert_allclose([x, y, z], gravel[i], atol=1e-6)
            tangent = gravel[i+1]-gravel[i-1]
            self.assertAlmostEqual(tangent@axes[:3], 0., places=5)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_stream_and_hit(self):
        subprocess.run(["luajit", str(Path(__file__).with_name("songrunoff.lua")),
                        str(ROOT/"src/track/map2lap_runoff.lua")], check=True)
