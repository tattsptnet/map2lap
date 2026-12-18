"""Wheel contacts light local patches on the music-stage gravel runoff."""
from pathlib import Path
import shutil
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[2]


@unittest.skipUnless(shutil.which("luajit"), "Requires LuaJIT to exercise the CSP track script")
class SongFieldTest(unittest.TestCase):
    def test_only_loaded_gravel_wheels_reveal_banked_patches_which_fade_on_exit(self):
        host = r"""
script, sim, car = {}, {isPaused=false}, {wheels={},collisionDepth=0,speedKmh=72}
function vec3(x,y,z) return {x=x or 0,y=y or 0,z=z or 0,set=function(p,a,b,c) p.x,p.y,p.z=a,b,c end} end
car.velocity=vec3(0,0,-20); car.look=vec3(0,0,-1)
function rgbm(r,g,b,m) return {r=r,g=g,b=b,m=m} end
for i=0,3 do
  car.wheels[i]={surfaceSectionIndex=0,load=3000,contactPoint=vec3(i*12,2,-50),
    contactNormal=vec3(-0.2,0.979795897,0)}
end
local keys={SURFACE_0='ROAD',SURFACE_3='GRASS',SURFACE_5='GRAVEL'}
ac={INIConfig={}}
local sparks={}
ac.Particles={Sparks=function(params)
  return {emit=function(_,pos,velocity,count)
    assert(velocity.y>0 and count>=1 and count==math.floor(count))
    sparks[pos.x]=(sparks[pos.x] or 0)+count
  end}
end}
function ac.INIConfig.trackData(name)
  assert(name=='surfaces.ini')
  return {iterate=function(self,prefix)
    assert(prefix=='SURFACE'); return ipairs({'SURFACE_0','SURFACE_3','SURFACE_5'})
  end,get=function(self,section,key,default) assert(key=='KEY'); return keys[section] or default end}
end
function ac.onSessionStart(fn) restart=fn end
function ac.onCarJumped(i,fn) assert(i==0); jump=fn end
function ac.onCarCollision(i,fn) assert(i==0); collision=fn end
io.relative=function(path) return path end
io.load=function(path) assert(path=="map2lap_boundary.csv"); return "19.8,0,26\n19.8,0,-80\n\n-19.8,0,-80\n-19.8,0,26\n" end
car.transform={transformPoint=function(_,p) return p end}
local draws={}
render={DepthMode={ReadOnly=1},BlendMode={AlphaBlend=1},CullMode={None=2}}
function render.setDepthMode(m) assert(m==1) end
function render.setBlendMode(m) assert(m==1) end
function render.setCullMode(m) assert(m==2) end
function render.shaderedQuad(q)
  if q.shader:match("^#define BOUNDARY") then
    assert(math.abs(q.p1.x-19.8)<.06 and math.abs(q.p4.x-19.8)<.06)
    assert(math.abs(q.p1.y-q.p4.y)>4, 'standing wall flare')
    table.insert(draws,{wall=true,level=q.values.gLevel})
    return
  end
  local corners={q.p1,q.p2,q.p3,q.p4}
  local x,y,z=0,0,0
  for _,p in ipairs(corners) do x=x+p.x*.25; y=y+p.y*.25; z=z+p.z*.25 end
  local nearestWheel=math.floor(x/12+.5)
  local depth=-.2*(x-nearestWheel*12)+.979795897*(y-2)
  assert(depth<-.03 and depth>-.12, 'opaque shoulder must depth-mask any overhanging glow')
  for _,p in ipairs(corners) do
    assert(math.abs(-.2*(p.x-x)+.979795897*(p.y-y))<.002, 'patch follows the contact plane')
    assert(math.abs(p.x-x)<5 and math.abs(p.z-z)<5, 'contact stays local')
  end
  table.insert(draws,{x=x,z=z,level=q.values.gLevel})
end
function frame(t) draws={}; script.frameBegin(t,t); script.draw3D(); return #draws end
dofile(arg[1])
assert(frame(.016)==0, 'asphalt and shoulder stay dark')
car.wheels[0].surfaceSectionIndex=3; assert(frame(.016)==0, 'other loose surfaces stay dark')
car.wheels[0].surfaceSectionIndex=5; car.wheels[0].load=0
assert(frame(.016)==0,'airborne wheel is not a contact')
car.wheels[0].load=3000; car.wheels[2].surfaceSectionIndex=5
assert(frame(.016)==2, 'independent left and right wheel contact')
assert(math.abs(draws[1].x)<.1 and math.abs(draws[2].x-24)<.1)
for i=1,60 do frame(1/60) end
assert(sparks[0] and sparks[24] and not sparks[12] and not sparks[36], 'sparks only at field wheel contacts')
local reference=sparks[0]
sparks={}; for i=1,120 do frame(1/120) end
assert(math.abs(sparks[0]-reference)<=2, 'spark rate follows simulated time')
sparks={}; sim.isPaused=true; frame(.2); sim.isPaused=false
car.speedKmh=0; car.velocity:set(0,0,0); frame(.2)
assert(not next(sparks), 'paused and parked cars do not spark')
car.speedKmh=72; car.velocity:set(0,0,-20)
local active=draws[1].level
car.wheels[0].surfaceSectionIndex=0; car.wheels[2].surfaceSectionIndex=-1
car.wheels[0].contactPoint.z=-65
assert(frame(.10)==2 and draws[1].level<active and math.abs(draws[1].z+51.125)<.1, 'afterglow fades at last contact')
assert(frame(1)==0, 'field vanishes after release')
assert(not next(sparks), 'afterglow does not continue shedding sparks')
car.wheels[1].surfaceSectionIndex=5; assert(frame(.02)==1)
jump(); car.wheels[1].surfaceSectionIndex=0; assert(frame(.02)==0, 'teleport clears contact')
car.collisionPosition=vec3(19.77,1,-50); car.collidedWith=1; car.collisionDepth=.03
assert(frame(.016)==0, 'another car is not the perimeter')
car.collidedWith=0; car.collisionPosition=vec3(7.4,1,-50)
assert(frame(.016)==0, 'tunnel wall should not trigger the perimeter')
car.collisionPosition=vec3(0,1,-80)
assert(frame(.016)==0, 'circuit start line between independent rims stays open')
car.collisionPosition=vec3(19.77,1,-50)
assert(frame(.016)==1 and draws[1].wall, 'body contact lights the boundary')
car.collisionDepth=0; assert(frame(.15)==1 and draws[1].level<1)
assert(frame(2)==0, 'wall fade')
collision(); assert(frame(.016)==1 and draws[1].wall, 'catch short impacts between frames')

local live={active=false,ax=19.8,ay=0,az=-46,bx=19.8,by=0,bz=-54}
io.load=function(path) if path=='live.txt' then return 'route shuffle' end end
ac.StructItem={key=function(s) return s end,boolean=function() end,float=function() end}
ac.SharedNamespace={}
ac.connect=function(spec) assert(spec[1]=='Map2LapLiveField'); return live end
dofile(arg[1])
car.wheels[0].surfaceSectionIndex=5
assert(frame(.016)==0, 'planet gravel must stay dark in a Space playlist')
live.active=true
collision()
assert(frame(.016)==2 and draws[2].wall, 'live perimeter and wheel')
live.active=false
assert(frame(.016)==0, 'clear Space glow when leaving the tunnel')
"""
        result = subprocess.run(["luajit", "-", str(ROOT / "src/track/map2lap_forcefield.lua")], input=host,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
