-- CSP drops the lane cursor on impact. Keep the physical footprint until the
-- car is released, including while its sleeping collider is out of the pool.
local incidents = {}
local lamps = require('lamps')
local wrecks = {}
-- Allow room for a low-speed crossing once a gap opens in the next lane.
local reserve = 14
local brake = 4.5  -- Easy driver's deceleration in m/s², also used for bends.

-- Traffic models expose lamp groups, not individual indicators. Temporarily
-- tint the paired lamps and restore CSP's current intensity before LOD reuse.
local function flash(lod, on)
  if not lod or not on and not lod.songAmber then return end
  local lights = lod._lights
  local amber = on and rgb(50, 16, 0)
  lamps.tint(lights.headlights, amber)
  lamps.tint(lights.rear, amber)
  lamps.tint(lights.rearCombined, amber)
  lod.songAmber = on
end

function incidents.restore(lod)
  flash(lod, false)
end

local function drawPair(tr, lens)
  local dir = lens[3] > 0 and tr.look or -tr.look
  -- Three small LEDs fit across a 14 cm lens without covering the brake lamp.
  local amber = rgbm(2, 0.19, 0.005, 1)
  for side = -1, 1, 2 do
    for i = -1, 1 do
      local pos = tr:transformPoint(vec3(side*(lens[1]+0.046*i), lens[2], lens[3]))
      render.circle(pos, dir, 0.021, amber)
    end
  end
end

function incidents.draw()
  for car, state in pairs(wrecks) do
    local pair = state.lenses
    if pair and state.age % 0.8 < 0.4 then
      render.setDepthMode(render.DepthMode.Normal)
      drawPair(car._transform, pair[1])
      drawPair(car._transform, pair[2])
    end
  end
end

function incidents.update(car, dt)
  local state = wrecks[car]
  if not state then
    state = {age=0, stopped=0, lanes={}, lenses=lamps.lenses(car)}
    wrecks[car] = state
    -- CSP's driver no longer calls setPos. Its cached pre-impact speed would
    -- command the follower to accelerate towards a stationary obstacle.
    car._speedKmh = 0
  end
  state.age = state.age + dt
  local settled = car._physicsFrozenTracker or car._physics and car._physics:settled()
  state.stopped = settled and state.stopped + dt or 0
  local tr = car._transform
  local pos, dir = tr.position, tr.look
  if state.x ~= pos.x or state.y ~= pos.y or state.z ~= pos.z
      or state.dx ~= dir.x or state.dz ~= dir.z then
    state.x, state.y, state.z, state.dx, state.dz = pos.x, pos.y, pos.z, dir.x, dir.z
    state.lanes = {}
  end
  -- 75 flashes/minute. CSP writes the lamp materials every fourth frame.
  local lod = car._fullLOD
  local on = state.age % 0.8 < 0.4
  if lod and not state.lenses
      and (lod.songAmber ~= on or on and car._frame % 4 == 0) then flash(lod, on) end
end

function incidents.remove(car)
  wrecks[car] = nil
end

function incidents.expired(car)
  -- Leave time for the approaching traffic to pass without holding a full closure for long.
  local state = wrecks[car]
  return state and state.stopped >= 10
end

local function extent(car, axis)
  local tr = car._transform
  return math.abs(tr.look:dot(axis))*car._halfLength + math.abs(tr.side:dot(axis))*car._halfWidth
end

local function project(car, lane)
  local pos = car._transform.position
  local p, e = lane:worldToPointEdgePos(pos)
  if p < 1 then return false end
  local delta = pos - lane:interpolate(p, e)
  local meta = lane.edgesMeta[p]
  -- Reject another deck and clamped projections beyond a lane's open end.
  -- Allow a car's height on a bank or after a rollover.
  local half = extent(car, meta.dir)
  if math.abs(delta.y) > 2 or math.abs(delta:dot(meta.dir)) > half then return false end
  return {distance=lane:pointEdgePosToDistance(p, e), half=half,
          clearance=math.abs(delta:dot(meta.side))-extent(car, meta.side)}
end

local function footprint(car, state, lane)
  local hit = state.lanes[lane]
  if hit == nil then
    hit = project(car, lane)
    state.lanes[lane] = hit
  end
  return hit
end

function incidents.alongside(car, lane, width)
  local state = wrecks[car]
  if not state or state.stopped == 0 then return false end
  local hit = footprint(car, state, lane)
  return hit and hit.clearance >= width + 0.5
end

function incidents.gap(lane, distance, driver)
  local gap = math.huge
  for car, state in pairs(wrecks) do
    local hit = footprint(car, state, lane)
    -- Include CSP's half-metre wander to either side of the lane centre.
    if hit and hit.clearance < driver.car._halfWidth + 0.5 then
      local d = hit.distance - distance
      if lane.loop then d = (d + hit.half) % lane.totalDistance - hit.half end
      if d >= -hit.half then gap = math.min(gap, d - hit.half - driver.dimensions.front) end
    end
  end
  return gap
end

function incidents.fits(lane, distance, driver, length)
  return incidents.gap(lane, distance, driver) > length + reserve
end

local function ahead(cursor, driver)
  if not cursor then return math.huge end
  return incidents.gap(cursor.lane, cursor.distance, driver)
end

function incidents.limit(driver)
  if not next(wrecks) or not driver.car then return math.huge end
  local guide = driver.guide
  local move = guide._curManeuver
  local gap = ahead(guide._curCursor, driver)
  if move and move.origin and move.target then
    gap = ahead(move.target, driver)
    local origin = ahead(move.origin, driver)
    -- Keep moving if we will be clear before reaching the wreck. Stopping
    -- halfway through a safe crossing would pin both lanes.
    if origin < move.length - move.travel + 3 then gap = math.min(gap, origin) end
  end
  -- Leave 14 m to restart into a gap from rest. Ease off over four seconds,
  -- or start earlier for fast traffic using the easy driver's 4.5 m/s².
  local room = gap - reserve
  -- In the final metre the four-second approach drops below 1 km/h.
  -- Ask for a full stop instead of creeping towards the waiting point.
  if room <= 1 then return 0 end
  return 3.6 * math.min(room / 4, math.sqrt(2 * brake * room))
end

function incidents.escape(driver, cursor)
  if not next(wrecks) then return end
  local gap = ahead(cursor, driver)
  local speed = driver.speedKmh / 3.6
  -- Look two seconds beyond the braking approach. At low speed allow
  -- enough road for two minimum-length lane changes and the waiting gap.
  if gap <= reserve + math.max(48, 6*speed, speed*speed/(2*brake) + 2*speed) then return gap end
end

return incidents
