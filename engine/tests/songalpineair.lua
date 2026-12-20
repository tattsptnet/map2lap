-- Simulate CSP holders: a straight 60 m cable with points every 6 m, a glider and a bird far away.
script = {}
io.relative = function(path) return path end
io.load = function(path) return path end
local up,down = {},{}
for i=0,10 do up[#up+1] = {i*6,100+i,2}; down[#down+1] = {i*6,100+i,-2} end
JSON = {parse=function() return {up=up,down=down,cabins=2,speed=5,
  flyers={{model='glider',x=0,y=150,z=0,r=50,speed=10,turn=1,bank=.4,bob=3,phase=0},
          {model='buzzard',x=5000,y=150,z=0,r=20,speed=8,turn=-1,bank=.4,bob=1,phase=0}}} end}
local function vec(x,y,z)
  return {x=x,y=y,z=z,set=function(v,a,b,c) v.x,v.y,v.z=a,b,c end}
end
local sim = {cameraPosition=vec(0,100,0),isPaused=false}
local shown = {}
local root = {}
function root:createNode()
  local m = {side=vec(),up=vec(),look=vec(),position=vec()}
  local entry = {m=m}
  return {getTransformationRaw=function() return m end,dispose=function() end,
    loadKN5=function(_,args)
      assert(args.filename=='map2lap_alpine.kn5')
      entry.model = assert(args.filter:match('^nocol_alpine_(%w+)_%?$'))
      shown[#shown+1] = entry
      return {dispose=function() entry.model=nil end}
    end}
end
ac = {findNodes=function() return root end,getSim=function() return sim end}
dofile(arg[1])
local function live(model)
  local found = {}
  for _,e in ipairs(shown) do if e.model==model then found[#found+1]=e.m end end
  return found
end
script.update(.1)
for _=1,10 do script.update(.1) end
local cabins = live('cabin')
assert(#cabins==2 and #live('glider')==1 and #live('buzzard')==0)
for _,m in ipairs(cabins) do
  -- On one of the ropes, hanging upright, nose along the rope; side = up x look, no mirror.
  assert(math.abs(math.abs(m.position.z)-2)<1e-6 and math.abs(m.position.y-100-m.position.x/6)<1e-6)
  assert(m.up.y==1 and math.abs(m.side.x-m.look.z)<1e-6 and math.abs(m.side.z+m.look.x)<1e-6)
end
local before = cabins[1].position.x
script.update(1)
assert(math.abs(math.abs(cabins[1].position.x-before)-5*6/math.sqrt(37))<.02)
-- The glider leans into its turn and flies the way it looks.
local g = live('glider')[1]
assert(g.up.y>.85 and g.up.y<.95 and g.up.x*g.position.x+g.up.z*g.position.z<0)
local x,z = g.position.x,g.position.z
script.update(.05)
assert((g.position.x-x)*g.look.x+(g.position.z-z)*g.look.z>0)
-- At the stations a cabin turns in a half circle: it never jumps from one rope to the other.
for _=1,400 do
  local m = cabins[1].position
  local x,z = m.x,m.z
  script.update(.1)
  assert(math.sqrt((m.x-x)^2+(m.z-z)^2)<.52)
  assert(math.abs(m.z)<=2.001 and m.x>-2.01 and m.x<62.01)
  assert((m.x-x)*cabins[1].look.x+(m.z-z)*cabins[1].look.z>.3)
end
-- A break in the session does not move them.
sim.isPaused = true
x = g.position.x
script.update(1)
assert(g.position.x==x)
sim.isPaused = false
sim.cameraPosition.x = 5000
script.update(.1)
assert(#live('buzzard')==1 and #live('glider')==0 and #live('cabin')==0)
