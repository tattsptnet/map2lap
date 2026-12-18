-- CSP owns the cars, collision, following distances and intersection reservations.
-- These rules apply only inside the Map2Lap music mode's Lua state.
local settings = ac.INIConfig.raceConfig():mapSection('MAP2LAP_TRAFFIC', {
  PLAN = 'traffic.json', SPACING = 200, DRIVERS = 12, SPEED_MULT = 1.5, DESPAWN_M = 0
})
local runtime = require('shared/sim/traffic').run({
  jsonConfigurationFilename = ac.getTrackDataFilename(settings.PLAN),
  driversCount = settings.DRIVERS,
  speedMultiplier = settings.SPEED_MULT
})
if not runtime then error('Could not read the music traffic plan') end
-- The runtime loads TrafficConfig into this mode before the first simulation step.
if settings.DESPAWN_M > 0 then
  require('TrafficConfig').despawnDistance = settings.DESPAWN_M
end

-- At preload CSP puts fresh collision bodies in its pool at world (0, 0, 0),
-- the start line of a song track. Releasing through the physics API also
-- detaches the body from the world until a traffic car takes it from the pool.
local CarPhysics = require('TrafficCarPhysics')
function CarPhysics.prepare(definition)
  CarPhysics.release(CarPhysics(definition))
end

local Lane = require('TrafficLane')
local bends = require('bends')
local merge = require('merge')
local incidents = require('incidents')
local lamps = require('lamps')
local initializeLane = Lane.initialize
function Lane:initialize(def)
  initializeLane(self, def)
  self.songMerge, self.songOpen = def.params.songMerge, def.params.songOpen
end

-- CSP's speed multiplier scales vehicle models. Raise the road's free-flow
-- speed too, before CSP computes bend speeds and braking zones at merges.
local finalize = Lane.finalize
function Lane:finalize()
  if settings.SPEED_MULT ~= 1 then
    for i = 1, self.size do
      local edge = self.edgesMeta[i]
      edge.speedLimit = edge.speedLimit * settings.SPEED_MULT
    end
  end
  finalize(self)
  bends.prepare(self, settings.SPEED_MULT)
end

local stockDrop = Lane.randomDropSpot
function Lane:randomDropSpot(...)
  local d = stockDrop(self, ...)
  if not d then return end
  -- Do not spawn a driver inside the waiting area at the end of a short lane.
  if self.songMerge and self.totalDistance - d < merge.approach(self.edgesMeta[1].speedLimit) then return end
  -- Keep CSP's visibility and collision checks. Offset the placement windows of
  -- adjacent lanes so the initial population leaves gaps across the carriageway.
  local spacing = settings.SPACING
  if self:distanceToNearest(d) < spacing * 0.55 then return end
  if self.totalDistance > spacing * 2 and (d / spacing + self.id * 0.38) % 1 > 0.55 then return end
  return d
end

local TrafficCar = require('TrafficCar')
local repaint = TrafficCar.repaintFor
function TrafficCar:repaintFor(driver)
  repaint(self, driver)
  lamps.add(self)
end

-- One new ray per typical wheelbase. Blend the bracketing planes instead
-- of snapping the car to a different triangle at every sample.
local wheelbase = 2.5
local probeFrom, down = vec3(), vec3(0, -1, 0)
local function probe(p, look, ahead, ground, normal)
  -- A short vertical ray isolates this deck under bridges and tunnel roofs.
  probeFrom:set(p.x + look.x*ahead, p.y + 1 + look.y*ahead, p.z + look.z*ahead)
  return physics.raycastTrack(probeFrom, down, 2, ground, normal) >= 0 and normal.y > 0.5
end

local function planeHeight(p, g, n)
  return g.y - ((p.x-g.x)*n.x + (p.z-g.z)*n.z) / n.y
end

