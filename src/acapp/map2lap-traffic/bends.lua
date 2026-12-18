local bends = {}

-- CSP speedy = 0, 0.5 and 1. Faster drivers use more lateral grip, brake
-- later and regain speed sooner. Rates are in m/s² and preview is in seconds.
local profiles = {
  {key='songEasy', grip=0.70, brake=4.5, accel=3.5, preview=0.55},
  {key='songSport', grip=1.088, brake=7.68, accel=5.76, preview=0.40},
  {key='songFast', grip=1.472, brake=11.776, accel=8.832, preview=0.30},
}

local probe, down, hit, normal = vec3(), vec3(0, -1, 0), vec3(), vec3()
local function crossSlope(p, dx, dz, chord, cross)
  -- The lane is already on the deck. Stay within a metre of it under bridges.
  probe.x, probe.y, probe.z = p.x, p.y+1, p.z
  if physics.raycastTrack(probe, down, 2, hit, normal) < 0 then return 0 end
  -- Even the 15° closed decks with a climb have an up component above 0.9.
  -- Ignore steep obstacles. Project across the lane to exclude the climb.
  if normal.y < 0.9 then return 0 end
  local right = (dx*normal.z - dz*normal.x)/(chord*normal.y)
  return cross > 0 and right or -right
end

-- Horizontal circumradius: a crest on a straight must not count as a turn.
local function corner(a, b, c)
  local x, z = b.x-a.x, b.z-a.z
  local u, v = c.x-b.x, c.z-b.z
  local cross = x*v - z*u
  if cross == 0 then return math.huge, 0 end
  local chord = math.sqrt((x+u)^2 + (z+v)^2)
  local radius = math.sqrt((x*x+z*z) * (u*u+v*v)) * chord / (2*math.abs(cross))
  return radius, crossSlope(b, x+u, z+v, chord, cross)
end

-- Propagate squared speeds (m²/s²) using v² = u² + 2as. A second sweep
-- carries constraints across the timing line, only on closed lanes.
local function sweep(lane, speeds, step, rate)
  local n = lane.size
  local count = lane.loop and 2*n or n-1
  local i = step == 1 and 1 or n
  for _ = 1, count do
    local j = (i-1+step) % n + 1
    local length = lane.edgesLength[step == 1 and i or j]
    speeds[j] = math.min(speeds[j], speeds[i] + 2*rate*length)
    i = j
  end
end

local function prepareProfile(lane, profile, radii, slopes, speeds, boost)
  -- Faster presets shorten braking and recovery distances more than they
  -- raise corner grip. Autobahn gives +110% longitudinal and +55% lateral.
  local n = lane.size
  local grip = profile.grip * (1 + 0.20*boost)
  local longitudinal = 1 + 0.40*boost
  for i = 1, n do
    local slope = slopes[i]
    -- With enough grip on a steep bank the model has no finite sliding limit.
    local denominator = 1 - grip*slope
    speeds[i] = denominator > 0 and 9.81 * radii[i] * (grip + slope) / denominator or math.huge
  end
  sweep(lane, speeds, -1, profile.brake * longitudinal)
  sweep(lane, speeds, 1, profile.accel * longitudinal)
  for i = 1, n do speeds[i] = math.sqrt(speeds[i]) end

  for i = 1, n do
    local edge = lane.edgesMeta[i]
    local speed = speeds[i]
    local ahead = profile.preview * math.min(speed, edge.speedLimit/3.6)
    local j = i
    while ahead > 0 and (lane.loop or j < n) do
      ahead = ahead - lane.edgesLength[j]
      j = j%n + 1
      if j == i then break end
      speed = math.min(speed, speeds[j])
    end
    edge[profile.key] = speed*3.6
  end
end

function bends.prepare(lane, speedMultiplier)
  local n, points = lane.size, lane.points
  if n < 3 then return end
  local radii, slopes, speeds = {}, {}, {}
  -- Sample the deck once for all drivers. Three CSP steps span about 9 m
  -- on either side, smoothing the interpolation between song plan points.
  local span = math.min(3, math.floor((n-1)/2))
  for i = 1, n do
    local k = lane.loop and span or math.min(span, i-1, n-i)
    radii[i], slopes[i] = corner(points[(i-1-k)%n+1], points[i], points[(i-1+k)%n+1])
  end
  for _, profile in ipairs(profiles) do
    prepareProfile(lane, profile, radii, slopes, speeds, speedMultiplier - 1)
  end
end

local function limit(cursor, speedy)
  local edge = cursor and cursor.edgeMeta
  if not edge or not edge.songEasy or edge.songEasy == math.huge then return math.huge end
  if speedy <= 0.5 then
    return edge.songEasy + (edge.songSport - edge.songEasy) * (2*speedy)
  end
  return edge.songSport + (edge.songFast - edge.songSport) * (2*speedy - 1)
end

function bends.limit(guide, speedy)
  speedy = speedy or 0
  local move = guide._curManeuver
  if move and move.origin and move.target then
    return math.min(limit(move.origin, speedy), limit(move.target, speedy))
  end
  return limit(guide._curCursor, speedy)
end

return bends
