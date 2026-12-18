// Project both interference patterns in world metres, across UV and tile seams.
float4 main(PS_IN pin) {
#ifdef WATER_SHELL
  float3 ray = normalize(pin.PosC);
  float2 q = ray.xz / (.36+.64*max(0,ray.y));
  float t = gTime*.18;
  float waves = sin(13*q.x + sin(9*q.y+t)+t) + sin(17*q.y - 1.7*t + sin(11*q.x));
  float window = smoothstep(.60,.79,ray.y + .025*waves);
  float2 uv = float2(atan2(ray.z,ray.x)/6.2831853, acos(clamp(ray.y,-1,1))/3.1415927);
  uv.x += .011*sin(t+uv.y*8) + .002*waves;
  uv.y = clamp(uv.y+.008*waves,.003,.997);
  float3 water = pow(txWater.Sample(samAnisotropic,uv).rgb,2.2);
  float shafts = pow(.5+.5*sin(18*q.x + 2*q.y + t + 2*sin(12*q.x-t)),6);
  float3 colour = water*.36 + float3(.02,.12,.17)*shafts*smoothstep(.04,.69,ray.y);
  colour += float3(.22,.37,.36)*window*(.8+.2*waves);
  return float4(colour*gWhiteRefPoint,1);
#else
  float2 pos = (pin.PosC + gCameraPosition).xz;
  float2 p = pos*.82;
  float t = gTime*.52;
  float2 warp = sin(p.yx*1.7+t) + .6*sin(p*.73-t);
  float crest = sin(p.x+warp.x) + cos(p.y+warp.y) + .52*sin(dot(p,float2(.8,1.3))-t);
  float focus = exp(-24*crest*crest)/(1+6*fwidth(crest));
  float3 light = float3(.06,.26,.29)*focus;
  if (gSand>0) {
    float2 slope = txSand.Sample(samAnisotropic,pos/16).rg*2-1;
    light += float3(.05,.12,.13)*saturate(.25+dot(slope,float2(.4,.8)));
  }
  float fade = 1-smoothstep(55,145,length(pin.PosC));
  return float4(light*fade*lerp(.43,1,gSand)*gWhiteRefPoint,1);
#endif
}
