# Mimari kararlar (ADR)

Biçim: Bağlam → Karar → Sonuçlar. Durum: Kabul / Önerildi / Değiştirildi.

## ADR-001 — Tauri 2 + React + Python sidecar (Kabul, 2026-12-10)
**Bağlam:** Windows masaüstü, son kullanıcı Python/Node kurmamalı; Google Ads'in olgun istemcisi Python'da (`google-ads` 35.2, API v26 desteği doğrulandı).
**Karar:** Tauri 2 (stabil 2.x; 3.0 alpha bilinçli olarak kullanılmıyor) + React 19 + TS; backend PyInstaller ile tek dosyalık sidecar.
**Alternatifler:** Electron (≈150 MB+ bellek, daha geniş saldırı yüzeyi); tamamen Rust (Google Ads için resmi Rust istemcisi yok).
**Sonuçlar:** İki dilli kod tabanı; PyInstaller hedef işletim sisteminde çalışmalı (çapraz derleme yok) → Windows build Windows'ta/CI'da.
Onefile sidecar ilk açılışta kendini açar; Linux'ta ölçülen hazır olma süresi 1,64 sn (Windows ölçümü bekleniyor).

## ADR-002 — Yerel IPC: loopback HTTP + oturum token'ı (Kabul)
**Karar:** Backend yalnızca `127.0.0.1`, rastgele port; token stdin ile; Bearer + Host + Origin kontrolü; CORS yalnızca Tauri origin'leri.
**Alternatif:** Named pipe / stdio JSON-RPC — daha az saldırı yüzeyi ama TanStack Query/HTTP araç zinciri ve SaaS'a geçiş kolaylığı kaybolur.
**Sonuçlar:** Aynı kullanıcı oturumundaki kötü amaçlı bir süreç belleği okuyabiliyorsa token'ı da alabilir; bu tehdit modelin dışında (SECURITY.md T-03).

## ADR-003 — Sidecar'ı frontend değil Rust başlatır (Kabul)
**Karar:** `tauri-plugin-shell` yalnızca Rust'ta; webview capability'sinde shell izni yok. Frontend'e açık tek komut `backend_status`.
**Sonuçlar:** XSS olsa bile süreç başlatılamaz; IPC yüzeyi minimum.

## ADR-004 — BYO Google Cloud projesi (kullanıcının kendi OAuth istemcisi) (Kabul — kullanıcı onayı bekliyor)
**Bağlam:** Google masaüstü uygulamaları public client sayar; gömülü client secret gizli kalamaz. Developer token kişiye/MCC'ye bağlıdır.
**Karar:** Uygulamaya hiçbir Google sırrı gömülmez. Kullanıcı kendi Cloud projesinin "Desktop app" OAuth istemcisini ve developer token'ını
kurulum sihirbazından girer; değerler Credential Manager'da saklanır. Akış: sistem tarayıcısı + loopback + PKCE.
**Sonuçlar:** İlk kurulumda birkaç adım fazla (rehber: GOOGLE_ADS_API_SETUP.md). SaaS sürümünde merkezi, doğrulanmış OAuth uygulaması ve
sunucu tarafı token saklama gerekecek.

## ADR-005 — SQLite (WAL) + taşınabilir repository katmanı (Kabul)
**Karar:** Phase 1–7 SQLite; tüm sorgular SQLAlchemy Core/ORM ile, SQLite'a özgü kod yalnızca `db/engine.py` ve `db/maintenance.py`.
UUID PK, micros BIGINT, JSON sütunlar SQLAlchemy `JSON` tipi (PostgreSQL'de JSONB'ye eşlenecek).
**Sonuçlar:** Arama Türkçe katlanmış `search_key` sütunuyla yapılır (SQLite `lower()` Türkçe İ/ı'yı bilmez); PostgreSQL'de aynı sütun korunur.

## ADR-006 — Sırlar yalnızca OS kasasında, fail-closed (Kabul)
**Karar:** `keyring` → Windows Credential Manager (WinVaultKeyring). Güvenli backend yoksa (ör. `keyring.backends.fail`, `keyrings.alt`)
kaydetme reddedilir; düz metin yedek yoktur. Tek sır en fazla 2048 bayt (Credential Manager blob sınırı 2560).
**Sonuçlar:** Linux CI'da kasa yok → kasa gerektiren testler in-memory store ile çalışır; üretim kodu bu store'u yalnızca TEST ortamında kabul eder.

## ADR-007 — Pydantic v2 + Zod 4 çift doğrulama (Kabul)
**Karar:** Backend tüm girdileri Pydantic ile (extra=forbid), frontend tüm yanıtları Zod ile doğrular. Doğrulama hataları girdiyi geri yansıtmaz.

## ADR-008 — TypeScript 6.0 (Kabul)
**Bağlam:** npm `latest` TypeScript 7.0.2; `typescript-eslint` 8.75 en fazla `<6.1` destekliyor.
**Karar:** TS ~6.0.3. typescript-eslint TS 7 desteği gelince yükseltilecek.

## ADR-009 — Polars (Phase 3) (Önerildi)
**Karar:** Analizde Pandas yerine Polars 2.x: daha düşük bellek, tembel değerlendirme, PyInstaller paketinde NumPy bağımlılığı gerektirmez.
Phase 3 başında paket boyutu ve Windows performansı ölçülerek kesinleşecek.

## ADR-010 — Varsayılan çalışma modu Denetim; Asistan modu sunucu tarafında kilitli (Kabul)
**Karar:** `operating_mode` yalnızca `audit` kabul eder; `assistant`/`autopilot` Phase 5'e kadar API tarafından reddedilir (UI'da da kilitli).

## ADR-012 — OAuth tarayıcısını backend açar (Kabul)
**Bağlam:** Google girişinin sistem tarayıcısında açılması gerekir (gömülü webview Google tarafından engellenir). Tauri'de bunun için webview'a `shell:allow-open` izni vermek gerekirdi.
**Karar:** Yetkilendirme URL'sini Python backend `webbrowser.open` ile açar; webview'ın IPC yüzeyi değişmez (tek komut `backend_status`). Açılamazsa arayüz bağlantıyı kopyalama seçeneği sunar.

## ADR-013 — Yeniden yetkilendirmede eski refresh token iptal edilmez (Kabul)
**Bağlam:** Google'da bir token'ın iptali, o istemci + hesap için verilmiş **tüm** yetkiyi (yeni token dahil) iptal eder.
**Karar:** Aynı Google hesabı yeniden bağlandığında kasadaki token üzerine yazılır, eskisi iptal edilmez. İptal yalnızca bağlantı kaldırılırken veya Google Ads izni verilmediğinde yapılır.

