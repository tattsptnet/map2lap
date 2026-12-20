-- Simulate CSP at noon, at dusk and at night and read what the panorama's shader is given.
script = {}
io.relative = function(path) return path end
local function vec(x,y,z)
  local v = {x=x,y=y,z=z}
  function v:set(a,b,c) if b then self.x,self.y,self.z=a,b,c else self.x,self.y,self.z=a.x,a.y,a.z end return self end
  return v
end
vec3 = function(x,y,z) return vec(x or 0,y or 0,z or 0) end
local sun = vec3(0,1,0)
local sim = {cameraPosition=vec3(100,50,-300),rainIntensity=0}
local quads = {}
render = {DepthMode={ReadOnlyLessEqual=1},BlendMode={AlphaBlend=1},CullMode={None=1},
  setDepthMode=function() end,setBlendMode=function() end,setCullMode=function() end,
  shaderedQuad=function(d) quads[#quads+1]={values=d.values,y=d.p1.y} end}
ac = {SkyFeature={Sun=0},getSim=function() return sim end,
  getSkyFeatureDirection=function() return sun end}
dofile(arg[1])
local function draw(x,y,z)
  sun:set(x,y,z)
  quads = {}
  script.draw3D()
  return quads[1].values
end
-- The sun stands in the east (+x), 45 degrees high: a quarter turn right of north (-z).
local noon = draw(.707,.707,0)
assert(#quads==6)
assert(math.abs(noon.gHeading-.25)<.001,noon.gHeading)
assert(noon.gDay==1 and noon.gLight==1)
-- The mountains stay where they are when the sun moves on.
local late = draw(0,.5,.86)
assert(math.abs(late.gHeading-.25)<.001)
local night = draw(0,-.5,.86)
assert(night.gDay==0 and night.gLight>0 and night.gLight<.1)
sim.rainIntensity = 1
assert(draw(.707,.707,0).gDay==0)
