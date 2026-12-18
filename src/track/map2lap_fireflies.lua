-- Small swarms stay with the undergrowth even when the camera turns or stops.
local sim = ac.getSim()
local swarms = {}
local data = io.load(io.relative('map2lap_fireflies.csv')) or ''
for x,y,z in data:gmatch('([^,%s]+),([^,%s]+),([^,%s]+)') do
  swarms[#swarms+1] = vec3(tonumber(x),tonumber(y),tonumber(z))
end

local glow = {
  p1=vec3(), p2=vec3(), p3=vec3(), p4=vec3(), async=true, values={gPulse=0},
  shader=[[
float4 main(PS_IN pin) {
  float2 q = pin.Tex*2-1;
  float r = dot(q,q);
  float core = exp(-48*r);
  float alpha = (core+.32*exp(-5*r))*gPulse;
  return float4(lerp(float3(.46,1.3,.12),float3(2.4,2.1,.55),core)*gWhiteRefPoint,saturate(alpha));
}
]]}
local time = 0
function script.frameBegin(dt,gameDT)
  time = time+gameDT
end

local function corner(p,x,y,z,a,b)
  local s,u = sim.cameraSide,sim.cameraUp
  p.x,p.y,p.z = x+a*s.x+b*u.x,y+a*s.y+b*u.y,z+a*s.z+b*u.z
end

function script.draw3D()
  local camera = sim.cameraPosition
  render.setDepthMode(render.DepthMode.ReadOnly)
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setCullMode(render.CullMode.None)
  for i,p in ipairs(swarms) do
    local d2 = (p.x-camera.x)^2+(p.y-camera.y)^2+(p.z-camera.z)^2
    -- Beyond 60 m a firefly is smaller than a pixel. Fade before that limit.
    if d2 < 3600 then
      local d = math.sqrt(d2)
      local r = .085+.002*d
      for j=1,7 do
        local phase = i*1.72+j*2.4
        local x = p.x+1.6*math.sin(phase+.62*time)
        local y = p.y+2.7+1.25*math.sin(phase*3+.87*time)
        local z = p.z+1.8*math.cos(phase*2+.39*time)
        glow.values.gPulse = (.58+.42*math.sin(phase+time*(1.3+.16*j)))*math.min(1,(60-d)/18)
        corner(glow.p1,x,y,z,-r,-r)
        corner(glow.p2,x,y,z,-r,r)
        corner(glow.p3,x,y,z,r,r)
        corner(glow.p4,x,y,z,r,-r)
        render.shaderedQuad(glow)
      end
    end
  end
end
