import * as THREE from "three";

/** A transient tint over visible triangles. Reuse the stock positions and one scratch index per touched mesh. */
export class GarageHover {
  readonly group = new THREE.Group();
  private readonly copies = new Map<THREE.Mesh, THREE.Mesh>();
  private readonly tint = new THREE.MeshBasicMaterial({
    color: 0x59efdb, transparent: true, opacity: .16, toneMapped: false, depthWrite: false,
    polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1, side: THREE.DoubleSide,
  });

  add(source: THREE.Mesh, indices: THREE.TypedArray, shift = source.position) {
    let copy = this.copies.get(source);
    if (!copy) {
      const geometry = new THREE.BufferGeometry();
      geometry.setAttribute("position", source.geometry.attributes.position);
      const index = source.geometry.index!;
      geometry.setIndex(new THREE.BufferAttribute(index.array.slice(), 1).setUsage(THREE.DynamicDrawUsage));
      copy = new THREE.Mesh(geometry, this.tint);
      this.copies.set(source, copy);
    }
    const geometry = copy.geometry;
    if (!copy.parent) {
      copy.position.copy(shift);
      geometry.setDrawRange(0, 0);
      this.group.add(copy);
    }
    geometry.index!.array.set(indices, geometry.drawRange.count);
    geometry.drawRange.count += indices.length;
    geometry.index!.needsUpdate = true;
  }

  clear() { this.group.clear(); }

  reset() {
    this.clear();
    for (const mesh of this.copies.values()) mesh.geometry.dispose();
    this.copies.clear();
  }

  dispose() {
    this.reset();
    this.tint.dispose();
  }
}
