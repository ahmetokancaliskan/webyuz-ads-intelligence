import { z } from "zod";

/** Runtime validation of every backend response (defence against drift and bugs). */

export const systemInfoSchema = z.object({
  version: z.string(),
  environment: z.string(),
  python: z.string(),
  platform: z.string(),
  schema_revision: z.string().nullable(),
  schema_head: z.string().nullable(),
  secure_store_available: z.boolean(),
  secure_store_backend: z.string().nullable(),
  secure_store_error: z.string().nullable(),
  data_dir: z.string(),
});
export type SystemInfo = z.infer<typeof systemInfoSchema>;

export const operatingModes = ["audit", "assistant", "autopilot"] as const;
export const appSettingsSchema = z.object({
  language: z.enum(["tr", "en"]),
  theme: z.enum(["system", "light", "dark"]),
  operating_mode: z.enum(operatingModes),
  table_density: z.enum(["compact", "comfortable"]),
  ads_daily_operation_budget: z.number().int().default(2000),
  sync_backfill_days: z.number().int().default(30),
  auto_sync_enabled: z.boolean().default(false),
  auto_sync_interval_hours: z.number().int().default(24),
  ai_enabled: z.boolean().default(false),
  ai_monthly_budget_usd: z.number().int().default(10),
  autopilot_account_ids: z.array(z.string()).default([]),
  autopilot_rules: z.array(z.string()).default([]),
  autopilot_daily_limit: z.number().int().default(5),
});
export type AppSettings = z.infer<typeof appSettingsSchema>;

export const credentialKinds = [
  "google_ads_developer_token",
  "google_oauth_client_id",
  "google_oauth_client_secret",
  "anthropic_api_key",
  "pagespeed_api_key",
  "meta_access_token",
] as const;
export type CredentialKind = (typeof credentialKinds)[number];

export const credentialsOverviewSchema = z.object({
  secure_store_available: z.boolean(),
  backend: z.string().nullable(),
  items: z.array(
    z.object({
      kind: z.enum(credentialKinds),
      configured: z.boolean(),
      updated_at: z.string().nullable(),
    }),
  ),
});
export type CredentialsOverview = z.infer<typeof credentialsOverviewSchema>;

export const tagSchema = z.object({ id: z.string(), name: z.string(), color: z.string().nullable() });
export type Tag = z.infer<typeof tagSchema>;

const hoursSchema = z.record(z.string(), z.array(z.object({ open: z.string(), close: z.string() })));

export const clientProfileSchema = z.object({
  ads_account_id: z.string().nullable(),
  ga4_property_id: z.string().nullable(),
  gtm_container_id: z.string().nullable(),
  gbp_location_name: z.string().nullable(),
  target_city: z.string().nullable(),
  target_districts: z.array(z.string()),
  service_areas: z.array(z.string()),
  excluded_areas: z.array(z.string()),
  monthly_budget_micros: z.number().int().nullable(),
  target_cpa_micros: z.number().int().nullable(),
  budget_currency: z.string().nullable(),
  conversion_types: z.array(z.string()),
  business_hours: hoursSchema,
  services: z.array(z.string()),
});

export const clientSchema = z.object({
  id: z.string(),
  name: z.string(),
  sector_code: z.string().nullable(),
  phone: z.string().nullable(),
  website: z.string().nullable(),
  notes: z.string().nullable(),
  archived: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
  tags: z.array(tagSchema),
  profile: clientProfileSchema.nullable(),
});
export type Client = z.infer<typeof clientSchema>;

export const clientListSchema = z.object({ items: z.array(clientSchema), total: z.number().int() });
export type ClientList = z.infer<typeof clientListSchema>;

export const sectorProfileSchema = z.object({
  primary_kpi: z.enum(["calls", "leads", "bookings", "sales"]),
  local_service: z.boolean(),
  phone_first: z.boolean(),
  free_allowed: z.array(z.string()),
  info_allowed: z.array(z.string()),
  irrelevant: z.array(z.string()),
  negative_ideas: z.array(z.string()),
});
export type SectorProfile = z.infer<typeof sectorProfileSchema>;
export const sectorSchema = z.object({
  code: z.string(),
  name_tr: z.string(),
  name_en: z.string(),
  profile: sectorProfileSchema.nullable().optional(),
});
export type Sector = z.infer<typeof sectorSchema>;

export const backupSchema = z.object({ name: z.string(), size_bytes: z.number(), created_at: z.string() });
export type Backup = z.infer<typeof backupSchema>;

