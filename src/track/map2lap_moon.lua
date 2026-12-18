-- Song stages have their own opaque sky box. Draw the stars, the planets of map2lap_planets.json (track/songsky.py)
-- and the moon in it as if at infinity: they keep their angular size and do not drift as the car drives, wherever the
-- camera is in the box. The moon follows WeatherFX's lunar direction, so the disc and the light agree.
local sky = ac.findMeshes('nocol_music_sky')
if sky:size() == 0 then return end
-- Tracks built before the shader stars carry a star mesh on the box faces; it would show the box again.
ac.findMeshes('nocol_music_stars'):setVisible(false)
local low, high = sky:getStaticAABB()
local worldUp, pos = vec3(0, 1, 0), vec3()
local right, up = vec3(), vec3()
local disc = {p1=vec3(), p2=vec3(), p3=vec3(), p4=vec3(), textures={txMoon=io.relative('map2lap_moon.png')},
  values={brightness=1}, shader=[[
float4 main(PS_IN pin) {
  // The quad includes a faint halo out to three lunar radii.
  float2 p = (pin.Tex * 2 - 1)*3.;
  float r = dot(p,p);
  clip(9.-r);
  float z = sqrt(saturate(1-r));
  float2 uv = float2(.5 + atan2(p.x, z)/6.2831853, .5 + asin(clamp(p.y,-1,1))/3.1415927);
  float relief = pow(txMoon.Sample(samAnisotropic, uv).r, 2.2);
  float shade = (.45 + .55*z) * (.08 + relief);
  float body = saturate(.5+(1.-r)/max(fwidth(r),.001));
  float halo = .085*exp(-.65*max(0.,r-1.))*(1.-smoothstep(6.,9.,r));
  return float4(float3(.82,.88,1)*lerp(.42,shade,body)*brightness*gWhiteRefPoint, lerp(halo,1.,body));
}]]}

-- Project the view direction onto a cube. One candidate per cell, with probability proportional to the
-- cell's solid angle, keeps the corners as sparse as the face centres without a neighbour search.
local starShader = [[
float3 hash33(float3 p) {
  p = frac(p * float3(.1031, .1030, .0973));
  p += dot(p, p.yxz + 33.33);
  return frac((p.xxy + p.yxx) * p.zyx);
}

float4 main(PS_IN pin) {
  float3 dir = normalize(pin.PosC);
  // The angle one pixel spans: a star never shrinks below it, it dims instead, so it does not shimmer.
  float pixel = max(length(fwidth(dir)), 1e-5);
  float3 a = abs(dir);
  float major = max(a.x, max(a.y, a.z));
  float3 cube = dir / major;
  float2 face = a.x == major ? cube.yz : (a.y == major ? cube.xz : cube.xy);
  float id = a.x == major ? sign(dir.x) : (a.y == major ? 2*sign(dir.y) : 3*sign(dir.z));
  // 24 cells per unit and .36 at face centre give about 2600 stars over 4 pi steradians.
  float2 cell = floor(face * 24.);
  float3 rnd = hash33(float3(cell, id));
  clip(.36 * major*major*major - rnd.z);
  // Keep the entire footprint inside its cell even near the corners.
  float2 spot = (cell + .21 + .58*rnd.xy) / 24.;
  float3 ray = a.x == major ? float3(cube.x, spot) :
               (a.y == major ? float3(spot.x, cube.y, spot.y) : float3(spot, cube.z));
  float3 style = hash33(float3(cell, id + 17));
  float magnitude = pow(style.y, 4.);
  float size = .0006 + .0016 * magnitude;
  float drawn = clamp(pixel, size, .0028);
  float falloff = saturate(1 - length(dir - normalize(ray)) / drawn);
  float energy = (.5 + 2.5 * magnitude) * (size*size) / (drawn*drawn);
  float3 tint = lerp(float3(1.35, 1.66, 2.), float3(2., 1.7, 1.3), saturate(style.z*1.6 - .6));
  float alpha = falloff * falloff;
  clip(alpha - .001);
  return float4(tint * energy * brightness, alpha);
}]]

-- One quad 2 m inside each face of the box: the stars' shader works from the view direction alone.
local faces = {}
local lo, hi = {low.x, low.y, low.z}, {high.x, high.y, high.z}
for axis = 1, 3 do
  for _, side in ipairs({-1, 1}) do
    local a, b = axis % 3 + 1, (axis + 1) % 3 + 1
    local function corner(ua, ub)
      local c = {}
      c[axis] = side > 0 and hi[axis] - 2 or lo[axis] + 2
      c[a] = ua > 0 and hi[a] or lo[a]
      c[b] = ub > 0 and hi[b] or lo[b]
      return vec3(c[1], c[2], c[3])
    end
    table.insert(faces, {corner(-1, -1), corner(1, -1), corner(1, 1), corner(-1, 1)})
  end
end
local stars = {values={brightness=1}, shader=starShader}

