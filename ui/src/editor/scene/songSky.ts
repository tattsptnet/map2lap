import * as THREE from "three";

type Direction = [number, number, number];
export interface SongPlanet {kind: string; centre: Direction; pole: Direction; light: Direction; radius: number; spin: number}
/** The sky of a song track as its script draws it in AC (src/track/map2lap_moon.lua): images by name, each the number to
    fetch it by, and the planets of map2lap_planets.json. polar: Ice's northern lights; energy: how bright the clouds are. */
export interface SongSkyData {images: Record<string, number>; planets: SongPlanet[]; polar: boolean; energy: number}

/** The opaque box around a song track that the script draws its sky on. */
export const SKY_BOX = "nocol_music_sky";
const RING_INNER = 1.24, RING_OUTER = 2.27;         // in planet radii (track/songsky.py)
// Atmosphere rim colours, as RIM in map2lap_moon.lua.
const RIM: Record<string, Direction> = {giant: [1, .65, .4], saturn: [.8, .72, .56], neptune: [.72, 1.12, 1.6], ice: [1, 1.4, 2],
  ocean: [.18, .72, 1.6], dune: [1.5, .61, .24], violet: [.9, .34, 1.6], jade: [.24, 1.4, .84], ember: [1.6, .24, .08]};

/** How far the day is, 0..1: two-hour transitions at 6 and 18 o'clock, as skyLight in map2lap_moon.lua. Pure. */
export function skyDay(hours: number) {
  const t = Math.max(0, Math.min(1, (hours - 6) / 2, (20 - hours) / 2));
  return t * t * (3 - 2 * t);
}

/** A planet's zero longitude and the axis 90 degrees on, turned by its spin, as setPlanets and turn in map2lap_moon.lua. Pure. */
export function planetAxes({pole, spin}: Pick<SongPlanet, "pole" | "spin">) {
  const up = new THREE.Vector3(...pole);
  const across = new THREE.Vector3().crossVectors(Math.abs(up.y) < .9 ? new THREE.Vector3(0, 1, 0) : new THREE.Vector3(1, 0, 0), up).normalize();
  const beside = new THREE.Vector3().crossVectors(up, across).normalize();
  const east = across.multiplyScalar(Math.cos(spin)).addScaledVector(beside, Math.sin(spin));
  return {east, north: new THREE.Vector3().crossVectors(up, east).normalize()};
}

// As if at infinity: only the camera's turn counts. Depth is not used, the sky is drawn first and the track over it.
const project = `gl_Position = projectionMatrix * vec4(mat3(viewMatrix) * vRay, 1.0); gl_Position.z = 0.0;`;
const domeVertex = `varying vec3 vRay; void main() { vRay = position; ${project} }`;
const bodyVertex = `varying vec3 vRay; uniform vec3 centre; uniform float size;
  void main() { vRay = centre + size * position; ${project} }`;
const ringVertex = `varying vec3 vRay; uniform vec3 centre, east, north; uniform float size;
  void main() { vRay = centre + size * (east * position.x + north * position.y); ${project} }`;

