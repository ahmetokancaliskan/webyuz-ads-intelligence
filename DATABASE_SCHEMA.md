# Veritabanı şeması

Motor: SQLite 3 (WAL) · ORM: SQLAlchemy 2.1 · Migration: Alembic 1.20 · Kaynak: `backend/src/webyuz_backend/db/models.py`

Durum sütunu: **P1** = Phase 1'de oluşturuldu ve test edildi (`0001_initial`), **P2+** = tasarlandı, ilgili fazda migration ile eklenecek.

## Kurallar
- PK: UUID v4 metin (36). Google kimlikleri ayrı sütunda (customer_id, resource_name, criterion_id…), PK olarak kullanılmaz.
- Google Ads customer ID: 10 haneli metin, tiresiz (`CHECK length=10`). Resource name: `customers/{cid}/campaigns/{id}` biçimi, Google'ın verdiği şekliyle saklanır.
- Para: `*_micros BIGINT` + `currency_code CHAR(3)`. Farklı para birimleri sorgu katmanında asla toplanmaz.
- Zaman: UTC, timezone-aware. Raporlama tarihleri (`date`) hesabın kendi saat diliminde (Google Ads segment.date) tutulur.
- Hesap izolasyonu: tüm Ads verisi `ads_account_id` FK'si taşır; sorgular servis katmanında hesaba göre kapsamlanır.
- Sırlar: hiçbir tabloda sır değeri yok; `secret_refs` yalnızca kasa anahtarını tutar.

## ERD (özet)

```mermaid
erDiagram
  google_connections ||--o{ account_access : "erişir"
  google_ads_accounts ||--o{ account_access : "erişilir"
  secret_refs ||--o| google_connections : "refresh token"
  clients ||--|| client_profiles : ""
  client_profiles }o--o| google_ads_accounts : "eşleşir"
  clients }o--o| sector_profiles : ""
  clients ||--o{ client_tags : ""
  tags ||--o{ client_tags : ""
  google_ads_accounts ||--o{ campaigns : ""
  campaigns ||--o{ ad_groups : ""
  ad_groups ||--o{ ads : ""
  ad_groups ||--o{ keywords : ""
  ad_groups ||--o{ search_term_daily_metrics : ""
  ad_groups ||--o{ ads : ""
  google_ads_accounts ||--o{ conversion_actions : ""
  google_ads_accounts ||--o{ campaign_daily_metrics : ""
  google_ads_accounts ||--o{ segment_daily_metrics : ""
  google_ads_accounts ||--o{ location_daily_metrics : ""
  google_ads_accounts ||--o{ invalid_click_daily_metrics : ""
  clients |o--o{ meta_ad_accounts : ""
  meta_ad_accounts ||--o{ meta_campaigns : ""
  meta_ad_accounts ||--o{ meta_daily_metrics : ""
  keywords ||--o{ keyword_daily_metrics : ""
  ads ||--o{ ad_daily_metrics : ""
  google_ads_accounts ||--o{ sync_jobs : ""
  google_ads_accounts ||--o{ audit_runs : ""
  audit_runs ||--o{ audit_findings : ""
  google_ads_accounts ||--o{ finding_states : ""
  google_ads_accounts ||--o{ change_requests : ""
  change_requests ||--o{ change_events : ""
  change_requests |o--o| change_requests : "geri alma"
  google_ads_accounts ||--o{ ai_analyses : ""
  clients ||--o{ site_audits : ""
  site_audits ||--o{ site_pages : ""
  clients ||--o{ reports : ""
```

## Tablolar

