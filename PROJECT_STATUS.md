# Proje durumu

Son güncelleme: 2026-12-10 · Sürüm 0.1.0+ · Aktif faz: **Phase 2 (1–7. adımlar tamam; canlı doğrulama bekliyor)**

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

## Devam eden (Phase 2 kalan)
- Adım 8: GAQL sorgularının gerçek test hesabıyla canlı doğrulaması (kullanıcının API bilgilerini girmesini bekliyor).

## Bekleyen (sıradaki)
- Phase 3: denetim kural motoru.

## Dış bağımlılıklar nedeniyle bloke / doğrulanmamış
| Konu | Neden | Gereken |
|---|---|---|
| Windows installer (.exe/.msi) ve Windows'ta çalıştırma | Geliştirme ortamı Linux; PyInstaller çapraz derleme yapmaz | GitHub Actions `windows-build` işi (özel depoda çalışıyor) |
| Gerçek Windows Credential Manager testi | Aynı neden | Windows CI / yerel çalıştırma |
| Phase 2 canlı testleri | API bilgileri yok | Developer token (≥ Explorer), Desktop OAuth istemcisi, test hesabı |
| OAuth yayın durumu kararı | Kullanıcı kararı | Testing (7 gün) vs In production doğrulanmamış (önerilen) |
| Kod imzalama | Ücretli sertifika | Phase 7'de karar |

## Riskler
| Risk | Etki | Azaltma |
|---|---|---|
| Explorer seviyesinde 2.880 op/gün sınırı | 30 hesapta sık tarama limite takılabilir | Incremental sync, SearchStream, operasyon bütçeli zamanlayıcı, gerekirse Basic başvurusu |
| PyInstaller onefile başlangıç süresi / antivirüs yanlış pozitifleri | Açılış gecikmesi, SmartScreen | Windows'ta ölçüm; gerekirse onedir + kod imzalama |
| Arama terimi gizlilik eşikleri | Eksik veri | "Paylaşılmadı" oranını açıkça göster (ST-010) |
| typescript-eslint TS 7'yi desteklemiyor | Araç zinciri geride | TS 6.0'da sabit (ADR-008) |
| Tek bakımcı + iki dilli kod tabanı | Bakım yükü | Katı kalite kapısı, CLAUDE.md kuralları |
