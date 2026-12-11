# Test stratejisi ve sonuçlar

## Katmanlar
| Katman | Araç | Konum | Ne doğrular |
|---|---|---|---|
| Backend unit + API | pytest, FastAPI TestClient | `backend/tests` | Auth (token/Host/Origin/CORS), ayarlar, kasa (fail-closed, sızıntı yok), müşteri CRUD + Türkçe arama, doğrulama, yedek/geri yükleme, migration up/down, pragma'lar |
| Backend süreç entegrasyonu | pytest (`-m integration`) | `test_integration_process.py` | Gerçek süreç: stdin token, ready satırı, kimlik doğrulama, production'da docs kapalı, logda token yok, stdin EOF'ta kapanma |
| Google OAuth + keşif | pytest, sahte Google (httpx MockTransport) + gerçek loopback dinleyici | `test_google.py` | PKCE (RFC 7636 vektörü), tam akış, state sahteciliği, izin reddi, eksik Ads kapsamı (+revoke), refresh token yok, iptal/yenisiyle değiştirme, girdi yansıtmama, kasa yokken ret; token'ın DB/log/yanıtta olmaması; sağlık (invalid_grant, ağ hatası), kaldırma, MCC hiyerarşi keşfi, tekilleştirme, idempotency, kısmi hatada budamama |
| Google Ads istemcisi | pytest, gerçek google-ads proto tipleri, RPC katmanı taklit | `test_google_ads_client.py` | Hata sınıflandırma, `login_customer_id` yönetimi, alan eşleme (RSA metinleri, politika konuları, isteğe bağlı alanlarda ayarlanmamış/false ayrımı), v26 sabitlemesi |
| Senkronizasyon + rapor | pytest, sahte Ads gateway | `test_sync.py` | Doğru login-customer-id, hesap saat dilimi penceresi, toplamlar/oranlar/önceki dönem, sıfıra bölmeme, kapsam uyarısı, idempotency + geç dönüşüm yeniden okuma, işlem bütçesi (senkronizasyon + keşif), anahtar kelime/arama terimi senkronizasyonu (kaldırılan kelime, aynı terimin birleştirilmesi, Türkçe arama), reklam raporu (politika, metin, kaldırılan reklamın metrikleri), dönüşüm işlemleri (birincil önce, varsayılan değer para birimi), çok hesaplı özet (para birimleri ayrı), otomatik senkronizasyon (varsayılan kapalı, aralık, başarısızı tekrarlamama, bütçe sınırı), bildirimler (durumdan türetme, okundu, yeni hata yeniden okunmamış, bütçe uyarısı), geçici hatada yeniden deneme, izin hatasında denememe, yetki hatası → needs_reauth, çift iş engeli, yarım kalan işler, iş parçacıklı çalışma, aralık doğrulaması |
| Windows kasası | pytest (yalnız Windows) | `test_windows_vault.py` | Gerçek Windows Credential Manager okuma/yazma/silme |
| Performans tabanı | pytest | `test_performance.py` | 1000 müşteride liste ve arama süresi (regresyon tavanı) |
| Frontend unit | Vitest + Testing Library | `apps/desktop/src/**/*.test.ts(x)` | Tutar ayrıştırma (TR biçimleri), API istemcisi (token, Zod reddi, hata eşleme, URL kodlama), modül kaydı (18 menü), form payload, planlanan sayfa sayı göstermez, Türkçe arama anahtarı, kampanya/anahtar kelime/arama terimi/reklam/dönüşüm sayfaları (kapsam uyarısı, filtreler, sunucu tarafı arama, para birimi) |
| Onaylı değişiklik | pytest, sahte Google yazıcısı (`FakeAdsLive`) | `test_changes.py` | Yaşam döngüsü, ön koşullar, risk sınırları, geri alma, sonuç bilinmiyor |
| Uçtan uca | Playwright (sistem Chrome) | `apps/desktop/e2e` | Gerçek backend + arayüz: genel bakışta uydurma metrik yok, müşteri oluşturma + aksan duyarsız arama, sunucu doğrulama hatası, komut paleti, Denetim modu kilidi, kimlik bilgisi alanları, yedek + bütünlük, rapor sayfaları hesap yokken sayı göstermez |
| Masaüstü kabuğu | cargo test, clippy | `apps/desktop/src-tauri` | Token üretimi, ready satırı ayrıştırma, durum serileştirme |
| Güvenlik | bandit, pip-audit, pnpm audit, ESLint kuralları | CI | Bilinen açıklar, tehlikeli kalıplar |

