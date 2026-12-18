-- Wear and road lettering on the Space deck (songwear.py places them). Drawn the way snow_cover.lua draws winter:
-- the road mesh again with transform 'original', depth ReadOnlyLessEqual and BlendMultiply, so AC's own lighting,
-- shadows and the road's glow stay and this pass only scales the finished pixel. Lane and metre come from the road's
-- UV: u across the lane atlas, v = -distance / 16 (obj_to_kn5 stores v negated, like ksEditor).
-- map2lap_roadwear.png holds one column per atlas lane and one row per info.row metres: R worn enamel, G swapped
-- cassettes, B where lane lettering begins, A 255 minus stardust. Last column G selects paint.
local info = JSON.parse(io.load(io.relative('map2lap_roadwear.json')) or '')
if not info then return end
local wear = io.relative('map2lap_roadwear.png')
local glyphs = io.relative('map2lap_roadwear_paint.png')

local shader = [[
float hash(float2 p) { return frac(sin(dot(p, float2(127.1, 311.7))) * 43758.5453); }
float noise(float2 x) {
  float2 i = floor(x), f = frac(x);
  f = f * f * (3 - 2 * f);
  return lerp(lerp(hash(i), hash(i + float2(1, 0)), f.x), lerp(hash(i + float2(0, 1)), hash(i + float2(1, 1)), f.x), f.y);
}
float4 wearAt(int lane, float d) {
  uint w, h;
  txWear.GetDimensions(w, h);
  float r = (d - gOrigin) / gRow - 0.5;
  int r0 = clamp((int)floor(r), 0, (int)h - 1), r1 = clamp(r0 + 1, 0, (int)h - 1);
  lane = clamp(lane, 0, (int)w - 2);
  return lerp(txWear.Load(int3(lane, r0, 0)), txWear.Load(int3(lane, r1, 0)), saturate(r - floor(r)));
}

float4 main(PS_IN pin) {
  float3 base = txBase.Sample(samAnisotropic, pin.Tex).rgb;
  float3 target = base;
  float x = pin.Tex.x * gPanels;            // lanes from the atlas's left edge
  float d = -pin.Tex.y * 16;                // metres along the road: the kn5 holds v negated
  uint w, h;
  txWear.GetDimensions(w, h);
  int lane = clamp((int)floor(x), 0, (int)w - 2);
  int row = clamp((int)floor((d - gOrigin) / gRow), 0, (int)h - 1);
  float4 here = wearAt(lane, d);
  float4 cell = txWear.Load(int3(lane, row, 0));
  float metresX = x * gLane;
  float footprint = length(float2(ddx(metresX), ddy(metresX)));

  // Worn enamel: lighter and greyer in fine scratches along the driving direction. Smooth noise, not hard steps, and
  // once a pixel spans more than a scratch it shows their average, so the distance does not shimmer like a fence.
  float fine = noise(float2(metresX * 28, d / 3));
  fine = lerp(0.5, fine, saturate(1.5 - footprint * 28));
  float scratch = fine * (0.6 + 0.4 * noise(float2(metresX * 3, d * 0.2)));
  target *= lerp(1, float3(1.45, 1.42, 1.32), here.r * scratch);

  // Swapped cassettes: newer enamel, a little brighter and more violet. Nearest row, so the edges stay hard.
  target *= lerp(1, float3(1.22, 1.14, 1.48), cell.g);

  // Stardust blown in: soft drifts of pale regolith.
  float grain = lerp(0.5, noise(float2(metresX * 4, d * 2)), saturate(1.5 - footprint * 4));
  // Feather the outside of a drift over the last quarter lane. Adjacent dusty lanes share
  // the same strength, so their grain continues across the divider without a seam.
  float strength = 1 - here.a;
  float edge = min(frac(x), 1 - frac(x));
  if (strength > 0 && edge < 0.25) {
    int other = lane + (frac(x) < 0.5 ? -1 : 1);
    float adjacent = 1 - wearAt(other, d).a;
    strength = lerp(adjacent, strength, smoothstep(0, 0.25, edge));
  }
  float dust = strength * saturate(noise(float2(metresX * 0.9, d * 0.35)) * 1.6 - 0.3 + 0.4 * grain);
  target = lerp(target, float3(0.34, 0.31, 0.30), dust * 0.85);

  // Both SLOW and kilometre labels repeat around the centre of each complete lane.
  float code = round(cell.b * 255);
  float start = gOrigin + (row + 0.5) * gRow + gSlowMargin - (code - 1) * gSlowStep;
  float centre = lane + 0.5;
  float2 g = float2(0.5 + (x - centre) / 0.76, 1 - (d - start) / gSlowLength);
  // Differentiate the continuous road coordinates so tile and lane boundaries never blur the paint.
  float2 scaled = float2(x / 0.76, -d / gSlowLength) / gColumns;
  float2 gdx = ddx(scaled), gdy = ddy(scaled);
  if (code > 0.5 && all(g >= 0) && all(g <= 1)) {
    float label = round(txWear.Load(int3(w - 1, row, 0)).g * 255);
    float2 tile = float2(fmod(label, gColumns), floor(label / gColumns));
    float ink = txPaint.SampleGrad(samAnisotropic, (tile + g) / gColumns, gdx, gdy).r;
    ink *= 0.82 + 0.18 * lerp(0.5, noise(float2(metresX * 6, d * 3)), saturate(1.5 - footprint * 6));
    target = lerp(target, float3(0.80, 0.78, 0.88), ink * 0.92);
  }

#ifdef WET
  // Damp enamel is darker between the neon lines. Keep bright dividers and road lettering.
  float film = noise(float2(metresX*.7, d*.24));
  float paint = smoothstep(.27, .65, max(target.r,max(target.g,target.b)));
  target *= lerp(.75-.22*film, 1, paint);
#endif
  float3 factor = target / max(base, 1e-4);
  return float4(lerp(factor, 1, saturate(pin.Fog)), 1);
}
]]