// The panorama and the stars of map2lap_moon.lua in GLSL.
const domeFragment = `
  varying vec3 vRay;
  uniform sampler2D nebula;
  uniform float day, energy;
  uniform bool polar;
  vec3 hash33(vec3 p) {
    p = fract(p * vec3(.1031, .1030, .0973));
    p += dot(p, p.yxz + 33.33);
    return fract((p.xxy + p.yxx) * p.zyx);
  }
  vec4 star(vec3 dir, float pixel) {
    vec3 a = abs(dir);
    float major = max(a.x, max(a.y, a.z));
    vec3 cube = dir / major;
    vec2 face = a.x == major ? cube.yz : (a.y == major ? cube.xz : cube.xy);
    float id = a.x == major ? sign(dir.x) : (a.y == major ? 2. * sign(dir.y) : 3. * sign(dir.z));
    vec2 cell = floor(face * 24.);
    vec3 rnd = hash33(vec3(cell, id));
    if (.36 * major * major * major < rnd.z) return vec4(0.);
    vec2 spot = (cell + .21 + .58 * rnd.xy) / 24.;
    vec3 ray = a.x == major ? vec3(cube.x, spot) : (a.y == major ? vec3(spot.x, cube.y, spot.y) : vec3(spot, cube.z));
    vec3 style = hash33(vec3(cell, id + 17.));
    float magnitude = pow(style.y, 4.);
    float size = .0006 + .0016 * magnitude;
    float drawn = clamp(pixel, size, .0028);
    float falloff = clamp(1. - length(dir - normalize(ray)) / drawn, 0., 1.);
    float power = (.5 + 2.5 * magnitude) * (size * size) / (drawn * drawn);
    return vec4(mix(vec3(1.35, 1.66, 2.), vec3(2., 1.7, 1.3), clamp(style.z * 1.6 - .6, 0., 1.)) * power, falloff * falloff);
  }
  void main() {
    vec3 ray = normalize(vRay);
    vec3 haze = texture2D(nebula, vec2(.5 + atan(-ray.z, -ray.x) / 6.2831853, .5 - asin(clamp(ray.y, -1., 1.)) / 3.1415927)).rgb;
    float peak = max(haze.r, max(haze.g, haze.b));
    float cloud = smoothstep(.075, .20, peak) * (1. - smoothstep(.60, .90, peak));
    float power = smoothstep(.20, .80, energy);
    vec3 glow = pow(haze, vec3(2.2)) * mix(1., exp2(3.2 * power - 1.35), cloud);
    glow += vec3(.015, .23, .28) * power * power * cloud * peak;
    if (polar && ray.y > 0.) {
      float a = atan(ray.z, ray.x);
      float fold = sin(5. * a) + .39 * sin(13. * a) + .13 * sin(27. * a);
      float y = ray.y - .22 - .065 * fold - .055 * sin(2. * a);
      float k = a + .05 * fold + .03 * sin(5. * ray.y);
      float filaments = .67 + .16 * sin(89. * k) + .12 * sin(167. * k) + .05 * sin(313. * k);
      float curtain = exp(-8. * abs(y)) * smoothstep(-.045, .012, y);
      glow = glow * .48 + mix(vec3(.035, .95, .63), vec3(.46, .22, 1.), smoothstep(.02, .21, y)) * filaments * curtain
        * (.35 + .65 * power) * (.64 + .36 * sin(3. * a));
    }
    float horizon = exp(-5. * abs(ray.y));
    glow /= 1. + .65 * day * max(glow.r, max(glow.g, glow.b));
    glow += day * (vec3(.01, .033, .098) + vec3(.035, .08, .14) * horizon) + vec3(.12, .042, .026) * horizon * 4. * day * (1. - day);
    vec4 point = star(ray, max(length(fwidth(ray)), 1e-5));
    gl_FragColor = vec4(mix(glow, point.rgb * (1. - .45 * day), point.a), 1.);
    #include <colorspace_fragment>
  }`;
const ringAlpha = `
  uniform sampler2D rings;
  float ringAlpha(float r, float lod) {
    float u = (r - ${RING_INNER}) / ${RING_OUTER - RING_INNER};
    return u <= 0. || u >= 1. ? 0. : textureLod(rings, vec2(u, .5), lod).a;
  }`;
const bodyFragment = `
  varying vec3 vRay;
  uniform vec3 centre, pole, east, north, light, rim;
  uniform float size;
  uniform bool ringed, cloudy, ember;
  uniform sampler2D surface, clouds;
  ${ringAlpha}
  void main() {
    vec3 n = normalize(vRay - centre);
    float lat = asin(clamp(dot(n, pole), -1., 1.));
    vec2 uv = vec2(atan(dot(n, north), dot(n, east)) / 6.2831853 + .5, .5 - lat / 3.1415927);
    float lod = log2(max(1., fwidth(lat) * 163.));
    vec3 albedo = pow(textureLod(surface, uv, lod).rgb, vec3(2.2));
    if (cloudy) albedo = mix(albedo, vec3(.92, .96, 1.), pow(textureLod(clouds, uv, lod).r, 2.2) * .88);
    float lit = clamp((dot(n, light) + .08) / 1.08, 0., 1.);
    if (ringed) {
      float along = dot(light, pole);
      float t = abs(along) > 1e-4 ? dot(centre - vRay, pole) / along : -1.;
      if (t > 0.) lit *= 1. - .85 * ringAlpha(length(vRay + light * t - centre) / size, 0.);
    }
    float edge = pow(1. - clamp(dot(n, -normalize(vRay)), 0., 1.), 3.) * (.25 + .75 * clamp(dot(n, light) + .3, 0., 1.));
    vec3 colour = albedo * (.68 * lit + .024) + rim * edge;
    if (ember) colour += albedo * smoothstep(.18, .8, albedo.r) * .65;
    gl_FragColor = vec4(colour, 1.);
    #include <colorspace_fragment>
  }`;
