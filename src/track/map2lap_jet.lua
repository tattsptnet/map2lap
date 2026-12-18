-- The original pit wall art, with the waveform confined to a strip under the scrolling text.
local shader = [[
float4 main(PS_IN pin) {
  float2 uv = pin.Tex;
  float y = 1 - uv.y;
  float v = y;
  if (y > .14 && y <= .26) v = lerp(.14, .76, (y-.14)/.12);
  else if (y > .26 && y <= .82) v = .82 - abs(frac((y-.26)*9)-.5)*.10;
  float2 pane = float2(uv.x, 1-v);
  float4 bg = lerp(txCyan.Sample(samAnisotropic, pane), txMagenta.Sample(samAnisotropic, pane), gFinish);
  float sweep = abs(uv.x - (.5 - .398*cos(gPhase)));
  float bar = (1-smoothstep(.001, .001+max(fwidth(uv.x),.001), sweep)) * .65;
  bar += .17*saturate(1-sweep/.035);
  bar *= step(.06,y)*step(y,.94);
  float3 colour = bg.rgb * bg.a + bar;
  // The pit wall is backed by the garage. Against open sky give the same grid
  // a tinted backing, keeping the transparent corners and the bright border.
  float alpha = saturate(max(bg.a,.78*smoothstep(.018,.056,bg.a))+bar);
  // Screen coordinates in metres around the text baseline. The jet is 8.71 m wide between tips of the pane.
  float2 p = (uv-float2(.5,.445))*float2(8.71,2.12);
  float aa = max(.004, fwidth(p.x));
  if (gLights >= 0) {
    // Centre AC's six lamps between the turbines with room for the outer rims.
    float lamp = clamp(round(p.x/1.2+2.5),0,5);
    float r = length(p-float2(1.2*(lamp-2.5),0));
    float shell = 1-smoothstep(.49-aa,.49+aa,r);
    float lens = 1-smoothstep(.366-aa,.366+aa,r);
    float3 light = gLights > 6.5 ? float3(.02,1.3,.09) : float3(1.65,.006,.003);
    float lit = step(lamp+1, gLights);
    colour = lerp(colour,float3(.016,.029,.052)+.12*step(.45,r),shell);
    colour += lit*light*(lens+.24*exp(-abs(r-.36)*13));
    alpha = max(alpha,shell);
  } else {
    uint w, h;
    txTitle.GetDimensions(w,h);
    float span = 1.16*w/h;
    float width = gFinish > .5 ? 7.5 : span;
    float pitch = max(8.,width+.84);
    // Leave a gap between copies of the scrolling label. Short race titles hold still.
    float x = p.x;
    if (gScroll > .5 || span > 7.6) x -= gOffset;
    x -= pitch*floor(x/pitch+.5);
    float2 at = float2(x/width,p.y/1.16)+.5;
    float2 dx = float2(ddx(p.x)/width,ddx(p.y)/1.16);
    float2 dy = float2(ddy(p.x)/width,ddy(p.y)/1.16);
    float ink = lerp(txTitle.SampleGrad(samAnisotropic,at,dx,dy).r,
                     txFinish.SampleGrad(samAnisotropic,at,dx,dy).r,gFinish);
    ink *= step(abs(p.x),3.94)*step(abs(at.x-.5),.5)*step(abs(at.y-.5),.5);
    colour = lerp(colour,float3(.87,.95,1.12),ink);
    alpha = max(alpha,ink);
  }
  clip(alpha-.003);
  return pin.ApplyFog(float4(colour/max(alpha,.003)*gWhiteRefPoint,alpha));
}
]]

local function pane(name)
  local file = ac.findMeshes('nocol_music_pitwall_screen_'..name):getTextureSlotFilename(1,'txDiffuse')
  if file:find('::',1,true) then return file end
  return 'track::track::'..file
end

local textures = {txCyan=pane('cyan'), txMagenta=pane('magenta'),
  txTitle=io.relative('map2lap_jet_title.png'), txFinish=io.relative('map2lap_jet_finish.png')}
local boards = {}
local function board(name)
  local mesh = ac.findMeshes('nocol_jet_screen_'..name)
  if mesh:size()==0 then return end
  -- Leave the pit wall artwork in place until the asynchronous draw is ready.
  mesh:setCullMode(render.CullMode.None)
  local draw = {mesh=mesh, transform='original', shader=shader, async=true, textures=textures,
    values={gPhase=0, gOffset=0, gScroll=1, gFinish=0, gLights=-1}}
  boards[#boards+1] = {hover=ac.findNodes('M2L_HOVER_'..name), left=ac.findNodes('M2L_FAN_L_'..name),
    right=ac.findNodes('M2L_FAN_R_'..name), draw=draw}
end
board('start')
board('finish')

