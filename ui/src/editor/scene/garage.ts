import * as THREE from "three";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {GLTFLoader} from "three/addons/loaders/GLTFLoader.js";
import {batches, type Wheel} from "./raceCarAssets";
import {fetchBytes} from "./requests";
import {makeTexture} from "./texture";
import {oneByOne} from "./taskQueue";
import {studio, contactPatch} from "./garageStudio";
import {garageElevation} from "./garageElevation";
import {TyreTreads, treadGeometry} from "./garageTread";
import {BodyPrints, anchor} from "./garageBodyDecals";
import type {BodyDecal, DecalAnchor, DecalDesign} from "./garagePaint";
import {SidewallPrints} from "./garageSidewall";
import {tintedPart, Spray} from "./garageSpray";
import {CentreCaps} from "./garageCaps";
import {WheelSizing, measureWheels, type Axle, type Dimensions, type Sizes} from "./garageSize";
import {StancePreview, type Stance, type Adjustment} from "./garageStance";
import {RollerBench, benchLift, type BenchDrive} from "./garageBench";
import {WheelSpin} from "./garageSpin";
import {GarageHover} from "./garageHover";
import {paintValues, type BrakePart, type Brakes, type Coats, type Caps, type Rims, type Finish, type PaintPick, type PaintRegion, type Sidewalls, type Treads} from "./garagePaint";
import {assemblySpread, PartLayout, type Piece, type PieceInfo, type Inspection} from "./garageLayout";

interface Paint {embeddedMask?:boolean; pigment?: string | null; name: string; shader: string; map: string | null; detail: string | null; detailMid?:number; repeat: number;
  blend: boolean; cutoff: number; stockTint?:string; mattePlaceholder?:boolean; baseColor?: string | null; coat?: Finish; kit?: {metalness: number; roughness: number}}
export type Compound = {name: string; widthLimits?: Record<Axle,number>;
  sizes: Partial<Record<Axle, Pick<Dimensions,"width" | "diameter" | "rim">>>};
export type SuspensionAxle = {type:string; geometry?:import("../../components/suspensionGeometry").SuspensionGeometry; controls:(keyof Adjustment)[]; values:Record<string,number>; setup:Record<string,"left" | "right" | "both">};
export type DriverAid = {levels?:boolean; hz:number; slip:number; minimum?:number|null};
export type Retrofit = Record<"tc"|"abs",DriverAid>;
export interface Appearance {retrofit?:Retrofit|null; gearWarning?:string|null; transmission?:boolean; engine?:boolean; suspension?: {front:SuspensionAxle; rear:SuspensionAxle};
  changes?:Record<string,string[]>; tyreCompoundChanged?:boolean;
  compound?: number; compounds?: Compound[]; geometry: string; materials: Paint[]; skins: string[]; skin: string; tuning: boolean; paintable: boolean}
export type Angle = "Front" | "Rear" | "Side" | "Reset";

/** Same studio response on the GLB and the re-opened KN5. Keep graphite matte under the overhead strips. */
function kitFinish(material: THREE.MeshStandardMaterial, name: string) {
  material.envMapIntensity = .4;
  material.roughness = Math.max(name.endsWith("Graphite") ? .72 : .45, material.roughness);
  return material;
}

function finish({name, shader, blend, cutoff, repeat, kit, coat, stockTint, mattePlaceholder}: Paint, map: THREE.Texture | null, detail: THREE.Texture | null) {
  if (kit) return kitFinish(new THREE.MeshStandardMaterial({map, ...kit}), name);
  const paint = /paint|bodywork|carrozzeria/i.test(name);
  const glass = /glass|window|vetro|windscreen/i.test(name+shader);
  const metal = /rim|metal|chrome|mirror|disc|alloy/i.test(name);
  const cabin = /^(int_|cockpit|seat|interior)/i.test(name);
  const rubber = /rubber|tyre/i.test(name+shader);
  const tinted = /_M2LT_\d+_[0-9A-F]{6}$/i.test(name);
  const tint = tinted ? 0xffffff : cabin ? 0x747474 : rubber && !name.startsWith("M2LP_Tread_") ? 0xb6b6b6 : 0xffffff;
  const common = {name, map, envMapIntensity: cabin ? .15 : 1, color: stockTint ?? (map ? tint : 0x929e9d),
    transparent: blend, depthWrite: !blend, alphaTest: cutoff,
    roughness: glass ? .09 : metal ? .28 : rubber ? .85 : .49, metalness: metal ? .61 : .04};
  if (mattePlaceholder && !coat) return new THREE.MeshPhysicalMaterial({...common, specularIntensity:0, metalness:0});
  const material = coat ? new THREE.MeshPhysicalMaterial({...common, color: 0xffffff, ...paintValues(coat)}) : paint ? new THREE.MeshPhysicalMaterial({...common, roughness: .28, metalness: .24,
    clearcoat: 1, clearcoatRoughness: .085}) : new THREE.MeshStandardMaterial(common);
  if (map && detail) {
    // AC's main diffuse stores ambient occlusion and decals. Black alpha exposes the
    // underlying flake paint. White alpha keeps the decal intact even across a skin change.
    material.onBeforeCompile = shader => {
      shader.uniforms.paintDetail = {value: detail};
      shader.uniforms.paintRepeat = {value: repeat};
      shader.fragmentShader = "uniform sampler2D paintDetail; uniform float paintRepeat;\n" +
        shader.fragmentShader.replace("#include <map_fragment>", `
          #include <map_fragment>
          diffuseColor.rgb *= mix(texture2D(paintDetail, vMapUv * paintRepeat).rgb, vec3(1.), sampledDiffuseColor.a);
        `);
    };
  }
  return material;
}

