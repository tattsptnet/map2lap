-- Only the invisible runoff uses GRAVEL on a music stage. Resolve its AC index
-- by key so a reordered surfaces.ini keeps the contact effect on the same mesh.
local surfaces = ac.INIConfig.trackData('surfaces.ini')
local gravel
for _, section in surfaces:iterate('SURFACE') do
  if surfaces:get(section, 'KEY', '') == 'GRAVEL' then
    gravel = tonumber(section:match('^SURFACE_(%d+)$'))
    break
  end
end

local shader = [[
float4 main(PS_IN pin) {
  float2 localUV = 2 * pin.Tex - 1;
  float r = length(localUV);
  clip(1 - r);
  // A pair of staggered lattices gives regular cells fixed to the track in metres.
  float3 world = pin.PosC + gCameraPosition;
#ifdef BOUNDARY
  // The wall quad follows its contact plane; UVs span the patch on any heading.
  float2 p = pin.Tex * float2(9.5, 6.0);
#else
  float2 p = world.xz * 1.65;
#endif
  float2 tile = float2(1.0, 1.73205);
  float2 a = (frac(p / tile + 0.5) - 0.5) * tile;
  float2 b = (frac(p / tile) - 0.5) * tile;
  float2 cell = abs(dot(a,a) < dot(b,b) ? a : b);
  float edge = 0.5 - max(cell.x, dot(cell, float2(0.5, 0.866025)));
  float aa = max(fwidth(edge), 0.008);
  float wire = 1 - smoothstep(0.018 - aa, 0.018 + aa, edge);
  float crest = 1 - smoothstep(0.0, 0.12, abs(frac(r * 1.45 - gWave) - 0.5));
  float falloff = (1 - smoothstep(0.32, 1, r)) * gLevel;
  float alpha = (0.055 + wire * (0.6 + 0.3 * crest) + 0.10 * crest) * falloff;
  float3 light = lerp(float3(0.06, 1.7, 2.8), float3(1.65, 0.18, 2.45), crest);
  return float4(light, saturate(alpha));
}
]]

local patches = {}
local halfSize = 3.25  -- The flash on the wall around a hit.
-- The glow around a tyre reaches farther ahead, to show past the bonnet from the cockpit.
local ahead, behind, halfWidth = 5.5, 3.25, 3.25
local fadeTime = 0.42
local wave = 0
local sparks = ac.Particles and ac.Particles.Sparks and ac.Particles.Sparks({
  color=rgbm(0.35,0.83,1,3), life=.65, size=.24, directionSpread=.65, positionSpread=.06
})
local sparkVelocity = vec3()
for i = 0, 3 do
  patches[i] = {level=0, sparkRemainder=0, p1=vec3(), p2=vec3(), p3=vec3(), p4=vec3(),
    async=true, shader=shader, values={gLevel=0, gWave=0}}
end
-- The collider is invisible to CSP rendering raycasts. Use its exported footprint to
-- distinguish a perimeter hit from tunnel-wall or car contact and orient the flash.
local wall = {level=0, p1=vec3(), p2=vec3(), p3=vec3(), p4=vec3(),
  shader="#define BOUNDARY 1\n"..shader, values={gLevel=0, gWave=0}}
