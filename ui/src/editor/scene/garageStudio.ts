import * as THREE from "three";

/** A wall of the service bay. The shutter is lit from above and the painted line runs around the room. */
function wallTexture(bay: number) {
  const canvas = document.createElement("canvas");
  canvas.width = 2048;
  canvas.height = 768;
  const c = canvas.getContext("2d")!;
  function rect(fill: string | CanvasGradient, x: number, y: number, w: number, h: number) {
    c.fillStyle = fill;
    c.fillRect(x, y, w, h);
  }
  const shade = c.createLinearGradient(0, 0, 0, 768);
  shade.addColorStop(0, "#111718");
  shade.addColorStop(.58, "#374041");
  shade.addColorStop(1, "#161d1f");
  rect(shade, 0, 0, 2048, 768);
  for (let x = 0; x < 2048; x += 128) {
    rect("#101416", x, 0, 2, 768);
    rect("#445051", x+2, 0, 1, 768);
  }
  rect("#1c2425", 0, 567, 2048, 175);
  rect("#19796f", 0, 548, 2048, 19);
  rect("#111719", 0, 741, 2048, 27);
  rect("#111719", 638, 221, 772, 547);
  for (let y = 238; y < 760; y += 16) {
    rect("#303738", 661, y, 726, 14);
    rect("#424a4b", 661, y, 726, 2);
    rect("#161e21", 661, y+13, 726, 3);
  }
  c.fillStyle = "#798585";
  c.font = "bold 166px sans-serif";
  c.fillText("0"+bay, 874, 548);
  for (const x of [324, 1724]) {
    const glow = c.createRadialGradient(x, 332, 1, x, 332, 375);
    glow.addColorStop(0, "#bbdcdf44");
    glow.addColorStop(1, "#bbdcdf00");
    rect(glow, x-380, 0, 760, 760);
    rect("#101719", x-19, 300, 38, 334);
    c.shadowBlur = 28;
    c.shadowColor = "#a3f6f2";
    rect("#d2ebeb", x-8, 309, 16, 316);
    c.shadowBlur = 0;
  }
  const map = new THREE.CanvasTexture(canvas);
  map.colorSpace = THREE.SRGBColorSpace;
  return map;
}

/** Worn concrete with expansion joints. Seeded grain keeps the floor still through a skin change. */
function floorTexture() {
  const side = 512, pixels = new Uint8Array(side * side * 4);
  let seed = 113;
  for (let i = 0; i < side*side; i++) {
    seed = Math.imul(1664525, seed) + 1013904223 | 0;
    const value = i % side === 0 || i < side ? 23 : 50 + (seed >> 28);
    pixels.set([value, value+4, value+6, 255], i*4);
  }
  const map = new THREE.DataTexture(pixels, side, side);
  map.colorSpace = THREE.SRGBColorSpace;
  map.wrapS = map.wrapT = THREE.RepeatWrapping;
  map.repeat.set(10, 10);
  map.generateMipmaps = true;
  map.minFilter = THREE.LinearMipmapLinearFilter;
  map.magFilter = THREE.LinearFilter;
  map.anisotropy = 4;
  map.needsUpdate = true;
  return map;
}

/** Construct a stationary workshop, including the surrounding strip lights reflected by the paint. */
export function studio(renderer: THREE.WebGLRenderer, scene: THREE.Scene) {
  const room = new THREE.Group();
  scene.add(room);
  const slab = new THREE.BoxGeometry();
  function box(x: number, y: number, z: number, w: number, h: number, d: number, color: THREE.ColorRepresentation) {
    const mesh = new THREE.Mesh(slab, new THREE.MeshBasicMaterial({color}));
    mesh.position.set(x, y, z);
    mesh.scale.set(w, h, d);
    room.add(mesh);
    return mesh;
  }
  const reflections: THREE.Object3D[] = [];
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(20, 20),
    new THREE.MeshStandardMaterial({map: floorTexture(), roughness: .74, metalness: .26, envMapIntensity: .34}));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  room.add(floor);
  for (let i = 0; i < 4; i++) {
    const wall = new THREE.Mesh(new THREE.PlaneGeometry(20, 7.5),
      new THREE.MeshBasicMaterial({map: wallTexture(i+1)}));
    wall.rotation.y = Math.PI * i / 2;
    wall.position.set(0, 3.75, -10).applyAxisAngle(new THREE.Vector3(0, 1, 0), wall.rotation.y);
    room.add(wall);
  }
  // The camera can orbit above the ceiling. Keep overhead cards in the paint reflections only.
  reflections.push(box(0, 7.5, 0, 20, .1, 20, 0x14191c));
  for (const s of [-1, 1]) {
    // Broad softboxes for the rolling body highlight, narrow strips for the glass.
    for (const z of [-3.1, 0, 3.1]) {
      reflections.push(box(2.6*s, 4.65, z, 1.45, .05, 2.85, new THREE.Color(6, 6.4, 7)));
    }
    reflections.push(box(6*s, 2.82, 0, .06, .16, 9.5, new THREE.Color(4.5, 5, 5)));
    reflections.push(box(0, 3.04, 7*s, 10, .16, .08, new THREE.Color(4, 4, 3.8)));
    for (const t of [-1, 1]) {
      box(1.43*s, .001, 2.78*t, .052, .002, .69, 0x97aaa6);
      box(1.25*s, .001, 3.1*t, .39, .002, .052, 0x97aaa6);
    }
  }
  const hemi = new THREE.HemisphereLight(0xe4f3ff, 0x768289, 1.15);
  const key = new THREE.DirectionalLight(0xfff5e6, 1.65);
  key.position.set(4, 7, -4);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  Object.assign(key.shadow.camera, {left: -3.5, right: 3.5, top: 3.5, bottom: -3.5, near: .5, far: 17});
  key.shadow.normalBias = .008;
  key.shadow.radius = 5;
  const rim = new THREE.DirectionalLight(0xc9deff, .94);
  rim.position.set(-4, 2, 3);
  scene.add(hemi, key, rim);
  const pmrem = new THREE.PMREMGenerator(renderer);
  const light = pmrem.fromScene(scene, 0, .1, 30, {size: 128, position: new THREE.Vector3(0, 1, 0)});
  pmrem.dispose();
  for (const card of reflections) card.visible = false;
  scene.environment = light.texture;
  scene.environmentIntensity = .66;
  return () => {
    key.shadow.dispose();
    light.dispose();
    room.traverse(child => {
      if (!(child instanceof THREE.Mesh)) return;
      child.geometry.dispose();
      child.material.map?.dispose();
      child.material.dispose();
    });
  };
}

/** A soft contact patch centred on the tyres, independent of the key light. */
export function contactPatch(bounds: THREE.Box3) {
  const size = bounds.getSize(new THREE.Vector3()), centre = bounds.getCenter(new THREE.Vector3());
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 512;
  const ctx = canvas.getContext("2d")!;
  ctx.filter = "blur(15px)";
  ctx.fillStyle = "rgba(0,0,0,.92)";
  ctx.fillRect(40, 54, 176, 404);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(size.x*1.4, size.z*1.2),
    new THREE.MeshBasicMaterial({map: new THREE.CanvasTexture(canvas), transparent: true, depthWrite: false}));
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(centre.x, .004, centre.z);
  return mesh;
}