export const integritySchema = z.object({
  ok: z.boolean(),
  integrity: z.array(z.string()),
  foreign_key_violations: z.number(),
});

export const auditEntrySchema = z.object({
  id: z.string(),
  occurred_at: z.string(),
  actor: z.string(),
  action: z.string(),
  entity_type: z.string().nullable(),
  entity_id: z.string().nullable(),
});
export type AuditEntry = z.infer<typeof auditEntrySchema>;

export const apiErrorSchema = z.object({
  error: z.object({
    code: z.string(),
    message: z.string().optional(),
    details: z.array(z.object({ loc: z.array(z.union([z.string(), z.number()])), type: z.string().nullable().optional(), msg: z.string() })).optional(),
  }),
});

/* ---------- client form (mirrors backend validation for instant feedback) ---------- */

const HOURS_RE = /^(([01]\d|2[0-3]):[0-5]\d)-(([01]\d|2[0-3]):[0-5]\d|24:00)$/;
/** "09:00-18:00", or empty for closed. */
const hoursField = z
  .string()
  .trim()
  .refine((v) => {
    if (v === "") return true;
    const m = HOURS_RE.exec(v.replace(/\s/g, ""));
    return m != null && (m[1] ?? "") < (m[3] ?? "");
  }, "invalid_hours");

export const clientFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(200),
  sector_code: z.string().optional(),
  phone: z
    .string()
    .trim()
    .max(32)
    .refine((v) => v === "" || /^[+\d\s().-]{7,}$/.test(v), "invalid_phone"),
  website: z
    .string()
    .trim()
    .max(2048)
    .refine((v) => v === "" || /^(https?:\/\/)?[^\s/$.?#][^\s]*\.[^\s]{2,}$/i.test(v), "invalid_url"),
  tags: z.string(),
  target_city: z.string().trim().max(100),
  target_districts: z.string(),
  excluded_areas: z.string(),
  services: z.string(),
  monthly_budget: z.string(),
  target_cpa: z.string(),
  budget_currency: z.string().regex(/^[A-Z]{3}$/),
  ga4_property_id: z.string().trim().refine((v) => v === "" || /^\d{6,12}$/.test(v), "invalid_ga4"),
  gtm_container_id: z.string().trim().refine((v) => v === "" || /^GTM-[A-Z0-9]{4,10}$/.test(v), "invalid_gtm"),
  ads_account_id: z.string(),
  hours_weekdays: hoursField,
  hours_saturday: hoursField,
  hours_sunday: hoursField,
  notes: z.string().max(10000),
});
export type ClientFormValues = z.infer<typeof clientFormSchema>;

/* ---------------- Google (Phase 2) ---------------- */
export const connectionStatuses = ["active", "needs_reauth", "revoked", "error"] as const;
export const googleConnectionSchema = z.object({
  id: z.string(),
  email: z.string(),
  status: z.enum(connectionStatuses),
  granted_scopes: z.array(z.string()),
  last_checked_at: z.string().nullable(),
  last_discovered_at: z.string().nullable(),
  last_error_code: z.string().nullable(),
  created_at: z.string(),
  account_count: z.number().int(),
});
export type GoogleConnection = z.infer<typeof googleConnectionSchema>;

export const authStartSchema = z.object({
  flow_id: z.string(),
  authorization_url: z.string().url(),
  browser_opened: z.boolean(),
});
export type AuthStart = z.infer<typeof authStartSchema>;

export const authFlowSchema = z.object({
  flow_id: z.string(),
  status: z.enum(["pending", "completed", "failed", "cancelled"]),
  error_code: z.string().nullable(),
  connection_id: z.string().nullable(),
});
export type AuthFlow = z.infer<typeof authFlowSchema>;

export const discoverySchema = z.object({
  accessible: z.number().int(),
  accounts_total: z.number().int(),
  new_accounts: z.number().int(),
  removed_paths: z.number().int(),
  failed: z.array(z.object({ customer_id: z.string(), error_code: z.string() })),
  operations_used: z.number().int(),
});
export type Discovery = z.infer<typeof discoverySchema>;