patches[4] = wall
local buckets = {}
local previous
local raw = io.load(io.relative('map2lap_boundary.csv')) or ''
-- A live drive can cross into another design and has no static boundary CSV.
local live = raw=='' and io.load(io.relative('live.txt')) and ac.connect({ac.StructItem.key('Map2LapLiveField'),
  active=ac.StructItem.boolean(), ax=ac.StructItem.float(), ay=ac.StructItem.float(), az=ac.StructItem.float(),
  bx=ac.StructItem.float(), by=ac.StructItem.float(), bz=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
-- A small tolerance covers AC reporting contact a few centimetres inside a wall.
local tolerance = .55
local function addPoint(x,y,z)
  local p = vec3(tonumber(x),tonumber(y),tonumber(z))
  if previous then
    local segment = {a=previous,b=p}
    for k=math.floor((math.min(previous.z,p.z)-tolerance)/32), math.floor((math.max(previous.z,p.z)+tolerance)/32) do
      buckets[k] = buckets[k] or {}
      table.insert(buckets[k],segment)
    end
  end
  previous = p
end
for line in (raw..'\n'):gmatch('([^\n]*)\n') do
  local x,y,z = line:match('([^,%s]+),([^,%s]+),([^,%s]+)')
  if x then addPoint(x,y,z) else previous = nil end
end

local function onWallContact()
  if car.collidedWith ~= 0 or live and not live.active then return end
  local hit = car.transform:transformPoint(car.collisionPosition)
  local candidates = buckets[math.floor(hit.z/32)]
  if live then
    candidates = {{a=vec3(live.ax,live.ay,live.az), b=vec3(live.bx,live.by,live.bz)}}
  end
  if not candidates then return end
  local nearest = tolerance*tolerance
  for _,segment in ipairs(candidates) do
    local a,b = segment.a,segment.b
    local dx,dz = b.x-a.x,b.z-a.z
    local length2 = dx*dx+dz*dz
    local t = math.max(0,math.min(1, ((hit.x-a.x)*dx+(hit.z-a.z)*dz)/length2))
    local x,z = a.x+t*dx,a.z+t*dz
    local distance2 = (hit.x-x)^2+(hit.z-z)^2
    local floor = a.y+t*(b.y-a.y)
    if distance2 < nearest and hit.y >= floor-.4 and hit.y <= floor+6.1 then
      nearest = distance2
      local length = math.sqrt(length2)
      local tx,tz = dx/length,dz/length
      local h = halfSize
      local low,high = math.max(floor,hit.y-h), math.min(floor+6,hit.y+h)
      local grade = h*(b.y-a.y)/length
      wall.p1:set(x-tx*h,low-grade,z-tz*h)
      wall.p2:set(x+tx*h,low+grade,z+tz*h)
      wall.p3:set(x+tx*h,high+grade,z+tz*h)
      wall.p4:set(x-tx*h,high-grade,z-tz*h)
      wall.level = 1
    end
  end
end
ac.onCarCollision(0,onWallContact)

local function corner(out, origin, normal, x, y, z)
  -- The invisible runoff writes no depth. Sink the light 7 cm so the solid shoulder
  -- naturally masks the part of a pulse extending back over the road.
  out.x = origin.x - 0.07 * normal.x + x
  out.y = origin.y - 0.07 * normal.y + y
  out.z = origin.z - 0.07 * normal.z + z
end

local function onContact(p, wheel)
  local n, origin = wheel.contactNormal, wheel.contactPoint
  -- The car's heading within the contact plane, and the cross product for the direction beside it.
  local look = car.look
  local up = look.x*n.x + look.y*n.y + look.z*n.z
  local fx, fy, fz = look.x - up*n.x, look.y - up*n.y, look.z - up*n.z
  local length = math.sqrt(fx*fx + fy*fy + fz*fz)
  if length < .1 then return end  -- (a car standing on its nose has no heading there)
  fx, fy, fz = fx/length, fy/length, fz/length
  local sx, sy, sz = (fy*n.z - fz*n.y)*halfWidth, (fz*n.x - fx*n.z)*halfWidth, (fx*n.y - fy*n.x)*halfWidth
  corner(p.p1, origin, n, -fx*behind-sx, -fy*behind-sy, -fz*behind-sz)
  corner(p.p2, origin, n, -fx*behind+sx, -fy*behind+sy, -fz*behind+sz)
  corner(p.p3, origin, n,  fx*ahead+sx,   fy*ahead+sy,   fz*ahead+sz)
  corner(p.p4, origin, n,  fx*ahead-sx,   fy*ahead-sy,   fz*ahead-sz)
  p.level = 1
end

local function emitSparks(p, wheel, dt)
  if not sparks or car.speedKmh < 4 then
    p.sparkRemainder = 0
    return
  end
  -- Space sparks along the tyre path. Bound the rate at racing speeds and
  -- discard stalled frame time so a hitch cannot deposit a burst at one spot.
  local amount = p.sparkRemainder + math.min(car.speedKmh / 2, 48)*math.min(dt,.06)
  local count = math.floor(amount)
  p.sparkRemainder = amount - count
  if count == 0 then return end
  local n,v = wheel.contactNormal,car.velocity
  sparkVelocity:set(n.x*3+v.x*.16,n.y*3+v.y*.16,n.z*3+v.z*.16)
  sparks:emit(wheel.contactPoint,sparkVelocity,count)
end

local function clear()
  for i = 0, 4 do patches[i].level = 0 end
  for i = 0, 3 do patches[i].sparkRemainder = 0 end
end
ac.onSessionStart(clear)
ac.onCarJumped(0, clear)

function script.frameBegin(dt, gameDT)
  if live and not live.active then clear(); return end
  if not gravel or sim.isPaused then return end
  wave = (wave + gameDT*1.35) % 1
  wall.level = math.max(0, wall.level-gameDT/.8)
  if car.collisionDepth > 0 then onWallContact() end
  for i = 0, 3 do
    local p, w = patches[i], car.wheels[i]
    if w.load > 0 and w.surfaceSectionIndex == gravel and w.contactNormal.y > 0.1 then
      onContact(p, w)
      emitSparks(p, w, gameDT)
    else
      p.sparkRemainder = 0
      p.level = math.max(0, p.level - gameDT/fadeTime)
    end
  end
end

function script.draw3D()
  local any = false
  for i = 0, 4 do
    local p = patches[i]
    if p.level > 0 then
      if not any then
        render.setDepthMode(render.DepthMode.ReadOnly)
        render.setBlendMode(render.BlendMode.AlphaBlend)
        render.setCullMode(render.CullMode.None)
        any = true
      end
      p.values.gLevel, p.values.gWave = p.level, wave
      render.shaderedQuad(p)
    end
  end
end
