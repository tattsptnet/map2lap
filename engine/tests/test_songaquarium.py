"""One continuous enclosure and water lighting for the full ocean lap."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from app import musictrack
from track import kn5, songmars, songpit, songscenery, songtrack


class AquariumTest(unittest.TestCase):
    def test_arch_is_one_closed_skin_with_flush_leds_and_collars(self):
        from collections import Counter
        from track import songstructures
        # A strip laid over a backing has open edges and competes for depth at distance.
        # Weld by position because a material boundary splits the GLB vertices.
        edges = Counter()
        for role in ("rib", "inlay", "guide", "clasp"):
            vertices, faces = songstructures._parts("aquarium")[role]
            for a, b, c in vertices["pos"][faces]:
                for start, end in ((a, b), (b, c), (c, a)):
                    edges[tuple(start), tuple(end)] += 1
        self.assertEqual(sum(v != 1 or edges[b, a] != 1 for (a, b), v in edges.items()), 0)

    def test_glass_starts_at_both_walls_and_follows_the_entire_pit_taper(self):
        from track import songaquarium
        angle = np.linspace(0., 2*np.pi, 721)
        mid = np.stack((225*np.cos(angle), 8*np.cos(3*angle), -225*np.sin(angle)), axis=1)
        bank = .10*np.sin(2*angle)
        across = np.stack((np.cos(angle)*np.cos(bank), np.sin(bank), -np.sin(angle)*np.cos(bank)), axis=1)
        edge = across*(8.75+3.75*np.cos(4*angle))[:, None]
        rows = np.stack((mid-edge, mid, mid+edge), axis=1)
        rows[-1] = rows[0]
        pit = songpit.PitLane(rows, True)
        walls = songscenery.field_edges(rows[:, 1], rows[:, 2]-rows[:, 1], pit.width(pit.deck.distance))
        materials, images, nodes = songaquarium.tube(*walls, 4)
        self.assertTrue(all(n.name.startswith("nocol_aquarium_") for n in nodes))
        self.assertTrue(any("rib" in n.name for n in nodes))
        glass = [n for n in nodes if n.name.startswith("nocol_aquarium_pane")]
        self.assertTrue(glass)
        m = materials[glass[0].material-4]
        self.assertTrue(m.blend)
        self.assertIn(m.maps[0][2], dict(images))
        for n in nodes:
            self.assertLessEqual(len(n.vertices), 65535)
            self.assertTrue(np.isfinite(n.vertices["pos"]).all())
            self.assertTrue(np.isfinite(n.vertices["uv"]).all())
            self.assertEqual(n.transparent, n.name.startswith("nocol_aquarium_pane"))
        points = np.vstack([n.vertices["pos"] for n in glass])
        found = set(map(tuple, points))
        for line in walls:
            self.assertTrue(all(tuple(p) in found for p in line.astype("f")))
        # The garage block and the hovering starting lights need a high, open roof.
        self.assertGreater((points[:, 1]-mid[:, 1].max()).max(), 18.)
        self.assertTrue(all(not n.name.startswith(("nocol_mars_wire", "nocol_mars_fence", "nocol_mars_banner"))
                            for n in songmars._furniture(pit, *walls, 0, submerged=True)))

    def test_playback_does_not_restore_space_or_partial_tunnels(self):
        self.assertEqual(songmars.planet("7"), "ocean")
        with tempfile.TemporaryDirectory() as temp:
            song = dict(song_id="7", energy=[.8]*60, window_dt=1, duration=60)
            path = songtrack.build_song(song, "Water", temp, kind="circuit")
            with ZipFile(path) as archive:
                archive.extractall(temp)
            folder = Path(temp, "content/tracks", path.stem)
            data = kn5.read(folder/(path.stem+".kn5"))
            names = [n.name for n in data["root"].children]
            self.assertIn("nocol_aquarium_pane", names)
            self.assertIn("1WALL_music_boundary_left", names)
            self.assertIn("1WALL_music_boundary_right", names)
            self.assertFalse(any(n.startswith(("1WALL_music_tunnel", "M2L_TURBINE_", "nocol_music_portal",
                                               "nocol_vault_", "M2L_GRANDSTAND", "nocol_music_sky")) for n in names))
            ext = folder/"extension"
            lighting = (ext/"ext_config.ini").read_text()
            self.assertEqual(lighting.count("[INCLUDE: common/conditions.ini]"), 1)
            self.assertIn(songscenery.BOX_LIGHTING, lighting)
            self.assertNotIn("music_lamp_glass", lighting)
            (ext/"map2lap_song.ogg").write_bytes(b"fixture audio")
            for file in ("map2lap_ocean.lua", "map2lap_ocean.hlsl", "map2lap_flurry.lua", "map2lap_sand.png"):
                self.assertTrue((ext/file).is_file(), file)
                if file.endswith(".lua"):
                    self.assertIn("SCRIPT="+file, lighting)
            self.assertTrue(any(n.startswith("nocol_ocean_passage_") for n in names))
            swim = ext/"map2lap_swim.lua"
            current = swim.read_bytes()
            swim.write_bytes(b"-- earlier swim script")
            for _ in range(2):
                musictrack.prepare_playback(folder, "7")
            self.assertEqual(swim.read_bytes(), current)
            config = (ext/"ext_config.ini").read_text()
            self.assertTrue(json.loads((ext/"map2lap_roadwear.json").read_text())["wet"])
            self.assertIn("map2lap_drips.lua", config)
            self.assertEqual(config.count("map2lap_swim.lua"), 1)
            paths = json.loads((ext/"map2lap_swim.json").read_text())
            self.assertEqual(set(paths), {n.name for n in data["root"].children
                                          if n.cls == 2 and data["materials"][n.material].name.startswith("music_ocean_swimmer_")})
            self.assertTrue(paths)
            self.assertTrue((ext/"map2lap_wet.hlsl").is_file())
            lights = np.array(json.loads((ext/"map2lap_wet.json").read_text()))
            self.assertTrue((lights[:, 5] > lights[:, 3]).all())
            self.assertEqual(next(p[1] for p in data["materials"][0].props if p[0]=="ksSpecularEXP"), 64.)
            drips = np.array(json.loads((ext/"map2lap_drips.json").read_text()))
            self.assertGreater(len(drips), 0)
            self.assertLess(len(drips), len(lights)/3)
            self.assertTrue((drips[:, 3] > 12.).all())
            self.assertNotIn("map2lap_moon", config)
            self.assertNotIn("map2lap_turbines", config)
            self.assertIn("map2lap_pitwall.lua", config)
            self.assertIn("map2lap_soundtrack.lua", config)
            for name in ("map2lap_nebula.jpg", "map2lap_orbit.kn5", "map2lap_planets.json",
                         "map2lap_moon.lua", "map2lap_forcefield.lua"):
                self.assertFalse((ext/name).exists(), name)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_condensation_falls_pauses_and_splashes_only_near_the_camera(self):
        host = r"""