## ADR-014 — Hesap keşfinde kısmi hatada budama yok (Kabul)
**Karar:** Erişilebilir hesaplardan biri bile okunamazsa, bu bağlantının artık görülmeyen erişim yolları silinmez; bağlantı `partial_discovery` ile işaretlenir. Geçici bir hata yüzünden hesap erişimi "kaybolmaz".

## ADR-015 — Senkronizasyon: pencere değiştirme + işlem bütçesi (Kabul)
**Karar:** Bir hesap senkronizasyonu tarih penceresindeki günlük metrikleri tek işlemde silip yeniden yazar (idempotent; Google'ın geriye dönük düzeltmeleri yansır). İlk pencere `sync_backfill_days` (varsayılan 30), sonrakiler son başarılı bitişten 3 gün geriden başlar (geç dönüşümler). Her iş başlamadan 24 saatlik işlem bütçesine (`ads_daily_operation_budget`, varsayılan 2.000; Explorer sınırı 2.880) karşı rezerv yapar; bütçe aşılırsa iş başlamaz. Yeniden deneme yalnızca geçici hatalarda (kota/iç hata), en fazla 3 deneme, üstel bekleme + jitter. Yetki hataları bağlantıyı `needs_reauth` yapar.
**Sonuç:** Rapor ekranı, seçilen aralığın senkronize kapsamını gösterir; kapsanmayan aralıkta "eksik olabilir" uyarısı çıkar, sıfır uydurulmaz.

## ADR-016 — Otomatik senkronizasyon: varsayılan kapalı, bütçe içinde (Kabul)
**Bağlam:** Gerçek reklam hesaplarına arka planda erişim kullanıcı onayı gerektirir; Explorer seviyesinde günlük işlem sınırı düşüktür.
**Karar:** `auto_sync_enabled` varsayılan **kapalı**; kullanıcı Ayarlar'dan açar. Zamanlayıcı yalnızca uygulama çalışırken, 5 dakikada bir bakar; son `auto_sync_interval_hours` (varsayılan 24) içinde işi kuyruğa alınmış (başarılı ya da başarısız) hesapları atlar, yani başarısız hesap her turda yeniden denenmez. Kuyruğa en fazla kalan 24 saatlik bütçenin karşılayabileceği kadar hesap alır (önce hiç senkronize edilmemiş, sonra en eskiler). Yalnızca okuma yapar; mutasyon yoktur.
**Sonuç:** Bütçe aşımından doğan hatalı iş kayıtları oluşmaz; 30 hesap × 9 işlem ≈ 270 işlem/gün (Phase 3 ile 12 işlem ≈ 360).

## ADR-017 — Bildirimler durumdan türetilir (Kabul)
**Karar:** Bildirim satırı üretilmez; uyarılar her istekte güncel durumdan hesaplanır (bağlantı `needs_reauth`/`error`, hesabın en son senkronizasyonu başarısız, 24 saatlik işlem bütçesi ≥ %90). Her uyarının kararlı bir anahtarı vardır (`sync_failed:<hesap>:<iş>`); yalnızca okundu bilgisi `notification_states`'te tutulur. Neden giderilince uyarı kendiliğinden kalkar; yeni bir hata yeni anahtar alır ve tekrar okunmamış görünür. Tekrar/spam önleme ADR-016'daki aralık kuralından gelir.

## ADR-018 — Denetim motoru: deterministik kurallar, kanıt saklama, kalıcı kararlar (Kabul)
**Bağlam:** Denetim bulguları güvenilir, tekrarlanabilir ve açıklanabilir olmalı; AI bu aşamada yok; aynı bulgu her çalıştırmada yeniden karar istememeli.
**Karar:** Kurallar saf Python fonksiyonlarıdır; yalnızca yerel veritabanından yüklenen bağlamı okur, Google API çağırmaz ve işlem bütçesi harcamaz.
Bulgu, metin yerine kanıt (değerler) saklar; arayüz metni i18n ile üretir. Bulgunun kimliği `rule_id|entity_type|entity_id` parmak izidir;
kabul/ret/erteleme kararı bu izle `finding_states`'te tutulur. Puan: kategori ağırlıkları, kural başına logaritmik ceza, kritikte 40 tavanı,
kapsama < %60'ta puan yok. Örneklem eşiğinin altında bulgu üretilmez; güven örneklem büyüklüğünden hesaplanır.
**Sonuç:** Denetim çevrimdışı çalışır ve ücretsizdir; kural mantığı değişince `version` artar. "Kabul" yalnızca not düşer, hesapta değişiklik yapmaz
(mutasyon Phase 5'te onay akışıyla).

## ADR-019 — Denetim için ek veri akışları ve veri sürümü (Kabul)
**Bağlam:** Gösterim payı, ağ/konum ayarları, otomatik etiketleme, cihaz/saat ve kullanıcı konumu kuralları yeni alanlar gerektirir; eski senkronizasyonlar bu alanları içermez.
**Karar:** Kampanya ayarları ve gösterim payı mevcut iki sorguya eklendi (ek işlem yok); saat/cihaz (`FROM campaign`, hesap düzeyine toplanır) ve konum (`user_location_view`, `geographic_view`) için 3 işlem eklendi: hesap başına **12 işlem**. `sync_jobs.data_version` (şu an 2) hangi akışların okunduğunu kaydeder. Yükseltmeden sonraki ilk senkronizasyon tam pencereyi yeniden okur. Denetim, yeni akışları ancak 2. sürüm senkronizasyon tüm 30 günü kapsıyorsa kullanılabilir sayar; aksi halde ilgili kurallar "veri yok" olarak atlanır.
Cihaz/saat (DT) kuralları sağlık puanında Bütçe (BUD) kategorisine sayılır; DT için ayrı ağırlık yoktur.
Müşteri profili bir reklam hesabına bağlanabilir (bir hesap tek müşteriye); hedef CPA, bütçe, bölge ve çalışma saatleri yalnızca bu bağla denetimde kullanılır.
**Sonuç:** 30 hesap ≈ 360 işlem/gün (Explorer sınırı 2.880). Yeni alanlar canlı test hesabıyla doğrulanana kadar API_CAPABILITY_MATRIX'te 🔎 kalır.

## ADR-020 — AI analizi: Anthropic Claude, yapılandırılmış çıktı, aylık sınır (Kabul — sağlayıcı seçimi kullanıcı onayı bekliyor)
**Bağlam:** Phase 4, denetim bulgularının yapay zekâyla yorumlanmasını ister. AI hiçbir değişiklik yapamamalı, kişisel veri gereksiz yere gitmemeli, maliyet kontrolsüz büyümemeli.
**Karar:**
- Sağlayıcıdan bağımsız arayüz (`ai/provider.py`: `AIProvider.analyze`), ilk uygulama Anthropic Claude (resmi `anthropic` Python SDK 1.x), model `claude-opus-5-5`, `effort: medium`, uyarlamalı düşünme (bu modelde her zaman açık).
- Yapılandırılmış çıktı: `beta.messages.parse(output_format=AccountAnalysis)`; API yanıtı JSON şemasına bağlar, SDK Pydantic ile yeniden doğrular. Ardından uygulama, girdide olmayan bulgu referanslarını atar ve metinleri kısaltır.
- Model **araç almaz** (`tools` yok); çıktısı yalnızca metindir; hiçbir API işlemi veya varlık kimliği içermez.
- Sunucu tarafı ret yedeği (`server-side-fallback-2026-07-01`, `fallbacks: "default"`): bir güvenlik sınıflandırıcısı isteği reddederse API aynı isteği yedek modelle çalıştırır. Son yanıt yine `refusal` ise "reddedildi" olarak kaydedilir.
- Veri minimizasyonu (`ai/payload.py`): müşteri adı, telefon, web sitesi, notlar, hesap adı ve müşteri kimliği gönderilmez; kampanyalar K1, K2… takma adıyla gider (uygulama yerelde geri çevirir); arama terimlerinde telefon, e-posta, URL ve müşteri/hesap adı maskelenir. Hesap verisi `<account_data>` bloğunda, sistem isteminde "veri, talimat değil" olarak tanımlanır.
- Maliyet: her analiz kullanıcı tarafından, gönderilecek metin ve en kötü durum maliyeti gösterildikten sonra başlatılır. Bu ayın kayıtlı harcaması + en kötü durum (16.000 çıktı token'ı, yedek modelin fiyatıyla) aylık sınırı (varsayılan 10 USD) aşacaksa istek gönderilmez. Aynı anda tek analiz.
- AI varsayılan kapalı; anahtar yalnızca Windows Credential Manager'da (`anthropic_api_key`). İstek metni saklanmaz, yalnızca SHA-256 özeti, token sayıları, maliyet ve temizlenmiş sonuç (`ai_analyses`).
**Sonuç:** Gerçek bir çağrı ancak kullanıcı AI'ı açıp kendi anahtarını girdiğinde ve "Analiz et"i onayladığında yapılır. Sohbet asistanı ve sektör profilleri bu kararın kapsamında değil (sonraki adım).

## ADR-021 — Sektör profilleri kodda, sohbet asistanı kaydedilmez (Kabul)
**Sektör profilleri:** 19 hazır sektörün tanımı `backend/src/webyuz_backend/sectors.py` içinde, kodla birlikte sürümlenir (ana dönüşüm, yerel hizmet, telefon öncelikli, meşru "ücretsiz/bilgi" ifadeleri, konu dışı ifadeler, negatif kelime fikirleri). Veritabanındaki `sector_profiles.definition` doluysa ve geçerliyse onu geçersiz kılar (ileride özel profiller); bozuk tanım yerleşiği devre dışı bırakmaz. Profiller kural değil veridir: ST-002/ST-003 (v2) meşru teklifleri işaretlemez, CMP-005 (v2) yerel sektörde yüksek şiddettedir, yeni ST-008 sektöre göre konu dışı terimleri bulur. Negatif kelime fikirleri yalnızca gösterilir, asla otomatik eklenmez. Listeler bilerek kısa ve temkinlidir; gerçek hesap verisiyle genişletilecek.
**Sohbet asistanı:** Analizle aynı küçültülmüş hesap verisi, aynı kapılar ve aylık sınır. Hesap bağlamı ilk kullanıcı mesajının ilk bloğunda ve `cache_control: ephemeral` taşır; sonraki sorular bağlamı istem önbelleğinden okur (okuma girdi fiyatının %10'u, yazma %125'i; maliyet hesabı buna göre). Konuşma arayüzde tutulur, veritabanına yazılmaz; `ai_analyses` yalnızca `kind='chat'` kullanım satırı (token, maliyet, özet) tutar. En fazla 20 sıra, mesaj başına 4.000 karakter, yanıt en fazla 4.000 token. Yanıt yapılandırılmıştır (metin + bulgu referansları); girdide olmayan referanslar atılır.

## ADR-022 — Onaylı değişiklik: dört geri alınabilir işlem, ön doğrulama, tek tek onay (Kabul)
**Bağlam:** Phase 5, önerilerin kullanıcı onayıyla Google Ads hesabına uygulanmasını ister. Yanlış bir değişiklik gerçek para kaybettirir; AI asla değişiklik yapamamalı; toplu ve otomatik işlem yasak.
**Karar:**
- **Yalnızca dört işlem**, hepsi geri alınabilir: anahtar kelimeyi duraklat / etkinleştir (`AdGroupCriterionService`, `update` + `update_mask`), kampanyaya negatif anahtar kelime ekle / kaldır (`CampaignCriterionService`, `create` / `remove`). Bütçe, teklif stratejisi, dönüşüm hedefi, hedefleme, reklam metni ve kampanya durumu bu katmandan erişilemez. Yazma kodu ayrı modülde (`integrations/google_ads/mutations.py`); okuma ağ geçidi yazma yöntemi içermez.
- **Yaşam döngüsü** (`change_requests` + ekleme-only `change_events`): taslak → ön doğrulama → onay → uygulama → uygulandı / başarısız / reddedildi / geri alındı / sonuç bilinmiyor.
  - *Taslak:* yalnızca kullanıcı eylemiyle (bulgudan veya elle). Google'a hiçbir istek gitmez. Yerel kontroller: negatif anahtar kelime son 90 günde dönüşüm getiren bir terimi engelleyemez (tam eşleme: aynı terim; ifade eşleme: terimi içeren); hesap başına 24 saatte en fazla 10 duraklatma (açık taslaklar dahil); Google kelime sınırları (80 karakter, 10 kelime, yasak karakterler); aynı işlem için ikinci açık taslak yok; MCC hesaplarında değişiklik yok.
  - *Ön doğrulama:* güncel durum Google'dan okunur (ön koşul: anahtar kelime gerçekten etkin/duraklatılmış mı, kampanya etkin/duraklatılmış mı, negatif zaten var mı) ve **aynı istek `validate_only=true` ile** gönderilir. Hesapta değişiklik olmaz. Okunan durum `before` olarak saklanır. 15 dakika geçerli.
  - *Onay ve uygulama:* yalnızca **Asistan modunda** (Ayarlar'da onay penceresiyle açılır, varsayılan Denetim). Kullanıcının "Onayla ve uygula" tıklaması onaydır (zaman damgası + olay). Durum tek bir koşullu `UPDATE ... WHERE status='validated'` ile `applying` yapılır ve Google'a gitmeden önce diske yazılır (çift uygulama yok; `idempotency_key` benzersiz). Uygulamadan hemen önce durum yeniden okunur; `before` ile aynı değilse uygulanmaz (`precondition:STATE_CHANGED`). Uygulama sürecinde aynı anda tek değişiklik.
  - *Sonuç bilinmiyor:* istek gittikten sonra ağ hatası olursa veya süreç uygulama sırasında kapanırsa (başlangıçta `applying` kalanlar) durum `interrupted` olur; **otomatik tekrar denenmez**, kullanıcı senkronize edip kontrol eder.
  - *Geri alma:* uygulanmış değişiklik için ters işlemin yeni taslağı oluşturulur ve aynı ön doğrulama/onay adımlarından geçer; uygulanınca asıl kayıt `reverted` olur.
- Her okuma ve yazma işlemi `change_events.operations` ile günlük API işlem bütçesine sayılır (senkronizasyonla ortak).
- **AI erişemez:** AI modülleri değişiklik servisini veya yazma katmanını içe aktaramaz (test), AI çıktısı hiçbir taslak üretmez; taslaklar yalnızca kullanıcının tıkladığı API çağrılarıyla oluşur.
- Bulgudan taslak: ST-001/002/003/006/008 → terimin göründüğü (en fazla 5) kampanyaya **tam eşleme** negatif; KW-001/KW-014 → anahtar kelimeyi duraklat. Diğer kurallar için taslak yok.
**Sonuç:** Gerçek bir değişiklik ancak kullanıcı (1) Asistan modunu onaylayarak açtığında, (2) taslağı ön doğruladığında ve (3) o değişikliği ayrıca onayladığında yapılır. Canlı doğrulama için kullanıcının test hesabı gerekir; şimdiye kadar hiçbir gerçek hesapta değişiklik yapılmadı.

## ADR-023 — Web sitesi denetimi: yerel, SSRF korumalı okuma; PageSpeed Insights isteğe bağlı (Kabul)
**Bağlam:** Phase 6, müşterinin web sitesini ve reklamların açılış sayfalarını denetlemeyi ister. Uygulama kullanıcının bilgisayarında çalıştığı için kötü niyetli bir adres (veya yönlendirme, DNS yeniden bağlama) yerel ağdaki cihazlara istek attırabilir (SSRF). Ayrıca denetim, reklamverenin sitesine yük bindirmemeli.
**Karar:**
- Sayfalar **yalnızca kullanıcı "Denetimi başlat" dediğinde**, bu bilgisayardan `GET` ile okunur; form gönderilmez, JavaScript çalıştırılmaz, çerez tutulmaz. Kapsam: ana sayfa, `robots.txt` kurallarına uyan en fazla 10 site içi sayfa, etkin reklamların en fazla 15 benzersiz son URL'si; denetim başına en fazla 30 istek, istekler arası 0,5 sn. Kullanıcı aracısı `WebYuzSiteCheck/1.0`.
- **SSRF koruması** (`webaudit/safe_http.py`): yalnızca http/https ve 80/443 portları; adreste kullanıcı adı/parola yok; `localhost`, `.local`, `.internal`, tek etiketli adlar engelli; IP adresi yalnızca küresel ise kabul. Ad **bir kez çözülür**, dönen adreslerden biri bile küresel değilse (IPv4 eşlemeli, 6to4 ve Teredo içindeki IPv4 dahil) bağlantı kurulmaz; bağlantı denetlenen IP'ye yapılır (DNS yeniden bağlamaya karşı), TLS doğrulaması özgün ada göre yapılır. Yönlendirmeler elle izlenir (en fazla 5), her adım yeniden denetlenir. Yanıt gövdesi 2 MB ile sınırlı. Sistem vekil sunucusu kullanılmaz (`trust_env=False`); kurumsal vekil arkasında denetim çalışmayabilir.
- Etiket bulguları HTML kaynağına dayanır ve "kaynakta görülmedi" diye yazılır; JavaScript ile yüklenen etiketler kaçabilir. GTM yapılandırmasını okumak etiketin çalıştığını kanıtlamaz.
- **PageSpeed Insights v5** isteğe bağlıdır (varsayılan işaretli kutu, denetim başına): ana sayfa mobil + masaüstü ve ilk erişilebilen reklam sayfası mobil, en fazla 3 istek. Google'a yalnızca herkese açık sayfa adresi gider. API anahtarı isteğe bağlıdır; girilirse yalnızca Windows Credential Manager'da saklanır ve `X-goog-api-key` başlığıyla gönderilir (adreste değil, loglara düşmez). Kota veya ret hatasında kalan PSI istekleri atlanır, site denetimi sürer.
- Sonuçlar `site_audits` / `site_pages` tablolarında (migration `0012_site_audits`); kurallar WEB-001…WEB-017 kodda (`webaudit/rules.py`).
**Sonuç:** Denetim yerel ağa ulaşamaz ve siteye ölçülü yük bindirir; PSI verisi Google'ın resmi API'sinden gelir. Sınırlama: JavaScript ile oluşturulan sayfa içeriği ve etiketler görülmez.

## ADR-024 — GA4 ve Tag Manager: mevcut bağlantıya isteğe bağlı salt okuma izni (Kabul — kullanıcı seçimi 2026-12-11)
**Bağlam:** Phase 6, GA4 ve GTM verisini ister. Seçenekler: ilk bağlantıda tüm kapsamları istemek, ayrı bir Google bağlantısı, veya mevcut bağlantıya sonradan izin eklemek. Kullanıcı "İsteğe bağlı ek izin" seçeneğini seçti.
**Karar:**
- Kapsamlar yalnızca `analytics.readonly` ve `tagmanager.readonly`; yazma kapsamı yok. Google Hesapları kartındaki "Analytics ve Tag Manager erişimi ekle" ile, **artımlı yetkilendirme** (`include_granted_scopes=true`, `login_hint`) kullanılarak aynı hesaptan istenir. Ads bağlantısı aynen kalır; yeni refresh token eskisinin yerine kasaya yazılır, eski token iptal edilmez (ADR-013).
- Tarayıcıda farklı Google hesabı seçilirse (`sub` farklı) akış `account_mismatch` ile biter, hiçbir şey saklanmaz ve iptal edilmez (iptal o hesabın tüm iznini kaldırırdı).
- Ayrıntılı izin (granular consent): kullanıcı kapsamlardan birini reddedebilir; verilen kapsamlar token yanıtındaki `scope` alanından okunur, bağlantı kontrolünde ve her erişim anahtarı alınışında güncellenir. İzin yoksa API çağrısı yapılmaz (`scope_missing`).
- Okuma, web sitesi denetiminin parçası olarak yalnızca kullanıcı başlattığında çalışır: GA4 Admin API `keyEvents.list` ve `googleAdsLinks.list`, Data API `runReport` (son 28 gün, kaynak/ortam/kampanya × oturum, etkileşimli oturum, key event), Tag Manager API `accounts.list`, `containers.list`, `versions:live`. Kısa ömürlü erişim anahtarı yalnızca bellekte, hiçbir yerde saklanmaz/loglanmaz. Hatalarda yalnızca HTTP durumu ve Google'ın makine kodu tutulur.
- Tag Manager kotası (0,25 istek/sn/proje): istekler arası 4 sn, en fazla 6 GTM hesabı taranır, bulunan kapsayıcı yolu sonraki denetimlerde yeniden kullanılır.
- Kurallar MSR-001…MSR-007; sonuç `site_audits.measurement` (migration `0013_site_audit_measurement`).
**Sonuç:** GA4/GTM verisi istemeyen kullanıcı için hiçbir şey değişmez; isteyen tek tıkla, yalnızca okuma izniyle ekler. GTM yapılandırmasını okumak etiketin sitede çalıştığını kanıtlamaz; bu yüzden MSR-006 "orta" şiddettedir ve doğrudan sayfaya eklenmiş etiket olasılığını belirtir.

## ADR-025 — Raporlar: yerel PDF/Excel/CSV, yerel veriden, gömülü yazı tipi (Kabul)
**Bağlam:** Phase 6 müşteri raporunu PDF, Excel ve CSV olarak, Türkçe ve İngilizce ister. Rapor müşteri verisi içerir ve elektronik tabloda açılır.
**Karar:**
- Rapor **yalnızca yerel veritabanındaki eşitlenmiş veriden** üretilir; Google'a veya başka bir servise istek gönderilmez. İçerik: özet (önceki dönemle karşılaştırma), kampanyalar, en çok harcayan 25 anahtar kelime ve 25 arama terimi, son denetimin reddedilmemiş/ertelenmemiş en önemli 25 bulgusu, son başarılı web sitesi denetimi. Kural başlıkları arayüz metinlerinden üretilen `reports/rule_titles.json` dosyasından gelir (tek kaynak; bir frontend testi eşitliği denetler).
- Kütüphaneler: `reportlab` 5.x (BSD) PDF için, `openpyxl` 3.1 (MIT) Excel için; CSV standart kütüphane. PDF'te Türkçe karakterler için **DejaVu Sans** paketle gelir (Bitstream Vera lisansı, `reports/fonts/LICENSE-DejaVu.txt`); harici yazı tipi indirilmez.
- Tutarlar hesap para biriminde, para birimi etiketiyle; farklı para birimleri toplanmaz (rapor tek hesaptır, MCC raporlanmaz). Seçilen aralığın bir kısmı için eşitlenmiş veri yoksa rapor "eksik kapsam" olarak işaretlenir.
- TR CSV: `;` ayırıcı, ondalık virgül, UTF-8 BOM (Excel'de doğru açılsın diye); EN CSV: `,` ve nokta. Excel'de sayılar gerçek sayı hücresi ve biçimidir.
- **Formül enjeksiyonu koruması:** hesaptan gelen metin (`=`, `+`, `-`, `@`, sekme, satır başı ile başlayan kampanya adı, arama terimi vb.) CSV ve Excel'de başına `'` eklenerek düz metin yapılır. PDF'te metin kaçışlanır.
- Dosyalar veri klasöründeki `reports/` altına atomik olarak yazılır (geçici dosya + yer değiştirme), `reports` tablosunda boyut ve SHA-256 ile kaydedilir; müşteri başına en yeni 50 rapor tutulur; indirme yalnızca kayıtlı kimlikle ve klasör dışına çıkmayan yolla yapılır. Arayüz dosyayı yetkili `fetch` ile alır (token adreste değil) ve tarayıcı indirmesiyle kaydeder. Her rapor denetim günlüğüne `report.exported` olarak yazılır.
- Migration `0014_reports`.
**Sonuç:** Rapor çevrimdışı ve ücretsiz üretilir; dosyalar müşteri verisi içerdiği için yerel diskte şifrelenmeden durur (yedeklerle aynı risk sınıfı). Sidecar öz denetimi PDF, Excel ve CSV üretimini paketlenmiş halde doğrular.

## ADR-026 — Kurtarma ve sürekliliğin korunması: veritabanı kurtarma, servis yeniden başlatma, şifreli yedek (Kabul)
**Bağlam:** Phase 7 kurtarma senaryolarını ister. Önceden hasarlı veritabanı, yarım kalan şema yükseltmesi veya çöken yerel servis, uygulamayı kullanıcının düzeltemeyeceği bir hata ekranında bırakıyordu. Yedekler şifresizdi ve başka bilgisayara güvenle taşınamıyordu (T-20).
**Karar:**
- **Hasarlı veritabanı** (açılışta `PRAGMA quick_check` başarısız veya dosya veritabanı değil): dosya ve `-wal`/`-shm` eşleri `recovery/` klasörüne taşınır (**silinmez**), bütünlük denetiminden geçen en yeni yedek geri konur. Geçerli yedek yoksa uygulama boş veritabanıyla açılır. Olay denetim günlüğüne `db.recovered` olarak yazılır ve 30 gün bildirim merkezinde gösterilir. Bekleyen geri yükleme sırasında canlı dosya hasarlıysa da aynı şekilde kenara alınır.
- **Başarısız şema yükseltmesi:** yükseltme öncesi alınan `pre_migration` yedeği geri konur, servis `{"event":"fatal","code":"migration_failed"}` yazıp çıkar. Kabuk bunu yeniden denemez (aynı hata tekrar ederdi), arayüz "verileriniz korunuyor" mesajını gösterir.
- **Çöken yerel servis:** Rust kabuğu servisi **yeni oturum anahtarı ve yeni portla** yeniden başlatır; 10 dakikada en fazla 3 kez, 1/2/4 sn bekleme ile. Her başlatmanın bir nesil numarası vardır; eski zamanlayıcılar ve olay döngüleri yeni süreci etkilemez. Sınır aşılırsa durum `failed` olur; arayüzdeki **Yeniden dene** düğmesi yeni IPC komutu `restart_backend`'i çağırır (yalnızca `failed` durumunda etkili, başka girdi almaz). Arayüz ağ hatası veya 401 aldığında önbellekteki port/anahtarı bırakır, yeniden bağlanır ve tüm sorguları yeniler.
- **Şifreli yedek dışa/içe aktarma:** biçim `WYZBAK1`: scrypt (N=2^17, r=8, p=1) ile türetilen AES-256-GCM anahtarı, 1 MiB'lik parçalar, parça sırası ve son parça bilgisi nonce'ta, başlık ek veri olarak doğrulanır (STREAM yapısı: parça silme/yer değiştirme/kesme algılanır). Parola en az 12 karakter; hiçbir yerde saklanmaz, loglanmaz; içe aktarmada HTTP başlığında base64url (UTF-8) olarak taşınır (yalnızca yerel, token korumalı API). İçe aktarılan dosya çözülür, bütünlüğü ve bu uygulamanın bildiği bir şema sürümünden geldiği denetlenir, `-imported` yedeği olarak eklenir; uygulanması normal geri yükleme akışıyla, kullanıcı seçimiyle olur. Kütüphane: `cryptography` (Apache-2.0/BSD).
- **Rust bağımlılık denetimi:** CI'da `cargo audit` (RustSec); açık varsa derleme durur, "bakımı yapılmıyor" uyarıları raporlanır.
**Sonuç:** Kullanıcı veri kaybı yaşamadan ve terminal açmadan olağan arızalardan kurtulur. Sınırlama: hasarlı veritabanı yedeğe döndürüldüğünde son yedekten sonraki yerel değişiklikler (müşteri düzenlemeleri, bulgu kararları) kaybolur; Google Ads verisi yeniden eşitlenerek geri gelir.

## ADR-027 — Dağıtım: imzasız kurulum, elle güncelleme (Kabul — kullanıcı seçimi 2026-12-11)
**Bağlam:** Kod imzalama ücretli sertifika gerektirir; Azure Artifact Signing yalnızca ABD/Kanada kuruluşlarına açık. Tauri updater herkese açık bir uç nokta ister, depo ise özel.
**Karar:** Kurulum dosyası imzasız kalır (Windows SmartScreen uyarısı: Ek bilgi → Yine de çalıştır). Otomatik güncelleme yok; yeni sürüm CI'daki `webyuz-ads-intelligence-windows-unsigned` paketinden elle kurulur. Veriler `%APPDATA%` altında kaldığı için güncelleme verileri etkilemez; şema yükseltmesi öncesi otomatik yedek alınır (ADR-026).
**Sonuç:** Ücret ve dışa açık yayın yok. SaaS/lisanslama aşamasında (Phase 8) imzalama ve imzalı updater yeniden değerlendirilir.

**Ek (2026-12-17):** İlk gerçek kurulumda Windows Akıllı Uygulama Denetimi, itibarı olmayan imzasız yerel modülleri (SQLAlchemy Cython, mypy) engelledi. Önlem: yerel servis saf Python SQLAlchemy ile derlenir, mypy pakete girmez, derleme betiği Windows'ta derlenmiş SQLAlchemy görürse durur. Kalıcı çözüm kod imzalamadır; yeni bir bağımlılık sürümü yeni engellenen modül getirebilir.

## ADR-028 — Click Fraud modülü: Google'ın geçersiz tıklama verisi, kişisel veri yok (Kabul)
**Bağlam:** Phase 8 ana istemi, Google Ads API'den erişilebilen geçersiz tıklama metriklerinin analizini; API'nin IP adresi verdiğinin varsayılmamasını, aynı IP'nin tek başına kanıt sayılmamasını, KVKK ve veri minimizasyonunu ister. Kullanıcının seçimi beklenirken önerilen seçenek olarak başlandı.
**Karar:**
- **Veri:** her senkronda ayrı bir sorgu: `SELECT campaign.id, segments.date, metrics.clicks, metrics.invalid_clicks FROM campaign` (1 işlem; hesap başına işlem 12 → 13). Ana kampanya sorgusuna eklenmedi: Google alan birleşimini bir hesapta reddederse yalnızca bu akış kaybolur. Reddedilen sorgu `sync_jobs.invalid_clicks_status = 'unavailable'` ve hata koduyla kaydedilir, senkron başarılı biter; geçici hatalar diğer sorgular gibi 3 kez denenir. Tablo `invalid_click_daily_metrics` (hesap, kampanya, gün), migration `0015_invalid_clicks`, `SYNC_DATA_VERSION = 3` (ilk senkron tüm pencereyi yeniden okur). Kapsam yalnızca akışı başarıyla okuyan senkronlardan hesaplanır.
- **Kişisel veri yok:** `click_view` (gclid) okunmaz; API IP adresi vermez; hiçbir sinyal kişi veya IP hakkında değildir. Saklanan tek şey kampanya/gün sayılarıdır.
- **Oran:** `invalid / (clicks + invalid)` (`invalid_click_rate` tanımı; `clicks` filtrelenmeyen tıklamalar). Oranlar toplanmış sayılardan hesaplanır, ortalamaların ortalaması alınmaz.
- **Sinyaller (sezgisel eşikler, Google değeri değil; her sinyal hesaplandığı sayılarla gösterilir):** CQ-001 hesap oranı ≥ %8 (orta), ≥ %15 (yüksek), en az 100 tıklama; CQ-002 oran önceki döneme göre ≥ 5 puan arttı (iki dönemde de ≥ 100); CQ-003 kampanya oranı ≥ %10 ve hesap oranının ≥ 2 katı (≥ 50 tıklama); CQ-004 CQ-003 kampanyasında arama ortakları veya Görüntülü Reklam Ağı açık (bilgi); CQ-005 gün oranı ≥ max(2 × medyan, medyan + 10 puan), ≥ 30 tıklama ve ≥ 10 geçersiz tıklama, en az 7 değerlendirilebilir gün varsa.
- **Dil:** Google geçersiz tıklamaları faturalandırmaz. Ekran, yüksek oranın "düşük kaliteli trafiğe açıklık" gösterdiğini, faturalanan tıklamaların sahte ya da temiz olduğunu kanıtlamadığını açıkça yazar.
- **IP hariç tutma:** kampanya türüne göre destek düzeyi (kampanya veya hesap / yalnızca hesap / doğrulanmadı) yardım sayfasından gösterilir. Uygulama IP listesi üretmez, IP hariç tutma mutasyonu yoktur.
- **Planlanan, veri toplamayan:** müşteri sitesine izinle yerleştirilecek takip SDK'sı ve WebYüz Protect AI entegrasyonu ayrı bir karar ve KVKK değerlendirmesiyle geliştirilecek (SECURITY.md'deki SDK ilkeleri geçerli).
**Sonuç:** Ek maliyet ve dış onay olmadan gerçek veriyle çalışan bir modül. Sınırlama: `FROM campaign` + `segments.date` ile `metrics.invalid_clicks` uyumluluğu resmi alan sayfasından tam okunamadı (sayfa bu ortamda kesiliyor); ilk canlı senkronda doğrulanacak, reddedilirse ekran bunu söyler. Eşikler gerçek hesap verisiyle yeniden ayarlanmalıdır.

## ADR-029 — Otopilot: yalnızca tam eşleme negatif, kullanıcının çizdiği sınırlar içinde (Kabul — kullanıcı seçti, 2026-12-11)
**Bağlam:** Ana istem §12: "Sadece açıkça izin verilen düşük riskli işlemleri belirlenen limitler içerisinde otomatik uygulayabilir." İzinsiz yapılmaması gerekenler: bütçe artırma, kampanya silme, teklif stratejisi, büyük ölçekli duraklatma, dönüşüm hedefi, hedefleme. Phase 5'in onay akışı (ADR-022) her adımı kullanıcı tıklamasına bağlıyordu.
**Karar:**
- **Tek işlem:** yalnızca `add_campaign_negative`, `EXACT` eşleme, `risk = low`; ChangeService'in mevcut korumaları (son 90 günde dönüşüm getiren terimi engellememe, geçersiz metin, tekrar) aynen geçerlidir. Anahtar kelime duraklatma, bütçe, teklif, hedefleme, dönüşüm hedefi otopilota hiç açılmaz; `apply(actor="autopilot")` uygulama anında bu şartların hepsini yeniden kontrol eder.
- **Kullanıcının yetkisi (varsayılan boş):** çalışma modu `autopilot` (onay penceresiyle) + `autopilot_account_ids` + `autopilot_rules` (ST-001/002/003/006/008 alt kümesi) + `autopilot_daily_limit` (1–20, varsayılan 5; hesap başına 24 saatte onaylanan otopilot değişikliği). Otopilot modu Asistan modunu da kapsar (kullanıcı elle uygulayabilir).
- **Girdi:** en son denetimin güveni ≥ 0,75 olan arama terimi bulguları; verisi 48 saatten eski hesaplar atlanır; hesap son denetimden sonra senkronize edildiyse denetim yerelde otomatik çalıştırılır (Google'a istek yok). Kullanıcının reddettiği/ertelediği bulgu ve için zaten bir değişiklik bulunan bulgu atlanır; **kullanıcının geri aldığı değişiklik bir daha yapılmaz.**
- **Akış:** ChangeService ile taslak → `validate_only` → canlı durum tekrar okunur → uygulanır; olaylarda `approved` ayrıntısı `actor: autopilot`, `change_requests.origin = 'autopilot'` (migration `0016_autopilot`), denetim günlüğünde `change.applied` (`actor`) ve `autopilot.applied`. Bir sonraki tura kalan taslak geç uygulanmaz, `autopilot:` önekli kodla reddedilir ve sonra yeniden denenebilir.
- **Kendini durdurma:** Google bir ön doğrulamayı veya uygulamayı reddederse ya da sonuç belirsizse hesap `autopilot_account_ids`'den çıkarılır, `autopilot.stopped` kaydedilir ve kullanıcı yeniden açana kadar bildirim gösterilir. API bütçesi dolması, başka bir uygulama sürmesi, modun değişmesi durma sebebi değildir (Google'a gerçek istek gitmemiştir); sonraki tura kalır.
- **Çalışma zamanı:** otomatik senkronizasyon zamanlayıcısının her turundan sonra (5 dakika) ve Ayarlar'daki "Şimdi çalıştır" ile. `GET /autopilot` hiçbir şey oluşturmadan "şu an uygulanabilecekleri" gösterir.
- **AI ile ilişki:** AI modülleri `services.autopilot`'u da içe aktaramaz (statik test); otopilot yalnızca deterministik kural bulgularıyla çalışır.
**Sonuç:** Kullanıcının açıkça seçtiği dar bir işlem, sınırlı sayıda ve tam kayıtla otomatikleşir. Risk: yanlış pozitif bir negatif, kullanıcı fark edene kadar trafiği keser; bunu tam eşleme, dönüşüm koruması, güven eşiği, günlük sınır ve tek tıkla geri alma sınırlar. Canlı hesapta doğrulanmadı.

## ADR-030 — Meta Ads: sistem kullanıcısı anahtarıyla salt okuma (Kabul — kullanıcı seçti, 2026-12-11)
**Bağlam:** Faz 8'de Meta Ads entegrasyonu istendi. İki bağlantı yolu vardı: Facebook Login (OAuth; kullanıcı anahtarı en fazla 60 gün, uzun ömürlü anahtar için uygulama gizli anahtarının masaüstünde tutulması gerekir) veya Business Manager sistem kullanıcısı anahtarı (süresi dolmaz, kendi hesaplar için uygulama incelemesi gerekmez). Kullanıcı karar kartında sistem kullanıcısını seçti.
**Karar:**
- **Bağlantı:** kullanıcı kendi Meta işletme uygulamasını ve sistem kullanıcısını oluşturur, yalnızca `ads_read` izniyle anahtar üretir, Ayarlar → Meta Ads'e girer. Anahtar yeni sır türü `meta_access_token` olarak Windows Credential Manager'da tutulur (biçim doğrulamalı, API'den dönmez). Uygulama gizli anahtarı saklanmaz; `appsecret_proof` zorunlu uygulamalar desteklenmez (açık hata).
- **Okuma:** Marketing API v27.0; `/me` (doğrulama), `/me/adaccounts` (keşif), `/act_<id>/campaigns`, `/act_<id>/insights` (`level=account` ve `campaign`, günlük; gösterim, tıklama, harcama). Yalnızca GET; yazma kodu yok (statik test).
- **Senkron:** kullanıcı başlatır (7/30/90 gün, hesabın saat dilimine göre bugün dahil); otomatik zamanlayıcıya bağlanmadı. Pencere yeniden yazılır; "çok büyük" hatasında aralık ikiye bölünür; istek sınırında üstel bekleme. Başarısız senkronun kodu hesapta saklanır.
- **Veri:** `meta_ad_accounts`, `meta_campaigns`, `meta_daily_metrics` (migration `0017_meta_ads`). Tutarlar micros + hesabın ISO-4217 kodu; bütçeler Meta'nın para birimi offset tablosuyla çevrilir. Hesaplar arası toplam yok. Keşifte artık görünmeyen hesap gizlenir, verisi silinmez. Hesap bir müşteriye bağlanabilir.
- **Gizlilik ve günlükler:** anahtar resmi SDK'lar gibi `access_token` parametresiyle gider; istek adresleri günlüğe yazılmaz (`httpx` günlüğü WARNING), sayfalama anahtar içeren `paging.next` yerine imleçle yapılır, hata nesneleri yalnızca kod taşır, `EAA…` ve `access_token=` günlüklerde maskelenir. Kişisel veri (kitle, kullanıcı) okunmaz.
**Sonuç:** Ajans kendi Business Manager'ındaki (ve oraya paylaşılmış) hesapları süresi dolmayan, salt okuma bir anahtarla görür. Kapsam dışı: dönüşümler (`actions`), erişim (`reach`), reklam seti/reklam düzeyi, değişiklik yapma, AI'a Meta verisi. Otomatik senkron, sinyaller ve rapor bölümü ADR-031 ile eklendi. Canlı hesapta doğrulanmadı.

## ADR-031 — Meta Ads derinleştirme: otomatik senkron, sinyaller, rapor bölümü (Kabul — kullanıcı seçti, 2026-12-11)
**Bağlam:** Kullanıcı Faz 8'de site SDK'sı ve SaaS yerine (ikisi de sunucu/ücret kararı istiyor) Meta Ads'in derinleştirilmesini seçti.
**Karar:**
- **Otomatik senkron:** ayrı ayar yok; Google'ın `auto_sync_enabled` ve `auto_sync_interval_hours` ayarları Meta'yı da kapsar. Zamanlayıcının her turundan sonra (`run_each`: önce Meta, sonra otopilot; bir adımın hatası diğerini durdurmaz) Meta anahtarı kayıtlıysa, son denemesi (başarılı veya başarısız) aralıktan eski görünür hesaplar, hiç senkronize edilmemiş olanlar önce, tur başına en fazla 10 hesap, son 30 gün alınır. Anahtar geçersiz, `appsecret_proof` zorunlu veya istek sınırı hatasında tur durur; hesaba özgü hata (izin) yalnızca o hesabı etkiler. Aynı anda iki tur çalışmaz.
- **Sinyaller (yalnızca okunan veriden; eşikler kalibrasyon bekler):** MA-001 hesap durumu etkin değil (2/3/101 yüksek, 7/8/9/100 orta); MA-002 tıklama amaçlı kampanya (OUTCOME_TRAFFIC/SALES/LEADS, LINK_CLICKS, CONVERSIONS, LEAD_GENERATION, PRODUCT_CATALOG_SALES) ≥ 1.000 gösterim ve harcamaya rağmen 0 tıklama; MA-003 tıklama amaçlı, ≥ 5.000 gösterim, TO < hesap TO'sunun yarısı; MA-004 ≥ 50 tıklama, TBM ≥ hesap TBM'sinin 2 katı; MA-005 ACTIVE kampanya, dönemde ≥ 1.000 gösterim, son 3 gün gösterim yok (dönem tam senkronize ve ≥ 7 gün olmalı); MA-006 ≥ 3 harcayan kampanya varken harcamanın ≥ %80'i tek kampanyada (bilgi). Farkındalık/etkileşim/video amaçları tıklama sinyallerinden muaftır. Dönüşüm, erişim, kitle verisi kullanılmaz.
- **Rapor bölümü:** müşteriye bağlı her Meta hesabı için PDF/Excel/CSV raporuna bir tablo (toplam satırı hesap düzeyi satırlarından + en fazla 25 kampanya) ve sinyal varsa ayrı sinyal tablosu eklenir. Tablonun para birimi Meta hesabınınkidir (`Table.currency`); Google rakamlarıyla toplanmaz. Bağlı Meta hesabı yoksa bölüm eklenmez. Sinyal başlıkları kural başlıklarıyla aynı kaynaktan (`rule_titles.json`, arayüz metinlerinden üretilir).
**Sonuç:** Meta verisi kullanıcı açtıysa kendiliğinden güncel kalır, Meta sayfasında ve müşteri raporunda yorumlanır. Risk: sinyal eşikleri gerçek hesaplarla ayarlanmadı; otomatik senkron Meta istek sınırlarına takılırsa sonraki tura kalır.

## ADR-032 — Canlı API doğrulama aracı (Kabul, 2026-12-11)
**Bağlam:** Google Ads (Phase 2–3 GAQL alanları, `metrics.invalid_clicks`) ve Meta okumaları yalnızca sahte ağ geçitleriyle test edildi; gerçek hesapta hangi sorgunun reddedileceği bilinmiyor. Kullanıcı ilk kez kendi bilgilerini girdiğinde sorunun hangi istekte olduğunu tek ekranda görmesi ve destek için güvenli bir özet paylaşabilmesi gerekiyor. Kalan Phase 8 modülleri (site SDK'sı, SaaS) kullanıcının sunucu kararını bekliyor.
**Karar:**
- **Ayarlar → Canlı doğrulama:** kullanıcı bir Google Ads hesabı (yönetici hesaplar listelenmez) veya Meta hesabı seçip başlatır. Otomatik ya da zamanlanmış çalışmaz.
- **Google:** senkronun yaptığı 12 okuma (`GoogleAdsService.Search`, kampanya → geçersiz tıklama) dün için birer kez, yeniden denemesiz çalışır; 13 işlem kullanır ve 24 saatlik işlem bütçesine sayılır (`sync_jobs.kind = 'diagnostic'`, `ads_account_id` boş; migration `0018_diagnostic_jobs`). Okunan satırlar **veritabanına yazılmaz**, yalnızca satır sayısı, hata kodu, süre gösterilir. Yeniden yetki veya yetki hatasında kalan adımlar atlanır.
- **Meta:** `/me`, `/me/adaccounts`; hesap seçildiyse kampanyalar ve dünün hesap/kampanya düzeyi insights. Anahtar hatasında kalan adımlar atlanır.
- **Hata ayrıntısı:** Google hata mesajı `AdsError.detail` olarak taşınır; maskelenir (`redact_text`) ve 300 karakterle sınırlanır. Meta'da yalnızca kod.
- **Kopyalanabilir rapor:** uygulama sürümü, API sürümü, gün, her kontrolün sonucu. Müşteri/hesap kimliği son 4 hane dışında gizlenir; hesap adı, e-posta, anahtar içermez. Pano erişilemezse metin salt okunur alanda gösterilir.
- Denetim günlüğüne `diagnostics.google` / `diagnostics.meta` (sonuç sayıları) yazılır.
**Sonuç:** Canlı doğrulama, kullanıcının bilgileri girildiğinde dakikalar içinde yapılabilir; reddedilen bir alan doğrudan görünür. Risk: Google hata mesajı ender durumlarda hesap verisinden parça içerebilir; maskeleme ve uzunluk sınırı bunu azaltır, rapor yalnızca kullanıcı kopyaladığında paylaşılır.

## ADR-011 — Arayüz yazı tipi: işletim sistemi yazı tipi (Kabul)
**Karar:** Harici font indirme yok (CSP `font-src 'self'`); Windows'ta Segoe UI Variable. Ağ bağımlılığı ve gizlilik riski yok.
