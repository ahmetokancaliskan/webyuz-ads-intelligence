# WebYüz Ads Intelligence

Birden fazla bağımsız Google hesabı üzerinden yönetilen Google Ads hesaplarını tek bir Windows masaüstü uygulamasından
izlemek, denetlemek ve (onaylı olarak) optimize etmek için geliştirilen yapay zekâ destekli yönetim ve denetim uygulaması.

> **Durum: 0.1.0 — Phase 1 (masaüstü temeli).** Google hesabı bağlama ve gerçek reklam verisi Phase 2 ile gelir.
> Henüz çalışmayan modüller uygulamada faz numarasıyla işaretlidir ve veri göstermez. Ayrıntı: [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Şu an çalışanlar
- Windows masaüstü kabuğu (Tauri 2) + paketlenmiş Python backend (son kullanıcı Python/Node kurmaz)
- Müşteri profilleri: sektör, hedef bölgeler, bütçe, ölçüm kimlikleri, etiketler, Türkçe karakter duyarsız arama
- Google API kimlik bilgilerini Windows Kimlik Bilgileri Yöneticisi'nde saklama (uygulama veritabanına yazılmaz)
- Ayarlar (dil, tema, tablo yoğunluğu, çalışma modu — yalnızca Denetim modu açık), yedekleme/geri yükleme, bütünlük kontrolü, yerel işlem kaydı
- Komut paleti (`Ctrl+K`), klavye kısayolları (`?`), açık/koyu tema, Türkçe/İngilizce arayüz

## Depo yapısı
```
apps/desktop/            Tauri 2 + React 19 + TypeScript + Tailwind 4
  src/                   arayüz (sayfalar, bileşenler, i18n, Zod şemaları)
  src-tauri/             Rust kabuğu (sidecar yönetimi, IPC, tray)
  e2e/                   Playwright uçtan uca testleri
backend/                 Python 3.13 + FastAPI + SQLAlchemy + Alembic (sidecar)
scripts/                 sidecar derleme, Windows derleme, geliştirme betikleri
.github/workflows/ci.yml Linux kontrolleri + Windows installer derlemesi
```

## Geliştirme
Gereksinimler (yalnızca geliştirici): Python 3.13 + [uv](https://docs.astral.sh/uv/), Node 22 + pnpm 10, Rust stable, (Windows) WebView2.

```bash
# Tarayıcıda hızlı geliştirme (backend + vite, geçici veri klasörü)
./scripts/dev.sh                                   # http://127.0.0.1:1420

# Masaüstü uygulaması (önce sidecar derlenir)
cd backend && uv sync && uv run python ../scripts/build_sidecar.py
cd ../apps/desktop && pnpm install && pnpm tauri dev
```

### Windows installer
```powershell
.\scripts\build-windows.ps1     # NSIS (.exe) ve MSI üretir, imzasız
```
veya GitHub Actions'ta `ci` iş akışının `windows-build` işi (artifact olarak installer).

## Kalite kapısı
Bkz. [CLAUDE.md](CLAUDE.md) ve [TESTING.md](TESTING.md). Phase 1: 62 pytest, 25 vitest, 6 Playwright, 3 cargo testi — tümü geçiyor.

## Dokümanlar
[ARCHITECTURE](ARCHITECTURE.md) · [ROADMAP](ROADMAP.md) · [PROJECT_STATUS](PROJECT_STATUS.md) · [DATABASE_SCHEMA](DATABASE_SCHEMA.md) ·
[GOOGLE_ADS_API_SETUP](GOOGLE_ADS_API_SETUP.md) · [API_CAPABILITY_MATRIX](API_CAPABILITY_MATRIX.md) · [AUDIT_RULES](AUDIT_RULES.md) ·
[SECURITY](SECURITY.md) · [TESTING](TESTING.md) · [DECISIONS](DECISIONS.md) · [CHANGELOG](CHANGELOG.md) ·
[Kullanım kılavuzu](docs/KULLANIM_KILAVUZU.md)

© WebYüz Dijital
