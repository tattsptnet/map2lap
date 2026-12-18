import * as THREE from "three";

/** Fixed side elevation, sharing the stock vertices and the selected triangle ranges.
 * The highlight is visible through the shell, so even a brake disc can be located. */
export function garageElevation(renderer: THREE.WebGLRenderer, stock: THREE.Group) {
  const width = 640, height = 256;
  const frame = new ImageData(width, height);
  const pixels = new Uint8Array(frame.data.buffer);
  const target = new THREE.WebGLRenderTarget(width, height, {samples: 4, colorSpace: THREE.SRGBColorSpace});
  const scene = new THREE.Scene(), overlay = new THREE.Group();
  scene.background = new THREE.Color(0x121b1e);
  const base = new THREE.MeshMatcapMaterial({color: 0xb5c9cc, side: THREE.DoubleSide});
  const highlight = new THREE.MeshBasicMaterial({color: 0x56f5da, depthTest: false, side: THREE.DoubleSide});
  for (const mesh of stock.children) {
    if (mesh instanceof THREE.Mesh) scene.add(new THREE.Mesh(mesh.geometry, base));
  }
  const box = new THREE.Box3().setFromObject(scene);
  const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
  // Look down about one degree. Flat splitter faces otherwise disappear edge-on.
  const slope = .02;
  const half = Math.max(size.y + size.x*slope, size.z * height/width, .1) * .55;
  const camera = new THREE.OrthographicCamera(-half*width/height, half*width/height, half, -half, .01, 30);
  camera.position.set(-10, 10*slope, 0).add(centre);
  camera.lookAt(centre);
  scene.add(overlay);
  return {
    draw(canvas: HTMLCanvasElement, selected: THREE.BufferGeometry[]) {
      for (const geometry of selected) {
        const mesh = new THREE.Mesh(geometry, highlight);
        mesh.renderOrder = 1;
        overlay.add(mesh);
      }
      const previous = renderer.getRenderTarget();
      try {
        renderer.setRenderTarget(target);
        renderer.render(scene, camera);
        renderer.readRenderTargetPixels(target, 0, 0, width, height, pixels);
      } finally {
        renderer.setRenderTarget(previous);
        overlay.clear();
      }
      canvas.width = width;
      canvas.height = height;
      canvas.getContext("2d")?.putImageData(frame, 0, 0);
    },
    dispose() {
      target.dispose();
      base.dispose();
      highlight.dispose();
    },
  };
}
