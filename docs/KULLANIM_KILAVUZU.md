# WebYüz Ads Intelligence — Kullanım kılavuzu

Sürüm 0.1 · Windows 10/11 · Son güncelleme: 2026-12-11

Bu kılavuz uygulamayı kullanan kişi içindir. Geliştirme ayrıntıları `README.md`, `ARCHITECTURE.md` ve `TESTING.md` dosyalarındadır.

## 1. Uygulama ne yapar, ne yapmaz
- Birden fazla Google hesabına bağlı Google Ads hesaplarını **yerel bilgisayarda** toplar, raporlar ve kurallarla denetler.
- Varsayılan çalışma modu **Denetim modu**dur: reklam hesaplarında hiçbir değişiklik yapılmaz.
- Değişiklik yalnızca **Asistan modunda**, her biri için ayrı onayınızla ve yalnızca dört geri alınabilir işlemle yapılır: anahtar kelime duraklatma/etkinleştirme, kampanya negatif anahtar kelimesi ekleme/kaldırma.
- Google kullanıcı adı ve şifreniz hiçbir zaman istenmez ve saklanmaz. Erişim anahtarları yalnızca **Windows Credential Manager**'da tutulur.
- Menüde "Planlandı" etiketiyle görünen modüller (ör. Business Profile) henüz çalışmaz ve veri göstermez.

## 2. Kurulum
1. GitHub Actions'taki `webyuz-ads-intelligence-windows-unsigned` paketinden `.exe` (NSIS) veya `.msi` kurulum dosyasını indirin.
2. Kurulum dosyası şu an **imzasızdır**. Windows "Bilgisayarınız korundu" uyarısı gösterirse **Ek bilgi → Yine de çalıştır**'ı seçin.
3. İlk açılışta yerel veri servisi birkaç saniyede başlar ("Yerel servis başlatılıyor…").

