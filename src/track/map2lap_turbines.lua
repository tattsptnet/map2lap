-- Every bearing has its own track-aligned parent. One local rotation turns all shafts.
local bearings = ac.findNodes('M2L_ROTOR_?')
local shaft = vec3(0, 0, 1)
local angle = 0

function script.frameBegin(dt, gameDT)
  if gameDT <= 0 or sim.isPaused then return end
  -- 48 rpm keeps the swept blades individually legible through the intake.
  angle = (angle + gameDT * (48 / 60) * 2 * math.pi) % (2 * math.pi)
  bearings:setRotation(shaft, angle)
end
