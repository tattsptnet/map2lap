-- Simulate CSP holders, camera jumps and a second car crossing a prop between frames.
script = {}
io.relative = function(path) return path end
io.load = function(path) return path end
JSON = {parse=function() return {
  {'flat',0,0,0, 0,1,0, 1,0,0},
  {'wall',0,0,0, 0,1,0, -1,0,0},
  {'fly',0,0,0, 0,1,0, 1,0,0, .3,.7},
  {'beside',2,0,0, 0,1,0, 1,0,0, .3,.7},
  {'below',0,-6,0, 0,1,0, 1,0,0, .3,.7},
  {'far',0,0,1000, 0,1,0, 1,0,0}
} end}
local function vec(x,y,z)
  return {x=x,y=y,z=z,set=function(v,a,b,c) v.x,v.y,v.z=a,b,c end}
end
local sim = {cameraPosition=vec(0,0,0),carsCount=2,dt=.01}
local car = {position=vec(0,.5,-5),velocity=vec(0,0,80),look=vec(0,0,1),side=vec(1,0,0),up=vec(0,1,0),
             aabbSize=vec(2,1.4,4),aabbCenter=vec(0,0,0),isActive=true}
local models,disposed = {},0
local function dispose() disposed=disposed+1 end
local root = {}
function root:createNode()
  local m = {side=vec(),up=vec(),look=vec(),position=vec()}
  local holder = {dispose=dispose}
  function holder:getTransformationRaw() return m end
  function holder:loadKN5(args)
    assert(args.filename=='map2lap_runoff.kn5')
    local role = assert(args.filter:match('^nocol_runoff_(%w+)_%?$'))
    models[role] = m
    return {dispose=dispose}
  end
  return holder
end
ac = {findNodes=function() return root end,getSim=function() return sim end,
      getCar=function(i) if i==1 then return car end end}
dofile(arg[1])
local function step(dt)
  sim.dt=dt
  script.update(dt)
end
step(.01)
assert(not models.far and models.fly.position.y==0 and models.wall.side.z==1)
car.position.z=3
step(.1)
car.position.z=60
step(.1)
assert(models.fly.position.y>0 and models.fly.position.z>0)
assert(models.flat.position.y==0 and models.wall.position.y==0)
assert(models.beside.position.y==0 and models.below.position.y==-6)
local y = models.fly.position.y
sim.dt=0
script.update(.1)
assert(models.fly.position.y==y)
sim.cameraPosition.z=550
step(.01)
assert(models.far and disposed==0)
sim.cameraPosition.z=1000
step(.01)
assert(disposed==10)
