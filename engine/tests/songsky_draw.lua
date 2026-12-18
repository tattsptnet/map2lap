-- Camera 750 m below the roof, with enough road ahead that the top of the rings can hit it.
local v = {}
function vec3(x,y,z) return setmetatable({x=x or 0,y=y or 0,z=z or 0},{__index=v}) end
function v:set(a) self.x,self.y,self.z=a.x,a.y,a.z return self end
function v:scale(s) self.x,self.y,self.z=self.x*s,self.y*s,self.z*s return self end
function v:addScaled(a,s) self.x,self.y,self.z=self.x+s*a.x,self.y+s*a.y,self.z+s*a.z return self end
function v:dot(a) return self.x*a.x+self.y*a.y+self.z*a.z end
function v:sub(a) return self:addScaled(a,-1) end
function v:add(a) return self:addScaled(a,1) end
function v:lengthSquared() return self:dot(self) end
function v:normalize() return self:scale(1/math.sqrt(self:lengthSquared())) end
function v:rotate() return self end
function v:setCrossNormalized(a,b)
  self.x,self.y,self.z=a.y*b.z-a.z*b.y,a.z*b.x-a.x*b.z,a.x*b.y-a.y*b.x
  return self:scale(1/math.sqrt(self:dot(self)))
end
vec4 = vec3
local function matrix(x,y,z,p) return {x,y,z,p,side=x,up=y,look=z,position=p} end
mat4x4 = setmetatable({identity=function() return matrix(vec3(),vec3(),vec3(),vec3()) end},
  {__call=function(_,...) return matrix(...) end})
quat = {fromAngleAxis=function() return {setAngleAxis=function() end} end}
local mesh={size=function() return 1 end,setVisible=function() end,
  getStaticAABB=function() return vec3(-8000,-750,-8000),vec3(8000,750,8000) end,
  findMeshes=function(_,name)
    if name:find('nocol_orbit_') then return {size=function() return 1 end} end
    return name
  end}
local sim={windowHeight=1080,cameraFOV=60,timeHours=22,rainIntensity=0,cameraPosition=vec3(),cameraLook=vec3(0,0,1)}
local skyPosition, parent
local movable={size=function() return 1 end,setPosition=function(_,p) skyPosition=p end}
function mesh:setParent(node) parent=node end
ac={log=function() end,findMeshes=function() return mesh end,findNodes=function(name)
      if name=='M2L_LIVE_SKY' then
        return {size=function() return arg[2]=='live' and 1 or 0 end,setPosition=function(_,p) skyPosition=p end}
      end
      return {loadKN5=function() return mesh end,createNode=function() return movable end}
    end,
    getSim=function() return sim end,SkyFeature={},getSkyFeatureDirection=function() return vec3(0,-1,0) end}
io.load,io.relative=function(s)
  if s=='live.txt' then return (arg[2]=='flattened' or arg[2]=='live') and 'route shuffle' or nil end
  return s