export const adsAccountSchema = z.object({
  id: z.string(),
  customer_id: z.string(),
  descriptive_name: z.string().nullable(),
  currency_code: z.string().nullable(),
  time_zone: z.string().nullable(),
  is_manager: z.boolean(),
  is_test_account: z.boolean(),
  status: z.string().nullable(),
  last_synced_at: z.string().nullable().default(null),
  access: z.array(
    z.object({
      connection_id: z.string(),
      connection_email: z.string(),
      login_customer_id: z.string().nullable(),
      hidden: z.boolean(),
      last_verified_at: z.string().nullable(),
    }),
  ),
});
export type AdsAccount = z.infer<typeof adsAccountSchema>;

/* ---------------- Sync & reports (Phase 2) ---------------- */
export const syncJobSchema = z.object({
  id: z.string(),
  kind: z.enum(["account_sync", "discovery", "diagnostic"]),
  ads_account_id: z.string().nullable(),
  status: z.enum(["queued", "running", "succeeded", "failed"]),
  date_from: z.string().nullable(),
  date_to: z.string().nullable(),
  queued_at: z.string(),
  started_at: z.string().nullable(),
  finished_at: z.string().nullable(),
  attempts: z.number().int(),
  operations_used: z.number().int(),
  rows_written: z.number().int(),
  error_code: z.string().nullable(),
});
export type SyncJob = z.infer<typeof syncJobSchema>;

export const syncEnqueueSchema = z.object({
  queued: z.number().int(),
  job_ids: z.array(z.string()),
  skipped_open: z.number().int(),
  skipped_no_access: z.number().int(),
});
export const syncUsageSchema = z.object({ operations_used_24h: z.number().int(), daily_budget: z.number().int() });

export const metricsSchema = z.object({
  impressions: z.number(),
  clicks: z.number(),
  cost_micros: z.number(),
  conversions: z.number(),
  conversions_value_micros: z.number(),
  all_conversions: z.number(),
  ctr: z.number().nullable(),
  average_cpc_micros: z.number().nullable(),
  conversion_rate: z.number().nullable(),
  cost_per_conversion_micros: z.number().nullable(),
  roas: z.number().nullable(),
});
export type Metrics = z.infer<typeof metricsSchema>;

export const campaignReportSchema = z.object({
  account_id: z.string(),
  customer_id: z.string(),
  account_name: z.string().nullable(),
  currency_code: z.string().nullable(),
  time_zone: z.string().nullable(),
  date_from: z.string(),
  date_to: z.string(),
  previous_from: z.string(),
  previous_to: z.string(),
  synced_from: z.string().nullable(),
  synced_to: z.string().nullable(),
  coverage_complete: z.boolean(),
  last_synced_at: z.string().nullable(),
  totals: metricsSchema,
  previous_totals: metricsSchema,
  campaigns: z.array(
    z.object({
      campaign_id: z.string(),
      name: z.string().nullable(),
      status: z.string().nullable(),
      primary_status: z.string().nullable(),
      channel_type: z.string().nullable(),
      bidding_strategy_type: z.string().nullable(),
      budget_amount_micros: z.number().nullable(),
      metrics: metricsSchema,
    }),
  ),
});
export type CampaignReport = z.infer<typeof campaignReportSchema>;

const coverageShape = {
  account_id: z.string(),
  customer_id: z.string(),
  account_name: z.string().nullable(),
  currency_code: z.string().nullable(),
  time_zone: z.string().nullable(),
  date_from: z.string(),
  date_to: z.string(),
  synced_from: z.string().nullable(),
  synced_to: z.string().nullable(),
  coverage_complete: z.boolean(),
  last_synced_at: z.string().nullable(),
};

export const keywordReportSchema = z.object({
  ...coverageShape,
  keywords: z.array(
    z.object({
      ad_group_id: z.string(),
      criterion_id: z.string(),
      text: z.string().nullable(),
      match_type: z.string().nullable(),
      status: z.string().nullable(),
      quality_score: z.number().int().nullable(),
      campaign_name: z.string().nullable(),
      ad_group_name: z.string().nullable(),
      metrics: metricsSchema,
    }),
  ),
});
export type KeywordReport = z.infer<typeof keywordReportSchema>;

const clickCountsShape = { clicks: z.number().int(), invalid_clicks: z.number().int(), rate: z.number().nullable() };

