-- Only the single offline Practice armed by the Garage may start, drive or exit AC.
local race = ac.INIConfig.raceConfig()
local token = race:get('RACE', '__MAP2LAP_BENCH', '')
local mode = race:get('RACE', '__MAP2LAP_BENCH_MODE', '')
local test = race:get('RACE', '__MAP2LAP_BENCH_TEST', '')
-- 90 km/h leaves room to apply the brakes before the downward 80 crossing.
local target = ({full=100, zeroTo100=100, fortyTo80=80, brake80=90, zeroTo200=200, eightyTo160=160})[test]
local headless = race:get('RACE', '__MAP2LAP_HEADLESS', 0) == 1
if headless ~= (driver ~= nil) then return end
local function ownSession(sim)
  return not sim.isOnlineRace and not sim.isReplayActive and not sim.isReplayOnlyMode
    and sim.carsCount == 1 and ac.getTrackID() == 'ks_drag' and ac.getTrackLayout() == 'drag2000'
    and ac.getCarID(0) == race:get('RACE', 'MODEL', '')
end
if #token ~= 32 or token:find('[^0-9a-f]') or not target then return end
local prefix
if headless then
  -- The native side verifies track, model, session, expiry and the armed file.
  if mode ~= 'auto' then return end
  driver.connect(token)
else
  local armed = __dirname .. '/armed'
  if io.load(armed) ~= token or (mode ~= 'manual' and mode ~= 'auto')
      or race:get('RACE', '__MAP2LAP_BENCH_EXPIRES', 0) < os.time()
      or race:get('SESSION_0', 'TYPE', 0) ~= 1 or race:get('RACE', 'CARS', 0) ~= 1
      or not ownSession(ac.getSim()) then return end
  if not io.save(armed, '') then return end
  prefix = __dirname .. '/' .. token
end

local pending, elapsed, last = {}, 0, nil
local phase, controls, ended
local born = headless and 0 or os.preciseClock()
local nextStart, nextCheck = born, born
local liveSince, stableSince, launchTime, liftTime, stopTime, lastFrame
local origin, shiftAt, shiftFrom, shiftRPM, shiftSeconds
local throttle, lastShift, yawTime = 0, 0, 0

local function report(name, message)
  phase = name
  if headless then return driver.report(name, message) end
  io.save(prefix .. '.state', name .. '\n' .. (message or ''), true)
end

-- Close each batch so the page can read it on Windows while AC is running.
local function flush()
  if #pending == 0 then return end
  local stream = assert(io.open(prefix .. '.drive', 'a'))
  stream:write(table.concat(pending))
  stream:close()
  pending, elapsed = {}, 0
end

local function release()
  if controls then
    -- CSP takes max for gas and brakes, min for clutch. Huge releases steering.
    controls.gas, controls.brake, controls.clutch, controls.steer = 0, 0, 1, math.huge
    controls.requestedGearIndex, controls.gearUp = 0, false
    controls = nil
  end
end
if not headless then ac.onRelease(function()
  release()
  flush()
end) end

local function finish(name, message)
  if ended then return end
  ended = true
  release()
  if not pcall(flush) then name, message = 'failed', 'Could not save AC telemetry.' end
  report(name, message)
  if not headless and ownSession(ac.getSim()) and ac.shutdownAssettoCorsa then ac.shutdownAssettoCorsa() end
end

local function engaged(car)
  -- gear already names the selected ratio during a sequential shift. Only
  -- engagedGear reports neutral while the gearbox is actually changing ratios.
  return car.engagedGear or car.gear
end

local function instruments(car)
  -- Keep engine RPM and gearbox data on the same CSP snapshot. Mixing the
  -- latest physics tick with the older shaft speed produces false slip.
  local p = ac.getCarPhysics and ac.getCarPhysics(0)
  local slip = -1
  if p and p.isAvailable and p.clutchState > 0 and engaged(car) > 0 and p.gearRatio > 0 then
    local shaftRPM = p.drivetrainVelocity * p.finalRatio * p.gearRatio * 30 / math.pi
    slip = math.abs(car.rpm - shaftRPM)
  end
  local boost = car.turboCount > 0 and math.max(0, car.turboBoost) or -1
  return car.gas, car.acceleration.z, boost, slip
end

