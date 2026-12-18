local lamps = {}
local active = {}

-- Front and rear lens faces in model metres. The distant models combine
-- their lamps with the body paint, so they have no emissive meshes to light.
local lenses = {
  ['bmw_1m.kn5'] = {{0.62, 0.65, 1.90}, {0.64, 0.81, -2.13}},
  ['alfaromeo_giulietta.kn5'] = {{0.62, 0.72, 1.88}, {0.65, 0.92, -2.00}},
}

function lamps.lenses(car)
  return lenses[car.definition.main:match('[^/]+$')]
end

function lamps.add(car)
  local pair = lamps.lenses(car)
  active[car] = pair
  car.songBraking = false
  -- CSP shares the car's paint across both detail levels. A neutral fill
  -- below a tenth of the tail lamp keeps shaded panels readable against ice.
  if car._carPaintMeshes then
    car._carPaintMeshes:setMaterialProperty('ksEmissive', rgb(.08, .08, .08))
  end
end

function lamps.remove(car)
  active[car] = nil
end

function lamps.braking(car, speed, driver, dt)
  -- CSP has no pedal input for traffic. Ignore small cruise corrections below
  -- 0.8 m/s² and release at half that to avoid flicker as braking tapers off.
  local decel = (speed - driver.speedKmh) / (3.6 * dt)
  car.songBraking = decel >= (car.songBraking and 0.4 or 0.8)
      or driver.speedKmh < 1 and driver._targetSpeed <= 0
end

function lamps.tint(lamp, override)
  if not lamp.uniqueMaterialsSet then
    lamp.meshes:ensureUniqueMaterials()
    lamp.uniqueMaterialsSet = true
  end
  local color = override or rgb():setLerp(lamp.colorInactive, lamp.colorActive, lamp.value)
  lamp.meshes:setMaterialProperty('ksEmissive', color)
end

local function set(lamp, value)
  if lamp.value == value then return end
  lamp.value = value
  lamps.tint(lamp)
end

function lamps.update(car)
  -- Apply after CSP's four-frame lamp update, also on the first frame of a
  -- pooled model. CSP's separate and combined reds peak at 5 and 50 respectively.
  local lod = car._fullLOD
  if not lod then return end
  local lights = lod._lights
  local tail = car.headlightsActive and 1 or 0
  set(lights.rear, tail / 5)
  set(lights.brakes, car.songBraking and 1 or 0)
  set(lights.rearCombined, car.songBraking and 1 or tail / 50)
end

local function drawPair(car, pair, camera, night)
  local tr = car._transform
  local delta = camera - tr.position
  local distance = delta:lengthSquared()
  if distance >= 400^2 then return end
  local along = delta:dot(tr.look)
  local lod = car._fullLOD
  local front = along > pair[1][3]
  if front then
    -- CSP can take several frames to obtain a full model and light its meshes.
    if not night or lod and lod._lights.headlights.value > 0 then return end
  elseif lod or along >= pair[2][3] then return end

  -- Keep a 20 cm lamp at least about a pixel across at 900p and 50° FOV.
  -- Fade over the last 100 m before CSP's distant spawn zone starts at 400 m.
  distance = math.sqrt(distance)
  local radius = math.max(0.10, distance*0.00055)
  local intensity = 8 * math.min(1, (400-distance)/100)
  local lens = front and pair[1] or pair[2]
  local dir = front and tr.look or -tr.look
  local color = front and rgbm(intensity, intensity, intensity, 1)
      or rgbm(car.songBraking and intensity or intensity/50, 0, 0, 1)
  for side = -1, 1, 2 do
    local pos = tr:transformPoint(vec3(side*lens[1], lens[2], lens[3]))
    render.circle(pos, dir, radius, color)
  end
end

function lamps.draw()
  -- Match CSP's clock even beyond the range where it updates headlightsActive.
  local sim = ac.getSim()
  local night = sim.timeHours < 10 or sim.timeHours > 19
  render.setDepthMode(render.DepthMode.Normal)
  for car, pair in pairs(active) do
    if (night or car.songBraking) and not car:crashed() then
      drawPair(car, pair, sim.cameraPosition, night)
    end
  end
end

return lamps
