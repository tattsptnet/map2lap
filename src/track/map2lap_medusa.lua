-- Each integer U repeat identifies one bell and its filaments after CSP reorders
-- the mesh. Keep its resting pose in the KN5, including when scripts are disabled.
local medusa = {}
do
  local sim = ac.getSim()
  local sin,cos = math.sin,math.cos

  local function bind(s)
    local buffer = s.mesh:getVertices()
    if not buffer then return false end
    local groups = {}
    for i=0,buffer:size()-1 do
      local v = buffer.raw[i]
      local id,p = math.floor(v.uv.x),v.pos
      local g = groups[id]
      if not g then
        g = {x=p.x,y=p.y,z=p.z,r=p.x,h=p.y,b=p.z}
        groups[id] = g
      end
      g.x,g.y,g.z = math.min(g.x,p.x),math.min(g.y,p.y),math.min(g.z,p.z)
      g.r,g.h,g.b = math.max(g.r,p.x),math.max(g.h,p.y),math.max(g.b,p.z)
    end
    local pose = {}
    for i=0,buffer:size()-1 do
      local v = buffer.raw[i]
      local id,p = math.floor(v.uv.x),v.pos
      local g = groups[id]
      local height = math.max(.01,g.h-g.y)
      local x,y,z = p.x-(g.x+g.r)*.5,p.y-g.y-.65*height,p.z-(g.z+g.b)*.5
      local tail = math.max(0,-y/(.65*height))
      -- Two quadrature poses, as in the Blender preview. The tips lag half a stroke.
      local w = {p.x,p.y,p.z}
      for j=0,1 do
        local phase = id*2.1+j*math.pi/2
        local beat = sin(phase-2.8*tail)
        w[4+j*3] = -.14*x*beat+.10*height*tail*tail*cos(phase-3.4*tail)
        w[5+j*3] = .055*height*cos(phase)+.10*math.max(0,y)*beat
        w[6+j*3] = -.14*z*beat
      end
      pose[i] = w
    end
    s.pose,s.buffer = pose,buffer
    return true
  end

  function medusa.move(s,dt)
    if dt<=0 or sim.isPaused then return end
    local camera = sim.cameraPosition
    local distance = math.sqrt((camera.x-s.x)^2+(camera.z-s.z)^2)
    -- Ease to rest before the bells are too small to see the pulse. Advance
    -- local time only while nearby, so a returning camera never sees a jump.
    if distance>=260 or (not s.buffer and not bind(s)) then return end
    s.time = (s.time or 0)+math.min(dt,.05)*math.min(1,(260-distance)/90)
    local phase = s.time*math.pi*2/3+s.phase
    local blend = math.min(1,s.time/.6)
    local a,b = blend*sin(phase),blend*cos(phase)
    for i=0,s.buffer:size()-1 do
      local p,w = s.buffer.raw[i].pos,s.pose[i]
      p.x = w[1]+a*w[4]+b*w[7]
      p.y = w[2]+a*w[5]+b*w[8]
      p.z = w[3]+a*w[6]+b*w[9]
    end
    s.mesh:alterVertices(s.buffer)
  end

  if not streamingMedusa then
    local meshes = ac.findMeshes('nocol_alien_medusa_?')
    local shoals = {}
    for i=1,#meshes do
      local mesh = meshes:at(i)
      local lo,hi = mesh:getStaticAABB()
      shoals[i] = {mesh=mesh,x=(lo.x+hi.x)/2,z=(lo.z+hi.z)/2,phase=i*1.72}
    end
    function script.frameBegin(dt,gameDT)
      for _,s in ipairs(shoals) do medusa.move(s,gameDT) end
    end
  end
end
