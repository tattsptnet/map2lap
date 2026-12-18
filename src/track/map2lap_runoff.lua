-- Each row holds the model, foot XYZ, up and local +Z. Only fly props add radius and height.
local plan = JSON.parse(io.load(io.relative('map2lap_runoff.json')))
local root = ac.findNodes('luaRoot:yes')
local sim = ac.getSim()
local active, pending, targets, flying = {}, {}, {}, {}

local function place(id)
  local r = plan[id]
  local holder = root:createNode('M2L_RUNOFF_'..id,false)
  local m = holder:getTransformationRaw()
  m.position:set(r[2],r[3],r[4])
  m.up:set(r[5],r[6],r[7])
  m.look:set(r[8],r[9],r[10])
  m.side:set(r[6]*r[10]-r[7]*r[9],r[7]*r[8]-r[5]*r[10],r[5]*r[9]-r[6]*r[8])
  local model = holder:loadKN5({filename='map2lap_runoff.kn5',filter='nocol_runoff_'..r[1]..'_?'})
  active[id] = {model=assert(model),holder=holder}
  if r[11] then targets[id] = r end
end

local function release(id)
  local obj = active[id]
  obj.model:dispose()
  obj.holder:dispose()
  active[id], targets[id], flying[id] = nil, nil, nil
end

-- Keep the same view distance and retirement margin as the barriers.
local lastX,lastY,lastZ
local function stream(p)
  if not lastX or (p.x-lastX)^2+(p.y-lastY)^2+(p.z-lastZ)^2>4^2 then
    lastX,lastY,lastZ = p.x,p.y,p.z
    pending = {}
    for id,r in ipairs(plan) do
      local d = (r[2]-p.x)^2+(r[3]-p.y)^2+(r[4]-p.z)^2
      if active[id] then
        if d>600^2 then release(id) end
      elseif d<500^2 then
        pending[#pending+1] = {id=id,d=d}
      end
    end
    table.sort(pending,function(a,b) return a.d>b.d end)
  end
  -- As with the bays, fill the near view on camera jumps and spread the rest over frames.
  for i=1,#pending do
    if i>6 and pending[#pending].d>80^2 then break end
    place(table.remove(pending).id)
  end
end

-- Clip the last frame of travel to the car's box on each local axis. A single position
-- sample can skip the entire prop on a fast pass or during a slow frame.
local function clip(lo,hi,axis,offset,extent,x,y,z,v,dt)
  local d = x*axis.x+y*axis.y+z*axis.z-offset
  local step = (v.x*axis.x+v.y*axis.y+v.z*axis.z)*dt
  if step==0 then
    if math.abs(d)>extent then return 1,0 end
    return lo,hi
  end
  local a,b = (-extent-d)/step,(extent-d)/step
  return math.max(lo,math.min(a,b)),math.min(hi,math.max(a,b))
end

local function hit(car,r,dt)
  local p,v = car.position,car.velocity
  local x,y,z = r[2]-p.x,r[3]-p.y,r[4]-p.z
  local size,c = car.aabbSize,car.aabbCenter
  local radius,h = r[11],r[12]*.5
  -- Test the centre of the upright prop against the car expanded by its footprint.
  x,y,z = x+r[5]*h,y+r[6]*h,z+r[7]*h
  local lo,hi = clip(0,1,car.side,c.x,size.x*.5+radius,x,y,z,v,dt)
  if lo>hi then return false end
  lo,hi = clip(lo,hi,car.look,c.z,size.z*.5+radius,x,y,z,v,dt)
  if lo>hi then return false end
  lo,hi = clip(lo,hi,car.up,c.y,size.y*.5+h,x,y,z,v,dt)
  return lo<=hi
end

local function strike(car,dt)
  local v = car.velocity
  local speed = math.sqrt(v.x*v.x+v.y*v.y+v.z*v.z)
  if speed==0 then return end
  for id,r in pairs(targets) do
    if hit(car,r,dt) then
      -- Light debris takes a fraction of the car's momentum. Limit the kick to a
      -- roughly three-metre arc so it stays visible even at racing speed.
      local lift = math.min(7.5,2+speed*.16)
      flying[id] = {time=0,vx=v.x*.35,vy=lift+v.y*.35,vz=v.z*.35,spin=lift*2}
      targets[id] = nil
    end
  end
end

local function tumble(id,f,dt)
  local r = plan[id]
  f.time = f.time+dt
  local t = f.time
  local y = (f.vy-4.905*t)*t
  if y < -r[12]-r[11] then
    -- Keep it gone until the camera leaves this stretch.
    active[id].holder:setVisible(false)
    flying[id] = nil
    return
  end
  local m = active[id].holder:getTransformationRaw()
  local c,s = math.cos(f.spin*t),math.sin(f.spin*t)
  m.up:set(c*r[5]+s*r[8],c*r[6]+s*r[9],c*r[7]+s*r[10])
  m.look:set(c*r[8]-s*r[5],c*r[9]-s*r[6],c*r[10]-s*r[7])
  -- Spin around the middle, although the Blender pivot is at the foot.
  local h = r[12]*.5
  m.position:set(r[2]+f.vx*t+h*(r[5]-m.up.x),r[3]+y+h*(r[6]-m.up.y),r[4]+f.vz*t+h*(r[7]-m.up.z))
end

function script.update(dt)
  stream(sim.cameraPosition)
  local step = sim.dt
  if step<=0 then return end
  for i=0,sim.carsCount-1 do
    local car = ac.getCar(i)
    if car and car.isActive then strike(car,step) end
  end
  for id,f in pairs(flying) do tumble(id,f,step) end
end
