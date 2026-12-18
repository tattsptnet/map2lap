// Reflections of the lamps and neon on the current banked road triangle.
// Light positions are in world metres. The fourth component fades the outer sources.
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

float3 glint(float4 bulb, float3 colour, float3 pos, float3 ray, float3 normal, float rough) {
  float3 delta = bulb.xyz-pos;
  float d2 = max(dot(delta,delta), .01);
  float3 toLight = delta*rsqrt(d2);
  // Broaden the reflected source along the sightline at shallow angles.
  float3 diff = toLight-ray;
  float up = dot(diff,normal);
  float miss = dot(diff,diff) - .78*up*up;
  float spec = rough / (rough + max(miss, 0));
  return colour * (bulb.w * spec*spec / (1 + d2*.0016));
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
  float3 light = 0;
  // LIGHTS
  float fresnel = .12+.88*pow(grazing, 4);
  float3 sheen = float3(.014,.024,.054)*grazing;
  float strength = (.26+.74*film)*(.94+.7*grain);
  float fade = 1-smoothstep(55, 100, length(pin.PosC));
  return float4((sheen + .84*light*fade)*strength*fresnel*gWhiteRefPoint*(1-saturate(pin.Fog)), 1);
}