## Komutlar
```bash
cd backend && uv run pytest -q --cov            # unit + entegrasyon
cd apps/desktop && pnpm test                     # vitest
cd apps/desktop && PW_CHANNEL=chrome pnpm test:e2e   # playwright (backend + vite'ı kendisi başlatır)
cd apps/desktop/src-tauri && cargo test && cargo clippy --all-targets -- -D warnings
```

## Phase 1 sonuçları (2026-12-10, Linux x86_64 geliştirme konteyneri)
| Kontrol | Sonuç |
|---|---|
| ruff check + format | Temiz |
| mypy --strict (64 dosya) | Temiz |
| pytest | **110 geçti**, 0 hata; kapsam **%90** (migration'lar hariç) |
| bandit | 0 bulgu (2 yanlış pozitif gerekçeyle `nosec`: kimlik bilgisi *slot adları*) |
| pip-audit | Bilinen açık yok |
| tsc (strict, noUncheckedIndexedAccess) | Temiz |
| ESLint (typescript-eslint strict + react-hooks) | Temiz |
| Vitest | **31 geçti** |
| pnpm audit | Bilinen açık yok |
| Playwright e2e | **8/8 geçti** |
| cargo test | **3 geçti** |
| cargo clippy -D warnings | Temiz |
| Vite production build | Başarılı (JS 851 KB / gzip 262 KB) |
| PyInstaller sidecar (Linux) | 49,0 MB (google-ads + gRPC dahil); `--self-check` geçti (v26 istemcisi ve servisleri paket içinden yüklendi) |
| Gerçek Tauri uygulaması (Linux, Xvfb) | Sidecar başlatıldı, webview 5 API çağrısını token ile yaptı (hepsi 200), uygulama kapanınca backend süreci kalmadı |

### Ölçülen performans (gerçek ölçüm, regresyon tabanı — pazarlama iddiası değildir)
- 1000 müşteri profili: ilk 100'ün listesi **33,5 ms**, Türkçe katlanmış arama **11,4 ms** (TestClient, aynı süreç, Linux konteyner).
- Bu değerler düşük/orta seviye Windows donanımı için kanıt değildir; Windows ölçümü Phase 1 kabulünde ve Phase 7'de tekrarlanacaktır.

## Phase 8 sonuçları — Canlı doğrulama aracı (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (153 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **314 geçti**, 2 atlandı (yalnız Windows); yeni `test_diagnostics.py` (7); `test_sync.py` saat dilimi düzeltmesi |
| tsc, ESLint, Vitest | Temiz, **90 geçti** (26 dosya); yeni `DiagnosticsPanel.test.tsx` |
| Playwright e2e | **21/21 geçti** (yeni: hesap yokken iki doğrulama düğmesi de pasif, sonuç gösterilmez) |
| Kapsam | Kimlik maskeleme; 12 Google kontrolü, 13 işlem, bütçeye sayılma, hesapsız `diagnostic` işi; reddedilen sorguda kod + ayrıntı ve diğer adımların sürmesi; yetki hatasında kalan adımların atlanması; bilinmeyen hesap 404, bütçe dolunca 409; Meta'da tüm kontroller ve anahtar hatasında atlama; raporda ad/anahtar olmaması; arayüzde yönetici hesabın listelenmemesi, seçimsiz düğmenin pasifliği, sonuç tablosu ve panoya kopyalama |
| Canlı Google/Meta API | Yapılmadı (gerçek bilgiler yok); araç bunun için yazıldı |

## Phase 8 sonuçları — Meta Ads derinleştirme (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (149 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **307 geçti**, 2 atlandı (yalnız Windows); `test_meta_ads.py` 26 test (sinyaller, otomatik senkron eklendi), `test_report_exports.py` 2 yeni test |
| tsc, ESLint, Vitest | Temiz, **89 geçti** (25 dosya); `rule_titles.json` MA-001…MA-006 ile yeniden üretildi |
| Playwright e2e | **20/20 geçti** |
| Kapsam | Sinyal koşulları ve muafiyetler (farkındalık amacı, kısa/eksik dönem, duraklatılmış kampanya), sıralama; raporda sinyal; otomatik senkronun ayara ve aralığa uyması, 30 günlük pencere, anahtar hatasında turun durması; rapor Meta tablosunun Meta para birimiyle biçimlenmesi, Google sayfalarının kendi para biriminde kalması, formül benzeri adların etkisizleştirilmesi, bağlı hesap yoksa bölüm olmaması |

## Phase 8 sonuçları — Meta Ads salt okuma (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (148 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **297 geçti**, 2 atlandı (yalnız Windows); yeni `test_meta_ads.py` (18) |
| tsc, ESLint, Vitest | Temiz, **89 geçti** (25 dosya); yeni `MetaAds.test.tsx` (4) |
| Playwright e2e | **20/20 geçti** (yeni: anahtar yokken Meta Ads sayfası rakam göstermez, Ayarlar → Meta Ads'e yönlendirir, anahtar alanı parola tipinde, anahtar yokken Doğrula pasif) |
| Meta Ads (`test_meta_ads.py`) | Bütçe offset dönüşümü (TRY/USD 100, JPY 1), harcama ondalık → micros, hesap saat dilimine göre "bugün"; günlük maskeleme ve `httpx` günlüğünün kapalı olması; hata kodu sınıflandırması; sayfalamanın `paging.next` adresini değil imleci izlemesi, yalnızca GET ve `graph.facebook.com`; istek sınırında üstel bekleme; geçersiz anahtarda yeniden denememe ve hatada anahtar sızmaması; ağ hatasında 4 denemeden sonra vazgeçme; insights parametreleri; anahtarsız 409; doğrulama, keşif, senkron, rapor (toplamlar hesap düzeyi satırlarından, kampanya sıralaması, bütçeler); yeniden senkronda pencerenin çift sayılmaması ve kapsam bayrağı; "çok büyük" hatasında aralığın bölünmesi; başarısız senkronun kaydı; keşifte görünmeyen hesabın gizlenmesi; müşteriye bağlama; entegrasyonda yazma çağrısı olmadığına dair statik test |
| Canlı Meta API | Yapılmadı (gerçek hesap ve anahtar yok) |

## Phase 8 sonuçları — Click Fraud ve Otopilot (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (141 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **279 geçti**, 2 atlandı (yalnız Windows); yeni `test_click_quality.py` (10) ve `test_autopilot.py` (12) |
| tsc, ESLint, Vitest | Temiz, **85 geçti** (24 dosya) |
| Playwright e2e | **19/19 geçti** (komut paleti → Click Fraud, eşitlenmiş hesap olmadan rakam yok; Otopilot onay penceresi, kapalıyken "Şimdi çalıştır" pasif) |
| Otopilot (`test_autopilot.py`) | Varsayılan kapalı ve önizleme hiçbir şey oluşturmaz; tam eşleme negatifin uygulanması, `origin`/`actor` kaydı ve bildirim; tekrar yok; kullanıcının geri aldığı tekrarlanmaz; reddedilen bulgu ve izin verilmeyen kural atlanır; günlük sınır ve 24 saat sonra devam; Google ön doğrulamayı veya uygulamayı reddedince hesapta durma ve yeniden açınca devam; API bütçesi dolunca durmama; 48 saatten eski veride işlem yapmama; kullanıcı taslağını ve ifade eşlemeyi uygulayamama; yeni senkron olmadan yeniden denetim yapmama |
| Click Fraud (`test_click_quality.py`) | Sorguda kişisel veri yok (`click_view` okunmaz), senkronda saklama ve aynı gün satırlarının birleşmesi, oran tanımı, sinyaller ve sıralama, reddedilen sorguda senkronun sürmesi ve "kullanılamıyor" durumu, geçici hatada yeniden deneme, pencerenin yeniden yazılması, doğrulama hataları, düşük hacimde değerlendirme yapılmaması, önceki döneme göre artış, sıçrama için en az 7 günlük taban, IP hariç tutma düzeyleri |

## Phase 7 sonuçları — üretim sertleştirme (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (133 dosya), bandit, pip-audit, pnpm audit, cargo audit | Temiz (cargo audit: açık yok; 4 "bakımı yapılmıyor" uyarısı, dolaylı) |
| pytest | **257 geçti**, 2 atlandı (yalnız Windows) |
| tsc, ESLint, Vitest | Temiz, **79 geçti** (22 dosya) |
| Playwright e2e | **19/19 geçti** (şifreli yedek dışa aktarma → yanlış parola reddi → içe aktarma) |
| cargo test, clippy -D warnings | **5 test** (yeniden başlatma sınırı/bekleme, fatal satırı ayrıştırma dahil), temiz |
| Sidecar (Linux, PyInstaller) öz denetimi | Rapor üretimi + şifreli yedek (native `cryptography`) paketlenmiş halde geçti |
| Kurtarma (`test_recovery.py`) | Hasarlı dosya karantinası ve en yeni sağlam yedeğe dönüş (bozuk yedek atlanır), yedeksiz boş açılış, yarım kalan şema yükseltmesinin geri alınması, hasarlı dosya üzerine bekleyen geri yükleme, bildirimler, olayın bir kez kaydı |
| Şifreli yedek (`test_backup_transfer.py`) | Parça sınırlarında gidiş-dönüş, yanlış parola, bit değişikliği, son parçanın kesilmesi, yanlış biçim, kısa parola, API ile dışa/içe aktarma, yabancı veritabanı reddi, yol geçişi |

### Yük tabanı (`WEBYUZ_PERF_SCALE=full`, Linux konteyner, 4 çekirdek)
30 hesap; 365 gün kampanya + 90 gün anahtar kelime / arama terimi / reklam metriği ≈ **973.500 satır, 218 MB** veritabanı.

| İşlem | Süre |
|---|---|
| Genel bakış, 30 hesap, 30 gün (önceki dönemle) | 42 ms |
| Kampanya raporu, 365 gün | 6 ms |
| Anahtar kelime / arama terimi (ilk 500) / arama, 30 gün | 5–7 ms |
| Denetim çalıştırma (bir hesap) | 107 ms |
| Rapor verisi + PDF + Excel | 152 + 126 + 83 ms |
| Açılış bütünlük kontrolü (`quick_check`) | 240 ms |
| Yedek oluşturma | 1,2 sn |

Not: CI her çalıştırmada küçük ölçeği (3 hesap) çalıştırır; tavan değerler gerilemeyi yakalamak içindir. Windows'ta (özellikle HDD ve antivirüs taraması ile) ölçüm henüz yapılmadı.

## Phase 6 sonuçları — web denetimi, PageSpeed, GA4/GTM, raporlar (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff check + format, mypy --strict (130 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **242 geçti**, 2 atlandı (yalnız Windows) |
| tsc, ESLint | Temiz |
| Vitest | **74 geçti** (20 dosya) |
| Playwright e2e | **18/18 geçti** (özel IP'li sitenin reddi, rapor sayfası hesap yokken dosya göstermez) |
| cargo test, clippy -D warnings | Temiz |
| Migration 0012/0013/0014 up/down/up, şema farkı | Temiz (fark yok) |
| Sidecar (Linux, PyInstaller onefile) öz denetimi | PDF, Excel, CSV üretimi paketlenmiş halde geçti |
| Kapsam | `test_site_audit.py` (SSRF: özel/yerel adres, DNS yeniden bağlama, yönlendirme, gövde sınırı; robots.txt; WEB kuralları; PSI anahtarı başlıkta), `test_measurement.py` (artımlı izin parametreleri, farklı hesap reddi, sahte GA4/GTM ile uçtan uca denetim, ayrıntılı izin, hata kodları), `test_report_exports.py` (TR/EN CSV biçimi, Excel sayfaları ve sayı biçimleri, PDF yazı tipi, formül enjeksiyonu, liste/indir/sil, yol geçişi reddi, kural başlıklarının tamlığı), `Reports.test.tsx` (yetkili indirme, token adreste değil, hata metni) |

## Phase 5 sonuçları — onaylı değişiklik (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, ruff format, mypy --strict (109 dosya), bandit, pip-audit | Temiz |
| pytest | **195 geçti**, 2 atlandı. `test_changes.py` (21, sahte Google yazıcısı): tam yaşam döngüsü (taslak Google'a gitmez, ön doğrulama yalnızca `validate_only`, Denetim modunda uygulama reddi, tek gerçek istek, ikinci uygulama 409, denetim günlüğü, geri alma ve asıl kaydın `reverted` olması), API işlem bütçesine sayım ve bütçe dolunca ret, dönüşüm getiren terim koruması (tam ve ifade eşleme), geçersiz kelime metni, açık taslak tekrarı, ön doğrulama hatasında taslağa dönüş, 15 dk süre aşımı, ön doğrulamadan sonra Google'da durum değişmesi, negatifin zaten var olması, uygulama sırasında ağ hatası → "sonuç bilinmiyor" ve tekrar yok, başlangıçta yarım kalanların kapatılması, 10 duraklatma sınırı, yerel kopyanın güncellenmesi, taslak üretmeyen kurallar, MCC reddi, AI modüllerinin yazma katmanını içe aktaramaması. `test_google_ads_client.py`: gerçek v26 türleriyle istek kurulumu (update_mask, negatif kriter, kaldırmada kaynak adı kontrolü, GAQL'de yalnızca rakam kimlik). Migration 0011 up/down/up |
| tsc, ESLint, Vitest | Temiz, **64 geçti** (izin verilen adımlar, hata metinleri, taslak satırı, sonuç bilinmiyor uyarısı, taslak üretilebilir bulgular) |
| Playwright e2e | **16/16 geçti** (Asistan modu onay penceresi, İşlem Geçmişi sayfası) |
| cargo test, clippy | Temiz |
| Sidecar öz denetimi | Yazma servisleri ve istek türleri yükleniyor |
| Gerçek Google Ads değişikliği | **Yapılmadı** |

## Phase 4 sonuçları — sektör profilleri ve sohbet (2026-12-11)
| Kontrol | Sonuç |
|---|---|
| ruff, ruff format, mypy --strict (104 dosya), bandit, pip-audit | Temiz |
| pytest | **170 geçti**, 2 atlandı; `test_sectors.py` (6): her sektörün profili, kelime eşleşmesi, özel tanım / bozuk tanımda yerleşiğe dönüş, ST-008 + ST-002 istisnası + dönüşüm getiren terim koruması + CMP-005 şiddeti, sektörsüz hesapta ST-008 yok, AI'a sektör ipuçları; `test_ai.py` sohbet: önbellek bloğu ve sıra, önbellekli maliyet, sınıra dahil olma, bozuk konuşmaların reddi, hatanın kaydı |
| tsc, ESLint, Vitest | Temiz, **59 geçti** (sohbet akışı, sohbet maliyet üst sınırı, sektör özeti) |
| Playwright e2e | **15/15 geçti** |
| Gerçek Anthropic API çağrısı | **Yapılmadı** |

## Phase 4 sonuçları (2026-12-10, ilk adım)
| Kontrol | Sonuç |
|---|---|
| ruff, ruff format, mypy --strict (102 dosya), bandit, pip-audit | Temiz |
| pytest | **157 geçti**, 2 atlandı (yalnız Windows); `test_ai.py` (15): AI varsayılan kapalı ve dışarı çağrı yok, anahtar biçimi ve API'den dönmemesi, önizlemede müşteri adı/telefon/hesap adı/müşteri kimliği olmaması ve etiketli veri bloğu, sonuç temizliği (uydurma referanslar atılır) ve maliyet, aylık sınırın istekten önce uygulanması, sağlayıcı hatasının sırsız kaydı, denetimsiz analiz reddi, maskeleme, Anthropic adaptörünün araçsız yapılandırılmış istek göndermesi, ret/kesilme/bağlantı hatası eşlemesi |
| tsc, ESLint, pnpm audit | Temiz |
| Vitest | **56 geçti** (`AIAssistant.test`: takma ad çevirisi, engel sırası, sonuç görünümü, başarısız analiz) |
| Playwright e2e | **15/15 geçti** (Ayarlar → Yapay zekâ: AI kapalı, anahtar alanı parola türünde) |
| Vite build | Başarılı |
| Gerçek Anthropic API çağrısı | **Yapılmadı** (kullanıcı anahtarı ve onayı gerekiyor) |

## Phase 3 sonuçları (2026-12-10)
| Kontrol | Sonuç |
|---|---|
| ruff, ruff format, mypy --strict (90 dosya), bandit, pip-audit | Temiz |
| tsc, ESLint, pnpm audit | Temiz |
| Vitest | **52 geçti** (`AuditCenter.test`: kanıt biçimleme, filtre, çalıştırma, yetersiz veri, karar kaydı; `Recommendations.test`: hesaplar arası liste ve filtre, bütçe temposu, para birimi uyumsuzluğu; `ClientForm.test`: hesap bağı ve çalışma saatleri) |
| Playwright e2e | **15/15 geçti** (denetim, öneri ve bütçe sayfaları veri yokken sayı göstermez) |
| cargo test, clippy -D warnings | Temiz |
| Vite build | Başarılı (JS 951 KB / gzip 288 KB) |
| pytest | **142 geçti**, 2 atlandı (yalnız Windows); `test_audit.py`: sözlük, puanlama, kural kaydı, tam denetim, dönüşüm getiren terim koruması, kararların korunması, verisiz denetim reddi, harcama sıçraması, ayar/gösterim payı/cihaz/saat/konum kuralları, eski senkronizasyonda yeni kuralların atlanması, hesap–müşteri bağı, hesaplar arası öneri listesi, bütçe temposu ve farklı para biriminde karşılaştırma yapılmaması; `test_sync.py`: yeni akışların saklanması/toplanması, yükseltme sonrası tam pencere |

## Phase 2 ara sonuçları (2026-12-10, 6. adım sonrası)
| Kontrol | Sonuç |
|---|---|
| ruff, mypy --strict (70 dosya), bandit, pip-audit, pnpm audit | Temiz |
| pytest | **126 geçti**, 2 atlandı (yalnız Windows) |
| tsc, ESLint | Temiz |
| Vitest | **43 geçti** |
| Playwright e2e | **13/13 geçti** |
| Vite build | Başarılı (JS 898 KB / gzip 272 KB) |
| Windows CI (a6f87f8) | Backend testleri (gerçek Credential Manager dahil), sidecar ve Rust testleri geçti |

## Gerçek API bilgileri olmadan tamamlanamayan testler
- Google OAuth akışı, hesap keşfi, GAQL raporlama, senkronizasyon (Phase 2) — developer token (≥ Explorer), OAuth istemcisi ve en az bir test hesabı gerekir.
- `validate_only` mutasyon ön doğrulaması (Phase 5) — test hesabı gerekir.
- GBP API (Phase 6) — Google erişim onayı gerekir.
- GA4 Admin/Data ve Tag Manager çağrıları (Phase 6) — sahte Google ile test edildi; gerçek mülk ve kapsayıcı ile doğrulanmadı.
- Mock veriler yalnızca `tests/` altında; üretim veritabanına yazılmaz.

## Henüz yapılmamış doğrulamalar
- Windows'ta derleme, installer ve Credential Manager testi: `.github/workflows/ci.yml` → `windows-build` işi veya `scripts/build-windows.ps1` ile çalıştırılmalı.
- 30 hesaplık gerçekçi senkronizasyon yük testi: Phase 2 sonunda (sentetik GAQL yanıtlarıyla) + gerçek test hesabıyla.
