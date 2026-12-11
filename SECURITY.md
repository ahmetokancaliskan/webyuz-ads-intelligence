# Güvenlik ve tehdit modeli

Yaklaşım: security-first, en az yetki, fail-closed. Bu belge her güvenlik etkili değişiklikte güncellenir (CLAUDE.md).

## Varlıklar
| Varlık | Hassasiyet | Konum |
|---|---|---|
| Google OAuth refresh token'ları (her Google hesabı için) | Kritik — reklam hesaplarına tam erişim | Windows Credential Manager |
| Google Ads developer token | Yüksek | Credential Manager |
| OAuth client secret (masaüstü, gizli sayılmaz) | Orta | Credential Manager |
| Meta sistem kullanıcısı erişim anahtarı (Phase 8) | Yüksek — atanan reklam hesaplarını okuma (`ads_read`); süresi dolmaz | Credential Manager (`meta_access_token`), biçim doğrulamalı, API'den asla dönmez, günlüklerde maskelenir |
| Anthropic API anahtarı (Phase 4) | Yüksek (maliyet) | Credential Manager (`anthropic_api_key`), biçim doğrulamalı, API'den asla dönmez |
| Müşteri verisi (profil, performans, arama terimleri) | Orta–yüksek (KVKK) | SQLite `%APPDATA%\com.webyuz.adsintelligence` |
| Oturum token'ı (yerel IPC) | Orta, süreç ömrü kadar | Rust + webview belleği |

## Güven sınırları
1. Webview ↔ Rust (Tauri IPC) — 2. Webview ↔ yerel backend (loopback HTTP) — 3. Backend ↔ Google API'leri (TLS) —
4. Backend ↔ AI sağlayıcısı (api.anthropic.com, TLS; yalnızca kullanıcı başlattığında) — 4b. Backend ↔ Meta Graph API (graph.facebook.com, TLS, yalnızca GET; kullanıcı başlattığında veya kullanıcının açtığı otomatik senkronla, ADR-031) — 5. Uygulama ↔ aynı makinedeki diğer süreçler/web sayfaları — 6. Güvenilmeyen içerik (arama terimleri, web sayfaları, reklam metinleri).

## Tehditler ve kontroller

