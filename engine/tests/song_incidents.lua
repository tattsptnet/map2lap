-- Straight song road, with an empty lane cursor even when a wreck is ahead:
-- CSP detaches a crashed driver's cursor on the first update after impact.
local vector = {}
vector.__index = vector
function vec3(x,y,z) return setmetatable({x=x or 0,y=y or 0,z=z or 0},vector) end
function vector:__unm() return vec3(-self.x,-self.y,-self.z) end
function vector:__sub(b) return vec3(self.x-b.x,self.y-b.y,self.z-b.z) end
function vector:dot(b) return self.x*b.x+self.y*b.y+self.z*b.z end
function vector:lengthSquared() return self:dot(self) end
function vector:closerToThan(b,d) return (self-b):lengthSquared()<d*d end
function vector:setLerp(a,b,t) self.x=a.x+(b.x-a.x)*t; self.y=a.y+(b.y-a.y)*t; return self end
rgb=vec3
local forward,side=vec3(0,0,-1),vec3(1,0,0)
local player={position=vec3(1000,0,0),aabbSize=vec3(2,1,4)}
ac.getCar=function() return player end

local function road(x,id)
  local meta={dir=forward,side=side,speedLimit=120,allowLaneChanges=true,distanceToNextLink=1e9}
  local l={id=id,totalDistance=1000,size=2,edgesMeta={meta,meta},orderedCars={length=0},
           aabb={closerToThan=function() return true end},space=200}
  function l:getDirection() return forward end
  function l:worldToPointEdgePos(p) return 1, -p.z/1000 end
  function l:interpolate(p,e) return vec3(x,0,-1000*e) end
  function l:pointEdgePosToDistance(p,e) return e*1000 end
  function l:freeSpace() return self.space end
  function l:startCursorOnEdge(d,p,e) return {lane=self,edgeMeta=meta,distance=e*1000} end
  return l
end
local center,left,right=road(0,1),road(-4,2),road(4,3)
local cursor=center:startCursorOnEdge(nil,1,0.2)
function cursor:distanceToNextCar() return 1000 end
local guide={_curCursor=cursor,getMeta=function() return cursor.edgeMeta end}
function guide:stealCurrentLaneCursor() self._curCursor=nil; return cursor end
local d={guide=guide,car={_halfWidth=0.9},grid={lanes={center,left,right},lanesMap={[2]=left}},
         pos=vec3(0,0,-200),speedKmh=100,speedy=1,maxSpeed=120,stock=120,pauseFor=0,
         dimensions={front=0.5,rear=4},nextSongPass=5000}
guide.driver=d
local function target()
  driver.updateAwareness(d)
  driver.updateTargetSpeed(d)
  return d._targetSpeed
end
local function crash(x,z,y,across,model)
  local w=setmetatable({active=true,definition={main=model or "custom.kn5"},_crashed=true,_speedKmh=100,_halfWidth=0.9,_halfLength=2.3,
    _physicsFrozenTracker={},_frame=4,_transform={position=vec3(x,y or 0,-z),
    look=across and side or forward,side=across and forward or side}}, {__index=car})
  w:update(0.01)
  return w
end

