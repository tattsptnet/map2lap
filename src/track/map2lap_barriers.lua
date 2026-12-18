-- Each placement names a pooled KN5 module followed by wall samples in local X order.
-- A sample holds local X, wall XYZ and the horizontal outward axis XZ.
local plan = JSON.parse(io.load(io.relative('map2lap_barriers.json')))
local file = 'map2lap_barriers.kn5'
local root = ac.findNodes('luaRoot:yes')
local library = assert(root:loadKN5(file))
library:setVisible(false)
local templates, active = {}, {}

local function parts(role)
  if templates[role] then return templates[role] end
  local list = {}
  for _,suffix in ipairs({'_body','_glow'}) do
    local name = 'nocol_barrier_'..role..suffix
    local mesh = library:findMeshes(name)
    if mesh:size()>0 then
      -- Read both buffers from CSP: its optimiser can change the vertex order.
      list[#list+1] = {mesh=mesh,name=name}
    end
  end
  templates[role] = list
  return list
end

local function instance(id,role,a,b)
  local holder = root:createNode('M2L_BARRIER_'..id,false)
  local m = holder:getTransformationRaw()
  local scale = 1/(b[1]-a[1])
  m.side:set((b[2]-a[2])*scale,(b[3]-a[3])*scale,(b[4]-a[4])*scale)
  m.up:set(0,1,0)
  m.look:set(a[5],0,a[6])
  m.position:set(a[2],a[3],a[4])
  local model = holder:loadKN5({filename=file,filter='nocol_barrier_'..role..'_?'})
  return {assert(model),holder}
end

local function bend(v,rows)
  local p,n = v.pos,v.normal
  local i = 3
  while i<#rows and rows[i][1]<p.x do i=i+1 end
  local a,b = rows[i-1],rows[i]
  local scale = 1/(b[1]-a[1])
  local t = (p.x-a[1])*scale
  local ox,oz = a[5]+t*(b[5]-a[5]),a[6]+t*(b[6]-a[6])
  local dx = (b[2]-a[2]+p.z*(b[5]-a[5]))*scale
  local dy = (b[3]-a[3])*scale
  local dz = (b[4]-a[4]+p.z*(b[6]-a[6]))*scale
  p.x,p.y,p.z = a[2]+t*(b[2]-a[2])+p.z*ox,a[3]+t*(b[3]-a[3])+p.y,a[4]+t*(b[4]-a[4])+p.z*oz
  -- Inverse transpose of the local basis (along, up, out), including grade.
  local det = dx*oz-dz*ox
  if math.abs(det)<1e-8 then return end
  local u = n.x-dy*n.y
  local nx,nz = (oz*u-dz*n.z)/det,(dx*n.z-ox*u)/det
  local length = math.sqrt(nx*nx+n.y*n.y+nz*nz)
  if length>0 then n.x,n.y,n.z = nx/length,n.y/length,nz/length end
end

local function place(id,rows)
  local role,a,b = rows[1],rows[2],rows[#rows]
  local flip = (b[2]-a[2])*a[6] < (b[4]-a[4])*a[5]
  if #rows==3 and not flip and a[5]==b[5] and a[6]==b[6] then
    return instance(id,role,a,b)
  end
  -- Only curves and reflected caps need their own vertices. Never modify a pooled buffer.
  local refs = {}
  for _,src in ipairs(parts(role)) do
    local v,idx = src.mesh:getVertices(),src.mesh:getIndices()
    for i=0,v:size()-1 do bend(v.raw[i],rows) end
    if flip then
      for i=0,idx:size()-1,3 do idx.raw[i],idx.raw[i+2]=idx.raw[i+2],idx.raw[i] end
    end
    local mesh = root:createMesh(src.name..'_'..id,src.mesh:materialName(),v,idx)
    mesh:setMaterialsFrom(src.mesh):setShadows(false)
    refs[#refs+1] = mesh
  end
  return refs
end

-- Keep several seconds of road in every direction for mirrors, replays and hairpins.
-- Another 100 m before retirement avoids churn around a stationary camera.
local sim = ac.getSim()
local lastX,lastY,lastZ
local pending = {}
function script.update(dt)
  local p = sim.cameraPosition
  if not lastX or (p.x-lastX)^2+(p.y-lastY)^2+(p.z-lastZ)^2>4^2 then
    lastX,lastY,lastZ = p.x,p.y,p.z
    pending = {}
    for id,rows in ipairs(plan) do
      local a = rows[2]
      local d = (a[2]-p.x)^2+(a[3]-p.y)^2+(a[4]-p.z)^2
      if active[id] then
        if d>600^2 then
          for _,ref in ipairs(active[id]) do ref:dispose() end
          active[id] = nil
        end
      elseif d<500^2 then
        pending[#pending+1] = {id=id,d=d}
      end
    end
    table.sort(pending,function(a,b) return a.d>b.d end)
  end
  -- Fill the immediate view on a camera jump. Spread the distant rows over frames.
  for i=1,#pending do
    if i>6 and pending[#pending].d>80^2 then break end
    local id = table.remove(pending).id
    active[id] = place(id,plan[id])
  end
end
