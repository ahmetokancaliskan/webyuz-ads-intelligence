# Değişiklik günlüğü

Biçim: [Keep a Changelog](https://keepachangelog.com/tr/1.1.0/), sürümleme: SemVer.

## [Unreleased] — Phase 8 (Click Fraud modülü, Otopilot, Meta Ads, canlı doğrulama)
### Eklendi
- Canlı doğrulama aracı (ADR-032): Ayarlar → Canlı doğrulama'da seçilen Google Ads hesabında senkronun 12 okuması dün için birer kez (13 işlem, bütçeye sayılır), Meta'da anahtar, hesap listesi, kampanyalar ve insights; her kontrolün satır sayısı, hata kodu, maskelenmiş Google hata mesajı ve süresi; destek için kopyalanabilir, kimlikleri gizlenmiş rapor. Veri saklanmaz, hiçbir şey değiştirilmez. `POST /diagnostics/google`, `POST /diagnostics/meta`, migration `0018_diagnostic_jobs`.
- Meta Ads derinleştirme (ADR-031): otomatik senkron Meta hesaplarını da kapsar (aynı ayar ve aralık, son 30 gün, tur başına en fazla 10 hesap); Meta sinyalleri MA-001…MA-006 (hesap durumu, tıklamasız harcama, düşük TO, yüksek TBM, durmuş teslimat, harcama yoğunlaşması) Meta Ads sayfasında; müşteri raporlarına (PDF/Excel/CSV) bağlı her Meta hesabı için kendi para biriminde tablo ve sinyal tablosu.
- Meta Ads, salt okuma (ADR-030): Ayarlar → Meta Ads'te sistem kullanıcısı erişim anahtarı (`ads_read`, Windows Credential Manager) ve bağlantı doğrulama; Meta Ads sayfasında hesap keşfi, hesabı müşteriye bağlama, son 7/30/90 günü alma, hesabın kendi para biriminde harcama, gösterim, tıklama, TO, TBM, BGBM ve kampanya tablosu (durum, amaç, bütçe). Marketing API v27.0; yalnızca GET. `GET /meta/status`, `POST /meta/verify`, `GET /meta/accounts`, `POST /meta/accounts/discover`, `PATCH /meta/accounts/{id}`, `POST /meta/accounts/{id}/sync`, `GET /meta/accounts/{id}/report`. Migration `0017_meta_ads`.
- Otopilot modu (ADR-029): varsayılan kapalı; onay penceresiyle açılır. Yalnızca seçilen hesaplarda ve kurallarda (ST-001/002/003/006/008), güveni ≥ %75 bulgular için tam eşleme kampanya negatifi; hesap başına günlük sınır (varsayılan 5); ön doğrulama ve canlı kontrol; Google reddederse hesapta kendini durdurur; kullanıcının geri aldığını tekrarlamaz. Ayarlar → Genel'de Otopilot bölümü ("şu an uygulanabilecekler" önizlemesi, "Şimdi çalıştır"), İşlem Geçmişi'nde "Otopilot" etiketi, bildirimler. `GET /autopilot`, `POST /autopilot/run`, migration `0016_autopilot`.
- Click Fraud sayfası (ADR-028): geçersiz tıklama, geçerli tıklama, geçersiz oranı ve önceki dönem; tıklama kalitesi sinyalleri (CQ-001 yüksek hesap oranı, CQ-002 artış, CQ-003 ortalamanın üzerindeki kampanya, CQ-004 ortak ağlar açık, CQ-005 günlük sıçrama); kampanya türüne göre IP hariç tutma destek düzeyi; günlük tablo.
- Senkronizasyonda ayrı `metrics.invalid_clicks` sorgusu (hesap başına 12 → 13 işlem); Google reddederse akış "kullanılamıyor" olarak işaretlenir, senkron başarılı biter. `GET /reports/click-quality`. Migration `0015_invalid_clicks`, `SYNC_DATA_VERSION = 3`.
### Düzeltildi
- Windows Akıllı Uygulama Denetimi (Smart App Control) açık bilgisayarlarda yerel servis açılmıyordu: imzasız SQLAlchemy Cython modülleri (`_collections_cy`, `_row_cy`) engelleniyordu. Kurulum artık saf Python SQLAlchemy ile derlenir; geliştirme aracı mypy pakete girmez.
- Saat dilimine bağlı test: İstanbul gece yarısını geçip Berlin geçmediğinde EUR hesabının "bugün"ü yanlış hesaplanıyordu (yalnız test).
### Güvenlik
- `httpx` istek günlüğü kapatıldı (adreslerde Meta anahtarı bulunabilir); günlük maskeleme Meta anahtarlarını ve `access_token=` parametresini kapsar.
### Değişti
- Click Fraud artık "Planlandı" değil. Site takip SDK'sı ve WebYüz Protect AI entegrasyonu planlı kaldı (veri toplamaz).

## [Phase 7] — Üretim sertleştirme
### Eklendi
- Açılışta veritabanı kurtarma (ADR-026): hasarlı dosya `recovery/`'ye taşınır (silinmez), en yeni sağlam yedek geri konur; başarısız şema yükseltmesinde yükseltme öncesi yedek geri konur. Bildirim merkezinde kurtarma uyarıları.
- Yerel servis çökerse otomatik yeniden başlatma (yeni token ve port, 10 dakikada en fazla 3 kez); başarısız durumda "Yeniden dene"; arayüz bağlantı kopunca kendiliğinden yeniden bağlanır. Yeni IPC komutu `restart_backend`.
- Şifreli yedek dışa/içe aktarma (`.wyzbak`, AES-256-GCM + scrypt). `POST /maintenance/backups/{name}/export`, `POST /maintenance/backups/import`.
- CI'da `cargo audit`.
- Dağıtım kararı (ADR-027): imzasız kurulum, elle güncelleme.
- Yük testi (30 hesap, ~1 milyon satır) ve Türkçe kullanım kılavuzu (`docs/KULLANIM_KILAVUZU.md`).
### Düzeltildi
- Hata ekranındaki günlük klasörü yolu (`%APPDATA%\com.webyuz.adsintelligence\logs`).
- Geri yükleme sırasında canlı veritabanı hasarlıysa açılış hatası.

## [Phase 6] — Web sitesi, PageSpeed, GA4/GTM, raporlar
### Eklendi
- Web Sitesi Denetimi (ADR-023): ana sayfa, robots.txt'ye uyan en fazla 10 site sayfası ve etkin reklamların en fazla 15 açılış sayfası; 17 kural (WEB-001…WEB-017): erişim, HTTPS, yönlendirme, mobil viewport, Google etiketi, GTM kapsayıcısı, telefon bağlantısı, dönüşüm yolu, noindex, hız, başlık/açıklama, güvensiz içerik, sayfa boyutu, farklı alan adı, web dönüşümü olup etiket görülmemesi.
- SSRF korumalı okuyucu: DNS bir kez çözülür, özel/yerel adreslere bağlantı yok (DNS yeniden bağlama dahil), yönlendirmeler tek tek denetlenir, 2 MB sınırı, en fazla 30 istek.
- PageSpeed Insights v5 (isteğe bağlı): mobil/masaüstü skorlar, laboratuvar metrikleri, Chrome gerçek kullanıcı verisi (LCP, INP, CLS); isteğe bağlı API anahtarı (Ayarlar > Google API, yalnızca Windows Credential Manager).
- `POST /site-audits`, `GET /site-audits/latest`, `GET /site-audits/{id}`. Migration `0012_site_audits` (`site_audits`, `site_pages`).
- GA4 ve Tag Manager (ADR-024): Google Hesapları'nda "Analytics ve Tag Manager erişimi ekle" (isteğe bağlı, salt okuma, artımlı yetkilendirme, aynı hesap kontrolü). Web sitesi denetiminde GA4 key event'leri, Google Ads bağlantıları, 28 günlük kaynak/ortam/kampanya trafiği ve GTM yayındaki sürümün etiketleri; 7 kural (MSR-001…MSR-007). `POST /google/connections/{id}/authorize-measurement`. Migration `0013_site_audit_measurement`.
- Raporlar (ADR-025): müşteri raporu PDF, Excel (.xlsx) veya CSV olarak, Türkçe veya İngilizce; özet (önceki dönemle), kampanyalar, en çok harcayan anahtar kelimeler ve arama terimleri, denetim bulguları, web sitesi denetimi. Yalnızca yerel veriden, Google'a istek yok. TR CSV `;` + ondalık virgül + BOM; formül enjeksiyonu koruması; PDF'te gömülü DejaVu Sans. `POST/GET /report-exports`, `GET /report-exports/{id}/file`, `DELETE /report-exports/{id}`. Migration `0014_reports`. Raporlar modülü artık çalışıyor.
### Düzeltildi
- Sidecar "hazır" satırını soket dinlemeye başlamadan önce yazıyordu; erken gelen istek reddedilebiliyordu (CI'da görüldü). Artık önce `listen()`.

## [Phase 5] — Kontrollü optimizasyon
### Eklendi
- Onaylı değişiklik akışı (ADR-022): taslak → `validate_only` ön doğrulama → Asistan modunda tek tek onay → uygulama → kayıt; geri alma aynı akıştan.
- Yalnızca dört geri alınabilir işlem: anahtar kelime duraklat/etkinleştir (`AdGroupCriterionService`), kampanya negatif anahtar kelimesi ekle/kaldır (`CampaignCriterionService`). Yazma kodu ayrı modülde (`mutations.py`).
- Güvenlik kontrolleri: canlı ön koşul okuması ve uygulamadan hemen önce yeniden kontrol, koşullu durum güncellemesi + idempotency anahtarı, sonuç bilinmiyorsa otomatik tekrar yok (başlangıçta yarım kalanlar "sonuç bilinmiyor"), dönüşüm getiren terim koruması, 24 saatte en fazla 10 duraklatma, MCC'de değişiklik yok, ön doğrulama 15 dk geçerli, işlemler günlük API bütçesine dahil, denetim günlüğü kaydı.
- `GET /changes`, `POST /changes/from-finding`, `POST /changes/negative`, `POST /changes/{id}/validate|apply|reject|revert`. Migration `0011_change_requests` (`change_requests`, `change_events`).
- İşlem Geçmişi sayfası (durum, önceki/sonraki durum, olay kaydı, API işlem sayısı); Denetim Merkezi ve Optimizasyon Önerileri'nde "Değişiklik taslağı oluştur"; Ayarlar'da Asistan modu (onay penceresiyle). Otopilot Phase 8'de.
- Sidecar paketine yazma servisleri eklendi; öz denetim bunları yükler.

## [Phase 4] — Yapay zekâ analizi
### Eklendi
- AI analizi (ADR-020): son denetimin bulgularını Anthropic Claude (`claude-opus-5-5`) ile yorumlar; özet, öncelikler (bulgu referanslı, etki/zahmet), öneriler (risk etiketli) ve eksik veriler. Yalnızca öneri; hesapta değişiklik yok.
- Yapılandırılmış çıktı + Pydantic doğrulama, geçersiz referans temizliği, ret/kesilme/bağlantı hatalarının kodlu kaydı, sunucu tarafı ret yedeği.
- Veri minimizasyonu ve maskeleme; gönderilecek metnin önizlemesi (`GET /ai/preview/{account}`).
- Maliyet kontrolü: aylık USD sınırı (varsayılan 10), en kötü durum ön kontrolü, token ve maliyet kaydı; `GET /ai/status`, `POST /ai/analyses`, `GET /ai/analyses`.
- Ayarlar → Yapay zekâ sekmesi: AI açma/kapama (varsayılan kapalı), aylık sınır, Anthropic API anahtarı (yalnızca Windows Credential Manager).
- Yapay Zekâ Analizi sayfası: durum, gönderilecek veri ve en kötü durum maliyeti, onaylı analiz, sonuç (kampanya takma adları yerelde gerçek adlara çevrilir), geçmiş analizler.
- Sektör profilleri (ADR-021): 19 sektör için ana dönüşüm, yerel hizmet, telefon önceliği, meşru teklif ifadeleri, konu dışı ifadeler ve negatif kelime fikirleri; müşteri formunda sektör seçilince özet gösterilir; `GET /sectors` profili döndürür.
- Denetim: ST-008 (sektöre göre alakasız arama terimi, toplam 47 kural); ST-002/ST-003 v2 sektörde meşru teklifleri ("ücretsiz keşif", "ücretsiz muayene") işaretlemez; CMP-005 v2 yerel hizmet sektöründe yüksek şiddet.
- AI'a sektör ipuçları (ana dönüşüm, yerel hizmet, negatif fikirleri).
- Sohbet asistanı (`POST /ai/chat`): hesabın son denetimi hakkında soru-cevap; hesap bağlamı istem önbelleğinden okunur; konuşma kaydedilmez; her yanıtın maliyeti gösterilir. Migration `0010_ai_chat_usage`.
- Migration `0009_ai_analyses`. Bağımlılık: `anthropic` 1.x (sidecar öz denetimi SDK'nın yüklendiğini doğrular).

## [Phase 3] — Denetim motoru
### Düzeltildi
- BUD-006: karşılaştırma dönemindeki gün sayısı, metrik satırı olmayan günleri de sayar (sıfıra bölme hatası giderildi).

### Eklendi
- Denetim motoru (ADR-018): kural kaydı, yerel veriden denetim bağlamı (30 gün, hesap saat dilimi), örneklem eşikleri ve güven, kategori bazlı sağlık puanı (kapsama < %60 ise puan yok).
- İlk 35 kural: anahtar kelime (6), arama terimleri (7, Türkçe iş ilanı/ücretsiz/bilgi sözlüğü), kampanya (2), reklam (8), dönüşüm ölçümü (5), bütçe (7).
- `POST /audit/run`, `GET /audit/latest`, `PUT /audit/findings/state` (kabul / ret / süreli erteleme, çalıştırmalar arasında korunur).
- Migration `0007_audit_engine` (`audit_runs`, `audit_findings`, `finding_states`).
- Ek veri (ADR-019): kampanya ağ ve konum seçeneği ayarları, otomatik etiketleme, günlük gösterim payı (kaybedilen bütçe/sıralama payı), saat × cihaz metrikleri, kullanıcı konumu ve konum türü (ülke düzeyi). Hesap başına senkronizasyon 12 API işlemi; yükseltme sonrası ilk senkronizasyon tam pencereyi yeniden okur. Migration `0008_audit_data_streams`.
- 11 yeni kural: CMP-001/002/004/005, TEC-001, LOC-001/005, DT-001/002/003/006 (toplam 46).
- Müşteri profili bir Google Ads hesabına bağlanabilir (bir hesap tek müşteriye); müşteri formuna hesap seçimi ve çalışma saatleri (hafta içi / cumartesi / pazar) eklendi.
- Optimizasyon Önerileri sayfası: tüm hesapların son denetimlerindeki bulgular tek listede (şiddet, hesap ve karar durumu filtresi; para her hesabın kendi biriminde); `GET /audit/findings`.
- Bütçe Analizi sayfası: ay içi harcama, ay sonu tahmini, bağlı müşterinin aylık bütçesine göre tempo (farklı para biriminde karşılaştırma yok), günlük bütçe toplamı, bütçe nedeniyle gösterim kaybeden Arama kampanyaları; `GET /reports/budget`.
- Denetim Merkezi sayfası: sağlık puanı (veya "yetersiz veri"), kategori puanları, şiddete göre sıralı bulgular, kanıttan üretilen açıklama ve öneri, "tahmini" etiketli etki, kabul / ret / 30 gün erteleme ve geri alma, durum ve kategori filtresi, atlanan kurallar, senkronizasyondan eski denetim uyarısı.

## [Phase 2] — Veri senkronizasyonu
### Eklendi
- Google OAuth (masaüstü): tek kullanımlık loopback dinleyici (127.0.0.1, rastgele port, 5 dk), PKCE S256, `state` doğrulaması, `openid email adwords` kapsamı. Tarayıcıyı backend açar; webview'a yeni yetki verilmedi.
- Çoklu bağımsız Google hesabı: OpenID `sub` ile tekillik; refresh token yalnızca OS kasasında (`connection:<id>:refresh_token`).
- Bağlantı sağlığı: "Kontrol et" (token yenileme), `invalid_grant` → `needs_reauth`, ağ hatası → `error`; yeniden yetkilendirme aynı kaydı onarır.
- Bağlantı kaldırma: Google'da iptal (revoke) + kasadan silme + erişim yollarının silinmesi; reklam hesabı kayıtları korunur.
- Google Ads istemcisi (google-ads 35.2, API v26 sabit, yalnızca okuma): `ListAccessibleCustomers` + `customer` + `customer_client` (tüm MCC alt ağacı, gizli hesaplar dahil); hata sınıflandırma (`authorization_error:USER_PERMISSION_DENIED` gibi), işlem sayacı.
- Hesap keşfi: hesap bazında tekilleştirme, erişim yolları (doğrudan / MCC üzerinden `login_customer_id`), idempotent; kısmi hatada erişim yolu silinmez.
- Arayüz: Google Hesapları sayfası (bağlanma penceresi, durum rozetleri, kontrol/keşif/kaldırma, reklam hesapları tablosu), Genel Bakış'ta gerçek bağlantı/hesap sayıları.
- Migration `0002_google_discovery` (`last_discovered_at`, `account_access.hidden`).
- Sidecar `--self-check`: paketlenmiş Google Ads istemcisinin yüklenebildiğini çevrimdışı doğrular; derleme betiği her derlemede çalıştırır.
- Senkronizasyon motoru: hesap bazlı iş kuyruğu (3 eşzamanlı), aynı hesap için çift iş engeli, 24 saatlik Google Ads API işlem bütçesi (keşif dahil), geçici hatalarda üstel yeniden deneme, yeniden başlatmada yarım kalan işlerin kapatılması.
- Kampanyalar + günlük kampanya metrikleri (v26 GAQL), hesap saat diliminde tarih, para micros + hesap para birimi; pencere bazlı idempotent yazma, son 3 günün yeniden okunması.
- Kampanya raporu API'si: tarih aralığı, önceki dönem, toplamlardan oranlar (sıfıra bölme yerine boş), senkronize kapsam göstergesi.
- Kampanyalar sayfası (hesap ve aralık seçimi, özet + önceki dönem değişimi, kampanya tablosu, senkronizasyon durumu, API işlemi sayacı); Ayarlar'da işlem bütçesi ve geçmiş gün sayısı.
- Migration `0003_sync_campaigns`.
- Reklam grupları, anahtar kelimeler (eşleme türü, durum, Kalite Puanı) ve günlük anahtar kelime metrikleri; arama terimleri günlük metrikleri (ekleme durumu ile). Hesap başına senkronizasyon artık 6 API işlemi.
- `GET /reports/keywords` ve `GET /reports/search-terms` (Türkçe karakter duyarsız arama, maliyete göre ilk N, toplam sonuç sayısı).
- Anahtar Kelimeler sayfası (metin, durum ve "harcayıp dönüşüm getirmeyen" filtresi) ve Arama Terimleri sayfası (sunucu tarafı arama); hesap ve tarih aralığı rapor sayfaları arasında ortak ve kalıcı.
- Migration `0004_keywords_search_terms`.
- Reklamlar (duyarlı arama reklamı metinleri, onay durumu ve politika konuları, reklam gücü) + günlük reklam metrikleri; dönüşüm işlemi ayarları (birincil/ikincil, dönüşümlere dahil, sayım, varsayılan değer kendi para biriminde, dönüşüm aralığı). Hesap başına senkronizasyon 9 API işlemi.
- `GET /reports/ads`, `GET /reports/conversion-actions`; Reklamlar ve Dönüşümler sayfaları.
- Migration `0005_ads_conversion_actions`.
- Çok hesaplı panel: Genel Bakış'ta para birimi bazında özet (farklı para birimleri asla toplanmaz), önceki dönem değişimi, tüm reklam hesapları tablosu (kısmi/senkronize edilmemiş işaretli); `GET /reports/accounts`.
- Otomatik senkronizasyon (varsayılan kapalı, ADR-016): aralık ayarı, bütçe içinde kalan zamanlayıcı, başarısız hesabı her turda yeniden denememe.
- Bildirim merkezi (ADR-017): yeniden yetkilendirme, bağlantı hatası, senkronizasyon hatası ve işlem bütçesi uyarıları; kenar çubuğunda okunmamış sayısı; `GET /notifications`, `POST /notifications/read`. Migration `0006_notification_states`.
### Düzeltildi
- Kasa (sıkılaştırma): keyring'in zincir arka ucu (ChainerBackend) güvensiz üyeler içerebilirken kabul ediliyordu. Artık zincirin en yüksek öncelikli güvenli üyesi kullanılıyor; yoksa fail-closed. Windows CI'da zincirin seçilme nedeni bir test çiftiydi (keyring tüm alt sınıfları kaydeder); test çifti otomatik seçimden çıkarıldı.
- Windows: veritabanı yolu URL'de `C%3A` olarak kodlandığında Alembic'in configparser'ı çöküyordu (ilk Windows CI çalışmasında bulundu). URL artık yapılandırmaya yazılmıyor.

## [0.1.0] — 2026-12-10 — Phase 0 + Phase 1
### Eklendi
- Phase 0 dokümanları: mimari, API yetenek matrisi (Google Ads v26, OAuth masaüstü, GA4, GTM, PSI, GBP), tehdit modeli, ERD, 95 kurallık denetim kataloğu, yol haritası, ADR'ler.
- Tauri 2 masaüstü kabuğu: Python sidecar yaşam döngüsü (stdin token, ready el sıkışması, EOF'ta kapanış, zaman aşımı), tek örnek kilidi, system tray, sıkı CSP ve tek komutlu IPC yüzeyi.
- FastAPI yerel backend: loopback, Bearer + Host + Origin koruması, structlog + sır maskeleme, hata yanıtlarında girdi yansıtmama.
- SQLite (WAL) + SQLAlchemy 2 + Alembic: ilk şema (ayarlar, kasa işaretçileri, Google bağlantıları, Ads hesapları, erişim yolları, müşteriler, profiller, etiketler, sektörler, işlem kaydı), 19 sektör tohumu.
- Yedekleme (online backup + bütünlük), aşamalı geri yükleme, migration öncesi otomatik yedek, bütünlük kontrolü.
- Windows Credential Manager tabanlı kasa (fail-closed) ve Google API kimlik bilgisi ekranı (yalnızca yazılabilir).
- Müşteri profilleri: sektör, telefon (E.164), web sitesi, etiketler, hedef bölgeler, bütçe (micros + para birimi), GA4/GTM kimlikleri, Türkçe karakter duyarsız arama.
- React arayüzü: 18 menülü navigasyon (planlanan modüller faz numarasıyla), komut paleti (Ctrl+K), klavye kısayolları, light/dark, kompakt/rahat yoğunluk, sanallaştırılmış tablo, sütun özelleştirme, bağlam menüleri, skeleton/empty/error durumları, TR/EN i18n.
- Testler: 62 pytest, 25 vitest, 6 Playwright, 3 cargo; CI iş akışı (Linux + Windows installer derlemesi).
