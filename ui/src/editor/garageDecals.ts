/** A personal library is local to this browser. Car drafts carry their own print even after removal. */
export type MyDecal = {id: string; name: string; original: File; image: string};

export async function savedDecals(change?: MyDecal | string): Promise<MyDecal[]> {
  const db = await new Promise<IDBDatabase>((resolve, reject) => {
    const open = indexedDB.open("map2lap.garageDecals", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("symbols", {keyPath: "id"});
    open.onsuccess = () => resolve(open.result);
    open.onerror = () => reject(open.error);
  });
  try {
    return await new Promise<MyDecal[]>((resolve, reject) => {
      const tx = db.transaction("symbols", change ? "readwrite" : "readonly");
      const store = tx.objectStore("symbols");
      if (typeof change === "string") store.delete(change);
      else if (change) store.put(change);
      const all = store.getAll();
      tx.oncomplete = () => resolve(all.result);
      tx.onabort = () => reject(tx.error);
    });
  } finally { db.close(); }
}

/** Decode the original as an isolated image. Only the print-sized PNG travels to the renderer. */
export async function importDecal(original: File): Promise<MyDecal> {
  const extension = original.name.split(".").pop()?.toLowerCase();
  if (!extension || !["svg","png","webp"].includes(extension)) throw new Error("Choose an SVG, PNG or WebP file.");
  const url = URL.createObjectURL(original.slice(0, original.size, extension === "svg" ? "image/svg+xml" : "image/"+extension));
  try {
    const source = new Image();
    source.src = url;
    await source.decode();
    const canvas = document.createElement("canvas");
    // Match the server's 320 px decal canvas, oversampling the largest sidewall print.
    const scale = 320 / Math.max(source.naturalWidth, source.naturalHeight);
    canvas.width = Math.max(1, Math.round(source.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(source.naturalHeight * scale));
    const ctx = canvas.getContext("2d")!;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height);
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    if (!pixels.some((v,i) => i%4 === 3 && v >= 128)) throw new Error("Empty artwork");
    const name = original.name.slice(0, -extension.length-1) || "My symbol";
    return {name, original, image: canvas.toDataURL("image/png"), id: crypto.randomUUID()};
  } catch {
    throw new Error("Could not read the artwork. Choose a visible SVG, PNG or WebP image.");
  } finally { URL.revokeObjectURL(url); }
}
