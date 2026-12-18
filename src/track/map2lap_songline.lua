-- Each material groups chevrons with the same target speed in km/h.
local arrows = ac.findMeshes('nocol_music_ideal_?')
local groups = {}
for i = 1, arrows:size() do
  local mesh = arrows:at(i)
  groups[i] = {mesh = mesh, target = tonumber(mesh:name():match('music_ideal_(%d+)'))}
end
local green, yellow, red = rgbm(.12, 1., .08, 1), rgbm(1., .68, .035, 1), rgbm(1., .035, .02, 1)
local lastVisible
function script.frameBegin()
  local sim = ac.getSim()
  if sim.idealLineShown ~= lastVisible then
    lastVisible = sim.idealLineShown
    arrows:setVisible(lastVisible)
  end
  if not lastVisible then return end
  local speed = ac.getCar(math.max(0, sim.focusedCar)).speedKmh
  for _, group in ipairs(groups) do
    -- Allow half a target-speed band either side before changing the cue.
    local color = speed > group.target + 5 and red or speed >= group.target - 5 and yellow or green
    if color ~= group.color then
      group.mesh:setMaterialTexture('txDiffuse', color)
      group.color = color
    end
  end
end
