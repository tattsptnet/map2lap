-- Simulate CSP holders and a camera that drives away from a farm and a fence.
script = {}
io.relative = function(path) return path end
io.load = function(path) return path end
JSON = {parse=function() return {
  {'fence',0,0,0, 1,.1,0, 0,0,1},
  {'farmhouse',0,0,0, 1,0,0, 0,0,1},
  {'hut',0,0,3000, 1,0,0, 0,0,1}
} end}
local function vec(x,y,z)
  return {x=x,y=y,z=z,set=function(v,a,b,c) v.x,v.y,v.z=a,b,c end}
end
local sim = {cameraPosition=vec(0,0,0)}
local shown = {}
local root = {}
function root:createNode()
  local m = {side=vec(),up=vec(),look=vec(),position=vec()}
  return {getTransformationRaw=function() return m end,dispose=function() end,
    loadKN5=function(_,args)
      assert(args.filename=='map2lap_alpine.kn5')
      local model = assert(args.filter:match('^nocol_alpine_(%w+)_%?$'))
      shown[model] = m
      return {dispose=function() shown[model]=nil end}
    end}
end
ac = {findNodes=function() return root end,getSim=function() return sim end}
dofile(arg[1])
script.update()
assert(shown.fence and shown.farmhouse and not shown.hut)
assert(shown.fence.side.y==.1 and shown.farmhouse.look.z==1)
sim.cameraPosition.z = 800
script.update()
assert(not shown.fence and shown.farmhouse)
sim.cameraPosition.z = 2900
script.update()
assert(not shown.farmhouse and shown.hut and shown.hut.position.z==3000)