function releaseTexture(tex: THREE.Texture | null) {
  if (tex?.image instanceof ImageBitmap) tex.image.close();
  tex?.dispose();
}

function disposeTree(group: THREE.Object3D) {
  const materials = new Set<THREE.MeshStandardMaterial>();
  group.traverse(o => {
    if (o instanceof THREE.Mesh) {
      o.geometry.dispose();
      materials.add(o.material);
    }
  });
  for (const mat of materials) {
    if (mat.map?.image instanceof ImageBitmap) mat.map.image.close();
    mat.map?.dispose();
    mat.dispose();
  }
}

/** A single car and skin. Part swaps keep the camera, textures and model alive. */
export function garageView(canvas: HTMLCanvasElement, url: string, report: (message: string) => void,
                           profile: (pieces: PieceInfo[], stockCount: number) => void, pick: (id?: number, paint?: PaintPick) => void,
                           reportZones: (regions: PaintRegion[]) => void) {
  const abort = new AbortController(), signal = abort.signal;
  const renderer = new THREE.WebGLRenderer({canvas, antialias: true, alpha: false});
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.04;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x161b1f);
  const camera = new THREE.PerspectiveCamera(33, 1, .035, 45);
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.minPolarAngle = .05;
  controls.maxPolarAngle = Math.PI / 2;
  controls.minDistance = 1;
  controls.maxDistance = 9;
  const car = new THREE.Group(), parts = new Map<string, THREE.Group>();
  scene.add(car);
  let frame = 0, ready = false, autoFit = true, angle: Angle = "Reset";
  const layout = new PartLayout(), stock = new THREE.Group(), target = new THREE.Vector3();
  let placeDecal: ((anchor?:DecalAnchor,layer?:number)=>void) | undefined;
  const spray = new Spray(), prints = new SidewallPrints(), hover = new GarageHover();
  const stickers = new BodyPrints(spray,()=>render());
  const treads = new TyreTreads();
  const caps = new CentreCaps(), sizing = new WheelSizing();
  const hubs = new Map<Wheel["corner"],Wheel>();
  let rig:RollerBench|undefined, drive:BenchDrive|undefined;
  let ground = 0;
  spray.group.add(prints.group, caps.group, treads.group);
  const spin = new WheelSpin(), stance = new StancePreview();
  let alignment: Stance = {};
  const rotating = [stock, spray.group, prints.group, treads.group, hover.group];
  let showStock = false;
  let palette: Coats = {}, pickZone: ((id?: PaintPick) => void) | null = null;
  let previewIds: (id: number) => number[];
  let finishes: (Paint & {weave?:THREE.Texture | null})[] = [];
  car.add(stock, layout.group, spray.group, stickers.group, hover.group);
  let inspection: Inspection | null = null, patch: THREE.Mesh | undefined;
  let length = 4.5, focusSize = 0;
  let exploded = false;
  let layoutDirty = false;
  let motion: ((time: number) => void) | undefined;
  const render = () => {
    if (frame || !ready || signal.aborted) return;
    frame = requestAnimationFrame(time => {
      spin.update(time,caps.group,rotating,rig?.advance(time));
      if (layoutDirty && (diagram || inspection)) {
        rebuildLayout();
        present(inspection, diagram, true);
      }
      motion?.(time);
      stance.apply(caps.group,[...rotating,layout.group]);
      stickers.align(inspection ? layout : undefined);
      renderer.render(scene, camera);
      frame = 0;
      if (motion || spin.playing || rig?.moving) render();
    });
  };
  function playback(wheel: Wheel["corner"] | "all" | null, playing: boolean) {
    spin.select(wheel, playing);
    render();
  }
  let closeUp = false;
  function wheelOrbit(active: boolean) {
    controls.enablePan = active;
    controls.maxPolarAngle = Math.PI / 2;
    if (!active) return;
    // The hub is above the floor. Allow looking up at it until the near plane
    // reaches the concrete. Panning or zooming out can also lower the eye.
    const lift = camera.near - Math.min(camera.position.y, controls.target.y);
    if (lift > 0) {
      camera.position.y += lift;
      controls.target.y += lift;
    }
    const clearance = controls.target.y - camera.near;
    controls.maxPolarAngle += Math.asin(Math.min(1, clearance / controls.getDistance()));
  }
  function position(next: Angle) {
    if (closeUp) {
      closeUp = false;
      wheelOrbit(false);
      controls.target.copy(target);
      controls.minDistance = 1;
    }
    angle = next;
    autoFit = true;
    const spread = inspection?.spread ?? 0;
    const direction = {Reset: [1, .37 + .62*spread, -1.14], Side: [1, .13, 0], Front: [.23, .17, -1], Rear: [-.43, .28, 1]}[next];
    const size = focusSize || length * (1 + spread * .52) * (next === "Front" ? .75 : 1);
    const distance = Math.min(controls.maxDistance, Math.max(1.42, 2.14 / camera.aspect) * size);
    camera.position.set(direction[0], direction[1], direction[2]).setLength(distance).add(controls.target);
    controls.update();
    layout.frame(camera, car.position, canvas.clientWidth || 1, canvas.clientHeight || 1, inspection);
    render();
  }
  function bench(next?:BenchDrive) {
    drive=next;
    if (next && rig) {
      rig.set(next);
      render();
      return;
    }
    if (!patch || !next && !rig) return;
    rig?.dispose();
    rig=undefined;
    sizing.ground(car,ground,alignment);
    if (next && hubs.size) {
      rig=new RollerBench([...hubs.values()],car);
      rig.set(next);
      scene.add(rig.group);
      car.position.y+=benchLift;
    }
    controls.target.copy(target);
    if (rig) controls.target.y+=benchLift;
    position(rig ? "Side" : "Reset");
  }
  function focusPaint(ids: number[] | null, keepView = false, tread = false) {
    if (keepView || inspection?.solo || motion) return;
    if (!ids?.length) {
      if (closeUp) position(angle);
      return;
    }
    const {box, corner} = spray.focus(ids, camera.position.clone().sub(car.position));
    if (box.isEmpty()) return;
    const size = box.getSize(new THREE.Vector3());
    box.getCenter(controls.target);
    if (corner) {
      const shift = inspection && layout.wheelOffset(corner, spray.regions[ids[0]]?.zone === "tyres" ? "tyres" : "rims");
      if (shift) controls.target.add(shift);
      stance.focus(controls.target,corner);
    }
    car.localToWorld(controls.target);
    const direction = controls.target.clone().sub(target);
    if (corner) {
      direction.set(corner[0] === "L" ? -1 : 1, 0, 0);
      if (tread) {
        // Look along the exposed shoulder from the nearer bumper, below the wheel arch.
        direction.z = corner[1] === "F" ? -2.2 : 2.2;
        direction.y = -.34;
        controls.target.y -= size.y*.14;
      }
    } else {
      // Look down on horizontal panels and approach doors from their own side.
      direction.y = Math.max(.15, direction.y);
      if (size.y < Math.min(size.x, size.z)) direction.y += direction.length();
    }
    // Leave roughly a sixth of a diameter on each side for the shoulder and wheel arch.
    // For small trim without a hub, keep at least a hand's breadth of context.
    const span = corner ? size.y * 1.36 : Math.max(.18, size.length()) * 1.4;
    const distance = Math.min(controls.maxDistance, 2*span + size.x/2);
    closeUp = true;
    autoFit = false;
    controls.minDistance = .12;
    camera.position.copy(direction).setLength(distance).add(controls.target);
    wheelOrbit(!!corner);
    controls.update();
    layout.closeUp(camera, canvas.clientWidth || 1, canvas.clientHeight || 1, span, distance);
    render();
  }
  function resize() {
    clearHover();
    const {clientWidth: width, clientHeight: height} = canvas;
    if (!width || !height) return;
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setSize(width, height, false);
    if (autoFit) position(angle);
    else layout.resize(camera, width, height);
    render();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(canvas);
  // OrbitControls also starts on a stationary tap to inspect a piece. Keep
  // automatic framing until the driver actually moves the camera.
  let navigating = false;
  controls.addEventListener("start", () => { navigating = true; clearHover(); });
  controls.addEventListener("end", () => { navigating = false; });
  controls.addEventListener("change", () => {
    clearHover();
    if (navigating) autoFit = false;
    if (controls.enablePan) wheelOrbit(true);
    render();
  });
  const ray = new THREE.Raycaster(), point = new THREE.Vector2();
  function hitAt(x: number, y: number): {paint?:PaintPick; piece?:number; point?:THREE.Vector3; offset?:number} {
    const box = canvas.getBoundingClientRect();
    point.set((x-box.left)*2/box.width-1, 1-(y-box.top)*2/box.height);
    ray.setFromCamera(point, camera);
    if (!inspection) return spray.hit(ray, stock, stockRims, caps.group);
    layout.group.updateWorldMatrix(true, true);
    const hit = layout.hit(ray, !!pickZone);
    if (!hit) return {};
    return {piece:hit.id, offset:hit.offset, point:hit.point, paint:spray.resolve(hit.surface,hit.offset,stockRims,hit.point)};
  }
  function decalAnchor(hit:ReturnType<typeof hitAt>) {
    const up = new THREE.Vector3(0,1,0).applyQuaternion(camera.quaternion).applyQuaternion(car.quaternion.clone().invert());
    return anchor(spray,hit,up);
  }
  let hoverFrame = 0, hovered: number | undefined;
  function clearHover() {
    cancelAnimationFrame(hoverFrame);
    hoverFrame = 0;
    stickers.hover();
    if (hovered == null) return;
    hovered = undefined;
    hover.clear();
    render();
  }
  // Mouse motion can outpace rendering. Only raycast the latest position per frame.
  canvas.addEventListener("pointermove", event => {
    if (!ready || motion || (!inspection && !pickZone) || navigating || event.buttons || event.pointerType !== "mouse") return;
    cancelAnimationFrame(hoverFrame);
    hoverFrame = requestAnimationFrame(() => {
      hoverFrame = 0;
      const hit = hitAt(event.clientX, event.clientY);
      if (placeDecal) return stickers.hover(decalAnchor(hit));
      const id = inspection ? hit.piece : typeof hit.paint === "number" ? hit.paint : undefined;
      if (id === hovered) return;
      hover.clear();
      hovered = id;
      if (id != null) {
        if (inspection) layout.preview(id, hover);
        else spray.preview(previewIds(id), hover);
      }
      render();
    });
  }, {signal});
  canvas.addEventListener("pointerleave", clearHover, {signal});
  canvas.addEventListener("pointercancel", clearHover, {signal});
  let start: THREE.Vector2 | undefined;
  canvas.addEventListener("pointerdown", event => {
    start = (inspection || pickZone) && event.button === 0 && event.isPrimary ? new THREE.Vector2(event.clientX, event.clientY) : undefined;
  }, {signal});
  canvas.addEventListener("pointerup", event => {
    if (!start || (!inspection && (!pickZone || rimStatus)) || !ready || !event.isPrimary) return;
    if (point.set(event.clientX, event.clientY).distanceTo(start) > 4) return; // tolerate a slight wobble when tapping a part
    const hit = hitAt(event.clientX, event.clientY);
    if (motion) return;
    if (placeDecal) {
      const location = decalAnchor(hit);
      if (stickers.placing) return placeDecal(location);
      const layer = location && stickers.pick(ray,location);
      if (layer!=null) return placeDecal(location,layer);
      if (hit.paint==null) return;
    }
    if (pickZone) pickZone(hit.paint);
    else if (diagram) pick(hit.piece, hit.paint);
  }, {signal});

  let elevation: ReturnType<typeof garageElevation> | undefined;
  let diagram: HTMLCanvasElement | null = null;
  function inspect(next: Inspection | null, elevationCanvas: HTMLCanvasElement | null, separated: boolean) {
    // Both showroom modes use the same pieces, with zero spread when assembled.
    const switching = exploded !== separated;
    exploded = separated;
    motion = undefined;
    const from = inspection?.spread ?? 0, to = next?.spread ?? 0;
    if (!ready || !switching || from === to || inspection?.solo || next?.solo ||
        matchMedia("(prefers-reduced-motion: reduce)").matches) {
      present(next, elevationCanvas);
      return;
    }
    // Bring every piece back, including hidden ones. Retain the inspector's
    // selection and visibility in React for the next visit.
    const moving = next ?? {...inspection!, selected: undefined, picked: undefined, hidden: new Set<number>()};
    let start: number | undefined;
    motion = time => {
      start ??= time;
      // Allow the tyres to travel their full distance in under a second.
      const progress = (time - start) / 700;
      if (progress >= 1) {
        motion = undefined;
        present(next, elevationCanvas);
      } else {
        present({...moving, spread: assemblySpread(from, to, progress)}, elevationCanvas);
      }
    };
    render();
  }
  function present(next: Inspection | null, elevationCanvas: HTMLCanvasElement | null, rebuilt = false) {
    clearHover();
    const last = inspection;
    const redraw = rebuilt || elevationCanvas !== diagram || !!last !== !!next || last?.selected !== next?.selected ||
      last?.picked !== next?.picked || last?.edits !== next?.edits || last?.hidden !== next?.hidden;
    diagram = elevationCanvas;
    inspection = next;
    if (!patch) return;
    stock.visible = spray.group.visible = !next;
    for (const [key, object] of parts) object.visible = !next && selected.has(key);
    layout.group.visible = !!next;
    patch.visible = !next?.solo;
    if (next) layout.apply(next);
    if (diagram && redraw) {
      elevation ??= garageElevation(renderer, layout.surfaces());
      elevation.draw(diagram, next ? layout.selection() : []);
    }
    const changed = !!last !== !!next || !!last?.solo !== !!next?.solo ||
      next?.solo && (last?.selected !== next.selected || last?.picked !== next.picked);
    // A finish can rebuild the layout (e.g. a colour-matched cap). Keep the
    // driver's orbit and zoom when refreshing the same view.
    if ((rebuilt && autoFit) || changed || last?.spread !== next?.spread || (!closeUp && last?.edits !== next?.edits)) {
      const leaveWheel = closeUp;
      closeUp = false;
      wheelOrbit(false);
      focusSize = 0;
      controls.target.copy(target);
      if (next?.solo) {
        const bounds = layout.bounds();
        if (!bounds.isEmpty()) {
          bounds.getCenter(controls.target).add(car.position);
          const size = bounds.getSize(new THREE.Vector3());
          focusSize = Math.max(.18, size.x, size.y, size.z);
        }
      } else if (next) controls.target.y += .33*next.spread;
      controls.minDistance = focusSize ? .12 : 1;
      if (autoFit || leaveWheel || last?.solo || next?.solo) position(angle);
      else controls.update();
    }
    render();
  }
  let releaseStudio: (() => void) | undefined;
  let selected = new Set<string>();
  const inflight = new Set<string>();
  type Surface = THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>;
  type BrakeSurface = {mesh:Surface; corner:Wheel["corner"]; role:BrakePart} &
    ({index:number} | {spec:Paint & {weave?:THREE.Texture}});
  const stockBrakes = new Map<Surface,BrakeSurface>();
  let fittedBrakes: BrakeSurface[] = [];
  let brakeDesign: Brakes | undefined, hideRims = false;
  const stockRims = new Map<Surface, Wheel["corner"]>();
  const originals: {mesh: Surface; ranges: Piece[]; material: number; start: number}[] = [];
  const overlays: {source: Surface; mesh: Surface; offsets: number[]}[] = [];
  let fitted: {mesh: Surface; corner: Wheel["corner"]; counts: number[]}[] = [];
  let splitter = "stock";

  // Only rebuild the inspector when the geometry changes. While a slider is
  // moving in Customize, defer the measurements until the showroom reopens.
  function rebuildLayout() {
    layoutDirty = false;
    clearHover();
    hover.reset();
    elevation?.dispose();
    elevation = undefined;
    layout.reset();
    const replacements = showStock ? [] : fitted;
    const corners = new Set(replacements.map(r => r.corner));
    for (const {mesh, ranges, material, start} of originals) {
      if (!showStock && fittedBrakes.length && stockBrakes.has(mesh)) continue;
      const corner = stockRims.get(mesh);
      if (!corner || !corners.has(corner)) layout.add(mesh, ranges, material, start);
    }
    if (!showStock) for (const {mesh, role, corner} of fittedBrakes) {
      layout.add(mesh, [[mesh.geometry.index!.count,"brakes","name"]], -1, (role === "discs" ? "Disc" : "Caliper")+" · "+corner);
    }
    for (const {mesh, counts, corner} of replacements) layout.rim(mesh, counts, corner);
    for (const {source,mesh,offsets} of overlays) layout.overlay(source,mesh,offsets);
    for (const mesh of caps.group.children) if (mesh instanceof THREE.Mesh) {
      mesh.updateMatrix();
      mesh.userData.corner = mesh.name;
      mesh.userData.cap = mesh.name;
      layout.mount(mesh,mesh.matrix,"rims","Centre cap · "+mesh.name);
    }
    car.updateWorldMatrix(true,true);
    const inverse = car.matrixWorld.clone().invert();
    for (const key of selected) parts.get(key)?.traverse(mesh => {
      if (mesh instanceof THREE.Mesh) layout.mount(mesh, inverse.clone().multiply(mesh.matrixWorld),
        key === splitter ? "splitter" : "rear_wing", mesh.material.name || key);
    });
    profile([...layout.profile], originals.reduce((total,row) => total+row.ranges.length, 0));
  }
  let failure = "", brakeStatus = "", rimStatus = "", capStatus = "", printError = "", treadError = "", painting = true;
  function status() {
    if (signal.aborted) return;
    report(failure || brakeStatus || rimStatus || capStatus || printError || treadError || (!ready ? "Preparing showroom…" : painting ? "Applying livery…" :
      [...selected].some(key => !parts.has(key)) ? "Fitting parts…" : ""));
  }
  async function fit(key: string) {
    inflight.add(key);
    try {
      const bytes = await fetchBytes("/api/garage/parts/"+key, signal);
      const group = (await new GLTFLoader().parseAsync(bytes, "")).scene;
      if (signal.aborted) { disposeTree(group); return; }
      group.rotation.y = Math.PI;   // Same +Z to -Z transform as the car mesh batches.
      group.traverse(o => { if (o instanceof THREE.Mesh) {
        o.castShadow = o.receiveShadow = true;
        kitFinish(o.material, o.material.name);
      } });
      group.visible = !inspection && selected.has(key);
      car.add(group);
      parts.set(key, group);
      if (selected.has(key)) layoutDirty = true;
      render();
    } catch {
      if (selected.has(key)) failure = "Part preview failed. Reselect the part to retry.";
    } finally {
      inflight.delete(key);
      status();
    }
  }
  function select(front: string, rear: string) {
    splitter = front;
    layoutDirty = true;
    selected = new Set([front, rear].filter(k => k !== "stock"));
    if (ready && !painting) failure = "";
    for (const [key, object] of parts) object.visible = !inspection && selected.has(key);
    for (const key of selected) if (!parts.has(key) && !inflight.has(key)) void fit(key);
    render();
    status();
  }
  const images = new Map<string, Promise<THREE.Texture | null>>();
  const turn = oneByOne(5);
  function texture(url: string) {
    if (!images.has(url)) images.set(url, turn(async () => {
      const file = new URL(url, location.href).searchParams.get("file")!;
      const tex = await makeTexture(await fetchBytes(url, signal), file, 4);
      if (signal.aborted) {
        if (tex.image instanceof ImageBitmap) tex.image.close();
        tex.dispose();
        return null;
      }
      return tex;
    }).catch(() => null));
    return images.get(url)!;
  }
  const surfaces = new Map<number, THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>[]>();
  async function load() {
    const model = batches(await fetchBytes(url, signal));
    signal.throwIfAborted();
    releaseStudio = studio(renderer, scene);
    measureWheels(model);
    const placeholder = new THREE.MeshStandardMaterial();
    let start = 0;
    for (const {geometry, material, pieces, paint, paintStart, solidPanels, details, detailStart, wheel, upright, rim, tread, brake} of model) {
      const mesh = new THREE.Mesh(geometry, placeholder);
      if (wheel) {
        spin.mount(mesh,wheel);
        hubs.set(wheel.corner,wheel);
      }
      const hub = wheel ?? upright;
      if (hub) stance.mount(mesh,hub);
      if (brake && hub) {
        mesh.userData.brake = brake;
        stockBrakes.set(mesh,{mesh,role:brake,corner:hub.corner,index:material});
      }
      if (wheel && rim) stockRims.set(mesh, wheel.corner);
      spray.add(mesh, material, start, paint, wheel ?? upright, paintStart, undefined,
        details && detailStart != null ? {start:detailStart,rows:details} : undefined);
      if (solidPanels && paintStart != null) {
        for (const [i,colour] of Object.entries(solidPanels)) {
          const id = paint?.[Number(i)][5]?.id ?? paintStart+Number(i);
          spray.regions[id].solid = colour;
        }
      }
      const rubber = !!paint?.some(([,zone]) => zone === "tyres");
      if (wheel && tread && paint && paintStart != null && rubber) {
        const offsets: number[] = [];
        const band = treadGeometry(geometry, wheel.pivot, tread, offsets);
        const first = paint.findIndex(([,zone]) => zone === "tyres");
        overlays.push({source:mesh, mesh:treads.add(band, wheel.corner, paintStart+first), offsets});
        sizing.add(band, wheel, true);
        for (let i=0; i<paint.length; i++) if (paint[i][1] === "tyres") spray.regions[paintStart+i].tread = true;
      }
      if (wheel?.sidewall && rubber) {
        const print = prints.add(geometry, wheel);
        if (print) overlays.push({source:mesh, ...print});
      }
      if (wheel && (rim || rubber)) sizing.add(geometry, wheel, rubber);
      const ranges: Piece[] = pieces ?? [[geometry.index!.count, "body", "other"]];
      originals.push({mesh, ranges, material, start});
      start += ranges.length;
      if (!surfaces.has(material)) surfaces.set(material, []);
      surfaces.get(material)!.push(mesh);
      stock.add(mesh);
    }
    for (const {mesh,source} of overlays) mesh.pivot = source.pivot;
    const box = new THREE.Box3().setFromObject(stock);
    ground = -box.min.y;
    sizing.ground(car,ground,alignment);
    length = Math.max(box.max.z-box.min.z, box.max.x-box.min.x);
    patch = contactPatch(box);
    scene.add(patch);
    rebuildLayout();
    reportZones([...spray.regions]);
    target.set((box.max.x+box.min.x)/2, .39*(box.max.y-box.min.y), (box.max.z+box.min.z)/2);
    present(inspection, diagram, true);
    resize();
    position(angle);
    if (drive) bench(drive);
  }
  const loaded = load();
  async function loadMaps(parts: {finish:Paint}[], maps:Map<string, THREE.Texture>, pending:AbortSignal) {
    const urls = new Set(parts.flatMap(({finish}) => [finish.map, finish.detail]));
    for (const name of urls) {
      if (!name) continue;
      const bytes = await fetchBytes(name, pending);
      maps.set(name, await makeTexture(bytes, new URL(name, location.href).searchParams.get("file")!, 4));
      pending.throwIfAborted();
    }
  }

  let brakeRequest: AbortController | undefined;
  let brakeTextures = new Map<string, THREE.Texture>();
  const originalsByMesh = new Map<Surface, THREE.MeshStandardMaterial>();
  function restoreBrakes() {
    for (const [mesh, material] of originalsByMesh) {
      mesh.material.dispose();
      mesh.material = material;
    }
    originalsByMesh.clear();
  }
  function applyBrakes() {
    restoreBrakes();
    const fitted = !showStock && !!fittedBrakes.length;
    for (const mesh of stockBrakes.keys()) mesh.visible = !fitted;
    for (const {mesh} of fittedBrakes) mesh.visible = fitted;
    if (showStock || !brakeDesign) return;
    for (const part of fitted ? fittedBrakes : stockBrakes.values()) {
      const {mesh,role,corner} = part;
      const color = brakeDesign[role]?.[corner];
      const base = mesh.material;
      if (!color || base.alphaTest || base.transparent) continue;
      originalsByMesh.set(mesh, base);
      mesh.material = tintedPart(base,color,"index" in part ? finishes[part.index] : part.spec);
    }
  }
  function clearBrakes() {
    restoreBrakes();
    for (const {mesh} of fittedBrakes) {
      stock.remove(mesh);
      mesh.material.dispose();
      mesh.geometry.dispose();
    }
    fittedBrakes = [];
    for (const texture of brakeTextures.values()) releaseTexture(texture);
    brakeTextures.clear();
  }
  async function fitBrakes(source:string) {
    if (!source && !brakeRequest) return;
    brakeRequest?.abort();
    brakeRequest = new AbortController();
    const pending = AbortSignal.any([signal, brakeRequest.signal]);
    const maps = new Map<string, THREE.Texture>();
    brakeStatus = source ? "Fitting brakes…" : "";
    status();
    try {
      await loaded;
      pending.throwIfAborted();
      type Hub = Pick<Wheel,"corner"|"pivot">;
      const endpoint = new URL("brakes?"+new URLSearchParams({source}),new URL(url,location.href));
      const rows = source ? batches<{finish:Paint; brake:BrakePart; wheel?:Hub; upright?:Hub}>(
        await fetchBytes(endpoint.href,pending,{tries:1})) : [];
      await loadMaps(rows,maps,pending);
      pending.throwIfAborted();
      clearBrakes();
      brakeTextures = maps;
      for (const {geometry,finish:spec,brake, wheel, upright} of rows) {
        const mat = finish(spec,maps.get(spec.map ?? "") ?? null,maps.get(spec.detail ?? "") ?? null);
        const mesh = new THREE.Mesh(geometry,mat);
        mesh.castShadow = mesh.receiveShadow = !spec.blend;
        if (wheel) spin.mount(mesh,wheel);
        stance.mount(mesh,(wheel ?? upright)!);
        stock.add(mesh);
        mesh.userData.brake = brake;
        fittedBrakes.push({mesh,corner:(wheel ?? upright)!.corner,role:brake,spec:{...spec,weave:maps.get(spec.detail ?? "")}});
      }
      applyBrakes();
      layoutDirty = true;
      if (!source) brakeRequest = undefined;
      brakeStatus = "";
    } catch {
      for (const texture of maps.values()) releaseTexture(texture);
      if (pending.aborted) return;
      brakeStatus = "Cannot fit this brake set. Choose another set or restore the original brakes.";
    }
    status();
    render();
  }

  let rimRequest: AbortController | undefined;
  let rimTextures = new Map<string, THREE.Texture>();
  async function fitRims(query: string) {
    if (!query && !rimRequest) return;
    rimRequest?.abort();
    rimRequest = new AbortController();
    const pending = AbortSignal.any([signal, rimRequest.signal]);
    const maps = new Map<string, THREE.Texture>();
    rimStatus = query ? "Fitting rims…" : "";
    status();
    try {
      await loaded;
      pending.throwIfAborted();
      const parts = query ? batches<{finish: Paint; counts: number[]; start: number; revision: string; wheel: Pick<Wheel, "corner" | "pivot">}>(
        await fetchBytes(new URL("rims?"+query, new URL(url, location.href)).href, pending)) : [];
      await loadMaps(parts, maps, pending);
      const inserts = parts.map(({geometry, finish: spec, wheel, counts, start, revision}) => {
        const original = finish(spec, maps.get(spec.map ?? "") ?? null, maps.get(spec.detail ?? "") ?? null);
        const mesh = new THREE.Mesh(geometry, original);
        spin.mount(mesh,wheel);
        stance.mount(mesh,wheel);
        mesh.castShadow = mesh.receiveShadow = !spec.blend;
        return {mesh, corner: wheel.corner, counts, start, revision, color: spec.baseColor, masked: !!spec.detail};
      });
      clearHover();
      hover.reset();
      spray.replaceRims(stock, stockRims, inserts);
      sizing.replace(inserts);
      fitted = inserts;
      layoutDirty = true;
      reportZones([...spray.regions]);
      for (const image of rimTextures.values()) releaseTexture(image);
      rimTextures = maps;
      if (ready) applyPaint();
      if (!query) rimRequest = undefined;
      rimStatus = "";
    } catch {
      for (const image of maps.values()) releaseTexture(image);
      if (pending.aborted) return;
      rimStatus = "Cannot fit these rims. Choose another design or restore the original rims.";
    }
    status();
    render();
  }
  let revision = 0;
  async function paint(info: Appearance) {
    const request = ++revision;
    painting = true;
    status();
    try {
      await loaded;
      if (request !== revision || signal.aborted) return;
      const used = new Set<string>();
      for (const index of surfaces.keys()) {
        const {map, detail} = info.materials[index];
        if (map) used.add(map);
        if (detail) used.add(detail);
      }
      const maps = new Map(await Promise.all([...used].map(async name => [name, await texture(name)] as const)));
      if (request !== revision || signal.aborted) return;
      restoreBrakes();
      for (const [index, meshes] of surfaces) {
        const spec = info.materials[index];
        const mat = finish(spec, maps.get(spec.map ?? "") ?? null, maps.get(spec.detail ?? "") ?? null);
        meshes[0].material.dispose();
        for (const mesh of meshes) {
          mesh.material = mat;
          mesh.castShadow = mesh.receiveShadow = !spec.blend;
        }
      }
      // An entire paint catalogue can exceed GPU memory. Keep the current skin and shared maps only.
      for (const [name, pending] of images) if (!used.has(name)) {
        images.delete(name);
        void pending.then(releaseTexture);
      }
      finishes = info.materials.map(spec => ({...spec, weave:spec.detail ? maps.get(spec.detail) : null}));
      applyPaint();
      ready = true;
      painting = false;
      status();
      render();
    } catch {
      if (!signal.aborted) { failure = "Could not load this car in 3D. Select another model."; status(); }
    }
  }
  function applyPaint() {
    spray.apply(palette, finishes, showStock, stockRims, hideRims);
    caps.group.visible = !hideRims;
    applyBrakes();
    layout.paint(spray.painted);
    if (inspection && !layoutDirty) layout.apply(inspection);
  }
  function respray(coats: Coats, selectZone: ((id?: PaintPick) => void) | null, preview: (id: number) => number[],
                   original: boolean, hide: boolean, brakes?: Brakes) {
    hideRims = hide;
    brakeDesign = brakes;
    if (showStock !== original && (fitted.length || fittedBrakes.length)) layoutDirty = true;
    showStock = original;
    if (!placeDecal) clearHover();
    pickZone = selectZone;
    previewIds = preview;
    palette = coats;
    if (ready) applyPaint();
    render();
  }
  function fitCaps(model: string, rims: Rims, designs: Caps) {
    caps.apply(model, rims, designs, () => {
      sizing.caps(caps.group);
      layoutDirty = true;
      render();
    }, text => { capStatus = text; status(); });
  }
  let wheelSetup = "";
  function resizeWheels(sizes: Sizes, edits: Stance) {
    // Each colour edit reparses the entire draft, including unchanged axle settings.
    const setup = JSON.stringify([sizes, edits]);
    if (setup === wheelSetup) return;
    wheelSetup = setup;
    alignment = edits;
    stance.set(edits);
    sizing.apply(sizes);
    sizing.caps(caps.group);
    // Keep the car transform neutral until the initial model bounds are measured.
    if (!patch) return;
    sizing.ground(car, ground, alignment);
    if (rig) car.position.y+=benchLift;
    layoutDirty = true;
    render();
  }
  function renderOverlay() {
    if (inspection && !layoutDirty) layout.apply(inspection);
    render();
  }
  function mark(designs: Sidewalls) {
    if (!signal.aborted) prints.apply(designs, renderOverlay, error => { printError = error; status(); });
  }
  function tread(styles: Treads, coats: Coats) {
    void treads.apply(styles, coats, signal, renderOverlay, error => { treadError = error; status(); });
  }
  function decals(designs:BodyDecal[], report:(message:string)=>void, place?:(anchor?:DecalAnchor,layer?:number)=>void,
                  preview?:DecalDesign, index?:number) {
    if (!!placeDecal !== !!place) clearHover();
    placeDecal = place;
    stickers.apply(designs,report,preview,index);
  }
  return {decals, select, paint, tread, playback, bench, resizeWheels, fitRims, fitBrakes, fitCaps, position, inspect, respray, focusPaint, mark, dispose() {
    abort.abort();
    clearHover();
    cancelAnimationFrame(frame);
    observer.disconnect();
    controls.dispose();
    rig?.dispose();
    releaseStudio?.();
    elevation?.dispose();
    layout.dispose();
    hover.dispose();
    caps.dispose();
    stickers.dispose();
    prints.dispose();
    treads.dispose();
    clearBrakes();
    spray.replaceRims(stock, stockRims, []);
    for (const image of rimTextures.values()) releaseTexture(image);
    spray.dispose();
    for (const pending of images.values()) void pending.then(releaseTexture);
    stock.traverse(child => { if (child instanceof THREE.Mesh) child.material.map = null; });
    disposeTree(car);
    for (const child of scene.children) if (child instanceof THREE.Mesh) disposeTree(child);
    renderer.dispose();
  }};
}