local sim={cameraPosition={x=0,y=1,z=0}}
ac={getSim=function()return sim end}
function io.relative(s) return s end
function io.load(s) return s end
JSON={parse=function()return {{1,2,3,19.62,5,0,0,0},{800,2,3,19.62,5,0,0,0}} end}
function vec3()return {set=function(s,x,y,z)s.x,s.y,s.z=x,y,z end}end
local seen={}
local function noop()end
script={}
render={setDepthMode=noop,setBlendMode=noop,setCullMode=noop,DepthMode={},BlendMode={},CullMode={},
  shaderedQuad=function(p) seen[#seen+1]=(p.p1.y+p.p3.y)*.5 end}
dofile(arg[1])
local function frame(dt)
  script.frameBegin(dt,dt)
  script.draw3D()
end
frame(1)
assert(#seen==1 and math.abs(seen[1]-(2+19.62-4.905))<.01,'gravity')
sim.isPaused=true
frame(.4)
assert(#seen==2 and seen[2]==seen[1],'pause')
sim.isPaused=false
frame(1.1)
assert(#seen==3 and math.abs(seen[3]-2)<.05,'splash')
frame(1)
assert(#seen==3,'intermittent drip')
"""
        script = Path(__file__).resolve().parents[2]/"src/track/map2lap_drips.lua"
        result = subprocess.run(["luajit", "-", str(script)], text=True, input=host, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
