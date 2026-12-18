local data = JSON.parse(io.load(io.relative('map2lap_neoncity.json')))
if not data or not data.blocks or #data.blocks == 0 then return end
local library = ac.findNodes('trackRoot:yes'):loadKN5('map2lap_neoncity.kn5')
if not library then error('Could not load map2lap_neoncity.kn5') end
library:setVisible(false)
local shader = io.load(io.relative(data.highway and 'map2lap_shops.hlsl' or 'map2lap_neoncity.hlsl'))
local mask = io.relative(data.highway and 'map2lap_shops.dds' or 'map2lap_neoncity_mask.png')
local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
-- Every placement has its final transform from the first frame. At distance
-- a single mesh per cell shares the same walls, roofs and lights.
local variants, placements, cells = {}, {}, {}
local original, music, song = data.music, data.music, 0
-- Use the same energy and kick envelopes as the sky, including on Shuffle.
local highway = data.highway
if highway then
  original = JSON.parse(io.load(io.relative('map2lap_orbit.json'))).music
  music = original
end
local previousBeat = 0

local function pass(source, name)
  local mesh = source:findMeshes(name)
  if mesh:size() ~= 1 then error('Missing City mesh '..name) end
  local values = {gBeat=0, gEnergy=0}
  if highway then values.gPalette=0 end
  return {mesh=mesh, async=true, shader=shader, textures={txCityMask=mask}, values=values}
end

for _, block in ipairs(data.blocks) do
  local draw = variants[block.variant]
  if not draw then
    draw = pass(library, block.variant)
    variants[block.variant] = draw
  end
  local p, x, z = block.pos, block.forward, block.outward
  -- A positive determinant keeps shop lettering readable on both sides. Vertical walls stay plumb on grades.
  local sign = z[3]*x[1] - z[1]*x[3] >= 0 and 1 or -1
  local matrix = mat4x4(vec4(x[1]*sign,x[2]*sign,x[3]*sign,0), vec4(0,1,0,0),
    vec4(z[1],0,z[3],0), vec4(p[1],p[2],p[3],1))
  placements[#placements+1] = {p=vec3(unpack(p)), transform=matrix, draw=draw,
    radius=block.radius or 36, paint=block.paint or 0}
end

if data.skyline and #data.skyline > 0 then
  local skyline = ac.findNodes('trackRoot:yes'):loadKN5('map2lap_skyline.kn5')
  if not skyline then error('Could not load map2lap_skyline.kn5') end
  skyline:setVisible(false)
  for _, group in ipairs(data.skyline) do
    local far = group.mesh and pass(skyline, group.mesh)
    if far then far.transform = 'original' end
    local near = {}
    for _, i in ipairs(group.blocks) do near[#near+1] = placements[i] end
    cells[#cells+1] = {p=vec3(unpack(group.pos)), radius=group.radius, far=far, near=near}
  end
else
  -- The older neon designs have a single set of modules.
  cells[1] = {near=placements}
end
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

local function drawStreet()
  local camera = ac.getSim().cameraPosition
  local beat, energy = songLevels()
  render.setDepthMode(render.DepthMode.Normal)
  render.setCullMode(render.CullMode.None)
  render.setBlendMode(render.BlendMode.Opaque)
  for _, cell in ipairs(cells) do
    local p, radius = cell.p, cell.radius
    if not p or render.isVisible(p, radius, false) then
      -- Use the far mesh only when the entire cell is beyond the detail range
      -- used by songskyline. Never retire buildings on a speed or heading change.
      if p and (p.x-camera.x)^2+(p.y-camera.y)^2+(p.z-camera.z)^2 > (500+radius)^2 then
        local draw = cell.far
        if draw then
          draw.values.gBeat, draw.values.gEnergy = beat, energy
          render.mesh(draw)
        end
      else
        for _, b in ipairs(cell.near) do
          if render.isVisible(b.p, b.radius, false) then
            local draw = b.draw
            draw.transform = b.transform
            draw.values.gBeat, draw.values.gEnergy = beat, energy
            if highway then draw.values.gPalette = b.paint end
            render.mesh(draw)
          end
        end
      end
    end
  end
end

function script.draw3D() drawStreet() end
if highway then render.on('mirror.track.opaque', drawStreet) end
