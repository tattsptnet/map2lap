-- A published song track comes without its recording (tools/publish_track.py). Hold the song clock at the start of
-- constant levels instead, so sky, neon and lava stay at the brightness of the song's loudest part without pulsing.
local clock = ac.connect({ac.StructItem.key('M2LCanyonSongTime2'),
  position=ac.StructItem.float(), song=ac.StructItem.float(), upcoming=ac.StructItem.float(), active=ac.StructItem.boolean()}, false, ac.SharedNamespace.TrackScript)
local mix = ac.connect({ac.StructItem.key('Map2LapStageMix'),
  musicVolume=ac.StructItem.float(), gameGain=ac.StructItem.float()}, false, ac.SharedNamespace.TrackScript)
function script.frameBegin()
  clock.position, clock.song, clock.upcoming, clock.active = 0, 0, 0, true
  mix.musicVolume = 1
end
