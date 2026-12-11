# Mimari — WebYüz Ads Intelligence

Sürüm: Phase 1 (0.1.0) · Son güncelleme: 2026-12-10

## 1. Genel görünüm

```
┌─────────────────────────── Windows masaüstü (tek kullanıcı) ───────────────────────────┐
│                                                                                         │
│  Tauri 2 kabuğu (Rust)                                                                  │
│  ├─ WebView2 penceresi ── React 19 + TS + Tailwind 4 (apps/desktop/src)                │
│  │     │  CSP: connect-src yalnızca 127.0.0.1                                           │
│  │     │  IPC: tek komut `backend_status` (capability: main-window)                     │
│  │     └─ HTTP + Bearer token ──────────────┐                                           │
│  ├─ Sidecar yöneticisi (src-tauri/src/backend.rs)                                       │
│  │     spawn → stdin'e token → stdout'tan {"event":"ready","port":N}                    │
│  ├─ Tek örnek kilidi, system tray                                                       │
│  │                                          ▼                                           │
│  └─ webyuz-backend.exe (PyInstaller, Python 3.13)  ── 127.0.0.1:<rastgele port>         │
│        FastAPI · LocalAuthMiddleware (token + Host + Origin)                            │
│        services → repositories → SQLAlchemy 2 → SQLite (WAL)  %APPDATA%\…\webyuz.db     │
│        vault → keyring → Windows Credential Manager                                     │
│        (Phase 2+) google-ads 35.x → Google Ads API v26 (gRPC, OAuth 2.0)                │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

Neden yerel HTTP + sidecar (Tauri komutları yerine Python'un doğrudan çağrılması değil)?
Google Ads'in resmi ve en olgun istemci kütüphanesi Python'dadır; veri analizi (Polars) ve kural motoru Python'da yazılacaktır.
Rust kabuğu ince tutulur: süreç yaşam döngüsü, pencere, tray, güvenlik sınırı. Ayrıntılı gerekçe: `DECISIONS.md` ADR-001…003.

## 2. Bileşenler

| Bileşen | Konum | Sorumluluk |
|---|---|---|
| Masaüstü kabuğu | `apps/desktop/src-tauri` | Pencere, sidecar başlatma/durdurma, token üretimi, tek örnek, tray |
| Arayüz | `apps/desktop/src` | Sayfalar, durum yönetimi (TanStack Query + Zustand), i18n, Zod doğrulama |
| Yerel API | `backend/src/webyuz_backend/api` | İnce HTTP katmanı, Pydantic doğrulama |
| Servisler | `…/services` | İş kuralları, denetim kaydı |
| Repository | `…/repositories` | Taşınabilir SQLAlchemy sorguları (SQLite → PostgreSQL) |
| Veritabanı | `…/db` | Motor, pragma'lar, Alembic, yedek/geri yükleme, bütünlük |
| Kasa | `…/vault` | OS kimlik bilgisi deposu soyutlaması (fail-closed) |
| Güvenlik | `…/security` | Yerel IPC kimlik doğrulaması, sır maskeleme |

Phase 2+ modülleri: `integrations/google_ads` (OAuth, keşif, GAQL raporlama),
`sync` (iş kuyruğu, checkpoint, rate-limit), `audit` (kural motoru), `ai` (gateway), `webaudit` (SSRF korumalı site okuma, WEB/MSR kuralları),
`integrations/pagespeed.py`, `integrations/google_measurement.py` (GA4/GTM salt okuma), `reports` (PDF/Excel/CSV üretimi, yerel veriden).

## 3. IPC ve yerel güvenlik sınırı

1. Rust, her açılışta `getrandom` ile 256-bit token üretir (64 hex).
2. Sidecar `--data-dir <AppData>` `--env production` ile başlatılır. Token **argüman olarak değil stdin ile** verilir
   (süreç listesinde görünmez).
3. Backend `127.0.0.1:0`'a bağlanır (Windows'ta `SO_EXCLUSIVEADDRUSE`), seçilen portu stdout'a tek JSON satırı olarak yazar.
4. Frontend `invoke("backend_status")` ile `{port, token}` alır; token yalnızca bellekte tutulur.
5. Her istek: `Authorization: Bearer` (sabit zamanlı karşılaştırma) + `Host` izin listesi (DNS rebinding) +
   `Origin` izin listesi (`http://tauri.localhost`, `tauri://localhost`). CORS preflight yalnızca bu origin'lere yanıt verir.
