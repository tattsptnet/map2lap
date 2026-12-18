float4 main(PS_IN pin) {
  float2 uv = pin.Tex;
  float3 light;
  if (uv.y < 1.) {
    float4 mask = txCityMask.Sample(samAnisotropic, uv);
    float edge = mask.r;
    float window = mask.g;
    float sign = mask.b;
    light = float3(.004,.012,.008)
      + float3(.20,1.,.18) * edge * 2.45
      + float3(.06,.91,.20) * window * (1.45 + .8*gEnergy)
      + float3(.25,1.,.43) * sign * (2.05 + 1.65*gBeat);
  } else {
    int kind = (int)floor(uv.y) - 2;
    if (kind == 0 || kind == 3) {
      light = kind == 0 ? float3(.025,.056,.031) : float3(.013,.029,.019);
    } else {
      light = kind == 1 ? float3(.20,1.,.28)*1.8 : kind == 2 ? float3(.06,.32,.10)
        : kind == 4 ? float3(.53,1.,.63)*1.5 : kind == 5 ? float3(.29,1.,.44)*(2.+1.6*gBeat)
        : kind == 6 ? float3(1.,.075,.034) : float3(.13,.62,.18);
    }
  }
  return pin.ApplyFog(float4(light, 1));
}