/** Invalid clicks Google filtered (ADR-028). No IP address or per-click data exists here. */
export const clickQualitySchema = z.object({
  account_id: z.string(),
  customer_id: z.string(),
  account_name: z.string().nullable(),
  currency_code: z.string().nullable(),
  time_zone: z.string().nullable(),
  date_from: z.string(),
  date_to: z.string(),
  previous_from: z.string(),
  previous_to: z.string(),
  synced_from: z.string().nullable(),
  synced_to: z.string().nullable(),
  coverage_complete: z.boolean(),
  last_synced_at: z.string().nullable(),
  stream_status: z.enum(["ok", "unavailable"]).nullable(),
  stream_error: z.string().nullable(),
  totals: z.object(clickCountsShape),
  previous_totals: z.object(clickCountsShape),
  days: z.array(z.object({ ...clickCountsShape, date: z.string() })),
  campaigns: z.array(
    z.object({
      ...clickCountsShape,
      campaign_id: z.string(),
      name: z.string().nullable(),
      status: z.string().nullable(),
      channel_type: z.string().nullable(),
      ip_exclusion: z.enum(["campaign", "account", "unknown"]),
    }),
  ),
  signals: z.array(
    z.object({
      code: z.enum(["CQ-001", "CQ-002", "CQ-003", "CQ-004", "CQ-005"]),
      severity: z.enum(["info", "medium", "high"]),
      campaign_id: z.string().nullable(),
      date: z.string().nullable(),
      values: z.record(z.string(), z.union([z.number(), z.string(), z.boolean(), z.null()])),
    }),
  ),
});
export type ClickQuality = z.infer<typeof clickQualitySchema>;

export const searchTermReportSchema = z.object({
  ...coverageShape,
  total: z.number().int(),
  search_terms: z.array(
    z.object({
      search_term: z.string(),
      campaign_id: z.string(),
      ad_group_id: z.string(),
      campaign_name: z.string().nullable(),
      ad_group_name: z.string().nullable(),
      status: z.string().nullable(),
      metrics: metricsSchema,
    }),
  ),
});
export type SearchTermReport = z.infer<typeof searchTermReportSchema>;

export const adReportSchema = z.object({
  ...coverageShape,
  ads: z.array(
    z.object({
      ad_group_id: z.string(),
      ad_id: z.string(),
      type: z.string().nullable(),
      status: z.string().nullable(),
      ad_strength: z.string().nullable(),
      approval_status: z.string().nullable(),
      review_status: z.string().nullable(),
      policy_topics: z.array(z.string()),
      final_urls: z.array(z.string()),
      headlines: z.array(z.string()),
      descriptions: z.array(z.string()),
      path1: z.string().nullable(),
      path2: z.string().nullable(),
      campaign_name: z.string().nullable(),
      ad_group_name: z.string().nullable(),
      metrics: metricsSchema,
    }),
  ),
});
export type AdReport = z.infer<typeof adReportSchema>;

export const conversionActionsSchema = z.object({
  account_id: z.string(),
  customer_id: z.string(),
  account_name: z.string().nullable(),
  last_synced_at: z.string().nullable(),
  conversion_actions: z.array(
    z.object({
      conversion_action_id: z.string(),
      name: z.string(),
      status: z.string(),
      type: z.string().nullable(),
      category: z.string().nullable(),
      origin: z.string().nullable(),
      primary_for_goal: z.boolean().nullable(),
      include_in_conversions_metric: z.boolean().nullable(),
      counting_type: z.string().nullable(),
      default_value_micros: z.number().nullable(),
      default_currency_code: z.string().nullable(),
      always_use_default_value: z.boolean().nullable(),
      click_through_lookback_days: z.number().int().nullable(),
      view_through_lookback_days: z.number().int().nullable(),
    }),
  ),
});
export type ConversionActions = z.infer<typeof conversionActionsSchema>;

export const accountsOverviewSchema = z.object({
  date_from: z.string(),
  date_to: z.string(),
  previous_from: z.string(),
  previous_to: z.string(),
  accounts: z.array(
    z.object({
      account_id: z.string(),
      customer_id: z.string(),
      account_name: z.string().nullable(),
      currency_code: z.string().nullable(),
      time_zone: z.string().nullable(),
      last_synced_at: z.string().nullable(),
      synced_from: z.string().nullable(),
      synced_to: z.string().nullable(),
      coverage_complete: z.boolean(),
      totals: metricsSchema,
      previous_totals: metricsSchema,
    }),
  ),
  currencies: z.array(
    z.object({
      currency_code: z.string().nullable(),
      accounts: z.number().int(),
      incomplete_accounts: z.number().int(),
      totals: metricsSchema,
      previous_totals: metricsSchema,
    }),
  ),
});
export type AccountsOverview = z.infer<typeof accountsOverviewSchema>;

