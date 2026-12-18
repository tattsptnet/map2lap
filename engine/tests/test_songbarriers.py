"""Themed barriers on installed song Routes."""
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from track import songstructures


KINDS = {"jungle": ("fence", "wall"), "desert": ("adobe", "drums"), "ice": ("bank", "fence"),
         "lava": ("basalt", "shield"), "alien": ("growth", "crystals")}


class BarrierTest(unittest.TestCase):
    def test_library_has_one_atlas_and_no_gallery_or_roadside_overhang(self):
        parts = songstructures._parts("barriers")
        roles = {f"{world}_{kind}_{part}" for world, kinds in KINDS.items() for kind in kinds
                 for part in ("1", "2", "3", "cap")}
        self.assertEqual(set(parts), roles | {r+"_glow" for r in roles if r.startswith(("lava_", "alien_"))})
        self.assertEqual(len(songstructures._model("barriers").images), 1)
        for role, (verts, faces) in parts.items():
            self.assertGreater(len(faces), 0)
            self.assertGreaterEqual(verts["pos"][:, 2].min(), -1e-5, role)

    def test_seeded_changes_clear_the_pit_and_leave_two_complete_runs_even_on_a_jingle(self):
        from track import songbarriers, songpit
        for length in (1270., 5483.):
            d = np.linspace(0., length, int(length)+1)
            mid = np.column_stack((0*d, 0*d, -d))
            edge = np.array([4., 0., 0.])
            pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
            for seed in range(12):
                runs = songbarriers._sections(pit, seed)
                self.assertEqual(runs, songbarriers._sections(pit, seed))
                self.assertNotEqual(runs, songbarriers._sections(pit, seed+1))
                self.assertEqual({kind for _, _, kind in runs}, {0, 1})
                self.assertEqual((runs[0][0], runs[-1][1]), (0., length))
                for start, end, kind in runs:
                    self.assertTrue(300 <= end-start <= 1000)
                for (_, end, kind), (start, _, other) in zip(runs, runs[1:]):
                    self.assertEqual(end, start)
                    self.assertNotEqual(kind, other)
                    self.assertGreater(abs(pit.offset(start)), pit.access_end+1.4)

    def test_one_copy_per_role_and_only_placements_grow_with_length(self):
        from track import kn5, songbarriers, songpit, songscenery
        for world, kinds in KINDS.items():
            with self.subTest(world=world), tempfile.TemporaryDirectory() as temp:
                ext = Path(temp)
                sizes = []
                for length in (1270., 5480.):
                    d = np.arange(0., length+1., 2.)
                    mid = np.column_stack((0*d, 0*d, -d))
                    edge = np.broadcast_to([4., 0., 0.], mid.shape)
                    pit = songpit.PitLane(np.stack((mid-edge, mid, mid+edge), axis=1), False)
                    sides = songscenery.field_edges(mid, edge, pit.width(d))
                    songbarriers.write(ext, pit, *sides, "track", world)
                    bank = ext/"map2lap_barriers.kn5"
                    sizes.append(bank.stat().st_size)
                    plan = json.loads((ext/"map2lap_barriers.json").read_bytes())
                    self.assertGreater(len(plan), length/4)
                    self.assertLess(len(plan), length/2)
                    for sign in (-1, 1):
                        side = [p for p in plan if sign*p[1][1] > 0]
                        self.assertEqual({p[0] for p in side}, {f"{world}_{kind}_{part}" for kind in kinds
                                         for part in ("1", "2", "3", "cap")})
                        self.assertTrue(any(len(p) == 3 for p in side))
                        self.assertAlmostEqual(max(-r[3] for p in side for r in p[1:]), length, delta=.25)
                self.assertEqual(sizes[0], sizes[1])
                model = kn5.read(bank)
                self.assertEqual([name for name, _, _ in model["textures"]], ["music_barriers.png"])
                roles = {r for r in songstructures._parts("barriers") if r.startswith(world+"_")}
                self.assertCountEqual([n.name for n in model["root"].children],
                                      ["nocol_barrier_"+(r if r.endswith("_glow") else r+"_body") for r in roles])
                for n in model["root"].children:
                    self.assertLessEqual(len(n.vertices), 65535)
                    mat = model["materials"][n.material]
                    self.assertEqual(mat.maps[0][2], "music_barriers.png")
                    emissive = next(p[3] for p in mat.props if p[0] == "ksEmissive")
                    self.assertEqual(min(emissive) > 1., n.name.endswith("_glow"))

    def test_built_route_keeps_only_collision_and_registers_each_script_once(self):
        from app import musictrack
        from track import kn5, songtrack
        with tempfile.TemporaryDirectory() as temp:
            song = dict(energy=[.55]*12, duration=12., window_dt=1., song_id="test")
            path = songtrack.build_song(song, "Bank", temp, kind="route", design="lava")
            folder, _ = musictrack.unpack(path, temp)
            model = kn5.scan(folder/(folder.name+".kn5"))
            self.assertNotIn("music_barriers.png", [name for name, _, _ in model["textures"]])
            self.assertNotIn("music_runoff.png", [name for name, _, _ in model["textures"]])
            for n in model["meshes"]:
                self.assertFalse(n["name"].startswith("nocol_runoff_"))
                self.assertFalse(n["name"].startswith(("nocol_barrier_", "nocol_mars_protection", "nocol_mars_brake",
                                                       "nocol_mars_wire", "nocol_mars_fence", "nocol_mars_banner")))
            for side in ("left", "right"):
                wall = next(n for n in model["meshes"] if n["name"] == "1WALL_music_boundary_"+side)
                self.assertFalse(wall["renderable"])
            ext = folder/"extension"
            (ext/"map2lap_song.ogg").touch()
            config = (ext/"ext_config.ini").read_bytes()
            for asset in ("barriers", "runoff"):
                base = "map2lap_"+asset
                for suffix in ("kn5", "json", "lua"):
                    self.assertTrue((ext/(base+"."+suffix)).is_file(), base)
                code = ext/(base+".lua")
                original = code.read_bytes()
                script = ("SCRIPT="+code.name).encode()
                self.assertEqual(config.count(script), 1)
                code.write_bytes(b"old")
                musictrack.prepare_playback(folder, "test")
                self.assertEqual(code.read_bytes(), original)
                self.assertEqual((ext/"ext_config.ini").read_bytes().count(script), 1)

    def test_short_caps_meet_and_hairpin_preserves_each_one_metre_row(self):
        from track import songbarriers
        d = np.arange(0., 601.)
        mid = np.column_stack((0*d, 0*d, -d))
        deck = songstructures.Deck(mid, np.broadcast_to([4., 0., 0.], mid.shape), 0.)
        runs = [(0., 300., 0), (300., 600., 1)]
        for world in ("jungle", "lava"):
            for side, sign in (("left", -1), ("right", 1)):
                line = mid+sign*10*deck.right
                plan = songbarriers._side(deck, line, sign, side, runs, world, "caps")
                caps = [p for p in plan if p[0].endswith("_cap")]
                self.assertEqual(len(caps), 2)
                for (role, *rows), direction in zip(caps, (1, -1)):
                    x = songstructures._parts("barriers")[role][0]["pos"][:, 0].max()
                    self.assertAlmostEqual(np.interp(x, *np.array(rows).T[[0, 3]]), -300., places=4)
                    self.assertEqual(np.sign(rows[0][3]-rows[-1][3]), direction)
        angle = d[:7]/15.
        line = 15*np.column_stack((1-np.cos(angle), 0*angle, -np.sin(angle)))
        out = np.column_stack((np.cos(angle), 0*angle, np.sin(angle)))
        rows = songbarriers._profile(line, out, d[:7], 0., 1., 6.)
        np.testing.assert_allclose(rows, np.column_stack((d[:7], line, out[:, (0, 2)])), atol=1e-6)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_csp_shares_straights_bends_the_glow_and_releases_distant_copies(self):
        host = """
script={}
io.relative=function(path) return path end
io.load=function(path) return path end
local function row(x,y,at) return {x,0,y,at or -x,1,0} end
JSON={parse=function() return {
  {'straight',row(0,0),row(6,0)},
  {'bend',row(0,0),row(2,1),row(6,0)},
  {'reverse',row(0,0),row(1,0,1)},
  {'far',row(0,0,-2000),row(6,0,-2006)}
} end}
local camera={x=0,y=0,z=0}
local function vec(x,y,z)
  return {x=x,y=y,z=z,set=function(v,a,b,c) v.x,v.y,v.z=a,b,c end}
end
local function indices()
  return {raw={[0]=0,1,2},size=function() return 3 end}
end
local function vertices()
  return {raw={[0]={pos=vec(2,1,.5),normal=vec(0,1,0)}},size=function() return 1 end}
end
local dropped,shared,warped=0,0,0
local function dispose() dropped=dropped+1 end
local ref={dispose=dispose}
function ref:loadKN5(args)
  if type(args)=='table' then
    assert(args.filter:find('straight') or args.filter:find('far'))
    shared=shared+1
  end
  return self
end
function ref:createNode() return self end
function ref:getTransformationRaw() return {side=vec(),up=vec(),look=vec(),position=vec()} end
function ref:setVisible() end
function ref:setShadows() end
function ref:setMaterialsFrom() return self end
function ref:findMeshes(name) self.role=name return self end
function ref:size() return self.role:find('reverse_glow') and 0 or 1 end
function ref:materialName() return 'paint' end
function ref:getVertices() return vertices() end
function ref:getIndices() return indices() end
function ref:createMesh(name,paint,v,f)
  local p=v.raw[0].pos
  assert(p.x==.5 and paint=='paint')
  if name:find('bend') then
    assert(p.y==2 and p.z==-2 and f.raw[0]==0)
  else
    assert(p.z==2 and f.raw[0]==2)
  end
  warped=warped+1
  return self
end
ac={getSim=function() return {cameraPosition=camera} end,findNodes=function() return ref end}
dofile(arg[1])
for i=1,10 do script.update(.01) end
assert(shared==1 and warped==3 and dropped==0)
camera.z=-2000
for i=1,10 do script.update(.01) end
assert(shared==2 and warped==3 and dropped>=4)
"""
        script = Path(__file__).resolve().parents[2]/"src/track/map2lap_barriers.lua"
        subprocess.run(["luajit", "-", str(script)], input=host, text=True, check=True)
