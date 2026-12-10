# Değişiklik günlüğü

Biçim: [Keep a Changelog](https://keepachangelog.com/tr/1.1.0/), sürümleme: SemVer.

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
