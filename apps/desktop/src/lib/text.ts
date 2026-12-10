const FOLD: Record<string, string> = { ç: "c", ğ: "g", ı: "i", ö: "o", ş: "s", ü: "u", â: "a", î: "i", û: "u" };

/**
 * Client-side twin of the backend's `webyuz_backend.text.search_key`: Turkish
 * lower-casing (İ→i, I→ı), Turkish letters folded, other accents stripped and
 * whitespace collapsed, so "İMPLANT" and "implant" and "ımplant" match.
 */
export function searchKey(text: string): string {
  const lowered = text.toLocaleLowerCase("tr-TR").replace(/[çğıöşüâîû]/g, (c) => FOLD[c] ?? c);
  return lowered.normalize("NFKD").replace(/\p{M}/gu, "").split(/\s+/).filter(Boolean).join(" ");
}