6. Kabuk kapanır veya çökerse stdin kapanır → backend kendini kapatır (öksüz süreç kalmaz). 45 sn içinde hazır olmazsa kabuk süreci sonlandırır.
7. Frontend'in shell/fs/http eklentilerine erişimi yoktur; tek izinli komut `backend_status`'tur (`build.rs` app manifest).

## 4. Veri katmanı

- SQLite, WAL, `foreign_keys=ON`, `busy_timeout=5000`, `trusted_schema=OFF`.
- Birincil anahtarlar UUID (string) → SaaS'ta birleştirme ve dış ID olarak güvenli.
- Para: `*_micros` BIGINT + para birimi. Google Ads customer ID: 10 haneli metin.
- Migration: Alembic, programatik çalıştırma (`db/migrate.py`), PyInstaller paketine dahil.
  Şema geride ise önce otomatik yedek (`-pre_migration`), sonra upgrade.
- Yedek: SQLite online backup API → bütünlük kontrolü. Geri yükleme "staged": sonraki açılışta, motor açılmadan önce uygulanır,
  mevcut veri önce `-pre_restore` olarak yedeklenir.
- PostgreSQL geçişi: yalnızca `db/engine.py` (URL + pragma) değişir; repository ve migration'lar ortak (bkz. ADR-005).

## 5. Google entegrasyon mimarisi (Phase 2 tasarımı)

- **OAuth**: Masaüstü istemci türü, sistem tarayıcısı, loopback yönlendirme `http://127.0.0.1:<port>`, PKCE (S256), `state` doğrulaması.
  Gömülü OAuth sırrı gizli sayılmaz (Google'a göre masaüstü uygulamalar public client'tır); bu yüzden her kurulum kendi
  Google Cloud projesinin istemcisini kullanır (BYO client, ADR-004). Ayrıntı: `GOOGLE_ADS_API_SETUP.md`.
- Her Google hesabı = bir `google_connections` satırı + kasada ayrı refresh token. `sub` (OpenID) ile mükerrer engellenir.
- **Keşif**: `CustomerService.ListAccessibleCustomers` → doğrudan erişilen hesaplar; her yönetici (MCC) hesap için
  `customer_client` sorgusu ile alt ağaç. Aynı customer ID birden fazla yoldan erişilirse `google_ads_accounts` tekil kalır,
  yollar `account_access` içinde tutulur (login-customer-id dahil).
- **Raporlama**: `GoogleAdsService.Search` + GAQL, salt okuma. Incremental sync: kapsam başarılı `sync_jobs` tarih aralıklarından türetilir (ayrı checkpoint tablosu yok),
  dönüşüm gecikmesi için son N günün yeniden çekilmesi, bounded concurrency, üstel geri çekilme, `RESOURCE_EXHAUSTED` uyumlu bekleme.
- **Mutasyon (Phase 5)**: yalnızca onaylı `approval_requests` üzerinden, `validate_only=true` ön doğrulama, uygulama anında kaynağın
  güncel durumunu yeniden okuma (optimistic concurrency), idempotency anahtarı, `change_snapshots` (önceki değer) ve geri alma planı.

## 6. Denetim motoru (Phase 3 tasarımı)

Kural = bağımsız Python modülü, `Rule` protokolü: `id`, `version`, `category`, `required_data`, `min_sample`, `evaluation_period`,
`severity`, `evaluate(ctx) -> list[Finding]`. Finding: kanıt (sorgu + değerler), güven, tahmini etki (aralık, "tahmini" etiketiyle),
önerilen aksiyon, risk, auto-fix ve rollback yeteneği. Deterministik kurallar önce çalışır; AI yalnızca bulguları yorumlar. Bkz. `AUDIT_RULES.md`.