local function texture(mesh, slot)
  local filename = mesh:getTextureSlotFilename(1, slot)
  if not filename or filename == '' then return nil end
  if filename:find('::', 1, true) then return filename end
  return 'track::track::' .. filename
end

-- Limit the glossy pass to a dozen local sources even on long, densely built streets.
local limit, reach = 12, 90
local cells, wetShader, uniforms
if info.wet then
  cells, uniforms = {}, {gWidth=info.panels*info.lane}
  local lines = {}
  for i=1,limit do
    lines[i] = string.format('light += glint(gLamp%d, gTint%d, pos, ray, normal, rough);', i, i)
    uniforms['gLamp'..i] = vec4(0,0,0,0)
    uniforms['gTint'..i] = vec3(0,0,0)
  end
  wetShader = io.load(io.relative('map2lap_wet.hlsl')):gsub('// LIGHTS', table.concat(lines, '\n'))
  for _, p in ipairs(JSON.parse(io.load(io.relative('map2lap_wet.json')))) do
    local x,z = math.floor(p[1]/reach), math.floor(p[3]/reach)
    cells[x] = cells[x] or {}
    cells[x][z] = cells[x][z] or {}
    table.insert(cells[x][z], {pos=vec4(p[1],p[2],p[3],0), tint=vec3(p[4],p[5],p[6])})
  end
end

local nearby = {}
local function closer(a,b) return a.dist < b.dist end
local function lights()
  local sim = ac.getSim()
  local camera, look = sim.cameraPosition, sim.cameraLook
  local cx, cz = math.floor(camera.x/reach), math.floor(camera.z/reach)
  local count = 0
  for x=cx-1,cx+1 do
    local col = cells[x]
    if col then
      for z=cz-1,cz+1 do
        local sources = col[z]
        if sources then
          for _, source in ipairs(sources) do
            local p = source.pos
            local dx,dy,dz = p.x-camera.x, p.y-camera.y, p.z-camera.z
            -- Prefer lamps ahead, where a low driver's eye sees their reflections.
            source.dist = math.sqrt(dx*dx+dy*dy+dz*dz) + math.max(0, -dx*look.x-dz*look.z)
            if source.dist < reach then
              count = count+1
              nearby[count] = source
            end
          end
        end
      end
    end
  end
  for i=count+1,#nearby do nearby[i] = nil end
  table.sort(nearby, closer)
  -- Fade across two car lengths before a light falls off the list, even in a tight bend.
  local cutoff = count > limit and nearby[limit+1].dist or reach
  for i=1,limit do
    local lamp = uniforms['gLamp'..i]
    local source = nearby[i]
    if source then
      lamp.x,lamp.y,lamp.z = source.pos.x,source.pos.y,source.pos.z
      lamp.w = math.min(1, (cutoff-source.dist)/10)
      uniforms['gTint'..i] = source.tint
    else
      lamp.w = 0
    end
  end
end

local passes
local function collect()
  local result = {}
  local meshes = ac.findMeshes('1ROAD_deck_music?')
  for i = 1, #meshes do
    local mesh = meshes:at(i)
    local name = mesh:name()
    if (name == '1ROAD_deck_music' or name:match('^1ROAD_deck_music_%d+$')) and not meshes:isPhysicsOnlyMesh(i) then
      local base = texture(mesh, 'txDiffuse')
      if base then
        local lo, hi = mesh:getStaticAABB()
        result[#result + 1] = {center = (hi + lo) * 0.5, radius = (hi - lo):length() * 0.5,
          wet = wetShader and {mesh=mesh, transform='original', async=true, shader=wetShader, values=uniforms},
          pass = {mesh = mesh, transform = 'original', async = true, shader = shader, defines={WET=info.wet},
            textures = {txBase = base, txWear = wear, txPaint = glyphs},
            values = {gPanels = info.panels, gColumns = info.columns, gRow = info.row, gOrigin = info.origin, gLane = info.lane,
              gSlowLength = info.slow.length, gSlowStep = info.slow.step, gSlowMargin = info.slow.margin}}}
      end
    end
  end
  return result
end

local function draw(mirror)
  if not passes then passes = collect() end
  if wetShader and not mirror then lights() end
  render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
  render.setBlendMode(render.BlendMode.BlendMultiply)
  for _, p in ipairs(passes) do
    if p.pass.mesh:isVisible() and render.isVisible(p.center, p.radius, false) then
      render.setCullMode(p.pass.mesh:cullMode())
      render.mesh(p.pass)
      if p.wet and not mirror then
        render.setBlendMode(render.BlendMode.BlendAdd)
        render.mesh(p.wet)
        render.setBlendMode(render.BlendMode.BlendMultiply)
      end
    end
  end
end

function script.draw3D() draw(false) end
render.on('mirror.root.transparent', function() draw(true) end)