export const notificationsSchema = z.object({
  unread: z.number().int(),
  items: z.array(
    z.object({
      key: z.string(),
      kind: z.string(),
      severity: z.enum(["info", "warning", "danger"]),
      params: z.record(z.string(), z.union([z.string(), z.number()])),
      entity_type: z.string().nullable(),
      entity_id: z.string().nullable(),
      since: z.string().nullable(),
      read: z.boolean(),
    }),
  ),
});
export type Notifications = z.infer<typeof notificationsSchema>;

export const severitySchema = z.enum(["critical", "high", "medium", "low", "info"]);
export type Severity = z.infer<typeof severitySchema>;
export const findingStatusSchema = z.enum(["accepted", "rejected", "snoozed"]);
export type FindingStatus = z.infer<typeof findingStatusSchema>;

export const auditFindingSchema = z.object({
  fingerprint: z.string(),
  rule_id: z.string(),
  rule_version: z.number().int(),
  category: z.string(),
  severity: severitySchema,
  confidence: z.number(),
  entity_type: z.string(),
  entity_id: z.string(),
  entity_label: z.string(),
  evidence: z.record(z.string(), z.union([z.string(), z.number(), z.boolean(), z.null()])),
  impact_low_micros: z.number().int().nullable(),
  impact_high_micros: z.number().int().nullable(),
  state: findingStatusSchema.nullable(),
  snooze_until: z.string().nullable(),
});
export type AuditFinding = z.infer<typeof auditFindingSchema>;

export const auditRunSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  currency_code: z.string().nullable(),
  started_at: z.string(),
  date_from: z.string(),
  date_to: z.string(),
  rule_set_version: z.string(),
  health_score: z.number().int().nullable(),
  coverage: z.number(),
  category_scores: z.record(z.string(), z.number().int().nullable()),
  skipped_rules: z.array(z.object({ rule_id: z.string(), reason: z.string() })),
  rules_run: z.number().int(),
  findings: z.array(auditFindingSchema),
});
export type AuditRun = z.infer<typeof auditRunSchema>;

export const auditInboxSchema = z.object({
  accounts_audited: z.number().int(),
  total: z.number().int(),
  items: z.array(
    z.object({
      account_id: z.string(),
      account_name: z.string().nullable(),
      customer_id: z.string(),
      currency_code: z.string().nullable(),
      audited_at: z.string(),
      finding: auditFindingSchema,
    }),
  ),
});
export type AuditInbox = z.infer<typeof auditInboxSchema>;

export const budgetOverviewSchema = z.object({
  accounts: z.array(
    z.object({
      account_id: z.string(),
      customer_id: z.string(),
      account_name: z.string().nullable(),
      client_name: z.string().nullable(),
      currency_code: z.string().nullable(),
      today: z.string(),
      days_in_month: z.number().int(),
      elapsed_days: z.number().int(),
      month_covered: z.boolean(),
      mtd_cost_micros: z.number().int(),
      projected_micros: z.number().int().nullable(),
      daily_budget_micros: z.number().int(),
      monthly_budget_micros: z.number().int().nullable(),
      budget_currency_mismatch: z.boolean(),
      pacing: z.number().nullable(),
      limited_campaigns: z.array(
        z.object({
          campaign_id: z.string(),
          name: z.string(),
          budget_micros: z.number().int().nullable(),
          impression_share: z.number(),
          budget_lost: z.number().nullable(),
        }),
      ),
    }),
  ),
});
export type BudgetOverview = z.infer<typeof budgetOverviewSchema>;

// ---- AI analysis (Phase 4) --------------------------------------------------

const level = z.enum(["low", "medium", "high"]);
export type Level = z.infer<typeof level>;

export const aiStatusSchema = z.object({
  provider: z.string(),
  model: z.string(),
  enabled: z.boolean(),
  key_configured: z.boolean(),
  secure_store_available: z.boolean(),
  monthly_budget_usd_micros: z.number().int(),
  month_spent_usd_micros: z.number().int(),
  month_analyses: z.number().int(),
});
export type AIStatus = z.infer<typeof aiStatusSchema>;

export const aiPreviewSchema = z.object({
  account_id: z.string(),
  audit_run_id: z.string(),
  audited_at: z.string(),
  system: z.string(),
  user: z.string(),
  estimated_input_tokens: z.number().int(),
  max_output_tokens: z.number().int(),
  worst_case_usd_micros: z.number().int(),
  remaining_budget_usd_micros: z.number().int(),
});
export type AIPreview = z.infer<typeof aiPreviewSchema>;

