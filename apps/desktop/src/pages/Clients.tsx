import { useMutation, useQueryClient } from "@tanstack/react-query";
import { flexRender, getCoreRowModel, getSortedRowModel, useReactTable, type ColumnDef, type SortingState } from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { Archive, ArrowDown, ArrowUp, Building2, Columns3, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { confirmDialog } from "@/components/ui/confirm";
import { Input, Select } from "@/components/ui/input";
import { Badge, EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui/misc";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
  Dropdown,
  DropdownCheckbox,
  DropdownContent,
  DropdownLabel,
  DropdownTrigger,
} from "@/components/ui/overlay";
import { toast } from "@/components/ui/toast";
import { useClients, useSectors, useSettings } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { Client } from "@/lib/schemas";
import { cn, formatDateTime, formatMicros } from "@/lib/utils";
import { commands, useUi } from "@/stores/ui";

import { ClientFormDialog } from "./ClientForm";

export function ClientsPage() {
  const { t, i18n } = useTranslation();
  const locale = i18n.language === "en" ? "en-GB" : "tr-TR";
  const [q, setQ] = useState("");
  const deferredQ = useDeferredValue(q);
  const [sector, setSector] = useState("");
  const [includeArchived, setIncludeArchived] = useState(false);
  const [editing, setEditing] = useState<Client | null>(null);
  const [formOpen, setFormOpen] = useState(false);
  const [sorting, setSorting] = useState<SortingState>([]);
  const searchRef = useRef<HTMLInputElement>(null);
  const density = useSettings().data?.table_density ?? "compact";
  const rowHeight = density === "compact" ? 32 : 40;

  const query = useClients({ q: deferredQ.trim() || undefined, sector: sector || undefined, include_archived: includeArchived || undefined });
  const sectors = useSectors();
  const sectorName = useMemo(() => {
    const m = new Map(sectors.data?.map((s) => [s.code, i18n.language === "en" ? s.name_en : s.name_tr]));
    return (code: string | null) => (code ? (m.get(code) ?? code) : "—");
  }, [sectors.data, i18n.language]);

  const columnVisibility = useUi((s) => s.clientColumns);
  const setColumn = useUi((s) => s.setClientColumn);
  const qc = useQueryClient();

  const openNew = () => {
    setEditing(null);
    setFormOpen(true);
  };
  useEffect(
    () =>
      commands.on((c) => {
        if (c === "newClient") openNew();
        if (c === "focusSearch") searchRef.current?.focus();
      }),
    [],
  );

  const archive = useMutation({
    mutationFn: (c: Client) => api.updateClient(c.id, { archived: !c.archived }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["clients"] }),
  });
  const remove = useMutation({
    mutationFn: (c: Client) => api.deleteClient(c.id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["clients"] });
      toast(t("common.delete"), "success");
    },
  });
  const askDelete = async (c: Client) => {
    const ok = await confirmDialog({
      title: t("common.delete"),
      body: t("clients.deleteConfirm", { name: c.name }),
      confirmLabel: t("common.delete"),
      cancelLabel: t("common.cancel"),
      danger: true,
    });
    if (ok) remove.mutate(c);
  };

  const columns = useMemo<ColumnDef<Client>[]>(
    () => [
      {
        id: "name",
        accessorKey: "name",
        header: t("clients.col.name"),
        size: 260,
        enableHiding: false,
        cell: ({ row }) => (
          <span className="flex min-w-0 items-center gap-2">
            <span className="truncate font-medium text-fg">{row.original.name}</span>
            {row.original.archived ? <Badge>{t("clients.archived")}</Badge> : null}
          </span>
        ),
      },
      { id: "sector", accessorFn: (c) => sectorName(c.sector_code), header: t("clients.col.sector"), size: 150 },
      { id: "city", accessorFn: (c) => c.profile?.target_city ?? "—", header: t("clients.col.city"), size: 130 },
      {
        id: "budget",
        accessorFn: (c) => c.profile?.monthly_budget_micros ?? -1,
        header: t("clients.col.budget"),
        size: 150,
        meta: { align: "right" },
        cell: ({ row }) => <span className="tabular">{formatMicros(row.original.profile?.monthly_budget_micros, row.original.profile?.budget_currency, locale)}</span>,
      },
      {
        id: "ads",
        header: t("clients.col.ads"),
        size: 120,
        enableSorting: false,
        cell: ({ row }) => (row.original.profile?.ads_account_id ? <Badge tone="success">✓</Badge> : <span className="text-fg-faint">{t("clients.notLinked")}</span>),
      },
      {
        id: "tags",
        header: t("clients.col.tags"),
        size: 200,
        enableSorting: false,
        cell: ({ row }) => (
          <span className="flex gap-1 overflow-hidden">
            {row.original.tags.map((tg) => (
              <Badge key={tg.id}>{tg.name}</Badge>
            ))}
          </span>
        ),
      },
      { id: "phone", accessorFn: (c) => c.phone ?? "—", header: t("clients.col.phone"), size: 140, cell: ({ getValue }) => <span className="font-mono text-xs">{String(getValue())}</span> },
      { id: "website", accessorFn: (c) => c.website ?? "—", header: t("clients.col.website"), size: 200 },
      { id: "updated", accessorKey: "updated_at", header: t("clients.col.updated"), size: 150, cell: ({ row }) => <span className="tabular text-fg-muted">{formatDateTime(row.original.updated_at, locale)}</span> },
    ],
    [t, sectorName, locale],
  );

  const data = useMemo(() => query.data?.items ?? [], [query.data]);
  // TanStack Table returns non-memoisable functions by design; the React Compiler lint rule does not apply here.
  // eslint-disable-next-line react-hooks/incompatible-library
  const table = useReactTable({
    data,
    columns,
    state: { sorting, columnVisibility },
    onSortingChange: setSorting,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    getRowId: (r) => r.id,
  });
  const rows = table.getRowModel().rows;
  const scrollRef = useRef<HTMLDivElement>(null);
  const virtualizer = useVirtualizer({ count: rows.length, getScrollElement: () => scrollRef.current, estimateSize: () => rowHeight, overscan: 12 });
  const template = table
    .getVisibleLeafColumns()
    .map((c) => (c.id === "name" ? `minmax(${c.getSize()}px, 2fr)` : `${c.getSize()}px`))
    .join(" ");

  const filtersActive = !!(deferredQ || sector || includeArchived);

  return (
    <div className="flex h-full flex-col">
      <PageHeader
        title={t("clients.title")}
        subtitle={query.data ? t("clients.subtitle", { count: query.data.total }) : " "}
        actions={
          <Button variant="primary" onClick={openNew}>
            <Plus /> {t("clients.new")}
          </Button>
        }
      />

      <div className="flex items-center gap-2 border-y border-border bg-surface px-6 py-2">
        <div className="relative w-80">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-3.5 -translate-y-1/2 text-fg-faint" />
          <Input ref={searchRef} value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("clients.searchPlaceholder")} className="pl-8" aria-label={t("common.search")} maxLength={100} />
        </div>
        <Select value={sector} onChange={(e) => setSector(e.target.value)} className="w-48" aria-label={t("clients.sector")}>
          <option value="">{t("clients.allSectors")}</option>
          {sectors.data?.map((s) => (
            <option key={s.code} value={s.code}>
              {i18n.language === "en" ? s.name_en : s.name_tr}
            </option>
          ))}
        </Select>
        <label className="flex items-center gap-1.5 text-xs text-fg-muted">
          <input type="checkbox" checked={includeArchived} onChange={(e) => setIncludeArchived(e.target.checked)} className="accent-[var(--accent)]" />
          {t("clients.includeArchived")}
        </label>
        <div className="ml-auto">
          <Dropdown>
            <DropdownTrigger asChild>
              <Button size="sm" variant="ghost">
                <Columns3 /> {t("common.columns")}
              </Button>
            </DropdownTrigger>
            <DropdownContent>
              <DropdownLabel>{t("common.columns")}</DropdownLabel>
              {table
                .getAllLeafColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <DropdownCheckbox key={c.id} checked={c.getIsVisible()} onCheckedChange={(v) => setColumn(c.id, !!v)}>
                    {String(c.columnDef.header)}
                  </DropdownCheckbox>
                ))}
            </DropdownContent>
          </Dropdown>
        </div>
      </div>

      {query.isError ? (
        <ErrorState title={t("common.unknownError")} body={query.error.message} onRetry={() => void query.refetch()} retryLabel={t("common.retry")} />
      ) : query.isLoading ? (
        <div className="space-y-px p-6" aria-busy>
          {Array.from({ length: 8 }, (_, i) => (
            <Skeleton key={i} className="h-7 w-full" />
          ))}
        </div>
      ) : rows.length === 0 ? (
        filtersActive ? (
          <EmptyState icon={<Search />} title={t("clients.noResults")} />
        ) : (
          <EmptyState
            icon={<Building2 />}
            title={t("clients.emptyTitle")}
            body={t("clients.emptyBody")}
            action={
              <Button variant="primary" onClick={openNew}>
                <Plus /> {t("clients.new")}
              </Button>
            }
          />
        )
      ) : (
        <div ref={scrollRef} className="min-h-0 flex-1 overflow-auto" role="grid" aria-rowcount={rows.length}>
          <div className="sticky top-0 z-10 grid min-w-max border-b border-border bg-bg-subtle px-6" style={{ gridTemplateColumns: template }} role="row">
            {table.getFlatHeaders().map((h) => {
              const sorted = h.column.getIsSorted();
              const right = (h.column.columnDef.meta as { align?: string } | undefined)?.align === "right";
              return (
                <button
                  key={h.id}
                  role="columnheader"
                  disabled={!h.column.getCanSort()}
                  onClick={h.column.getToggleSortingHandler()}
                  className={cn("flex h-8 items-center gap-1 px-2 text-2xs font-medium text-fg-muted enabled:hover:text-fg", right && "justify-end")}
                >
                  {flexRender(h.column.columnDef.header, h.getContext())}
                  {sorted === "asc" ? <ArrowUp className="size-3" /> : sorted === "desc" ? <ArrowDown className="size-3" /> : null}
                </button>
              );
            })}
          </div>
          <div className="relative min-w-max" style={{ height: virtualizer.getTotalSize() }}>
            {virtualizer.getVirtualItems().map((vi) => {
              const row = rows[vi.index];
              if (!row) return null;
              const c = row.original;
              return (
                <ContextMenu key={row.id}>
                  <ContextMenuTrigger asChild>
                    <div
                      role="row"
                      tabIndex={0}
                      onDoubleClick={() => {
                        setEditing(c);
                        setFormOpen(true);
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          setEditing(c);
                          setFormOpen(true);
                        }
                      }}
                      className={cn("absolute inset-x-0 grid items-center border-b border-border px-6 text-sm hover:bg-bg-subtle focus:bg-accent-soft/40 focus:outline-none", c.archived && "opacity-60")}
                      style={{ gridTemplateColumns: template, height: rowHeight, transform: `translateY(${vi.start}px)` }}
                    >
                      {row.getVisibleCells().map((cell) => (
                        <div key={cell.id} role="gridcell" className={cn("truncate px-2", (cell.column.columnDef.meta as { align?: string } | undefined)?.align === "right" && "text-right")}>
                          {flexRender(cell.column.columnDef.cell ?? ((ctx) => String(ctx.getValue() ?? "")), cell.getContext())}
                        </div>
                      ))}
                    </div>
                  </ContextMenuTrigger>
                  <ContextMenuContent>
                    <ContextMenuItem
                      onSelect={() => {
                        setEditing(c);
                        setFormOpen(true);
                      }}
                    >
                      <Pencil /> {t("common.edit")}
                    </ContextMenuItem>
                    <ContextMenuItem onSelect={() => archive.mutate(c)}>
                      <Archive /> {c.archived ? t("common.unarchive") : t("common.archive")}
                    </ContextMenuItem>
                    <ContextMenuSeparator />
                    <ContextMenuItem className="text-danger [&_svg]:text-danger" onSelect={() => void askDelete(c)}>
                      <Trash2 /> {t("common.delete")}
                    </ContextMenuItem>
                  </ContextMenuContent>
                </ContextMenu>
              );
            })}
          </div>
        </div>
      )}
      <ClientFormDialog open={formOpen} onOpenChange={setFormOpen} client={editing} />
    </div>
  );
}
