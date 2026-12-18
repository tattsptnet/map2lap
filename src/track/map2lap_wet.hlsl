// Reflections of the lamps and neon on the current banked road triangle.
// Positions are in world metres. The light grid is packed by songwet.glints.
float ripple(float2 p) {
  float2 i = floor(p), f = frac(p);
  f = f*f*(3-2*f);
  float4 h = frac(float4(i.x, i.x+1, i.x, i.x+1)*.1031
                + float4(i.y, i.y, i.y+1, i.y+1)*.11369);
  h = frac(h*(h+33.33)*(h+5.73));
  float n = lerp(lerp(h.x,h.y,f.x), lerp(h.z,h.w,f.x), f.y);
  // A ripple smaller than the pixel footprint should not sparkle at speed.
  return (n-.5)*saturate(1.5-max(fwidth(p.x), fwidth(p.y)));
}

float3 glint(float3 delta, float3 colour, float3 ray, float3 normal, float rough) {
  float d2 = max(dot(delta,delta), .01);
  float3 toLight = delta*rsqrt(d2);
  // Broaden the reflected source along the sightline at shallow angles.
  float3 diff = toLight-ray;
  float up = dot(diff,normal);
  float miss = dot(diff,diff) - .78*up*up;
  float spec = rough / (rough + max(miss, 0));
  return colour * (spec*spec / (1 + d2*.0016));
}

// Like txWear, this is a byte table. Never interpolate indices or read mip levels.
float3 bytesAt(uint i) {
  return round(txGlints.Load(int3(i % 2048, i / 2048, 0)).rgb * 255);
}

uint offsetAt(uint i) {
  return (uint)dot(bytesAt(i), float3(1, 256, 65536));
}

float3 reflections(float3 pos, float3 ray, float3 normal, float rough) {
  float stepM = gLightSize.x, reach = gLightSize.y;
  // Half-power distance of glint's inverse-square term. The reflected ray, rather
  // than the camera heading, follows the local bank and works through hairpins.
  float2 probe = pos.xz + 25 * ray.xz;
  float2 cell = floor((probe - gLightGrid.xy) / stepM);
  if (any(cell < 0) || any(cell >= gLightGrid.zw)) return 0;
  uint key = (uint)(cell.x + cell.y * gLightGrid.z);
  uint first = offsetAt(key), end = offsetAt(key+1);
  float2 corner = gLightGrid.xy + cell * stepM - reach;
  float3 origin = float3(corner.x, gLightSize.z, corner.y);
  float3 scale = float3(stepM+2*reach, gLightSize.w, stepM+2*reach) / 65535;
  float3 light = 0;
  [loop] for (uint i = first; i < end; i += 3) {
    float3 bulb = origin + (bytesAt(i) + 256*bytesAt(i+1)) * scale;
    float2 gap = bulb.xz - probe;
    float dist2 = dot(gap, gap);
    if (dist2 < reach*reach) {
      // Only a continuous, per-pixel distance changes the weight across tile boundaries.
      float weight = 1 - smoothstep(.44*reach*reach, reach*reach, dist2);
      light += weight * glint(bulb-pos, bytesAt(i+2)/255, ray, normal, rough);
    }
  }
  return light;
}

float4 main(PS_IN pin) {
  float3 pos = pin.PosC + gCameraPosition;
  float3 normal = normalize(cross(ddx(pin.PosC), ddy(pin.PosC)));
  float3 view = normalize(pin.PosC);
  float grazing = 1-saturate(abs(dot(normal, view)));
  float2 metres = pin.Tex * float2(gWidth, -16);
  float film = saturate(.62 + ripple(metres*float2(.7,.24)) - .18*cos(metres.x*3.77));
  float grain = ripple(metres*float2(6,13));
  float wave = ripple(metres*float2(2,4));
  float3 ray = normalize(reflect(view,normal) + normal*(.19*grain+.11*wave));
  float rough = lerp(.023, .006, film);
  // Keep the road lit up to the street lights' own 400 m visibility range.
  float fade = 1-smoothstep(300, 400, length(pin.PosC));
  float3 light = 0;
  [branch] if (fade > 0) light = reflections(pos, ray, normal, rough);
  float fresnel = .12+.88*pow(grazing, 4);
  float3 sheen = float3(.014,.024,.054)*grazing;
  float strength = (.26+.74*film)*(.94+.7*grain);
  return float4((sheen + .84*light*fade)*strength*fresnel*gWhiteRefPoint*(1-saturate(pin.Fog)), 1);
}
