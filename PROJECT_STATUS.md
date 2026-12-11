# Proje durumu

Son güncelleme: 2026-12-11 · Sürüm 0.1.0+ · Aktif faz: **Phase 8 — Click Fraud ve Otopilot tamam** · Phase 2 canlı doğrulama bekliyor

## Tamamlanan
### Phase 0 — Keşif & Mimari
- Ortam analizi: çalışma dizininde ve Windows masaüstünde mevcut bir reklam yönetimi / WebYüz Protect AI projesi bulunamadı (yalnızca klasör adlarına bakıldı); proje sıfırdan kuruldu.
- Google Ads API v26 (v26.3, 2026-12-09) ve `google-ads` 35.2.0 uyumu doğrulandı; erişim seviyeleri (Explorer dahil) doğrulandı.
- Masaüstü OAuth gereksinimleri doğrulandı (loopback + PKCE, özel URI şeması/OOB yok, client secret gizli değil).
- Yayın durumu kuralları doğrulandı (Testing: 7 gün token ömrü; Production doğrulanmamış: 100 kullanıcı ömür boyu sınırı).
- GBP API erişim ön şartları doğrulandı.
- Dokümanlar: ARCHITECTURE, DECISIONS (11 ADR), API_CAPABILITY_MATRIX, SECURITY (20 tehdit), DATABASE_SCHEMA (ERD), AUDIT_RULES (95 kural), ROADMAP, GOOGLE_ADS_API_SETUP.

### Phase 1 — Masaüstü temeli
- Tauri 2 kabuğu, Python sidecar yönetimi, güvenli yerel IPC, tek örnek, tray.
- FastAPI backend, SQLite WAL, Alembic, repository katmanı, yedek/geri yükleme/bütünlük.
- Windows Credential Manager kasası (fail-closed), Google API kimlik bilgisi ekranı.
- Müşteri yönetimi (yerel, tam CRUD), ayarlar, işlem kaydı.
- Profesyonel arayüz iskeleti: 18 menü, komut paleti, kısayollar, light/dark, i18n.
- Test ve kalite kapısı: tümü yeşil (bkz. TESTING.md).

