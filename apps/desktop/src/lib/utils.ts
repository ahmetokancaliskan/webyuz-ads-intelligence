import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

const MICROS = 1_000_000;

/** Format integer micros in a single currency. Never mixes currencies. */
export function formatMicros(micros: number | null | undefined, currency: string | null | undefined, locale = "tr-TR"): string {
  if (micros == null) return "—";
  if (!currency) return (micros / MICROS).toLocaleString(locale, { maximumFractionDigits: 2 });
  return new Intl.NumberFormat(locale, { style: "currency", currency, maximumFractionDigits: 2 }).format(micros / MICROS);
}

/** Parse a user-typed decimal ("1.250,50" or "1250.50") into integer micros. */
export function parseAmountToMicros(input: string): number | null {
  const s = input.trim().replace(/\s/g, "");
  if (s === "") return null;
  let normalised = s;
  if (s.includes(",") && s.includes(".")) {
    normalised = s.lastIndexOf(",") > s.lastIndexOf(".") ? s.replace(/\./g, "").replace(",", ".") : s.replace(/,/g, "");
  } else if (s.includes(",")) {
    normalised = s.replace(",", ".");
  } else if (/^\d{1,3}(\.\d{3})+$/.test(s)) {
    // Turkish thousands grouping: "15.000" means fifteen thousand
    normalised = s.replace(/\./g, "");
  }
  if (!/^\d+(\.\d{1,6})?$/.test(normalised)) return Number.NaN;
  const [whole = "0", frac = ""] = normalised.split(".");
  return Number(whole) * MICROS + Number((frac + "000000").slice(0, 6));
}

export function microsToInput(micros: number | null | undefined): string {
  if (micros == null) return "";
  return (micros / MICROS).toString().replace(".", ",");
}

/** 1234567890 -> 123-456-7890 */
export function formatCustomerId(id: string): string {
  const d = id.replace(/\D/g, "");
  return d.length === 10 ? `${d.slice(0, 3)}-${d.slice(3, 6)}-${d.slice(6)}` : id;
}

export function splitList(input: string): string[] {
  return input
    .split(/[,\n]/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function formatDateTime(iso: string, locale = "tr-TR"): string {
  return new Date(iso).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 ** 2).toFixed(1)} MB`;
}
