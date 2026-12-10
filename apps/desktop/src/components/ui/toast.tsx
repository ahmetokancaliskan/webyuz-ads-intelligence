import { create } from "zustand";

import { cn } from "@/lib/utils";

interface Toast {
  id: number;
  tone: "success" | "warning" | "danger" | "neutral";
  text: string;
}
const useToasts = create<{ items: Toast[] }>(() => ({ items: [] }));
let seq = 0;

export function toast(text: string, tone: Toast["tone"] = "neutral"): void {
  const id = ++seq;
  useToasts.setState((s) => ({ items: [...s.items.slice(-3), { id, tone, text }] }));
  window.setTimeout(() => useToasts.setState((s) => ({ items: s.items.filter((t) => t.id !== id) })), 4000);
}

export function ToastHost() {
  const items = useToasts((s) => s.items);
  return (
    <div aria-live="polite" className="pointer-events-none fixed right-4 bottom-4 z-[60] flex flex-col gap-2">
      {items.map((t) => (
        <div
          key={t.id}
          className={cn(
            "pointer-events-auto rounded-md bg-surface-raised px-3 py-2 text-xs shadow-pop",
            t.tone === "success" && "border-l-2 border-success",
            t.tone === "warning" && "border-l-2 border-warning",
            t.tone === "danger" && "border-l-2 border-danger",
          )}
        >
          {t.text}
        </div>
      ))}
    </div>
  );
}