Veriler `%APPDATA%\com.webyuz.adsintelligence\` klasöründedir:

| Klasör / dosya | İçerik |
|---|---|
| `webyuz.db` | Yerel veritabanı (müşteriler, eşitlenmiş Google Ads verisi, denetimler) |
| `backups\` | Yedekler (şifresiz, sır içermez) |
| `reports\` | Oluşturulan PDF/Excel/CSV raporları |
| `logs\` | Uygulama günlükleri (token ve anahtar yazılmaz) |
| `recovery\` | Açılışta hasarlı bulunan veritabanı dosyaları (silinmez) |

## 3. İlk ayarlar (bir kez)
Uygulama kendi Google Cloud projenizle çalışır. Adımlar `GOOGLE_ADS_API_SETUP.md` dosyasında ayrıntılıdır; özetle:
1. Google Cloud'da bir proje açın, **Google Ads API**'yi etkinleştirin.
2. **OAuth istemcisi** oluşturun (tür: *Desktop app*).
3. Google Ads yönetici hesabınızdan **Developer token** alın (en az *Explorer* erişimi).
4. Uygulamada **Ayarlar → Google API** sekmesine istemci kimliği, istemci gizli anahtarı ve developer token'ı girin. Bu bilgiler yalnızca Windows Credential Manager'a yazılır. Hiçbir zaman sohbet, e-posta veya dosya ile paylaşmayın.

## 4. Google hesabı bağlama
1. **Google Hesapları → Google hesabı bağla**. Tarayıcıda Google giriş sayfası açılır; girişi ve izni orada siz yaparsınız.
2. İzin verildikten sonra uygulama erişebildiğiniz reklam hesaplarını ve MCC (yönetici hesap) ağacını bulur.
3. Birden fazla Google hesabı bağlayabilirsiniz; aynı reklam hesabına farklı yollardan erişim tek kayıtta birleştirilir.
4. "Yeniden yetkilendirme gerekiyor" bildirimi görürseniz aynı karttan yeniden yetki verin.
5. İsteğe bağlı: **Analytics ve Tag Manager erişimi ekle** düğmesi GA4 ve GTM için salt okuma izni ister (önce Cloud projenizde Analytics Admin, Analytics Data ve Tag Manager API'lerini açın).

## 5. Günlük kullanım
- **Müşteriler:** Müşteri kartı açın; Google Ads hesabını, web sitesini, sektörü, hedef şehir ve çalışma saatlerini girin. Sektör, denetim ve yapay zekâ önerilerini etkiler.
- **Eşitleme:** Hesap verisi Google'dan yalnızca okunur. Günlük API işlem bütçesi ve otomatik eşitleme (varsayılan kapalı) Ayarlar → Google API sekmesindedir; bütçe dolunca yeni eşitleme başlamaz.
- **Genel Bakış, Kampanyalar, Anahtar Kelimeler, Arama Terimleri, Reklamlar, Dönüşümler:** Eşitlenmiş veriden raporlar. Farklı para birimleri hiçbir zaman toplanmaz. Seçilen tarihlerin bir kısmı eşitlenmemişse sayfa bunu "eksik kapsam" olarak belirtir.
- **Denetim Merkezi:** Kurallarla hesap denetimi (Google'a istek göndermez). Bulguları kabul edebilir, reddedebilir veya erteleyebilirsiniz; kararınız sonraki denetimlerde korunur.
- **Optimizasyon Önerileri / Bütçe Analizi:** Tüm hesapların bulguları ve bütçe kullanımı.
- **Yapay Zekâ Analizi:** Varsayılan kapalıdır. Açmak için Ayarlar → Yapay zekâ'da kendi Anthropic API anahtarınızı girin ve aylık harcama sınırı belirleyin. Gönderilecek veri ve en kötü durum maliyeti istekten önce gösterilir. Yapay zekâ yalnızca öneri üretir, hesapta değişiklik yapamaz.
- **Web Sitesi Denetimi:** Müşterinin sitesini ve reklamların açılış sayfalarını okur (en fazla 30 istek; yerel ağ adresleri engellenir). İsteğe bağlı PageSpeed ve GA4/GTM kontrolleri aynı ekrandadır.
- **Click Fraud:** Google'ın geçersiz saydığı (ve ücretlendirmediği) tıklamaların oranı, kampanya ve gün kırılımı, dikkat gerektiren sinyaller. Yüksek oran, reklamın düşük kaliteli trafiğe açık olduğunu gösterir; faturalanan tıklamaların sahte olduğunu kanıtlamaz. Google tıklayanların IP adresini vermez; uygulama IP engellemez, yalnızca kampanya türünün IP hariç tutmayı hangi düzeyde desteklediğini gösterir.
- **Raporlar:** Müşteri, tarih aralığı, dil (TR/EN) ve biçim (PDF, Excel, CSV) seçip **Raporu oluştur**. Dosyalar bu bilgisayarda saklanır, müşteri başına en yeni 50 rapor tutulur.
- **Bildirimler:** Yetki, eşitleme hatası, API bütçesi ve veritabanı kurtarma uyarıları. Sorun giderilince bildirim kendiliğinden kaybolur.

## 6. Hesapta değişiklik yapma (Asistan modu)
1. **Ayarlar → Genel → Çalışma modu** bölümünden Asistan modunu açın (onay penceresi çıkar).
2. Denetim Merkezi'nde veya Önerilerde **Değişiklik taslağı oluştur**'a basın.
3. Taslak önce Google'ın ön doğrulamasından (`validate_only`) geçer; hesap durumu o anda yeniden okunur.
4. **İşlem Geçmişi**'nde her değişikliği tek tek onaylayın. Uygulamadan hemen önce durum bir kez daha kontrol edilir.
5. Uygulanan değişikliği aynı ekrandan **geri alabilirsiniz**. Sonucu bilinmeyen bir işlem otomatik olarak tekrarlanmaz; Google Ads arayüzünden kontrol edin.

Sınırlar: dönüşüm getiren arama terimi negatiflenemez, 24 saatte en fazla 10 duraklatma, MCC hesaplarında değişiklik yok.

### Otopilot (isteğe bağlı)
**Ayarlar → Genel**'de çalışma modunu **Otopilot** yapın (onay penceresi çıkar), sonra Otopilot bölümünde izin verdiğiniz kuralları, hesapları ve günlük sınırı seçin. Hiçbiri seçilmezse otopilot hiçbir şey yapmaz. Otopilot yalnızca seçtiğiniz kurallara uyan arama terimlerini **tam eşleme negatif** olarak ekler; bütçe, teklif, hedefleme, dönüşüm hedefi ve anahtar kelime durumuna dokunmaz. Bölüm, "şu an uygulanabilecek" terimleri hiçbir şey yapmadan gösterir. Değişiklikler İşlem Geçmişi'nde "Otopilot" etiketiyle görünür ve geri alınabilir; geri aldığınızı tekrar yapmaz. Google bir değişikliği reddederse otopilot o hesapta durur ve bildirim gösterir.

### Meta Ads (salt okuma)
Uygulama Meta reklam hesaplarınızı yalnızca okur, hiçbir şeyi değiştirmez. Bir kez kurulum:
1. [Meta for Developers](https://developers.facebook.com/)'da kendi işletme uygulamanızı oluşturun ve Marketing API ürününü ekleyin.
2. Business Manager → Kullanıcılar → **Sistem kullanıcıları**'nda bir sistem kullanıcısı oluşturun, okumak istediğiniz reklam hesaplarını ona atayın.
3. Bu sistem kullanıcısı için yalnızca **ads_read** iznini seçerek süresi dolmayan bir erişim anahtarı oluşturun.
4. Anahtarı **Ayarlar → Meta Ads**'e yapıştırıp kaydedin ve **Doğrula**'ya basın. Anahtar Windows Credential Manager'da saklanır; sohbette veya başka yerde paylaşmayın.

Sonra **Meta Ads** sayfasında **Hesapları bul**'a basın, hesabın satırındaki düğmeyle son 7/30/90 günün verisini alın. Harcama her hesabın kendi para biriminde gösterilir. **Ayarlar → Genel**'de otomatik senkronizasyon açıksa Meta hesaplarının son 30 günü de aynı aralıkla kendiliğinden alınır. Sayfanın altındaki **Sinyaller** bölümü durmuş teslimat, tıklamasız harcama, düşük tıklama oranı gibi durumları gösterir. Hesabı bir müşteriye bağlarsanız o müşterinin raporuna Meta bölümü eklenir. Meta dönüşümleri henüz okunmuyor. Uygulamanızda "Uygulama Gizli Anahtarı Gerektir" ayarı açıksa bağlantı reddedilir.

### Canlı doğrulama
Bilgilerinizi ilk girdiğinizde **Ayarlar → Canlı doğrulama**'yı açın. Google Ads hesabınızı seçip **Doğrulamayı çalıştır**'a basın: uygulamanın yaptığı her okuma dün için bir kez denenir (13 işlem kullanır) ve her satırda Google'ın yanıtı görünür. Meta için anahtar ve isterseniz bir hesap seçin. Hiçbir şey değiştirilmez ve kaydedilmez. Hatalı satır varsa **Raporu kopyala** ile metni alıp destek için paylaşın; müşteri kimlikleri son 4 hane dışında gizlidir, hesap adı ve anahtar içermez.

## 7. Yedekleme ve taşıma
- **Ayarlar → Veri ve yedekleme → Şimdi yedekle**. Uygulama ayrıca her sürüm yükseltmesinden ve geri yüklemeden önce kendiliğinden yedek alır.
- **Geri yükle:** Listeden bir yedek seçin; geri yükleme uygulamanın bir sonraki açılışında yapılır (önce mevcut veri yedeklenir).
- **Şifreli dışa aktar:** Bir yedeği en az 12 karakterlik bir parolayla şifreleyip `.wyzbak` dosyası olarak kaydeder. Parola saklanmaz; unutursanız dosya açılamaz.
- **Şifreli yedeği içe aktar:** `.wyzbak` dosyasını ve parolasını seçin. Dosya yedek listesine eklenir; kullanmak için ayrıca "Geri yükle"yi seçin.
- Google bağlantı anahtarları ve API anahtarları yedeklerde **yoktur**; başka bilgisayara taşıdıktan sonra Ayarlar → Google API'yi doldurup Google hesaplarını yeniden yetkilendirin.

## 8. Sorun giderme
| Durum | Ne olur / ne yapmalı |
|---|---|
| "Yerel servis yeniden başlatılıyor…" | Veri servisi beklenmedik şekilde kapandı; uygulama onu kendiliğinden yeniden başlatır (10 dakikada en fazla 3 kez). |
| "Yerel servis başlatılamadı" | **Yeniden dene**'ye basın. Sürerse `logs\` klasöründeki günlüğü destek için iletin. |
| "Sürüm güncellemesi geri alındı" | Yeni sürüm veritabanını yükseltemedi; yükseltme öncesi yedek geri konuldu, verileriniz korunuyor. Önceki sürümü kurun ve günlüğü iletin. |
| "Veritabanı hasarlıydı, yedekten geri yüklendi" | Disk/elektrik sorunu gibi bir nedenle dosya bozulmuş; en yeni sağlam yedek geri yüklendi. Eşitlemeyi yeniden çalıştırın. Hasarlı dosya `recovery\` klasöründe durur. |
| "Yeniden yetkilendirme gerekiyor" | Google erişimi sona erdi veya iptal edildi; Google Hesapları'ndan yeniden yetki verin. OAuth uygulamanız *Testing* durumundaysa bu her 7 günde bir olur. |
| Eşitleme "API bütçesi" nedeniyle başlamıyor | Son 24 saatte günlük işlem sınırına ulaşıldı; ertesi gün devam eder veya Ayarlar → Google API'den bütçeyi gözden geçirin. |
| Bir sayfada veri eksik veya eşitleme hata veriyor | Ayarlar → Canlı doğrulama ile hangi okumanın reddedildiğine bakın ve raporu destek için kopyalayın. |
| Web denetimi "özel veya yerel IP adresi engellendi" | Güvenlik gereği yerel ağdaki adresler denetlenmez. |

## 9. Kaldırma
Windows **Ayarlar → Uygulamalar**'dan kaldırın. Veri klasörü (`%APPDATA%\com.webyuz.adsintelligence\`) bilinçli olarak silinmez; tamamen temizlemek için klasörü elle silin ve Windows Credential Manager'daki `WebYuzAdsIntelligence` kayıtlarını kaldırın. Google tarafındaki erişimi kaldırmak için uygulamada bağlantıyı **Kaldır** ile silin (Google'da iptal edilir) veya Google hesabınızın "Üçüncü taraf erişimi" sayfasını kullanın.