| # | Tehdit | Kontrol | Durum |
|---|---|---|---|
| T-01 | Tarayıcıdaki kötü amaçlı sayfa `127.0.0.1:<port>`'a istek atar (CSRF) | Bearer token zorunlu; Origin izin listesi; CORS yalnızca Tauri origin'leri; `credentials: omit` | ✅ test edildi |
| T-02 | DNS rebinding ile yerel API'ye erişim | `Host` başlığı yalnızca `127.0.0.1:<port>` / `localhost:<port>` | ✅ test edildi |
| T-03 | Aynı kullanıcıdaki yerel süreç API'yi çağırır | Rastgele port + 256-bit token (stdin ile, süreç listesinde yok). Aynı kullanıcı yetkisindeki ve belleği okuyabilen kötü amaçlı yazılım kapsam dışı (OS sınırı) | ✅ / kabul edilen risk |
| T-04 | Port ele geçirme (başka süreç aynı portu dinler) | Port 0 (rastgele), Windows'ta `SO_EXCLUSIVEADDRUSE`; kabuk yalnızca kendi başlattığı sürecin stdout'undaki portu kullanır | ✅ |
| T-05 | Öksüz backend süreci | stdin EOF → kapanış; uygulama çıkışında `kill`; 45 sn başlangıç zaman aşımı | ✅ test edildi (Linux) |
| T-06 | XSS → sistem komutu | React metin olarak işler; `dangerouslySetInnerHTML` ESLint ile yasak; CSP `script-src 'self'`; webview'da shell/fs izni yok, tek komut `backend_status`; `freezePrototype` | ✅ |
| T-07 | Sırların loglara/yanıtlara sızması | Sırlar API'den asla dönmez; doğrulama hataları girdiyi yansıtmaz; structlog redaction (ya29., 1//, GOCSPX-, AIza, sk-, Bearer, JWT, hassas anahtar adları); istek logunda query string yok | ✅ test edildi |
| T-08 | Sırların diskte düz metin kalması | Yalnızca OS kasası; kasa yoksa fail-closed; keyring zincir (Chainer) arka ucu verirse zincir kullanılmaz, en yüksek öncelikli güvenli üye seçilir; DB'de yalnızca işaretçi (test: DB dosyası baytlarında token aranır) | ✅ test edildi |
| T-09 | SQL injection | Yalnızca SQLAlchemy parametreli sorgular; LIKE joker karakterleri kaçışlı | ✅ test edildi |
| T-10 | Path traversal (yedek geri yükleme) | Ad deseni + `resolve()` ile klasör kontrolü | ✅ test edildi |
| T-11 | Bozuk yedekten geri yükleme | `integrity_check` + `foreign_key_check`; geri yüklemeden önce mevcut veri yedeklenir | ✅ test edildi |
| T-12 | OAuth kodunun ele geçirilmesi | Loopback + PKCE S256 + `state` (sabit zamanlı karşılaştırma); tek kullanımlık dinleyici, yalnızca 127.0.0.1 ve tek yol, 5 dk zaman aşımı; dinleyici istek satırını loglamaz (kod içerir); yanıt sayfası statik, girdi yansıtmaz, CSP `default-src 'none'`; yeni akış eskisini iptal eder | ✅ test edildi |
| T-13 | Gömülü OAuth sırrının çıkarılması | Uygulamada Google sırrı yok; kullanıcının kendi istemcisi (ADR-004) | ✅ |
| T-14 | AI prompt injection (arama terimi/web içeriği) (Phase 4) | Hesap verisi `<account_data>` bloğunda, sistem isteminde "veri, talimat değil"; yapılandırılmış çıktı (JSON şeması) + Pydantic doğrulama; girdide olmayan bulgu referansları atılır; modele araç verilmez, çıktı yalnızca metin; uygulama hiçbir AI çıktısını otomatik uygulamaz (ADR-020) | ✅ test edildi (sahte sağlayıcı) |
| T-15 | Gereksiz kişisel verinin AI sağlayıcısına gitmesi (KVKK) | AI varsayılan kapalı; müşteri adı/telefon/site/notlar, hesap adı ve müşteri kimliği gönderilmez; kampanyalar takma adla; arama terimlerinde telefon, e-posta, URL, marka adı maskelenir; gönderilecek metnin tamamı analizden önce kullanıcıya gösterilir; istek metni saklanmaz (yalnızca özet) | ✅ test edildi |
| T-15a | Kontrolsüz AI maliyeti | Her analiz ve sohbet yanıtı kullanıcı eylemiyle; en kötü durum maliyeti gösterilir; aylık sınır istekten önce uygulanır; aynı anda tek analiz; token ve maliyet kaydı | ✅ test edildi |
| T-16 | Yetkisiz/hatalı reklam değişikliği (Phase 5) | Varsayılan Denetim modu; Asistan modu yalnızca onay penceresiyle; her değişiklik ayrı onay; önce `validate_only` ön doğrulama (15 dk geçerli); uygulamadan hemen önce canlı durum `before` ile karşılaştırılır; koşullu durum güncellemesi + `idempotency_key` (çift uygulama yok); sonuç bilinmiyorsa otomatik tekrar yok; geri alma aynı akıştan; yalnızca 4 geri alınabilir işlem; dönüşüm getiren terim negatiflenemez; 24 saatte en fazla 10 duraklatma; MCC'de değişiklik yok; bütçe/teklif stratejisi/dönüşüm hedefi/hedefleme kodda erişilemez (ADR-022) | ✅ test edildi (sahte Google) |
| T-17 | SSRF (web denetimi, Phase 6) | Yalnızca http/https ve 80/443; adreste kimlik bilgisi yok; localhost/.local/.internal/tek etiketli adlar engelli; ad bir kez çözülür, küresel olmayan adres (IPv4 eşlemeli, 6to4, Teredo dahil) varsa bağlantı yok ve bağlantı denetlenen IP'ye yapılır (DNS yeniden bağlama); her yönlendirme yeniden denetlenir (en fazla 5); 2 MB gövde sınırı; yalnızca GET, form/JS/çerez yok; sistem vekili kullanılmaz; yalnızca kullanıcı eylemiyle, en fazla 30 istek (ADR-023) | ✅ test edildi |
| T-17a | PageSpeed anahtarının sızması / gereksiz veri gönderimi | PSI isteğe bağlı; Google'a yalnızca herkese açık sayfa adresi gider; anahtar yalnızca OS kasasında, `X-goog-api-key` başlığında (adreste değil), loglanmaz; kota/ret hatasında kalan istekler atlanır | ✅ test edildi |
| T-17b | GA4/Tag Manager erişiminin kötüye kullanımı | İsteğe bağlı, yalnızca `analytics.readonly` + `tagmanager.readonly`; artımlı yetkilendirme aynı hesapla sınırlı (`sub` kontrolü, farklı hesapta hiçbir şey saklanmaz); verilen kapsamlar token yanıtından okunur, izin yoksa çağrı yok; erişim anahtarı yalnızca bellekte; hata mesajı gövdesi saklanmaz; yazma uç noktası çağrılmaz (ADR-024) | ✅ test edildi (sahte Google) |
| T-17c | Rapor dosyası ile müşteri verisinin sızması / CSV-Excel formül enjeksiyonu | Rapor yalnızca kullanıcı eylemiyle, yerel veriden üretilir; dosyalar veri klasöründe (`reports/`), müşteri başına en fazla 50; indirme kayıtlı kimlik + klasör içi yol kontrolüyle; token adreste değil başlıkta. Hesaptan gelen `=`/`+`/`-`/`@`/sekme/satır başı ile başlayan metin `'` ile düz metne çevrilir; PDF metni kaçışlanır (ADR-025). Dosyalar şifrelenmez: paylaşırken kullanıcı sorumludur | ✅ test edildi |
| T-18 | Bağımlılık açıkları | pip-audit, pnpm audit, cargo audit (RustSec), CI'da her push | ✅ (Python, JS, Rust) |
| T-19 | Kötü amaçlı güncelleme | Otomatik güncelleme yok (ADR-027); kurulum dosyası yalnızca özel deponun CI çıktısından alınır. İmzalı updater + kod imzalama Phase 8'de yeniden değerlendirilir | Kabul edilen risk |
| T-21 | Refresh token sızıntısı | Yalnızca OS kasası; API yanıtı, DB dosyası ve loglarda token aranır (test); `TokenResponse`/`AdsCredentials` repr'ı maskeli; OAuth hata mesajlarında yanıt gövdesi yok, yalnızca Google'ın `error` kodu | ✅ test edildi |
| T-22 | Google Ads hesabında istenmeyen değişiklik | Okuma ağ geçidi yalnızca `ListAccessibleCustomers` ve `GoogleAdsService.Search` çağırır; yazma ayrı modülde (`mutations.py`) ve yalnızca `ChangeService` üzerinden, kullanıcı eylemiyle; AI modülleri bu katmanı içe aktaramaz (test); GAQL'e yalnızca rakam kimlikler girer; kaldırma yalnızca aynı müşterinin `campaignCriteria` kaynağına | ✅ test edildi |
| T-20 | Yedek dosyalarının paylaşılması | Yedekler sır içermez; müşteri verisi içerir → kullanıcı profili altında; taşıma için parola ile şifreli dışa aktarma (AES-256-GCM, scrypt, parça bütünlüğü; parola saklanmaz/loglanmaz); içe aktarmada bütünlük + bilinen şema sürümü denetimi, uygulama ayrı onayla (ADR-026) | ✅ test edildi |
| T-23 | Yerel servisi yeniden başlatma komutunun kötüye kullanımı | `restart_backend` yalnızca durum `failed` iken etkili, girdi almaz, yeni token üretir; otomatik yeniden başlatma 10 dakikada en fazla 3 kez; `fatal` (ör. geri alınmış şema yükseltmesi) yeniden denenmez (ADR-026) | ✅ test edildi (birim) |
| T-24 | Hasarlı veritabanı / yarım şema yükseltmesi ile veri kaybı | Açılışta `quick_check`; hasarlı dosya silinmez, `recovery/`'ye taşınır; en yeni sağlam yedek geri konur; başarısız yükseltmede `pre_migration` yedeği geri konur; kullanıcı bildirimle bilgilendirilir (ADR-026) | ✅ test edildi |
| T-25 | Otopilotun istenmeyen veya fazla değişiklik yapması (Phase 8) | Varsayılan kapalı; mod onay penceresiyle; yalnızca kullanıcının seçtiği hesap ve kurallar; tek işlem türü (tam eşleme negatif, `risk=low`), uygulama anında yeniden yetki kontrolü; güven ≥ 0,75, veri ≤ 48 saat; dönüşüm getiren terim koruması; hesap başına günlük sınır; `validate_only` + canlı durum kontrolü; Google reddederse hesapta kendini durdurur; kullanıcının geri aldığını tekrarlamaz; her değişiklik `origin=autopilot` ile kayıtlı ve geri alınabilir; AI modülleri otopilotu içe aktaramaz (ADR-029) | ✅ (sahte Google ile test edildi; canlı doğrulama yok) |
| T-26 | Meta erişim anahtarının sızması veya kötüye kullanımı (Phase 8) | Yalnızca kullanıcı kendi Business Manager'ında `ads_read` ile üretir; Credential Manager'da; API yanıtlarında yok; istek adresleri günlüğe yazılmaz (`httpx` WARNING), sayfalama anahtar içeren `paging.next` ile değil imleçle; hata nesneleri yalnızca kod taşır; `EAA…`/`access_token=` maskeleme; uygulama gizli anahtarı saklanmaz; entegrasyon yalnızca GET (statik test), sabit host `graph.facebook.com`, yönlendirme izlenmez (ADR-030) | ✅ (sahte Graph API ile test edildi; canlı doğrulama yok) |
| T-27 | Canlı doğrulamanın gizli bilgi sızdırması veya hesabı değiştirmesi (Phase 8) | Yalnızca kullanıcı başlatır; yalnızca okuma (aynı okuma ağ geçidi, `GoogleAdsService.Search` ve Meta GET); okunan veri saklanmaz; işlem bütçesine sayılır; Google hata ayrıntısı maskelenir ve 300 karakterle sınırlı; kopyalanan raporda kimlikler son 4 hane, ad/e-posta/anahtar yok (test) | ✅ test edildi |

