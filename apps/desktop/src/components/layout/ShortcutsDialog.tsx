import { useTranslation } from "react-i18next";

import { Kbd } from "@/components/ui/misc";
import { Dialog, DialogContent } from "@/components/ui/overlay";
import { useUi } from "@/stores/ui";

export function ShortcutsDialog() {
  const { t } = useTranslation();
  const open = useUi((s) => s.shortcutsOpen);
  const setOpen = useUi((s) => s.setShortcutsOpen);
  const rows: [string, string[]][] = [
    [t("shortcuts.palette"), ["Ctrl", "K"]],
    [t("shortcuts.sidebar"), ["Ctrl", "B"]],
    [t("nav.settings"), ["Ctrl", ","]],
    [`${t("shortcuts.goto")}: ${t("nav.overview")}`, ["G", "O"]],
    [`${t("shortcuts.goto")}: ${t("nav.clients")}`, ["G", "C"]],
    [`${t("shortcuts.goto")}: ${t("nav.googleAccounts")}`, ["G", "G"]],
    [`${t("shortcuts.goto")}: ${t("nav.settings")}`, ["G", "S"]],
    [t("shortcuts.newClient"), ["N"]],
    [t("shortcuts.focusSearch"), ["/"]],
  ];
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent title={t("shortcuts.title")} className="w-[440px]">
        <dl className="divide-y divide-border">
          {rows.map(([label, keys]) => (
            <div key={label} className="flex items-center justify-between py-2 text-sm">
              <dt className="text-fg-muted">{label}</dt>
              <dd className="flex gap-1">
                {keys.map((k) => (
                  <Kbd key={k}>{k}</Kbd>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  );
}
