// Near modules carry their palette per draw. Distant cells encode the same
// colourway in the upper bits of U, above the five material roles.
static const float3 facades[6] = {
  float3(.46,1.19,.91), float3(1.69,.75,.49), float3(.54,.87,1.42),
  float3(1.58,1.16,.52), float3(1.16,.68,1.31), float3(.72,.79,.87)
};
static const float3 windows[6] = {
  float3(1,.56,.19), float3(.32,.85,1), float3(1,.67,.39),
  float3(.65,1,.84), float3(1,.42,.29), float3(.63,.71,1)
};
static const float3 signs[6] = {
  float3(1,.12,.19), float3(.06,1,.76), float3(1,.08,.51),
  float3(.08,.62,1), float3(1,.57,.07), float3(.68,.16,1)
};

float4 main(PS_IN pin) {
  float group = floor(pin.Tex.x / 8);
  float role = floor(pin.Tex.x) - 8*group;
  int palette = (int)(gPalette + group) - 1;
  float2 uv = float2(frac(pin.Tex.x), pin.Tex.y);
  float3 paint = pow(saturate(txCityMask.Sample(samAnisotropic, uv).rgb), 2.2);
  if (palette >= 0 && palette < 6) {
    // Keep the weathering and a mix of warm and cool rooms. Match the sign's
    // brightest channel so red and cyan lettering stay legible in any palette.
    float peak = max(paint.r, max(paint.g, paint.b));
    if (role < 2.5) paint *= facades[palette];
    else if (role < 3.5) paint = lerp(paint, peak * windows[palette], .64);
    else paint = lerp(paint, peak * signs[palette], .88);
  }
  float3 light = role < .5 ? float3(.38,.42,.64) :
    role < 1.5 ? float3(.12,.16,.28) : float3(.58,.65,.82);
  if (role > 2.5) light = role < 3.5 ? .68+.34*gEnergy : 2.65+1.6*gBeat;
  return pin.ApplyFog(float4(paint * light * gWhiteRefPoint, 1));
}
