-- Run the generated car script without a graphics update, filesystem or AC.
local ffi = require('ffi')
function vec3(x,y,z) return {x=x or 0,y=y or 0,z=z or 0} end
local force, torque
local token = string.rep('a',32)
local values = {__MAP2LAP_HEADLESS=1, __MAP2LAP_BENCH=token, __MAP2LAP_BENCH_MODE='auto',
  __MAP2LAP_BENCH_TEST='zeroTo100', INERTIA=vec3(1.6,1.3,4), TOTALMASS=1200, UP=6500, CHANGE_UP_TIME=200}
local cfg = {get=function(_,section,key,fallback) return values[key] or fallback end}
local mapping
local state = {speedKmh=0, gear=2, brake=0, absMode=1, tractionControlMode=1, tractionControlInAction=true, rpm=1100, position={x=1,z=2}, look={x=0,z=1}, wheels={}}
local gearbox={isAvailable=true,gearRatio=2,finalRatio=4,drivetrainVelocity=100*math.pi/30,clutchState=1}
car = {rpm=1100,acceleration=vec3(0,0,.5),turboCount=1,turboBoost=1.25,mass=1200, gear=1, gearCount=5, gas=0, brake=1, rpmLimiter=7100, poweredWheelsSpeed=0,
  collisionDepth=0, wheels={}, compoundIndex=arg[2]=='wrong' and 1 or 0}
for i=0,3 do
  state.wheels[i]={coreTemperature=70+i,angularSpeed=i,slipRatio=(i-1)*.1,load=870+i,suspensionTravel=.01}
  car.wheels[i]={camber=-2,toeIn=.1}
end
ac = {getCarPhysics=function() return gearbox end, accessCarPhysics=function() return state end, memoryBarrier=function() end,
  addForce=function(point,localPoint,f,localForce)
    assert(localPoint and not localForce and point.x==0 and point.y==0 and point.z==0)
    force=vec3(f.x,f.y,f.z)
  end,
  addTorque=function(t,localTorque)
    assert(not localTorque)
    torque=vec3(t.x,t.y,t.z)
  end,
  INIConfig={raceConfig=function() return cfg end,carData=function() return cfg end},
  writeMemoryMappedFile=function(name,layout)
    assert(name=='AcTools.CSP.Limited.Map2Lap.Bench.'..token)
    mapping=ffi.new('struct {'..layout..'}')
    assert(ffi.sizeof(mapping)==276+512*43*4)
    return mapping
  end}
script={}
dofile(arg[1])
script.update(.003)
assert(mapping.written==0 and state.gas==nil and previousCalls==1)
assert(not force and not torque)
mapping.active=1
if arg[2]=='guide' then state.look=vec3(.6,0,.8) end
if arg[2]=='reverse' then
  car.gear, state.gear=-1, 0
  for i=1,10 do script.update(.003) end
  assert(mapping.done==0 and state.gas==0 and state.brake==1)
  car.gear, state.gear=1, 2
  for i=1,420 do script.update(.003) end
  assert(state.gas>0 and state.brake==0)
  return
end
for i=1,420 do script.update(.003) end
if arg[2]=='wrong' then
  assert(mapping.done==1 and ffi.string(mapping.status):find('compound'))
  return
end
assert(previousCalls==421 and state.gas>0 and state.brake==0)
assert(mapping.written==420 and mapping.frames[419][5]==1 and mapping.frames[419][10]==870)
assert(math.abs(mapping.frames[419][29]+.1)<.00001 and math.abs(mapping.frames[419][32]-.2)<.00001)
assert(mapping.frames[419][33]==1 and mapping.frames[419][34]==0)
local row=mapping.frames[419]
assert(row[35]==0 and row[36]==.5 and row[37]==1.25 and row[38]==300)
assert(row[39]==70 and row[42]==73)
assert(math.abs(mapping.frames[419][0]-1.26)<.00001)
if arg[2]=='guide' then
  gearbox.clutchState=0
  -- Travel along the starting direction only, with a vertical bump.
  state.position=vec3(1.06,.02,2.08)
  state.speedKmh=100
  script.update(.003)
  assert(mapping.frames[420][38]==-1)
  assert(force and torque and math.abs(force.x)+math.abs(force.z)+math.abs(torque.y)<1e-6)
  -- A sideways disturbance and a yaw to the right while braking. The guide
  -- can react only across the lane and about the vertical axis.
  state.position=vec3(1.1208,0,2.1594)
  state.look=vec3(.6008,0,.7994)
  state.speedKmh=90
  script.update(.003)
  assert(force.x<0 and force.z>0 and force.y==0 and math.abs(.6*force.x+.8*force.z)<1e-6)
  assert(torque.y<0 and torque.x==0 and torque.z==0)
  assert(state.steer==0 and state.gas==0 and state.brake==1)
  return
end
if arg[2]=='overflow' then
  for i=1,100 do script.update(.003) end
  assert(mapping.done==1 and mapping.written==512 and ffi.string(mapping.status):find('buffer'))
  return
end
car.brake=0
for i=1,100 do
  mapping.read=mapping.written
  state.speedKmh=i
  script.update(.003)
end
assert(mapping.written==520 and mapping.frames[7][1]==100)
state.speedKmh=0
for i=1,80 do script.update(.003) end
assert(mapping.done==1 and ffi.string(mapping.status):find('finishing'))
