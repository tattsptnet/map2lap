-- Glowing embers and grey ash drift up around the camera on Lava. The particle volume
-- wraps with the camera as in map2lap_flurry.lua. The song's smoothed energy brightens
-- the embers gently; nothing follows single beats.
local sim = ac.getSim()
local count = 2400
local size, height = 36, 16
local vertices, indices = ac.VertexBuffer(4*count), ac.IndicesBuffer(6*count)
local raw, seed = vertices.raw, 911
local function rand()
  seed = seed*16807%2147483647
  return seed/2147483647
end
local px, py, pz, weight, phase, ash = {}, {}, {}, {}, {}, {}
for i=0,count-1 do
  px[i], py[i], pz[i], weight[i], phase[i] = rand()*size, rand()*height, rand()*size, rand(), rand()*6.283
  -- About a third are cold ash flakes, the rest glowing sparks.
  ash[i] = rand() < .34
  local b = i*4
  indices:set(i*6+1,b); indices:set(i*6+2,b+1); indices:set(i*6+3,b+2)
  indices:set(i*6+4,b); indices:set(i*6+5,b+2); indices:set(i*6+6,b+3)
  for c=0,3 do
    local v = raw[b+c]
    v.normal.y, v.uv.x = 1, (c<2 and -1 or 1)
    -- Vertex edits do not update bounds. Start with a box covering the entire track.
    local far = c%2==0 and -50000 or 50000
    v.pos.x, v.pos.y, v.pos.z = far, far, far
  end
end
local holder = ac.findNodes('luaRoot:yes'):createNode('M2L_EMBERS', false)
local mesh = holder:createMesh('M2L_EMBER_SPARKS', 'M2L_EMBER_SPARKS', vertices, indices, false, false)
mesh:setVisible(false)
-- UV y carries the kind in its integer part (1 spark, 2 ash) and opacity in hundredths.
local batch = {mesh=mesh, transform=mat4x4.identity(), async=true, values={gEnergy=0}, shader=[[
float4 main(PS_IN pin) {
  float kind = floor(pin.Tex.y/100);
  float opacity = (floor(pin.Tex.y)-kind*100)*.01;
  float2 q = float2(pin.Tex.x, frac(pin.Tex.y)*2-1);
  float r = dot(q,q);
  float core = exp(-3.2*r)*(1-smoothstep(.4,1,r));
  float3 spark = lerp(float3(2.6,.55,.06), float3(3.2,1.5,.35), core*core)*(.75+.6*gEnergy);
  float3 colour = kind > 1.5 ? float3(.05,.045,.05) : spark;
  return float4(colour*gWhiteRefPoint, core*opacity);
}
]]}

local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
local orbit = JSON.parse(io.load(io.relative('map2lap_orbit.json')) or '{}') or {}
local original = orbit.music
local music, song = original, 0
orbit = nil
local function songEnergy()
  if (clock.song or 0) ~= song then
    song, music = clock.song, original
    if song > 0 then music = JSON.parse(io.load(io.relative('map2lap_shuffle/'..song..'.json')) or '{}') end
  end
  if not clock.active or not music or not music.energy or #music.energy == 0 then return 0 end
  local dt = music.energy_dt or music.window_dt
  if not dt or dt <= 0 then return 0 end
  local t = clock.position
  if not music.bass and music.duration and music.duration > 0 then t = t%music.duration end
  local at = t/dt
  local i = math.min(#music.energy, 1+math.floor(at))
  return math.max(0, math.min(1, math.lerp(music.energy[i], music.energy[math.min(#music.energy,i+1)], at%1)))
end

local function corner(k, x, y, z, v)
  local p = raw[k]
  p.pos.x, p.pos.y, p.pos.z, p.uv.y = x, y, z, v
end
local sin, cos, min, max, floor = math.sin, math.cos, math.min, math.max, math.floor
local time, energy = 0, 0
local half, top = size/2, height/2
local function drift(camera)
  local look, side, up = sim.cameraLook, sim.cameraSide, sim.cameraUp
  local pxScale = 2*math.tan(sim.cameraFOV*math.pi/360)/max(1, sim.windowHeight)
  local wind = time*.6+1.4*sin(time*.37)
  -- Visible density follows the song's energy: a calm part keeps a few sparks.
  local shown = .35+.65*energy
  for i=0,count-1 do
    local w, ph, b = weight[i], phase[i], 4*i
    local rise = ash[i] and (.25+.35*w) or (.7+1.3*w)
    local x = (px[i]+wind+sin(time*(.9+w)+ph)*.6-camera.x+half)%size-half
    local y = (py[i]+time*rise-camera.y+top)%height-top
    local z = (pz[i]+cos(time*(.7+w)+ph)*.6-camera.z+half)%size-half
    local d2 = x*x+y*y+z*z
    if w < shown and d2 > 1.5 and d2 < half*half and x*look.x+y*look.y+z*look.z > 0 then
      local d = math.sqrt(d2)
      local pixel = d*pxScale
      local r = ash[i] and min(pixel*6, max(.012+w*.02, pixel*1.6)) or min(pixel*5, max(.006+w*w*.012, pixel*1.4))
      -- Sparks flicker as they cool. Fade at the volume's edge and close to the lens.
      local flicker = ash[i] and .7 or (.55+.45*sin(time*(7+5*w)+ph*3))
      local a = floor((55+40*w)*flicker*min(1, (half-d)/5, (d-1.2)/1.5))
      local kind = ash[i] and 200 or 100
      local sx, sy, sz = side.x*r, side.y*r, side.z*r
      local ux, uy, uz = up.x*r, up.y*r, up.z*r
      x, y, z = x+camera.x, y+camera.y, z+camera.z
      corner(b, x-sx-ux, y-sy-uy, z-sz-uz, kind+a+.001)
      corner(b+1, x-sx+ux, y-sy+uy, z-sz+uz, kind+a+.999)
      corner(b+2, x+sx+ux, y+sy+uy, z+sz+uz, kind+a+.999)
      corner(b+3, x+sx-ux, y+sy-uy, z+sz-uz, kind+a+.001)
    else
      for k=b,b+3 do corner(k, 0, -10000, 0, 0) end
    end
  end
  mesh:alterVertices(vertices)
end

function script.frameBegin(dt, gameDT)
  time = time+gameDT
  energy = math.lerp(energy, songEnergy(), math.min(1, dt*.55))
  drift(sim.cameraPosition)
end
function script.draw3D()
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setCullMode(render.CullMode.None)
  render.setDepthMode(render.DepthMode.ReadOnly)
  batch.values.gEnergy = energy
  render.mesh(batch)
end
