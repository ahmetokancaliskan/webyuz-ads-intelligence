import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { FieldError, Input, Label, Select, Textarea } from "@/components/ui/input";
import { Dialog, DialogContent } from "@/components/ui/overlay";
import { toast } from "@/components/ui/toast";
import { useAdsAccounts, useSectors } from "@/hooks/queries";
import { api, ApiError } from "@/lib/api";
import { clientFormSchema, type Client, type ClientFormValues, type SectorProfile } from "@/lib/schemas";
import { formatCustomerId, microsToInput, parseAmountToMicros, splitList } from "@/lib/utils";

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"] as const;
type Hours = Record<string, { open: string; close: string }[]>;

function rangeText(h: Hours | undefined, day: string): string {
  const r = h?.[day]?.[0];
  return r ? `${r.open}-${r.close}` : "";
}

/** Weekday / Saturday / Sunday inputs ("09:00-18:00", empty = closed) to the API shape. */
export function toBusinessHours(weekdays: string, saturday: string, sunday: string): Hours {
  const out: Hours = {};
  const put = (day: string, v: string) => {
    const [open, close] = v.replace(/\s/g, "").split("-");
    if (open && close) out[day] = [{ open, close }];
  };
  for (const d of WEEKDAYS) put(d, weekdays);
  put("sat", saturday);
  put("sun", sunday);
  return out;
}

function toValues(c: Client | null): ClientFormValues {
  const p = c?.profile;
  return {
    name: c?.name ?? "",
    sector_code: c?.sector_code ?? "",
    phone: c?.phone ?? "",
    website: c?.website ?? "",
    tags: c?.tags.map((x) => x.name).join(", ") ?? "",
    target_city: p?.target_city ?? "",
    target_districts: p?.target_districts.join(", ") ?? "",
    excluded_areas: p?.excluded_areas.join(", ") ?? "",
    services: p?.services.join(", ") ?? "",
    monthly_budget: microsToInput(p?.monthly_budget_micros),
    target_cpa: microsToInput(p?.target_cpa_micros),
    budget_currency: p?.budget_currency ?? "TRY",
    ga4_property_id: p?.ga4_property_id ?? "",
    gtm_container_id: p?.gtm_container_id ?? "",
    ads_account_id: p?.ads_account_id ?? "",
    hours_weekdays: rangeText(p?.business_hours, "mon"),
    hours_saturday: rangeText(p?.business_hours, "sat"),
    hours_sunday: rangeText(p?.business_hours, "sun"),
    notes: c?.notes ?? "",
  };
}

/** Build the API payload. Exported for unit tests. */
export function toPayload(v: ClientFormValues, existing: Client | null) {
  const empty = (s: string) => (s.trim() === "" ? null : s.trim());
  const p = existing?.profile;
  return {
    name: v.name.trim(),
    sector_code: empty(v.sector_code ?? ""),
    phone: empty(v.phone),
    website: empty(v.website),
    notes: empty(v.notes),
    tags: splitList(v.tags),
    profile: {
      ads_account_id: empty(v.ads_account_id),
      ga4_property_id: empty(v.ga4_property_id),
      gtm_container_id: empty(v.gtm_container_id.toUpperCase()),
      gbp_location_name: p?.gbp_location_name ?? null,
      target_city: empty(v.target_city),
      target_districts: splitList(v.target_districts),
      service_areas: p?.service_areas ?? [],
      excluded_areas: splitList(v.excluded_areas),
      monthly_budget_micros: parseAmountToMicros(v.monthly_budget),
      target_cpa_micros: parseAmountToMicros(v.target_cpa),
      budget_currency: v.budget_currency,
      conversion_types: p?.conversion_types ?? [],
      business_hours: toBusinessHours(v.hours_weekdays, v.hours_saturday, v.hours_sunday),
      services: splitList(v.services),
    },
  };
}

export function ClientFormDialog({ open, onOpenChange, client }: { open: boolean; onOpenChange: (o: boolean) => void; client: Client | null }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {open ? <ClientFormBody key={client?.id ?? "new"} client={client} onDone={() => onOpenChange(false)} /> : null}
    </Dialog>
  );
}

