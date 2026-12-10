import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import { uiStorage } from "@/lib/storage";

interface UiState {
  sidebarCollapsed: boolean;
  paletteOpen: boolean;
  shortcutsOpen: boolean;
  clientColumns: Record<string, boolean>;
  /** Ad account and date range shared by the report pages (campaigns, keywords, search terms). */
  reportAccountId: string;
  reportDays: "7" | "14" | "30";
  toggleSidebar: () => void;
  setPaletteOpen: (open: boolean) => void;
  setShortcutsOpen: (open: boolean) => void;
  setClientColumn: (id: string, visible: boolean) => void;
  setReportAccountId: (id: string) => void;
  setReportDays: (days: "7" | "14" | "30") => void;
}

export const useUi = create<UiState>()(
  persist(
    (set) => ({
      sidebarCollapsed: false,
      paletteOpen: false,
      shortcutsOpen: false,
      clientColumns: { phone: false, website: false, updated: false },
      reportAccountId: "",
      reportDays: "30",
      toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
      setPaletteOpen: (paletteOpen) => set({ paletteOpen }),
      setShortcutsOpen: (shortcutsOpen) => set({ shortcutsOpen }),
      setClientColumn: (id, visible) => set((s) => ({ clientColumns: { ...s.clientColumns, [id]: visible } })),
      setReportAccountId: (reportAccountId) => set({ reportAccountId }),
      setReportDays: (reportDays) => set({ reportDays }),
    }),
    {
      name: "layout",
      storage: createJSONStorage(() => uiStorage),
      partialize: (s) => ({ sidebarCollapsed: s.sidebarCollapsed, clientColumns: s.clientColumns, reportAccountId: s.reportAccountId, reportDays: s.reportDays }),
    },
  ),
);

/** Ephemeral event bus for page-level commands triggered from the palette. */
type Command = "newClient" | "focusSearch";
const listeners = new Set<(c: Command) => void>();
export const commands = {
  emit: (c: Command) => listeners.forEach((l) => l(c)),
  on: (l: (c: Command) => void): (() => void) => {
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  },
};