local cases={}
function cases.ground()
  function vector:set(a,b,c)
    if type(a)=='number' then self.x,self.y,self.z=a,b,c else self.x,self.y,self.z=a.x,a.y,a.z end
    return self
  end
  function vector:distanceSquared(p) return (self-p):lengthSquared() end
  function vector:normalize()
    local l=math.sqrt(self:lengthSquared())
    return self:set(self.x/l,self.y/l,self.z/l)
  end
  function vector:setCrossNormalized(a,b)
    return self:set(a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x):normalize()
  end
  function vector:setLerp(a,b,t)
    return self:set(a.x+(b.x-a.x)*t,a.y+(b.y-a.y)*t,a.z+(b.z-a.z)*t)
  end
  local rays=0
  function physics.raycastTrack(from,down,length,hit,n)
    rays=rays+1
    local s=-from.z
    if s>50 then return -1 end
    local height=.16*s+.02*math.max(s-1.25,0)
    hit:set(from.x,height,from.z)
    n:set(0,1,s<1.25 and .16 or .18):normalize()
    return from.y-height
  end
  local tr={position=vec3(),look=vec3(0,0,-1),side=vec3(),up=vec3()}
  local c=setmetatable({active=true,_transform=tr},{__index=car})
  local h,tilt
  for i=0,100 do
    tr.position:set(0,.18*i/10,-i/10)
    c:update(.01)
    if h then
      assert(math.abs(tr.position.y-h-.017)<.004,'height snaps at a probe')
      assert(math.abs(tr.up.z-tilt)<.004,'pitch snaps at a triangle edge')
    end
    h,tilt=tr.position.y,tr.up.z
  end
  assert(math.abs(h-1.775)<.001 and math.abs(tr.look.y/tr.look.z+.18)<.001,'follow the climb')
  assert(rays<=6,'one new sample per wheelbase')
  tr.position:set(0,8,-60)
  c:update(.01)
  assert(tr.position.y==8,'do not extrapolate a stale hit across a gap')
end
function cases.tailgating()
  local tr={position=d.pos,look=forward,side=side}
  local leader=setmetatable({driver=d,_halfWidth=0.8,_halfLength=2.25,_transform=tr},{__index=car})
  function cursor:calculateCurrentPosInto() return d.pos end
  player.look,player.side,player.velocity=forward,side,vec3(0,0,-50)
  local other={car=player,_halfWidth=1,_halfLength=2}
  for _,gap in ipairs({0.01,1,6}) do
    player.position=vec3(0,0,-200+4.25+gap)
    assert(leader:freeDistanceTo(other)==math.huge,'follower imposes a speed limit on the leader')
  end
  assert(leader:freeDistanceTo(other,side)==10,'keep explicit maneuver checks')
  guide._curCursor,guide._curManeuver=nil,{origin=cursor,target={}}
  assert(leader:freeDistanceTo(other)==math.huge,'follower brakes the leader during a pass')
  guide._curCursor,guide._curManeuver=cursor,nil
  player.position=vec3(0,0,-196)
  assert(leader:freeDistanceTo(other)==10,'overlapping bumpers')
  player.position=vec3(0,0,-195.7)
  player.look,player.side=vec3(0.28,0,-0.96),vec3(0.96,0,0.28)
  assert(leader:freeDistanceTo(other)==10,'angled front corner overlaps')
  player.position=vec3(0,0,-209)
  assert(leader:freeDistanceTo(other)==10,'player ahead still blocks')
end
function cases.headlights()
  local sim={timeHours=22,cameraPosition=vec3()}
  ac.getSim=function() return sim end
  local tr={position=vec3(0,0,-300),look=-forward,side=side}
  function tr:transformPoint(p) return p end
  local c=setmetatable({active=true,_physics={},_transform=tr,_distanceSquared=300^2,
    headlightsActive=false,definition={main='data/bmw_1m.kn5'}},{__index=car})
  local bulbs={}
  rgbm=function(r,g,b,m) return {r=r,g=g,b=b,m=m} end
  render={DepthMode={Normal=1},setDepthMode=function() end}
  function render.circle(p,dir,radius,color)
    if color.b==0 then return end -- Rear lights on the receding car.
    assert(dir==tr.look and p.z>1.8 and color.b>0 and radius>0,'forward white headlights')
    bulbs[p.x>0 and 'left' or 'right']=true
  end
  local function lit()
    bulbs={}
    c:update(0.01)
    script.draw3D()
    return bulbs.left and bulbs.right
  end
  c:repaintFor()
  assert(lit(),'distant headlights missing before CSP updates the driver')
  tr.position.z=-401
  assert(not lit(),'headlights beyond the distant spawn boundary')
  tr.position.z=-300
  c:release()
  c.definition.main='data/alfaromeo_giulietta.kn5'
  c:repaintFor()
  tr.look=forward
  assert(not lit(),'white lights visible from behind')
  tr.look=-forward
  sim.timeHours=12
  assert(not lit(),'daytime headlights')
  sim.timeHours=22
  assert(lit(),'Giulietta headlights missing')
  tr.position.z=-75
  c._distanceSquared=75^2
  assert(lit(),'dark frame while waiting for full model')
  c._fullLOD={_lights={headlights={value=0},rear={value=0},brakes={value=0},rearCombined={value=0}}}
  assert(lit(),'dark frame while lamp materials warm up')
  c._fullLOD._lights.headlights.value=1
  assert(not lit(),'double headlights on full model')
  c:releaseFullLOD()
  assert(lit(),'headlights missing after returning to distant model')
  c:release()
  assert(not lit(),'recycled headlights')