## 7. AI gateway (Phase 4 — uygulandı, ADR-020)

Sağlayıcıdan bağımsız arayüz (Anthropic, OpenAI, Gemini, Ollama). Yapılandırılmış çıktı + JSON Schema doğrulaması, başarısızsa reddedilir.
Gönderilen veri minimize edilir (müşteri adı/telefon gönderilmez, takma kimlik). Arama terimleri ve web içeriği güvenilmeyen veri olarak
ayrı bir blokta işaretlenir; modelin çıktısı araç çağıramaz, mutasyon yetkisi yoktur. Maliyet bütçesi ve token sayacı.

Uygulama: `ai/provider.py` (arayüz + Anthropic), `ai/payload.py` (küçültme, maskeleme, istem), `ai/analysis.py` (çıktı şeması,
temizleme), `ai/pricing.py` (USD mikro birim maliyet, önbellek çarpanları), `services/ai.py` (analiz + sohbet; kapılar: açık mı → anahtar → denetim var mı → aylık
sınır → tek analiz), `api/routes/ai.py`. Test ortamında sağlayıcı `create_app(ai_provider_factory=...)` ile sahtesiyle değiştirilir.

## 7a. Onaylı değişiklik (Phase 5 — uygulandı, ADR-022)

`integrations/google_ads/mutations.py` (`AdsMutator`): yazma erişimi okuma ağ geçidinden ayrı; yalnızca anahtar kelime durumu ve
kampanya negatif anahtar kelimesi. `services/changes.py` (`ChangeService`): taslak → `validate_only` ön doğrulama (canlı ön koşul
okuması, `before`) → Asistan modunda tek tek onay → koşullu durum talebi + canlı durum yeniden kontrolü → gerçek istek → olay kaydı,
denetim günlüğü ve yerel kopyanın güncellenmesi. Geri alma ters işlemin yeni taslağıdır. `api/routes/changes.py` ince; AI katmanı
bu modüllere erişemez (test). Testlerde yazıcı `GoogleRuntime(mutator_factory=...)` ile sahtesiyle değiştirilir.

## 8. UI sistemi

- Tipografi: Segoe UI Variable (Windows yerel), sayılar `tabular-nums`, kod/ID'ler Cascadia Mono.
- Ölçek: 11/12/13/14 px; temel 13 px. Satır yüksekliği kompakt 32 px / rahat 40 px.
- Renk: OKLCH nötr yüzeyler, tek vurgu rengi (mavi 258°), anlamsal durum renkleri (danger/warning/success) — light ve dark eş değer kontrast.
- Bileşenler: Radix primitives + kendi stil katmanı (shadcn yaklaşımı), cmdk komut paleti, TanStack Table + Virtual.
- Navigasyon: sol kenar çubuğu (gruplu, daraltılabilir), `Ctrl+K` palet, `G` + harf geçişleri, bağlam menüleri, `?` kısayol listesi.
- Durumlar: skeleton, empty, error her veri bileşeninde zorunlu. Planlanan modüller faz numarasıyla açıkça işaretli.

## 9. Ölçeklenebilirlik

Hedef: ilk sürümde 10–30, mimaride yüzlerce Ads hesabı. Sync işleri hesap bazlı kuyruğa alınır, eşzamanlılık sınırlı (varsayılan 4),
API operasyon bütçesi developer token erişim seviyesine göre (Explorer: 2.880 op/gün üretim) planlanır. Büyük tablolar sunucu tarafı sayfalama +
istemci sanallaştırma. SaaS dönüşümünde backend süreci sunucuya taşınır, `LocalAuthMiddleware` yerine kullanıcı kimlik doğrulaması gelir,
tüm tablolar `tenant_id` alır (bkz. `DATABASE_SCHEMA.md §SaaS`).
