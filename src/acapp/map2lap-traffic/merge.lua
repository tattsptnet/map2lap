-- Distances are along the target lane, including its closing edge on laps.
local merge = {}

-- Keep a car length plus a little room at either end of a two-second crossing.
-- The last 32 m remain available for a low-speed restart after waiting for a gap.
local reserve = 32
function merge.length(speed)
  return math.max(24, speed / 3.6 * 2)
end

function merge.approach(speed)
  -- Allow three crossing times to find a gap, match speed and move over.
  return reserve + 3 * merge.length(speed)
end

function merge.endSpeed(remaining)
  -- Keep at least two seconds before the waiting point if the lane is blocked.
  return 3.6 * math.max(0, remaining - reserve) / 2
end

function merge.optional(lane, distance, length)
  if not lane.loop then
    local remaining = lane.totalDistance - distance
    -- Do not finish a pass only to have to merge immediately.
    if remaining < length + (lane.songMerge and reserve + 3*length or 8) then return false end
  end
  -- Over 24 m a 45 m radius hairpin turns by about 30 degrees. Sample at half
  -- that interval to catch a tight bend even in the middle of a fast pass.
  local function direction(at)
    return lane:getDirection(lane.loop and at % lane.totalDistance or at)
  end
  local start = direction(distance)
  for step = 12, length + 11, 12 do
    if start:dot(direction(distance + math.min(length, step))) < 0.866 then return false end
  end
  return true
end

-- The two cursors bracketing the intended position are ordered front to back.
-- Check bumper clearance now and after two seconds of relative motion.
local function room(front, rear, separation)
  local gap = separation - front.dimensions.rear - rear.dimensions.front
  local closing = math.max(0, rear.speedKmh - front.speedKmh) / 3.6
  -- At insertion keep 4 m plus 0.8 seconds. Ordinary following then opens the
  -- full 1.5 second gap. Asking for both full gaps first can deadlock a queue.
  local needed = 4 + 0.8 * rear.speedKmh / 3.6 + 2 * closing
  -- A quarter of the leader's speed opens 1.5 seconds of road over the six-second
  -- approach. Two cars still alongside need not brake as if already in one lane.
  local limit = math.max(0.75 * front.speedKmh, front.speedKmh + (gap - 8 - 1.5 * front.speedKmh / 3.6) * 3.6 / 3)
  return gap >= needed, limit, gap
end

function merge.gap(driver, lane, distance, now, remaining)
  local cars = lane.orderedCars
  local n = cars.length
  if n == 0 then return true end
  local i = lane:findClosestLeftIndex(distance)
  local front = i > 0 and cars[i] or lane.loop and cars[n]
  local rear = i < n and cars[i+1] or lane.loop and cars[1]
  local clear, limit = true, math.huge
  if front then
    local gap = front.distance - distance + (i == 0 and lane.totalDistance or 0)
    clear, limit = room(front.driver, driver, gap)
  end
  if rear then
    local gap = distance - rear.distance + (i == n and lane.totalDistance or 0)
    local fits, speed, clearance = room(driver, rear.driver, gap)
    if not fits then
      local guide = rear.driver.guide
      -- When only a crossing and half a second of reaction time remain, the
      -- waiting car must fall in behind. Never ask two cars to stop side by side.
      if clearance < 4 and (driver.speedKmh < 5 or remaining and remaining < reserve + 1.25*merge.length(driver.speedKmh)) then
        return false, math.min(limit, rear.driver.speedKmh * 0.75)
      end
      -- Renew only while waiting. Half a second covers CSP's longest awareness tick.
      if now and guide and not guide._curManeuver then
        guide.songYieldSpeed, guide.songYieldUntil = speed, now + 500
      end
      return false, clear and math.huge or limit
    end
  end
  return clear, clear and math.huge or limit
end

function merge.limit(guide, now)
  local yield = guide.songYieldUntil and now < guide.songYieldUntil and guide.songYieldSpeed or math.huge
  return math.min(guide.songEndSpeed or math.huge, yield)
end

return merge
