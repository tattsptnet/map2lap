"""Space gate export and CSP race cues."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import kn5, songline, songtrack


class SongJetTest(unittest.TestCase):
    def test_space_timing_displays_on_the_exported_deck(self):
        analysis = dict(duration=12., window_dt=1., energy=[.8]*12, bpm=125.)
        with tempfile.TemporaryDirectory() as temp:
            for kind in ("route", "circuit"):
                with self.subTest(kind=kind):
                    gates = ["start", "finish"] if kind == "route" else ["start"]
                    path = songtrack.build_song(analysis, "Über den Wolken", temp, kind=kind)
                    with ZipFile(path) as archive:
                        archive.extractall(temp)
                    folder = Path(temp, "content/tracks", path.stem)
                    ext = folder/"extension"
                    model = kn5.read(folder/(path.stem + ".kn5"))
                    nodes = {n.name: n for n in model["root"].children}
                    self.assertEqual(sorted(n for n in nodes if n.startswith("M2L_JET_")),
                                     sorted("M2L_JET_"+g for g in gates))
                    script = "map2lap_jet.lua"
                    self.assertTrue((ext/script).exists())
                    self.assertEqual((ext/"ext_config.ini").read_text().count("SCRIPT="+script), 1)
                    lamps = [n for n in nodes.values() if n.name.startswith("KS_START_LIGHT_")]
                    self.assertEqual([n.name for n in lamps], [f"KS_START_LIGHT_{i}" for i in range(6)])
                    settings = folder/"data/startinglights.ini"
                    self.assertTrue(settings.exists())
                    road = songline._deck({n.name+"/0": (None,n.vertices["pos"],None,n.indices.reshape(-1,3))
                                           for n in nodes.values() if n.name.startswith("1ROAD_deck_music")})
                    self.check_grandstand(nodes, nodes["M2L_GRANDSTAND"], kind, road)
                    self.assertIn("MATERIALS = music_box_light", (ext/"ext_config.ini").read_text())
                    self.assertIn("EMISSIVE=255,0,0,255", settings.read_text())
                    self.assertEqual(len({n.material for n in lamps}), 6)
                    for lamp in lamps:
                        self.assertFalse(lamp.cast_shadows)
                        material = model["materials"][lamp.material]
                        self.assertIn(("ksEmissive", (0., 0., 0.)), [(p[0], p[3]) for p in material.props])
                    with Image.open(ext/"map2lap_jet_title.png") as image:
                        self.assertGreater(image.width, image.height)
                        self.assertIsNotNone(image.getbbox())
                    self.assertTrue((ext/"map2lap_jet_finish.png").exists())
                    for g in gates:
                        mount = nodes["M2L_JET_"+g]
                        pose = np.reshape(mount.matrix, (4,4))
                        self.assertAlmostEqual(np.linalg.det(pose), 1., places=4)
                        hover, = mount.children
                        self.assertEqual(hover.name, "M2L_HOVER_"+g)
                        self.assertGreater(hover.matrix[13], 6.)
                        parts = {n.name:n for n in hover.children}
                        for side, sign in (("L", -1), ("R", 1)):
                            rotor = parts[f"M2L_FAN_{side}_{g}"]
                            self.assertAlmostEqual(rotor.matrix[12], sign*5.65, places=4)
                            self.assertTrue(len(rotor.children))
                        pane = parts["nocol_jet_screen_"+g]
                        self.assertTrue(pane.transparent)
                        self.assertGreater(pane.vertices["normal"][:,2].min(), .99)
                        for n in hover.children:
                            for mesh in n.children if n.cls==1 else [n]:
                                self.assertTrue(mesh.name.startswith("nocol_"))
                                self.assertFalse(mesh.cast_shadows)
                                self.assertLess(mesh.material, len(model["materials"]))
                        if g == "finish":
                            np.testing.assert_allclose(pose[3,:3], road[-2, 1], atol=.01)
                        else:
                            grid = np.reshape(nodes["AC_START_0"].matrix, (4,4))
                            self.assertGreater((pose[3,:3]-grid[3,:3]) @ grid[2,:3], 15)

    def check_grandstand(self, nodes, stand, kind, road):
        wall = nodes["1WALL_music_boundary_left"]
        self.assertFalse(wall.renderable)
        np.testing.assert_array_equal(np.reshape(stand.matrix, (4,4)), np.eye(4))
        self.assertTrue(all(n.name.startswith("nocol_music_stand_") for n in stand.children))
        title, = [n for n in stand.children if n.name == "nocol_music_stand_title"]
        self.assertEqual(len(title.vertices), 4)
        # In the view across the road, driving forward goes to the viewer's right.
        pos, uv = title.vertices["pos"], title.vertices["uv"]
        start = road[0 if kind != "route" else 1]
        right = start[2] - start[1]
        right[1] = 0.
        right /= np.linalg.norm(right)
        forward = np.cross([0., 1., 0.], right)
        self.assertTrue(np.all(title.vertices["normal"] @ right > .99))
        np.testing.assert_array_equal(np.unique(uv, axis=0), [[0,0],[0,1],[1,0],[1,1]])
        self.assertGreater(pos[uv[:,0]==1].mean(axis=0) @ forward, pos[uv[:,0]==0].mean(axis=0) @ forward)
        self.assertLess(pos[uv[:,1]==1,1].mean(), pos[uv[:,1]==0,1].mean())
        points = np.concatenate([n.vertices["pos"] for n in stand.children])-start[1]
        # A returning arm can pass behind the stand at the same projected
        # forward position. Follow the actual wall at the start instead.
        boundary = wall.vertices["pos"][::2]-start[1]
        distance = np.r_[0., np.linalg.norm(np.diff(boundary, axis=0), axis=1).cumsum()]
        if kind == "route":
            distance = abs(distance-distance[np.linalg.norm(boundary, axis=1).argmin()])
        else:
            distance = np.minimum(distance, distance[-1]-distance)
        opposite = boundary[distance < 56]
        self.assertLess((points @ right).max(), (opposite @ right).min())

    def test_play_refreshes_the_gate_script_on_equipped_tracks(self):
        from app import musictrack
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp, "extension")
            ext.mkdir()
            (ext/"map2lap_song.ogg").touch()
            script = "map2lap_jet.lua"
            (ext/script).write_text("old")
            (ext/"ext_config.ini").write_text(f"[SCRIPT_...]\nSCRIPT={script}\n")
            musictrack.prepare_playback(temp, "demo")
            self.assertEqual((ext/script).read_bytes(), (ROOT/"src/track"/script).read_bytes())
            self.assertEqual((ext/"ext_config.ini").read_text().count(script), 1)

    @unittest.skipUnless(shutil.which("luajit"), "LuaJIT needed for CSP script")
    def test_session_display(self):
        host = """
