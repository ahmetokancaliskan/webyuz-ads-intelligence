# Test stratejisi ve sonuçlar

## Katmanlar
| Katman | Araç | Konum | Ne doğrular |
|---|---|---|---|
| Backend unit + API | pytest, FastAPI TestClient | `backend/tests` | Auth (token/Host/Origin/CORS), ayarlar, kasa (fail-closed, sızıntı yok), müşteri CRUD + Türkçe arama, doğrulama, yedek/geri yükleme, migration up/down, pragma'lar |
| Backend süreç entegrasyonu | pytest (`-m integration`) | `test_integration_process.py` | Gerçek süreç: stdin token, ready satırı, kimlik doğrulama, production'da docs kapalı, logda token yok, stdin EOF'ta kapanma |
| Windows kasası | pytest (yalnız Windows) | `test_windows_vault.py` | Gerçek Windows Credential Manager okuma/yazma/silme |
| Performans tabanı | pytest | `test_performance.py` | 1000 müşteride liste ve arama süresi (regresyon tavanı) |
| Frontend unit | Vitest + Testing Library | `apps/desktop/src/**/*.test.ts(x)` | Tutar ayrıştırma (TR biçimleri), API istemcisi (token, Zod reddi, hata eşleme, URL kodlama), modül kaydı (18 menü), form payload, planlanan sayfa sayı göstermez |
| Uçtan uca | Playwright (sistem Chrome) | `apps/desktop/e2e` | Gerçek backend + arayüz: genel bakışta uydurma metrik yok, müşteri oluşturma + aksan duyarsız arama, sunucu doğrulama hatası, komut paleti, Denetim modu kilidi, kimlik bilgisi alanları, yedek + bütünlük |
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
| mypy --strict (44 dosya) | Temiz |
| pytest | **62 geçti**, 0 hata; kapsam **%88** (migration'lar hariç) |
| bandit | 0 bulgu (2 yanlış pozitif gerekçeyle `nosec`: kimlik bilgisi *slot adları*) |
| pip-audit | Bilinen açık yok |
| tsc (strict, noUncheckedIndexedAccess) | Temiz |
| ESLint (typescript-eslint strict + react-hooks) | Temiz |
| Vitest | **25 geçti** |
| pnpm audit | Bilinen açık yok |
| Playwright e2e | **6/6 geçti** |
| cargo test | **3 geçti** |
| cargo clippy -D warnings | Temiz |
| Vite production build | Başarılı (JS 816 KB / gzip 252 KB, CSS 31 KB) |
| PyInstaller sidecar (Linux) | 35,9 MB; hazır olma süresi **1,64 sn**; stdin kapanınca 0,57 sn'de kapanış |
| Gerçek Tauri uygulaması (Linux, Xvfb) | Sidecar başlatıldı, webview 5 API çağrısını token ile yaptı (hepsi 200), uygulama kapanınca backend süreci kalmadı |

### Ölçülen performans (gerçek ölçüm, regresyon tabanı — pazarlama iddiası değildir)
- 1000 müşteri profili: ilk 100'ün listesi **33,5 ms**, Türkçe katlanmış arama **11,4 ms** (TestClient, aynı süreç, Linux konteyner).
- Bu değerler düşük/orta seviye Windows donanımı için kanıt değildir; Windows ölçümü Phase 1 kabulünde ve Phase 7'de tekrarlanacaktır.

## Gerçek API bilgileri olmadan tamamlanamayan testler
- Google OAuth akışı, hesap keşfi, GAQL raporlama, senkronizasyon (Phase 2) — developer token (≥ Explorer), OAuth istemcisi ve en az bir test hesabı gerekir.
- `validate_only` mutasyon ön doğrulaması (Phase 5) — test hesabı gerekir.
- GBP API (Phase 6) — Google erişim onayı gerekir.
- Mock veriler yalnızca `tests/` altında; üretim veritabanına yazılmaz.

## Henüz yapılmamış doğrulamalar
- Windows'ta derleme, installer ve Credential Manager testi: `.github/workflows/ci.yml` → `windows-build` işi veya `scripts/build-windows.ps1` ile çalıştırılmalı.
- 30 hesaplık gerçekçi senkronizasyon yük testi: Phase 2 sonunda (sentetik GAQL yanıtlarıyla) + gerçek test hesabıyla.
