import { useEffect } from "react";
import { useNavigate } from "react-router";

import { MODULES } from "@/lib/modules";
import { commands, useUi } from "@/stores/ui";

function isTyping(e: KeyboardEvent): boolean {
  const t = e.target as HTMLElement | null;
  return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
}

/**
 * Global shortcuts:
 *   Ctrl/⌘+K  command palette     Ctrl/⌘+B  toggle sidebar     ?  shortcut list
 *   G then O/C/G/S  go to page    N  new client    /  focus search
 */
export function useHotkeys(): void {
  const navigate = useNavigate();
  useEffect(() => {
    let pendingG = 0;
    const onKey = (e: KeyboardEvent) => {
      const mod = e.ctrlKey || e.metaKey;
      const key = e.key.toLowerCase();
      if (mod && key === "k") {
        e.preventDefault();
        useUi.getState().setPaletteOpen(!useUi.getState().paletteOpen);
        return;
      }
      if (mod && key === "b") {
        e.preventDefault();
        useUi.getState().toggleSidebar();
        return;
      }
      if (mod && key === ",") {
        e.preventDefault();
        void navigate("/settings");
        return;
      }
      if (mod || e.altKey || isTyping(e)) return;
      if (pendingG && Date.now() - pendingG < 1200) {
        pendingG = 0;
        const target = MODULES.find((m) => m.status === "available" && m.shortcut === `G ${key.toUpperCase()}`);
        if (target) {
          e.preventDefault();
          void navigate(target.path);
        }
        return;
      }
      if (key === "g") pendingG = Date.now();
      else if (key === "?") useUi.getState().setShortcutsOpen(true);
      else if (key === "n") commands.emit("newClient");
      else if (key === "/") {
        e.preventDefault();
        commands.emit("focusSearch");
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [navigate]);
}