local route=arg[2]=='route'
local sim={isSessionStarted=true, raceSessionType='practice', timeToSessionStart=0, currentSessionIndex=2}
-- In offline races the session counter can stay at zero as the live leader completes laps.
local session={laps=3, leaderCompletedLaps=0}
sim.leaderLapCount=0
local car={distanceDrivenSessionKm=0}
local reds=0
local seen={}
local ref={}
function ref:size() return 1 end
function ref:setVisible(v) self.visible=v; return self end
function ref:setCullMode(mode) self.cull=mode; return self end
function ref:setPosition(p) self.y=p.y; return self end
function ref:setRotation(axis,angle) self.angle=angle; return self end
function ref:getTextureSlotFilename() return 'panel.dds' end
function ref:getMaterialPropertyValue(index,key)
 assert(index==1 and key=='ksEmissive')
 local lamp=tonumber(self.name:match('^KS_START_LIGHT_(%d)$'))
 return {x=lamp<reds and 510 or 0}
end
local function find(n)
  if not seen[n] then seen[n]=setmetatable({name=n},{__index=ref}) end
  if not route and n:find('finish') then seen[n].size=function()return 0 end end
  return seen[n]
end
function vec3(x,y,z) return {x=x,y=y,z=z} end
ac={SessionType={Race='race'}, getSim=function()return sim end, getCar=function()return car end,
    getSession=function(index)assert(index==sim.currentSessionIndex); return session end,
    findMeshes=find,findNodes=find,onSessionStart=function(cb)restart=cb end}
io.relative=function(path)return path end
script={}
local passes={}
local cull, ready
render={DepthMode={},BlendMode={},CullMode={None=2,Back=1,Front=0},setDepthMode=function()end,setBlendMode=function()end,
 setCullMode=function(mode)cull=mode end,mesh=function(p)passes[p.mesh.name]=p.values; return ready end}
dofile(arg[1])
local function tick(ms,dt)
 sim.timeToSessionStart=ms
 sim.currentSessionTime=-ms
 script.frameBegin(.01,dt or .01)
 script.draw3D()
 return passes.nocol_jet_screen_start