| Tablo | Durum | Anahtar alanlar | Not |
|---|---|---|---|
| application_settings | P1 | key PK, value JSON | Tip güvenliği `AppSettings` (Pydantic) ile |
| secret_refs | P1 | kind+scope UNIQUE, vault_service, vault_username | Değer yok, yalnızca işaretçi |
| google_connections | P1 | google_subject UNIQUE, email, status CHECK, refresh_token_ref_id FK | Mükerrer Google hesabı `sub` ile engellenir |
| google_ads_accounts | P1 | customer_id UNIQUE, resource_name, currency_code, time_zone, is_manager, is_test_account | Bir hesap tüm bağlantılarda tekildir |
| sync_jobs | P2 | status/kind CHECK, ads_account_id FK CASCADE, connection_id FK SET NULL | Hesap senkronizasyonu, keşif ve canlı doğrulama (`diagnostic`, P8 `0018_diagnostic_jobs`, hesapsız) işleri; `operations_used` 24 saatlik işlem bütçesini besler; açık işler yeniden başlatmada `interrupted`. P3: `data_version` (okunan akış kümesi, ADR-019) |
| campaigns | P2 | (ads_account_id, campaign_id) UNIQUE | Son bilinen kampanya özellikleri; bütçe micros. P3: target_google_search / target_search_network / target_content_network, positive_geo_target_type |
| campaign_daily_metrics | P2 | PK (ads_account_id, campaign_id, date) | Günlük metrikler, hesap saat dilimi; para micros (hesap para birimi). Pencere her senkronizasyonda atomik olarak değiştirilir. P3: search_impression_share, search_budget_lost_is, search_rank_lost_is (Google'ın verdiği haliyle, NULL = yok) |
| segment_daily_metrics | P3 | PK (ads_account_id, date, hour, device) | Saat (hesap saat dilimi) × cihaz, hesap düzeyinde; kampanya satırları toplanır |
| location_daily_metrics | P3 | PK (ads_account_id, view, date, country_criterion_id, dimension) | `view` = user_location (targeted / not_targeted) veya geographic (LOCATION_OF_PRESENCE / AREA_OF_INTEREST); ülke düzeyi |
| ad_groups | P2 | (ads_account_id, ad_group_id) UNIQUE; campaign_id, name, status | Son bilinen durum; her senkronizasyonda yenilenir (kaldırılanlar düşer) |
| keywords | P2 | (ads_account_id, ad_group_id, criterion_id) UNIQUE; text, match_type, status, quality_score | Yalnız pozitif, kaldırılmamış anahtar kelimeler; snapshot |
| keyword_daily_metrics | P2 | PK (ads_account_id, ad_group_id, criterion_id, date) | Günlük metrikler; pencere atomik olarak değiştirilir. Kaldırılmış kelimenin geçmiş metrikleri korunur |
| search_term_daily_metrics | P2 | PK (ads_account_id, campaign_id, ad_group_id, search_term(500), date); idx (ads_account_id, date) | Google'ın paylaşmadığı terimler satır olarak tutulmaz; `status` = ekleme durumu |
| ads | P2 | (ads_account_id, ad_group_id, ad_id) UNIQUE; type, status, ad_strength, approval/review status, policy_topics JSON, final_urls JSON, headlines/descriptions JSON, path1/2 | Snapshot; RSA metinleri |
| ad_daily_metrics | P2 | PK (ads_account_id, ad_group_id, ad_id, date) | Günlük reklam metrikleri; kaldırılan reklamın geçmişi korunur |
| conversion_actions | P2 | (ads_account_id, conversion_action_id) UNIQUE; category, origin, primary_for_goal, include_in_conversions_metric, counting_type, default_value_micros + default_currency_code, lookback günleri | Snapshot; varsayılan değer kendi para biriminde |
| notification_states | P2 | dedup_key PK, read_at | Bildirimler mevcut durumdan türetilir (yeniden yetki, son senkronizasyon hatası, bütçe ≥ %90); yalnızca okundu bilgisi saklanır, 30 gün sonra budanır |
| account_access | P1 | (connection_id, ads_account_id, login_customer_id) UNIQUE, `hidden` (P2) | Erişim yolları; MCC üzerinden erişimde login_customer_id dolu. SQLite NULL'ları farklı saydığından doğrudan erişim (NULL) tekilliği servis katmanında sağlanır |
| sector_profiles | P1 | code PK, name_tr, name_en, version, definition JSON | 19 sektör tohumlandı; tanım içerikleri Phase 3/4 |
| clients | P1 | name, search_key (Türkçe katlanmış, indeksli), sector_code FK, archived | |
| client_profiles | P1 | client_id PK/FK, ads_account_id UNIQUE FK, ga4/gtm/gbp kimlikleri, bölgeler JSON, bütçe micros, çalışma saatleri JSON | |
| tags / client_tags | P1 | name UNIQUE / (client_id, tag_id) PK | |
| audit_log | P1 | occurred_at idx, action, entity | Uygulama içi yerel işlem kaydı (redakte detay) |
| audit_runs | P3 | ads_account_id FK CASCADE, idx (ads_account_id, started_at), date_from/date_to, rule_set_version, health_score (NULL = yetersiz veri), coverage, category_scores JSON, skipped_rules JSON, rules_run | Hesap başına son 20 çalıştırma tutulur. Kural kataloğu kodda (`audit/rules`), tablo yok |
| audit_findings | P3 | run_id FK CASCADE, fingerprint, rule_id, rule_version, category, severity, confidence, entity_type/id/label, evidence JSON, impact_low/high_micros | Metin değil kanıt saklanır; tahmini etki aralık olarak, hesap para biriminde |
| finding_states | P3 | PK (ads_account_id, fingerprint), status (accepted/rejected/snoozed), snooze_until | Kullanıcı kararı çalıştırmalar arasında korunur |
| ai_analyses | P4 ✅ (`0009_ai_analyses`, `0010_ai_chat_usage`) | kind (analysis/chat), cache_write/cache_read token, ads_account_id, audit_run_id (SET NULL), provider, model, status (succeeded/failed), error_code, input/output token, cost_usd_micros, payload_sha256, request_id, result JSON (temizlenmiş analiz + yerel F/K referans haritası) | İstek metni saklanmaz; aylık harcama bu tablodan hesaplanır |
| change_requests | P5 ✅ (`0011_change_requests`) | ads_account_id FK (CASCADE), idempotency_key UNIQUE, action (pause_keyword/enable_keyword/add_campaign_negative/remove_campaign_negative; CHECK), target JSON (kimlikler), params JSON (metin, eşleme, durum), label, risk, status (draft/validated/applying/applied/failed/rejected/reverted/interrupted; CHECK), finding_fingerprint, revert_of_id (öz FK, SET NULL), before/after JSON (Google'dan okunan durum), resource_name, error_code, created/validated/approved/applied/reverted_at; indeks (ads_account_id, created_at) | Öneri, onay, uygulama ve geri alma tek kayıtta (ADR-022); planlanan `recommendations/approval_requests/optimization_actions/change_snapshots/change_history` tablolarının yerini alır |
| change_events | P5 ✅ | change_id FK (CASCADE), event (created/validated/validation_failed/approved/applied/failed/rejected/reverted/interrupted), occurred_at, operations (API işlemi), details JSON | Yalnızca eklenir; işlem sayısı günlük API bütçesine katılır |
| site_audits | P6 ✅ (`0012_site_audits`) | client_id FK (CASCADE), ads_account_id FK (SET NULL), start_url, status (queued/running/succeeded/failed; CHECK), error_code, created/started/finished_at, requests, findings JSON (WEB kuralları), with_pagespeed, pagespeed JSON (özet skorlar, laboratuvar ve alan metrikleri), with_measurement + measurement JSON (`0013`: GA4 key event'ler, Ads bağlantıları, 28 günlük trafik özeti; GTM kapsayıcı yolu ve yayındaki sürümün etiketleri; hata kodları); indeks (client_id, created_at) | Yarım kalanlar açılışta `interrupted` olur. Sayfa HTML'i saklanmaz, yalnızca çıkarılan bilgiler |
| site_pages | P6 ✅ | audit_id FK (CASCADE), position, source (site/ad), is_home, url, final_url, status_code, error_code, redirects JSON, elapsed_ms, bytes, facts JSON (başlık, viewport, GTM/GA4/AW kimlikleri, tel/form/WhatsApp, robots, canonical, güvensiz kaynak sayısı) | |
| reports | P6 ✅ (`0014_reports`) | client_id FK (CASCADE), ads_account_id FK (SET NULL), date_from/date_to, language (tr/en; CHECK), format (csv/xlsx/pdf; CHECK), file_name, bytes, sha256, coverage_complete, created_at; indeks (client_id, created_at) | Dosya veri klasöründe `reports/<id>.<biçim>`; tabloda yol değil yalnızca ad tutulur. Müşteri başına en yeni 50 rapor (ADR-025) |
| invalid_click_daily_metrics | P8 ✅ (`0015_invalid_clicks`) | PK (ads_account_id, campaign_id, date), clicks, invalid_clicks | Google'ın geçersiz saydığı tıklamalar (ADR-028); kişi/IP verisi yok. Aynı migration `sync_jobs.invalid_clicks_status` (ok/unavailable) ve `invalid_clicks_error` ekler |
| meta_ad_accounts | P8 ✅ (`0017_meta_ads`) | id PK (`act_<id>`), account_id UNIQUE, name, currency_code, time_zone, account_status, disable_reason, business_name, client_id FK SET NULL (idx), visible, last_seen_at, last_synced_at, last_sync_status/error, synced_from/to | Meta reklam hesabı (ADR-030); keşifte görünmeyen hesap `visible=false`, verisi korunur |
| meta_campaigns | P8 ✅ | PK (meta_account_id, campaign_id); name, status, effective_status, objective, daily/lifetime_budget_micros | Son senkronun kampanya özellikleri; bütçe Meta offset tablosuyla micros'a çevrilir |
| meta_daily_metrics | P8 ✅ | PK (meta_account_id, campaign_id, date); impressions, clicks, spend_micros | `campaign_id = ''` hesap düzeyi satırı (gerçek toplam); para birimi hesabın kodu |
| change_requests.origin | P8 ✅ (`0016_autopilot`) | `user` (varsayılan) / `autopilot`; CHECK | Otopilotun yaptığı değişiklikler (ADR-029) |

## Bütünlük, yedek, geri yükleme
- `GET /api/v1/maintenance/integrity` → `PRAGMA integrity_check` + `foreign_key_check`.
- Yedek: online backup API, adlandırma `webyuz-YYYYMMDDTHHMMSSZ[-etiket].db`, `backups/` altında. Ad deseni dışındaki dosyalar listelenmez/geri yüklenmez (path traversal koruması).
- Otomatik yedek: şema yükseltmesinden önce (`-pre_migration`) ve geri yüklemeden önce (`-pre_restore`).
- Yedekler şifrelenmemiştir ve kullanıcı profilinde (`%APPDATA%`) durur; sır içermezler (sırlar kasada). Phase 7: isteğe bağlı şifreli dışa aktarma.

## SaaS geçişi
Tüm iş tablolarına `tenant_id` eklenir (PostgreSQL row-level security), `secret_refs` sunucu tarafı KMS'e taşınır, `audit_log.actor` gerçek kullanıcıya bağlanır.
