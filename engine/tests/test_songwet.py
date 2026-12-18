"""Road effects follow the exported Highway surface, including KN5 splits."""
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from track import songtrack


class SongWetTest(unittest.TestCase):
    def test_only_highway_gets_a_glossier_road_with_the_same_markings(self):
        dry, original = songtrack._road_material(True, 5, True)
        wet, marked = songtrack._road_material(True, 5, True, wet=True)
        self.assertEqual(original, marked)
        def properties(material):
            return {p[0]:p[1] for p in material.props}
        self.assertGreater(properties(wet)["ksSpecular"], properties(dry)["ksSpecular"])
        self.assertGreater(properties(wet)["ksSpecularEXP"], properties(dry)["ksSpecularEXP"])
        self.assertEqual(dry, songtrack._road_material(True, 5, True)[0])

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP drawing")
    def test_paint_reaches_every_piece_of_deck_and_skips_shoulders(self):
        host = r"""
local info={panels=5,columns=4,row=2,origin=0,lane=5,slow={length=6,step=.05,margin=1}}
JSON={parse=function(s) if s=='map2lap_wet.json' then
  return {{12,8,2,1,.5,.1},{-5,6,0,.1,.4,1},{500,8,0,1,1,1}}
end return info end}
function io.relative(s) return s end
function io.load(s) return s end
local v=setmetatable({length=function()return 1 end}, {__add=function(a)return a end,
  __sub=function(a)return a end,__mul=function(a)return a end})
local function part(name)
  return {name=function()return name end, getTextureSlotFilename=function()return 'road.png' end,
    isVisible=function()return true end, cullMode=function()return 0 end, getStaticAABB=function()return v,v end}
end
ac={findMeshes=function(filter)
  local t={part('1ROAD_deck_music')}
  if filter=='1ROAD_deck_music?' then
    t[2]=part('1ROAD_deck_music_shoulder_left')
    t[3]=part('1ROAD_deck_music_1')
  end
  function t:at(i)return t[i] end
  function t:isPhysicsOnlyMesh(i)return false end
  return t
end}
local function noop()end
local seen={}
script={}
render={on=noop, setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  isVisible=function()return true end,DepthMode={},BlendMode={},
  mesh=function(p)seen[#seen+1]=p.mesh:name() end}
dofile(arg[1]);script.draw3D()
assert(table.concat(seen,',')=='1ROAD_deck_music,1ROAD_deck_music_1','paint must cover all road splits')
info.wet=true
local camera={x=0,y=1,z=0}
function ac.getSim()return {cameraPosition=camera,cameraLook={x=0,z=1}} end
function vec3(x,y,z)return {x=x,y=y,z=z} end
function vec4(x,y,z,w)return {x=x,y=y,z=z,w=w} end
local mode,reflections=nil,{}
render.BlendMode.BlendAdd=4
function render.setBlendMode(m)mode=m end
function render.mesh(p)
  if mode==4 then
    assert(p.shader=='map2lap_wet.hlsl' and p.transform=='original')
    reflections[#reflections+1]=p.values.gLamp1.x
  end
end
dofile(arg[1]);script.draw3D()
assert(#reflections==2 and reflections[1]==-5,'wet pass must use nearby lamps on both mesh pieces')
camera.x=500;script.draw3D()
assert(#reflections==4 and reflections[3]==500,'follow the camera after a teleport')
"""
        result = subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_roadwear.lua")],
                                text=True, input=host, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