local function progress(p, g, a)
  -- Project in plan so CSP's original height cannot advance the blend.
  local x, z = a.x-g.x, a.z-g.z
  local span = x*x + z*z
  if span == 0 then return 1 end
  return math.max(0, ((p.x-g.x)*x + (p.z-g.z)*z) / span)
end

local function alignToRoad(car)
  local tr = car._transform
  local p, look, n = tr.position, tr.look, tr.up
  if not car.songGround then
    car.songGround, car.songNormal = vec3(), vec3()
    car.songAhead, car.songAheadNormal = vec3(), vec3()
  end
  -- Refresh both ends after a teleport, a missed probe or a recycled car.
  if not car.songHasGround or car.songGround:distanceSquared(p) > (2*wheelbase)^2 then
    car.songHasGround = false
    if not probe(p, look, 0, car.songGround, car.songNormal) then return end
  elseif progress(p, car.songGround, car.songAhead) >= 1 then
    car.songGround, car.songAhead = car.songAhead, car.songGround
    car.songNormal, car.songAheadNormal = car.songAheadNormal, car.songNormal
    car.songHasGround = false
  end
  if not car.songHasGround then
    car.songHasGround = probe(p, look, wheelbase, car.songAhead, car.songAheadNormal)
  end
  local g, a = car.songGround, car.songAhead
  local h = planeHeight(p, g, car.songNormal)
  if car.songHasGround then
    local t = math.min(1, progress(p, g, a))
    h = h + (planeHeight(p, a, car.songAheadNormal)-h)*t
    n:setLerp(car.songNormal, car.songAheadNormal, t):normalize()
  else
    n:set(car.songNormal)
  end
  -- Keep the driver's horizontal heading, including during a lane change.
  look.y = -(look.x*n.x + look.z*n.z) / n.y
  look:normalize()
  tr.side:setCrossNormalized(look, n)
  p.y = h
end

local initializePos = TrafficCar.initializePos
function TrafficCar:initializePos(from, to)
  initializePos(self, from, to)
  self.songHasGround = false
  alignToRoad(self)
end

local updateCarPhysics = TrafficCar.updatePhysics
function TrafficCar:updatePhysics(dlen, dt)
  -- CSP copies the model pose to its traffic collider inside this call.
  if not self:crashed() then alignToRoad(self) end
  return updateCarPhysics(self, dlen, dt)
end

local updateCar = TrafficCar.update
function TrafficCar:update(dt)
  updateCar(self, dt)
  if not self.active then return end
  if self:crashed() then
    incidents.update(self, dt)
  else
    if not self._physics then alignToRoad(self) end
    lamps.update(self)
  end
end

local releaseLOD = TrafficCar.releaseFullLOD
function TrafficCar:releaseFullLOD()
  incidents.restore(self._fullLOD)
  releaseLOD(self)
end

local releaseCar = TrafficCar.release
function TrafficCar:release()
  lamps.remove(self)
  incidents.remove(self)
  releaseCar(self)
end

-- CSP reports 50 m of clear road for a follower. Its speed controller then
-- limits the leader to about 100 km/h. Check the whole player's footprint
-- against our rear bumper, including angled corners during a pass.
local function behindCar(car, other)
  local tr, player = car._transform, other.car
  local behind = (tr.position-player.position):dot(tr.look) - car._halfLength
  if behind <= 0 then return false end
  return behind > math.abs(player.look:dot(tr.look))*other._halfLength
                + math.abs(player.side:dot(tr.look))*other._halfWidth
end