export const accountAnalysisSchema = z.object({
  summary: z.string(),
  priorities: z.array(z.object({ finding_ref: z.string(), why: z.string(), expected_effect: level, effort: level })),
  suggestions: z.array(z.object({ title: z.string(), detail: z.string(), related_findings: z.array(z.string()), risk: level })),
  data_gaps: z.array(z.string()),
});
export type AccountAnalysis = z.infer<typeof accountAnalysisSchema>;

export const aiAnalysisSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  audit_run_id: z.string().nullable(),
  created_at: z.string(),
  provider: z.string(),
  model: z.string(),
  status: z.enum(["succeeded", "failed"]),
  error_code: z.string().nullable(),
  input_tokens: z.number().int(),
  output_tokens: z.number().int(),
  cost_usd_micros: z.number().int(),
  analysis: accountAnalysisSchema.nullable(),
  dropped_refs: z.number().int(),
  findings: z.record(
    z.string(),
    z.object({ fingerprint: z.string(), rule_id: z.string(), entity_label: z.string(), severity: z.string().nullable() }),
  ),
  campaigns: z.record(z.string(), z.string()),
});
export type AIAnalysis = z.infer<typeof aiAnalysisSchema>;
export const aiAnalysisListSchema = z.object({ items: z.array(aiAnalysisSchema) });

export type ChatTurn = { role: "user" | "assistant"; content: string };
export const chatOutSchema = z.object({
  status: z.enum(["succeeded", "failed"]),
  error_code: z.string().nullable(),
  answer: z.string().nullable(),
  finding_refs: z.array(z.string()),
  dropped_refs: z.number().int(),
  findings: aiAnalysisSchema.shape.findings,
  campaigns: z.record(z.string(), z.string()),
  input_tokens: z.number().int(),
  cache_read_tokens: z.number().int(),
  output_tokens: z.number().int(),
  cost_usd_micros: z.number().int(),
});
export type ChatOut = z.infer<typeof chatOutSchema>;

// ---- Phase 5: controlled changes (ADR-022) ----------------------------------
export const changeActions = ["pause_keyword", "enable_keyword", "add_campaign_negative", "remove_campaign_negative"] as const;
export const changeStatuses = ["draft", "validated", "applying", "applied", "failed", "rejected", "reverted", "interrupted"] as const;
export const changeEventSchema = z.object({
  event: z.string(),
  occurred_at: z.string(),
  operations: z.number().int(),
  details: z.record(z.string(), z.unknown()),
});
export const changeSchema = z.object({
  id: z.string(),
  ads_account_id: z.string(),
  action: z.enum(changeActions),
  target: z.record(z.string(), z.unknown()),
  params: z.record(z.string(), z.unknown()),
  label: z.string(),
  risk: z.enum(["low", "medium", "high"]),
  origin: z.enum(["user", "autopilot"]).default("user"),
  status: z.enum(changeStatuses),
  finding_fingerprint: z.string().nullable(),
  revert_of_id: z.string().nullable(),
  before: z.record(z.string(), z.unknown()).nullable(),
  after: z.record(z.string(), z.unknown()).nullable(),
  error_code: z.string().nullable(),
  created_at: z.string(),
  validated_at: z.string().nullable(),
  approved_at: z.string().nullable(),
  applied_at: z.string().nullable(),
  reverted_at: z.string().nullable(),
  validation_expires_at: z.string().nullable(),
  events: z.array(changeEventSchema),
});
export const changeListSchema = z.object({ items: z.array(changeSchema), assistant_mode: z.boolean() });
export type Change = z.infer<typeof changeSchema>;
export type ChangeStatus = (typeof changeStatuses)[number];

