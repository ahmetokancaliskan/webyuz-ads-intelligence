import { create } from "zustand";

import { Button } from "./button";
import { Dialog, DialogContent } from "./overlay";

/** Promise-based confirmation dialog (replaces window.confirm, which blocks the webview). */
interface ConfirmState {
  open: boolean;
  title: string;
  body: string;
  confirmLabel: string;
  cancelLabel: string;
  danger: boolean;
  resolve: ((ok: boolean) => void) | null;
}

const useConfirmStore = create<ConfirmState>(() => ({
  open: false, title: "", body: "", confirmLabel: "OK", cancelLabel: "Cancel", danger: false, resolve: null,
}));

export function confirmDialog(opts: { title: string; body: string; confirmLabel: string; cancelLabel: string; danger?: boolean }): Promise<boolean> {
  return new Promise((resolve) => {
    useConfirmStore.setState({ ...opts, danger: opts.danger ?? false, open: true, resolve });
  });
}

export function ConfirmHost() {
  const s = useConfirmStore();
  const finish = (ok: boolean) => {
    s.resolve?.(ok);
    useConfirmStore.setState({ open: false, resolve: null });
  };
  return (
    <Dialog open={s.open} onOpenChange={(o) => !o && finish(false)}>
      <DialogContent
        title={s.title}
        className="w-[420px]"
        footer={
          <>
            <Button onClick={() => finish(false)}>{s.cancelLabel}</Button>
            <Button variant={s.danger ? "danger" : "primary"} onClick={() => finish(true)} autoFocus>
              {s.confirmLabel}
            </Button>
          </>
        }
      >
        <p className="text-sm leading-relaxed text-fg-muted">{s.body}</p>
      </DialogContent>
    </Dialog>
  );
}
