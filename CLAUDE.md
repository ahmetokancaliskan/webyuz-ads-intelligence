# CLAUDE.md — WebYüz Ads Intelligence kalıcı geliştirme kuralları

Bu dosya, bu depoda çalışan her geliştiricinin (insan veya yapay zekâ) uyması gereken kuralları tanımlar.
Ürün tanımı ve fazlar: `ROADMAP.md`. Mimari: `ARCHITECTURE.md`. Güncel durum: `PROJECT_STATUS.md`.

## Mutlak kurallar
1. **Çalışmayan özelliği çalışıyor gibi gösterme.** Henüz geliştirilmeyen modül `apps/desktop/src/lib/modules.ts`
   içinde `status: "planned"` ve `phase` ile işaretlenir; UI bu modüllerde veri, sıfır veya örnek sayı göstermez.
2. **Uydurma API / metrik yok.** Google API'lerine ait her servis, alan ve metrik `API_CAPABILITY_MATRIX.md`
   içinde resmi kaynağıyla listelenmeden kullanılmaz. Doğrulanmamış satırlar "Doğrulanacak" olarak kalır.
3. **Gerçek Google Ads hesabında izinsiz değişiklik yok.** Varsayılan mod Denetim (salt okuma). Mutasyon kodu
   yalnızca Phase 5'te, onay akışı + `validate_only` ön doğrulama + anlık durum kontrolü ile eklenir.
4. **Sırlar yalnızca OS kasasında.** Token, refresh token, developer token, AI anahtarları:
   `webyuz_backend.vault` → Windows Credential Manager. Veritabanında yalnızca `secret_refs` (işaretçi) tutulur.
   Loglara, hata mesajlarına, API yanıtlarına, Git'e asla yazılmaz. `.env` commit edilmez.
5. **Mock veri yalnızca test ve geliştirmede.** Üretim veritabanına test verisi yazılmaz; fixture'lar `tests/` altında kalır.
6. **Kritik hata varken sonraki faza geçilmez.** Her faz sonunda aşağıdaki kontrollerin tamamı yeşil olmalıdır.
7. **Para birimleri toplanmaz.** Tutarlar `*_micros` (int) + ISO-4217 kodu ile tutulur; farklı para birimleri ayrı gösterilir.
8. **AI doğrudan mutasyon yapamaz.** AI çıktısı yalnızca öneri üretir; uygulama insan onayından geçer.

## Kalite kapısı (her değişiklikte)
```
# backend
cd backend && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
uv run bandit -q -r src && uv run pip-audit
# frontend
cd apps/desktop && pnpm typecheck && pnpm lint && pnpm test && pnpm build && pnpm audit --prod
# desktop shell
cd apps/desktop/src-tauri && cargo test && cargo clippy --all-targets -- -D warnings
```
Ayrıntı ve kayıtlı sonuçlar: `TESTING.md`.

## Kod düzeni
- Backend: `api/routes` (ince) → `services` (iş kuralları) → `repositories` (SQLAlchemy, taşınabilir SQL) → `db`.
  Route içinde SQL yazılmaz. SQLite'a özgü her şey `db/engine.py` ve `db/maintenance.py` içinde kalır.
- Şema değişikliği = yeni Alembic migration (`db/migrate.py: revision()`), elle yazılan downgrade dahil. Yayınlanmış migration düzenlenmez.
- Frontend: tüm backend yanıtları `lib/schemas.ts` (Zod) ile doğrulanır. `dangerouslySetInnerHTML` yasak (ESLint).
  Metinler `i18n/tr.ts` (kaynak) + `i18n/en.ts`; bileşenlerde sabit Türkçe metin yazılmaz.
- Tasarım: `ARCHITECTURE.md §UI` token'ları. Gradient, emoji, büyük kart, aşırı yuvarlatma, dekoratif animasyon yok.
- Türkçe metin karşılaştırma ve arama için `webyuz_backend.text` (`tr_lower`, `search_key`) kullanılır; `str.lower()` kullanılmaz.

## Güvenlik değişiklikleri
`SECURITY.md` tehdit modelini etkileyen her değişiklik (yeni IPC komutu, yeni Tauri izni, CSP, yeni dış servis,
yeni sır türü) `DECISIONS.md`'ye kayıt ve `SECURITY.md` güncellemesi gerektirir. Kullanıcı onayı gereken konular:
gerçek hesap erişimi, ücretli API çağrıları, reklam hesabı değişiklikleri, güvenlik açısından kritik kararlar.

## Dokümanlar
Her faz sonunda `PROJECT_STATUS.md`, `CHANGELOG.md`, `TESTING.md` güncellenir; mimari kararlar `DECISIONS.md`'ye ADR olarak eklenir.
