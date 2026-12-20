-- What moves above the Alpine pass: the cabins of the cable car, paragliders, balloons and buzzards. Their models are in
-- map2lap_alpine.kn5 and their ways in map2lap_alpineair.json: both ropes as evenly spaced points from the valley to the
-- top, and per flyer the circle it turns in.
local plan = JSON.parse(io.load(io.relative('map2lap_alpineair.json')))
local root = ac.findNodes('luaRoot:yes')
local sim = ac.getSim()
local elapsed = 0

-- A balloon is as big as a house; a buzzard is a dot beyond 500 m.
local ranges = {cabin=1600,glider=2000,balloon=4000,buzzard=500}
local movers = {}

local function length(a,b) return math.sqrt((a[1]-b[1])^2+(a[2]-b[2])^2+(a[3]-b[3])^2) end
local rope = 0
if #plan.up>1 then
  local n = #plan.up-1
  local step = length(plan.up[2],plan.up[3] or plan.up[1])
  rope = n*step
  -- A cabin's way leads up one rope, round the bull wheel of the station in a half circle, down the other and round again.
  local r = length(plan.up[1],plan.down[1])/2
  local turn = math.pi*r
  local function cabin(offset)
    return function(m)
      local d = (elapsed*plan.speed+offset)%(2*(rope+turn))
      local from,to,back = plan.up,plan.down,false
      if d>rope+turn then from,to,back,d = plan.down,plan.up,true,d-rope-turn end
      local x,y,z,dx,dz
      if d<rope then
        -- Both ropes are listed from the valley up; the way down reads its own from the end.
        local at = back and rope-d or d
        local i = math.min(math.floor(at/step),n-1)
        local a,b,t = from[i+1],from[i+2],at/step-i
        local sign = back and -1 or 1
        dx,dz = (b[1]-a[1])*sign,(b[3]-a[3])*sign
        x,y,z = a[1]+(b[1]-a[1])*t,a[2]+(b[2]-a[2])*t,a[3]+(b[3]-a[3])*t
      else
        local e,p = back and 1 or n+1,back and 2 or n
        local a,b,before = from[e],to[e],from[p]
        local fx,fz = a[1]-before[1],a[3]-before[3]
        local f = math.sqrt(fx*fx+fz*fz)
        fx,fz = fx/f,fz/f
        local cx,cz,ox,oz = (a[1]+b[1])/2,(a[3]+b[3])/2,(a[1]-b[1])/2,(a[3]-b[3])/2
        local c,s = math.cos((d-rope)/r),math.sin((d-rope)/r)
        x,y,z = cx+ox*c+fx*r*s,a[2],cz+oz*c+fz*r*s
        dx,dz = -ox/r*s+fx*c,-oz/r*s+fz*c
      end
      local flat = math.sqrt(dx*dx+dz*dz)
      dx,dz = dx/flat,dz/flat
      m.side:set(dz,0,-dx)
      m.up:set(0,1,0)
      m.look:set(dx,0,dz)
      m.position:set(x,y,z)
    end
  end
  local middle = plan.up[math.floor(#plan.up/2)+1]
  for i=1,plan.cabins do
    movers[#movers+1] = {model='cabin',x=middle[1],y=middle[2],z=middle[3],reach=rope/2,move=cabin((i-1)*2*(rope+turn)/plan.cabins)}
  end
end

for _,f in ipairs(plan.flyers) do
  movers[#movers+1] = {model=f.model,x=f.x,y=f.y,z=f.z,reach=f.r,move=function(m)
    local a = f.phase+f.turn*elapsed*f.speed/f.r
    local c,s = math.cos(a),math.sin(a)
    local lx,lz = -s*f.turn,c*f.turn
    if f.model=='balloon' then lx,lz = 0,1 end
    -- Up leans towards the middle of the circle; side = up x look.
    local ux,uy,uz = -c*math.sin(f.bank),math.cos(f.bank),-s*math.sin(f.bank)
    m.side:set(uy*lz,uz*lx-ux*lz,-uy*lx)
    m.up:set(ux,uy,uz)
    m.look:set(lx,0,lz)
    m.position:set(f.x+f.r*c,f.y+f.bob*math.sin(elapsed*.11+f.phase*3),f.z+f.r*s)
  end}
end

function script.update(dt)
  if not sim.isPaused then elapsed = elapsed+dt end
  local p = sim.cameraPosition
  for _,v in ipairs(movers) do
    local d = math.sqrt((v.x-p.x)^2+(v.y-p.y)^2+(v.z-p.z)^2)-v.reach
    local far = ranges[v.model]
    if v.holder then
      if d>far+80 then
        v.node:dispose()
        v.holder:dispose()
        v.holder = nil
      end
    elseif d<far then
      v.holder = root:createNode('M2L_ALPINE_AIR',false)
      v.node = assert(v.holder:loadKN5({filename='map2lap_alpine.kn5',filter='nocol_alpine_'..v.model..'_?'}))
      v.pose = v.holder:getTransformationRaw()
    end
    if v.holder then v.move(v.pose) end
  end
end
