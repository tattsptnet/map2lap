-- Feed recorded-style car snapshots to the actual CSP app. No simulation or game needed.
__dirname, token, scenario = arg[1], arg[2], arg[3]
local mode, test = arg[4], arg[5]
local target = ({full=100,zeroTo100=100,fortyTo80=80,brake80=90,zeroTo200=200,eightyTo160=160})[test]
io.load = function(path)
  local f = io.open(path)
  if not f then return end
  local text = f:read('*a')
  f:close()
  return text
end
io.save = function(path,text)
  local f = assert(io.open(path,'w'))
  f:write(text)
  f:close()
  return true
end
local clock, calls, exited, started = 0, 0, 0, 0
os.preciseClock = function() return clock end
local sim = {isOnlineRace=true, isInMainMenu=true, carsCount=1, isLive=true}
local car = {physicsAvailable=true, speedKmh=0, gear=0, brake=0, gas=0, poweredWheelsSpeed=0,
  acceleration={z=-.7},turboCount=0,turboBoost=0,gearCount=5, rpmLimiter=7100, rpm=1024, position={x=1,z=2}, look={x=0,z=1}, wheels={}, timestamp=0}
for i=0,3 do car.wheels[i]={tyreCoreTemperature=65+i,angularSpeed=i,load=870+i,camber=-2,toeIn=0.1,suspensionTravel=0.01} end
local values = {__MAP2LAP_BENCH=token, __MAP2LAP_BENCH_EXPIRES=os.time()+300, MODEL='stock',
  __MAP2LAP_BENCH_MODE=mode, __MAP2LAP_BENCH_TEST=test,
  TRACK='ks_drag', CONFIG_TRACK='drag2000', TYPE=1, CARS=1, UP=6300, CHANGE_UP_TIME=400}
local cfg = {get=function(_,section,key,default) return values[key] or default end}
local controls = {active=function() return scenario ~= 'inactive' end}
ui = {KeyIndex={Escape=27}}
ac = {INIConfig={raceConfig=function() return cfg end, carData=function() return cfg end},
  getSim=function() return sim end, getTrackID=function() return 'ks_drag' end,
  getTrackLayout=function() return 'drag2000' end, getCarID=function() return 'stock' end,
  getCar=function() return car end, onRelease=function(fn) release=fn end,
  isKeyPressed=function() return false end,
  tryToStart=function()
    started=started+1
    sim.isInMainMenu=false
    return true
  end,
  shutdownAssettoCorsa=function() exited=exited+1 end,
  overrideCarControls=function(index)
    assert(index==0)
    calls=calls+1
    if scenario~='unsupported' then return controls end
  end}
local app = __dirname..'/Map2LapBench.lua'
script={}
dofile(app)
assert(not script.update and calls==0 and exited==0)
sim.isOnlineRace=false
values.MODEL='other'
dofile(app)
assert(not script.update and calls==0 and exited==0)
values.MODEL='stock'
values.TYPE=3
dofile(app)
assert(not script.update and calls==0 and exited==0)
values.TYPE=1
values.__MAP2LAP_BENCH_EXPIRES=os.time()-1
dofile(app)
assert(not script.update and calls==0 and exited==0)
values.__MAP2LAP_BENCH_EXPIRES=os.time()+300
dofile(app)
local function frame(speed, rpm, wheelSpeed)
  clock=clock+.02
  car.timestamp=car.timestamp+20
  car.position.z=car.position.z+(car.speedKmh+speed)*.01/3.6
  car.speedKmh, car.poweredWheelsSpeed=speed, wheelSpeed or speed
  car.rpm=rpm or 1100
  if mode=='auto' then car.brake=controls.brake or 0 end
  car.gas=controls.gas or 0
  if controls.requestedGearIndex and controls.requestedGearIndex>0 then
    car.gear=controls.requestedGearIndex
  elseif controls.gearUp then
    car.gear=car.gear+1
  end
  script.update(.02)
end
for i=1,250 do
  frame(0)
  if exited>0 or ((controls.gas or 0)>0 and (controls.brake or 0)==0) then break end
end
if scenario=='cancel' then
  assert(calls==0 and started==0)
else
  assert(started==1)
end
if mode=='manual' then
  assert(calls==0 and exited==0)
  for i=1,target do frame(i,3000) end
  if test=='full' or test=='brake80' then
    assert(exited==0)
    car.brake=1
    for i=1,target do frame(target-i) end
  end
  assert(calls==0 and exited==1)
elseif exited==0 then
  assert(car.gear==1 and controls.gas>0 and controls.brake==0 and controls.steer==0)
  for i=1,60 do frame(i*.5,3000) end
  if scenario=='pause' then
    sim.isPaused=true
    frame(30)
  elseif scenario=='unstable' then
    car.position.x=3
    frame(30)
  elseif scenario=='heading' or scenario=='justOver' then
    local angle=math.rad(scenario=='heading' and 4 or 3.001)
    car.look={x=math.sin(angle),z=math.cos(angle)}
    frame(30)
  elseif scenario=='collision' then
    car.collisionDepth=.1
    frame(30)
  elseif scenario=='spin' then
    car.localAngularVelocity={y=math.rad(18)}
    frame(30)
  elseif scenario=='stale' then
    clock=clock+4
    script.update(0)
    assert(exited==1)
  elseif scenario=='yaw' then
    car.localAngularVelocity={y=math.rad(8)}
    for i=1,8 do frame(30) end
    assert(exited==1)
  elseif scenario=='slip' then
    assert(controls.gas==1)
    frame(30,4500,55)
    assert(controls.gas<1)
    io.save(__dirname..'/'..token..'.cancel',token)
    for i=1,10 do frame(30) end
    assert(exited==1)
  else
    assert(controls.gas==1)
    -- For 400 ms the Abarth already reports selected gear 2 while ACT records
    -- neutral. RPM can still be above the shift point during this interval.
    frame(30.5,6500)
    assert(controls.gearUp)
    car.engagedGear=0
    for i=2,20 do
      frame(30+i*.5,6500)
      assert(car.gear==2 and controls.gas==0 and not controls.gearUp,
        'throttle or another upshift during neutral')
    end
    car.engagedGear=2
    for i=21,60 do frame(30+i*.5,3200) end
    assert(car.gear==2 and controls.gas>0)
    if scenario=='reserve' or scenario=='tooSlow' then
      -- 60 to 200 at 3.6–3.7 km/h/s approaches the acceleration distance cap.
      local frames=scenario=='reserve' and 2010 or 2110
      for i=1,frames do
        frame(60+140*i/frames,4900)
        if exited>0 then break end
      end
    else
      for i=1,(target-60)*2 do frame(60+i*.5,4900) end
    end
    assert(controls.gas==0)
    if scenario=='lateGap' then
      car.timestamp=car.timestamp+400
      frame(target)
      assert(exited==1)
    elseif scenario=='tooSlow' then
      assert(exited==1 and car.speedKmh<target)
    else
      for i=1,20 do frame(target-i*.25) end
      assert(controls.brake==1)
      for i=1,target-5 do frame(target-5-i) end
      if scenario=='stoppedGap' then car.timestamp=car.timestamp+400 end
    end
  end
end
for i=1,120 do
  if exited>0 then break end
  frame(0)
end
assert(exited==1)
if calls>0 and scenario~='unsupported' then
  assert(controls.gas==0 and controls.brake==0 and controls.steer==math.huge and controls.clutch==1)
end
release()
script={}
dofile(app)
assert(not script.update)
