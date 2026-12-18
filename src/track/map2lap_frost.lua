-- Indirect sky light on exposed snow and scattered light in the ice. Keep the
-- original depth, headlights and blue pools from the recessed ceiling lights.
local frost = [[
float4 main(PS_IN pin) {
  float3 n = normalize(pin.NormalW);
  float3 v = normalize(pin.PosC);
  float3 p = pin.PosC+gCameraPosition;
  float3 base = txBase.Sample(samAnisotropic,pin.Tex).rgb;
  float edge = 1-saturate(abs(dot(n,v)));
  float sun = saturate(dot(n,float3(.49,.74,-.46)));
  float relief = saturate(base.g*.8+base.b*.35);
  float3 reflected = reflect(v,n);
  float wave = .5+.5*sin(p.z*.029+p.x*.018+p.y*.074+gTime*.26);
  float3 sky = lerp(float3(.29,.44,.95),float3(.12,.79,.84),wave);
  float3 light;
  #ifdef SNOW
    // Keep detail in shaded rock faces and separate overlapping ridges at distance.
    float3 powder = base*base*float3(.67,.81,1);
    light = (.045+.20*sun)*powder + .024*sky*relief;
    light += float3(.027,.059,.13)*smoothstep(65.,510.,length(pin.PosC));
  #else
    // A soft rim, bands of transmitted blue along the seams and a white
    // snow crust on upward-facing shelves. Nothing moves with the camera.
    float through = smoothstep(.16,.83,relief);
    float ribbon = sin(11*base.g+3*base.r+p.y*.32+.5*wave);
    float cracks = smoothstep(.7,1.,ribbon)*through;
    float glint = pow(saturate(dot(reflected,float3(.31,.89,-.33))),16);
    float3 core = float3(.06,.48,.89)*through*through;
    light = core*(.14+.26*sun)+sky*(.035+.15*edge*edge)*through;
    light += float3(.15,.83,1)*cracks*(.075+.085*wave);
    light += float3(.55,.82,1)*(.13*glint+.30*smoothstep(.55,.97,n.y)*(.24+.76*relief));
  #endif
  return float4(light*gWhiteRefPoint*(1-saturate(pin.Fog)),1);
}
]]
local function collect()
  local parts = {}
  local meshes = ac.findMeshes('?')
  for i=1,#meshes do
    local name = meshes:name(i)
    local snow = name:match('^nocol_ice_terrain') or name:match('^nocol_mars_bank_') or name:match('^1GRAVEL_music_sand_')
    if (snow or name:match('^nocol_ice_') or name:match('^nocol_glacier_')) and not meshes:isPhysicsOnlyMesh(i) then
      local mesh = meshes:at(i)
      local base = mesh:getTextureSlotFilename(1,'txDiffuse')
      if base and base~='' and not base:find('music_light.png',1,true) then
        if not base:find('::',1,true) then base='track::track::'..base end
        local lo,hi = mesh:getStaticAABB()
        parts[#parts+1] = {centre=(lo+hi)*.5,radius=(hi-lo):length()*.5,
          pass={mesh=mesh,transform='original',async=true,shader=frost,defines={SNOW=snow~=nil},
            textures={txBase=base},values={gTime=0}}}
      end
    end
  end
  return parts
end

local parts,clock = nil,0
local radar,vents=ac.findNodes('M2L_RADAR_?'),ac.findNodes('M2L_PLUME_?')
local axis=vec3(0,1,0)
function script.frameBegin(dt,gameDT)
  clock=clock+gameDT
  -- A slow scan above the station and wind turning the ice spray.
  radar:setRotation(axis,clock*.28)
  vents:setRotation(axis,clock*.28)
end
function script.draw3D()
  local hour = ac.getSim().timeHours
  if hour>=6 and hour<20 then return end
  if not parts then parts=collect() end
  render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
  render.setBlendMode(render.BlendMode.BlendAdd)
  for _,part in ipairs(parts) do
    local pass = part.pass
    if pass.mesh:isVisible() and render.isVisible(part.centre,part.radius,false) then
      render.setCullMode(pass.mesh:cullMode())
      pass.values.gTime = clock
      render.mesh(pass)
    end
  end
end
