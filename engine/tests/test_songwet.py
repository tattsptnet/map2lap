"""Road effects follow the exported Highway surface, including KN5 splits."""
import json
from pathlib import Path
import tempfile
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/"src"))
from PIL import Image
import numpy as np

from track import songtrack, songwet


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

    def test_reflections_query_the_road_even_past_a_crowd_of_near_lamps(self):
        # A dense block behind the camera must not evict lights on either side of a distant seam.
        lamps = [((i/2, 8, 0), (1., .5, .25)) for i in range(60)]
        lamps += [((-8.12, -3.4, 324.6), (.1, .2, 1.)), ((4.7, 27.1, 352.4), (.3, 1., .8))]
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            songwet.write_lights(ext, lamps)
            info = json.loads((ext/"map2lap_glints.json").read_text())
            x,z,w,h = info["grid"]
            step,reach,low,span = info["size"]
            with Image.open(ext/"map2lap_glints.png") as image:
                table = np.asarray(image).reshape(-1, 3).astype(int)

            def lights(px, pz):
                i,j = int((px-x)//step), int((pz-z)//step)
                self.assertTrue(0 <= i < w and 0 <= j < h)
                at = j*w+i
                start,end = table[at:at+2] @ [1,256,65536]
                entries = table[start:end].reshape(-1,3,3)
                centre = np.array([x+(i+.5)*step, low+span*.5, z+(j+.5)*step])
                widths = np.array([step+2*reach, span, step+2*reach])
                points = centre+((entries[:,0]+256*entries[:,1])/65535-.5)*widths
                return points, entries[:,2]/255.

            self.assertEqual(len(lights(12, 0)[0]), 60)
            seam = z+round((338-z)/step)*step
            for sample in (seam-.01, seam+.01):
                points, colours = lights(-.1, sample)
                np.testing.assert_allclose(points, [p for p,c in lamps[-2:]], atol=.002)
                np.testing.assert_allclose(colours, [c for p,c in lamps[-2:]], atol=.002)
            shader = (ext/"map2lap_wet.hlsl").read_text()
            self.assertIn("txGlints.Load", shader)
            self.assertIn("smoothstep(300, 400", shader)

    def test_empty_light_list_still_has_a_valid_empty_grid(self):
        with tempfile.TemporaryDirectory() as temp:
            ext = Path(temp)
            songwet.write_lights(ext, [])
            with Image.open(ext/"map2lap_glints.png") as image:
                table = np.asarray(image).reshape(-1, 3)
                np.testing.assert_array_equal(table[0], table[1])

    @unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT for CSP drawing")
    def test_paint_reaches_every_piece_of_deck_and_skips_shoulders(self):
        host = r"""
local info={panels=5,columns=4,row=2,origin=0,lane=5,slow={length=6,step=.05,margin=1}}
JSON={parse=function(s) if s=='map2lap_glints.json' then
  return {grid={-120,-48,42,37},size={24,38,-3,120}}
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
    assert(p.textures.txGlints=='map2lap_glints.png' and p.values.gLightGrid.z==42)
    reflections[#reflections+1]=p.values.gLightSize.y
  end
end
dofile(arg[1]);script.draw3D()
assert(#reflections==2 and reflections[1]==38,'wet pass uses the road light grid on both mesh pieces')
camera.x=500;script.draw3D()
assert(#reflections==4 and reflections[3]==38,'the same world grid covers the new view after a teleport')
"""
        result = subprocess.run(["luajit", "-", str(ROOT/"src/track/map2lap_roadwear.lua")],
                                text=True, input=host, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