local stockDistance = TrafficCar.freeDistanceTo
local clear = require('clearance')
function TrafficCar:freeDistanceTo(other, hint)
  if not hint and other.car and behindCar(self, other) then return math.huge end
  local driver = self.driver
  local guide = driver and driver.guide
  local cursor = guide and guide._curCursor
  if cursor and not guide._curManeuver and not hint and incidents.alongside(other, cursor.lane, self._halfWidth) then
    return math.huge
  end
  -- CSP reports 10 m even for parallel cars on separate lanes. Measure
  -- lateral clearance at the player's station so this works on bends.
  if other.car and cursor and not guide._curManeuver and not hint then
    local lane, player = cursor.lane, other.car
    local p, e = lane:worldToPointEdgePos(player.position)
    if p > 0 then
      local meta = lane.edgesMeta[p]
      local along, across = meta.dir, meta.side
      local heading = player.look:dot(along)
      if math.abs(heading) > 0.9 and meta.distanceToNextLink > 18 then
        local centre = lane:interpolate(p, e)
        local origin = cursor:calculateCurrentPosInto(vec3(), true)
        local offset = (player.position-centre):dot(across) - (self:getPosRef()-origin):dot(cursor.edgeMeta.side)
        if clear(offset, player.velocity:dot(across), player.look:dot(across), heading,
                 other._halfWidth, other._halfLength, self._halfWidth) then return math.huge end
      end
    end
  end
  return stockDistance(self, other, hint)
end

local Driver = require('TrafficDriver')
local Tags = require('DistanceTags')
local Maneuver = require('ManeuverBase')

-- Release from the driver phase. The car factory iterates its active list
-- during physics updates and must not lose a car in the middle of that loop.
local updateDriver = Driver.update
function Driver:update(dt)
  if self.car and incidents.expired(self.car) then
    self.carFactory:release(self.car)
    self.car, self.pauseFor = nil, 0
    return
  end
  -- CSP decides the new speed after copying the previous one to the model.
  -- Distant drivers save skipped time for their next speed decision.
  local car, speed, skipped = self.car, self.speedKmh, self._farSkipDt or 0
  updateDriver(self, dt)
  if car and self.car == car and not car:crashed() then
    local elapsed = dt + skipped - (self._farSkipDt or 0)
    if elapsed > 0 then lamps.braking(car, speed, self, elapsed) end
  end
end

local function preferredSpeed(driver, edge)
  return math.min(driver.maxSpeed, edge.speedLimit * (0.6 + 0.4*driver.speedy))
end

-- Leave 1.5 seconds of road behind a moving car in addition to CSP's standing gap.
-- Recover a spacing error over three seconds, so a short change in the leader's speed
-- reaches the follower only partly. A shorter correction than the headway would
-- make the follower accelerate when the leader slows.
local headway, correction = 1.5, 3
local function followCar(self)
  local tag, ahead = self._distanceTag, self._nextCar
  if tag ~= Tags.LaneCursorCarInFront and tag ~= Tags.LaneCursorLoopAround then return end
  if not ahead or not self.car or self.guide._curManeuver or self.pauseFor > 0
      or self._targetSpeed <= 0 or ahead:crashed() then return end

  -- CSP multiplies the gap-limited speed by the bend penalty at every car in a queue.
  -- Apply that penalty only to the free road speed. The leader already took the turn.
  local bend = preferredSpeed(self, self.guide:getMeta()) / (1 + 4*math.abs(self.car.turn))
  local lead = ahead:getSpeedKmh()
  local gap = self._distanceToNext - self._optimalBaseMargin
  local follow = lead + (gap*3.6 - headway*lead)/correction
  -- Below CSP's stationary threshold the obstacle may stay put through the whole bend.
  if lead < 1 then follow = math.min(follow, self._targetSpeed) end
  self._targetSpeed = math.min(bend, follow)
end

local stockTarget = Driver.updateTargetSpeed
function Driver:updateTargetSpeed()
  stockTarget(self)
  followCar(self)
  local bend = bends.limit(self.guide, self.speedy)
  self._targetSpeed = math.min(self._targetSpeed, bend, merge.limit(self.guide, ac.getSim().time), incidents.limit(self))
end

local Pass = class('SongTrafficPass', Maneuver)
local otherPos = vec3()