end
local function trafficCar(model,paint)
  local tr={position=d.pos,look=forward,side=side}
  function tr:transformPoint(p) return p end
  local c=setmetatable({_transform=tr,_physics={},_frame=1,stationaryFor=0,
    definition={main='data/'..model..'.kn5'},_carPaintMeshes=paint},{__index=car})
  c:repaintFor(d)
  d.car=c
  function d:step(dt)
    if self.skip then self._farSkipDt=(self._farSkipDt or 0)+dt; return end
    self.speedKmh=self.speedKmh-3.6*self.decel*(dt+(self._farSkipDt or 0))
    self._farSkipDt=0
  end
  local function drive(decel,hz)
    d.decel=decel
    driver.update(d,1/hz)
    c:update(1/hz)
  end
  return c,drive
end
function cases.paint()
  local sim={timeHours=21}
  ac.getSim=function() return sim end
  local paint={writes=0}
  function paint:setMaterialProperty(k,v)
    assert(k=='ksEmissive','preserve factory paint and damage')
    self.tint,self.writes=v,self.writes+1
  end
  local c,drive=trafficCar('bmw_1m',paint)
  local tint=paint.tint
  assert(tint and tint.x>0 and tint.y>0 and tint.z>0 and tint.z<0.1,'subtle lift from first spawn')
  -- CSP assigns the same paint material to the close model.
  c._fullLOD={_carPaint=paint,_lights={rear={value=0},brakes={value=0},rearCombined={value=0}}}
  drive(0,60)
  assert(paint.writes==1,'same paint across detail levels without per-frame material writes')
  sim.timeHours=12
  drive(0,60)
  assert(paint.writes==1,'paint independent of clock')
  c:release()
  paint.tint=nil
  c:repaintFor(d)
  assert((paint.tint-tint):lengthSquared()==0,'same lift when recycled')
end
function cases.brake_lights()
  local function lamp(red)
    local mesh={red=0}
    function mesh:ensureUniqueMaterials() self.unique=true end
    function mesh:setMaterialProperty(k,v)
      assert(self.unique and k=='ksEmissive' and v.y==0 and v.z==0)
      self.red=v.x
    end
    return {meshes=mesh,colorInactive=rgb(),colorActive=rgb(red,0,0),value=0}
  end
  local c,drive=trafficCar('alfaromeo_giulietta')
  local l={headlights=lamp(50),rear=lamp(5),rearCombined=lamp(50),brakes=lamp(50)}
  c._fullLOD={_lights=l}
  for _,hz in ipairs({30,60,144}) do
    drive(1,hz)
    assert(l.brakes.meshes.red==50 and l.rearCombined.meshes.red==50,'first braking frame at '..hz)
    drive(0,hz)
    assert(l.brakes.meshes.red==0 and l.rearCombined.meshes.red==0,'daytime release')
  end
  c.headlightsActive=true
  drive(0.1,60)
  local tail=l.rear.meshes.red
  assert(tail>0 and tail<5 and l.rearCombined.meshes.red==tail and l.brakes.meshes.red==0,'dim running lamps')
  drive(4,60)
  assert(l.brakes.meshes.red==50 and l.rearCombined.meshes.red==50 and l.rear.meshes.red==tail,'night braking')
  drive(-1,60)
  assert(l.brakes.meshes.red==0 and l.rearCombined.meshes.red==tail,'no lingering brake glow')
  d.speedKmh,d._targetSpeed,c.stationaryFor=0,0,1
  drive(0,60)
  assert(l.brakes.meshes.red==50,'stopped in queue')
  c:release()
  c:repaintFor(d)
  c._fullLOD={_lights=l}
  c.stationaryFor,c.headlightsActive=0,false
  c:update(0.01)
  assert(l.brakes.meshes.red==0 and l.rearCombined.meshes.red==0,'recycled lamps')
