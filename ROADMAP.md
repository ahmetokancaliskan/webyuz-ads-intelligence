# Yol haritası

Her faz; tamamlanan işler, test sonuçları, riskler ve eksiklerle `PROJECT_STATUS.md`'de raporlanır.
Kritik hata varken sonraki faza geçilmez.

| Faz | Kapsam | Bağımlılık | Dış engel |
|---|---|---|---|
| **0 — Keşif & Mimari** ✅ | Ortam analizi, API yetenek denetimi, OAuth mimarisi, tehdit modeli, ERD, tasarım sistemi, yol haritası | — | — |
| **1 — Masaüstü temeli** ✅ | Tauri kabuğu, sidecar yaşam döngüsü, güvenli IPC, React arayüz, SQLite+Alembic, ayarlar, kasa, müşteri profilleri, yedek/geri yükleme | 0 | Windows build doğrulaması kullanıcının makinesinde/CI'da |
| 2 — Google Ads entegrasyonu | OAuth (loopback+PKCE), çoklu Google hesabı, hesap keşfi + MCC ağacı, salt okuma GAQL, incremental sync, hesap panelleri, bildirim altyapısı | 1 | Developer token (en az Explorer), OAuth istemcisi, test hesabı |
| 3 — Denetim motoru | Kural motoru, ilk ~30 yüksek değerli kural, arama terimi/anahtar kelime/kampanya/bütçe analizi, sağlık puanı, öneri merkezi | 2 | Gerçek veriyle kalibrasyon |
| **4 — AI zekâsı** ✅ (canlı değerlendirme bekliyor) | AI gateway, yapılandırılmış çıktı, sektör profilleri, öneri yorumlama, sohbet asistanı, maliyet kontrolü | 3 | AI sağlayıcı anahtarı (isteğe bağlı) |
| **5 — Kontrollü optimizasyon** ✅ (canlı doğrulama bekliyor) | Onay sistemi, mutasyon (4 geri alınabilir işlem), `validate_only`, işlem geçmişi, geri alma, risk kontrolleri, Asistan modu (ADR-022) | 3 | Kullanıcı onayı, test hesabında doğrulama |
| **6 — Genişletilmiş entegrasyonlar** ✅ (GBP hariç; canlı doğrulama bekliyor) | Web denetimi (ADR-023), PageSpeed, GA4 + GTM (ADR-024), raporlama PDF/Excel/CSV, TR/EN (ADR-025); Business Profile bloke | 2 | GBP API erişim başvurusu; PSI anahtarı isteğe bağlı |
| **7 — Üretim sertleştirme** ✅ | Kurtarma senaryoları ve servis yeniden başlatma, şifreli yedek, cargo audit, yük testi, kullanıcı kılavuzu (ADR-026); dağıtım imzasız + elle güncelleme (ADR-027) | 1–6 | Kod imzalama sertifikası (ücretli) |
| 8 — Gelecek | ✅ Click Fraud modülü (Google geçersiz tıklama verisi, ADR-028) · ✅ Otopilot (ADR-029) · ✅ Meta Ads salt okuma (ADR-030) · ○ site takip SDK'sı + WebYüz Protect AI, SaaS, lisanslama, multi-tenant | 7 | — |

## Phase 2 görev kırılımı (sıralı)
1. ✅ `integrations/google_auth`: loopback sunucu (tek kullanımlık, 127.0.0.1, rastgele port, 5 dk zaman aşımı), PKCE, `state`, token değişimi,
   `openid email` + `adwords` kapsamı, `sub` ile tekillik, refresh token → kasa.
2. ✅ Bağlantı sağlığı: token yenileme, `invalid_grant` → `needs_reauth`, iptal tespiti (bildirim merkezi ile entegrasyon sonraki adım).
3. ✅ `integrations/google_ads/client.py`: google-ads 35.x, API v26 sabitlenmiş, login-customer-id yönetimi, hata sınıflandırması.
4. ✅ Keşif: `ListAccessibleCustomers` + `customer_client` (MCC alt ağacı), `account_access` yolları, mükerrer engelleme.
5. ✅ Sync motoru: `sync_jobs` (kapsam bu kayıtlardan türetilir), hesap bazlı kuyruk, bounded concurrency, backoff, operasyon bütçesi.
6. ✅ Raporlama tabloları + GAQL sorguları: kampanya, reklam grubu, anahtar kelime, arama terimi, reklam + günlük metrikler; dönüşüm işlemi ayarları.
7. ✅ Dashboard (para birimi ayrımı, tarih aralıkları, önceki dönem karşılaştırması), zamanlanmış senkronizasyon, bildirim merkezi.
8. ◐ Test: sync idempotency ✅; GAQL sorgularının şema doğrulaması (google-ads `validate_only` olmayan okuma için test hesabı), sync idempotency testleri.

## Önerilen model / effort
- Phase 2 (OAuth + API entegrasyonu, güvenlik kritik): Claude Opus, high effort.
- Phase 3 (kural motoru, çok sayıda bağımsız kural): Opus high; kural yazımı paralel alt görevlerle Sonnet medium.
- Phase 5 (mutasyon + geri alma): Opus, xhigh effort, ek güvenlik incelemesi.
