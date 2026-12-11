# Google Ads API kurulumu

Bu rehber, WebYüz Ads Intelligence'ın Google hesaplarınıza bağlanabilmesi için gereken **tek seferlik** hazırlığı anlatır.
Uygulama hiçbir Google sırrı içermez; bilgileri kendi Google Cloud projenizden alırsınız (gerekçe: DECISIONS.md ADR-004).
Girilen değerler Windows Kimlik Bilgileri Yöneticisi'nde saklanır, uygulama veritabanına yazılmaz.

Durum: Phase 1'de bilgileri güvenle kaydetme hazır. Google hesabı bağlama (OAuth) Phase 2'de etkinleşir.

## 1. Gerekenler — özet
| Gereksinim | Nereden | Ücret |
|---|---|---|
| Google Cloud projesi | console.cloud.google.com | Ücretsiz |
| Google Ads API'nin etkinleştirilmesi | Cloud Console → APIs & Services | Ücretsiz |
| OAuth istemcisi, türü **Desktop app** | Cloud Console → Google Auth Platform → Clients | Ücretsiz |
| Developer token | Bir Google Ads **yönetici (MCC)** hesabının API Center sayfası | Ücretsiz |
| Developer token erişim seviyesi en az **Explorer** | Cloud Console → Google Ads API Overview sayfasından başvuru | Ücretsiz |

> Developer token yalnızca bir MCC hesabında oluşturulabilir. Hesaplarınızı MCC altında yönetmek **zorunlu değildir**: token bir kez alınır,
> uygulama her Google hesabınızın doğrudan eriştiği Ads hesaplarını ayrıca keşfeder. MCC kullanıyorsanız alt hesaplar da keşfedilir.

## 2. Developer token erişim seviyeleri (doğrulandı: 2026-12-10)
| Seviye | Erişim | Günlük operasyon limiti |
|---|---|---|
| Test | Yalnız test hesapları | 15.000 |
| **Explorer** | Test + gerçek hesaplar | Gerçek hesaplar için **2.880**, test için 15.000 |
| Basic | Test + gerçek | 15.000 |
| Standard | Test + gerçek | Sınırsız |

Explorer seviyesinde kısıtlı alanlar: hesap oluşturma/bağlama, kullanıcı yönetimi, planlama servisleri (Keyword Planner vb.), faturalama, multi-party approval.
Bu uygulamanın Phase 2–3 ihtiyaçları (okuma, raporlama) Explorer ile karşılanır. 2.880 operasyon/gün sınırı senkronizasyon zamanlayıcısında
bütçe olarak kullanılır; 30 hesapta saatlik tarama bu sınırı zorlayabileceği için varsayılan tarama sıklığı ölçümle belirlenecektir.
Kaynak: https://developers.google.com/google-ads/api/docs/api-policy/access-levels

## 3. OAuth istemcisi (Desktop app)
1. Cloud Console → Google Auth Platform → **Branding**: uygulama adı (ör. "WebYüz Ads Intelligence"), destek e-postası.
2. **Audience**: User type = External (Workspace kullanmıyorsanız).
3. **Data access**: kapsamlar → `https://www.googleapis.com/auth/adwords`, `openid`, `email`.
4. **Clients** → Create client → Application type: **Desktop app** → oluşan *Client ID* ve *Client secret*'ı uygulamada
   **Ayarlar → Google API** ekranına yapıştırın.

Neden Desktop app? Google, masaüstü uygulamaları için sistem tarayıcısı + loopback yönlendirme (`http://127.0.0.1:<port>`) + PKCE akışını önerir;
özel URI şemaları ve kopyala-yapıştır (OOB) akışı artık desteklenmez. Masaüstü istemcinin "secret"ı Google tarafından gizli kabul edilmez —
bu yüzden güvenlik PKCE ve yerel kasaya dayanır, secret'ın gizliliğine değil.

## 4. Yayın durumu: Testing mi, In production mı? (karar gerekli)
Doğrulanmış bilgi (Google Cloud yardım sayfası, 2026-12-10):
- **Testing**: en fazla 100 test kullanıcısı; test kullanıcılarının yetkileri ve **refresh token'ları 7 gün sonra sona erer**
  (yalnızca temel profil kapsamı isteyen uygulamalar hariç — `adwords` bu istisnaya girmez). Sonuç: her hafta tüm Google hesaplarını yeniden bağlamak gerekir.
- **In production (doğrulanmamış)**: refresh token'lar 7 günde sona ermez. Onaylanmamış kapsam isteniyorsa giriş sırasında
  "Google bu uygulamayı doğrulamadı" uyarısı görünür ve projenin **ömür boyu 100 yeni kullanıcı** sınırı vardır (sıfırlanamaz).