end,function(s) return s end
io.fileExists=function(name) return name=='map2lap_runes.dds' end
local polarTime,daylight,keel,power
local theme, rock = arg[2]=='flattened' and 'live' or arg[2] or 'desert', nil
JSON={parse=function(path)
  if path=='map2lap_orbit.json' and theme=='live' then return nil end
  if path:find('live.*_orbit.json') then return {objects={},clouds={}} end
  if path=='map2lap_orbit.json' then
    if theme=='monolith' then return {objects={{'monolith',0,0,3200,480,math.pi,0}},clouds={}} end
    -- Earlier planet builds placed a dust packet above the roadway.
    local packets={}
    for z=16,40,8 do
      packets[#packets+1]={0,0,z,1,0,0,0,1,0,6,1,345+z}
    end
    local music=theme=='desert' and {energy={.1,.95},energy_dt=1,bass={0,1},bass_dt=1}
      or theme=='steady' and {steady=true,energy={1,1},energy_dt=1,bass={1,1},bass_dt=1}
    return {rocks=theme,music=music,objects={{'rock1',0,1,25,2,0,0}},clouds=packets}
  end
  local planets={}
  for _,kind in ipairs({'saturn','ocean','ember'}) do
    table.insert(planets,{kind=kind,centre={0,.25,math.sqrt(.9375)},pole={0,1,0},
      radius=.065,light={0,1,0},spin=0,period=90})
  end
  -- Tilt the rings relative to the global horizon.
  planets[1].pole={.6,.8,0}
  if path=='live_2_planets.json' then planets[1]=planets[3] end
  return {planets=planets}
end}
local function noop() end
local stars,ring,cloud,glow,spin,panorama
local moonBrightness,moonLight
local low, high, faint, total=0,0,0,0
render={DepthMode={},BlendMode={},CullMode={},setDepthMode=noop,setBlendMode=noop,setCullMode=noop,
  shaderedQuad=function(q)
    if q.textures and q.textures.txMoon then moonBrightness=q.values.brightness;return end
    if q.values and q.values.gTint then
      assert(theme=='route','dust above the planet road')
      local h=q.pos.y
      total=total+1
      if h<6 then low=low+1 end
      if h>10 then high=high+1 end
      if h>13 and q.values.gGain<.35 then faint=faint+1 end
      return
    end
    if theme=='live' then assert(math.abs(q.p1.z-sim.cameraPosition.z)<=8000,'stars left behind') end
    stars=q.shader
  end,
  mesh=function(m)
    local t=m.transform
    if m.textures.txNebula then
      panorama,polarTime,daylight,power=m.textures.txNebula,m.values.gPolarTime,m.values.gDay,m.values.gEnergy
      return
    end
    if m.textures.txRock then
      rock=m
      return
    end
    if m.textures.txRunes then keel=m;return end
    if m.mesh=='M2L_PLANET_RINGS' then
      ring=t[4].y+2.27*math.sqrt(t[1].y^2+t[3].y^2)
      assert(ring<sim.cameraPosition.y+750,'rings hit roof at '..ring)
    elseif m.textures.txSurface:find('ocean') then
      cloud=m.values.gCloudOffset
      spin=t[1].x
    elseif m.textures.txSurface:find('ember') then glow=m.values.gGlow end
  end}
local meter={}
local clock={position=1,song=0,active=true}
local mix={musicVolume=1}
local channels={}
ac.connect=function(spec)
  if spec[1]=='M2LCanyonSongTime2' then return clock end
  if spec[1]=='Map2LapStageMix' then return mix end
  if theme~='desert' then return meter end
  -- CSP shares a channel only across identical layouts, including field types.
  local fields={}
  for k,v in pairs(spec) do fields[#fields+1]=k..'='..v end
  table.sort(fields)
  local key=table.concat(fields,',')
  channels[key]=channels[key] or {}
  return channels[key]
end
ac.INIConfig={raceConfig=function() return {get=function(_,_,_,default) return default end} end}
math.lerp=function(a,b,t) return a+(b-a)*t end
ac.SharedNamespace={}
ac.StructItem={key=function(s) return s end,boolean=function() return 'bool' end,float=function() return 'float' end}
script={}
local moon=vec3(0,.6,.8)
ac.LightSource=function()
  assert(not moonLight,'only one moon light')
  moonLight={dispose=function() moonLight=nil end}
  return moonLight
end
rgb=function(r,g,b) return {r=r,g=g,b=b} end
ac.getMoonFraction=function() return 1 end
local release
ac.onRelease=function(fn) release=fn end
dofile(arg[1])
sim.isWeatherFXActive=true
if theme=='moon' then
  sim.timeHours=21
  ac.getSkyFeatureDirection=function() return moon end
  assert(script.frameBegin,'moonlight must be set before the scene is lit')
  script.frameBegin(.016,.016)
  script.draw3D()
  assert(moonBrightness and moonBrightness>1.8 and moonLight)
  assert(moonLight.position.y>0 and moonLight.direction:dot(moon)<-.99)
  local full=moonLight.color.b
  assert(full>moonLight.color.r and moonLight.color.r>0)
  sim.cameraLook,sim.cameraPosition.x=vec3(0,0,-1),17
  script.frameBegin(.016,.016)
  assert(moonLight.position.x==17 and moonLight.color.b==full,'light lost when looking away')
  sim.timeHours=19
  script.frameBegin(.016,.016)
  assert(moonLight.color.b>0 and moonLight.color.b<full)
  sim.timeHours=12
  script.frameBegin(.016,.016)
  assert(not moonLight,'daytime moonlight')
  sim.timeHours,moon.y=21,-.6
  script.frameBegin(.016,.016)
  assert(not moonLight,'moon below the horizon')
  moon.y=.6
  script.frameBegin(.016,.016)
  release()
  assert(not moonLight,'light leaked after reload')
  return
end
if theme=='monolith' then
  local function at(z,height)
    sim.cameraPosition.z,sim.windowHeight=z,height
    keel=nil
    script.draw3D()
    assert(keel and keel.values.gFilter,'monolith needs a distance filter')
    return keel.values.gFilter,keel.values.gPixels
  end
  local far,pixels=at(0,1080)
  local mid=at(1800,1080)
  local near=at(2400,1080)
  assert(far==1 and mid>0 and mid<1 and near==0,'ease out detail as bevels become subpixel')
  local _,zoom=at(0,2160)
  assert(math.abs(zoom-2*pixels)<.01,'respect display resolution')
  -- Same 800 m range as the head-on near sample, but less than half the
  -- projected width when passing the rotating keel on its side.
  sim.cameraPosition.x=math.sqrt(800^2-300^2)
  local oblique=at(2900,1080)
  assert(oblique>near,'filter the compressed face at grazing angles')
  assert(keel.shader:find('txRunes.SampleLevel',1,true),'use a common mip level across the relief')
  return
end
if theme=='live' then
  sim.timeHours=12
  assert(parent==movable,'sky must follow a dynamic parent even with both water and sky in the KN5')
  for _,z in ipairs({25000,-25000}) do
    sim.cameraPosition=vec3(0,2000,z)
    ring=nil
    if script.frameBegin then script.frameBegin(.016,.016) end
    script.draw3D()
    assert(skyPosition and skyPosition.z==z and ring and ring>2000,'lost sky after another Route')
  end
  assert(panorama=='map2lap_nebula.jpg','missing offline nebula')
  meter.sky,ring=2,nil
  script.draw3D()
  assert(panorama=='live_2_nebula.jpg' and not ring,'sky still on first song')
  meter.sky=0
  meter.underwater,ring,panorama=true,nil,nil
  sim.timeHours=21
  ac.getSkyFeatureDirection=function() return moon end
  script.frameBegin(.016,.016)
  assert(not moonLight,'moonlight under water')
  script.draw3D()
  assert(not ring and not panorama,'no planets or nebula under water')
  meter.underwater=false
  script.frameBegin(.016,.016)
  assert(moonLight,'restore moonlight after the water shell')
  script.draw3D()
  assert(ring,'planet sky restored')
  return
end
script.draw3D()
if theme=='route' then
  assert(high>0,'dust stops just above the cars')
  assert(faint>0,'sharp upper edge')
  assert(total==40 and low>total/2,'keep most dust near the road at the same draw count')
end
local a,b,c=cloud,glow,spin
script.update(5)
script.draw3D()
if theme=='steady' then
  -- Full light for a track without its song, at the planets' resting pace: 5 s of a 90 s turn, four to a cloud lap.
  assert(power>.99,'sky below full: '..power)
  assert(math.abs(cloud-5/90/4)<1e-4,'planets race at full light: '..cloud)
  return
end
if theme=='desert' then
  local sky,label=script
  script={}
  ac.onAudioVolumeCalculation=noop
  ac.getTrackID=function() return 'map2lap_music_test_circuit' end
  function vec2() return setmetatable({},{__add=function(a) return a end}) end
  rgbm=noop
  ui={getCursor=vec2,drawRectFilled=noop,dwriteDrawText=function(t) label=t end}
  dofile(arg[1]:gsub('\\','/'):gsub('track/map2lap_moon.lua$','acapp/Map2LapStageMix/Map2LapStageMix.lua'))
  script.windowEnergy()
  assert(label=='HIGH','single energy HUD lost the playing song: '..label)
  clock.position=0
  sky.update(5)
  script.windowEnergy()
  assert(label=='LOW')
  clock.active=false
  sky.update(5)
  script.windowEnergy()
  assert(label=='—')
  script=sky
end
assert(ring and a~=cloud and b~=glow and c~=spin,'missing animation')
assert(stars and not stars:find('for%s*%('),'star search still loops per pixel')
for _,pair in ipairs({{12,1},{19,.5},{20,0},{0,0},{6,0},{7,.5},{8,1}}) do
  sim.timeHours=pair[1]
  panorama,ring,stars=nil,nil,nil
  script.draw3D()
  assert(panorama and ring and stars,'missing sky at hour '..pair[1])
  assert(daylight==pair[2],'wrong daylight at hour '..pair[1])
end
if theme=='ice' then
  assert(not rock and polarTime and polarTime>0, 'old Ice install needs aurora and no debris')
  return
end
assert(rock,'missing asteroid')
if theme=='route' then
  assert(rock.textures.txRock=='map2lap_moon.png','Space still uses orange fissures')
  assert(rock.values.gGlow==0 and rock.values.gGain>0 and rock.values.gGain<1,'Space rock glows')
else
  assert(rock.textures.txRock=='map2lap_rocks.dds','lost themed texture')
  if theme=='lava' then
    assert(rock.shader:find('float heat',1,true),'lava lost its heat shader')
  elseif theme=='desert' then
    assert(rock.values.gGlow==0 and rock.values.gGain==.08,'desert debris should stay dim without glowing seams')
  else
    assert(rock.values.gGlow==.48 and rock.values.gGain==1,'themed lighting changed')
  end
end
