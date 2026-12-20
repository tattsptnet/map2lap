-- Prepended only to the temporary car's physics script. The ACP plugin consumes
-- the single-use token before acknowledging this channel. No file IO on physics ticks.
local driver = {}
local previousUpdate = script.update
local state = ac.accessCarPhysics()
local channel
local clock = 0

function driver.connect(token)
  channel = ac.writeMemoryMappedFile('AcTools.CSP.Limited.Map2Lap.Bench.'..token, [[
    uint32_t written; uint32_t read; uint32_t active; uint32_t done; uint32_t change;
    uint8_t status[256]; float frames[512][43];
  ]])
end

function driver.report(name, message)
  local text = name..'\n'..(message or '')
  local n = math.min(#text, 255)
  for i=1,n do channel.status[i-1] = text:byte(i) end
  channel.status[n] = 0
  ac.memoryBarrier()
  channel.change = channel.change + 1
  if name == 'finishing' or name == 'failed' then
    ac.memoryBarrier()
    channel.done = 1
  end
end

function driver.record(car, gas, longitudinalG, boost, clutchSlip)
  local index = channel.written
  if index-channel.read >= 512 then return false end
  local row = channel.frames[index % 512]
  row[0], row[1], row[2], row[3] = clock, state.speedKmh, state.rpm, state.gear-1
  row[4], row[5] = car.poweredWheelsSpeed, car.brake
  row[6], row[7] = state.position.x, state.position.z
  row[8] = (car.justJumped or car.collisionDepth > 0) and 1 or 0
  for i=0,3 do
    local wheel, offset = state.wheels[i], 9+i*5
    row[offset], row[offset+1] = wheel.angularSpeed, wheel.load
    -- Alignment and driven-wheel speed are available on CSP's car snapshot only.
    row[offset+2], row[offset+3] = car.wheels[i].camber, car.wheels[i].toeIn
    row[offset+4] = wheel.suspensionTravel
    row[29+i] = wheel.slipRatio
    row[39+i] = wheel.coreTemperature
  end
  row[33] = state.tractionControlInAction and 1 or state.tractionControlMode>0 and 0 or -1
  row[34] = car.absInAction and 1 or state.absMode>0 and 0 or -1
  row[35], row[36], row[37], row[38] = gas, longitudinalG, boost, clutchSlip
  ac.memoryBarrier()
  channel.written = index+1
  return true
end

-- A compliant guide attached at the body centre, free along the horizontal
-- start line and vertically. Only a lateral force and world yaw moment act.
local centre, force, torque = vec3(), vec3(), vec3()
local mass, yawInertia
local lastOffset, lastHeading = 0, 0
function driver.guide(origin, dt)
  if dt <= 0 then return end
  if not mass then
    local config = ac.INIConfig.carData(0, 'car.ini')
    local box = config:get('BASIC', 'INERTIA', vec3())
    mass = config:get('BASIC', 'TOTALMASS', 0)
    -- AC stores the equivalent inertia box dimensions in metres.
    yawInertia = mass*(box.x*box.x+box.z*box.z)/12
    assert(mass>0 and yawInertia>0, 'Missing body mass or inertia')
  end
  local nx, nz = origin.dz, -origin.dx
  local offset = (state.position.x-origin.x)*nx + (state.position.z-origin.z)*nz
  local heading = state.look.x*nx + state.look.z*nz
  -- Critically damped constraints. At 100 rad/s a steady 1 g side load
  -- deflects the guide about 1 mm. Limit stiffness for slower physics steps.
  local omega = math.min(100, .25/dt)
  local lateral = -mass*omega*(omega*offset + 2*(offset-lastOffset)/dt)
  torque.y = -yawInertia*omega*(omega*heading + 2*(heading-lastHeading)/dt)
  lastOffset, lastHeading = offset, heading
  force.x, force.z = lateral*nx, lateral*nz
  ac.addForce(centre, true, force, false)
  ac.addTorque(torque, false)
end

local input = {active=function() return not state.areControlsLocked end}
function driver.tick(dt, run)
  if previousUpdate then previousUpdate(dt) end
  if channel.active ~= 1 or channel.done ~= 0 then return end
  clock = clock+dt
  run(car, clock, dt, input, state)
  state.gas, state.brake, state.clutch = input.gas or 0, input.brake or 1, input.clutch or 0
  state.steer, state.handbrake = 0, 0
  state.gearUp, state.gearDown = input.gearUp or false, false
  -- Unlike the app override, CarPhysics indexes reverse at 0 and neutral at 1.
  if (input.requestedGearIndex or 0)>0 then state.requestedGearIndex = input.requestedGearIndex+1 end
end
