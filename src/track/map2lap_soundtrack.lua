-- Route practice crosses the timing plane inside the pits. Cue the song when
-- the player joins the road, independently of the traffic simulation.
local route = ac.findNodes('AC_AB_FINISH_L'):size() > 0
local leavingPits = false
local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
clock.position, clock.song, clock.active = 0, 0, false
local filename = io.relative('map2lap_song.ogg')
local mix = ac.connect({ac.StructItem.key('Map2LapStageMix'),
  musicVolume=ac.StructItem.float(), gameGain=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
local config = ac.INIConfig.raceConfig()
-- A silent drive keeps the stage lighting but never loads or announces the song.
if config:get('MAP2LAP_AUDIO', 'OFF', 0) == 1 then
  mix.musicVolume = 0
  function script.frameBegin() end
  return
end
local songGain = config:get('MAP2LAP_AUDIO', 'SONG_GAIN', 1)
local songs = {[0]={file=filename, title=ac.getTrackName(), index=0}}
local current = 0
local onAir, reconnect, silence = false, 0, 0
local broadcast, revision
local channel, control, stream, heartbeat, stalled, live
if config:get('MAP2LAP_AUDIO', 'SHUFFLE', 0) == 1 then
  local cache = io.relative('map2lap_shuffle/')
  local playlist = JSON.parse(io.load(cache..'playlist.json') or '{}')
  if playlist and playlist.track == ac.getTrackID() then
    if playlist.live then
      onAir = playlist.radio == true
      songs[0].title = playlist.title or songs[0].title
      if onAir then
        broadcast = ac.connect({ac.StructItem.key('Map2LapRadio'),
          station=ac.StructItem.string(64), data=ac.StructItem.string(512)}, false, ac.SharedNamespace.TrackScript)
        broadcast.station, broadcast.data = songs[0].title, ''
      end
      live = ac.connect({ac.StructItem.key('Map2LapLiveRoad'),
        energy=ac.StructItem.float(), bass=ac.StructItem.float(), remaining=ac.StructItem.float(), active=ac.StructItem.boolean()},
        false, ac.SharedNamespace.TrackScript)
      live.active = false
    end
    if playlist.stream and (live or #playlist.songs > 0) then
      channel = 'AcTools.CSP.Limited.Map2Lap.Music.'..playlist.stream
      songs[0].duration = playlist.duration
    end
    for i, song in ipairs(playlist.songs) do
      songs[i] = {file=cache..song.file, title=song.title, index=i, duration=song.duration}
    end
  end
end
local prepared, event, reserved
local resumeAt, triggered, finished = 0, false, false
local duration = 0

-- CSP's car stereos can display a track-local title while the song is playing.
local hasRadio, radio = pcall(require, 'shared/utils/playing')
local announcedSecond = nil

local function announce(details)
  if hasRadio then
    hasRadio = pcall(radio.setCurrentlyPlaying, details)
  end
end

local function release()
  if control then
    control.playing = 0
    stream.volume = 0
  end
  if live then live.active = false end
  clock.active = false
  mix.musicVolume = 0
  if announcedSecond ~= nil then
    announce(nil)
    announcedSecond = nil
  end
  if event then event:dispose(); event = nil end
end

local function reset()
  release()
  if control and triggered then control.epoch = control.epoch + 1 end
  clock.song, clock.position, clock.upcoming = 0, 0, 0
  if current ~= 0 and prepared then prepared:dispose(); prepared = nil end
  current, reserved = 0, nil
  leavingPits = false
  resumeAt, triggered, finished = 0, false, false
end

ac.onRelease(function()
  release()
  if stream then stream:dispose() end
  if prepared then prepared:dispose(); prepared = nil end
end)
ac.onSessionStart(reset)
ac.onCarJumped(0, function()
  if sim.raceSessionType ~= ac.SessionType.Race then reset() end
end)

local function startCue()
  if sim.raceSessionType == ac.SessionType.Race then return sim.timeToSessionStart <= 0 end
  if route and sim.raceSessionType == ac.SessionType.Practice then
    if car.isInPitlane or car.isInPit then
      leavingPits = true
      return false
    end
    if leavingPits then return true end
  end
  -- Hotlap, closed layouts and starts directly on the road use the timing plane.
  return car.position.z <= 0
end

-- Draw from the cached songs. If we drew the last song played, substitute
-- the original at zero. The shared index stays stable when a bad file drops out.
local function nextSong()
  if #songs == 0 then return 0 end
  local pick = math.random(#songs)
  return songs[pick].index == clock.song and 0 or pick
end

-- Index zero is always the installed track's own recording. A single
-- playable song uses FMOD's seamless loop, including after a cache miss.
local function prepare()
  local audio
  while current > 0 do
    local ok, nextEvent = pcall(ac.AudioEvent.fromFile, {filename=songs[current].file, use3D=false, loop=false}, false)
    if ok and nextEvent and nextEvent:isValid() then
      audio = nextEvent
      break
    end
    if ok and nextEvent then nextEvent:dispose() end
    table.remove(songs, current)
    current = nextSong()
    resumeAt = 0
  end
  if current == 0 then
    audio = ac.AudioEvent.fromFile({filename=filename, use3D=false, loop=#songs==0}, false)
  end
  audio:setVolumeChannel(ac.AudioChannel.Main)
  audio.cameraInteriorMultiplier = 1
  return audio
end

local function publish(audio, position)
  clock.position, clock.active = position, true
  if live then
    live.remaining = onAir and math.huge or math.max(0, duration-position)
    live.active = true
  end
  mix.musicVolume = ac.getAudioVolume('map2lap/Stage music', -1, 1)
  -- Compensate the stage mix attenuation on the song, then lift it by 4.5 dB
  -- so the melody stays audible against the engine under acceleration.
  audio.volume = 1.68 * songGain * mix.musicVolume / (mix.gameGain > 0 and mix.gameGain or 1)
  local second = math.floor(resumeAt)
  if hasRadio and second ~= announcedSecond then
    announcedSecond = second
    announce({sourceID='MUSIC', title=songs[current].title, isPlaying=true,
      trackPosition=second, trackDuration=onAir and 0 or math.floor(duration)})
  end
end

-- CSP streams play directly from a named PCM ring. Open it once, even on the
-- grid. Only the worker touches recordings or advances the sample clock.
local function connectStream()
  local data = ac.writeMemoryMappedFile(channel, [[
    uint32_t ready; uint32_t playing; uint32_t epoch; uint32_t ack;
    uint32_t heartbeat; uint32_t song; uint32_t position_ms; uint32_t upcoming;
    float energy; float bass; uint32_t revision; uint8_t info[512];
  ]])
  if not data or data.ready ~= 1 then return end
  -- Same 64-byte header and 30720 stereo float frames as the worker.
  local audio = ac.AudioEvent.fromFile({stream={name=channel..'.pcm', size=64+30720*8}, use3D=false}, false)
  if not audio then return end
  if not audio:isValid() then audio:dispose(); return end
  audio.volume = 0
  audio:setVolumeChannel(ac.AudioChannel.Main)
  audio.cameraInteriorMultiplier = 1
  stream, control, heartbeat, stalled = audio, data, data.heartbeat, 0
  revision = nil
end

-- Copy a complete ICY change only. A network reconnect clears the old title.
local function radioInfo()
  local n = control.revision
  if n == revision or n%2 ~= 0 then return end
  local bytes = {}
  for i=0,510 do
    local v = control.info[i]
    if v == 0 then break end
    bytes[i+1] = string.char(v)
  end
  if n == control.revision then
    broadcast.data, revision = table.concat(bytes), n
  end
end

local function streamFrame(dt, gameDT)
  if control.heartbeat ~= heartbeat then
    heartbeat, stalled = control.heartbeat, 0
  else
    stalled = stalled + dt
  end
  -- Allow OS scheduling delays. A second without a write exceeds the entire
  -- 640 ms ring, so switch to the file player at the last known position.
  if control.ready ~= 1 or stalled > 1 or not stream:isValid() then
    release()
    stream:dispose()
    stream, control = nil, nil
    if broadcast then broadcast.data = '' end
    if live then
      reserved = clock.upcoming ~= current and clock.upcoming or nil
      live.energy, live.bass = 0, 0
    end
    return false
  end
  if broadcast then radioInfo() end
  if sim.isPaused or sim.isInMainMenu or gameDT == 0 or not sim.isSessionStarted then
    release()
    return true
  end
  if control.epoch ~= control.ack or not triggered and not startCue() then return true end
  triggered, control.playing = true, 1
  if current ~= control.song then announcedSecond = nil end
  current = control.song
  clock.song, clock.upcoming = current, control.upcoming
  resumeAt, duration = control.position_ms/1000, songs[current].duration or 0
  if live then live.energy, live.bass, live.active = control.energy, control.bass, true end
  publish(stream, resumeAt)
  return true
end

function script.frameBegin(dt, gameDT)
  if sim.isReplayActive or sim.isLookingAtSessionResults or car.isRaceFinished then
    reset()
    return
  end
  local audioReady = ac.isAudioReady()
  if onAir then
    reconnect = math.max(0, reconnect-dt)
    if not stream and audioReady and reconnect==0 then
      pcall(connectStream)
      reconnect = 1
    end
    local last = resumeAt
    if stream then streamFrame(dt,gameDT) end
    if sim.isSessionStarted and not sim.isPaused and not sim.isInMainMenu then
      local old = silence
      silence = last == resumeAt and silence+dt or 0
      if old<5 and silence>=5 then ac.setMessage('Radio','Waiting for the station to reconnect.',nil,5) end
    end
    return
  end
  if channel and audioReady then
    pcall(connectStream)
    channel = nil
  end
  if stream and streamFrame(dt, gameDT) then return end
  if event and not event:isValid() then
    release()
    -- Non-looping file events become invalid on the last sample.
    if #songs == 0 then
      finished = true
    else
      current, reserved = reserved or nextSong(), nil
      resumeAt = 0
    end
  end
  if finished then return end
  -- Opening a full song can block a frame. Prepare it as soon as FMOD is
  -- available, including in the pre-race menu, and keep it through grid resets.
  if audioReady and not event and not prepared then
    prepared = prepare()
  end
  if sim.isPaused or sim.isInMainMenu or gameDT == 0 then
    if event then
      local position = event:getTimelinePosition()
      if position >= 0 then resumeAt = position end
      release()
    end
    return
  end
  if not sim.isSessionStarted or not audioReady then return end
  if event then
    resumeAt = resumeAt + gameDT
    if duration > 0 then resumeAt = resumeAt % duration end
  elseif triggered or startCue() then
    triggered = true
    event, prepared = prepared, nil
    clock.song = songs[current].index
    if live then
      -- Reserve once, including across pause/resume. A missing file may have
      -- compacted songs, while the road uses the stable playlist index.
      reserved = reserved or nextSong()
      clock.upcoming = songs[reserved].index
    end
    event:start()
    duration = event:getDuration()
    if resumeAt > 0 then event:seek(resumeAt) end
  end
  if event then
    local t = event:getTimelinePosition()
    publish(event, t >= 0 and t or resumeAt)
  end
end