-- A repeated Route can climb or turn out of its original sky box. Move the
-- backdrop, the star quads and the bounds used to place the planets together.
local liveMeter, moveSky
if io.load(io.relative('live.txt')) then
  -- The KN5 parent may be optimised away or shared with the water shell.
  -- Always move the actual sky mesh on its own dynamic node.
  local liveSky = ac.findNodes('trackRoot:yes'):createNode('M2L_MOVING_SKY')
  sky:setParent(liveSky)
  liveMeter = ac.connect({ac.StructItem.key('Map2LapSpaceEnergy'),
    energy=ac.StructItem.float(), active=ac.StructItem.boolean(), underwater=ac.StructItem.boolean(),
    sky=ac.StructItem.float(), ox=ac.StructItem.float(), oy=ac.StructItem.float(), oz=ac.StructItem.float(),
    cosine=ac.StructItem.float(), sine=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
  local originLow, originHigh = vec3():set(low), vec3():set(high)
  local corners = {}
  for _, face in ipairs(faces) do
    for _, point in ipairs(face) do corners[point] = vec3():set(point) end
  end
  moveSky = function(camera)
    liveSky:setPosition(camera)
    low:set(originLow):addScaled(camera, 1)
    high:set(originHigh):addScaled(camera, 1)
    for point, base in pairs(corners) do point:set(base):addScaled(camera, 1) end
  end
end

local function skyLight(sim)
  -- The same two-hour transitions as Stage Mix, including live songs.
  local t = math.max(0, math.min(1, (sim.timeHours-6)/2, (20-sim.timeHours)/2))
  return t*t*(3-2*t), math.max(0,1-sim.rainIntensity*3)
end

local moonLight
local function removeMoonLight()
  if moonLight then moonLight:dispose(); moonLight=nil end
end
ac.onRelease(removeMoonLight)

function script.frameBegin(dt, gameDT)
  local sim = ac.getSim()
  if moveSky then moveSky(sim.cameraPosition) end
  local day, clear = skyLight(sim)
  if day>=1 or clear<=0 or (liveMeter and liveMeter.underwater) then return removeMoonLight() end
  local moon = ac.getSkyFeatureDirection(ac.SkyFeature.Moon)
  -- Fade the cool fill over the first ten degrees above the horizon.
  local strength = (1-day)*clear*ac.getMoonFraction()*math.min(1,moon.y/.17)
  if strength<=.001 then return removeMoonLight() end
  if not moonLight then
    moonLight = ac.LightSource()
    -- One broad cone covers the nearby road. Soft shadows keep the fill
    -- outside covered sections without a separate light for each road tile.
    moonLight.range,moonLight.rangeGradientOffset = 260,.52
    moonLight.spot,moonLight.spotSharpness = 110,.25
    moonLight.fadeAt,moonLight.fadeSmooth = 300,80
    moonLight.shadows,moonLight.shadowsHalfResolution,moonLight.shadowsExtraBlur = true,true,true
    moonLight.specularMultiplier = .06
    moonLight.showInReflections = false
  end
  moonLight.position = vec3():set(sim.cameraPosition):addScaled(moon,115)
  moonLight.direction = vec3():set(moon):scale(-1)
  moonLight.color = rgb(.19*strength,.24*strength,.33*strength)
end

local function faceDistance(x, dir, lo, hi)
  if math.abs(dir) < .00001 then return math.huge end
  return ((dir > 0 and hi or lo)-x)/dir
end

-- The distance from the camera to the box along a unit direction.
local function wallDistance(camera, dir)
  return math.min(faceDistance(camera.x, dir.x, low.x, high.x), faceDistance(camera.y, dir.y, low.y, high.y),
    faceDistance(camera.z, dir.z, low.z, high.z))
end

-- Planets are models from map2lap_planets.kn5 (track/songsky.py): a unit sphere and Saturn's rings in its equator
-- plane, local y being the pole. Every frame each one is moved along its direction from the camera to just inside
-- the box and scaled to its angular size, so it stands still in the sky while the car drives. The shaders work from
-- the position relative to the camera: gCentreC is the planet's centre from the camera, gRadius its radius in metres.
-- Colours are scaled by gWhiteRefPoint, the value the current exposure shows as white, so a surface keeps its texture's
-- colour at night too: AC's night exposure turned even a fifth of an unscaled one white.
-- Surfaces are equirectangular maps baked by tools/planet_textures.py: longitude across, the north pole at the top.
local ringAlpha = [[
float ringAlpha(float rr, float lod) {
  float u = (rr - 1.24) / 1.03;
  if (u <= 0 || u >= 1) return 0;
  return txRings.SampleLevel(samAnisotropic, float2(u, .5), lod).a;
}
]]
local bodyShader = ringAlpha .. [[
float4 main(PS_IN pin) {
  float3 n = normalize(pin.PosC - gCentreC);
  float lat = asin(clamp(dot(n, gPole), -1, 1));
  float2 uv = float2(atan2(dot(n, gNorth), dot(n, gEast)) / 6.2831853 + .5, .5 - lat / 3.1415927);
  // 512 texel rows span the half circle from pole to pole.
  float lod = log2(max(1, fwidth(lat) * 163.));
  // The PNGs hold sRGB colours, sampled raw; CSP lights and blends in linear values.
  float3 albedo = pow(txSurface.SampleLevel(samAnisotropic, uv, lod).rgb, 2.2);
  if (gClouds > .5) {
    float2 cloudUV = float2(frac(uv.x + gCloudOffset), uv.y);
    float cloud = pow(txClouds.SampleLevel(samAnisotropic, cloudUV, lod).r, 2.2);
    albedo = lerp(albedo, float3(.92, .96, 1), cloud * .88);
  }
  float lit = saturate((dot(n, gLight) + .08) / 1.08);
  if (gRings > .5) {
    // The rings' shadow on the body.
    float along = dot(gLight, gPole);
    float tp = abs(along) > 1e-4 ? dot(gCentreC - pin.PosC, gPole) / along : -1;
    if (tp > 0) lit *= 1 - .85 * ringAlpha(length(pin.PosC + gLight*tp - gCentreC) / gRadius, 0);
  }
  // Atmosphere: a rim that brightens toward the limb, faint on the night side.
  float rim = pow(1 - saturate(dot(n, -normalize(pin.PosC))), 3) * (.25 + .75*saturate(dot(n, gLight) + .3));
  // Leave headroom for the atmospheric rim under AC's night tone curve.
  float3 colour = albedo * (.68*lit + .024) + gRim * rim;
  if (gGlow > .5) colour += gGlow * albedo * smoothstep(.18, .8, albedo.r) * .65;
  return float4(colour * brightness * gWhiteRefPoint, 1);
}]]
local ringShader = ringAlpha .. [[
float4 main(PS_IN pin) {
  float3 offset = (pin.PosC - gCentreC) / gRadius;
  float rr = length(offset);
  // 994 texels span the rings from 1.24 to 2.27 planet radii.
  float lod = log2(max(1, fwidth(rr) * 994.));
  float alpha = ringAlpha(rr, lod);
  clip(alpha - .002);
  // The body's shadow on the rings.
  float toward = dot(offset, gLight);
  float shadow = toward < 0 && toward*toward - dot(offset, offset) + 1 > 0 ? .08 : 1;
  float3 colour = pow(txRings.SampleLevel(samAnisotropic, float2((rr - 1.24) / 1.03, .5), lod).rgb, 2.2);
  return float4(colour * (.45 + .55*abs(dot(gPole, gLight))) * .5 * shadow * brightness * gWhiteRefPoint, alpha);
}]]

-- Atmosphere rim colours, as in the Blender preview.
local RIM = {giant=vec3(1, .65, .4), saturn=vec3(.8, .72, .56), neptune=vec3(.72, 1.12, 1.6), ice=vec3(1, 1.4, 2),
  ocean=vec3(.18, .72, 1.6), dune=vec3(1.5, .61, .24),
  violet=vec3(.9, .34, 1.6), jade=vec3(.24, 1.4, .84), ember=vec3(1.6, .24, .08)}
local planets = {}
local listed = io.load(io.relative('map2lap_planets.json'))
listed = listed and JSON.parse(listed)
local models = listed and ac.findNodes('trackRoot:yes'):loadKN5('map2lap_planets.kn5')
local function setPlanets(list)
  if not models or not list then return end
  planets = {}
  models:setVisible(false)
  local bodyMesh, ringMesh = models:findMeshes('M2L_PLANET_BODY'), models:findMeshes('M2L_PLANET_RINGS')
  local ringTexture = io.relative('map2lap_planet_rings.png')
  for _, p in ipairs(list.planets or {}) do
    local centre, pole = vec3(p.centre[1], p.centre[2], p.centre[3]), vec3(p.pole[1], p.pole[2], p.pole[3])
    local light = vec3(p.light[1], p.light[2], p.light[3])
    -- Any direction across the pole, turned by the planet's spin, is its zero longitude; turn() moves it on in time.
    local across = vec3():setCrossNormalized(math.abs(pole.y) < .9 and vec3(0, 1, 0) or vec3(1, 0, 0), pole)
    local beside = vec3():setCrossNormalized(pole, across)
    local east, north = vec3(), vec3()
    local ringed = p.kind == 'saturn'
    local sinRadius = math.sin(p.radius)
    local surface = io.relative('map2lap_planet_' .. p.kind .. '.png')
    local clouds = p.kind == 'ocean' or p.kind == 'dune'
    local values = {gClouds=clouds and 1 or 0, gCloudOffset=0, gCentreC=vec3(), gRadius=1, gPole=pole, gEast=east, gNorth=north, gLight=light,
      gRings=ringed and 1 or 0, gGlow=p.kind == 'ember' and 1 or 0, gRim=RIM[p.kind] or vec3(1, 1, 1), brightness=1}
    table.insert(planets, {centre=centre, pole=pole, east=east, north=north, sinRadius=sinRadius,
      ember=p.kind == 'ember', across=across, beside=beside, spin=p.spin, rate=2 * math.pi / (p.period or 120),
      -- How far the model reaches beyond its centre, in units of its distance.
      spread=sinRadius * (ringed and 2.27 or 1),
      -- Below this cosine to the view direction even a wide-angle view cannot reach the planet's edge.
      behind=-.2 - sinRadius * (ringed and 2.27 or 1.06),
      body={mesh=bodyMesh, shader=bodyShader, values=values, textures={txSurface=surface, txRings=ringTexture,
        txClouds=clouds and io.relative('map2lap_clouds.png') or surface}},
      rings=ringed and {mesh=ringMesh, shader=ringShader, textures={txRings=ringTexture},
        values={gCentreC=values.gCentreC, gRadius=1, gPole=pole, gLight=light, brightness=1}} or nil})
  end
end

setPlanets(listed)

local clock, rotationTime, orbitTime, bass, energy = 0, 0, 0, 0, .5
local music, playhead, mix, songGain, meter
local original, song = nil, 0
local function sample(values, step, t)
  local at = math.max(0, t)/step
  local i = math.floor(at)+1
  if i > #values then return 0 end
  return math.lerp(values[i], values[math.min(#values,i+1)], at%1)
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

function script.update(dt)
  clock = clock + dt
  local kick, power = 0, .5
  if playhead and playhead.song ~= song then
    song = playhead.song
    music = original
    if song > 0 then
      local path = io.relative('map2lap_shuffle/'..song..'.json')
      music = pending and pending.index == song and pending.music or JSON.parse(io.load(path) or '{}')
    end
  end
  if playhead then preload(playhead.upcoming) end
  local playing = music and music.bass and playhead.active and mix.musicVolume > 0 and songGain > 0
  if playing then
    kick = sample(music.bass, music.bass_dt, playhead.position)
    power = sample(music.energy, music.energy_dt, playhead.position)
  end
  if music then
    -- Percussion fades between kicks. Sky light and spin follow phrases over several beats.
    bass = math.lerp(bass, kick, 1-math.exp(-dt/.045))
    -- Follow a build-up within a bar, while filtering out individual drum hits.
    energy = math.lerp(energy, power, 1-math.exp(-dt/.7))
  end
  if liveMeter then
    energy, playing = liveMeter.energy or .5, liveMeter.active
  end
  if meter then meter.energy, meter.active = energy, playing or false end
  -- Integrate the speed so a louder passage never jumps the planet to a different longitude.
  -- Keep the original period at rest. At full power a two-minute turn takes about 26 s.
  -- A published track's constant light (map2lap_steadylight.lua) keeps that resting pace too.
  local spin = playing and not music.steady and (.55 + 4*energy*energy) or 1
  rotationTime = rotationTime + dt*spin
  -- The large structures change speed gently. The lamp chase has its own shorter period.
  orbitTime = orbitTime + dt*(.75+.5*energy)
end

local function turn(planet)
  local angle = planet.spin + planet.rate * rotationTime
  planet.east:set(planet.across):scale(math.cos(angle)):addScaled(planet.beside, math.sin(angle))
  planet.north:setCrossNormalized(planet.pole, planet.east)
end

-- For each axis the bounding sphere reaches distance * (direction + spread) toward the high wall
-- and distance * (spread - direction) toward the low one. A shallow sightline can hit either wall.
local function axisLimit(x, dir, spread, lo, hi)
  local upper = spread + dir
  local lower = spread - dir
  return math.min(upper > 0 and (hi-x)/upper or math.huge, lower > 0 and (x-lo)/lower or math.huge)
end

-- Move and scale a planet's model to its place in the sky as seen from camera, and draw it.
local function drawPlanet(planet, camera, brightness)
  turn(planet)
  -- The whole model, rings included, stays inside the box.
  local dir, spread = planet.centre, planet.spread
  -- Leave a little depth separation from the star quads on all six sides.
  local distance = .98 * math.min(axisLimit(camera.x, dir.x, spread, low.x, high.x),
    axisLimit(camera.y, dir.y, spread, low.y, high.y), axisLimit(camera.z, dir.z, spread, low.z, high.z))
  if distance <= 0 then return end
  local radius = distance * planet.sinRadius
  local c, e, u, n = planet.centre, planet.east, planet.pole, planet.north
  local transform = mat4x4(vec4(e.x*radius, e.y*radius, e.z*radius, 0), vec4(u.x*radius, u.y*radius, u.z*radius, 0),
    vec4(n.x*radius, n.y*radius, n.z*radius, 0),
    vec4(camera.x + c.x*distance, camera.y + c.y*distance, camera.z + c.z*distance, 1))
  local values = planet.body.values
  -- Clouds lap the ground once in four rotations. Ember gently pulses over roughly twelve seconds.
  values.gCloudOffset = (planet.rate * rotationTime / (8 * math.pi)) % 1
  if planet.ember then values.gGlow = 1 + .22 * math.sin(.52 * clock + planet.spin) end
  values.gCentreC:set(c):scale(distance)
  values.gRadius, values.brightness = radius, brightness
  planet.body.transform = transform
  -- Opaque, writing depth: the rings behind it are then hidden by the depth test.
  render.setBlendMode(render.BlendMode.Opaque)
  render.setDepthMode(render.DepthMode.Normal)
  render.mesh(planet.body)
  if planet.rings then
    planet.rings.values.gRadius, planet.rings.values.brightness = radius, brightness
    planet.rings.transform = transform
    render.setBlendMode(render.BlendMode.AlphaBlend)
    render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
    render.mesh(planet.rings)
  end
end

local function onFaces(draw)
  for _, face in ipairs(faces) do
    draw.p1, draw.p2, draw.p3, draw.p4 = face[1], face[2], face[3], face[4]
    render.shaderedQuad(draw)
  end
end

-- New Space builds carry a panorama and a library of unit meshes. Earlier installs keep their sky.
local orbitText = io.load(io.relative('map2lap_orbit.json'))
local nebula, objects, clouds = nil, {}, {}
local hullColour = [[
float3 hullColour(PS_IN pin) {
  float code = floor(pin.Tex.x + .5);
  float green = floor(code / 256.);
  float3 colour = float3(code - green*256., green, abs(pin.Tex.y))/255.;
  return 4.*colour*colour;
}
]]
local hullShader = hullColour .. [[
float4 main(PS_IN pin) {
  return float4(hullColour(pin)*gWhiteRefPoint, 1);
}
]]
-- Themed fragments have surface UVs. Older installations pack hull colours instead.
local rockShader = [[
float4 main(PS_IN pin) {
  float3 surface = txRock.Sample(samAnisotropic, float2(pin.Tex.x, abs(pin.Tex.y))).rgb;
  // Use the spherical unwrap for a continuous key, with a little local relief.
  float2 angle = pin.Tex * float2(6.2831853,3.1415927);
  float3 n = float3(cos(angle.x)*sin(abs(angle.y)), cos(angle.y), sin(angle.x)*sin(abs(angle.y)));
  float3 face = normalize(cross(ddx(pin.PosC), ddy(pin.PosC)));
  face *= dot(face, pin.PosC) > 0. ? -1. : 1.;
  float key = saturate(.24 + dot(lerp(n,face,.2), float3(-.69,.67,.27)));
  float3 light = surface*surface*(.46 + .74*key)*gGain;
  // Preserve the bright seams of the metal plates and bioluminescent caps.
  float peak = max(max(surface.r, surface.g), surface.b);
  light += surface*surface*smoothstep(.78,.97,peak)*gGlow;
  return float4(light*gWhiteRefPoint, 1);
}
]]
local magmaShader = [[
float4 main(PS_IN pin) {
  float3 crust = txRock.Sample(samAnisotropic, float2(pin.Tex.x, abs(pin.Tex.y))).rgb;
  // Dark crust with glowing seams only: at full strength the debris outshone the stars.
  float heat = smoothstep(.2,.9,crust.r-crust.b);
  float3 glow = float3(.75,.12,.008)*heat*heat;
  return float4((crust*crust*.32 + glow)*gWhiteRefPoint, 1);
}
]]
local monolithShader = hullColour .. [[
float4 main(PS_IN pin) {
  float3 p = pin.PosC - gCentreC;
  float z = dot(p,gForward);
  float3 ray = normalize(pin.PosC);
  float facing = -dot(ray,normalize(gForward));
  // At range, intersect the view ray with the rune plane (about 4 m forward
  // on the 160 m keel). Adjacent bevels then agree on the texel for a pixel,
  // even when different fragments win the depth test from frame to frame.
  float edge = smoothstep(.12,.38,facing);
  p += ray*((z-.025)*gFilter*edge/(max(.12,facing)*length(gForward)));
  float2 uv = float2(.5+2.*dot(p,gRight), .5-dot(p,gUp));
  // The 512 x 1024 mask spans half a diameter across and one vertically.
  // Grazing views compress it further. Keep the sampler off the opposite edge.
  float mip = max(0.,log2(1024./(gPixels*max(.2,facing))));
  float3 mask = txRunes.SampleLevel(samAnisotropic,saturate(uv),mip).rgb;
  float3 neon = float3(1.,.008,.28)*mask.r + float3(.006,.62,1.)*mask.g;
  float3 glow = 1.45*neon + float3(.9,1.4,1.6)*mask.b;
  float front = lerp(smoothstep(-.004,.012,z),edge,gFilter);
  // Soften the alternating silver and graphite bevels once narrower than a pixel.
  float3 steel = lerp(float3(.062,.031,.072),float3(.021,.049,.097),saturate(uv.x));
  float3 hull = lerp(hullColour(pin),steel,.8*gFilter);
  return float4((hull + front*glow)*gWhiteRefPoint, 1);
}
]]
local stationShader = hullColour .. [[
float4 main(PS_IN pin) {
  // Both station meshes use the same six wings. Sample the cell grid with mipmaps
  // so its fine conductors merge smoothly as the wing turns away from the camera.
  if (pin.Tex.x < -.5) {
    float2 uv = float2(pin.Tex.x + 2., abs(pin.Tex.y));
    float3 cells = pow(txSolar.Sample(samAnisotropic,uv).rgb,2.2)*.82;
    // At driving distance preserve the two bay dividers and the centre busbar.
    // Fade their contrast once the whole array is only a few pixels wide.
    float2 pixel = fwidth(uv);
    float gap = abs(abs(uv.y-.5)-1./6.);
    float joint = 1.-smoothstep(.008,.025+.55*pixel.y,gap);
    float bus = 1.-smoothstep(.005,.016+.55*pixel.x,abs(uv.x-.5));
    float2 weight = smoothstep(.016,.052,pixel)*(1.-smoothstep(.09,.22,pixel));
    cells *= 1.-.78*joint*weight.y;
    cells += float3(.24,.16,.08)*bus*weight.x;
    return float4(cells*gWhiteRefPoint, 1);
  }
  // Follow the tilted habitat ring in station space, even when viewed edge-on.
  float3 offset = pin.PosC - gCentreC;
  float2 xy = float2(dot(offset, gRingX), dot(offset, gRingY));
  float radius = length(xy);
  float3 base = hullColour(pin);
  float emission = max(base.r,max(base.g,base.b));
  float3 colour = base / (1. + 2.8*emission);
  // Only the emissive portholes (214 m) and individual outer beacons (231/247 m)
  // on the 507 m model. The continuous rear light rail is further back.
  float depth = abs(dot(offset, normalize(cross(gRingX,gRingY))))*length(gRingX);
  bool window = radius > .41 && radius < .43;
  bool beacon = (radius > .449 && radius < .47) || (radius > .48 && depth < .04);
  float angle = atan2(xy.y, xy.x) / 6.2831853;
  // 24 bays. The angular origin follows the baked roll of the Blender model.
  float bay = (angle-.019727)*24.;
  float footprint = min(1.,fwidth(bay));
  if (gDistant > .5) {
    // The distant shell has one flush inset instead of 120 overlapping window boxes.
    // Average subpixel lamps over their footprint, keeping the chase on the inset only.
    window = base.r > 1.5 && base.g > 1.;
    beacon = false;
    if (radius > .37) {
      float seam = abs(frac(bay)-.5);
      float joint = 1.-smoothstep(.012,.036+footprint*.5,seam);
      colour *= 1.-.6*joint*(1.-footprint);
    }
  }
  if (emission > 1.5 && (window || beacon)) {
    float behind = frac(gTurn - angle + .5) - .5;
    // Five windows per bay. Pass the light on to the next bay before fading out.
    float pulse = smoothstep(-.018,0.,behind)*(1.-smoothstep(.008,.066,behind));
    if (gDistant > .5) {
      float lamps = .5 + .5*cos(bay*5.*6.2831853)*(1.-smoothstep(.04,.16,footprint));
      float gap = smoothstep(.34,.48,abs(frac(bay+.5)-.5))*(1.-footprint);
      colour = float3(.014,.025,.048) + (base/emission)*lamps*(1.-gap)*(.05+1.4*pulse);
    } else {
      colour = (base/emission)*(.07 + 2.8*pulse);
    }
  }
  return float4(colour*gWhiteRefPoint, 1);
}
]]
-- The KN5 templates are centred on their bounds. Restore each Blender origin as the
-- pivot in units of model diameter, including the station's tilt baked into both meshes.
local stationHub = vec3(-.01318773,-.01354926,.01367418)
local keelCentre = vec3(0,0,-.00442746)
local function addOffset(point, matrix, offset, sign)
  return point:addScaled(matrix.side,sign*offset.x):addScaled(matrix.up,sign*offset.y)
    :addScaled(matrix.look,sign*offset.z)
end

local function addObject(item, draw)
  local size, yaw, roll = item[5], item[6], item[7]
  local c, s, a, b = math.cos(yaw), math.sin(yaw), math.cos(roll), math.sin(roll)
  local origin = vec3(item[2],item[3],item[4])
  local span = size
  local transform = mat4x4(vec4(c*a*span,b*span,-s*a*span,0), vec4(-c*b*span,a*span,s*b*span,0),
    vec4(s*span,0,c*span,0), vec4(origin.x,origin.y,origin.z,1))
  local o = {p=origin, size=size, base=transform, transform=mat4x4.identity(), draw=draw}
  if item[1] == 'station' then
    o.pivot, o.period = stationHub, 36
    o.axis = addOffset(vec3(), transform, vec3(-.4063075,-.3505232,.8438292), 1):normalize()
  elseif item[1] == 'monolith' then
    o.pivot, o.period = keelCentre, 48
    o.axis = vec3():set(transform.up):normalize()
  end
  if o.pivot then addOffset(o.p, transform, o.pivot, 1) end
  objects[#objects+1] = o
end

local lib
local function loadOrbit(data, panorama)
  if not data or not data.objects or not data.clouds then return end
  if data.music then
    original, music = data.music, data.music
    songGain = ac.INIConfig.raceConfig():get('MAP2LAP_AUDIO', 'SONG_GAIN', 1)
    mix = ac.connect({ac.StructItem.key('Map2LapStageMix'),
      musicVolume=ac.StructItem.float(), gameGain=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
    playhead = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
      position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
    meter = ac.connect({ac.StructItem.key('Map2LapSpaceEnergy'),
      energy=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
  end
  local ice = (data.design or data.rocks)=='ice'
  if ice then
    -- Play refreshes the sky script on older builds which still list floating ice.
    local grounded = {}
    for _,item in ipairs(data.objects) do
      if not item[1]:find('^rock') then grounded[#grounded+1] = item end
    end
    data.objects = grounded
  end
  nebula = {mesh=sky, transform='original', textures={txNebula=io.relative(panorama or 'map2lap_nebula.jpg')},
    values={gClear=1, gEnergy=.5, gPolarTime=ice and 0 or -1, gDay=0},shader=[[
float4 main(PS_IN pin) {
  float3 ray = normalize(pin.PosC);
  float2 uv = float2(.5+atan2(-ray.z,-ray.x)/6.2831853, .5-asin(clamp(ray.y,-1.,1.))/3.1415927);
  float3 haze = txNebula.Sample(samAnisotropic,uv).rgb;
  // Keep the black sky and star cores steady. A cyan edge remains visible under auto exposure.
  float peak = max(haze.r, max(haze.g, haze.b));
  float cloud = smoothstep(.075,.20,peak)*(1.-smoothstep(.60,.90,peak));
  float power = smoothstep(.20,.80,gEnergy);
  float gain = exp2(3.2*power-1.35);
  float3 glow = pow(haze,2.2)*lerp(1.,gain,cloud);
  glow += float3(.015,.23,.28)*power*power*cloud*peak;
  if (gPolarTime >= 0 && ray.y > 0) {
    // Loop the curtains in azimuth, including the panorama seam. Thin vertical
    // rays start at the green lower edge and gradually fade into violet.
    float a = atan2(ray.z,ray.x);
    float t = gPolarTime*.12;
    float fold = sin(5*a+t)+.39*sin(13*a-t)+.13*sin(27*a+2*t);
    float y = ray.y-.22-.065*fold-.055*sin(2*a-t);
    float k = a+.05*fold+.03*sin(5*ray.y+t);
    float filaments = .67+.16*sin(89*k+t)+.12*sin(167*k-t)+.05*sin(313*k);
    float curtain = exp(-8*abs(y))*smoothstep(-.045,.012,y);
    float3 colour = lerp(float3(.035,.95,.63),float3(.46,.22,1),smoothstep(.02,.21,y));
    glow = glow*.48 + colour*filaments*curtain*(.35+.65*power)*(.64+.36*sin(3*a+t));
  }
  // Lift the horizon towards blue by day, with a warm band during twilight.
  // Roll off bright clouds to keep their colour behind the road silhouette.
  float horizon = exp(-5.*abs(ray.y));
  float twilight = 4.*gDay*(1.-gDay);
  float3 light = float3(.01,.033,.098) + float3(.035,.08,.14)*horizon;
  glow /= 1.+.65*gDay*max(glow.r,max(glow.g,glow.b));
  glow += gDay*light + float3(.12,.042,.026)*horizon*twilight;
  return float4(glow*gWhiteRefPoint, gClear);
}
]]}
  lib = lib or ac.findNodes('trackRoot:yes'):loadKN5('map2lap_orbit.kn5')
  if not lib then error('Cannot load orbital models') end
  lib:setVisible(false)
  local draws = {}
  for _, item in ipairs(data.objects) do
    local name = item[1]
    if not draws[name] then
      local mesh = lib:findMeshes('nocol_orbit_'..name)
      if mesh:size() ~= 1 then error('Missing orbital model '..name) end
      if name == 'station' then
        local far = lib:findMeshes('nocol_orbit_station-far')
        local solar = io.relative('map2lap_solar.dds')
        draws[name] = {mesh=mesh, near=mesh, far=far:size()==1 and far or nil, shader=stationShader,
          textures={txSolar=io.fileExists(solar) and solar or false},
          values={gCentreC=vec3(), gRingX=vec3(), gRingY=vec3(), gTurn=0, gDistant=0}}
      elseif data.rocks and name:sub(1,4) == 'rock' then
        local rock = {mesh=mesh, shader=rockShader, textures={txRock=io.relative('map2lap_rocks.dds')}}
        if data.rocks == 'lava' then
          rock.shader = magmaShader
        elseif data.rocks == 'route' then
          -- Space uses the same spherical UVs as the cratered moon. Its old
          -- diffuse map has orange fissures baked in, even with glow off.
          rock.textures.txRock = disc.textures.txMoon
          rock.values = {gGain=.36, gGlow=0}
        else
          -- Keep pale sandstone subdued against the night sky, even on the sunlit face.
          rock.values = data.rocks == 'desert' and {gGain=.08, gGlow=0} or {gGain=1, gGlow=.48}
        end
        draws[name] = rock
      elseif name == 'monolith' and io.fileExists(io.relative('map2lap_runes.dds')) then
        draws[name] = {mesh=mesh, shader=monolithShader, textures={txRunes=io.relative('map2lap_runes.dds')},
          values={gCentreC=vec3(), gRight=vec3(), gUp=vec3(), gForward=vec3(), gPixels=1, gFilter=0}}
      else
        draws[name] = {mesh=mesh, shader=hullShader}
      end
    end
    if liveMeter then
      -- A live song is joined in its predecessor's exit frame. Its orbital
      -- models use the same local coordinates and yaw as its original road.
      local x, z = item[2], item[4]
      local c, s = liveMeter.cosine, liveMeter.sine
      item[2] = liveMeter.ox + c*x - s*z
      item[3] = liveMeter.oy + item[3]
      item[4] = liveMeter.oz + s*x + c*z
      item[6] = item[6] - math.atan2(s, c)
    end
    addObject(item, draws[name])
  end
  -- Before the design selector the rock set identified the surroundings.
  local space = data.design == 'space' or (not data.design and (not data.rocks or data.rocks == 'route'))
  if not space then data.clouds = {} end
  for _, row in ipairs(data.clouds) do
    local x,z = math.floor(row[1]/100), math.floor(row[3]/100)
    clouds[x] = clouds[x] or {}
    clouds[x][z] = clouds[x][z] or {}
    local cell = clouds[x][z]
    cell[#cell+1] = row
  end
  ac.log('Space loaded '..#objects..' objects and '..#data.clouds..' dust packets')
end
if orbitText and not liveMeter then loadOrbit(JSON.parse(orbitText)) end
orbitText = nil

-- Follow the road under the car, including a late arrival and reversing.
-- Reuse the two KN5 libraries across songs and keep only the current placements.
local skyIndex, originX, originY, originZ, cosine, sine
local function liveBackdrop()
  local id = liveMeter.sky or 0
  if id == skyIndex and originX == liveMeter.ox and originY == liveMeter.oy and originZ == liveMeter.oz
      and cosine == liveMeter.cosine and sine == liveMeter.sine then return end
  skyIndex, originX, originY, originZ = id, liveMeter.ox, liveMeter.oy, liveMeter.oz
  cosine, sine = liveMeter.cosine, liveMeter.sine
  local stem = id == 0 and 'live' or 'live_'..id
  setPlanets(id == 0 and listed or JSON.parse(io.load(io.relative(stem..'_planets.json'))))
  objects, clouds = {}, {}
  local data = JSON.parse(io.load(io.relative(stem..'_orbit.json')))
  loadOrbit(data, id == 0 and 'map2lap_nebula.jpg' or stem..'_nebula.jpg')
end

local spark = {pos=vec3(), width=0, height=0, values={gTint=0, gGain=1}, shader=[[
float4 main(PS_IN pin) {
  float2 q = pin.Tex*2.-1.;
  float r = dot(q,q);
  clip(1.-r);
  float3 tint = lerp(float3(1.,.09,.57),float3(.08,.72,1.),gTint);
  float3 colour = lerp(tint,1.,.6*exp(-40.*r));
  return float4(colour*gWhiteRefPoint*2., gGain*(.8*exp(-15.*r)+.2*exp(-4.*r)));
}
]]}
local function populate(row)
  local seed = row[12]
  local function random()
    seed = seed*16807%2147483647
    return seed/2147483647
  end
  local r, u = vec3(row[4],row[5],row[6]), vec3(row[7],row[8],row[9])
  local f = vec3():setCrossNormalized(u, r)
  row.specks = {}
  local count = math.floor(10*row[11]+.5)
  local width = row[10]
  local left, right = row[13] or width+1.5, row[14] or width+1.5
  local side = math.floor(count/4+.5)
  for i=1,count do
    -- Half the dust over the road. Fill both runoffs to their respective field edges,
    -- even on a bend where the inside strip narrows to clear a returning road.
    local offset
    if i <= side then
      offset = -width-(left-width)*(i-1+random())/side
    elseif i > count-side then
      offset = width+(right-width)*(count-i+random())/side
    else
      offset = width*(2*(i-side-1+random())/(count-2*side)-1)
    end
    local centre = vec3(row[1],row[2],row[3]):addScaled(r, offset):addScaled(f, 8*random()-4)
    -- Keep the dust dense at cockpit height. Spread the upper tail over
    -- another ten metres and fade its last five to avoid a flat ceiling.
    local t = random()
    local height = 5*t + 10*t*t*t
    centre:addScaled(u, .55+height)
    local fade = math.min(1, (15-height)/5)
    row.specks[i] = {p=centre, tint=offset<0 and 0 or 1, phase=6.28*random(), radius=.025+.061*random(),
                     opacity=fade*fade*(3-2*fade)}
  end
end

local function drawCloud(row, camera, look)
  if not row.specks then populate(row) end
  for _, dot in ipairs(row.specks) do
    local dx, dy, dz = dot.p.x-camera.x, dot.p.y-camera.y, dot.p.z-camera.z
    local depth = dx*look.x+dy*look.y+dz*look.z
    if depth > 2 and depth < 76 then
      local phase = dot.phase+clock*.63
      spark.pos:set(dot.p)
      spark.pos.y = spark.pos.y+.28*math.sin(phase)
      spark.pos.x = spark.pos.x+.19*math.cos(phase)
      -- A round camera-facing sprite stays at one depth even at highway speeds.
      spark.width, spark.height = dot.radius*2, dot.radius*2
      spark.values.gTint = dot.tint
      spark.values.gGain = dot.opacity*math.min(1,(76-depth)/28,(depth-2)/8)*(.58+.32*bass)
      render.shaderedQuad(spark)
    end
  end
end

-- Keep real depth until a whole sphere would leave the sky box. Pulling every distant
-- rock ten times closer can put it between the camera and a tunnel arch or another deck.
local rotation = (nebula or liveMeter) and quat.fromAngleAxis(0, worldUp)
local function orbitTransform(o, camera, x, y, z)
  local r = o.size*.5
  local scale = .8*math.min(axisLimit(camera.x,x,r,low.x,high.x),
    axisLimit(camera.y,y,r,low.y,high.y), axisLimit(camera.z,z,r,low.z,high.z))
  if scale >= 1 and not o.axis then return o.base end
  if scale <= 0 then return nil end
  scale = math.min(scale, 1)
  local matrix = o.transform
  matrix.side:set(o.base.side):scale(scale)
  matrix.up:set(o.base.up):scale(scale)
  matrix.look:set(o.base.look):scale(scale)
  matrix.position:set(camera):scale(1-scale):addScaled(o.p,scale)
  if o.axis then
    -- Always start from the placed frame, so the hub stays fixed across LOD changes.
    rotation:setAngleAxis(2*math.pi*((orbitTime/o.period)%1), o.axis)
    matrix.side:rotate(rotation)
    matrix.up:rotate(rotation)
    matrix.look:rotate(rotation)
    addOffset(matrix.position, matrix, o.pivot, -1)
  end
  return matrix
end

local function stationLight(values, matrix, camera)
  -- The GLB has a baked tilt. Its hub is offset from the bounding-box centre.
  local x,y,z = matrix.side,matrix.up,matrix.look
  addOffset(values.gCentreC:set(matrix.position):sub(camera), matrix, stationHub, 1)
  local inv = 1/x:lengthSquared()
  values.gRingX:set(x):scale(.87266):addScaled(y,.12492):addScaled(z,.47208):scale(inv)
  values.gRingY:set(x):scale(-.27088):addScaled(y,.92819):addScaled(z,.25513):scale(inv)
  values.gTurn = (orbitTime/4)%1
end

local function monolithLight(values, matrix, camera, pixels)
  local inv = 1/matrix.side:lengthSquared()
  values.gCentreC:set(matrix.position):sub(camera)
  values.gRight:set(matrix.side):scale(inv)
  values.gUp:set(matrix.up):scale(inv)
  values.gForward:set(matrix.look):scale(inv)
  -- The narrow bevels are about 70 cm wide on a 160 m keel. At one
  -- projected pixel use the filtered face, at two keep the full relief.
  local view = values.gCentreC
  local facing = math.abs(view:dot(matrix.look))*math.sqrt(inv/math.max(1,view:lengthSquared()))
  local t = math.max(0,math.min(1,(440-pixels*facing)/220))
  values.gPixels,values.gFilter = pixels,t*t*(3-2*t)
end

local function drawOrbit(camera, look, focalLength)
  render.setCullMode(render.CullMode.None)
  render.setBlendMode(render.BlendMode.Opaque)
  render.setDepthMode(render.DepthMode.Normal)
  for _, o in ipairs(objects) do
    local x,y,z = o.p.x-camera.x,o.p.y-camera.y,o.p.z-camera.z
    local d = math.sqrt(x*x+y*y+z*z)
    if (o.size > 3.2 or d < 380) and x*look.x+y*look.y+z*look.z > -.4*d-o.size and o.size > .0008*d then
      o.draw.transform = orbitTransform(o, camera, x, y, z)
      if o.draw.transform then
        if o.draw.near then
          -- Below about two pixels per 3.5 m porthole, use the continuous shell.
          -- Even at high resolution, metre-deep window boxes fight at kilometre range.
          -- Separate entry and exit thresholds avoid switching back and forth in a bend.
          local pixels = focalLength*o.size/math.max(1,d)
          o.distant = o.draw.far and (pixels < (o.distant and 320 or 260) or d > (o.distant and 1400 or 1650))
          o.draw.mesh = o.distant and o.draw.far or o.draw.near
          o.draw.values.gDistant = o.distant and 1 or 0
          stationLight(o.draw.values, o.draw.transform, camera)
        elseif o.draw.shader == monolithShader then
          monolithLight(o.draw.values, o.draw.transform, camera, focalLength*o.size/math.max(1,d))
        end
        render.mesh(o.draw)
      end
    end
  end
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setDepthMode(render.DepthMode.ReadOnly)
  if not next(clouds) then return end
  local cx,cz = math.floor(camera.x/100),math.floor(camera.z/100)
  for x=cx-1,cx+1 do
    for z=cz-1,cz+1 do
      local cell = clouds[x] and clouds[x][z]
      if cell then
        for _, row in ipairs(cell) do
          local dx,dy,dz = row[1]-camera.x,row[2]-camera.y,row[3]-camera.z
          if dx*dx+dy*dy+dz*dz < 90*90 then drawCloud(row,camera,look) end
        end
      end
    end
  end
end

local visible
function script.draw3D()
  local sim = ac.getSim()
  local backdrop = not (liveMeter and liveMeter.underwater)
  if backdrop ~= visible then sky:setVisible(backdrop); visible = backdrop end
  if not backdrop then return end
  if liveMeter then liveBackdrop() end
  local day, clear = skyLight(sim)
  render.setDepthMode(render.DepthMode.ReadOnly)
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setCullMode(render.CullMode.None)
  if clear > .01 then
    if nebula then
      -- Draw on the actual sky surface, behind all opaque road and tunnel geometry.
      render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
      nebula.values.gClear, nebula.values.gEnergy, nebula.values.gDay = clear, energy, day
      if nebula.values.gPolarTime>=0 then nebula.values.gPolarTime = orbitTime end
      render.mesh(nebula)
      render.setDepthMode(render.DepthMode.ReadOnly)
    end
    stars.values.brightness = clear*(1-.45*day)
    onFaces(stars)
    local look, camera = sim.cameraLook, sim.cameraPosition
    for _, planet in ipairs(planets) do
      if planet.centre:dot(look) > planet.behind then drawPlanet(planet, camera, clear) end
    end
    if nebula then drawOrbit(camera, look, sim.windowHeight/(2*math.tan(math.rad(sim.cameraFOV)*.5))) end
    render.setBlendMode(render.BlendMode.AlphaBlend)
    render.setDepthMode(render.DepthMode.ReadOnly)
  end
  if day >= 1 then return end
  local moon = ac.getSkyFeatureDirection(ac.SkyFeature.Moon)
  if moon.y <= 0 or moon:dot(sim.cameraLook) <= 0 then return end
  local camera = sim.cameraPosition
  local distance = .98 * wallDistance(camera, moon)
  if distance <= 0 then return end
  pos:set(camera):addScaled(moon, distance)
  -- Preserve the half-degree disc inside a quad three times its diameter.
  local radius = distance * .00465 * 3
  right:setCrossNormalized(moon, math.abs(moon.y)>.999 and vec3(1,0,0) or worldUp):scale(radius)
  up:setCrossNormalized(right, moon):scale(radius)
  disc.p1:set(pos):sub(right):sub(up)
  disc.p2:set(pos):add(right):sub(up)
  disc.p3:set(pos):add(right):add(up)
  disc.p4:set(pos):sub(right):add(up)
  disc.values.brightness = 2.15 * ac.getMoonFraction() * clear * (1-day)
  if disc.values.brightness <= .01 then return end
  render.shaderedQuad(disc)
end
