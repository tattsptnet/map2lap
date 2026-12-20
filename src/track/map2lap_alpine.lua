-- Farms, herds, flowers, pasture fences and marker posts of the Alpine pass: instances of the models in map2lap_alpine.kn5.
-- Each row holds the model, its foot XYZ, side (+X, a fence's along the slope) and look (+Z).
local plan = JSON.parse(io.load(io.relative('map2lap_alpine.json')))
local root = ac.findNodes('luaRoot:yes')
local sim = ac.getSim()
local active, pending = {}, {}

-- A building shows across the valley and a herd over its whole pasture; fence rails and marker posts are thinner than a
-- pixel beyond 350 m, flower heads beyond 110.
local ranges = {church=3000,inn=2000,terminal=2500,tower=2000,cable=2500,tractor=700,haystack=550,beehouse=500,
  sheep=450,sheepgraze=450,lamb=350,farmhouse=1500,barn=1500,hut=1500,chapel=1500,boulder=700,boulders=700,boulderflat=700,bale=600,
  arnica=110,daisies=110,bells=110}
local function range(row) return ranges[row[1]] or row[1]:sub(1,3)=='cow' and 550 or 350 end

local function place(id)
  local r = plan[id]
  local holder = root:createNode('M2L_ALPINE_'..id,false)
  local m = holder:getTransformationRaw()
  m.side:set(r[5],r[6],r[7])
  m.up:set(0,1,0)
  m.look:set(r[8],r[9],r[10])
  m.position:set(r[2],r[3],r[4])
  local model = holder:loadKN5({filename='map2lap_alpine.kn5',filter='nocol_alpine_'..r[1]..'_?'})
  active[id] = {model=assert(model),holder=holder}
end

local function release(id)
  active[id].model:dispose()
  active[id].holder:dispose()
  active[id] = nil
end

local lastX,lastY,lastZ
function script.update()
  local p = sim.cameraPosition
  if not lastX or (p.x-lastX)^2+(p.y-lastY)^2+(p.z-lastZ)^2>8^2 then
    lastX,lastY,lastZ = p.x,p.y,p.z
    pending = {}
    for id,r in ipairs(plan) do
      local d = (r[2]-p.x)^2+(r[3]-p.y)^2+(r[4]-p.z)^2
      local far = range(r)
      if active[id] then
        -- 60 m more before it goes avoids churn around a standing camera.
        if d>(far+60)^2 then release(id) end
      elseif d<far^2 then
        pending[#pending+1] = {id=id,d=d}
      end
    end
    table.sort(pending,function(a,b) return a.d>b.d end)
  end
  -- Fill the near view at once after a camera jump and spread the rest over frames.
  for i=1,#pending do
    if i>6 and pending[#pending].d>80^2 then break end
    place(table.remove(pending).id)
  end
end