end
function cases.distant_brakes()
  local c,drive=trafficCar('bmw_1m')
  local sim={timeHours=12,cameraPosition=vec3()}
  ac.getSim=function() return sim end
  rgbm=rgb
  local bulbs
  render={DepthMode={Normal=1},setDepthMode=function() end}
  function render.circle(p,dir,radius,color)
    assert(p.z<0 and dir.z>0 and radius>0 and color.x>0 and color.y==0 and color.z==0,'rear red')
    bulbs[p.x>0 and 'L' or 'R']=color.x
  end
  local function lit()
    bulbs={}
    script.draw3D()
    return bulbs.L and bulbs.R
  end
  drive(1,144)
  assert(lit(),'daytime braking at 200 m')
  d.skip=true
  drive(0,144)
  assert(lit(),'brake signal lost on a skipped driver update')
  d.skip=false
  drive(0,144)
  assert(not lit(),'coasting')
  sim.timeHours=22
  local tail=lit()
  drive(3,60)
  assert(tail and lit()>10*tail,'distant night braking must stand out')
  sim.timeHours=12
  drive(3,60)
  c._transform.look=-forward
  assert(not lit(),'red lights visible from front')
  c._transform.look=forward
  c._transform.position.z=-401
  assert(not lit(),'beyond spawn boundary')
  c._transform.position.z=-60
  c._fullLOD={}
  assert(not lit(),'double brake lights')
  c:releaseFullLOD()
  assert(lit(),'braking lost on model switch')
  c:release()
  assert(not lit(),'recycled brake lights')
end
function cases.speed()
  local w=crash(0,210)
  assert(w:getSpeedKmh()==0, 'wreck still reports 100 km/h')
  d._distanceTag,d._nextCar,d._distanceToNext=tags.Blocking,w,5.5
  d.speedKmh,d.stock=20,98
  assert(target()<=10,'accelerating at a wreck')
end
function cases.braking()
  d.grid.lanes={center}
  local w=crash(0,310)
  local far=target()
  assert(far>0 and far<100,'brake before reaching the local CSP blocker')
  w._transform.position=vec3(0,0,-245)
  w:update(0.1)
  assert(target()<far,'follow the displaced wreck')
  w._transform.position=vec3(0,0,-217.3)
  w:update(0.1)
  assert(target()==0,'stop instead of creeping through the last metre')
  d.stock=-1
  assert(target()==-1,'preserve emergency braking')
  w:release()
  d.stock=120
  assert(target()==120,'clear the road when CSP recycles a car')
end
function cases.seam()
  d.grid.lanes={center}
  cursor.distance=950
  crash(0,35)
  assert(target()==120,'open route wrapped')
  center.loop=true
  assert(target()<100,'missed crash across timing line')
end
function cases.decks()
  d.grid.lanes={center}
  crash(4,260)
  crash(0,270,6)
  assert(target()==120,'braking for another lane or bridge')
  crash(0,290)
  assert(target()<100,'ignored wreck on own deck')
end
function cases.escape()
  crash(0,310)
  crash(-4,305)
  target()
  assert(guide._curManeuver and guide._curManeuver.target.lane==right,'use clear right lane during pass cooldown')
  crash(4,240)
  assert(target()<50,'react to a second crash during the crossing')
end
function cases.blocked()
  crash(0,260)
  left.space=3
  player.position=vec3(4,0,-205)
  assert(target()<60 and not guide._curManeuver,'cut in front of player or into a queue')
  player.position=vec3(1000,0,0)
  d.speedKmh=0
  target()
  assert(guide._curManeuver and guide._curManeuver.target.lane==right,'retry when the gap opens')
