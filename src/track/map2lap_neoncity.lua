local data = JSON.parse(io.load(io.relative('map2lap_neoncity.json')))
if not data or not data.blocks or #data.blocks == 0 then return end
local library = ac.findNodes('trackRoot:yes'):loadKN5('map2lap_neoncity.kn5')
if not library then error('Could not load map2lap_neoncity.kn5') end
library:setVisible(false)
local shader = io.load(io.relative(data.highway and 'map2lap_shops.hlsl' or 'map2lap_neoncity.hlsl'))
local mask = io.relative(data.highway and 'map2lap_shops.dds' or 'map2lap_neoncity_mask.png')
local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
-- Buildings reach full height at 160 m ahead and sink from 44 m behind.
local fullAhead, fullBehind = 160, 44
local cellWidth = 2*fullAhead
local variants, cells = {}, {}
local original, music, song = data.music, data.music, 0
-- Use the same energy and kick envelopes as the sky, including on Shuffle.
local highway = data.highway
if highway then
  original = JSON.parse(io.load(io.relative('map2lap_orbit.json'))).music
  music = original
end
local previousBeat = 0

-- Linear colours for concrete, lit flats and neon. A zero facade keeps the original atlas colours.
local originalPaint = {vec3(0,0,0), vec3(0,0,0), vec3(0,0,0)}
local paints = {
  {vec3(.46,1.19,.91), vec3(1,.56,.19), vec3(1,.12,.19)},  -- jade, amber, red
  {vec3(1.69,.75,.49), vec3(.32,.85,1), vec3(.06,1,.76)},  -- clay, ice, mint
  {vec3(.54,.87,1.42), vec3(1,.67,.39), vec3(1,.08,.51)},  -- blue, peach, pink
  {vec3(1.58,1.16,.52), vec3(.65,1,.84), vec3(.08,.62,1)}, -- ochre, seafoam, cyan
  {vec3(1.16,.68,1.31), vec3(1,.42,.29), vec3(1,.57,.07)}, -- mauve, coral, gold
  {vec3(.72,.79,.87), vec3(.63,.71,1), vec3(.68,.16,1)}    -- slate, cool white, violet
}
local previousPaint, lastByModel = nil, {}
local function towerPaint(block)
  -- Only second-row placements carry a custom radius, including on existing Highways.
  if not highway or not block.radius then return originalPaint end
  local p = block.pos
  local index = (math.floor(p[1])+math.floor(p[3])) % #paints + 1
  while index == previousPaint or index == lastByModel[block.variant] do
    index = index % #paints + 1
  end
  previousPaint, lastByModel[block.variant] = index, index
  return paints[index]
end

for _, block in ipairs(data.blocks) do
  local draw = variants[block.variant]
  if not draw then
    local mesh = library:findMeshes(block.variant)
    if mesh:size() ~= 1 then error('Missing neon shop module '..block.variant) end
    draw = {mesh=mesh, async=true, shader=shader, textures={txCityMask=mask},
      values={gBuild=0, gBeat=0, gEnergy=0}}
    variants[block.variant] = draw
  end
  local p, x, z = block.pos, block.forward, block.outward
  -- A positive determinant keeps shop lettering readable on both sides. Vertical walls stay plumb on grades.
  local sign = z[3]*x[1] - z[1]*x[3] >= 0 and 1 or -1
  local matrix = mat4x4(vec4(x[1]*sign,x[2]*sign,x[3]*sign,0), vec4(0,1,0,0),
    vec4(z[1],0,z[3],0), vec4(p[1],p[2],p[3],1))
  local col, row = math.floor(p[1]/cellWidth), math.floor(p[3]/cellWidth)
  cells[col] = cells[col] or {}
  cells[col][row] = cells[col][row] or {}
  table.insert(cells[col][row], {p=vec3(p[1],p[2],p[3]), transform=matrix, draw=draw,
    radius=block.radius or 36, paint=towerPaint(block), overhead=block.overhead})
end
-- The grid owns placements now.
data = nil

