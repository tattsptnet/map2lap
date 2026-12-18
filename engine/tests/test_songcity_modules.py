"""Neon shop modules share a local curb origin, a readable frontage and one packed mask."""
import json
from pathlib import Path
import sys
import shutil
import subprocess
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from track import kn5


class SongCityModulesTest(unittest.TestCase):
    def test_module_bounds_and_staged_face_data(self):
        folder = ROOT / "assets/music/neoncity"
        variants = json.loads((folder / "layout.json").read_text())
        model = kn5.read(folder / "map2lap_neoncity.kn5")
        meshes = {n.name: n for n in model["root"].children}
        self.assertEqual(set(meshes), {v["name"] for v in variants})
        self.assertGreaterEqual(len(meshes), 4)
        self.assertEqual(len(model["materials"]), 1)
        for v in variants:
            mesh = meshes[v["name"]]
            self.assertTrue(mesh.name.startswith("nocol_"))
            self.assertLess(len(mesh.vertices), 65536)
            xyz, uv = mesh.vertices["pos"], mesh.vertices["uv"]
            self.assertTrue(np.all(np.isfinite(xyz)))
            self.assertAlmostEqual(float(xyz[:, 0].min()), -v["width"] / 2, places=3)
            self.assertAlmostEqual(float(xyz[:, 0].max()), v["width"] / 2, places=3)
            self.assertAlmostEqual(float(xyz[:, 2].min()), 0., places=3)
            self.assertAlmostEqual(float(xyz[:, 2].max()), v["depth"], places=3)
            self.assertGreater(xyz[:, 1].max(), 6.)
            self.assertTrue(np.any((uv[:, 1] > 0) & (uv[:, 1] < 1)))  # facade masks
            self.assertTrue(np.any(uv[:, 1] > 1))  # material and growth on street furniture
            front = (uv[:, 1] > 0) & (uv[:, 1] < 1)
            front &= np.isclose(xyz[:, 2], xyz[front, 2].min())
            front &= np.abs(mesh.vertices["normal"][:, 2]) > .99
            # From the curb the viewer looks along +Z; screen-right is local -X.
            self.assertLess(float(np.corrcoef(xyz[front, 0], uv[front, 0])[0, 1]), -.99)
        with Image.open(folder / "map2lap_neoncity_mask.png") as atlas:
            pixels = np.asarray(atlas)
        self.assertEqual(pixels.shape[2], 4)
        for channel in range(3):
            selected = pixels[:, :, channel] > 190
            self.assertGreater(np.count_nonzero(selected), 100)
            self.assertGreater(int(np.ptp(pixels[:, :, 3][selected])), 90)


    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT to exercise CSP draw calls")
    def test_module_transform_build_range_and_song_time(self):
        host = r"""
ac={}
script={}
local source={
  blocks={
    {pos={0,0,85},forward={-1,.04,0},outward={0,0,1},variant='shop'},
    {pos={0,0,-12},forward={-1,.02,0},outward={0,0,-1},variant='shop'},
    {pos={0,0,1000},forward={1,0,0},outward={0,0,1},variant='shop'}},
  music={beats={.5,1.5,2.5},energy={.2,.3,.4,.5},window_dt=1,duration=4}
}
local clock={position=1.5,active=true}
local cam={cameraPosition={x=0,y=0,z=0},cameraLook={x=0,y=0,z=1},focusedCar=2}
local car={speedKmh=180}
function ac.getCar(index) assert(index==cam.focusedCar);return car end
local calls,loads,lookups={},0,0
function vec3(x,y,z) return {x=x,y=y,z=z} end
function vec4(x,y,z,w) return {x=x,y=y,z=z,w=w} end
function mat4x4(x,y,z,p)return {side=x,up=y,look=z,position=p} end
function math.lerp(a,b,t)return a+(b-a)*t end
function io.relative(s)return s end
function io.load(s)return s end
ac.FolderID={Root=1}
function ac.getFolder() return 'ac' end
JSON={parse=function(s)
  if s=='map2lap_shuffle/1.json' then return {duration=2,beats={.5},window_dt=1,energy={.8,.8}} end
  if s=='map2lap_orbit.json' then return {music={bass={0,.6,.8},bass_dt=1,energy={0,.1,.3},energy_dt=1}} end
  assert(s=='map2lap_neoncity.json');return source
end}
ac.StructItem={key=function()end,float=function()end,boolean=function()end};ac.SharedNamespace={}
function ac.connect() return clock end
function ac.getSim()return cam end
ac.findNodes=function()return {loadKN5=function(_,filename)
  assert(filename=='map2lap_neoncity.kn5'); loads=loads+1
  return {setVisible=function(_,visible) assert(not visible) end,findMeshes=function(_,name)
    assert(name=='shop');lookups=lookups+1;return {size=function()return 1 end} end}
end} end
local noop=function()end
render={setDepthMode=noop,setCullMode=noop,setBlendMode=noop,DepthMode={Normal=1},CullMode={None=1},
  BlendMode={Opaque=1},mesh=function(d)
    assert(d.textures.txCityMask==(source.highway and 'map2lap_shops.dds' or 'map2lap_neoncity_mask.png'))
    local m=d.transform
    assert(m.side.x*m.look.z>0 and m.up.y>0,'both streetsides must preserve upright text orientation')
    calls[m.position.z]={build=d.values.gBuild,height=m.up.y,base=m.position.y,grade=m.side.y,
      beat=d.values.gBeat,energy=d.values.gEnergy,wall=d.values.gFacade,windows=d.values.gWindow,sign=d.values.gNeon}
  end}
dofile(arg[1]);script.draw3D()
assert(loads==1 and lookups==1 and not calls[1000] and calls[-12].build==1)
assert(calls[85].beat==1 and math.abs(calls[85].energy-.35)<.00001)
local function ahead(distance)
  cam.cameraPosition.z=85-distance
  calls={};script.draw3D()
  return calls[85]
end
assert(not ahead(320),'still invisible at the far lead-in')
local entering=ahead(319)
assert(entering and entering.height<.001,'begin at the curb without a full-height facade')
local half=ahead(240)
assert(math.abs(half.height-.5)<.00001 and half.base==0 and math.abs(half.grade+.04)<.00001,
  'roof lifts along world Y, preserving the sloping curb')
local prev=0
for d=319,160,-1 do
  local h=ahead(d)
  assert(h.height>=prev and h.height==h.build,'geometry and stroke phases must travel together')
  prev=h.height
end
assert(ahead(160).height==1 and ahead(159).build==1 and ahead(20).height==1,
  'all details are already complete at the old 160 m visibility boundary')
assert(ahead(-44).height==1 and math.abs(ahead(-66).height-.5)<.00001)
assert(ahead(-87).height<.002 and not ahead(-88),'retract continuously before culling behind')
cam.cameraPosition.z=0;clock.active=false;calls={};script.draw3D()
assert(calls[85].beat==0 and calls[85].energy==0)
clock.active=true;clock.position=4.5;calls={};script.draw3D()
assert(calls[85].beat==1 and math.abs(calls[85].energy-.25)<.00001)
local prefetched
function io.loadAsync(path,cb) prefetched=path; cb(nil,path) end
clock.upcoming=1; script.draw3D()
assert(prefetched=='map2lap_shuffle/1.json' and calls[85].energy~=.8,'read beats before changing songs')
local load=io.load
io.load=function() error('synchronous read at the song boundary') end
clock.song,clock.upcoming=1,0; calls={};script.draw3D()
io.load=load
assert(calls[85].beat==1 and calls[85].energy==.8,'shuffle uses the new recording')
clock.song=0; calls={};script.draw3D()
assert(math.abs(calls[85].energy-.25)<.00001,'restore built-in music after restart')
source.highway=true
local mirror
function render.on(event, fn) assert(event=='mirror.track.opaque'); mirror=fn end
source.blocks[2].radius=96
function render.isVisible(pos,radius)
  if pos.z==-12 then assert(radius==96,'tower tops must remain in the frustum') end
  return pos.z<0
end
clock.position=1.5;calls={}
dofile(arg[1]);assert(mirror, 'missing Highway mirror pass')
mirror()
assert(calls[-12] and not calls[85] and not calls[1000])
assert(math.abs(calls[-12].beat-.7)<.00001 and math.abs(calls[-12].energy-.2)<.00001)
cam.cameraPosition.z=100
calls={};mirror();assert(not calls[-12],'limit mirror range')

-- A moving car can see into the second grid cell ahead. Check both rows at the boundary.
function render.isVisible() return true end
source.blocks={}
for z=660,672 do
  table.insert(source.blocks,{pos={0,0,z},forward={1,0,0},outward={0,0,1},
    variant='shop',radius=z~=661 and 96 or nil})
end
dofile(arg[1])
local function frame(z)
  cam.cameraPosition.z=z
  calls={};script.draw3D()
end
frame(290);assert(not calls[660])
frame(292)
assert(calls[660] and calls[661] and not calls[662],'both rows start rising 50 m earlier at 180 km/h')
assert(calls[660].height<.001 and calls[661].height<calls[660].height)
frame(395);assert(math.abs(calls[660].height-.5)<.00001)
car.speedKmh=90
frame(316);assert(calls[660] and not calls[661],'25 m extra at 90 km/h')
car.speedKmh=0
frame(340);assert(not calls[660])
frame(500);assert(calls[660].height==1)
assert(calls[661].wall.x==0,'shops keep their authored colours')
local function colour(v) return v.x..','..v.y..','..v.z end
local first,seen={},{}
local previous
for z=660,672 do
  if z~=661 then
    local tower=calls[z]
    local wall=colour(tower.wall)
    assert(wall~=previous and tower.wall.x>0,'neighbouring towers must differ')
    seen[wall]=true
    first[z]=wall..colour(tower.windows)..colour(tower.sign)
    previous=wall
  end
end
local count=0
for _ in pairs(seen) do count=count+1 end
assert(count>=4,'repeated copies of one mesh need more than two colourways')
car.speedKmh=180
dofile(arg[1]);frame(530)
for z,palette in pairs(first) do
  local tower=calls[z]
  assert(palette==colour(tower.wall)..colour(tower.windows)..colour(tower.sign),'stable across restarts')
end
frame(748);assert(not calls[660] and calls[661],'no extra lead behind the camera')
source.blocks[1].overhead=true
dofile(arg[1]);frame(395)
assert(math.abs(calls[660].base-3)<.00001,'hanging spans rise from six metres above the road')
assert(calls[660].height==.5 and calls[661].base==0)
frame(530);assert(calls[660].base==0 and calls[660].height==1)
"""
        result = subprocess.run(["luajit", "-", str(ROOT / "src/track/map2lap_neoncity.lua")],
                                text=True, input=host, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