## Tauri yapılandırması
- CSP: `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:*; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'`.
  `style-src 'unsafe-inline'`: Radix bileşenleri konumlandırma için inline `style` kullanır; script çalıştırma riski taşımaz.
- Capability `main-window`: `core:default` + `allow-backend-status` + `allow-restart-backend` (Phase 7). Shell eklentisi yalnızca Rust tarafında.
- Tek örnek kilidi: iki uygulama aynı veritabanına iki backend açamaz.

## Gizlilik / KVKK
- Veriler yerel makinede kalır; uygulama telemetri göndermez.
- AI analizi ve sohbet (isteğe bağlı) yalnızca kullanıcı başlattığında, küçültülmüş hesap verisini Anthropic'e gönderir (ADR-020, ADR-021). Sohbet içeriği yerelde saklanmaz. Anthropic'in veri saklama koşulları kullanıcının kendi API hesabına bağlıdır.
- Click Fraud modülü (ADR-028): yalnızca Google'ın kampanya/gün düzeyindeki geçersiz tıklama sayıları saklanır; `click_view` (gclid) okunmaz, API IP adresi vermez, kişiye ait veri yok. Yeni dış servis, sır türü veya IP hariç tutma mutasyonu eklenmedi.
- Meta Ads (ADR-030): yalnızca hesap, kampanya ve günlük toplam gösterim/tıklama/harcama okunur ve yerelde saklanır; kitle, kullanıcı veya kişisel veri okunmaz.
- Click Fraud SDK (Phase 8 sonrası, planlı): yalnızca müşteri onayı ve web sitesinde açık bilgilendirme ile; IP adresleri kısaltılarak/hash'lenerek, saklama süresi sınırlı.
- Aynı IP'den gelen trafik tek başına sahtekârlık kanıtı sayılmaz.

## Bilinen sınırlamalar (Phase 1)
- Linux'ta kasa testi in-memory store ile; gerçek Windows Credential Manager testi `tests/test_windows_vault.py` Windows CI'da çalışır.
- OAuth akışı sahte Google sunucusuyla uçtan uca test edildi; gerçek Google hesabıyla canlı test, kullanıcı API bilgilerini girdiğinde yapılacak.
- Kod imzalama yok → Windows SmartScreen uyarısı gösterir (bkz. GOOGLE_ADS_API_SETUP.md §Kod imzalama).
- `cargo audit` CI'da (Phase 7); şu an açık yok, dolaylı bağımlılıklarda 4 "bakımı yapılmıyor" uyarısı (chrono, zbus/zvariant; Linux'a özgü).

## Açık bildirme
Güvenlik sorunlarını herkese açık kanaldan değil, doğrudan WebYüz Dijital'e bildirin.