local function sample(values, dt, t)
  local at = t / dt
  local i = math.min(#values, 1+math.floor(at))
  return math.lerp(values[i],values[math.min(#values,i+1)],at%1)
end

-- Keep just the next recording's curves. A late read can only update
-- its own slot, including across jumps back to the original recording.
local pending
local function preload(index)
  if not index or index == 0 then pending = nil; return end
  if pending and pending.index == index then return end
  local slot = {index=index}
  pending = slot
  io.loadAsync(io.relative('map2lap_shuffle/'..index..'.json'), function(err, bytes)
    slot.music = JSON.parse(bytes or '{}')
  end)
end

local function songLevels()
  if (clock.song or 0) ~= song then
    song, previousBeat, music = clock.song, 0, original
    if song > 0 then
      local path = io.relative('map2lap_shuffle/'..song..'.json')
      music = pending and pending.index == song and pending.music or JSON.parse(io.load(path) or '{}')
    end
  end
  preload(clock.upcoming)
  if not clock.active or not music then return 0, 0 end
  if music.bass then
    return sample(music.bass, music.bass_dt, clock.position), sample(music.energy, music.energy_dt, clock.position)
  end
  if not music.duration or music.duration <= 0 then return 0, 0 end
  local t = clock.position % music.duration
  local energy = 0
  if music.energy and #music.energy > 0 and music.window_dt and music.window_dt > 0 then
    local w = t/music.window_dt
    local i = math.min(#music.energy, 1+math.floor(w))
    energy = math.lerp(music.energy[i],music.energy[math.min(#music.energy,i+1)],w%1)
  end
  local beats = music.beats
  local age = 10
  if beats and #beats > 0 then
    -- Seek, restart and wrap use the absolute FMOD playback clock.
    if previousBeat > 0 and t < beats[previousBeat] then previousBeat = 0 end
    while previousBeat < #beats and beats[previousBeat+1] <= t do previousBeat = previousBeat+1 end
    if previousBeat > 0 then age = t-beats[previousBeat] end
  elseif music.bpm and music.bpm > 0 and t >= (music.phase or 0) then
    age = (t-(music.phase or 0)) % (60/music.bpm)
  end
  return math.exp(-age/.16), math.max(0,math.min(1,energy))
end

local function smooth(v)
  v = math.max(0, math.min(1, v))
  return v*v*(3-2*v)
end

local function drawStreet(mirror)
  local sim = ac.getSim()
  local camera, look = sim.cameraPosition, sim.cameraLook
  local beat, energy = songLevels()
  -- Begin one second of travel earlier without changing where the roof reaches full height.
  local car = highway and not mirror and sim.focusedCar >= 0 and ac.getCar(sim.focusedCar)
  local lead = car and math.abs(car.speedKmh)/3.6 or 0
  local reach = 2*fullAhead + lead
  local zMin, zMax = math.floor((camera.z-reach)/cellWidth), math.floor((camera.z+reach)/cellWidth)
  render.setDepthMode(render.DepthMode.Normal)
  render.setCullMode(render.CullMode.None)
  render.setBlendMode(render.BlendMode.Opaque)
  for x=math.floor((camera.x-reach)/cellWidth),math.floor((camera.x+reach)/cellWidth) do
    local col = cells[x]
    if col then
      for z=zMin,zMax do
        local blocks = col[z]
        if blocks then
          for _, b in ipairs(blocks) do
            local dx, dy, dz = b.p.x-camera.x, b.p.y-camera.y, b.p.z-camera.z
            local d = math.sqrt(dx*dx+dy*dy+dz*dz)
            local facing = (dx*look.x+dy*look.y+dz*look.z)/math.max(.01,d)
            local forward = mirror and 0 or smooth((facing+.75)/1.1)
            local full = math.lerp(fullBehind,fullAhead,forward)
            local start = 2*full + lead*forward
            -- Shops fit inside 36 m from the curb. Towers supply their own radius
            -- to keep the roof visible even when the pavement is outside the view.
            if d < start and (not highway or render.isVisible(b.p, b.radius, false)) then
              local build = smooth((start-d)/(start-full))
              local draw = b.draw
              -- Leave both tangent axes and the curb origin untouched, including on an incline.
              b.transform.up.y = build
              -- Open overhead spans from their six-metre clearance plane, never through traffic.
              if b.overhead then b.transform.position.y = b.p.y + 6*(1-build) end
              draw.transform = b.transform
              draw.values.gBuild = build
              draw.values.gBeat, draw.values.gEnergy = beat, energy
              if highway then
                draw.values.gFacade, draw.values.gWindow, draw.values.gNeon = b.paint[1], b.paint[2], b.paint[3]
              end
              render.mesh(draw)
            end
          end
        end
      end
    end
  end
end

function script.draw3D() drawStreet(false) end
if highway then
  render.on('mirror.track.opaque', function() drawStreet(true) end)
end
