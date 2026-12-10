import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router";

import { Kbd } from "@/components/ui/misc";
import { useNotifications } from "@/hooks/queries";
import { Tooltip } from "@/components/ui/overlay";
import { moduleById, NAV_GROUPS } from "@/lib/modules";
import { cn } from "@/lib/utils";
import { useUi } from "@/stores/ui";

export function Sidebar() {
  const { t } = useTranslation();
  const collapsed = useUi((s) => s.sidebarCollapsed);
  const toggle = useUi((s) => s.toggleSidebar);
  const openPalette = useUi((s) => s.setPaletteOpen);
  const unread = useNotifications().data?.unread ?? 0;

  return (
    <aside
      className={cn(
        "flex h-full shrink-0 flex-col border-r border-border bg-bg-subtle transition-[width] duration-150",
        collapsed ? "w-[52px]" : "w-[232px]",
      )}
      aria-label="Ana gezinme"
    >
      <div className={cn("flex h-11 items-center border-b border-border", collapsed ? "justify-center" : "justify-between px-3")}>
        {!collapsed && (
          <div className="flex items-center gap-2">
            <div className="grid size-5 place-items-center rounded-sm bg-fg text-[10px] font-bold text-bg">W</div>
            <span className="text-xs font-semibold tracking-tight">{t("app.short")}</span>
          </div>
        )}
        <button onClick={toggle} className="rounded-sm p-1 text-fg-faint hover:bg-bg hover:text-fg" aria-label="Kenar çubuğu">
          {collapsed ? <PanelLeftOpen className="size-4" /> : <PanelLeftClose className="size-4" />}
        </button>
      </div>

      {!collapsed && (
        <button
          onClick={() => openPalette(true)}
          className="mx-2.5 mt-2.5 flex h-7 items-center justify-between rounded-md border border-border bg-surface px-2 text-xs text-fg-faint hover:border-border-strong"
        >
          <span className="truncate">{t("palette.short")}</span>
          <span className="flex gap-0.5">
            <Kbd>Ctrl</Kbd>
            <Kbd>K</Kbd>
          </span>
        </button>
      )}

      <nav className="min-h-0 flex-1 overflow-y-auto px-2 py-2">
        {NAV_GROUPS.map((g) => (
          <div key={g.id} className="mb-2">
            {!collapsed && (
              <div className="px-2 pt-2 pb-1 text-2xs font-medium tracking-wide text-fg-faint">
                {t(`nav.groups.${g.id}` as "nav.groups.workspace")}
              </div>
            )}
            {g.modules.map((id) => {
              const m = moduleById(id);
              const label = t(`nav.${id}` as "nav.overview");
              const link = (
                <NavLink
                  key={id}
                  to={m.path}
                  end={m.path === "/"}
                  className={({ isActive }) =>
                    cn(
                      "group flex h-7 items-center gap-2 rounded-md px-2 text-[13px] transition-colors",
                      collapsed && "justify-center px-0",
                      isActive ? "bg-surface text-fg shadow-[0_0_0_1px_var(--border)]" : "text-fg-muted hover:bg-bg hover:text-fg",
                      m.status === "planned" && !isActive && "text-fg-faint",
                    )
                  }
                >
                  <m.icon className="size-[15px] shrink-0" strokeWidth={1.75} />
                  {!collapsed && <span className="truncate">{label}</span>}
                  {id === "notifications" && unread > 0 ? (
                    <span
                      className={cn("rounded-full bg-danger px-1.5 text-[10px] font-semibold text-white tabular-nums", collapsed ? "absolute ml-5 -mt-4" : "ml-auto")}
                      aria-label={t("notifications.unread", { n: unread })}
                    >
                      {unread}
                    </span>
                  ) : null}
                  {!collapsed && m.status === "planned" && (
                    <span className="ml-auto font-mono text-[10px] text-fg-faint">P{m.phase}</span>
                  )}
                </NavLink>
              );
              return collapsed ? (
                <Tooltip key={id} content={m.status === "planned" ? `${label} · Phase ${m.phase}` : label}>
                  {link}
                </Tooltip>
              ) : (
                link
              );
            })}
          </div>
        ))}
      </nav>
    </aside>
  );
}