end
local v=tick(0)
assert(seen.nocol_jet_screen_start.visible~=false, 'keep KN5 pane while the shader is compiling')
ready=true
tick(0)
assert(cull==render.CullMode.Front, 'the display must draw from the grid')
assert(seen.nocol_jet_screen_start.visible==false, 'once ready, draw the waveform only once')
assert(v.gLights==-1 and v.gScroll==1 and v.gFinish==0)
local stand=assert(passes.nocol_music_stand_title, 'grandstand title missing')
local platform=assert(seen.M2L_GRANDSTAND, 'stand needs a shared hover transform')
local rest=platform.y
local offset=stand.gOffset
tick(0,.35)
assert(stand.gOffset<offset,'grandstand title scrolls left')
assert(platform.y>rest and platform.y-rest<.1, 'gentle lift, independent of title')
local raised=platform.y
sim.isPaused=true
offset=stand.gOffset
tick(0,1)
assert(stand.gOffset==offset and platform.y==raised, 'pause must freeze both')
sim.isPaused=false
restart()
tick(0,2)
assert(platform.y>.2 and platform.y<.35, 'upper turning point')
tick(0,4)
assert(platform.y<-.2 and platform.y>-.35, 'lower turning point')
tick(0,2)
assert(math.abs(platform.y)<.0001, 'one complete eight-second cycle')
local finish=passes.nocol_jet_screen_finish
if route then assert(finish.gFinish==1 and finish.gScroll==1) end
local y=seen.M2L_HOVER_start.y
local x=v.gOffset
tick(0,.35)
assert(v.gOffset<x, 'Practice title must move to the left')
if route then assert(finish.gOffset==v.gOffset, 'FINISH moves with the title') end
assert(y~=seen.M2L_HOVER_start.y)
assert(seen.M2L_FAN_L_start.angle==-seen.M2L_FAN_R_start.angle)
sim.raceSessionType='race';restart()
sim.isSessionStarted=false
assert(tick(9700).gLights==-1 and v.gScroll==0)
x=v.gOffset
assert(tick(7100).gLights==-1 and v.gOffset<x, 'long race titles scroll left')
-- Identical time remaining can show different lights in solo and six-car races.
for _,times in ipairs({{7000,6350,5700,5050,4400,3700},{6430,5840,5230,4650,4070,3480}}) do
 restart()
 reds=0
 for count,ms in ipairs(times) do
  assert(tick(ms).gLights==(count==1 and -1 or count-1), 'ignore clock until AC lights the lamp')
  reds=count
  assert(tick(ms).gLights==count, 'follow the native lamp '..count)
  if route then assert(finish.gLights==-1) end
 end
end
offset=stand.gOffset
assert(tick(1).gLights==6, 'hold every red light until release')
assert(stand.gOffset<offset and not stand.gLights, 'stand keeps the title during red lights')
sim.isSessionStarted=true
assert(tick(0).gLights==7, 'all green on the song cue')
assert(tick(-1).gLights==7)
reds=0
assert(tick(-4999).gLights==7)
assert(tick(-5000).gLights==-1 and v.gScroll==1 and v.gFinish==0, 'return to scrolling title after five seconds')
x=v.gOffset
assert(tick(-6000,1).gOffset<x)
if route then assert(finish.gFinish==1 and finish.gLights==-1) end
car.distanceDrivenSessionKm=.4
assert(tick(-20000).gFinish==0 and v.gScroll==1, 'keep scrolling the title beyond the grid')
sim.leaderLapCount=1
assert(tick(-70000).gFinish==0, 'penultimate lap still shows the song')
car.distanceDrivenSessionKm=0
sim.leaderLapCount=2
assert(tick(-140000).gFinish==(route and 0 or 1), 'leader starts the last lap while player is still on the grid')
sim.leaderLapCount=3
assert(tick(-210000).gFinish==(route and 0 or 1), 'keep FINISH for trailing drivers')
session.laps=1;sim.leaderLapCount=0;restart()
assert(tick(-4999).gLights==7 and v.gFinish==0)
assert(tick(-5000).gFinish==(route and 0 or 1), 'single lap race still gets five seconds of green')
session.laps=0
assert(tick(-6000).gFinish==0, 'no lap target is not a one-lap race')
sim.leaderLastLap=true
assert(tick(-7000).gFinish==(route and 0 or 1), 'timed race follows AC last-lap flag')
sim.raceSessionType='practice'
assert(tick(-8000).gFinish==0 and v.gScroll==1)
sim.raceSessionType='race';sim.leaderLastLap=false
car.distanceDrivenSessionKm=0;restart()
sim.isSessionStarted=false
assert(tick(9700).gFinish==0 and v.gLights==-1)
assert(tick(6000).gLights==-1)
reds=2
assert(tick(6000).gLights==2)
"""
        for layout in ("route", "circuit"):
            result = subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_jet.lua"), layout],
                                    input=host, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
