// All faces of one building share a mesh. The integer part of U identifies the light source.
float4 main(PS_IN pin) {
  float role = floor(pin.Tex.x);
  float2 uv = float2(frac(pin.Tex.x), pin.Tex.y);
  float3 paint = pow(txCityMask.Sample(samAnisotropic, uv).rgb, 2.2);
  if (gFacade.x > 0) {
    // Keep the weathering and a mix of warm and cool rooms. Match the sign's
    // brightest channel so red and cyan lettering stay legible in any palette.
    float peak = max(paint.r, max(paint.g, paint.b));
    if (role < 2.5) paint *= gFacade;
    else if (role < 3.5) paint = lerp(paint, peak * gWindow, .64);
    else paint = lerp(paint, peak * gNeon, .88);
  }
  float3 light = role < .5 ? float3(.38,.42,.64) :
    role < 1.5 ? float3(.12,.16,.28) : float3(.58,.65,.82);
  if (role > 2.5) light = role < 3.5 ? .68+.34*gEnergy : 2.65+1.6*gBeat;
  return pin.ApplyFog(float4(paint * light * gWhiteRefPoint * gBuild, 1));
}