### Phase 2 — Google Ads entegrasyonu (adım 1–6)
- OAuth masaüstü akışı (loopback + PKCE + state), çoklu bağımsız Google hesabı, refresh token yalnızca OS kasasında.
- Bağlantı sağlığı, yeniden yetkilendirme, kaldırma (Google'da iptal).
- Google Ads istemcisi (API v26, yalnızca okuma) ve hesap/MCC keşfi, erişim yolları.
- Google Hesapları arayüzü; Genel Bakış gerçek sayılar.
- Sahte Google sunucusuyla uçtan uca testler; gerçek hesapla canlı test kullanıcı bilgileri girince.
- İlk Windows CI çalışması bir Windows'a özgü hata buldu (veritabanı yolu + Alembic), düzeltildi.
- Senkronizasyon motoru (işlem bütçesi, yeniden deneme, idempotent pencere) ve kampanya + günlük metrik senkronizasyonu; Kampanyalar sayfası.
- Windows CI, kasa seçiminde bir zayıflığı görünür kıldı (keyring zincir arka ucu kabul ediliyordu); sıkılaştırıldı ve testi düzeltildi. Windows'ta backend testleri ve gerçek Credential Manager testi artık geçiyor.
- Reklam grubu, anahtar kelime (Kalite Puanı dahil) ve arama terimi senkronizasyonu; Anahtar Kelimeler ve Arama Terimleri sayfaları.
- Reklam (metin, onay/politika, reklam gücü) ve dönüşüm işlemi ayarları senkronizasyonu; Reklamlar ve Dönüşümler sayfaları. Hesap başına senkronizasyon 9 API işlemi (30 hesap ≈ 270 işlem; Explorer günlük sınırı 2.880).

- Çok hesaplı panel (para birimleri ayrı, önceki dönem karşılaştırmalı) ve otomatik senkronizasyon (varsayılan kapalı, bütçe içinde).

- Bildirim merkezi (yeniden yetki, bağlantı/senkronizasyon hatası, bütçe uyarısı; okunmamış sayısı kenar çubuğunda).

### Phase 3 — Denetim motoru
- Deterministik kural motoru (ADR-018): yerel veriden bağlam, örneklem eşikleri ve güven, kanıt saklama, kategori bazlı sağlık puanı (kapsama < %60 ise puan yok), kalıcı bulgu kararları (kabul / ret / süreli erteleme).
- 46 kural: anahtar kelime 6, arama terimi 7 (Türkçe iş ilanı/ücretsiz/bilgi sözlüğü, dönüşüm getiren terim koruması), kampanya 6, reklam 8, dönüşüm 5, bütçe/trend 7, cihaz/saat 4, konum 2, teknik 1.
- Ek veri akışları (ADR-019): gösterim payı, ağ ve konum seçeneği ayarları, otomatik etiketleme, saat × cihaz, kullanıcı konumu / konum türü. Hesap başına 12 API işlemi (30 hesap ≈ 360/gün).
- Müşteri ↔ Google Ads hesabı bağı ve çalışma saatleri (müşteri formu).
- Denetim Merkezi, Optimizasyon Önerileri (tüm hesaplar) ve Bütçe Analizi sayfaları.

### Phase 4 — Yapay zekâ analizi
- Sağlayıcıdan bağımsız AI arayüzü, Anthropic Claude uygulaması (ADR-020), yapılandırılmış çıktı ve doğrulama.
- Veri minimizasyonu / maskeleme, gönderilecek metnin önizlemesi, aylık maliyet sınırı, analiz geçmişi.
- Yapay Zekâ Analizi sayfası ve Ayarlar → Yapay zekâ sekmesi. Varsayılan kapalı; gerçek çağrı kullanıcının anahtarı ve onayıyla.
- Sektör profilleri (19 sektör, ADR-021) ve ST-008; ST-002/003/CMP-005 sektöre duyarlı.
- Sohbet asistanı: hesap bağlamı önbellekli, konuşma kaydedilmez, aylık sınıra dahil.
- Kalan: AI çıktısının ve sektör listelerinin gerçek hesap verisiyle değerlendirilmesi (canlı erişim ve AI anahtarı gerekiyor).

### Phase 5 — Kontrollü optimizasyon (ADR-022)
- Dört geri alınabilir işlem: anahtar kelime duraklat/etkinleştir, kampanya negatif anahtar kelimesi ekle/kaldır. Bütçe, teklif, dönüşüm hedefi ve hedefleme kodda erişilemez.
- Taslak → `validate_only` ön doğrulama (canlı durum okunur) → Asistan modunda tek tek onay → uygulamadan hemen önce durum yeniden kontrolü → uygulama; çift uygulama koruması, sonuç bilinmiyorsa otomatik tekrar yok, geri alma aynı akıştan.
- Risk kontrolleri: dönüşüm getiren terim negatiflenemez (90 gün), 24 saatte en fazla 10 duraklatma, MCC'de değişiklik yok, ön doğrulama 15 dk geçerli, API işlemleri günlük bütçeye dahil.
- İşlem Geçmişi sayfası, Denetim Merkezi ve Optimizasyon Önerileri'nde "Değişiklik taslağı oluştur", Ayarlar'da onaylı Asistan modu. Migration `0011_change_requests`.
- Gerçek hesapta hiçbir değişiklik yapılmadı; canlı doğrulama test hesabı gerektiriyor.

### Phase 6 — Genişletilmiş entegrasyonlar
- Web Sitesi Denetimi (ADR-023): SSRF korumalı yerel okuma, robots.txt'ye uyum, en fazla 30 istek; ana sayfa, site sayfaları ve reklam açılış sayfaları; 17 kural (WEB-001…017).
- PageSpeed Insights v5 (isteğe bağlı, anahtar yalnızca kasada): skorlar, laboratuvar ve Chrome gerçek kullanıcı metrikleri.
- GA4 + Tag Manager (ADR-024): mevcut Google bağlantısına isteğe bağlı salt okuma izni (aynı hesap kontrolü, ayrıntılı izin); key event'ler, Ads bağlantıları, 28 günlük trafik, GTM yayındaki sürüm etiketleri; 7 kural (MSR-001…007).
- Raporlar (ADR-025): PDF, Excel, CSV; Türkçe/İngilizce; yalnızca yerel veriden; formül enjeksiyonu koruması; gömülü DejaVu yazı tipi; Raporlar sayfası çalışıyor.
- Business Profile: **bloke**, Google'ın API erişim onayı gerekiyor (kullanıcının başvurusu). Modül "planlandı" olarak kalır.
- Sidecar öz denetimi paketlenmiş halde PDF/Excel/CSV üretimini doğrular. CI'da görülen sidecar başlangıç yarışı düzeltildi.

### Phase 7 — Üretim sertleştirme (ADR-026)
- Açılışta veritabanı kurtarma (hasarlı dosya saklanır, en yeni sağlam yedek geri konur), başarısız şema yükseltmesinin geri alınması, bildirimler.
- Çöken yerel servisin otomatik yeniden başlatılması (sınırlı), "Yeniden dene", arayüzün kendiliğinden yeniden bağlanması.
- Şifreli yedek dışa/içe aktarma (`.wyzbak`).
- CI'da `cargo audit`; yük testi (30 hesap, ~1M satır; raporlar < 200 ms); Türkçe kullanım kılavuzu (`docs/KULLANIM_KILAVUZU.md`).
- Dağıtım kararı (ADR-027): imzasız kurulum, elle güncelleme. Bekleyen: Windows'ta performans ölçümü.

### Phase 8 — Gelecek genişlemeler (devam ediyor)
- Click Fraud modülü (ADR-028): Google'ın geçersiz saydığı tıklamalar her senkronda ayrı sorguyla okunur (hesap başına 13 işlem), kampanya/gün olarak saklanır; tıklama kalitesi sinyalleri CQ-001..005, kampanya türüne göre IP hariç tutma destek düzeyi. Kişisel veri, IP veya `click_view` yok; IP hariç tutma yazılmaz.
- Otopilot (ADR-029): yalnızca tam eşleme negatif, kullanıcının seçtiği hesap/kural/günlük sınır içinde; varsayılan kapalı; hata olursa hesapta kendini durdurur.
- Meta Ads, salt okuma (ADR-030): sistem kullanıcısı anahtarı (`ads_read`) Ayarlar'dan; hesap keşfi, müşteriye bağlama, kullanıcı başlattığında 7/30/90 günlük kampanya ve hesap metrikleri (gösterim, tıklama, harcama), Meta Ads sayfası. Derinleştirme (ADR-031): otomatik senkron, sinyaller MA-001…MA-006, müşteri raporunda Meta bölümü. Meta dönüşümleri, AI entegrasyonu ve yazma yok.
- Canlı doğrulama aracı (ADR-032): Ayarlar → Canlı doğrulama; Google'ın 12 okuması ve Meta okumaları gerçek hesapta birer kez, sonuç tablosu ve destek için gizlenmiş rapor. Gerçek bilgiler girildiğinde ilk yapılacak iş.
- Bekleyen Phase 8 başlıkları: site takip SDK'sı + WebYüz Protect AI, SaaS/lisanslama/multi-tenant.

## Devam eden (Phase 2 kalan)
- Adım 8: GAQL sorgularının gerçek test hesabıyla canlı doğrulaması (kullanıcının API bilgilerini girmesini bekliyor).

## Bekleyen (sıradaki)
- Phase 3 kalibrasyonu: eşiklerin gerçek hesap verisiyle gözden geçirilmesi (canlı erişim gerekiyor).
- Phase 4 kod olarak tamam; AI sağlayıcı seçimi kullanıcı onayı bekliyor (önerilen ve uygulanan: Anthropic Claude).
- Phase 5 kod olarak tamam; mutate isteklerinin test hesabında canlı doğrulaması bekliyor.
- Phase 6 kod olarak tamam (GBP hariç); GA4/GTM ve PSI gerçek hesapla doğrulanmadı.
- Phase 7 tamam (imzasız kurulum, elle güncelleme).
- Phase 8: Click Fraud modülü kod olarak tamam (`metrics.invalid_clicks` uyumluluğu canlı doğrulama bekliyor); Otopilot kod olarak tamam (canlı doğrulama yok); Meta Ads salt okuma kod olarak tamam (canlı doğrulama yok); kalan başlıklar: SDK + Protect AI, SaaS/lisanslama.

## Dış bağımlılıklar nedeniyle bloke / doğrulanmamış
| Konu | Neden | Gereken |
|---|---|---|
| Windows installer (.exe/.msi) ve Windows'ta çalıştırma | Geliştirme ortamı Linux; PyInstaller çapraz derleme yapmaz | GitHub Actions `windows-build` işi (özel depoda çalışıyor) |
| Gerçek Windows Credential Manager testi | Aynı neden | Windows CI / yerel çalıştırma |
| Phase 2 canlı testleri ve Phase 3 yeni GAQL alanları (gösterim payı, saat/cihaz, konum görünümleri) | API bilgileri yok | Developer token (≥ Explorer), Desktop OAuth istemcisi, test hesabı; ardından Ayarlar → Canlı doğrulama (ADR-032) |
| OAuth yayın durumu kararı | Kullanıcı kararı | Testing (7 gün) vs In production doğrulanmamış (önerilen) |
| Kod imzalama / otomatik güncelleme | Ücretli sertifika; Azure Artifact Signing yalnızca ABD/Kanada kuruluşlarına açık; özel depodan güncelleme dağıtılamaz | Karar verildi: imzasız + elle güncelleme (ADR-027); Phase 8'de yeniden değerlendirme |
| Phase 5 mutasyonlarının canlı doğrulaması | API bilgileri ve test hesabı yok | Test hesabı + Asistan modu + her değişiklik için onay |
| Business Profile (GBP) API | Google erişim onayı gerekiyor | Kullanıcının GBP API başvurusu (Basic API Access) |
| GA4/GTM canlı okuma | Gerçek hesap yok | Google Cloud projesinde Analytics Admin, Analytics Data ve Tag Manager API'leri etkin; izin ekranına iki salt okuma kapsamı; Google Hesapları'nda "Analytics ve Tag Manager erişimi ekle" |
| Rapor indirmenin Windows'ta davranışı | Linux'ta test edildi; WebView2 indirme davranışı Windows'ta denenmedi | Windows'ta bir rapor indirme denemesi |
| Meta Ads canlı okuma | Gerçek Meta hesabı yok | Kendi Meta işletme uygulaması + Business Manager sistem kullanıcısı (`ads_read`, atanmış reklam hesapları) + anahtarın Ayarlar → Meta Ads'e girilmesi |
| Gerçek AI analizi | Kullanıcının Anthropic API anahtarı ve ücretli kullanım onayı | Ayarlar → Yapay zekâ'da anahtar + AI'ı açma |

## Riskler
| Risk | Etki | Azaltma |
|---|---|---|
| Explorer seviyesinde 2.880 op/gün sınırı | 30 hesapta sık tarama limite takılabilir | Incremental sync, SearchStream, operasyon bütçeli zamanlayıcı, gerekirse Basic başvurusu |
| PyInstaller onefile başlangıç süresi / antivirüs yanlış pozitifleri | Açılış gecikmesi, SmartScreen | Windows'ta ölçüm; gerekirse onedir + kod imzalama |
| Arama terimi gizlilik eşikleri | Eksik veri | "Paylaşılmadı" oranını açıkça göster (ST-010) |
| typescript-eslint TS 7'yi desteklemiyor | Araç zinciri geride | TS 6.0'da sabit (ADR-008) |
| Tek bakımcı + iki dilli kod tabanı | Bakım yükü | Katı kalite kapısı, CLAUDE.md kuralları |