local function row(car, timestamp)
  local values = {timestamp / 1000, car.speedKmh, car.rpm, engaged(car), car.poweredWheelsSpeed,
    car.brake, car.position.x, car.position.z, (car.justJumped or (car.collisionDepth or 0) > 0) and 1 or 0}
  for i = 0, 3 do
    local wheel = car.wheels[i]
    table.insert(values, wheel.angularSpeed)
    table.insert(values, wheel.load)
    table.insert(values, wheel.camber)
    table.insert(values, wheel.toeIn)
    table.insert(values, wheel.suspensionTravel)
  end
  for i=0,3 do values[30+i] = car.wheels[i].slipRatio or 0 end
  values[34] = car.tractionControlInAction and 1 or (car.tractionControlMode or 0)>0 and 0 or -1
  values[35] = car.absInAction and 1 or (car.absMode or 0)>0 and 0 or -1
  values[36], values[37], values[38], values[39] = instruments(car)
  for i=0,3 do values[40+i] = car.wheels[i].tyreCoreTemperature end
  return table.concat(values, ' ') .. '\n'
end

local function startControls(car, time, input)
  controls = input or ac.overrideCarControls and ac.overrideCarControls(0)
  if not controls then return finish('failed', 'CSP did not provide car controls. Check the installed CSP version.') end
  controls.steer, controls.gas, controls.brake, controls.clutch = 0, 0, 1, 0
  local box = ac.INIConfig.carData(0, 'drivetrain.ini')
  shiftRPM = box:get('AUTO_SHIFTER', 'UP', 0)
  if car.rpmLimiter > 0 and (shiftRPM <= 0 or shiftRPM >= car.rpmLimiter) then
    -- Leave headroom for the next graphics frame on cars without a usable shift point.
    shiftRPM = car.rpmLimiter * .95
  end
  shiftSeconds = box:get('GEARBOX', 'CHANGE_UP_TIME', 0) / 1000
  liveSince = time
  report('settling')
end

local function launch(car, time)
  origin = {x=car.position.x, z=car.position.z, dx=car.look.x, dz=car.look.z}
  if headless then
    local length = math.sqrt(origin.dx^2+origin.dz^2)
    origin.dx, origin.dz = origin.dx/length, origin.dz/length
  end
  launchTime = time
  report('accelerating')
end

local function settle(car, time)
  -- Hold the clutch open and the car on the brake while the suspension settles.
  if time-liveSince > 4 then return finish('failed', 'Could not hold the car still in first gear.') end
  if not controls:active() then
    if time-liveSince > 1 then finish('failed', 'Assetto Corsa is not reading the test bench controls.') end
    return
  end
  -- Automatic clutch input can briefly select reverse while AC spawns the car.
  -- Keep the brake applied and clutch open through neutral until first engages.
  if car.gear == 0 or (headless and car.gear == -1) then
    controls.requestedGearIndex = 1
    -- A sequential gearbox can require an upshift edge rather than a shifter position.
    if time-liveSince > .5 and time-lastShift > .5 then
      controls.requestedGearIndex, controls.gearUp, lastShift = 0, true, time
    end
  elseif car.gear == 1 then
    controls.requestedGearIndex = 0
  else
    return finish('failed', 'The car did not select first gear. Leave the shifter in neutral.')
  end
  if car.speedKmh > .1 or engaged(car) ~= 1 then stableSince = nil; return end
  stableSince = stableSince or time
  if time-stableSince < 1.2 then return end
  if headless and car.compoundIndex ~= 0 then
    return finish('failed', 'AC selected a different tyre compound. Check the car setup.')
  end
  if car.gas > .05 then return finish('failed', 'Release the accelerator before starting a test.') end
  controls.brake, controls.gas = 0, .1
  throttle = .1
  launch(car, time)
end

