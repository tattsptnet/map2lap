-- The Alpine pass's own sky: a Blender panorama of cumulus clouds over a snowy range (build_alpine_sky.py), drawn as
-- if at infinity behind everything opaque. The panorama is turned so that its sun stands where AC's sun stands when
-- the session starts: the light on its clouds and peaks then agrees with the light on the road. It stays there, since
-- mountains do not wander. After sunset the sky part fades out for AC's night and the range turns to a silhouette.
local sim = ac.getSim()
local shader = [[
float4 main(PS_IN pin) {
  float3 dir = normalize(pin.PosC);
  // The rows run from the zenith to 6 degrees below the horizon; below it the lowest row repeats.
  float v = saturate((1.5707963 - asin(clamp(dir.y,-1,1))) / 1.6755161);
  float2 uv = float2(frac(.5 + atan2(dir.x,-dir.z)/6.2831853 - gHeading), min(v,.9995));
  float3 colour = pow(max(txSky.SampleLevel(samLinear, uv, 0).rgb, 0), 2.2);
  float range = txRange.SampleLevel(samLinear, uv, 0).r;
  // A low sun reddens what it lights.
  colour *= lerp(float3(1.15,.72,.5), 1, gLight) * gLight;
  // The sun itself, half a degree wide, and its glare: this sky covers AC's own disc.
  float off = acos(clamp(dot(dir,gSun),-1,1));
  float open = (1-range)*gDay;
  colour += open*float3(1,.93,.8)*(40*smoothstep(.0058,.0042,off) + .55*exp(-off*26) + .12*exp(-off*6));
  // Sunlit clouds reach the white point; the tone curve takes the rest.
  return float4(colour*2.3*gWhiteRefPoint, max(range,gDay));
}]]
local values = {gHeading=0,gDay=1,gLight=1,gSun=vec3(0,1,0)}
local draw = {p1=vec3(),p2=vec3(),p3=vec3(),p4=vec3(),shader=shader,values=values,
  textures={txSky=io.relative('map2lap_alpine_sky.jpg'),txRange=io.relative('map2lap_alpine_range.png')}}

-- Six quads of a cube around the camera, beyond the last mountain of the terrain.
local FAR = 12000
local faces = {}
for axis = 1,3 do
  for _,side in ipairs({-FAR,FAR}) do
    local a,b = axis%3+1,(axis+1)%3+1
    local function corner(u,v)
      local c = {}
      c[axis],c[a],c[b] = side,u*FAR,v*FAR
      return c
    end
    faces[#faces+1] = {corner(-1,-1),corner(1,-1),corner(1,1),corner(-1,1)}
  end
end

local function smooth(t)
  t = math.max(0,math.min(1,t))
  return t*t*(3-2*t)
end

local turned
function script.draw3D()
  local sun,p = ac.getSkyFeatureDirection(ac.SkyFeature.Sun),sim.cameraPosition
  if not turned then
    values.gHeading,turned = math.atan2(sun.x,-sun.z)/(2*math.pi),true
  end
  -- Full day from 12 degrees of sun, night from 5 degrees below the horizon.
  local day = smooth((sun.y+.09)/.3)
  values.gDay = day*math.max(0,1-3*sim.rainIntensity)
  values.gLight = .02+.98*day*(1-.6*math.min(1,sim.rainIntensity*3))
  values.gSun:set(sun)
  render.setDepthMode(render.DepthMode.ReadOnlyLessEqual)
  render.setBlendMode(render.BlendMode.AlphaBlend)
  render.setCullMode(render.CullMode.None)
  for _,f in ipairs(faces) do
    for k = 1,4 do draw['p'..k]:set(p.x+f[k][1],p.y+f[k][2],p.z+f[k][3]) end
    render.shaderedQuad(draw)
  end
end