function ClientFormBody({ client, onDone }: { client: Client | null; onDone: () => void }) {
  const { t, i18n } = useTranslation();
  const sectors = useSectors();
  const accounts = useAdsAccounts();
  const qc = useQueryClient();
  const [values, setValues] = useState<ClientFormValues>(() => toValues(client));
  const [errors, setErrors] = useState<Record<string, string>>({});

  const save = useMutation({
    mutationFn: (payload: ReturnType<typeof toPayload>) => (client ? api.updateClient(client.id, payload) : api.createClient(payload)),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["clients"] });
      toast(t("settings.saved"), "success");
      onDone();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.details.length) {
        const next: Record<string, string> = {};
        for (const d of e.details) {
          const field = String(d.loc[d.loc.length - 1] ?? "");
          next[field === "monthly_budget_micros" ? "monthly_budget" : field === "target_cpa_micros" ? "target_cpa" : field] = d.msg;
        }
        setErrors(next);
      } else {
        toast(e instanceof ApiError ? e.message : t("common.unknownError"), "danger");
      }
    },
  });

  const set = (k: keyof ClientFormValues) => (e: { target: { value: string } }) => setValues((v) => ({ ...v, [k]: e.target.value }));
  const err = (k: string) => {
    const code = errors[k];
    if (!code) return undefined;
    return t(`clients.form.errors.${code}` as "clients.form.errors.required", { defaultValue: code });
  };

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    const parsed = clientFormSchema.safeParse(values);
    const next: Record<string, string> = {};
    if (!parsed.success) for (const issue of parsed.error.issues) next[String(issue.path[0])] = issue.message === "required" || issue.message.startsWith("invalid") ? issue.message : "required";
    for (const k of ["monthly_budget", "target_cpa"] as const) if (Number.isNaN(parseAmountToMicros(values[k]))) next[k] = "invalid_amount";
    setErrors(next);
    if (Object.keys(next).length === 0) save.mutate(toPayload(values, client));
  };

  const f = (k: keyof ClientFormValues, label: string, extra: Partial<React.InputHTMLAttributes<HTMLInputElement>> = {}, hint?: string) => (
    <div>
      <Label htmlFor={`cf-${k}`} hint={hint}>
        {label}
      </Label>
      <Input id={`cf-${k}`} value={values[k] ?? ""} onChange={set(k)} aria-invalid={!!errors[k]} {...extra} />
      <FieldError message={err(k)} />
    </div>
  );

  const section = "mb-2 mt-5 text-2xs font-semibold tracking-wide text-fg-faint uppercase first:mt-0";

  return (
    <DialogContent
      title={client ? t("clients.form.editTitle") : t("clients.form.createTitle")}
      className="w-[640px]"
      footer={
        <>
          <Button onClick={onDone}>{t("common.cancel")}</Button>
          <Button variant="primary" type="submit" form="client-form" disabled={save.isPending}>
            {client ? t("common.save") : t("common.create")}
          </Button>
        </>
      }
    >
      <form id="client-form" onSubmit={onSubmit} noValidate>
        <h3 className={section}>{t("clients.form.sectionBusiness")}</h3>
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2">{f("name", t("clients.form.name"), { autoFocus: true, maxLength: 200 })}</div>
          <div>
            <Label htmlFor="cf-sector">{t("clients.form.sector")}</Label>
            <Select id="cf-sector" value={values.sector_code} onChange={set("sector_code")}>
              <option value="">{t("clients.form.noSector")}</option>
              {sectors.data?.map((s) => (
                <option key={s.code} value={s.code}>
                  {i18n.language === "en" ? s.name_en : s.name_tr}
                </option>
              ))}
            </Select>
            <FieldError message={err("sector_code")} />
            <SectorHint profile={sectors.data?.find((s) => s.code === values.sector_code)?.profile ?? null} />
          </div>
          {f("phone", t("clients.form.phone"), { inputMode: "tel", placeholder: "0532 000 00 00" })}
          {f("website", t("clients.form.website"), { inputMode: "url", placeholder: "ornek.com" })}
          {f("tags", t("clients.form.tags"), {}, t("clients.form.tagsHint"))}
        </div>

        <h3 className={section}>{t("clients.form.sectionTargeting")}</h3>
        <div className="grid grid-cols-2 gap-3">
          {f("target_city", t("clients.form.city"), { placeholder: "Antalya" })}
          {f("target_districts", t("clients.form.districts"), {}, t("clients.form.listHint"))}
          {f("excluded_areas", t("clients.form.excluded"), {}, t("clients.form.listHint"))}
          {f("services", t("clients.form.services"), {}, t("clients.form.listHint"))}
        </div>

        <h3 className={section}>{t("clients.form.sectionHours")}</h3>
        <div className="grid grid-cols-3 gap-3">
          {f("hours_weekdays", t("clients.form.weekdays"), { placeholder: "09:00-18:00", className: "tabular" })}
          {f("hours_saturday", t("clients.form.saturday"), { placeholder: "10:00-14:00", className: "tabular" })}
          {f("hours_sunday", t("clients.form.sunday"), { className: "tabular" })}
        </div>
        <p className="mt-1 text-2xs text-fg-faint">{t("clients.form.hoursHint")}</p>

        <h3 className={section}>{t("clients.form.sectionBudget")}</h3>
        <div className="grid grid-cols-[1fr_1fr_110px] gap-3">
          {f("monthly_budget", t("clients.form.budget"), { inputMode: "decimal", className: "tabular" })}
          {f("target_cpa", t("clients.form.cpa"), { inputMode: "decimal", className: "tabular" })}
          <div>
            <Label htmlFor="cf-currency">{t("clients.form.currency")}</Label>
            <Select id="cf-currency" value={values.budget_currency} onChange={set("budget_currency")}>
              {["TRY", "EUR", "USD", "GBP"].map((c) => (
                <option key={c}>{c}</option>
              ))}
            </Select>
          </div>
        </div>

        <h3 className={section}>{t("clients.form.sectionTracking")}</h3>
        <div className="grid grid-cols-2 gap-3">
          {f("ga4_property_id", t("clients.form.ga4"), { inputMode: "numeric", placeholder: "123456789", className: "font-mono" })}
          {f("gtm_container_id", t("clients.form.gtm"), { placeholder: "GTM-XXXXXXX", className: "font-mono" })}
        </div>
        <div className="mt-3">
          <Label htmlFor="cf-ads">{t("clients.form.adsAccount")}</Label>
          <Select id="cf-ads" value={values.ads_account_id} onChange={set("ads_account_id")}>
            <option value="">{t("clients.form.noAdsAccount")}</option>
            {(accounts.data ?? [])
              .filter((a) => !a.is_manager)
              .map((a) => (
                <option key={a.id} value={a.id}>
                  {(a.descriptive_name ?? "—") + " · " + formatCustomerId(a.customer_id)}
                </option>
              ))}
          </Select>
          <FieldError message={err("ads_account_id")} />
          <p className="mt-1 text-2xs text-fg-faint">{t("clients.form.adsLinkNote")}</p>
        </div>

        <div className="mt-4">
          <Label htmlFor="cf-notes">{t("clients.form.notes")}</Label>
          <Textarea id="cf-notes" value={values.notes} onChange={set("notes")} rows={3} maxLength={10000} />
        </div>
      </form>
    </DialogContent>
  );
}

/** What the chosen sector's profile changes in the audit; read-only. */
export function SectorHint({ profile }: { profile: SectorProfile | null }) {
  const { t } = useTranslation();
  if (!profile) return null;
  const flags = [t(`clients.sectorHint.kpi.${profile.primary_kpi}`), profile.local_service ? t("clients.sectorHint.local") : null, profile.phone_first ? t("clients.sectorHint.phone") : null].filter(Boolean);
  return (
    <div className="mt-1 text-2xs text-fg-muted" data-testid="sector-hint">
      <div>{flags.join(" · ")}</div>
      {profile.negative_ideas.length ? <div className="text-fg-faint">{t("clients.sectorHint.negatives", { list: profile.negative_ideas.join(", ") })}</div> : null}
    </div>
  );
}