-- The grandstand has its own dark backing and waveform trim. Keep the title
-- running through the countdown, green and FINISH, independently of the jets.
local stand, standReady
local platform = ac.findNodes('M2L_GRANDSTAND')
local panel = ac.findMeshes('nocol_music_stand_title')
if panel:size() > 0 then
  stand = {mesh=panel, transform='original', async=true,
    textures={txTitle=textures.txTitle}, values={gOffset=0}, shader=[[
float4 main(PS_IN pin) {
  uint w, h;
  txTitle.GetDimensions(w,h);
  // A 7.5 × 1.52 m panel. Repeat with a gap, preserving the lettering's aspect ratio.
  float width = 1.52*w/h;
  float x = 7.5*(pin.Tex.x-.5) - gOffset;
  float pitch = max(7.5,width+.84);
  x -= pitch*floor(x/pitch+.5);
  float2 at = float2(x/width+.5,pin.Tex.y);
  float2 uv = pin.Tex*float2(7.5/width,1);
  float ink = txTitle.SampleGrad(samAnisotropic,at,ddx(uv),ddy(uv)).r * step(abs(x),.5*width);
  clip(ink-.003);
  return pin.ApplyFog(float4(float3(.87,.95,1.12)*gWhiteRefPoint,ink));
}
]]}
end

local sim = ac.getSim()
local shaft = vec3(0,0,1)
local elapsed = 0
local green = 7
local lamps = {}
for i=1,6 do lamps[i]=ac.findMeshes('KS_START_LIGHT_'..(i-1)) end
ac.onSessionStart(function() elapsed=0 end)

local function finalLap()
  local session = ac.getSession(sim.currentSessionIndex)
  if not session or session.laps <= 0 then return sim.leaderLastLap end
  -- The live count advances as the leader crosses the line, even when the
  -- session leaderboard still shows zero. Keep FINISH for trailing drivers.
  return sim.leaderLapCount >= session.laps-1
end

local function display()
  if sim.raceSessionType ~= ac.SessionType.Race then return -1, true end
  if sim.isInMainMenu then return -1, false end
  -- AC releases the grid on the soundtrack cue. Use session time so a pause
  -- doesn't consume any of the five seconds of green.
  if sim.timeToSessionStart <= 0 then
    if not sim.isSessionStarted then return -1, false end
    if sim.currentSessionTime < 5000 then return green, false end
    return -1, true, #boards==1 and finalLap()
  end
  -- AC varies both the spacing and the hold. Its track lamps light in index
  -- order, so the last lit lens gives the count even if we missed a frame.
  for i=6,1,-1 do
    local colour = lamps[i]:getMaterialPropertyValue(1, 'ksEmissive')
    if colour and colour.x > 0 then return i, false end
  end
  return -1, false
end

function script.frameBegin(dt,gameDT)
  if not sim.isPaused and gameDT > 0 then elapsed=elapsed+gameDT end
  if stand then stand.values.gOffset = -elapsed*2 end
  -- The whole grandstand rises just over half a metre in four seconds.
  -- Older tracks have the scrolling panel without a movable parent.
  if platform:size() > 0 then
    platform:setPosition(vec3(0, .28*math.sin((elapsed%8)*math.pi*.25), 0))
  end
  local signal, scroll, final = display()
  for i,b in ipairs(boards) do
    local finish = i==2 or final
    local phase = (elapsed%4)*math.pi*.5 + (i-1)*1.24
    local v = b.draw.values
    v.gPhase, v.gFinish = phase, finish and 1 or 0
    v.gLights = finish and -1 or signal
    v.gScroll = (finish or scroll) and 1 or 0
    v.gOffset = -elapsed*2
    -- One revolution per second in opposite directions, a four-second heave about the panel centre.
    b.left:setRotation(shaft, -4*phase)
    b.right:setRotation(shaft, 4*phase)
    b.hover:setRotation(shaft,.0105*math.sin(phase+1.15))
    b.hover:setPosition(vec3(.034*math.sin(2*phase),6.47+.163*math.sin(phase)+.022*math.sin(2*phase+.45),0))
  end
end

function script.draw3D()
  render.setDepthMode(render.DepthMode.ReadOnly)
  render.setBlendMode(render.BlendMode.AlphaBlend)
  -- CSP's mesh pass calls the rear of this +Z-facing KN5 quad the front.
  -- Culling Back shows the writing mirrored from the runout and hides it on approach.
  render.setCullMode(render.CullMode.Front)
  if stand and render.mesh(stand) and not standReady then
    panel:setVisible(false)
    standReady = true
  end
  for _,b in ipairs(boards) do
    if render.mesh(b.draw) and not b.ready then
      b.draw.mesh:setVisible(false)
      b.ready = true
    end
  end
end