local function unsafe(car, dt)
  local x, z = car.position.x-origin.x, car.position.z-origin.z
  -- Keep 500 m of drag2000 for stopping. At 200 km/h the lift takes up to
  -- 14 m and braking at 4 m/s² takes 386 m. Leave 100 m clear at the end.
  local distance2 = x*x+z*z
  if phase == 'accelerating' and distance2 > 1500*1500 then
    return 'The car did not reach '..target..' km/h in 1500 m.'
  end
  if distance2 > 1900*1900 then return 'The car ran out of braking distance.' end
  -- Reject a slide before leaving the lane. Ignore short yaw impulses from gear changes.
  local yaw = car.localAngularVelocity and math.abs(car.localAngularVelocity.y) or 0
  yawTime = yaw > math.rad(5) and yawTime+dt or 0
  local cross = car.look.x*origin.dz-car.look.z*origin.dx
  local dot = car.look.x*origin.dx+car.look.z*origin.dz
  -- Compare the horizontal heading only, so body pitch under braking does not affect it.
  local drift = math.abs(x*origin.dz-z*origin.dx)
  local stage = phase == 'braking' and 'braking' or 'accelerating'
  local function at()
    return string.format(' while %s at %.1f km/h', stage, car.speedKmh)
  end
  if car.justJumped then return 'AC repositioned the car'..at()..'.' end
  if (car.collisionDepth or 0) > 0 then return 'AC detected contact'..at()..'.' end
  if (car.wheelsOutside or 0) > 0 then return 'A wheel left the track'..at()..'.' end
  if drift > 1 then
    if drift < 1.005 then return 'Lateral drift exceeded 1 m'..at()..'.' end
    return string.format('Moved %.2f m off the start line%s (limit 1 m).', drift, at())
  end
  if dot <= 0 or math.abs(cross) > math.tan(math.rad(3))*dot then
    local degrees = math.deg(math.atan2(math.abs(cross),dot))
    -- Avoid displaying the same rounded number for the reading and the limit.
    if degrees < 3.05 then return 'Heading change exceeded 3°'..at()..'.' end
    return string.format('Heading changed by %.1f°%s (limit 3°).', degrees, at())
  end
  if yaw > math.rad(15) then
    if math.deg(yaw) < 15.05 then return 'Yaw rate exceeded 15°/s'..at()..'.' end
    return string.format('Yaw rate reached %.1f°/s%s (limit 15°/s).', math.deg(yaw), at())
  end
  if yawTime >= .1 then
    return 'Yaw rate exceeded 5°/s for 0.1 s'..at()..'.'
  end
end

local function manual(car, time, dt)
  -- This branch never requests a controls override, including at the finish.
  if not liveSince then
    liveSince = time
    report('settling')
  end
  if not launchTime then
    if car.speedKmh <= .1 then return end
    launch(car, time)
  end
  local problem = unsafe(car, dt)
  if problem then return finish('failed', problem) end
  if phase == 'accelerating' and car.speedKmh >= target then
    if test ~= 'full' and test ~= 'brake80' then return finish('finishing') end
    report('braking')
  end
  if phase == 'braking' then
    if car.speedKmh <= .1 then return finish('finishing') end
    if car.speedKmh <= 80 and car.brake <= 0 then
      return finish('failed', 'Apply the brake above 80 km/h and hold it until the car stops.')
    end
  end
end

local function accelerate(car, time, dt)
  local age = time-launchTime
  if car.speedKmh >= target then
    -- Let the driveline unload before the downward 80 km/h measurement.
    controls.gas, controls.clutch, controls.requestedGearIndex = 0, 0, 0
    liftTime = time
    report('braking')
    return
  end
  if age > 60 then return finish('failed', 'The car did not reach '..target..' km/h in one minute.') end
  if age > 3 and car.speedKmh < 1 then return finish('failed', 'The car could not launch. Check the clutch and shifter.') end
  if age > .5 and car.brake > .05 then return finish('failed', 'Release the brake before starting a test.') end
  if shiftAt then
    -- Do not let the driver reapply gas or request another shift while still in
    -- neutral. The Abarth, for example, needs 400 ms even when gear already says 2.
    controls.gas, controls.clutch = 0, 0
    if engaged(car) > shiftFrom and time-shiftAt >= shiftSeconds then
      controls.requestedGearIndex, controls.clutch = 0, 1
      shiftAt, lastShift = nil, time
    elseif time-shiftAt > shiftSeconds + 1 then
      return finish('failed', 'Gear '..(shiftFrom+1)..' did not engage. Try Manual mode.')
    elseif time-shiftAt > shiftSeconds + .25 and engaged(car) <= shiftFrom then
      controls.requestedGearIndex = shiftFrom + 1
    end
    return
  end
  if not car.autoShift and car.gear == engaged(car) and car.gear > 0 and car.gear < car.gearCount
      and shiftRPM > 0 and car.rpm >= shiftRPM and age > .5 and time-lastShift > .2 then
    controls.gas, controls.clutch, controls.gearUp = 0, 0, true
    shiftAt, shiftFrom = time, car.gear
    return
  end
  -- Same half-second pedal ramp for all cars. Lift when driven wheels outrun the
  -- chassis by over 15%, allowing 4 km/h of slip while pulling away from rest.
  local slip = car.poweredWheelsSpeed-car.speedKmh
  if slip > math.max(4, car.speedKmh*.15) then
    throttle = math.max(0, throttle-5*dt)
  else
    throttle = math.min(1, throttle+2*dt)
  end
  controls.gas, controls.clutch = throttle, math.min(1, age*2)
