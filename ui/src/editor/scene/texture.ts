import * as THREE from "three";
import {DDSLoader} from "three/addons/loaders/DDSLoader.js";

/** The texture with the file name file from its bytes. */
export async function makeTexture(buf: ArrayBuffer, file: string, anisotropy: number, linear = false) {
  let t: THREE.Texture;
  if (/\.r16$/i.test(file)) {
    const header = new DataView(buf);
    if (header.getUint32(0, true) !== 0x5747324d) throw new Error("Invalid regional ground atlas");
    const width = header.getUint32(4, true), height = header.getUint32(8, true);
    if (!width || !height || buf.byteLength !== 12 + width * height * 2) throw new Error("Invalid regional ground dimensions");
    t = new THREE.DataTexture(new Uint16Array(buf, 12), width, height, THREE.RedFormat, THREE.HalfFloatType);
    t.minFilter = t.magFilter = THREE.NearestFilter; t.generateMipmaps = false;
  } else if (/\.dds$/i.test(file)) {
    const d = trackDds(buf) ?? new DDSLoader().parse(buf, true);
    if (!d.mipmaps.length) throw new Error(`Unsupported DDS texture: ${file}`);
    if (d.format === THREE.RGBAFormat) {
      const pixels = d.mipmaps[0].data;
      t = new THREE.DataTexture(pixels, d.width, d.height, THREE.RGBAFormat,
        pixels instanceof Uint16Array ? THREE.HalfFloatType : THREE.UnsignedByteType);
      t.mipmaps = d.mipmaps;
      t.generateMipmaps = false;
      t.magFilter = THREE.LinearFilter;     // (a DataTexture's is nearest: a 1 m mask texel would show as a square close by)
    } else {
      t = new THREE.CompressedTexture(d.mipmaps, d.width, d.height, d.format as THREE.CompressedPixelFormat);
    }
    t.minFilter = d.mipmapCount > 1 ? THREE.LinearMipmapLinearFilter : THREE.LinearFilter;
  } else {
    const bitmap = await createImageBitmap(new Blob([buf]), {imageOrientation: "none", premultiplyAlpha: "none"});
    t = new THREE.Texture(bitmap);
    t.generateMipmaps = true;
    t.minFilter = THREE.LinearMipmapLinearFilter;
  }
  t.flipY = false;                  // (kn5's uv: from the image's top left, as DirectX reads it)
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = anisotropy;
  t.colorSpace = linear ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

/** Byte width and RGBA channel masks of legacy Kunos luminance and packed RGB textures. Pure. */
function packedPixels(header: DataView) {
  const flags = header.getUint32(80, true), bits = header.getUint32(88, true);
  const masks = [92, 96, 100, 104].map(at => header.getUint32(at, true));
  if ((flags & 0x20000) && (bits === 8 || bits === 16)) {
    // L8 and A8L8 carry the same intensity in all three colour channels.
    masks[1] = masks[2] = masks[0];
  } else if (!(flags & 0x40) || bits !== 16) return null;
  return {bytes: bits / 8, masks};
}

/** Expand one tightly packed DDS mip level into the RGBA bytes sampled by the renderer. Pure. */
function unpackPixels(pixels: Uint8Array | Uint16Array, masks: number[]) {
  const data = new Uint8Array(pixels.length * 4);
  masks.forEach((mask, channel) => {
    const scale = 255 / mask;
    for (let i = 0; i < pixels.length; i++) data[4 * i + channel] = mask ? Math.round((pixels[i] & mask) * scale) : 255;
  });
  return data;
}

/** Read the track writer's and Kunos' DDS formats that DDSLoader skips. Pure. */
function trackDds(buf: ArrayBuffer) {
  const header = new DataView(buf);
  if (buf.byteLength < 128 || header.getUint32(0, true) !== 0x20534444) return null;
  const fourCC = header.getUint32(84, true);
  const half = fourCC === 113;  // D3DFMT_A16B16G16R16F, used for high-precision ground weights.
  const bc7 = fourCC === 0x30315844 && buf.byteLength >= 148 && header.getUint32(128, true) === 98;
  const packed = fourCC === 0 ? packedPixels(header) : null;
  if (!half && !bc7 && !packed) return null;
  const height = header.getUint32(12, true), width = header.getUint32(16, true);
  const count = Math.max(1, header.getUint32(28, true)), mipmaps: THREE.CompressedTextureMipmap[] = [];
  if (!width || !height || count > 1 + Math.floor(Math.log2(Math.max(width, height)))) throw new Error("Invalid DDS dimensions");
  for (let k = 0, at = bc7 ? 148 : 128, w = width, h = height; k < count; k++, w = Math.max(1, w >> 1), h = Math.max(1, h >> 1)) {
    const size = bc7 ? Math.ceil(w / 4) * Math.ceil(h / 4) * 16 : w * h * (packed?.bytes ?? 8);
    if (at + size > buf.byteLength) throw new Error("Invalid DDS texture length");
    const pixels = half || packed?.bytes === 2 ? new Uint16Array(buf, at, size / 2) : new Uint8Array(buf, at, size);
    const data = packed ? unpackPixels(pixels, packed.masks) : pixels;
    mipmaps.push({data, width: w, height: h});
    at += size;
  }
  return {mipmaps, width, height, format: bc7 ? THREE.RGBA_BPTC_Format : THREE.RGBAFormat, mipmapCount: count};
}
