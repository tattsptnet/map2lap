-- Desert runs alone on an installed track. Live stages prepend it to the streaming
-- script so a released piece takes its bearings and particle sources with it.
local oil = {pieces={}, time=0}
do
  local shaft = vec3(0,0,1)
  local function bearing(root, name)
    if root then return root:findNodes(name) end
    return ac.findNodes(name)
  end

  function oil.mount(piece, role, x,y,z, phase, root)
    local site = {x=x,y=y,z=z,phase=phase,role=role}
    if role=='pump' then
      local suffix = root and '0' or tostring(phase)
      site.beam = bearing(root,'M2L_BEAM_'..suffix)
      site.crank = bearing(root,'M2L_CRANK_'..suffix)
      site.link = bearing(root,'M2L_LINK_'..suffix)
    end
    piece.desert = piece.desert or {}
    table.insert(piece.desert,site)
  end

  function oil.move(piece)
    if not piece.desert then return end
    for _,p in ipairs(piece.desert) do
      if p.beam then
        local angle = oil.time*.86+p.phase*2.39
        -- Circle intersection: 0.95 m eccentric, 3.2 m beam arm, fixed 3.4 m rod.
        local x,y = -4.15+.95*math.cos(angle), 2.3+.95*math.sin(angle)
        local d = math.sqrt(x*x+(y-5.7)^2)
        local b = math.atan2(5.7-y,-x)-math.acos((d*d+3.2^2-3.4^2)/(6.4*d))
        p.beam:setRotation(shaft,b)
        p.crank:setRotation(shaft,angle)
        p.link:setPosition(vec3(x,y,0))
        p.link:setRotation(shaft,math.atan2(x+3.2*math.cos(b),5.7-y-3.2*math.sin(b)))
      end
    end
  end

  local quad = {p1=vec3(),p2=vec3(),p3=vec3(),p4=vec3(),async=true,
    values={gAge=0,gKind=0,gOpacity=0}, shader=[[
float hashDust(float2 i) {
  float3 q=frac(i.xyx*float3(.1031,.1030,.0973));
  q+=dot(q,q.yzx+33.33);
  return frac((q.x+q.y)*q.z);
}
float dustNoise(float2 p) {
  float2 i=floor(p), f=frac(p);
  f=f*f*(3-2*f);
  float4 v=float4(hashDust(i),hashDust(i+float2(1,0)),hashDust(i+float2(0,1)),hashDust(i+1));
  return lerp(lerp(v.x,v.y,f.x),lerp(v.z,v.w,f.x),f.y);
}
float4 main(PS_IN pin) {
  float2 q=pin.Tex*2-1;
  float2 uv=q*3+float2(-gAge*.9,gAge*1.7);
  uv+=float2(.33,-.74)*dustNoise(uv*.78);
  float n=.58*dustNoise(uv)+.29*dustNoise(uv*2.61)+.13*dustNoise(uv*5.7);
  float a=saturate(1-dot(q,q));
  float3 colour=gKind<.5 ? float3(.78,.46,.21) : float3(.065,.049,.043);
  if(gKind>1.5) {
    float heat=saturate(a*1.6+n-.83);
    colour=lerp(float3(2.4,.15,.012),float3(6,2.4,.28),heat*heat);
    a*=smoothstep(.15,.55,heat);
  } else a*=a*n;
  return float4(colour*gWhiteRefPoint,a*gOpacity);
}
]]}
  local function corner(p,x,y,z,w,h)
    local side,up=sim.cameraSide,sim.cameraUp
    p.x,p.y,p.z=x+w*side.x+h*up.x,y+w*side.y+h*up.y,z+w*side.z+h*up.z
  end
  local function draw(x,y,z,w,h,t,kind,opacity)
    corner(quad.p1,x,y,z,-w,-h)
    corner(quad.p2,x,y,z,-w,h)
    corner(quad.p3,x,y,z,w,h)
    corner(quad.p4,x,y,z,w,-h)
    quad.values.gAge,quad.values.gKind,quad.values.gOpacity=t,kind,opacity
    render.shaderedQuad(quad)
  end
  local function plume(p,camera)
    local x,y,z=p.x,p.y,p.z
    local d2=(x-camera.x)^2+(y-camera.y)^2+(z-camera.z)^2
    local t=oil.time+p.phase
    if p.role=='sand' and d2<180^2 then
      local w=(t*.22)%1
      draw(x+8*w-4,y+.85,z+2*w,7,1.35,t,0,.42*math.sin(w*math.pi)*(1-d2/180^2))
    elseif p.role=='flare' and d2<600^2 then
      local fade=math.min(1,(600-math.sqrt(d2))/100)
      for j=0,5 do
        local u=(t*.18+j/6)%1
        draw(x+12*u*u,y+3+24*u,z+3*u,2+9*u,4+8*u,t+j,1,fade*.9*(1-u))
      end
      draw(x+.23,y+1.65,z,1.65,2.7+.42*math.sin(t*7),t*3,2,fade)
    end
  end
  function script.draw3D()
    render.setDepthMode(render.DepthMode.ReadOnly)
    render.setBlendMode(render.BlendMode.AlphaBlend)
    render.setCullMode(render.CullMode.None)
    for _,piece in pairs(oil.pieces) do
      if piece.desert then
        for _,p in ipairs(piece.desert) do plume(p,sim.cameraPosition) end
      end
    end
  end
  if not io.load(io.relative('live.txt')) then
    local field={}
    oil.pieces[1]=field
    local data=io.load(io.relative('map2lap_desert.csv')) or ''
    for role,num,x,y,z in data:gmatch('(%a+),(%d+),([^,]+),([^,]+),([^,%s]+)') do
      oil.mount(field,role,tonumber(x),tonumber(y),tonumber(z),tonumber(num))
    end
    function script.frameBegin(dt,gameDT)
      oil.time=oil.time+gameDT
      oil.move(field)
    end
  end
end