function Pass:initialize(guide, lane, p, e, length)
  self.guide, self.length, self.travel = guide, length, 0
  self.origin = guide:stealCurrentLaneCursor()
  self.target = lane:startCursorOnEdge(guide.driver, p, e)
end

function Pass:detach()
  if self.origin then self.origin:detach(); self.origin = nil end
  if self.target then self.target:detach(); self.target = nil end
end

function Pass:advance(speed, dt)
  self.travel = self.travel + speed / 3.6 * dt
  -- Both lanes have enough road before the next junction/end for this maneuver.
  self.origin:advance(speed, dt)
  self.target:advance(speed, dt)
  if self.travel >= self.length then
    self.guide:adoptCurrentCursor(self.target)
    self.target = nil
    self:detach()
    return true
  end
  return false
end

function Pass:calculateCurrentPosInto(out, estimate)
  local t = math.min(self.travel / self.length, 1)
  self.origin:calculateCurrentPosInto(out, estimate)
  self.target:calculateCurrentPosInto(otherPos, estimate)
  return out:setLerp(out, otherPos, t*t*(3-2*t))
end

function Pass:handlesDistanceToNext() return true end

function Pass:distanceToNextCar()
  local a, ca, ta = self.origin:distanceToNextCar()
  local b, cb, tb = self.target:distanceToNextCar()
  if a < b then return a, ca, ta end
  return b, cb, tb
end

local function hasRoad(lane, d, edge, length)
  return edge.allowLaneChanges and edge.distanceToNextLink > length + 24
    and merge.optional(lane, d, length)
end

-- CSP also tries a random escape lane when stopped. Do not let that bypass
-- a pending merge or send the driver into a hairpin or a disappearing lane.
local Change = require('LaneChangeManeuver')
local alternative = Change.findAlternativeLane
function Change.findAlternativeLane(car, lane, edge)
  local guide = car.driver.guide
  local length = merge.length(car.driver.speedKmh)
  if guide.songClosing or not hasRoad(lane, guide._curCursor.distance, edge, length) then return end
  local target = alternative(car, lane, edge)
  if target then
    local p, e = target:worldToPointEdgePos(car:getPosRef())
    if p > 0 and p < target.size then
      local d = target:pointEdgePosToDistance(p, e)
      if hasRoad(target, d, target.edgesMeta[p], length)
          and incidents.fits(target, d, car.driver, length) then return target end
    end
  end
end

local function tryLane(driver, cursor, lane, left, length, required, now, avoid)
  local pos, heading = driver.pos, cursor.edgeMeta.dir
  local p, e = lane:worldToPointEdgePos(pos)
  if p < 1 or p >= lane.size or lane.edgesMeta[p].dir:dot(heading) <= 0.95 then return end
  local delta = lane:interpolate(p, e) - pos
  local across = delta:dot(cursor.edgeMeta.side)
  -- Song panels are four or five metres wide. Exclude overlapping paths
  -- and the lane beyond our neighbour, including on banked curves.
  if math.abs(across) <= 2.5 or math.abs(across) >= 6 or delta:lengthSquared() >= 42 then return end
  if not required and not avoid and (across < 0) ~= left then return end
  local d = lane:pointEdgePosToDistance(p, e)
  -- Check the full bypass before reserving a lane, including normal passes
  -- and mandatory merges into a lane which has lost its crashed cursor.
  if not incidents.fits(lane, d, driver, math.max(length, avoid or 0)) then return end
  local player = ac.getCar(0)
  if player.position:closerToThan(pos, length + 8)
      and math.abs((player.position-pos):dot(cursor.edgeMeta.side) - across) < player.aabbSize.x/2 + driver.car._halfWidth + 0.5 then return end
  if required then
    if not lane.loop and lane.totalDistance - d < length + 8 then return end
    local clear, limit = merge.gap(driver, lane, d, now, cursor.lane.totalDistance - cursor.distance)
    if not clear then return false, limit end
  else
    if not hasRoad(lane, d, lane.edgesMeta[p], length) then return end
    if avoid and lane.loop then
      -- CSP freeSpace treats the timing line as an obstacle. Check both
      -- neighbours across it without asking another driver to give way.
      if not merge.gap(driver, lane, d) then return end
    else
      local gap, behind = lane:freeSpace(d)
      local closing = behind and math.max(0, behind.driver.speedKmh-driver.speedKmh)/3.6 or 0
      if gap <= length + 2*closing then return end
    end
  end
  driver.guide._curManeuver = Pass(driver.guide, lane, p, e, length)
  return true
