/** Compare JSON settings independently of key order and omitted optional fields. Pure. */
export function sameSettings(a:unknown,b:unknown):boolean {
  if (a===b) return true;
  if (!a || !b || typeof a!=="object" || typeof b!=="object" || Array.isArray(a)!==Array.isArray(b)) return false;
  const left = a as Record<string,unknown>, right = b as Record<string,unknown>;
  return Object.keys(left).every(k=>sameSettings(left[k],right[k])) &&
    Object.keys(right).every(k=>right[k]===undefined || Object.hasOwn(left,k));
}
