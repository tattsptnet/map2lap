-- Living lava. Redraw the baked lava ground, rocks, tube mantle and vault rock with a
-- shader in which the glow of the baked cracks flows downhill and crust plates drift on
-- the hot parts. The song's smoothed energy raises heat and flow speed gently; nothing
-- follows single beats. Cold ground beside the road stays cold: heat comes only from the
-- baked texture, which songlava keeps dark within the road shoulder.
local magma = [[
float hash(float3 p) {
  p = frac(p*.3183099+.1);
  p *= 17.;
  return frac(p.x*p.y*p.z*(p.x+p.y+p.z));
}
float noise(float3 x) {
  float3 i = floor(x), f = frac(x);
  f = f*f*(3-2*f);
  return lerp(lerp(lerp(hash(i),hash(i+float3(1,0,0)),f.x),lerp(hash(i+float3(0,1,0)),hash(i+float3(1,1,0)),f.x),f.y),
              lerp(lerp(hash(i+float3(0,0,1)),hash(i+float3(1,0,1)),f.x),lerp(hash(i+float3(0,1,1)),hash(i+float3(1,1,1)),f.x),f.y),f.z);
}
float fbm(float3 p) {
  return .53*noise(p)+.3*noise(p*2.07+3.1)+.17*noise(p*4.31+7.7);
}
// Two half-shifted phases of one advected field. Each resets while its weight is
// zero, so the noise never stretches however long the lava has flowed.
float flowing(float3 p, float3 velocity, float scale, float seed) {
  float a = frac(gTime*.2), b = frac(gTime*.2+.5);
  float boil = gTime*.07;
  float na = fbm((p-velocity*a*5.)*scale+float3(seed,boil,0));
  float nb = fbm((p-velocity*b*5.)*scale+float3(seed+19.3,boil,0));
  return lerp(na, nb, abs(1-2*a));
}
float4 main(PS_IN pin) {
  float3 n = normalize(pin.NormalW);
  float3 p = pin.PosC+gCameraPosition;
  float3 base = txBase.Sample(samAnisotropic,pin.Tex).rgb;
  // Baked hot pixels are red and yellow, the stone is grey or violet.
  float heat = smoothstep(.05,.62,base.r-1.15*base.b);
  // Gravity along the surface: steep flanks run fast, flat lakes only creep.
  float3 slope = float3(0,-1,0)+n*n.y;
  float3 velocity = slope*(1.3+2.2*gEnergy)+float3(.18,0,.11);
  // A dark skin over the melt, torn by thin bright seams that drift with the flow:
  // ridged noise peaks along the noise's mid level, a line a few decimetres wide.
  float coarse = 1-abs(2*flowing(p,velocity,.14,0)-1);
  float fine = 1-abs(2*flowing(p,velocity*1.3,.47,13.)-1);
  float seams = max(pow(coarse,10.), .6*pow(fine,13.));
  // Large open pools where the skin has broken away, slowly wandering.
  float pools = smoothstep(.6,.8,flowing(p,velocity*.45,.035,29.));
  float t = heat*saturate(.06+1.05*seams+.9*pools)*(.82+.36*gEnergy);
  // Temperature ramp: almost black skin, cherry, orange, yellow-white cores.
  float3 lava = float3(.07,.006,.002)*smoothstep(.0,.15,t)
              + float3(.7,.06,.005)*smoothstep(.2,.48,t)
              + float3(.95,.32,.03)*smoothstep(.45,.75,t)
              + float3(.75,.6,.22)*smoothstep(.72,1.,t);
  // Grey-violet basalt from the baked brightness alone: its old orange and olive
  // tints would show through the crust. Dark at night like the rest of the scene.
  float grey = dot(base,float3(.3,.55,.15));
  // The terrain's own gravel detail (txDetailR of its NM4 material) repeats every 38 m in
  // world X/Z, as songground lays it. Without it the 2048 px basin map alone looks washed out.
  float3 detail = txDetail.Sample(samAnisotropic,p.xz/38.).rgb;
  grey *= lerp(1., dot(detail,float3(.33,.34,.33))/.89, gDetail);
  float3 stone = grey*grey*float3(.86,.8,.92)*gDay;
  stone = lerp(stone, float3(.012,.008,.01)*(.4+.6*gDay), saturate(heat*1.3));
  return pin.ApplyFog(float4((stone+lava)*gWhiteRefPoint,1));
}
]]