end

local function changeLane(driver, cursor, left, length, openingOnly, avoid)
  local lanes = driver.grid.lanes
  for i = 1, #lanes do
    local lane = lanes[i]
    if lane ~= cursor.lane and (not openingOnly or lane.songOpen == cursor.lane.id)
        and lane.aabb:closerToThan(driver.pos, 10) and tryLane(driver, cursor, lane, left, length, false, nil, avoid) then return true end
  end
  return false
end

local function mergeAhead(driver, cursor, length, now)
  local guide, lane = driver.guide, cursor.lane
  local remaining = lane.totalDistance - cursor.distance
  -- Keep looking even if slowing down would shorten the approach window.
  if not lane.songMerge or not guide.songClosing and remaining > merge.approach(driver.speedKmh) then return false end
  local target = driver.grid.lanesMap[lane.songMerge]
  local moved, limit = tryLane(driver, cursor, target, nil, math.min(length, remaining - 8), true, now)
  guide.songClosing = not moved
  if moved then
    guide.songEndSpeed = nil
    driver.songReturn = false
    driver.nextSongPass = now + 8000
  else
    guide.songEndSpeed = math.min(merge.endSpeed(remaining), limit or math.huge)
  end
  return true
end

local awareness = Driver.updateAwareness
function Driver:updateAwareness(...)
  awareness(self, ...)
  local guide = self.guide
  local cursor = guide._curCursor
  if not cursor or guide._curManeuver or not self.car then return end
  local now = ac.getSim().time
  local length = merge.length(self.speedKmh)
  if mergeAhead(self, cursor, length, now) then return end
  local gap = incidents.escape(self, cursor)
  if gap then
    -- Leave three metres clear at the end of the crossing. From a stop a
    -- four-metre lane still needs at least eight metres to turn into it.
    length = math.min(length, gap - 4)
    if length >= math.max(8, self.speedKmh / 3.6 * 2)
        and hasRoad(cursor.lane, cursor.distance, cursor.edgeMeta, length)
        and changeLane(self, cursor, nil, length, false, gap) then
      self.songReturn = false
      self.nextSongPass = now + 8000
    end
    return
  end
  if self.speedKmh < 20 or now < (self.nextSongPass or 0) then return end
  self.nextSongPass = now + 1000
  if not hasRoad(cursor.lane, cursor.distance, cursor.edgeMeta, length) then return end
  local gap, ahead = cursor:distanceToNextCar()
  local preferred = math.min(preferredSpeed(self, cursor.edgeMeta), bends.limit(guide, self.speedy))
  if ahead and gap < length + 25 and preferred > ahead:getSpeedKmh() + 6 then
    if changeLane(self, cursor, true, length) then
      self.songReturn = ahead
      self.nextSongPass = now + 8000
    elseif changeLane(self, cursor, false, length, true) then
      self.songReturn = false
      self.nextSongPass = now + 8000
    end
  elseif self.songReturn and (not self.songReturn.active
      or (self.pos-self.songReturn:getPosRef()):dot(cursor.edgeMeta.dir) > length)
      and changeLane(self, cursor, false, length) then
    self.songReturn = false
    self.nextSongPass = now + 8000
  end
end

function script.simUpdate(dt) runtime.update(dt) end
function script.draw3D()
  runtime.draw3D()
  lamps.draw()
  incidents.draw()
end
