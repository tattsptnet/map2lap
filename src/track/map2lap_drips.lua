-- Condensation releases from individual seals, leaving a short expanding ring on the bank.
local sources = JSON.parse(io.load(io.relative('map2lap_drips.json')) or '[]')
local drop = [[
float4 main(PS_IN pin) {
  float2 q = pin.Tex * 2 - 1;
  float r = length(q);
  float glint = exp(-12 * dot(q - float2(.23,.18), q - float2(.23,.18)));
  float rim = smoothstep(.34,.72,r);
  float a = (1-smoothstep(.70,1,r))*(.33 + .47*rim + .58*glint);
  return float4(float3(.45,.94,1.18)+glint, a*gFade);
}
]]
local splash = [[
float4 main(PS_IN pin) {
  float r = length(pin.Tex * 2 - 1);
  float ring = abs(r-.77);
  float a = 1-smoothstep(.035,.105+fwidth(r),ring);
  return float4(.42,.91,1.17,a*gFade);
}
]]
local function quad(shader)
  return {p1=vec3(), p2=vec3(), p3=vec3(), p4=vec3(), shader=shader, async=true, values={gFade=1}}
end
local bead, ripple = quad(drop), quad(splash)
local sim, clock = ac.getSim(), 0

function script.frameBegin(dt, gameDT)
  if not sim.isPaused then clock = clock + gameDT end
end

local function draw(p, x, y, z, ax, ay, az, bx, by, bz, fade)
  p.p1:set(x-ax-bx,y-ay-by,z-az-bz)
  p.p2:set(x+ax-bx,y+ay-by,z+az-bz)
  p.p3:set(x+ax+bx,y+ay+by,z+az+bz)
  p.p4:set(x-ax+bx,y-ay+by,z-az+bz)
  p.values.gFade = fade
  render.shaderedQuad(p)
end

function script.draw3D()
  local camera, active = sim.cameraPosition, false
  for _, s in ipairs(sources) do
    local x,y,z = s[1],s[2],s[3]
    local dx,dz = x-camera.x,z-camera.z
    local d2 = dx*dx+dz*dz
    -- At 85 m the bead is subpixel. Fade it over the last 20 m.
    if d2 < 85*85 then
      local t = (clock+s[6])%s[5]
      local impact = math.sqrt(s[4]/4.905)
      if t < impact+.38 then
        if not active then
          render.setDepthMode(render.DepthMode.ReadOnly)
          render.setBlendMode(render.BlendMode.AlphaBlend)
          render.setCullMode(render.CullMode.None)
          active = true
        end
        local d = math.max(.001,math.sqrt(d2))
        local fade = math.min(1,(85-d)/20)
        if t < impact then
          -- A camera-facing bead with a short streak proportional to falling speed.
          local w = (.022+.00034*d)/d
          draw(bead,x,y+s[4]-4.905*t*t,z,-dz*w,0,dx*w,0,.031+.058*t,0,fade)
        else
          local f = (t-impact)/.38
          local r = .05+.32*f
          draw(ripple,x,y+.015,z,r,r*s[7],0,0,r*s[8],r,fade*(1-f))
        end
      end
    end
  end
end
