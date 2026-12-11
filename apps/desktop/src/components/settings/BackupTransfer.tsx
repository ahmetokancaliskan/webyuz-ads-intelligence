import { useMutation, useQueryClient } from "@tanstack/react-query";
import { FileLock2, Loader2, Upload } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { TFunction } from "i18next";

import { Button } from "@/components/ui/button";
import { FieldError, Input, Label } from "@/components/ui/input";
import { Dialog, DialogContent } from "@/components/ui/overlay";
import { toast } from "@/components/ui/toast";
import { qk } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import { saveBlob } from "@/lib/download";

export const MIN_PASSPHRASE = 12;

/** Validation for a new passphrase (export); returns an i18n key or null. */
export function passphraseProblem(pass: string, repeat: string): string | null {
  if (pass.length < MIN_PASSPHRASE) return "settings.transfer.tooShort";
  if (pass !== repeat) return "settings.transfer.mismatch";
  return null;
}

const errText = (t: TFunction, e: unknown) =>
  e instanceof ApiError ? t(`settings.transfer.errors.${e.code.replace(/[^A-Za-z0-9_]/g, "_")}`, { defaultValue: e.message }) : t("common.unknownError");

export function ExportBackupButton({ name }: { name: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [pass, setPass] = useState("");
  const [repeat, setRepeat] = useState("");
  const [touched, setTouched] = useState(false);
  const problem = passphraseProblem(pass, repeat);
  const run = useMutation({
    mutationFn: async () => saveBlob(await api.exportBackup(name, pass), name.replace(/\.db$/, ".wyzbak")),
    onSuccess: () => {
      toast(t("settings.transfer.exported"), "success");
      setOpen(false);
    },
    onError: (e) => toast(errText(t, e), "danger"),
  });
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) {
          setPass("");
          setRepeat("");
          setTouched(false);
        }
      }}
    >
      <Button size="sm" variant="ghost" onClick={() => setOpen(true)} title={t("settings.transfer.export")}>
        <FileLock2 /> {t("settings.transfer.exportShort")}
      </Button>
      <DialogContent
        title={t("settings.transfer.export")}
        description={name}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
            <Button
              variant="primary"
              disabled={run.isPending}
              onClick={() => {
                setTouched(true);
                if (!problem) run.mutate();
              }}
            >
              {run.isPending ? <Loader2 className="animate-spin" /> : <FileLock2 />} {t("settings.transfer.exportAction")}
            </Button>
          </>
        }
      >
        <div className="grid gap-3 text-xs">
          <p className="leading-relaxed text-fg-muted">{t("settings.transfer.exportBody")}</p>
          <div>
            <Label htmlFor="exp-pass">{t("settings.transfer.passphrase")}</Label>
            <Input id="exp-pass" type="password" autoComplete="new-password" value={pass} onChange={(e) => setPass(e.target.value)} className="w-full" />
          </div>
          <div>
            <Label htmlFor="exp-repeat">{t("settings.transfer.repeat")}</Label>
            <Input id="exp-repeat" type="password" autoComplete="new-password" value={repeat} onChange={(e) => setRepeat(e.target.value)} className="w-full" />
            <FieldError message={touched && problem ? t(problem, { n: MIN_PASSPHRASE }) : undefined} />
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}

export function ImportBackupButton() {
  const { t } = useTranslation();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [pass, setPass] = useState("");
  const run = useMutation({
    mutationFn: () => api.importBackup(file as File, pass),
    onSuccess: async (b) => {
      toast(t("settings.transfer.imported", { name: b.name }), "success");
      setOpen(false);
      await qc.cancelQueries({ queryKey: qk.backups });
      await qc.invalidateQueries({ queryKey: qk.backups });
    },
    onError: (e) => toast(errText(t, e), "danger"),
  });
  const ready = file !== null && pass.length >= MIN_PASSPHRASE;
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) {
          setPass("");
          setFile(null);
        }
      }}
    >
      <Button size="sm" onClick={() => setOpen(true)}>
        <Upload /> {t("settings.transfer.import")}
      </Button>
      <DialogContent
        title={t("settings.transfer.import")}
        footer={
          <>
            <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
            <Button variant="primary" disabled={!ready || run.isPending} onClick={() => run.mutate()}>
              {run.isPending ? <Loader2 className="animate-spin" /> : <Upload />} {t("settings.transfer.importAction")}
            </Button>
          </>
        }
      >
        <div className="grid gap-3 text-xs">
          <p className="leading-relaxed text-fg-muted">{t("settings.transfer.importBody")}</p>
          <div>
            <Label htmlFor="imp-file">{t("settings.transfer.file")}</Label>
            <input id="imp-file" type="file" accept=".wyzbak" className="block text-xs" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
          <div>
            <Label htmlFor="imp-pass">{t("settings.transfer.passphrase")}</Label>
            <Input id="imp-pass" type="password" autoComplete="off" value={pass} onChange={(e) => setPass(e.target.value)} className="w-full" />
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
