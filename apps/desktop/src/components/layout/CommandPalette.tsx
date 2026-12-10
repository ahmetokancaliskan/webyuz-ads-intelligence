import * as DialogPrimitive from "@radix-ui/react-dialog";
import { useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import { DatabaseBackup, Moon, Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { toast } from "@/components/ui/toast";
import { qk, usePatchSettings, useSettings } from "@/hooks/queries";
import { api } from "@/lib/api";
import { MODULES } from "@/lib/modules";
import { commands, useUi } from "@/stores/ui";

const item =
  "flex h-8 cursor-default items-center gap-2.5 rounded-md px-2.5 text-sm text-fg-muted data-[selected=true]:bg-bg-subtle data-[selected=true]:text-fg [&_svg]:size-4";

export function CommandPalette() {
  const { t } = useTranslation();
  const open = useUi((s) => s.paletteOpen);
  const setOpen = useUi((s) => s.setPaletteOpen);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const settings = useSettings().data;
  const patch = usePatchSettings();

  const run = (fn: () => void) => {
    setOpen(false);
    fn();
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-black/20 dark:bg-black/40" />
        <DialogPrimitive.Content className="fixed top-[14vh] left-1/2 z-50 w-[580px] max-w-[calc(100vw-32px)] -translate-x-1/2 overflow-hidden rounded-lg bg-surface-raised shadow-pop">
          <DialogPrimitive.Title className="sr-only">{t("palette.placeholder")}</DialogPrimitive.Title>
          <DialogPrimitive.Description className="sr-only">{t("palette.placeholder")}</DialogPrimitive.Description>
          <Command loop label={t("palette.placeholder")}>
            <Command.Input
              autoFocus
              placeholder={t("palette.placeholder")}
              className="h-11 w-full border-b border-border bg-transparent px-4 text-sm outline-none placeholder:text-fg-faint"
            />
            <Command.List className="max-h-[380px] overflow-y-auto p-1.5">
              <Command.Empty className="px-3 py-6 text-center text-xs text-fg-faint">{t("palette.empty")}</Command.Empty>
              <Command.Group heading={t("palette.actions")} className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-2xs [&_[cmdk-group-heading]]:text-fg-faint">
                <Command.Item className={item} onSelect={() => run(() => { void navigate("/clients"); window.setTimeout(() => commands.emit("newClient"), 50); })}>
                  <Plus /> {t("palette.newClient")}
                </Command.Item>
                <Command.Item
                  className={item}
                  onSelect={() =>
                    run(() => {
                      const dark = document.documentElement.classList.contains("dark");
                      patch.mutate({ theme: dark ? "light" : "dark" });
                    })
                  }
                >
                  <Moon /> {t("palette.toggleTheme")}
                  {settings ? <span className="ml-auto text-2xs text-fg-faint">{t(`settings.themes.${settings.theme}`)}</span> : null}
                </Command.Item>
                <Command.Item
                  className={item}
                  onSelect={() =>
                    run(() => {
                      api
                        .createBackup()
                        .then((b) => {
                          toast(`${t("settings.backupTitle")}: ${b.name}`, "success");
                          void qc.invalidateQueries({ queryKey: qk.backups });
                        })
                        .catch(() => toast(t("common.unknownError"), "danger"));
                    })
                  }
                >
                  <DatabaseBackup /> {t("palette.backupNow")}
                </Command.Item>
              </Command.Group>
              <Command.Group heading={t("palette.navigation")} className="[&_[cmdk-group-heading]]:px-2.5 [&_[cmdk-group-heading]]:py-1.5 [&_[cmdk-group-heading]]:text-2xs [&_[cmdk-group-heading]]:text-fg-faint">
                {MODULES.map((m) => (
                  <Command.Item key={m.id} className={item} value={`${t(`nav.${m.id}` as "nav.overview")} ${m.id}`} onSelect={() => run(() => void navigate(m.path))}>
                    <m.icon strokeWidth={1.75} />
                    {t(`nav.${m.id}` as "nav.overview")}
                    <span className="ml-auto font-mono text-2xs text-fg-faint">
                      {m.status === "planned" ? `Phase ${m.phase}` : (m.shortcut ?? "")}
                    </span>
                  </Command.Item>
                ))}
              </Command.Group>
            </Command.List>
          </Command>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
