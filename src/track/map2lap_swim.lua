-- Retain a complete rest pose. Streamed pieces use local coordinates, installed
-- schools use track coordinates. Neither accumulates vertex edits over time.
local swim = {}
do
  local sim = ac.getSim()
  local sin,cos = math.sin,math.cos

  -- Start of flexible spine, length to tail and tip excursion, in Blender metres.
  local tails = {shark={-5,21.8,3.35},whale={-3,17,2.85},hammerhead={-1,7,1.3},
    bannerfish={-.27,2.58,.48},barracuda={-.6,3.7,.64},sardine={-.15,1.08,.22},shoal={-.55,3.31,.56}}

  local function bind(s)
    local buffer = s.mesh:getVertices()
    if not buffer then return false end
    s.time,s.pose,s.motion,s.buffer = 0,{},{},buffer
    for id,f in ipairs(s.fish) do
      -- Older installs store only origin, heading, scale and roll.
      local pace = f[6] or .1*sin((id-1)*2.4)
      local beat = f[7] or (#s.fish>1 and math.sqrt(1.2/f[4]) or 1)
      -- Translate each figure eight by the fish's rank offset. Without that
      -- offset the entire formation would converge on the same centre twice.
      local x,z = f[1]-s.x,f[2]-s.z
      local radius = s.radius or (#s.fish>1 and .72 or 1)*math.sqrt(x*x+z*z)
      local rx,rz = -radius*sin(f[3]),radius*cos(f[3])
      s.motion[id] = {pace=pace,beat=beat,escape=0,x0=f[1]-rx,z0=f[2]-rz,rx=rx,rz=rz}
    end
    for i=0,buffer:size()-1 do
      local v = buffer.raw[i]
      local id = math.floor(v.uv.x)
      local f = s.fish[id+1]
      if not f then s.buffer=nil; return false end
      local x,y,z = v.pos.x-f[1],v.pos.y,v.pos.z-f[2]
      local dx,dz = cos(f[3]),sin(f[3])
      local scale,roll = f[4],f[5]
      local along,across = (x*dx+z*dz)/scale,(z*dx-x*dz)/scale
      local amplitude,phase,ax,ay,az
      if s.kind=='manta' then
        local span = math.min(1,math.abs(across)/12)
        amplitude,phase = scale*3.4*span*span,-1.6*span-.07*along
        ax,ay,az = -dz*sin(roll),cos(roll),dx*sin(roll)
      else
        local tail = tails[s.kind] or tails.shoal
        local u = math.max(0,math.min(1,(along-tail[1])/tail[2]))
        amplitude,phase = scale*tail[3]*u*u,id*2.4-3.1*u
        ax,ay,az = -dz*cos(roll),-sin(roll),dx*cos(roll)
        if s.kind=='octopus' then
          -- Each arm occupies one eighth of the wrap. Its wave travels from
          -- the eyes to the curl, in a plane radial to the mantle.
          local arm = math.floor((v.uv.x-id)*8)
          local a = arm*math.pi/4+.22-roll
          local reach = math.max(0,math.min(1,(along+1.35)/13))
          amplitude,phase = scale*1.72*reach,arm*2.4-5*reach
          ax,ay,az = dz*cos(a),sin(a),-dx*cos(a)
        elseif s.kind=='mola' then
          -- The dorsal and anal fins scull together above and below a rigid disc.
          local span = math.max(0,(math.abs(v.uv.y-.5)*18-3.45)/5.02)
          amplitude,phase = scale*1.65*span,-1.2*span
        elseif s.kind=='whale' then
          ax,ay,az = -dz*sin(roll),cos(roll),dx*sin(roll)
        elseif s.kind=='turtle' then
          -- The forward paddles sweep down and back outside the carapace.
          amplitude = scale*math.max(0,math.abs(across)-1.34)*.62
          phase = -.33*math.abs(across)
          ax,ay,az = .35*dx,1,.35*dz
        end
      end
      s.pose[i] = {x,y,z,v.normal.x,v.normal.z,ax,ay,az,amplitude*cos(phase),amplitude*sin(phase),s.motion[id+1]}
    end
    return true
  end

  local function advance(s,step,car)
    local large = s.kind=='shark' or s.kind=='manta'
    local clock = s.time
    local blend = math.min(1,clock/.6)
    for id,f in ipairs(s.fish) do
      local m = s.motion[id]
      -- A bounded phase wobble keeps neighbouring fish in sight even on long laps.
      local t = clock*s.omega*(large and 1.25 or 1)+blend*m.pace*sin(clock*.63+id)
      local x,z = m.rx,m.rz
      local a,b = cos(t),.5*sin(2*t)
      m.x,m.z = m.x0+a*x-b*z,m.z0+b*x+a*z
      -- Rotate local -X along the tangent, including through both centre crossings.
      local c,r = cos(2*t),sin(t)
      local length = math.sqrt(c*c+r*r)
      m.c,m.r = c/length,r/length
      local phase = s.phase+clock*s.beat*m.beat*(large and 1.12 or 1)
      m.a,m.b = blend*sin(phase),blend*cos(phase)
      m.heave = blend*.62*sin(s.phase+clock*.79+(id-1)*2.4)
      if car and (#s.fish>1 or s.kind=='shoal' or s.kind=='tang') then
        -- Fish alongside the glass are already tens of metres from the driver.
        -- Flee upwards to stay clear of both the tube and the local shelf.
        local dx,dz = (s.worldX or m.x)-car.x,(s.worldZ or m.z)-car.z
        local near = math.max(0,1-math.sqrt(dx*dx+dz*dz)/95)
        m.escape = m.escape+(near-m.escape)*math.min(1,step*(near>m.escape and 5 or 1.4))
        m.heave = m.heave+(3.5+4*m.pace)*m.escape
      end
    end
  end

  -- Start a large swimmer four seconds before it reaches full pace at 216 km/h.
  -- Even at 600 m a whale is still visible through the glass on a long straight.
  local fullRange,outerRange = 600,840
  function swim.move(s,dt,car)
    if dt<=0 or sim.isPaused then return end
    local camera = sim.cameraPosition
    local distance = math.sqrt((camera.x-(s.worldX or s.x))^2+(camera.z-(s.worldZ or s.z))^2)
    if distance>=outerRange then return end
    -- Beyond the reef individual strokes cover only a few pixels. Limit uploads
    -- there, keeping elapsed simulation time and the first visible frame intact.
    s.pending=(s.pending or 0)+math.min(dt,.05)
    -- Thirty uploads per second suffice beyond 420 m, where fin strokes are small on screen.
    local interval = distance>420 and 1/30 or 1/84
    if s.buffer and distance>115 and s.pending<interval then return end
    if not s.buffer and not bind(s) then return end
    local t = math.min(1,(outerRange-distance)/(outerRange-fullRange))
    local step = math.min(s.pending,.05)*t*t*(3-2*t)
    s.pending=0
    s.time = s.time+step
    advance(s,step,car)
    local raw = s.buffer.raw
    for i=0,s.buffer:size()-1 do
      local w = s.pose[i]
      local m = w[11]
      local bend = m.a*w[9]+m.b*w[10]
      local x,z = w[1]+w[6]*bend,w[3]+w[8]*bend
      local p,n = raw[i].pos,raw[i].normal
      p.x,p.y,p.z = m.x+m.c*x-m.r*z,w[2]+m.heave+w[7]*bend,m.z+m.r*x+m.c*z
      n.x,n.z = m.c*w[4]-m.r*w[5],m.r*w[4]+m.c*w[5]
    end
    s.mesh:alterVertices(s.buffer)
  end

  if not streamingOcean then
    local schools = {}
    for name,s in pairs(JSON.parse(io.load(io.relative('map2lap_swim.json')) or '{}')) do
      s.mesh = ac.findMeshes(name)
      if s.mesh:size()==1 then schools[#schools+1]=s end
    end
    function script.frameBegin(dt,gameDT)
      local car = ac.getCar and ac.getCar(0)
      for _,s in ipairs(schools) do swim.move(s,gameDT,car and car.position) end
    end
  end
end
