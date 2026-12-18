-- Ice has its own snowfall even in clear weather. Use the weather script's wrapped
-- particle volume and flutter, with a single camera-facing mesh and no glass deposits.
local sim = ac.getSim()
local live = io.load(io.relative('live.txt')) and ac.connect({ac.StructItem.key('Map2LapIce'),
  outside=ac.StructItem.boolean(),underwater=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
local marine = not live and io.load(io.relative('map2lap_swim.json'))~=nil
local count = marine and 896 or 4608  -- Moderate snow in the same 28 × 14 × 28 m volume as weather.lua.
local vertices, indices = ac.VertexBuffer(4*count), ac.IndicesBuffer(6*count)
local raw, seed = vertices.raw, 173
local function rand()
  seed = seed*16807%2147483647
  return seed/2147483647
end
local px, py, pz, weight, phase = {}, {}, {}, {}, {}
for i=0,count-1 do
  px[i],py[i],pz[i],weight[i],phase[i] = rand()*28,rand()*14,rand()*28,rand(),rand()*6.283
  local b = i*4
  indices:set(i*6+1,b); indices:set(i*6+2,b+1); indices:set(i*6+3,b+2)
  indices:set(i*6+4,b); indices:set(i*6+5,b+2); indices:set(i*6+6,b+3)
  for c=0,3 do
    local v = raw[b+c]
    v.normal.y, v.uv.x = 1, (c<2 and -1 or 1)
    -- Vertex edits do not update bounds. Start with a box covering the entire road.
    local far = c%2==0 and -50000 or 50000
    v.pos.x,v.pos.y,v.pos.z = far,far,far
  end
end
local holder = ac.findNodes('luaRoot:yes'):createNode('M2L_FLURRY',false)
local mesh = holder:createMesh('M2L_FLAKES','M2L_FLAKES',vertices,indices,false,false)
mesh:setVisible(false)
local batch = {mesh=mesh, transform=mat4x4.identity(), async=true, shader=[[
float4 main(PS_IN pin) {
  float2 q = float2(pin.Tex.x, frac(pin.Tex.y)*2-1);
  float opacity = floor(pin.Tex.y)*.01;
  float r = dot(q,q);
  float core = exp(-2.6*r)*(1-smoothstep(.35,1,r));
  return float4(float3(.71,.91,1.12)*gWhiteRefPoint, core*opacity);
}
]]}
local clock, visible = 0,false
local down = vec3(0,-1,0)
local function outside(camera)
  if marine then return true end
  if live then return live.outside end
  -- The two-sided collision lining covers the entire apron. A downward ray from
  -- above the bore stops at eye height, so the deck itself cannot hide flakes.
  return render.createRay(vec3(camera.x,camera.y+32,camera.z),down,32):physics() <= 0
end

local function corner(k,x,y,z,v)
  local p = raw[k]
  p.pos.x,p.pos.y,p.pos.z,p.uv.y = x,y,z,v
end
local sin,cos,min,max = math.sin,math.cos,math.min,math.max
local function drift(camera)
  local look,side,up = sim.cameraLook,sim.cameraSide,sim.cameraUp
  local pxScale = 2*math.tan(sim.cameraFOV*math.pi/360)/max(1,sim.windowHeight)
  local wind = clock*(marine and .12 or .82)+1.6*sin(clock*.63)
  for i=0,(marine and 896 or count)-1 do
    local w,ph,b = weight[i],phase[i],4*i
    local x = (px[i]+wind+sin(clock*(.8+w)+ph)*.18-camera.x+14)%28-14
    local y = (py[i]-clock*(.45+w*.85)*(marine and .16 or 1)-camera.y+7)%14-7
    local z = (pz[i]+cos(clock*.65+ph)*.15-camera.z+14)%28-14
    local d2 = x*x+y*y+z*z
    if d2>2 and d2<196 and x*look.x+y*look.y+z*look.z>0 then
      local d = math.sqrt(d2)
      -- Preserve a soft core at distance. Cap the closest flakes at 14 pixels.
      local pixel = d*pxScale
      local r = min(pixel*7,max(.005+w*w*.018,pixel*1.65))
      local a = math.floor((marine and 13+21*w or 44+42*w)*min(1,(14-d)/4,(d-1.4)/1.2))
      local sx,sy,sz = side.x*r,side.y*r,side.z*r
      local h = r*(.83+.28*sin(ph+clock))
      local ux,uy,uz = up.x*h,up.y*h,up.z*h
      x,y,z = x+camera.x,y+camera.y,z+camera.z
      corner(b,x-sx-ux,y-sy-uy,z-sz-uz,a+.001)
      corner(b+1,x-sx+ux,y-sy+uy,z-sz+uz,a+.999)
      corner(b+2,x+sx+ux,y+sy+uy,z+sz+uz,a+.999)
      corner(b+3,x+sx-ux,y+sy-uy,z+sz-uz,a+.001)
    else
      for k=b,b+3 do corner(k,0,-10000,0,0) end
    end
  end
  mesh:alterVertices(vertices)
end

function script.frameBegin(dt,gameDT)
  clock = clock+gameDT
  if live and live.underwater~=marine then
    marine=live.underwater
    -- Clear the surplus ice quads on entry to the smaller marine volume.
    if marine then
      for i=896*4,count*4-1 do corner(i,0,-10000,0,0) end
    end
  end
  visible = outside(sim.cameraPosition)
  if visible then drift(sim.cameraPosition) end
end
function script.draw3D()
  if not visible then return end
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setCullMode(render.CullMode.None)
  render.setDepthMode(render.DepthMode.ReadOnly)
  render.mesh(batch)
end
