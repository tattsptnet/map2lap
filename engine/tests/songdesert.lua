-- Simulate one installed oil field and check both ends of the connecting rod.
local pose, drawn = {}, 0
function vec3(x,y,z) return {x=x,y=y,z=z} end
sim = {cameraPosition=vec3(0,0,0), cameraSide=vec3(1,0,0), cameraUp=vec3(0,1,0)}
script = {}
function io.relative(s) return s end
function io.load(s)
  if s=='map2lap_desert.csv' then return 'pump,0,0,0,0\nsand,1,2,0,6\nflare,2,12,16,30\n' end
end
ac = {findNodes=function(name)
  local p = {}
  pose[name] = p
  function p:setRotation(axis, angle) assert(axis.z==1); self.angle=angle end
  function p:setPosition(v) self.pos=v end
  return p
end}
local function noop() end
render = {DepthMode={}, BlendMode={}, CullMode={}, setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  shaderedQuad=function(q) assert(q.p1.x==q.p1.x); drawn=drawn+1 end}
dofile('src/track/map2lap_desert.lua')
for i=1,160 do
  script.frameBegin(.1,.1)
  local b,c,l=pose.M2L_BEAM_0,pose.M2L_CRANK_0,pose.M2L_LINK_0
  local function near(x,y) assert(math.abs(x-y)<1e-5) end
  near(l.pos.x,-4.15+.95*math.cos(c.angle))
  near(l.pos.y,2.3+.95*math.sin(c.angle))
  near(l.pos.x-3.4*math.sin(l.angle),-3.2*math.cos(b.angle))
  near(l.pos.y+3.4*math.cos(l.angle),5.7-3.2*math.sin(b.angle))
end
script.draw3D()
assert(drawn>=3)
