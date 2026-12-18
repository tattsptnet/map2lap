-- Is the player's swept body clear of this lane? The lookahead is one second,
-- covering the driver's awareness interval and the beginning of a cut-in.
return function(offset, lateralSpeed, headingSide, headingAlong, playerWidth, playerLength, trafficWidth)
  local reach = trafficWidth + math.abs(headingSide)*playerLength + math.abs(headingAlong)*playerWidth + 0.3
  local future = offset + lateralSpeed
  return math.min(offset, future) > reach or math.max(offset, future) < -reach
end