const ringFragment = `
  varying vec3 vRay;
  uniform vec3 centre, pole, light;
  uniform float size;
  ${ringAlpha}
  void main() {
    vec3 offset = (vRay - centre) / size;
    float r = length(offset), lod = log2(max(1., fwidth(r) * 994.));
    float alpha = ringAlpha(r, lod);
    // The half of the rings behind the body: its sphere is met before them on the way from the camera.
    vec3 ray = normalize(vRay);
    float middle = dot(ray, centre), reach = middle * middle - dot(centre, centre) + size * size;
    if (alpha < .002 || (reach > 0. && middle - sqrt(reach) < length(vRay))) discard;
    float toward = dot(offset, light);
    float shadow = toward < 0. && toward * toward - dot(offset, offset) + 1. > 0. ? .08 : 1.;
    vec3 colour = pow(textureLod(rings, vec2((r - ${RING_INNER}) / ${RING_OUTER - RING_INNER}, .5), lod).rgb, vec3(2.2));
    gl_FragColor = vec4(colour * (.45 + .55 * abs(dot(pole, light))) * .5 * shadow, alpha);
    #include <colorspace_fragment>
  }`;

/** A song track's sky behind everything: panorama, stars and planets stand still however far the camera goes. */
export class SongSky {
  readonly group = new THREE.Group();
  private day = {value: 1};
  private textures: THREE.Texture[] = [];

  /** url: an image's address by its number; changed: the view is to be drawn again. */
  constructor(sky: SongSkyData, url: (image: number) => string, changed: () => void) {
    const loader = new THREE.TextureLoader();
    const image = (name: string, mipmaps = true) => {
      const texture = loader.load(url(sky.images[name]), changed);
      texture.flipY = false;                        // (the shaders take v from the top, as AC's)
      texture.wrapS = THREE.RepeatWrapping;
      texture.generateMipmaps = mipmaps;            // (the panorama's seam would show through its smaller copies)
      if (!mipmaps) texture.minFilter = THREE.LinearFilter;
      this.textures.push(texture);
      return {value: texture};
    };
    this.add(new THREE.SphereGeometry(1, 48, 24), {vertexShader: domeVertex, fragmentShader: domeFragment, side: THREE.BackSide,
      uniforms: {nebula: image("nebula", false), day: this.day, energy: {value: sky.energy}, polar: {value: sky.polar}}});
    const rings = image("rings"), clouds = image("clouds");
    for (const planet of sky.planets) {
      const axes = planetAxes(planet), vector = (v: Direction) => ({value: new THREE.Vector3(...v)});
      const uniforms = {centre: vector(planet.centre), pole: vector(planet.pole), light: vector(planet.light),
        size: {value: Math.sin(planet.radius)}, east: {value: axes.east}, north: {value: axes.north}, rings};
      const ringed = planet.kind === "saturn";
      this.add(new THREE.SphereGeometry(1, 64, 32), {vertexShader: bodyVertex, fragmentShader: bodyFragment, uniforms: {...uniforms, clouds,
        surface: image(planet.kind), rim: vector(RIM[planet.kind] ?? [1, 1, 1]), ringed: {value: ringed},
        cloudy: {value: planet.kind === "ocean" || planet.kind === "dune"}, ember: {value: planet.kind === "ember"}}});
      // (blended without being "transparent": three.js would draw it after the track, and so over it)
      if (ringed) this.add(new THREE.RingGeometry(RING_INNER, RING_OUTER, 192), {vertexShader: ringVertex, fragmentShader: ringFragment, uniforms,
        side: THREE.DoubleSide, blending: THREE.CustomBlending, blendSrc: THREE.SrcAlphaFactor, blendDst: THREE.OneMinusSrcAlphaFactor});
    }
  }

  private add(geometry: THREE.BufferGeometry, look: THREE.ShaderMaterialParameters) {
    const part = new THREE.Mesh(geometry, new THREE.ShaderMaterial({...look, depthTest: false, depthWrite: false}));
    part.renderOrder = this.group.children.length - 1000;       // (before the track, one over the other as added)
    part.frustumCulled = false;                                 // (its place is worked out in the shader)
    part.raycast = () => {};
    this.group.add(part);
  }

  setClock(hours: number) { this.day.value = skyDay(hours); }

  dispose() {
    this.group.removeFromParent();
    for (const part of this.group.children as THREE.Mesh[]) { part.geometry.dispose(); (part.material as THREE.Material).dispose(); }
    for (const texture of this.textures) texture.dispose();
  }
}