end

local function brake(car, time)
  local age = time-liftTime
  if age > 15 then return finish('failed', 'The car could not complete the braking test.') end
  if age > .25 and car.gas > .05 then return finish('failed', 'Throttle detected during braking.') end
  if age >= .25 or car.speedKmh <= target-5 then controls.brake = 1 end
  if car.speedKmh <= .1 then
    stopTime = stopTime or time
    if time-stopTime >= .2 then finish('finishing') end
  else
    stopTime = nil
  end
end

local function automatic(car, time, dt, input, physics)
  if physics then
    if not driver.record(car, instruments(car)) then return finish('failed', 'AC telemetry buffer is full.') end
    -- Read speed, RPM, position and engaged gear from this physics tick.
    car = setmetatable({speedKmh=physics.speedKmh, rpm=physics.rpm, position=physics.position,
      look=physics.look, localAngularVelocity=physics.localAngularVelocity, gear=physics.gear-1, engagedGear=physics.gear-1},
      {__index=car})
  end
  if not controls then return startControls(car, time, input) end
  controls.gearUp = false
  if phase == 'settling' then return settle(car, time) end
  if not controls:active() then return finish('failed', 'Lost control of the test car.') end
  local problem = unsafe(car, dt)
  if problem then return finish('failed', problem) end
  if physics then driver.guide(origin, dt) end
  if phase == 'accelerating' then accelerate(car, time, dt) else brake(car, time) end
end

local function interrupted(reason)
  -- The automatic driver also stops after a sprint. A later gap cannot change
  -- the measured crossing. Python separately validates every required result.
  if phase == 'braking' and (stopTime or (test ~= 'full' and test ~= 'brake80')) then
    return finish('finishing')
  end
  finish('failed', reason)
end

local function update()
  local sim = ac.getSim()
  if not ownSession(sim) then return finish('failed', 'Test session changed.') end
  local now = os.preciseClock()
  if now >= nextCheck then
    nextCheck = now+.1
    if io.load(prefix .. '.cancel') == token then return finish('cancelled', 'Test cancelled.') end
  end
  if ac.isKeyPressed(ui.KeyIndex.Escape) or (liveSince and (sim.isPaused or sim.isInMainMenu)) then
    return finish('cancelled', 'Test cancelled in Assetto Corsa.')
  end
  if not liveSince and now-born > 30 then return finish('failed', 'Assetto Corsa could not start Practice.') end
  -- A stuck physics clock must not hold the accelerator open. Use the independent wall clock.
  if liveSince and now-lastFrame > 2 then return interrupted('AC stopped providing physics frames.') end
  if sim.isInMainMenu then
    if now >= nextStart then
      nextStart = now+1
      ac.tryToStart(true)
    end
    return
  end
  if sim.isPaused or not sim.isLive then return end
  local car = ac.getCar(0)
  if not car or not car.physicsAvailable then
    if liveSince then interrupted('Lost car telemetry.') end
    return
  end
  if car.isAIControlled then return finish('failed', 'Disable the AC autopilot for this test.') end
  local stamp = car.timestamp
  local time = stamp / 1000
  local dt = last and (stamp-last)/1000 or 0
  if stamp == last then return end
  if launchTime and (dt <= 0 or dt > .25) then return interrupted('AC telemetry was interrupted.') end
  last, lastFrame = stamp, now
  pending[#pending+1] = row(car, stamp)
  elapsed = elapsed + dt
  if elapsed >= .2 then flush() end
  if mode == 'manual' then return manual(car, time, dt) end
  automatic(car, time, dt)
end

report('starting')
function script.update(dt)
  if ended then return end
  local ok, err
  if headless then ok, err = pcall(driver.tick, dt, automatic)
  else ok, err = pcall(update) end
  if not ok then
    if ac.log then ac.log('Map2Lap bench: '..tostring(err)) end
    finish('failed', headless and ('AC physics script failed. '..tostring(err)) or 'CSP could not run the test. Check the Lua app log.')
  end
end
