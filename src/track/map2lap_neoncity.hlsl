// RGB carries independent outlines, windows and signs. Alpha 128..255 marks distance along a stroke.
float lengthVisible(float phase, float priority, float along) {
  float tip = saturate((phase - priority * .235) / .53);
  return smoothstep(-.012, 0., tip - along) * saturate(tip * 64.);
}

float4 main(PS_IN pin) {
  float2 uv = pin.Tex;
  // At first the mesh is only millimetres tall. Show a widening strip of the ground, roof
  // and dark walls as well, so their full opaque footprint never pops into the depth buffer.
  if (gBuild < .20) {
    float across = uv.y < 1. ? frac(4. * uv.x) : uv.x;
    clip(gBuild - .20 * abs(2. * across - 1.));
  }
  float3 light;
  if (uv.y < 1.) {
    float4 mask = txCityMask.Sample(samAnisotropic, uv);
    float along = saturate((mask.a * 255. - 128.) / 127.);
    float edge = mask.r * lengthVisible(gBuild, 0., along);
    float window = mask.g * lengthVisible(gBuild, 1., along);
    float sign = mask.b * lengthVisible(gBuild, 2., along);
    light = float3(.004,.012,.008)
      + float3(.20,1.,.18) * edge * 2.45
      + float3(.06,.91,.20) * window * (1.45 + .8*gEnergy)
      + float3(.25,1.,.43) * sign * (2.05 + 1.65*gBeat);
  } else {
    // For pavement and real street furniture U runs from the beginning to the end of each strip.
    int kind = (int)floor(uv.y) - 2;
    if (kind == 0 || kind == 3) {
      light = kind == 0 ? float3(.025,.056,.031) : float3(.013,.029,.019);
    } else {
      float priority = kind == 5 || kind == 6 ? 2. : kind == 4 ? 1. : 0.;
      float fraction = lengthVisible(gBuild, priority, uv.x);
      clip(fraction-.007);
      light = kind == 1 ? float3(.20,1.,.28)*1.8 : kind == 2 ? float3(.06,.32,.10)
        : kind == 4 ? float3(.53,1.,.63)*1.5 : kind == 5 ? float3(.29,1.,.44)*(2.+1.6*gBeat)
        : kind == 6 ? float3(1.,.075,.034) : float3(.13,.62,.18);
      light *= fraction;
    }
  }
  return pin.ApplyFog(float4(light, 1));
}
