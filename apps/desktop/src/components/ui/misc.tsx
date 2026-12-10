import { cva, type VariantProps } from "class-variance-authority";
import type { HTMLAttributes, ReactNode } from "react";

import { cn } from "@/lib/utils";

const badgeVariants = cva("inline-flex h-5 items-center gap-1 rounded-sm px-1.5 text-2xs font-medium whitespace-nowrap", {
  variants: {
    tone: {
      neutral: "bg-bg-subtle text-fg-muted ring-1 ring-inset ring-border",
      accent: "bg-accent-soft text-accent",
      success: "bg-success-soft text-success",
      warning: "bg-warning-soft text-warning",
      danger: "bg-danger-soft text-danger",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export function Badge({ tone, className, ...p }: HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>) {
  return <span className={cn(badgeVariants({ tone }), className)} {...p} />;
}

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-sm border border-border bg-bg-subtle px-1 font-mono text-[10px] text-fg-muted">
      {children}
    </kbd>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div aria-hidden className={cn("animate-pulse rounded-sm bg-bg-subtle", className)} />;
}

export function StatusDot({ tone }: { tone: "success" | "warning" | "danger" | "neutral" }) {
  const c = { success: "bg-success", warning: "bg-warning", danger: "bg-danger", neutral: "bg-fg-faint" }[tone];
  return <span aria-hidden className={cn("inline-block size-1.5 shrink-0 rounded-full", c)} />;
}

export function EmptyState({ icon, title, body, action }: { icon?: ReactNode; title: string; body?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-16 text-center">
      {icon ? <div className="mb-3 text-fg-faint [&_svg]:size-6">{icon}</div> : null}
      <h3 className="text-sm font-semibold text-fg">{title}</h3>
      {body ? <p className="mt-1 max-w-md text-xs leading-relaxed text-fg-muted">{body}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function ErrorState({ title, body, onRetry, retryLabel }: { title: string; body?: string; onRetry?: () => void; retryLabel?: string }) {
  return (
    <div role="alert" className="m-4 rounded-md border border-danger/30 bg-danger-soft px-4 py-3">
      <p className="text-sm font-medium text-danger">{title}</p>
      {body ? <p className="mt-0.5 text-xs text-fg-muted">{body}</p> : null}
      {onRetry ? (
        <button onClick={onRetry} className="mt-2 text-xs font-medium text-danger underline-offset-2 hover:underline">
          {retryLabel}
        </button>
      ) : null}
    </div>
  );
}

export function Panel({ title, actions, children, className }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-lg border border-border bg-surface", className)}>
      {title || actions ? (
        <header className="flex h-10 items-center justify-between border-b border-border px-4">
          <h2 className="text-xs font-semibold tracking-wide text-fg">{title}</h2>
          <div className="flex items-center gap-1.5">{actions}</div>
        </header>
      ) : null}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex items-end justify-between gap-4 px-6 pt-5 pb-4">
      <div className="min-w-0">
        <h1 className="font-display text-lg font-semibold tracking-tight text-fg">{title}</h1>
        {subtitle ? <p className="mt-0.5 text-xs text-fg-muted">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex shrink-0 items-center gap-2">{actions}</div> : null}
    </div>
  );
}
