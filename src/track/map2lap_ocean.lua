-- Installed tracks keep one list. A live road piece owns all references to its
-- local meshes, including the original plant vertices.
local ocean = {}
do
  local sim = ac.getSim()
  local shader = io.load(io.relative('map2lap_ocean.hlsl'))
  local sand = io.relative('map2lap_sand.png')
  local clock,nextSway,updatePlants = 0,0,false
  local shell

  function ocean.surface(group,mesh,ground)
    group.surfaces = group.surfaces or {}
    table.insert(group.surfaces,{mesh=mesh,transform='original',shader=shader,async=true,
      textures={txSand=sand},values={gTime=0,gSand=ground and 1 or 0}})
  end

  function ocean.plant(group,mesh,x,z)
    group.plants = group.plants or {}
    table.insert(group.plants,{mesh=mesh,x=x,z=z})
  end

  local function sway(s)
    if not s.buffer then
      s.buffer = s.mesh:getVertices()
      if not s.buffer then return end
      s.pose = {}
      for i=0,s.buffer:size()-1 do
        local v = s.buffer.raw[i]
        -- The lower half of the reef sheet runs from the tip to the buried foot.
        local flex = math.min(1,math.max(0,2*(1-v.uv.y)))^2
        local phase = .21*v.pos.x+.13*v.pos.z-.12*v.pos.y+.1*(s.x or 0)
        s.pose[i]={v.pos.x,v.pos.z,flex*math.sin(phase),flex*math.cos(phase)}
      end
    end
    local a,b = math.cos(clock*.82),math.sin(clock*.82)
    for i=0,s.buffer:size()-1 do
      local p,w = s.buffer.raw[i].pos,s.pose[i]
      p.x,p.z = w[1]+a*w[3]+b*w[4],w[2]+.45*(b*w[3]-a*w[4])
    end
    s.mesh:alterVertices(s.buffer)
  end

  function ocean.step(dt)
    if not sim.isPaused then clock=clock+dt end
    -- A full sway takes almost eight seconds. More uploads than the slow
    -- frond tips need compete with the near fish for the same frame.
    updatePlants=clock>=nextSway
    if updatePlants then nextSway=clock+1/40 end
  end

  function ocean.move(group)
    if not updatePlants or not group.plants or sim.isPaused then return end
    local p=sim.cameraPosition
    for _,s in ipairs(group.plants) do
      if not s.x or (p.x-s.x)^2+(p.z-s.z)^2<220^2 then sway(s) end
    end
  end

  function ocean.draw(group)
    if not group.surfaces then return end
    render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
    render.setBlendMode(render.BlendMode.BlendAdd)
    for _,pass in ipairs(group.surfaces) do
      pass.values.gTime=clock
      render.setCullMode(pass.mesh:cullMode())
      render.mesh(pass)
    end
  end

  function ocean.water(mesh,texture)
    if not shell then
      -- CSP can reuse the first render.mesh program for identical source
      -- strings, even with different defines. Give each pass its own source.
      shell={mesh=mesh,transform='original',async=true,shader='#define WATER_SHELL 1\n'..shader,
        textures={txWater='track::track::music_deep_water.jpg'},values={gTime=0}}
    end
    if texture then shell.textures.txWater=texture end
    shell.values.gTime=clock
    render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
    render.setBlendMode(render.BlendMode.Opaque)
    render.setCullMode(render.CullMode.None)
    render.mesh(shell)
  end

  if not streamingOcean then
    local sea = ac.findMeshes('nocol_aquarium_water')
    local group = {}
    for _,name in ipairs({'nocol_ocean_kelp?', 'nocol_ocean_seagrass?'}) do
      local plants = ac.findMeshes(name)
      for i=1,#plants do ocean.plant(group,plants:at(i)) end
    end
    for _,name in ipairs({'1ROAD_deck_music?', '1GRAVEL_music_sand_?', 'nocol_mars_bank_?', 'nocol_ocean_terrain?'}) do
      local surfaces=ac.findMeshes(name)
      for i=1,#surfaces do
        if not surfaces:isPhysicsOnlyMesh(i) then ocean.surface(group,surfaces:at(i),name:sub(1,5)~='1ROAD') end
      end
    end
    function script.frameBegin(dt,gameDT)
      ocean.step(gameDT)
      ocean.move(group)
    end
    function script.draw3D()
      ocean.water(sea)
      ocean.draw(group)
    end
  end
end