end
function cases.merge()
  center.songMerge=2
  cursor.distance=968
  d.pos.z=-968
  crash(-4,990)
  assert(target()==0 and not guide._curManeuver,'merge into a wreck')
end
function cases.crosswise()
  crash(-2,280,0,true)
  right.space=1
  assert(target()<100 and not guide._curManeuver,'sideways wreck obstructs both lanes')
end
function cases.hazards()
  local w=crash(0,300)
  local function lamp()
    local mesh={ensureUniqueMaterials=function() end}
    function mesh:setMaterialProperty(k,v) self.lit=v.y>0 and v.x>v.y end
    return {meshes=mesh,colorInactive=rgb(),colorActive=rgb(50,0,0),value=1}
  end
  local lights={headlights=lamp(),rear=lamp(),rearCombined=lamp(),brakes=lamp()}
  w._fullLOD={_lights=lights}
  w:update(0.1)
  assert(lights.headlights.meshes.lit and lights.rear.meshes.lit and lights.rearCombined.meshes.lit,'no paired warning')
  w:update(0.4)
  assert(lights.rear.meshes.lit==false,'no dark phase')
  w:update(0.4)
  assert(lights.rear.meshes.lit,'no repeat')
  w:releaseFullLOD()
  assert(not lights.rear.meshes.lit,'pooled lights still flashing')
end
function cases.cleanup()
  local w=crash(0,215)
  local crashed={car=w,pauseFor=0,carFactory={release=function(_,c) c:release() end}}
  local function wait(seconds)
    for i=1,seconds*32 do w:update(1/32); driver.update(crashed,1/32) end
  end
  wait(9)
  w._physicsFrozenTracker=nil
  w._physics={settled=function() return false end}
  wait(15)
  assert(crashed.car==w,'removed moving car')
  w._physics.settled=function() return true end
  wait(10 - 1/32)
  assert(crashed.car==w,'did not reset after another impact')
  wait(1/32)
  assert(not crashed.car and not w.active and target()==120,'road still blocked after ten seconds at rest')
end
function cases.alongside()
  local w=crash(4,208)
  local leftWreck=crash(-4,208)
  local follower=setmetatable({driver=d,_halfWidth=0.9},{__index=car})
  assert(target()==120 and not guide._curManeuver,'free middle lane must keep moving')
  assert(follower:freeDistanceTo(leftWreck)==math.huge,'wreck on left blocked the middle lane')
  assert(follower:freeDistanceTo(w)==math.huge,'CSP slows an unobstructed bypass to 20 km/h')
  w._transform.position.x=0
  w:update(0.1)
  assert(follower:freeDistanceTo(w)==10,'retain CSP near-field checks on the blocked lane')
end
function cases.loop_exit()
  cursor.distance=995
  d.pos.z=-995
  center.loop,left.loop=true,true
  left.space=5 -- CSP freeSpace treats the timing line like a road end.
  d.grid.lanes={center,left}
  crash(0,85)
  target()
  assert(guide._curManeuver,'empty loop blocked at the timing line')
end
function cases.clear_lenses()
  local w=crash(0,300,0,false,'data/bmw_1m.kn5')
  local marks={}
  function w._transform:transformPoint(p) return p end
  rgbm=function(r,g,b) return {r=r,g=g,b=b} end
  render={DepthMode={Normal=1},setDepthMode=function() end}
  function render.circle(p,dir,radius,color)
    assert(radius<=0.03,'warning must fit within the lamp housing')
    assert(color.r>color.g and color.g>color.b,'amber')
    marks[(p.x>0 and 'L' or 'R')..(p.z>0 and 'F' or 'B')]=true
  end
  local incidents=require('incidents')
  incidents.draw()
  assert(marks.LF and marks.RF and marks.LB and marks.RB,'all four lamp positions')
  marks={}
  w:update(0.5)
  incidents.draw()
  assert(not next(marks),'dark phase')
  w:update(0.4)
  w:release()
  incidents.draw()
  assert(not next(marks),'recycled car')
end
