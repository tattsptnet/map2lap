-- Two mirrors ahead, one behind. Draw the sky on both, capture cars only once.
script,sim={},{}
local vector={}
vector.__index=vector
function vec3(x,y,z) return setmetatable({x=x,y=y,z=z},vector) end
rgb=vec3
function rgbm(r,g,b,a) return {r,g,b,a} end
function vector.__sub(a,b) return vec3(a.x-b.x,a.y-b.y,a.z-b.z) end
function vector.__mul(a,s) return vec3(a.x*s,a.y*s,a.z*s) end
function vector:dot(b) return self.x*b.x+self.y*b.y+self.z*b.z end
function vector:lengthSquared() return self:dot(self) end
function vector:normalize() return self*(1/math.sqrt(self:lengthSquared())) end
function vector:clone() return self*1 end
local function noop() end
local mirrors={setRotation=noop}
local hidden={}
local fixed=0
local function legacyFrame()
  local data={}
  for i=0,227 do
    data[i]={pos=vec3(i,2,i%2==0 and -.035 or -.1),normal=vec3(0,0,1)}
  end
  data[228]={pos=vec3(2,3,-.035),normal=vec3(1,0,0)}
  data[229]={pos=vec3(4,5,-1.18),normal=vec3(0,0,-1)}
  return {getVertices=function()return {raw=data,size=function()return 230 end}end,
    alterVertices=function(_,buffer)
      for i=0,227 do assert((buffer.raw[i].pos-data[0].pos):lengthSquared()==0,'solid cap left over') end
      assert(data[228].pos.x==2 and data[229].pos.x==4,'keep the bezel and back')
      fixed=fixed+1
    end}
end
for i,z in ipairs({-150, -60, 320}) do
  local m={position=vec3(0,19,z),side=vec3(1,0,0),look=vec3(0,0,1),up=vec3(0,1,0)}
  local mesh={id=i,setVisible=function(_,visible)hidden[i]=not visible end}
  mirrors[i]={getWorldTransformationRaw=function()return m end,
    findMeshes=function(_,name)
      if name=='nocol_orbital_mirror' then return legacyFrame() end
      assert(name=='nocol_orbital_mirror_face');return mesh
    end}
end
function mirrors:at(i) return self[i] end
local repaired=0
local function exhaust(legacy)
  local data={}
  local count=0
  local function add(z,u,v,n)
    data[count]={pos=vec3(7,2,z),uv={x=u,y=v},normal=vec3(0,0,n)}
    count=count+1
  end
  add(17,.2,.4,1) -- navigation light
  if legacy then
    add(27,.1,.496,0)
    add(27.1,.1,.254,0)
    for i=1,4*48 do add(27.1,.125,.375,1) end
  end
  for i=1,4*48 do add(27.15,.625,.125,1) end
  return {getVertices=function()return {raw=data,size=function()return count end}end,
    alterVertices=function(_,buffer)
      assert(legacy and data[0].pos.z==17 and data[1].pos.z==27)
      assert(data[2].pos.z==data[3].pos.z and data[3].pos.z>27.5,'plasma flush with casing')
      assert(data[3].uv.x==.625 and data[3].uv.y==.125,'lost radial lens')
      assert(data[count-1].pos.x==0,'second plasma cap still visible')
      repaired=repaired+1
    end}
end
local nozzles={exhaust(true),exhaust(false),at=mirrors.at,setMaterialProperty=noop}
local isolated,texture
function nozzles:ensureUniqueMaterials() isolated=true end
function nozzles:setMaterialTexture(name,path)
  assert(isolated and name=='txDiffuse','leave the mirror and wheel textures alone')
  texture=path
end
io.fileExists=function(path) return path=='map2lap_plasma.png' end
local updates,draws,created,visible=0,0,0,true
local clear,alpha,near,far,eye
sim.cameraPosition=vec3(4,2,0)
io.relative=function(path)return path end
ac={StructItem={key=noop,float=noop,boolean=noop},SharedNamespace={},connect=function()return {} end,
  findNodes=function(filter)
    if filter=='M2L_MIRROR_?' then return mirrors end
    return {setRotation=noop,append=function(self,t) return self end}
  end,findMeshes=function(name)
    if name=='nocol_orbital_carrier_lit' then return nozzles end
    return {setMaterialProperty=noop}
  end,
  onRelease=function(fn) release=fn end,
  GeometryShot=function()
    created=created+1
    return {setClippingPlanes=function(_,a,b) near,far=a,b end,
      setClearColor=function(_,c) clear=c end,setOpaqueAlphaFix=function(_,v)alpha=v end,
      dispose=function()created=created-1 end,
      depth=function()return 'depth' end,
      update=function(_,p,look,up,fov)
        eye=p
        assert(look.z==1 and up.y==1)
        if sim.cameraPosition.z==0 then
          assert(p.x==4 and p.y==2 and p.z==-120)
          assert(fov>50 and fov<60)
        end
        updates=updates+1
      end,
      viewMatrix=function()
        -- Rear view camera axes, deliberately not the same as the mesh axes.
        return {transformVector=function(_,v)return vec3(-v.x,v.y,-v.z)end}
      end,
      projectionMatrix=function()
        return {row1={x=2},row2={y=2},row3={z=-far/(far-near),w=-1},row4={z=-far*near/(far-near)}}
      end}
  end}
function vec2(x,y) return {x=x,y=y} end
local blend={}
render={isVisible=function()return visible end,DepthMode={},BlendMode={},CullMode={},
  setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  mesh=function(pass)
    assert(pass.textures.txNebula=='map2lap_nebula.jpg','distant mirrors need a reflected sky')
    assert(pass.shader:find('reflect%(') and not pass.shader:find('clip%('),'sky must fill outside the capture')
    local v=pass.values
    blend[pass.mesh.id]=v.gMix
    if v.gMix>0 then
      assert(pass.textures.txMirror and pass.textures.txDepth=='depth')
      assert(v.gCapture.z==eye.z and v.gDepth.x>1 and v.gDepth.y<0)
      assert(v.gRight.x==-1 and v.gUp.y==1 and v.gForward.z==1)
      assert(clear[4]==0 and alpha and far-near>600)
    end
    draws=draws+1
    return true
  end}
dofile('src/track/map2lap_orbital.lua')
local function frame() script.frameBegin(.01,.01);script.draw3D() end
for i=1,10 do frame() end
assert(fixed==3,'repair each old frame once')
assert(repaired==1,'repair just the older exhaust')
assert(texture=='map2lap_plasma.png','missing ring artwork on an existing track')
assert(updates>=2 and updates<=4 and draws==20 and created==1)
assert(blend[2]==1 and blend[1]==0 and not blend[3] and hidden[1] and hidden[2])
sim.cameraPosition.z=140
frame()
assert(blend[2]>0 and blend[2]<1,'fade on approach')
sim.cameraPosition.z=180
frame()
assert(blend[2]==0 and blend[1]==0,'sky beyond the camera budget')
sim.cameraPosition.z=-90
frame()
assert(blend[1]==1 and created==1 and eye.z==-210,'handoff to the second mirror')
local last,previous=updates,draws
visible=false
for i=1,10 do frame() end
assert(draws==previous and updates==last)
release()
assert(created==0)
