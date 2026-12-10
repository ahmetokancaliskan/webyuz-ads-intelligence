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
  ad_groups ||--o{ search_terms : ""
  google_ads_accounts ||--o{ conversion_actions : ""
  google_ads_accounts ||--o{ performance_metrics : ""
  google_ads_accounts ||--o{ sync_jobs : ""
  sync_jobs ||--o{ sync_checkpoints : ""
  audit_runs ||--o{ audit_findings : ""
  audit_rules ||--o{ audit_findings : ""
  audit_findings ||--o{ recommendations : ""
  recommendations ||--o{ approval_requests : ""
  approval_requests ||--o{ optimization_actions : ""
  optimization_actions ||--|| change_snapshots : "önceki değer"
  optimization_actions ||--o{ change_history : ""
  recommendations ||--o{ ai_analysis : ""
```

## Tablolar

| Tablo | Durum | Anahtar alanlar | Not |
|---|---|---|---|
| application_settings | P1 | key PK, value JSON | Tip güvenliği `AppSettings` (Pydantic) ile |
| secret_refs | P1 | kind+scope UNIQUE, vault_service, vault_username | Değer yok, yalnızca işaretçi |
| google_connections | P1 | google_subject UNIQUE, email, status CHECK, refresh_token_ref_id FK | Mükerrer Google hesabı `sub` ile engellenir |
| google_ads_accounts | P1 | customer_id UNIQUE, resource_name, currency_code, time_zone, is_manager, is_test_account | Bir hesap tüm bağlantılarda tekildir |
| sync_jobs | P2 | status/kind CHECK, ads_account_id FK CASCADE, connection_id FK SET NULL | Hesap senkronizasyonu ve keşif işleri; `operations_used` 24 saatlik işlem bütçesini besler; açık işler yeniden başlatmada `interrupted` |
| campaigns | P2 | (ads_account_id, campaign_id) UNIQUE | Son bilinen kampanya özellikleri; bütçe micros |
| campaign_daily_metrics | P2 | PK (ads_account_id, campaign_id, date) | Günlük metrikler, hesap saat dilimi; para micros (hesap para birimi). Pencere her senkronizasyonda atomik olarak değiştirilir |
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
| performance_metrics | P2 | (ads_account_id, level, entity_id, date, segment_key) UNIQUE; impressions, clicks, cost_micros, conversions, conversions_value… | Dar/uzun tablo, segment başına satır; tarih indeksli |
| sync_checkpoints | P2 | (ads_account_id, stream) UNIQUE, last_complete_date, cursor | Incremental sync |
| audit_rules | P3 | rule_id+version UNIQUE, category, enabled, params JSON | Kod modülü ile eşleşir |
| audit_runs | P3 | ads_account FK, started/finished, rule_set_version, data_window | |
| audit_findings | P3 | run FK, rule FK, entity ref, severity, confidence, evidence JSON, impact_low/high_micros | Tahmini etki aralık olarak |
| recommendations | P3 | finding FK, priority, status (open/accepted/rejected/snoozed/applied/reverted), snooze_until | |
| ai_analysis | P4 | subject ref, provider, model, prompt_hash, output JSON (şema doğrulanmış), cost | Kişisel veri saklanmaz |
| approval_requests | P5 | recommendation FK, requested_change JSON, current_value JSON, risk, approved_by/at | |
| optimization_actions | P5 | approval FK, idempotency_key UNIQUE, status, validate_only_result, api_response, partial_failure JSON | |
| change_snapshots | P5 | action FK UNIQUE, before JSON, after JSON, resource_name | Geri alma kaynağı |
| change_history | P5 | action FK, event, occurred_at | |
| reports | P6 | client FK, period, language, format, file_path | |

## Bütünlük, yedek, geri yükleme
- `GET /api/v1/maintenance/integrity` → `PRAGMA integrity_check` + `foreign_key_check`.
- Yedek: online backup API, adlandırma `webyuz-YYYYMMDDTHHMMSSZ[-etiket].db`, `backups/` altında. Ad deseni dışındaki dosyalar listelenmez/geri yüklenmez (path traversal koruması).
- Otomatik yedek: şema yükseltmesinden önce (`-pre_migration`) ve geri yüklemeden önce (`-pre_restore`).
- Yedekler şifrelenmemiştir ve kullanıcı profilinde (`%APPDATA%`) durur; sır içermezler (sırlar kasada). Phase 7: isteğe bağlı şifreli dışa aktarma.

## SaaS geçişi
Tüm iş tablolarına `tenant_id` eklenir (PostgreSQL row-level security), `secret_refs` sunucu tarafı KMS'e taşınır, `audit_log.actor` gerçek kullanıcıya bağlanır.
