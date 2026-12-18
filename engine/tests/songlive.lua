-- Compare live collision vertices against the staged plan across joins and restarts.
local folder = arg[1] .. '/'
function io.relative(s) return folder..s end
function io.load(path)
  local f=assert(io.open(path,'r'))
  local data=f:read('*a')
  f:close()
  return data
end

local rows={}
for line in io.lines(io.relative('live.csv')) do
  local r={}
  for n in line:gmatch('[^,]+') do r[#r+1]=tonumber(n) end
  rows[#rows+1]=r
end
local surfaces, count, graphics = {}, 0, 0
local finishes={}
local removed,furthest,collisionEnd=false,0,0
local hits=true
local visual,added=false,false
local triangles,delay=0,0
local function tick()
  removed,visual,added=false,false,false
  script.update(.016)
  if hits then
    assert(not (visual and (removed or added)), 'Embree change during visual rebuild')
    assert(triangles<=4032,'oversized live physics scene: '..triangles)
  end
end
local props, lights, placed, bays, banks = 0,0,0,0,0
local world = io.load(io.relative('live_world.csv')):match('^(%a+)')
function vec4(x,y,z,w) return {x=x,y=y,z=z,w=w} end
function mat4x4(r,u,b,p) return {side=r,up=u,look=b,position=p} end
function rgb(r,g,b) return {r,g,b} end
local info={station="Radio",data=""}
local signal={energy=0, bass=0, active=true}
local meter,clock,fieldState={},{},{}
local function noop() end
function vec3(x,y,z) return {x=x,y=y,z=z} end
function vec2(x,y) return {x=x,y=y} end
local function buffer() return {} end
local root={createMesh=function(_,name,material,v,idx)
  visual=true
  assert(#v < 65536 and #idx%3==0)
  if material=='live_barrier' and not finishes[material] then
    -- The four protection panels run across the sixth row of the eight-row texture.
    assert(v[1].uv.y>v[2].uv.y and v[2].uv.y>.625 and v[1].uv.y<.75,'protection panel upside down')
    assert(v[2].y-v[1].y<=1.06,'panel must not be buried in the ground')
  end
  if material=='song_road' and arg[2]=='shuffle' then
    furthest=math.max(furthest,tonumber(name:match('_(%d+)$')))
  end
  finishes[material]=true
  if material=='live_ground' then
    banks=banks+1
    if world=='ocean' and #v%12==0 and #v>400 then
      -- The outside of the six-point shelf must not hide the low reef.
      for i=1,#v,6 do assert(v[i+5].y-v[i].y<4,'reef buried in the bank') end
    end
  end
  if material=='live_icefall' then
    -- A whole bank cross section fits inside one texture, including the horizon.
    local u,v0=v[1].uv.x,v[1].uv.y
    for i=2,#v/2 do
      assert(math.abs(v[i].uv.x-u)<1 and math.abs(v[i].uv.y-v0)<1,'tiled cliff')
    end
  end
  if material=='live_shoulder' then v[1].shoulder=true end
  if material=='song_road' or material=='live_alternate' then
    if arg[2]=='shuffle' or arg[2]=='radio' then
      -- Every shuffle piece has 48 rows, just like the starter grid.
      v[1].first=tonumber(name:match('_(%d+)$'))*48
    end
    for i=1,#v,9 do
      local a,b=v[i],v[i+8]
      local width=math.sqrt((a.x-b.x)^2+(a.y-b.y)^2+(a.z-b.z)^2)
      -- This fixture has three lanes with one spare atlas panel on each side.
      assert(math.abs((b.uv.x-a.uv.x)*5*4-width)<.0001,'wrong lane spacing')
    end
    for i=10,#v,9 do
      assert(math.abs(v[i].uv.y-v[i-9].uv.y)<.2,'road texture stretched at loop join')
    end
  end
  graphics=graphics+1
  return {setMaterialsFrom=noop, dispose=function() visual=true; graphics=graphics-1 end}
end}
local missing,seen,bores=false,{},{}
local spins,signs=0,0
local sweeps=0
local function rotors(_,filter)
  if filter=='M2L_MIRROR_?' or filter=='M2L_WHEEL_?' then
    return {setRotation=function(_,axis,angle)
      assert((axis.y==1 or axis.z==1) and angle==angle)
    end}
  end
  if filter:match('^M2L_BEAM_') or filter:match('^M2L_CRANK_') or filter:match('^M2L_LINK_') then
    return {setPosition=noop,setRotation=function(_,axis,angle) assert(axis.z==1 and angle==angle) end}
  end
  if filter=='M2L_RADAR_?' or filter=='M2L_PLUME_?' then
    return {setRotation=function(_,axis,angle)
      assert(axis.y==1 and angle>0)
      if filter=='M2L_RADAR_?' then sweeps=sweeps+1 end
    end}
  end
  assert(filter=='M2L_ROTOR_?')
  return {setRotation=function(_,axis,angle)
    assert(axis.z==1 and angle>0)
    spins=spins+1
  end}
end
local swimming,swaying=0,0
local overhead=false
local buffers=setmetatable({},{__mode='k'})
local function screen(owner,filter)
  local role=filter:match('^nocol_live_(.+)')
  if role and role~='medusa' then
    local plant=role=='kelp' or role=='seagrass'
    local v={pos=vec3(1,2,3),normal=vec3(0,1,0),uv=vec2(.2,.52)}
    local buffer={raw={[0]=v},size=function()return 1 end}
    buffers[buffer]=true
    return {getVertices=function()return buffer end,alterVertices=function(_,b)
      assert(not owner.disposed and b==buffer)
      assert(v.pos.x==v.pos.x and v.pos.x~=1)
      if plant then swaying=swaying+1 else swimming=swimming+1 end
    end}
  end
  if filter=='nocol_orbital_pulse_0' or filter=='nocol_orbital_carrier_lit' then
    return {ensureUniqueMaterials=noop,setMaterialProperty=function(_,key) assert(key=='ksEmissive') end}
  end
  if filter=='nocol_live_medusa' then return {getVertices=function()return nil end} end
  assert(filter=='nocol_music_portal_sign')
  return {ensureUniqueMaterials=noop,setMaterialTexture=function(_,key,path)
    assert(key=='txDiffuse')
    assert(io.open(path,'rb')):close()
    signs=signs+1
  end}
end
function root:loadKN5(name)
  if missing then return nil end
  assert(io.open(io.relative(name),'rb')):close()
  seen[name]=true
  props=props+1
  if name:match('_bay.kn5$') then bays=bays+1 end
  local matrix={set=function(self,t)
    placed=placed+1
    self.position=t.position
    if name=='live_octopus.kn5' and not overhead then
      local first=tonumber(io.load(io.relative('live_world.csv')):match('(%d+),octopus,'))
      assert(t.position.y>rows[first+1][3]+45,'octopus must clear the glass')
      overhead=true
    end
    if name=='live_bore.kn5' then
      local x=t.side
      assert(math.abs(7*math.sqrt(x.x^2+x.y^2+x.z^2)-7.8)<.1,'stretched transition')
      bores[self]=true
    end
    assert(math.abs(t.position.x)<1e6 and math.abs(t.position.z)<1e6)
  end}
  return {findNodes=rotors,findMeshes=screen,getTransformationRaw=function() return matrix end,dispose=function(self) self.disposed=true; bores[matrix]=nil; props=props-1 end}
end
function root:setPosition(p) self.sky=p end
function root:size() return world=='ocean' and 0 or 1 end
function root:createNode() return self end
local lastLight
local function light()
  lights=lights+1
  lastLight={dispose=function() lights=lights-1 end}
  return lastLight
end
local snow={}
ac={LightSource=light,findNodes=function() return root end,findMeshes=function() return {size=function() return (arg[2]=='shuffle' or arg[2]=='radio' or world=='ocean') and 1 or 0 end,setVisible=noop,setMaterialTexture=noop,setParent=function(_,n) root.seaParent=n end} end,VertexBuffer=buffer,IndicesBuffer=buffer,
  MeshVertex=function(p,_,uv) p.uv=uv; return p end, onRelease=function(f) close=f end,
  onSessionStart=function(f) restart=f end, onCarJumped=function(_,f) jump=f end,
  connect=function(spec) return spec[1]=="Map2LapIce" and snow or spec[1]=="Map2LapRadio" and info or spec[1]=="Map2LapLiveField" and fieldState or spec[1]=="Map2LapSpaceEnergy" and meter or spec[1]=="M2LCanyonSongTime2" and clock or signal end,StructItem={key=function(s) return s end,float=noop,boolean=noop,string=noop},SharedNamespace={},
  setMessage=function(s) error(s) end,log=function(s) if hits and not missing then error(s) end end}
physics={raycastTrack=function()
  if delay>0 then delay=delay-1; return -1 end
  return hits and 3 or -1
end,allowed=function() return true end,addTrackSurface=function(v,idx,key)
  assert(#idx%3==0 and (key=='ROAD' or key=='WALL' or key=='GRAVEL'))
  for _,i in ipairs(idx) do assert(i>=0 and i<#v) end
  if key=='GRAVEL' then
    -- Every nonzero row edge carries a triangle into the next interval
    -- and one back into the previous one, also at both tunnel tapers.
    local expected=0
    for j=1,#v,2 do
      local a,b=v[j],v[j+1]
      if a.x~=b.x or a.y~=b.y or a.z~=b.z then
        local edge=(j-1)%(#v/2)
        expected=expected+((edge==0 or edge==#v/2-2) and 3 or 6)
      end
    end
    assert(#idx==expected,'hole or collapsed triangle in the gravel')
    for j=1,#idx,3 do
      local a,b,c=v[idx[j]+1],v[idx[j+1]+1],v[idx[j+2]+1]
      assert((b.z-a.z)*(c.x-a.x)-(b.x-a.x)*(c.z-a.z)>0,'inverted gravel')
    end
  end
  if key=='ROAD' and v[1].shoulder then key='shoulder' end
  if key=='ROAD' then
    assert(delay==0,'next collision change before the new road is queryable')
    if arg[2]=='shuffle' then delay=2 end
  end
  added=true
  assert(not removed,'physics insertion and retirement in one update')
  if v[1].first then collisionEnd=math.max(collisionEnd,v[1].first/48) end
  surfaces[v]=key
  count=count+1
  triangles=triangles+#idx/3
  return function()
    removed=true
    assert(surfaces[v])
    surfaces[v]=nil
    count=count-1
    triangles=triangles-#idx/3
    if key=='ROAD' then delay=0 end
  end
end}
car={position=vec3(0,0,0)}
sim={cameraPosition=car.position}
ac.getSim=function()return sim end
script={}
dofile(io.relative('map2lap_live.lua'))
local function update()
  for i=1,12 do tick() end
  assert(meter.active==signal.active and meter.energy>=0 and meter.energy<=1)
  assert(count>0 and graphics>0 and count<=36 and graphics<=165)
  assert(props>=0 and props<1150 and lights>=0 and lights<260)
  if script.frameBegin then script.frameBegin(.016,.016) end
end
local function near(p,x,y,z)
  return math.abs(p.x-x)+math.abs(p.y-y)+math.abs(p.z-z)<.00001
end

if arg[2]=='shuffle' or arg[2]=='radio' then
  -- Follow the centre of real streamed collision strips in both directions.
  local function at(index)
    if index<48 then
      local r=rows[index+1]
      return vec3(r[2],r[3],r[4])
    end
    local point
    for v,k in pairs(surfaces) do
      if k=='ROAD' then
        local first=v[1].first
        if index>=first and index<first+#v/9 then
          local p=v[5+(index-first)*9]
          if point then assert(near(point,p.x,p.y,p.z),'crack between surfaces at '..index) end
          point=p
        end
      end
    end
    assert(point,'missing surface at '..index)
    return point
  end
  if io.load(io.relative('live.txt')):match(' rolling ') then
    clock.active,clock.position=true,0
    car.speedKmh=150
    info.data="128|Radio|StreamTitle='Radio';"
    for j=1,20 do update() end
    local expected={}
    for line in io.lines(io.relative('live_turns.csv')) do
      expected[#expected+1]=tonumber(line:match('^[^,]+,([^,]+)'))
    end
    local trail={}
    local function drive(i)
      car.position=at(i)
      if trail[i] then
        local p=trail[i]
        assert(near(car.position,p.x,p.y,p.z),'changed past road at '..i)
      end
      trail[i]=car.position
      update()
      assert(near(at(i),car.position.x,car.position.y,car.position.z),'changed occupied road at '..i)
    end
    for i=16,1952,8 do drive(i) end
    -- Before the first ten live seconds arrive the forward view is
    -- already more than one group long. Do not repeat the same corners.
    for i=8,368,8 do
      assert(math.abs(trail[432+i].x-trail[432].x+rows[i+1][2])<.001,'opening repeated at '..i)
    end
    local origin=trail[1200]
    for j=8,368,8 do
      assert(math.abs(trail[1200+j].x-origin.x-expected[j+1])<.001,'wrong rolling curve at '..j)
    end
    clock.position=180
    for j=1,24 do update() end
    assert(seen['live_gate.kn5'],'missing radio tunnel')
    for i=1960,2880,8 do drive(i) end
    assert(meter.underwater,'radio design unchanged')
    for i=2872,16,-8 do drive(i) end
    return
  end
  if arg[2]=='radio' and io.load(io.relative('live.txt')):match(' 2 radio') then
    local function play(t,tag)
      clock.position=t
      info.data="128|Radio|"..tag
      for i=1,16 do update() end
    end
    local function drive(first,last)
      for i=first,last,8 do
        car.position=at(i)
        update()
        assert(near(at(i),car.position.x,car.position.y,car.position.z),'radio changed occupied road')
      end
    end
    local tag="StreamTitle='Radio';"
    clock.active=true
    car.speedKmh=144
    play(0,tag)
    drive(16,256)
    play(179,tag)
    assert(not seen['live_gate.kn5'],'too early')
    play(180,tag)
    assert(seen['live_garages.kn5'] and seen['live_stand.kn5'] and seen['live_gate.kn5'],'missing three-minute pits or tunnel')
    drive(264,1136)
    assert(meter.underwater,'missing next radio design')
    local join
    for i=1136,264,-8 do
      car.position=at(i)
      update()
      if not meter.underwater then join=math.floor(i/48+1)*48; break end
    end
    assert(join and join>256,'reverse through tunnel')
    drive(join,join+600)
    local y=at(join+600).y-meter.oy
    local alt=false
    for i=1,3 do
      local j=0
      for line in io.lines(io.relative('live_height_'..i..'.csv')) do
        if j==600 then
          local height=tonumber(line:match('^[^,]+,[^,]+,([^,]+)'))
          if math.abs(height-y)<.001 then alt=true end
          break
        end
        j=j+1
      end
    end
    assert(alt and math.abs(y-rows[601][3])>.1,'profile did not roll with design')
    play(359,'')
    drive(join+608,join+1000)
    assert(meter.underwater,'second change before another three minutes')
    play(360,'')
    drive(join+1008,join+1456)
    assert(not meter.underwater,'second timed design change was lost')
    restart()
    car.position=vec3(0,0,-20)
    seen={}
    play(0,"StreamTitle='Artist - One';")
    play(200,"StreamTitle='Artist - One';")
    play(205,"StreamTitle='Werbung';")
    play(210,"StreamTitle='Break';isAd='1';")
    assert(not seen['live_gate.kn5'],'same song or ad changed the design')
    play(220,"StreamTitle='Artist - Two';")
    assert(seen['live_gate.kn5'],'new track did not trigger a tunnel')
    close()
    return
  end
  if arg[2]=='radio' then
    local function run(bass)
      signal.energy,signal.bass,signal.remaining=1,bass,3600
      car.position=vec3(0,0,-20)
      for j=1,5 do update() end
      local trail={}
      for i=16,5200,8 do
        car.position=at(i)
        update()
        trail[i]=at(i)
      end
      signal.bass=1-bass
      for i=5200,16,-8 do
        car.position=at(i)
        update()
        assert(near(at(i),trail[i].x,trail[i].y,trail[i].z),'new audio moved existing road')
      end
      restart()
      return trail[1056]
    end
    local a,b=run(.1),run(.9)
    assert(not near(a,b.x,b.y,b.z),'live bass did not influence the road')
    close()
    return
  end
  local changes=0
  local function drive(i)
    local previous=meter.underwater
    car.position=at(i)
    local before=car.position
    update()
    assert(meter.sky==(meter.underwater and 1 or 0),'sky must follow road')
    if previous~=meter.underwater then
      local nearest=math.huge
      for bore in pairs(bores) do
        local p=bore.position
        nearest=math.min(nearest,math.sqrt((p.x-before.x)^2+(p.y-before.y)^2+(p.z-before.z)^2))
      end
      assert(nearest<10,'sky changed outside the transition tunnel')
      changes=changes+1
    end
    local after=at(i)
    assert(near(before,after.x,after.y,after.z),'road changed under the car')
    if i>48 then
      local a=at(i-1)
      local d=math.sqrt((after.x-a.x)^2+(after.y-a.y)^2+(after.z-a.z)^2)
      assert(d>.85 and d<2.2,'bad join spacing '..d..' at '..i)
    end
  end
  signal.remaining=60
  clock.song,clock.upcoming,clock.active=0,1,true
  car.speedKmh=144
  update()
  for i=1,5 do update() end
  assert(furthest>=15 and collisionEnd<=5,'short visible road or physics too far ahead')
  assert(root.seaParent==root,'water needs a moving parent even when starting on land')
  for i=16,1330,2 do
    signal.remaining=60-(i-16)/20
    if signal.remaining<=0 then
      signal.remaining=signal.remaining+45
      clock.song,clock.upcoming=1,0
    end
    drive(i)
    if i==900 then assert(not meter.underwater) end
    if i==1120 then
      -- A straight at 40 m/s reaches the join near row 1216. Avoid
      -- building and disposing tunnel bays far past the expected exit.
      for v,k in pairs(surfaces) do
        if k=='ROAD' then assert(v[1].first<1260,'redundant road past the provisional join') end
      end
    end
  end
  assert(seen['live_gate.kn5'],'transition portal')
  assert(seen['live_extractor.kn5'] and spins>0 and signs>0,'unlit transition sign or stopped fans')
  assert(seen['live_garages.kn5'] and seen['live_stand.kn5'],'pit straight')
  assert(meter.underwater and bays>0,'follow the second recording into Ocean')
  for i=1332,2240,2 do
    signal.remaining=45-(i-1216)/20
    if signal.remaining<=0 then
      signal.remaining=signal.remaining+60
      clock.song,clock.upcoming=0,1
    end
    drive(i)
  end
  assert(not meter.underwater,'back to the first song and design')
  clock.active=false
  for i=2240,16,-4 do
    drive(i)
    if i==1500 then assert(meter.underwater,'reverse restores the previous design') end
  end
  assert(changes==4,'both directions through both transitions')
  -- A short jingle ending on the grid still gets a tunnel, even with no room for pits.
  restart()
  seen={}
  car.position=vec3(0,0,-20)
  signal.remaining=2
  clock.active=true
  car.speedKmh=0
  for i=1,5 do update() end
  clock.song,clock.upcoming=1,0
  signal.remaining=45
  for i=16,200,2 do drive(i) end
  assert(meter.underwater and seen['live_gate.kn5'] and not seen['live_garages.kn5'])
  -- Keep driving across many song changes. Delay every registration until
  -- the simulated physics thread has caught up with the graphics thread.
  car.speedKmh=288
  for i=204,28800,4 do
    signal.remaining=signal.remaining-.1
    if signal.remaining<=0 then
      clock.song,clock.upcoming=clock.upcoming,clock.song
      signal.remaining=clock.song==0 and 60 or 45
    end
    drive(i)
  end
  assert(changes>=16 and furthest>=600,'playlist stopped streaming')
  car.position=vec3(0,0,-20)
  clock.active=false
  jump()
  update()
  assert(not meter.underwater)
  close()
  assert(count==0 and graphics==0 and props==0 and lights==0)
  return
end

-- Travel two complete passes, then reverse onto the original grid.
local last=rows[#rows]
local angle=math.atan2(last[7],last[5])
local function visit(i)
  local lap=math.floor(i/(#rows-1))
  local at=i%(#rows-1)
  local r=rows[at+1]
  local c,s=math.cos(lap*angle),math.sin(lap*angle)
  local x,y,z=r[2],r[3],r[4]
  for j=1,lap do
    x,y,z=math.cos(angle)*x-math.sin(angle)*z+last[2],y+last[3],math.sin(angle)*x+math.cos(angle)*z+last[4]
  end
  car.position=vec3(x,y,z)
  update()
  local copies=0
  for v,k in pairs(surfaces) do
    if k=='ROAD' then
      for j=5,#v,9 do
        if near(v[j],x,y,z) then
          copies=copies+1
          local dx,dz=c*r[5]-s*r[7],s*r[5]+c*r[7]
          assert(near(v[j-4],x-dx,y-r[6],z-dz) and near(v[j+4],x+dx,y+r[6],z+dz),'bank or width')
        end
      end
    end
  end
  if lap==0 and at<48 then
    if at>0 then assert(copies==0,'duplicate surface on static grid') end
  else
    assert(copies==1 or copies==2,'missing road at '..i)
  end
end
visit(16)
visit(48)
local function contact(key,x,y,z)
  for v,k in pairs(surfaces) do
    if key==k then
      for _,p in ipairs(v) do if near(p,x,y,z) then return true end end
    end
  end
  return false
end
assert(fieldState.active==(world=='space'),'space effects on current design')
if fieldState.active then assert(fieldState.ax and fieldState.bz and fieldState.az~=fieldState.bz) end
for _,side in ipairs({-1,1}) do
  local r=rows[51]
  local w=math.sqrt(r[5]^2+r[6]^2+r[7]^2)
  local function atOffset(key,offset,dy)
    local f=side*(1+offset/w)
    return contact(key,r[2]+f*r[5],r[3]+f*r[6]+(dy or 0),r[4]+f*r[7])
  end
  assert(atOffset('shoulder',0) and atOffset('shoulder',1.8),'missing banked shoulder')
  local field=r[side<0 and 15 or 16]
  assert(atOffset('GRAVEL',1.8)==(world~='city'),'runoff surface')
  assert(atOffset('WALL',1.8+field,-.4),'perimeter collision not on the outer edge')
end
if world=='space' then
  assert(finishes.live_rim_left and not finishes.live_barrier,'Space rim')
elseif world=='city' then
  assert(finishes.live_concrete,'City concrete')
  assert(lastLight and lastLight.fadeAt==400 and lastLight.fadeSmooth==100,'City lamp visibility')
else
  assert(finishes.live_barrier,'planet barrier')
end
if world=='ice' then
  assert(finishes.live_icefall,'missing separate cliff finish')
  local index=tonumber(io.load(io.relative('live_world.csv')):match('(%d+),bay,'))
  visit(index)
  local r=rows[index+1]
  sim.cameraPosition=vec3(r[2],r[3]+2,r[4])
  script.frameBegin(.016,.016)
  assert(not snow.outside,'snow inside a loaded bay')
  sim.cameraPosition=vec3(r[2],r[3]+42,r[4])
  script.frameBegin(.016,.016)
  assert(snow.outside,'camera above the ice')
end
for i=49,2*#rows+120,17 do visit(i) end
signal.active=false
for i=2*#rows+120,48,-17 do visit(i) end
car.position=vec3(0,0,-20)
jump()
visit(48)
assert(placed>0,'no scenery instantiated')
if world=='jungle' then
  assert(bays==0 and seen['live_fringe.kn5'],'missing jungle verge')
elseif world=='alien' then
  assert(bays==0 and (seen['live_reef.kn5'] or seen['live_skull.kn5'] or seen['live_relic.kn5']))
elseif world=='space' then
  assert(bays==0 and not seen['live_portal.kn5'] and not seen['live_fan.kn5'])
  if #rows>1000 then
    assert(seen['live_orb_carrier.kn5'] or seen['live_orb_geode.kn5'] or seen['live_orb_mirror.kn5'])
  end
elseif #rows>1000 then
  assert(bays>0,'no tunnel loaded')
  if world~='ocean' then assert(spins>0 and signs>0,'missing fans or blank signs') end
end
if world~='space' then assert(banks>0,'no ground') end
if seen['live_station.kn5'] then assert(sweeps>0,'radar stalled') end
if world=='ocean' then
  assert(root.sky and root.seaParent==root,'water stays behind')
  assert(overhead,'missing octopus')
  assert(swimming>0 and swaying>0 and snow.underwater,'inactive reef')
end
close()
collectgarbage()
assert(not next(buffers),'retired piece still holding animation buffers')
assert(count==0 and graphics==0 and props==0 and lights==0)

-- A missing visual asset must never stop road generation under a moving car.
missing=true
restart()
for i=0,180,15 do visit(i) end
close()
assert(count==0 and graphics==0 and props==0 and lights==0)
missing=false

-- Embree can be disabled. Never silently draw a road which cannot carry the car.
local warning
ac.setMessage=function(text) warning=text end
-- Losing contact after launch must not freeze the streamer silently.
restart()
visit(16)
hits=false
visit(60)
for i=1,180 do tick() end
assert(warning and count>0,'missing physics after launch must warn and keep the current road')
close()
warning=nil
hits=false
car.position=vec3(0,0,0)
restart()
for i=1,180 do tick() end
assert(warning and count==0 and graphics==0,'missing physics should retire the failed launch')
