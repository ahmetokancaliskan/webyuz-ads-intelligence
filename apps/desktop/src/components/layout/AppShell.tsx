import { Outlet } from "react-router";

import { ConfirmHost } from "@/components/ui/confirm";
import { ToastHost } from "@/components/ui/toast";
import { useSettings } from "@/hooks/queries";
import { useAppearance } from "@/hooks/useAppearance";
import { useHotkeys } from "@/hooks/useHotkeys";
import { cn } from "@/lib/utils";

import { CommandPalette } from "./CommandPalette";
import { ShortcutsDialog } from "./ShortcutsDialog";
import { Sidebar } from "./Sidebar";

export function AppShell() {
  const settings = useSettings();
  useAppearance(settings.data);
  useHotkeys();
  return (
    <div className={cn("flex h-full", settings.data?.table_density === "comfortable" ? "density-comfortable" : "density-compact")}>
      <Sidebar />
      <main className="min-w-0 flex-1 overflow-y-auto bg-bg">
        <Outlet />
      </main>
      <CommandPalette />
      <ShortcutsDialog />
      <ConfirmHost />
      <ToastHost />
    </div>
  );
}