// ---- Phase 6: web site audit (ADR-023) ----------------------------------------
export const siteSeverity = z.enum(["critical", "high", "medium", "low", "info"]);
export const siteFindingSchema = z.object({
  rule_id: z.string(),
  severity: siteSeverity,
  url: z.string(),
  evidence: z.record(z.string(), z.unknown()),
});
export const sitePageSchema = z.object({
  source: z.enum(["site", "ad"]),
  is_home: z.boolean(),
  url: z.string(),
  final_url: z.string(),
  status_code: z.number().int().nullable(),
  error_code: z.string().nullable(),
  redirects: z.array(z.string()),
  elapsed_ms: z.number().int(),
  bytes: z.number().int(),
  facts: z
    .object({
      title: z.string().nullable(),
      viewport: z.string().nullable(),
      gtm_ids: z.array(z.string()),
      ga4_ids: z.array(z.string()),
      ads_ids: z.array(z.string()),
      conversion_event: z.boolean(),
      tel_links: z.array(z.string()),
      forms: z.number().int(),
      whatsapp_links: z.number().int(),
    })
    .passthrough()
    .nullable(),
});
const psiRunSchema = z.object({
  strategy: z.string(),
  analyzed_at: z.string().nullable(),
  scores: z.record(z.string(), z.number().int().nullable()),
  lab: z.record(z.string(), z.number().nullable()),
  field: z
    .object({
      overall: z.string().nullable(),
      origin_fallback: z.boolean(),
      metrics: z.record(z.string(), z.object({ p75: z.number().nullable(), category: z.string() })),
    })
    .nullable(),
});
export const pagespeedSchema = z.object({
  pages: z.array(
    z.object({
      url: z.string(),
      mobile: psiRunSchema.optional(),
      desktop: psiRunSchema.optional(),
      mobile_error: z.string().optional(),
      desktop_error: z.string().optional(),
    }),
  ),
  error: z.string().nullable(),
  with_key: z.boolean(),
});
const ga4TrafficRow = z.object({
  source: z.string(),
  medium: z.string(),
  campaign: z.string(),
  sessions: z.number(),
  engaged_sessions: z.number(),
  key_events: z.number(),
});
export const measurementSchema = z.object({
  ga4_property_id: z.string().nullable(),
  gtm_container_id: z.string().nullable(),
  skipped: z.string().optional(),
  requests: z.number().int(),
  ga4_error: z.string().nullable(),
  gtm_error: z.string().nullable(),
  ga4: z
    .object({
      property_id: z.string(),
      via: z.string(),
      key_events: z.array(z.object({ event_name: z.string(), counting_method: z.string().nullable().optional(), custom: z.boolean() })),
      ads_links: z.array(z.object({ customer_id: z.string(), manager: z.boolean() })),
      traffic: z.object({
        row_count: z.number().int(),
        rows: z.array(ga4TrafficRow),
        sessions: z.number(),
        key_events: z.number(),
        google_cpc_sessions: z.number(),
        rows_complete: z.boolean(),
      }),
    })
    .nullable(),
  gtm: z
    .object({
      public_id: z.string(),
      name: z.string(),
      via: z.string(),
      live: z
        .object({
          version_id: z.string(),
          version_name: z.string(),
          tags: z.array(z.object({ name: z.string(), type: z.string(), paused: z.boolean() })),
          triggers: z.number().int(),
          variables: z.number().int(),
        })
        .nullable(),
    })
    .nullable(),
});
export type Measurement = z.infer<typeof measurementSchema>;
export const siteAuditSchema = z.object({
  id: z.string(),
  client_id: z.string(),
  ads_account_id: z.string().nullable(),
  start_url: z.string().nullable(),
  status: z.enum(["queued", "running", "succeeded", "failed"]),
  error_code: z.string().nullable(),
  created_at: z.string(),
  started_at: z.string().nullable(),
  finished_at: z.string().nullable(),
  requests: z.number().int(),
  findings: z.array(siteFindingSchema),
  with_pagespeed: z.boolean(),
  pagespeed: pagespeedSchema.nullable(),
  with_measurement: z.boolean(),
  measurement: measurementSchema.nullable(),
  pages: z.array(sitePageSchema),
});
export type SiteAudit = z.infer<typeof siteAuditSchema>;
export type SiteFinding = z.infer<typeof siteFindingSchema>;
export type PsiRun = z.infer<typeof psiRunSchema>;

export const reportExportSchema = z.object({
  id: z.string(),
  client_id: z.string(),
  ads_account_id: z.string().nullable(),
  date_from: z.string(),
  date_to: z.string(),
  language: z.enum(["tr", "en"]),
  format: z.enum(["csv", "xlsx", "pdf"]),
  file_name: z.string(),
  bytes: z.number().int(),
  sha256: z.string(),
  coverage_complete: z.boolean(),
  created_at: z.string(),
});
export type ReportExport = z.infer<typeof reportExportSchema>;
export type ReportFormat = ReportExport["format"];

