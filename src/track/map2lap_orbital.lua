-- Bearings are local to the banked deck. Live pieces own their references.
local orbital = {}
do
  local shaft, vertical = vec3(0,0,1), vec3(0,1,0)
  local elapsed, angle, phase, level, emission = 0,0,0,0,1
  local mirrors, nextShot, shot, selected = {},0,nil,nil
  local shader = [[
    float4 main(PS_IN pin) {
      // The song sky is drawn in Lua after the opaque scene. GeometryShot
      // cannot see it, so sample its panorama along the reflected view ray.
      float3 view = normalize(pin.PosC);
      float3 ray = reflect(view, gNormal);
      float2 skyUV = float2(.5+atan2(-ray.z,-ray.x)/6.2831853, .5-asin(clamp(ray.y,-1.,1.))/3.1415927);
      float3 haze = txNebula.Sample(samAnisotropic,skyUV).rgb;
      float3 sky = pow(haze,2.2)*1.6;
      float rim = pow(1.-saturate(-dot(view,gNormal)),4.);
      float3 gold = lerp(float3(1.,.79,.47),float3(1.,.95,.87),rim);
      float3 colour = sky;
      if (gMix > 0.) {
        // Use the actual capture axes, including camera handedness. A single
        // projection spans every facet, even between two camera updates.
        float3 p = pin.PosC + (gCameraPosition-gCapture);
        float2 uv = .5 + float2(dot(p,gRight),-dot(p,gUp))/max(.001,dot(p,gForward));
        float border = .5-max(abs(uv.x-.5),abs(uv.y-.5));
        float4 image = txMirror.SampleLevel(samAnisotropic,saturate(uv),0);
        float z = txDepth.SampleLevel(samAnisotropic,saturate(uv),0).r;
        float metres = abs(gDepth.y)/max(1e-6,abs(z-gDepth.x));
        // Let the distant road dissolve into space before the far plane.
        float coverage = image.a*smoothstep(0.,.025,border)*(1.-smoothstep(gFade,gFade+180.,metres));
        colour = lerp(sky,pow(saturate(image.rgb),1.8),coverage*gMix);
      }
      return float4((colour+.009+.04*rim)*gold*gWhiteRefPoint,1);
    }
  ]]

  local function openLegacyFrame(bearing)
    -- Older KN5s have two solid lids 35 and 100 mm behind the glass. Each
    -- lid has its own six vertices per facet, separate from the side walls.
    local frame=bearing:findMeshes('nocol_orbital_mirror')
    local buffer=frame:getVertices()
    if not buffer then return end
    local lids={}
    for i=0,buffer:size()-1 do
      local v=buffer.raw[i]
      if v.normal.z>.9999 and (math.abs(v.pos.z+.035)<.0001 or math.abs(v.pos.z+.1)<.0001) then
        lids[#lids+1]=i
      end
    end
    if #lids~=2*19*6 then return end
    -- CSP keeps the index buffer. Collapse just the two sets of cap triangles.
    for _,i in ipairs(lids) do
      local p=buffer.raw[i].pos
      p.x,p.y,p.z=0,0,-1
    end
    frame:alterVertices(buffer)
  end

  local function repairExhaust(mesh)
    -- Older freighters stacked two light discs on each steel end plate.
    -- Recognise their eight 48-sided caps, leaving the new open shell alone.
    local buffer=mesh:getVertices()
    if not buffer then return end
    local count=0
    for i=0,buffer:size()-1 do
      local v=buffer.raw[i]
      if v.pos.z>27.05 and v.normal.z>.9999 then count=count+1 end
    end
    if count~=2*4*48 then return end
    for i=0,buffer:size()-1 do
      local v=buffer.raw[i]
      local p,uv=v.pos,v.uv
      if p.z>27.05 then
        if uv.x>.5 then
          -- Collapse the smaller inner cylinder, including both caps.
          p.x,p.y,p.z=0,0,27
        else
          -- Keep the outer tube attached at 27 m. Give its front a metre
          -- of clearance from the steel and sample the radial lens tile.
          p.z=28
          if v.normal.z>.9999 then uv.x,uv.y=uv.x+.5,uv.y-.25 end
        end
      end
    end
    mesh:alterVertices(buffer)
  end

  local function optics(root,id)
    local nodes=root and root:findNodes('M2L_MIRROR_?') or ac.findNodes('M2L_MIRROR_?')
    local set={mirrors=nodes, wheel=root and root:findNodes('M2L_WHEEL_?') or ac.findNodes('M2L_WHEEL_?')}
    for i=1,#nodes do
      local bearing=nodes:at(i)
      if not root then openLegacyFrame(bearing) end
      local sky=id and id>0 and 'live_'..id..'_nebula.jpg' or 'map2lap_nebula.jpg'
      local face={bearing=bearing,mesh=bearing:findMeshes('nocol_orbital_mirror_face'),
        transform='original',async=true,shader=shader,
        textures={txNebula=io.relative(sky),txMirror=false,txDepth=false},
        values={gMix=0,gFade=0,gDepth=vec2(0,0),gCapture=vertical,gRight=vertical,gUp=vertical,gForward=shaft}}
      mirrors[face]=set
    end
    return set
  end

  local function nearest(eye)
    -- At 220 m the mirror spans six degrees. Keep the sky reflection on
    -- every visible instrument and budget one camera for nearby geometry.
    local best,distance=nil,220*220
    for face in pairs(mirrors) do
      local m=face.bearing:getWorldTransformationRaw()
      local delta=eye-m.position
      local depth=delta:dot(m.look)
      face.visible=depth>0 and render.isVisible(m.position,12,false)
      if face.visible then
        face.values.gNormal=m.look:clone():normalize()
        local d=delta:lengthSquared()
        if d<distance and depth>3 then best,distance=face,d end
      end
    end
    return best,math.sqrt(distance)
  end

  local function capture(face,eye)
    if not shot then
      local scene=ac.findNodes('trackRoot:yes'):append(ac.findNodes('carsRoot:yes'))
      shot=ac.GeometryShot(scene,vec2(512,512),1,true)
      shot:setClearColor(rgbm(0,0,0,0))
      shot:setOpaqueAlphaFix(true)
    end
    local m=face.bearing:getWorldTransformationRaw()
    local normal,up,side=face.values.gNormal,m.up:clone():normalize(),m.side:clone():normalize()
    local delta=eye-m.position
    local depth=delta:dot(normal)
    local reflected=eye-normal*(2*depth)
    local half=12+math.max(math.abs(delta:dot(side)),math.abs(delta:dot(up)))
    -- Clip just beyond the frame and stop inside the 750 m sky box margin.
    shot:setClippingPlanes(depth+.45,depth+700)
    shot:update(reflected,normal,up,math.deg(2*math.atan(half/depth)))
    local view,proj=shot:viewMatrix(),shot:projectionMatrix()
    local x,y,z=view:transformVector(vec3(1,0,0)),view:transformVector(vertical),view:transformVector(shaft)
    local v=face.values
    v.gRight=vec3(x.x,y.x,z.x)*(.5*proj.row1.x)
    v.gUp=vec3(x.y,y.y,z.y)*(.5*proj.row2.y)
    v.gForward=vec3(x.z,y.z,z.z)*proj.row3.w
    -- Perspective depth is A+B/d, also with a reversed depth buffer.
    v.gDepth=vec2(proj.row3.z/proj.row3.w,proj.row4.z)
    v.gCapture,v.gFade=reflected,depth+520
    face.textures.txMirror,face.textures.txDepth=shot,shot:depth()
    selected,nextShot=face,elapsed+1/30
  end

  function script.draw3D()
    if not next(mirrors) then return end
    local eye=sim.cameraPosition
    local closest,distance=nearest(eye)
    if not closest or not ac.GeometryShot then selected=nil
    elseif selected~=closest or elapsed>=nextShot then capture(closest,eye) end
    render.setDepthMode(render.DepthMode.LessEqual)
    render.setBlendMode(render.BlendMode.Opaque)
    render.setCullMode(render.CullMode.None)
    for face in pairs(mirrors) do
      if face.visible then
        -- Crossfade over the last 60 m instead of switching from gold to a live image.
        local t=math.min(1,(220-distance)/60)
        face.values.gMix=face==selected and t*t*(3-2*t) or 0
        if render.mesh(face) and not face.ready then
          face.mesh:setVisible(false)
          face.ready=true
        end
      end
    end
  end

  function orbital.release()
    for face in pairs(mirrors) do
      if face.ready then face.mesh:setVisible(true) end
    end
    if shot then shot:dispose(); shot=nil end
    selected=nil
  end

  function orbital.step(dt,energy)
    elapsed=elapsed+dt
    level=energy
    -- About a minute per revolution at rest. The wheel never reverses on a beat.
    angle=(angle+dt*(.10+.16*level))%(math.pi*2)
    phase=(phase+dt*(.45+.65*level))%1
    -- In linear colour space, limit the daylight lift to under three stops
    -- so the blue ring stays distinct from the white core.
    if sim.isLinearColorSpaceActive then
      local t=math.max(0,math.min(1,(sim.timeHours-6)/2,(20-sim.timeHours)/2))
      emission=1+5*t*t*(3-2*t)*(1-(sim.lightSuggestion or 0))
    end
  end

  local function move(set)
    if set.wheel then set.wheel:setRotation(shaft,angle) end
    if set.mirrors then set.mirrors:setRotation(vertical,.065*math.sin(elapsed*.31)) end
    if set.plasma then
      local gain=2.6*emission
      set.plasma:setMaterialProperty('ksEmissive',rgb(gain,gain,gain))
    end
    for i=0,2 do
      if set[i] then
        local gain=emission*(1.1+level+(.4+level)*(.5+.5*math.cos(2*math.pi*(phase-i/3)))^3)
        set[i]:setMaterialProperty('ksEmissive',rgb(gain,gain,gain))
      end
    end
  end

  if streamingOrbital then
    function orbital.mount(piece,ref,name,index)
      local set
      if name=='orb_cradle' then
        local lights=ref:findMeshes('nocol_orbital_pulse_0')
        lights:ensureUniqueMaterials()
        set={[index]=lights}
      elseif name=='orb_carrier' then
        set={plasma=ref:findMeshes('nocol_orbital_carrier_lit')}
      elseif name=='orb_mirror' or name=='orb_wheel' then
        set=optics(ref,piece.plan.id)
      else return end
      piece.orbital=piece.orbital or {}
      table.insert(piece.orbital,set)
    end
    function orbital.move(piece)
      for _,set in ipairs(piece.orbital) do move(set) end
    end
    function orbital.remove(piece)
      for _,set in ipairs(piece.orbital) do
        for face,owner in pairs(mirrors) do
          if owner==set then
            if selected==face then selected=nil end
            mirrors[face]=nil
          end
        end
      end
    end
  else
    local meter=ac.connect({ac.StructItem.key('Map2LapSpaceEnergy'),
      energy=ac.StructItem.float(),active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
    local set=optics()
    local exhausts=ac.findMeshes('nocol_orbital_carrier_lit')
    set.plasma=exhausts
    for i=1,#exhausts do repairExhaust(exhausts:at(i)) end
    if #exhausts>0 and io.fileExists and io.fileExists(io.relative('map2lap_plasma.png')) then
      exhausts:ensureUniqueMaterials()
      exhausts:setMaterialTexture('txDiffuse',io.relative('map2lap_plasma.png'))
    end
    for i=0,2 do set[i]=ac.findMeshes('nocol_orbital_pulse_'..i) end
    function script.frameBegin(dt,gameDT)
      if gameDT<=0 or sim.isPaused then return end
      orbital.step(gameDT,meter.active and meter.energy or 0)
      move(set)
    end
    ac.onRelease(orbital.release)
  end
end
