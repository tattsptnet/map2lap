local sim = ac.getSim()
local route = ac.findNodes('AC_AB_FINISH_L'):size() > 0

-- AC owns the timing gates, validity and classification. Only announce its player lap event.
ac.onLapCompleted(0, function(_, ms, valid, _, lapCount)
  if sim.isReplayActive then return end
  local car = ac.getCar(0)
  local lap = math.max(1, car.lapCount, lapCount)
  local race = sim.raceSessionType == ac.SessionType.Race
  local target = race and ac.getSession(sim.currentSessionIndex).laps or 0
  local progress = target > 0 and (lap..'/'..target) or tostring(lap)
  local title = route and 'Finish' or ('Lap '..progress)
  if race and (car.isRaceFinished or (target > 0 and lap >= target)) then
    title = 'Race finished  '..progress
  end
  local time = ms > 0 and string.format('%d:%02d.%03d', math.floor(ms/60000), math.floor(ms/1000)%60, ms%1000) or ''
  if not valid then time = time == '' and 'Lap invalid' or time..'  (invalid)' end
  ac.setMessage(title, time, nil, 6)
end)
