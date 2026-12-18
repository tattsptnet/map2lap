"""A submerged lap with fish over the glass roof and corals just beyond the pit."""
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


class OceanTest(unittest.TestCase):
    def test_ocean_comparison_circuit(self):
        from track import songtrack
        tools = Path(__file__).resolve().parents[2]/"tools"
        entry = json.loads((tools/"test_tracks.json").read_text(encoding="utf-8"))["ocean_test"]
        data = entry["song"]
        self.assertEqual(data["design"], "ocean")
        frames = songtrack.road_frames(data["analysis"], data["kind"], data["setting"], data["lanes"], False, None)
        self.assertLess(max(entry["cameras"]), frames[-1][0])

    def test_school_has_individual_paces_and_smaller_fish_beat_faster(self):
        from track import songocean
        _, _, _, path = songocean._formation("shoal", np.zeros(3), np.random.default_rng(42))
        fish = np.asarray(path["fish"])
        self.assertGreater(np.ptp(fish[:, 5]), .05)
        self.assertTrue((np.diff(fish[fish[:, 3].argsort(), 6]) < 0).all())
        self.assertGreater(path["beat"], 2*np.pi)

    def test_passages_fit_outside_glass_and_skip_pit(self):
        from track import songocean, songstructures
        from types import SimpleNamespace
        runs = [(i*400., i*400.+180.) for i in range(12)]
        gates = [kit[0] for kit in songocean.PASSAGES]
        for seed in range(10):
            sequence = [r for r, _ in songocean.passages(runs, str(seed)) if r in gates]
            self.assertEqual(len(sequence), len(runs))
            self.assertEqual(len(set(sequence[:4])), 4)
            self.assertTrue(all(a != b for a, b in zip(sequence, sequence[1:])))
        stations = np.arange(5001.)
        mid = np.column_stack((stations*0, stations*0, -stations))
        pit = SimpleNamespace(access_end=210., offset=lambda d: d, deck=SimpleNamespace(distance=stations))
        layout = (stations, np.asarray(runs, dtype=int))
        parts = songstructures._parts("oceanpass")
        self.assertEqual(set(parts), {role for kit in songocean.PASSAGES for role in kit})
        for width in (18., 42., 56.):
            edge = np.array([width/2, .06*width, 0.])
            nodes = songocean.crossings(pit, mid-edge, mid+edge, layout, "dive", 1)
            self.assertTrue(nodes)
            for node in nodes:
                self.assertLessEqual(len(node.vertices), 65535)
                x, y, z = node.vertices["pos"].T
                self.assertGreater(-z.max(), pit.access_end)
                # The dome is a half ellipse over six vertical metres of wall.
                d = np.hypot(x/(width/2), np.maximum(0, y-.12*x-6)/(14.5*width/42))
                self.assertGreater(d.min(), 1.04, node.name)

    def test_coral_arch_has_supports_down_to_the_seabed(self):
        from track import songstructures
        for role in ("rockgate", "reefarch"):
            verts, faces = songstructures._parts("oceanpass")[role]
            for side in (-1, 1):
                triangles = verts["pos"][faces]
                heights = triangles[(triangles[:, :, 0]*side > 21).all(axis=1), :, 1]
                for h in np.arange(-6., 6., .5):
                    self.assertTrue(((heights.min(axis=1) <= h) & (heights.max(axis=1) >= h)).any(), (role, side, h))

    def test_swimmer_sheets_and_reef(self):
        from track import songstructures, songocean
        parts = songstructures._parts("ocean")
        self.assertGreater(len(parts["shoal"][0]), 99)
        self.assertTrue({"seagrass", "buoys", "pipes", "cable", "container"} <= parts.keys())
        species = {"manta", "shark", "shoal", "tang", "whale", "barracuda", "hammerhead", "turtle", "sardine",
                   "octopus", "mola", "bannerfish"}
        self.assertEqual(set(songocean.SWIMMERS), species)
        arms = parts["octopus"][0]
        self.assertGreater(np.ptp(arms["pos"][:, 0]), 20.)
        tips = arms["pos"][:, 0] > 8.
        self.assertEqual(set((arms["uv"][tips, 0]*8).astype(int)), set(range(8)))
        sheets = {songstructures.diffuse_texture("ocean", role, "")[1] for role in species}
        self.assertEqual(len(sheets), len(species))
        for raw in sheets:
            self.assertGreaterEqual(Image.open(io.BytesIO(raw)).width, 1024)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_csp_caches_water_and_caustics_by_source(self):
        host = r"""
local empty={isPhysicsOnlyMesh=function()return false end,at=function(self)return self end,
  cullMode=function()return 0 end}
empty[1]=true
local stages={}
ac={getSim=function()return {} end,findMeshes=function(name)
  return name:find('1ROAD') and empty or {} end}
script={}
io.relative=function(path)return path end
io.load=function(path)return 'shader source' end
local function noop() end
render={DepthMode={},BlendMode={},CullMode={},setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  mesh=function(pass)
    if pass.textures.txWater then stages.shell=pass.shader end
    if pass.textures.txSand then stages.floor=pass.shader end
  end}
dofile(arg[1])
script.draw3D()
assert(stages.shell and stages.floor and stages.shell~=stages.floor)
"""
        script = Path(__file__).resolve().parents[2]/"src/track/map2lap_ocean.lua"
        subprocess.run(["luajit", "-", str(script)], input=host, text=True, check=True)

    def test_submerged_lap_with_clear_dome_and_reef(self):
        from track import songocean, songstructures
        axis = np.arange(-900., 901., 10.)
        distance = abs(np.hypot(axis, axis[:, None])-300.)
        # Opposite corners of the same lap have 36 metres of altitude between them.
        grade = np.broadcast_to(axis*.06-3.6, distance.shape)
        y = grade.copy()
        # A steep shelf beyond the walls crosses a school swimming along the bank.
        y += np.clip(distance-70., 0., 55.)*.65
        paths = {}
        materials, images, nodes = songocean.landscape(axis, axis, y, distance, "lagoon", 11, paths=paths)
        self.assertEqual({p["kind"] for p in paths.values()}, set(songocean.SWIMMERS))
        self.assertGreaterEqual(sum(len(p["fish"]) for p in paths.values()), 2000)
        plants = sum(sum(n.indices.size//3 for n in nodes if n.name.startswith("nocol_ocean_"+role))
                     //len(songstructures._parts("ocean")[role][1]) for role in ("kelp", "seagrass"))
        self.assertGreaterEqual(plants, 340)
        self.assertTrue(np.all(y[distance < 60.] <= grade[distance < 60.]))
        for node in nodes:
            self.assertTrue(node.name.startswith("nocol_ocean_"))
            self.assertLessEqual(len(node.vertices), 65535)
            self.assertTrue(11 < node.material < 11+len(materials))
            x, h, z = node.vertices["pos"].T
            over = abs(np.hypot(x, z)-300.) < 45.
            self.assertTrue(np.all(h[over] > 28.+x[over]*.06))
            if materials[node.material-11].name.startswith("music_ocean_swimmer_"):
                path = paths[node.name]
                tiles = np.floor(node.vertices["uv"][:, 0]).astype(int)
                self.assertEqual(set(tiles), set(range(len(path["fish"]))))
                # Check the swept volume, including full wing deflection and vertical heave.
                cx, cz = path["x"], path["z"]
                pad = max(f[3] for f in path["fish"])*3.4+.62
                radius = np.hypot(x-cx, z-cz).max()+pad
                if abs(np.hypot(cx, cz)-300.) < 45.+radius:
                    self.assertGreater(h.min()-pad, 28.+(cx+radius)*.06)
                i, j = (np.searchsorted(axis, c+np.array([-radius, radius])) for c in (cx, cz))
                self.assertGreater(h.min()-pad, y[j[0]-1:j[1]+1, i[0]-1:i[1]+1].max())
                self.assertGreaterEqual(node.bs_radius, np.linalg.norm(
                    node.vertices["pos"]-node.bs_center, axis=1).max()+pad)
        for part in ("manta", "shark", "shoal", "coral", "kelp", "spire", "sponge"):
            meshes = [n for n in nodes if n.name.startswith("nocol_ocean_"+part)]
            self.assertTrue(meshes, part)
            positions = np.vstack([n.vertices["pos"] for n in meshes])
            x, h, z = positions.T
            d = abs(np.hypot(x, z)-300.)
            if part in ("manta", "shoal"):
                self.assertLess(d.min(), 20.)
            if part in ("kelp", "coral"):
                self.assertLess(d.min(), 60.)
            if part == "coral":
                # The fan colony sits on a solid base in the lower half of the reef sheet.
                roots = np.vstack([n.vertices["pos"][n.vertices["uv"][:, 1] > .50] for n in meshes])
                self.assertGreater(len(roots), 0)
                self.assertGreater(np.ptp(roots[:, 0]), 600.)
            if part == "spire":
                self.assertGreater(h.max(), 100.)
        sheet = dict(images)
        for m in materials:
            self.assertIn(m.maps[0][2], sheet)
        floor = np.asarray(Image.open(io.BytesIO(sheet[materials[0].maps[0][2]])))
        self.assertGreater(np.mean(floor[:, :, 2] > floor[:, :, 0]), .95)
        self.assertGreater(np.std(floor[:, :, 1]), 20.)

    @unittest.skipUnless(shutil.which("luajit"), "Needs LuaJIT")
    def test_swim_turns_fins_tail_and_pauses_without_accumulating_drift(self):
        host = r"""
local camera={x=0,z=0}
sim={cameraPosition=camera}
ac={getSim=function()return sim end}
script={}
function io.relative(s) return s end
function io.load(s) return s end
local items={}
local paths={}
local function fish(name,kind,x,z)
  local v={pos={x=x,y=0,z=z},normal={x=1,y=0,z=0},uv={x=.25}}
  local buffer={raw={[0]=v},size=function()return 1 end}
  local mesh={size=function()return 1 end,getVertices=function()return buffer end,
    alterVertices=function(_,b)assert(b==buffer)end}
  items[name]=mesh
  paths[name]={kind=kind,x=0,z=-20,omega=.1,beat=2,phase=0,fish={{0,0,0,1,0}}}
  return v.pos
end
local arm=fish('arm','octopus',11,0)
local adjacent=fish('adjacent','octopus',11,0)
items.arm:getVertices().raw[0].uv.x=.06
items.adjacent:getVertices().raw[0].uv.x=.19
local wing=fish('wing','manta',0,10)
local tail=fish('tail','shark',14,0)
local nose=fish('nose','shark',-10,0)
local small=fish('small','shoal',2,0)
-- A legacy school with reordered UV tiles. Sample the same tail point in
-- each animal's local space to distinguish a stroke from rigid rotation.
local order=fish('pair','shoal',2,0)
local pair=items.pair:getVertices()
local other={pos={x=1,y=0,z=0},normal={x=1,y=0,z=0},uv={x=1.25}}
pair.raw[1],pair.raw[0]=pair.raw[0],other
pair.size=function()return 2 end
paths.pair.fish[2]={0,0,0,.5,0}
local fluke=fish('fluke','whale',12,0)
local paddle=fish('paddle','turtle',-1,3)
local shell=fish('shell','turtle',-1,0)
ac.findMeshes=function(name)return items[name]end
JSON={parse=function()return paths end}
dofile(arg[1])
local function frames(n)
  for i=1,n do script.frameBegin(1/60,1/60) end
end
frames(60)
assert(nose.x < -11 and math.abs(wing.y-nose.y)>.25)
assert(math.abs(fluke.y-nose.y)>.25,'whales move their flukes vertically')
assert(math.abs(paddle.y-shell.y)>.15,'the shell stays rigid between strokes')
assert(math.abs(arm.y-adjacent.y)+math.abs(arm.z-adjacent.z)>.4,'octopus arms need independent waves')
local x=tail.x
sim.isPaused=true
script.frameBegin(.3,.3)
assert(x==tail.x)
sim.isPaused=false
camera.x=2000
frames(1200)
assert(x==tail.x)
camera.x=0
frames(1)
assert(math.abs(tail.x-x)<.15,'do not catch up on 20 seconds outside the active area')
camera.x=240
for i=1,59 do
  local prev=nose.x
  frames(1)
  assert(nose.x<prev and nose.x>prev-.06,'continuous motion at medium range')
end
-- Local -X follows the derivative of the figure eight. The old JSON has no pace fields.
local t=.25
local angle=math.atan2(math.sin(t),math.cos(2*t))
assert(math.abs(nose.x-(-10*math.cos(angle)-10*math.sin(2*t)))<.001)
assert(math.abs(nose.z-(-20+20*math.cos(t)-10*math.sin(angle)))<.001)
-- The tip has travelled sideways relative to its own turning body.
local side=-(tail.x-nose.x)*math.sin(angle)+(tail.z-nose.z)*math.cos(angle)
assert(math.abs(side)>.2)
assert(math.abs(wing.y-nose.y-3.4*(10/12)^2*math.sin(4.48-1.6*10/12))<.001)
camera.x=0
local prev=nose.x
script.frameBegin(.8,.8)
assert(math.abs(prev-nose.x)<.15,'a stalled frame must not teleport the animal')
assert(math.abs(order.y-other.pos.y)>.1,'members need independent lift')
local before=small.y
ac.getCar=function()return {position={x=0,z=0}} end
frames(45)
assert(small.y>before+1,'nearby car should scatter fish upward')
ac.getCar=function()return {position={x=900,z=0}} end
frames(200)
assert(math.abs(small.y)<1)
-- At 600 m the school should already swim at full speed. Farther away, ease in.
camera.x,camera.z=600,-20
local started=paths.nose.time
frames(60)
assert(math.abs(paths.nose.time-started-1)<.05,'full pace at 600 m')
camera.x=720
started=paths.nose.time
frames(60)
assert(math.abs(paths.nose.time-started-.5)<.05,'ease in before reaching the reef')
camera.x=850
started=paths.nose.time
frames(60)
assert(paths.nose.time==started,'sleep beyond the animation range')
"""
        script = Path(__file__).resolve().parents[2]/"src/track/map2lap_swim.lua"
        result = subprocess.run(["luajit", "-", str(script)], text=True, input=host, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
