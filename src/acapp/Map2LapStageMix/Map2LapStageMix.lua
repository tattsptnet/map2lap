-- Only CSP apps can adjust the live mix. The track player owns the music level.
local track = ac.getTrackID()
local live = track:match('^map2lap_music_live_')
-- The live sky mapping also carries its transform. Read the compact
-- soundtrack signal directly so the HUD sees the same level as the road.
local meter = ac.connect(live and {ac.StructItem.key('Map2LapLiveRoad'),
  energy=ac.StructItem.float(), bass=ac.StructItem.float(), remaining=ac.StructItem.float(), active=ac.StructItem.boolean()}
  or {ac.StructItem.key('Map2LapSpaceEnergy'), energy=ac.StructItem.float(), active=ac.StructItem.boolean()},
  false, ac.SharedNamespace.TrackScript)

local phase = 0
local labels = {[0]='—', 'LOW', 'MID', 'HIGH'}
local colours
local radio = live and ac.connect({ac.StructItem.key('Map2LapRadio'),
  station=ac.StructItem.string(64), data=ac.StructItem.string(512)}, false, ac.SharedNamespace.TrackScript)
local expanded, previous, title, source, extras
local function radioDetails(origin, data)
  if data ~= previous then
    previous = data
    local rate, name, tags = data:match('^([^|]*)|([^|]*)|(.*)$')
    local fields = {}
    for key, value in ((tags or '')..';'):gmatch("([%w_%-]+)='(.-)';") do
      if value ~= '' then fields[key:lower()] = value end
    end
    source = name and name ~= '' and name or radio.station
    if tonumber(rate) then source = source..'  ·  '..rate..' kbps' end
    title = fields.streamtitle
    if not title then title = data == '' and 'Connecting…' or 'No StreamTitle' end
    -- A missing marker says nothing about whether an ad is playing.
    extras = 'Duration  '..(fields.duration or fields.streamduration or '—')..
      '      Ad  '..(fields.ad or fields.isad or fields.advertisement or '—')
  end
  local function line(text, size, y, height, colour)
    ui.dwriteDrawTextClipped(text, size, origin+vec2(12,y), origin+vec2(258,y+height),
      ui.Alignment.Start, ui.Alignment.Start, true, colour)
  end
  ui.dwriteDrawText(string.format('BASS  %.0f%%', meter.active and meter.bass*100 or 0), 13, origin+vec2(182,11), colours[1])
  line(source, 14, 54, 19, colours[1])
  line(title, 15, 76, 40, rgbm(.94,.96,1,1))
  line(extras, 13, 120, 19, rgbm(.72,.79,.92,1))
end

function script.windowEnergy()
  colours = colours or {[0]=rgbm(.5,.55,.65,1), rgbm(.22,.85,1,1), rgbm(.73,.58,1,1), rgbm(1,.27,.68,1)}
  local e = meter.active and meter.energy or 0
  -- Leave a margin around each third so the label holds through small level changes.
  if not meter.active then phase = 0
  elseif e >= .71 or phase == 3 and e > .63 then phase = 3
  elseif e <= .29 or phase == 1 and e < .37 then phase = 1
  else phase = 2 end
  local colour = colours[phase]
  local origin = ui.getCursor()
  local show = radio and radio.station ~= ''
  if show ~= expanded then
    expanded = show
    local size = show and vec2(270,166) or vec2(170,78)
    if ac.setWindowSizeConstraints then ac.setWindowSizeConstraints('energy',size,size) end
  end
  ui.drawRectFilled(origin, origin+(show and vec2(270,144) or vec2(170,56)), rgbm(.025,.038,.085,.87), 6)
  ui.dwriteDrawText('ENERGY', 14, origin+vec2(12,10), rgbm(.84,.9,1,1))
  ui.dwriteDrawText(labels[phase], 18, origin+vec2(110,6), colour)
  for i=0,17 do
    local x = 13+8*i
    ui.drawRectFilled(origin+vec2(x,36), origin+vec2(x+6,44), e*18>i+.5 and colour or rgbm(.19,.22,.33,1), 1)
  end
  if show then radioDetails(origin, radio.data) end
end

-- A published song track has another name and no music: it gets the lighting below, never the mix.
local song = track:match('^map2lap_music_')
if not song and not io.fileExists(ac.getFolder(ac.FolderID.CurrentTrack)..'/extension/map2lap_steadylight.lua') then return end

-- A small night lift before tone mapping leaves the driver's exposure alone.
-- Match the two-hour dawn and dusk of the song sky.
local function stageLighting(hour)
  if not ac.setColorCorrection then return end
  local t = math.max(0, math.min(1, (hour-6)/2, (20-hour)/2))
  local day = t*t*(3-2*t)
  ac.setColorCorrection(false):brightness(1.15*(1-day)+.84*day)
end

-- Far from the static grid, CSP's adaptive near plane can jump to 5 m
-- and cut through the road. Keep the normal driving range for live tracks.
if live and ac.overrideCameraClipPlanes then
  ac.overrideCameraClipPlanes(.1, nil)
  ac.onRelease(function() ac.overrideCameraClipPlanes(nil, nil) end)
end
local mix = ac.connect({ac.StructItem.key('Map2LapStageMix'),
  musicVolume=ac.StructItem.float(), gameGain=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)

local gameGain = song and ac.INIConfig.raceConfig():get('MAP2LAP_AUDIO', 'GAME_GAIN', 0.5)
if song then ac.onAudioVolumeCalculation(function ()
  -- Restore game volume progressively when the in-car music channel is muted.
  local volume = ac.getAudioVolume('map2lap/Stage music', -1, 1)
  mix.gameGain = 1 - (1 - gameGain) * math.min(1, volume / 0.65)
  return mix.gameGain
end) end

local lightsSet = false
function script.update(dt)
  local sim = ac.getSim()
  stageLighting(sim.timeHours)
  if sim.isReplayActive then return end
  local night = sim.timeHours >= 20 or sim.timeHours < 6
  if not sim.isSessionStarted or sim.isInMainMenu or not night then
    lightsSet = false
  elseif not lightsSet then
    ac.setHeadlights(true)
    lightsSet = true
  end
end