/** Rules whose finding becomes an exact-match negative: the only work the autopilot may do (ADR-029). */
export const autopilotRules = ["ST-001", "ST-002", "ST-003", "ST-006", "ST-008"] as const;
export const autopilotStatusSchema = z.object({
  active: z.boolean(),
  rules: z.array(z.string()),
  daily_limit: z.number().int(),
  min_confidence: z.number(),
  accounts: z.array(
    z.object({
      account_id: z.string(),
      customer_id: z.string(),
      account_name: z.string().nullable(),
      currency_code: z.string().nullable(),
      enrolled: z.boolean(),
      used_24h: z.number().int(),
      last_synced_at: z.string().nullable(),
      data_fresh: z.boolean(),
      candidates: z.array(
        z.object({ fingerprint: z.string(), rule_id: z.string(), entity_label: z.string(), confidence: z.number(), impact_high_micros: z.number().nullable() }),
      ),
    }),
  ),
});
export type AutopilotStatus = z.infer<typeof autopilotStatusSchema>;
export const autopilotRunSchema = z.object({
  accounts: z.array(z.object({ account_id: z.string(), applied: z.number().int(), stopped: z.string().nullable(), skipped: z.string().nullable() })),
});

/** Meta Ads, read-only (ADR-030). Amounts are micros in the account's own currency. */
export const metaStatusSchema = z.object({
  token_configured: z.boolean(),
  secure_store_available: z.boolean(),
  api_version: z.string(),
  accounts: z.number().int(),
  visible_accounts: z.number().int(),
});
export type MetaStatus = z.infer<typeof metaStatusSchema>;

export const metaIdentitySchema = z.object({ id: z.string(), name: z.string().nullable() });

export const metaAccountSchema = z.object({
  id: z.string(),
  account_id: z.string(),
  name: z.string().nullable(),
  currency_code: z.string().nullable(),
  time_zone: z.string().nullable(),
  account_status: z.number().int().nullable(),
  disable_reason: z.number().int().nullable(),
  business_name: z.string().nullable(),
  client_id: z.string().nullable(),
  visible: z.boolean(),
  last_seen_at: z.string().nullable(),
  last_synced_at: z.string().nullable(),
  last_sync_status: z.string().nullable(),
  last_sync_error: z.string().nullable(),
  synced_from: z.string().nullable(),
  synced_to: z.string().nullable(),
});
export type MetaAccount = z.infer<typeof metaAccountSchema>;

const metaTotals = {
  impressions: z.number().int(),
  clicks: z.number().int(),
  spend_micros: z.number().int(),
  ctr: z.number().nullable(),
  cpc_micros: z.number().int().nullable(),
  cpm_micros: z.number().int().nullable(),
};

export const metaReportSchema = z.object({
  account: metaAccountSchema,
  date_from: z.string(),
  date_to: z.string(),
  coverage_complete: z.boolean(),
  totals: z.object(metaTotals),
  days: z.array(z.object({ date: z.string(), ...metaTotals })),
  campaigns: z.array(
    z.object({
      campaign_id: z.string(),
      name: z.string().nullable(),
      status: z.string().nullable(),
      effective_status: z.string().nullable(),
      objective: z.string().nullable(),
      daily_budget_micros: z.number().int().nullable(),
      lifetime_budget_micros: z.number().int().nullable(),
      ...metaTotals,
    }),
  ),
  signals: z
    .array(
      z.object({
        code: z.string(),
        severity: z.enum(["high", "medium", "info"]),
        campaign_id: z.string().nullable(),
        values: z.record(z.string(), z.union([z.number(), z.string(), z.null()])),
      }),
    )
    .default([]),
});
export type MetaReport = z.infer<typeof metaReportSchema>;

// ── Live API diagnostics (ADR-032) ───────────────────────────────────────────
export const diagnosticCheckSchema = z.object({
  name: z.string(),
  status: z.enum(["ok", "error", "skipped"]),
  rows: z.number().int().nullable(),
  code: z.string().nullable(),
  detail: z.string().nullable(),
  ms: z.number().int(),
});
export type DiagnosticCheck = z.infer<typeof diagnosticCheckSchema>;

export const diagnosticSchema = z.object({
  source: z.enum(["google_ads", "meta_ads"]),
  api_version: z.string(),
  account_ref: z.string(),
  day: z.string(),
  started_at: z.string(),
  operations_used: z.number().int(),
  ok: z.number().int(),
  failed: z.number().int(),
  checks: z.array(diagnosticCheckSchema),
  text: z.string(),
});
export type Diagnostic = z.infer<typeof diagnosticSchema>;