- **In production (doğrulanmış)**: uyarı ve kullanıcı sınırı yok; Google'ın uygulama doğrulama süreci gerekir (gizlilik politikası, alan adı doğrulaması,
  hassas kapsamlar için inceleme).

Öneri (tek ajans, 10–30 Google hesabı): **In production, doğrulanmamış** ile başlamak. Her Google hesabı bir "kullanıcı" sayılır; 100 sınırı bu ölçekte yeterlidir.
Ürün SaaS'a dönüşürse merkezi, doğrulanmış bir OAuth uygulamasına geçilir. `adwords` kapsamının Google'ın hassas/kısıtlı sınıflandırması Phase 2'de doğrulanacaktır.
Kaynak: https://support.google.com/cloud/answer/15549945

## 5. Bağlantı akışı (Phase 2)
1. "Google hesabı bağla" → uygulama 127.0.0.1 üzerinde tek kullanımlık, rastgele portlu bir dinleyici açar.
2. Sistem tarayıcısı Google giriş sayfasını açar (şifre uygulamaya hiç girilmez, saklanmaz).
3. Google, yetki kodunu loopback adrese yönlendirir; uygulama PKCE doğrulayıcısı ile token'a çevirir.
4. Refresh token Credential Manager'a yazılır; Google hesabının `sub` kimliği ile mükerrer bağlantı engellenir.
5. Erişilebilir Ads hesapları keşfedilir (`ListAccessibleCustomers`, MCC için `customer_client`).
Bağlantıyı kaldırmak token'ı Google'da da iptal eder (`oauth2.googleapis.com/revoke`).

## 5a. İsteğe bağlı: GA4 ve Tag Manager okuma izni (Phase 6, ADR-024)
Web Sitesi Denetimi'nin GA4 ve Tag Manager bölümü için gerekir; Google Ads bağlantısı bundan etkilenmez.
1. Cloud projesinde şu API'leri etkinleştirin: **Google Analytics Admin API**, **Google Analytics Data API**, **Tag Manager API**.
2. Google Auth Platform → **Data access**: `https://www.googleapis.com/auth/analytics.readonly` ve
   `https://www.googleapis.com/auth/tagmanager.readonly` kapsamlarını ekleyin (yalnızca okuma).
3. Uygulamada **Google Hesapları** → ilgili bağlantıda **Analytics ve Tag Manager erişimi ekle**. Tarayıcıda aynı Google hesabını seçin;
   başka hesap seçilirse hiçbir şey kaydedilmez. Google'ın onay ekranında kutulardan birini kaldırırsanız o izin verilmez ve uygulama bunu gösterir.
4. Müşteri kartına GA4 mülk kimliğini (yalnızca rakam) ve GTM kapsayıcı kimliğini (GTM-XXXX) girin.

Kotalar: Tag Manager API proje başına saniyede 0,25 istek ve günde 10.000 istekle sınırlıdır; uygulama istekler arasında 4 sn bekler
ve bulduğu kapsayıcı yolunu sonraki denetimlerde yeniden kullanır. GA4 Data API kotası mülk başına günlük/saatlik token'dır;
bir denetim 1 rapor isteği gönderir.

## 6. Sık karşılaşılan durumlar
| Durum | Anlamı | Uygulamadaki karşılığı |
|---|---|---|
| `invalid_grant` | Refresh token iptal edildi / süresi doldu (ör. Testing modunda 7 gün) | Bağlantı "yeniden yetkilendirme gerekli" olur, bildirim çıkar |
| `DEVELOPER_TOKEN_NOT_APPROVED` | Token yalnızca Test seviyesinde | Kurulum sihirbazı Explorer başvurusunu önerir |
| `USER_PERMISSION_DENIED` | Bu Google hesabının o Ads hesabına erişimi yok veya login-customer-id yanlış | Hesap erişim yolu yeniden keşfedilir |
| `RESOURCE_EXHAUSTED` | Günlük operasyon limiti / hız sınırı | Senkronizasyon ertelenir, üstel geri çekilme |

## 7. Kod imzalama (Windows installer)
İmzasız `.exe`/`.msi` dosyaları Windows SmartScreen'de "Windows bilgisayarınızı korudu" uyarısı gösterir. Seçenekler:
- **OV/EV kod imzalama sertifikası** (sertifika otoritesinden, yıllık ücretli; EV daha hızlı SmartScreen itibarı sağlar, donanım anahtarı/HSM gerektirir).
- **Azure Trusted Signing / Artifact Signing** gibi bulut imzalama hizmetleri (aylık ücretli; uygunluk koşulları ülkeye göre değişir — satın almadan önce doğrulayın).
Tauri yapılandırmasında `bundle.windows.certificateThumbprint` veya `signCommand` ile bağlanır. Sertifika satın alımı kullanıcı kararıdır (ücretli) — Phase 7.
