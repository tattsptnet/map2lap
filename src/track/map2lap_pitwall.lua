-- Overlay the moving scan heads and the travelling pulse on the static KN5 artwork.
local shader = [[
float4 main(PS_IN pin) {
  float2 uv = pin.Tex;
  float x = uv.x - gCursor;
  float aa = max(fwidth(uv.x), .0008);
  float core = 1. - smoothstep(.0012, .0012 + aa, abs(x));
  float trail = saturate(1. - abs(x) / .037);
  float vertical = smoothstep(.04, .07, uv.y) * (1. - smoothstep(.93, .96, uv.y));
  // Tiny breaks in the scan line leave the persistent waveform legible.
  float slots = smoothstep(.05, .13, frac(uv.y * 5. + .11));
  float alpha = vertical * (.62 * core * slots + .14 * trail * trail);
  clip(alpha - .003);
  return pin.ApplyFog(float4(lerp(gTint, float3(1.45, 1.45, 1.45), .52 * core), alpha));
}
]]
local screens = {}
local function screen(colour, tint, direction)
  local mesh = ac.findMeshes('nocol_music_pitwall_screen_' .. colour)
  if mesh:size() == 0 then return end
  mesh:setCullMode(render.CullMode.None)
  mesh:setDepthMode(render.DepthMode.ReadOnly)
  screens[#screens+1] = {mesh=mesh, tint=tint, direction=direction, emission=rgb(0,0,0),
    draw={mesh=mesh, async=true, transform='original', shader=shader, values={gTint=tint, gCursor=.5}}}
end
screen('cyan', rgb(.18,1.,1.16), -1)
screen('magenta', rgb(1.12,.29,.80), 1)
local arrows
local lane = ac.findMeshes('nocol_music_garage_arrows')
if lane:size() > 0 then
  arrows = {mesh=lane, async=true, transform='original', values={gTravel=0}, shader=[[
float4 main(PS_IN pin) {
  // U increases from entry to exit. Eight 6.4 m arrow spacings per wave,
  // with a short tail so the next arrow rises while the last one fades.
  float delta = 51.2*(frac((gTravel-pin.Tex.x)/51.2+.5)-.5);
  float gain = 1.-smoothstep(0.,delta < 0. ? 5. : 10.,abs(delta));
  clip(gain-.003);
  // Even under night exposure the peak must beat the underlying yellow paint.
  float3 peak = float3(1.7,1.32,.19)*max(3.,gWhiteRefPoint);
  return pin.ApplyFog(float4(peak,gain));
}
]]}
end
local phase = 0

function script.frameBegin(dt, gameDT)
  if gameDT <= 0 or ac.getSim().isPaused then return end
  phase = (phase + gameDT / 4) % 1
  -- Two passes per four-second scanner cycle, one arrow every quarter second.
  if arrows then arrows.values.gTravel = phase*102.4 end
  local t = 2 * math.pi * phase
  for _, s in ipairs(screens) do
    s.draw.values.gCursor = .5 + s.direction * .398 * math.cos(t)
    -- Low-amplitude luminance change on the projected data; the concrete has its own materials.
    local gain = .87 + s.direction * (.045 * math.sin(3*t) + .023 * math.sin(7*t))
    s.emission:setScaled(s.tint, gain)
    s.mesh:setMaterialProperty('ksEmissive', s.emission)
  end
end

function script.draw3D()
  render.setDepthMode(render.DepthMode.ReadOnly)
  render.setCullMode(render.CullMode.None)
  render.setBlendMode(render.BlendMode.AlphaBlend)
  for _, s in ipairs(screens) do render.mesh(s.draw) end
  if arrows then render.mesh(arrows) end
end
