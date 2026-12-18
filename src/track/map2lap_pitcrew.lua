-- Each driver has a pit transform. The native board holder's foot can move
-- slightly between sessions; tyre mechanics belong to a different model.
local track = ac.findNodes('trackRoot:yes')
local player = ac.findNodes('M2L_PIT_MARSHAL')
-- Existing Space tracks use the original mount name.
if player:size() == 0 then player = ac.findNodes('M2L_ALIEN_MARSHAL') end
local marshals = {[0] = player}
local refresh = 0
local boardOffset

local function aiMarshal(index)
  local model = track:loadKN5('map2lap_ai_marshal.kn5')
  if not model or model:size() == 0 then return nil end
  -- Spread successive drivers around the colour wheel. Only their two skin
  -- materials are private; the KN5 pool shares the geometry between boxes.
  local hue = (index * 0.61803398875) % 1
  local function channel(shift)
    return 0.24 + 0.68 * math.max(0, math.min(1, math.abs((hue * 6 + shift) % 6 - 3) - 1))
  end
  local r, g, b = channel(0), channel(4), channel(2)
  model:findMeshes('nocol_ai_alien_skin'):ensureUniqueMaterials():setMaterialTexture('txDiffuse', rgbm(r, g, b, 1))
  model:findMeshes('nocol_ai_alien_ears'):ensureUniqueMaterials():setMaterialTexture('txDiffuse', rgbm(r*.7, g*.7, b*.7, 1))
  return model
end

function script.frameBegin(dt)
  refresh = refresh - dt
  if refresh > 0 then return end
  refresh = 1
  local roots = ac.findNodes('?Meccanico_PALETTA?fbx')
  local used = {}
  for index = 0, sim.carsCount - 1 do
    local car = ac.getCar(index)
    if car then
      local pit = car.pitTransform
      if not marshals[index] and index > 0 then marshals[index] = aiMarshal(index) end
      local marshal = marshals[index]
      if marshal and marshal:size() > 0 then
        local expected = pit.position + pit.look * 4
        -- Read the baked mount before the first animation. Play refreshes this
        -- script on older tracks with the garages on the other side as well.
        if index == 0 and not boardOffset then
          local original = player:at(1):getWorldTransformationRaw().position
          boardOffset = (original - expected):dot(pit.side) > 0 and 2 or -2
        end
        local foot = expected + pit.side * (boardOffset or -2)
        -- Bays are eight metres apart. Ignore a distant crew and keep the marshal
        -- at its own bay when CSP hides the native crew for this driver.
        local match, best = nil, 6 * 6
        for i = 1, roots:size() do
          if not used[i] then
            local dist = roots:at(i):getWorldTransformationRaw().position:distanceSquared(expected)
            if dist < best then match, best = i, dist end
          end
        end
        if match then
          used[match] = true
          local root = roots:at(match)
          foot = root:getWorldTransformationRaw().position
          root:findMeshes('?'):setVisible(false)
          root:findSkinnedMeshes('?'):setVisible(false)
        end
        marshal:setPosition(foot):setOrientation((pit.position - foot):normalize(), pit.up)
      end
    end
  end
  for index, marshal in pairs(marshals) do
    if index > 0 and index >= sim.carsCount then
      marshal:dispose()
      marshals[index] = nil
    end
  end
end