local function collect()
  local parts = {}
  local meshes = ac.findMeshes('?')
  for i=1,#meshes do
    local name = meshes:name(i)
    if (name:match('^nocol_lava_') or name:match('^nocol_vault_lava_cliff') or name:match('^nocol_vault_lava_face'))
        and not meshes:isPhysicsOnlyMesh(i) then
      local mesh = meshes:at(i)
      local base = mesh:getTextureSlotFilename(1,'txDiffuse')
      local detail = mesh:getTextureSlotFilename(1,'txDetailR')
      if base and base~='' and not base:find('music_light.png',1,true) then
        if not base:find('::',1,true) then base='track::track::'..base end
        local hasDetail = detail and detail ~= ''
        if hasDetail and not detail:find('::',1,true) then detail='track::track::'..detail end
        local lo,hi = mesh:getStaticAABB()
        parts[#parts+1] = {centre=(lo+hi)*.5, radius=(hi-lo):length()*.5,
          pass={mesh=mesh, transform='original', async=true, shader=magma,
            textures={txBase=base, txDetail=hasDetail and detail or base},
            values={gTime=0, gEnergy=0, gDay=1, gDetail=hasDetail and 1 or 0}}}
      end
    end
  end
  return parts
end

-- The song clock and energy, as the neon city reads them, including Shuffle.
local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
local orbit = JSON.parse(io.load(io.relative('map2lap_orbit.json')) or '{}') or {}
local original = orbit.music
local music, song = original, 0
orbit = nil

local function sample(values, dt, t)
  if not values or #values == 0 or not dt or dt <= 0 then return 0 end
  local at = t/dt
  local i = math.min(#values, 1+math.floor(at))
  return math.lerp(values[i], values[math.min(#values,i+1)], at%1)
end

local function songEnergy()
  if (clock.song or 0) ~= song then
    song, music = clock.song, original
    if song > 0 then music = JSON.parse(io.load(io.relative('map2lap_shuffle/'..song..'.json')) or '{}') end
  end
  if not clock.active or not music then return 0 end
  local dt = music.energy_dt or music.window_dt
  local t = clock.position
  if not music.bass and music.duration and music.duration > 0 then t = t%music.duration end
  return math.max(0, math.min(1, sample(music.energy, dt, t)))
end

local parts, flowTime, energy = nil, 0, 0
-- Self-lit basalt brightness: full by day, a fifth at night as the old material reads
-- under the night sky. Dawn and dusk blend over two hours.
local function daylight()
  local h = ac.getSim().timeHours
  local up = math.min(math.max((h-6)/2, 0), 1)*math.min(math.max((20-h)/2, 0), 1)
  return .2+.8*up
end
function script.frameBegin(dt, gameDT)
  -- Ease towards the song's level over about two seconds, never per beat.
  energy = math.lerp(energy, songEnergy(), math.min(1, dt*.55))
  -- Integrate the flow so a change of speed never jumps the pattern.
  flowTime = flowTime+gameDT*(.55+.6*energy)
end
function script.draw3D()
  if not parts then parts = collect() end
  local day = daylight()
  render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
  render.setBlendMode(render.BlendMode.Opaque)
  for _, part in ipairs(parts) do
    local pass = part.pass
    if pass.mesh:isVisible() and render.isVisible(part.centre, part.radius, false) then
      render.setCullMode(pass.mesh:cullMode())
      pass.values.gTime, pass.values.gEnergy, pass.values.gDay = flowTime, energy, day
      render.mesh(pass)
    end
  end
end
