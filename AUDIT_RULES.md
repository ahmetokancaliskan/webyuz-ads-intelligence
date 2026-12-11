# Denetim kuralları

Durum: **Phase 3 — uygulanıyor.** Katalogda 95 kural tanımlıdır; motor (`backend/src/webyuz_backend/audit/`) ve **47 kural** çalışıyor (ST-008 Phase 4 sektör profilleriyle eklendi).
Kalan kurallar, henüz senkronize edilmeyen veri (öğeler, şehir/ilçe, ağ segmenti, negatif listeler, GA4, web sitesi) gerektirdiği için uygulanmadı ve
motor tarafından çalıştırılmaz; arayüzde bulgu ya da sıfır puan olarak görünmez.

## Uygulanan kurallar (Phase 3, ilk set)
| Kategori | Kurallar |
|---|---|
| KW | KW-001, KW-002, KW-004, KW-008, KW-009, KW-014 |
| ST | ST-001, ST-002, ST-003, ST-006, ST-007, ST-008, ST-009, ST-010 |
| CMP | CMP-001, CMP-002, CMP-004, CMP-005, CMP-007, CMP-008 |
| AD | AD-001, AD-002, AD-003, AD-004, AD-005, AD-006, AD-015, AD-016 |
| CNV | CNV-001, CNV-002, CNV-003, CNV-004, CNV-005 |
| BUD | BUD-001 … BUD-007 |
| DT (puanı BUD'a sayılır) | DT-001, DT-002, DT-003, DT-006 |
| LOC | LOC-001, LOC-005 |
| TEC | TEC-001 |

Uygulama notları:
- Kurallar `audit/rules/<kategori>.py` içinde `@rule(id, category=, requires=, version=)` ile kaydedilir (dosya başına kategori; katalogdaki
  "kural başına modül" tasarımı yerine). Kural mantığı değişince `version` artar; `rule_set_version` tüm kural kimlik/versiyonlarının özetidir.
- `requires` akışı senkronize değilse kural **atlanır** ve çalıştırma kaydında `skipped` listesine "veri yok" olarak yazılır; kural hata verirse
  diğerleri çalışmaya devam eder ve kural `skipped`'e `error` ile düşer.
- Değerlendirme penceresi: son 30 gün, hesabın saat diliminde; bitiş = min(bugün, senkronize bitiş). Bütçe kuralları tam senkronize kapsam ister.
- Bulgu yalnızca **kanıt** (sayılar, eşleşen ifade, para birimi) saklar; açıklama metni arayüzde i18n ile üretilir.
- Dönüşüm getiren arama terimleri negatif önerisinden korunur (ST-009); zaten hariç tutulan terimler atlanır.
- Hedef CPA ve aylık bütçe müşteri profilinden gelir; profil para birimi hesap para biriminden farklıysa bu eşikler kullanılmaz (dönüştürme yok).
- CMP-005 (v2), müşteri profilinde hedef şehir/bölge varsa veya sektör profili yerel hizmet ise yüksek, yoksa orta şiddettedir.
- Sektör profilleri (Phase 4, `backend/src/webyuz_backend/sectors.py`): ST-002/ST-003 (v2) sektörde meşru teklif olan ifadeleri (ör. temizlikte "ücretsiz keşif", diş kliniğinde "ücretsiz muayene") işaretlemez; ST-008 sektöre göre konu dışı terimleri bulur. Profil yalnızca hesap bir müşteriye bağlı ve müşterinin sektörü seçiliyse kullanılır. DT-006 yalnızca profilde çalışma saatleri girilmişse çalışır.
- Gösterim payı ve konum/cihaz/saat kuralları, bu akışları okuyan (veri sürümü 2) bir senkronizasyon tüm pencereyi kapsayana kadar "veri yok" olarak atlanır (ADR-019).
- Bulgu kararları (kabul / ret / erteleme) `rule_id|varlık türü|varlık kimliği` parmak iziyle saklanır ve sonraki denetimlerde korunur;
  reddedilen bulgular puana katılmaz, süresi dolan erteleme kendiliğinden kalkar.

## Web sitesi kuralları (Phase 6, ADR-023)
Web sitesi denetimi ayrı çalışır (Web Sitesi Denetimi sayfası, `webaudit/rules.py`) ve hesap sağlık puanına katılmaz. Etiket kuralları HTML kaynağına dayanır.

| ID | Kural | Tetik | Şiddet |
|---|---|---|---|
| WEB-001 | Sayfa açılmıyor | ağ hatası veya HTTP ≥ 400 | reklam sayfası critical, ana sayfa high, diğer medium |
| WEB-002 | HTTPS yok | son adres http | high |
| WEB-003 | Yönlendirme zinciri | ≥ 3 yönlendirme veya reklam sayfası başka alan adına yönleniyor | medium |
| WEB-004 | Mobil viewport yok | ana/reklam sayfasında `width=device-width` yok | high |
| WEB-005 | Google etiketi kaynakta yok | ana/reklam sayfasında GTM, GA4 veya AW kimliği yok | high |
| WEB-006 | Farklı GTM kapsayıcısı | sayfadaki GTM kimliği müşteri profilindekinden farklı | medium |
| WEB-007 | Tıklanabilir telefon yok | telefon öncelikli sektörde ana/reklam sayfasında `tel:` yok | medium |
| WEB-008 | Dönüşüm yolu yok | reklam sayfasında form, tel, WhatsApp, e-posta yok | high |
| WEB-009 | Ana sayfa noindex | robots meta veya X-Robots-Tag `noindex` | high |
| WEB-010 | Yavaş yanıt | ana/reklam sayfası > 3 sn (yerel ölçüm) | medium |
| WEB-011 | Başlık/açıklama eksik | site sayfasında title veya meta description yok | low |
| WEB-012 | Güvensiz içerik | https sayfada http kaynak | medium |
| WEB-013 | Büyük sayfa | HTML > 1 MB veya 2 MB'de kesildi | low |
| WEB-014 | Farklı alan adında açılış sayfası | reklam son adresi müşteri sitesinden farklı alan adında | info |
| WEB-015 | Web dönüşümü var, etiket görülmedi | hesapta web sayfası dönüşümü var, okunan hiçbir sayfada AW/GTM/dönüşüm olayı yok | critical |
| WEB-016 | Mobil performans düşük | PSI mobil performans < 50 | high |
| WEB-017 | Gerçek kullanıcılar yavaş buluyor | PSI alan verisinde bir metrik veya genel kategori SLOW | high |

### GA4 ve Tag Manager (Phase 6, ADR-024)
| ID | Kural | Tetik | Şiddet |
|---|---|---|---|
| MSR-001 | GA4 bu Ads hesabına bağlı değil | mülkün Google Ads bağlantılarında hesabın müşteri kimliği yok (MCC bağlantısı varsa kural çalışmaz) | high |
| MSR-002 | GA4'te key event yok | `keyEvents.list` boş | high |
| MSR-003 | Ads tıklamaları GA4'te görünmüyor | son 28 günde ≥ 100 Ads tıklaması ve GA4'te google / cpc oturumu 0 (rapor tam ise) | high |
| MSR-004 | GTM kapsayıcısı bulunamadı | profildeki GTM kimliği bağlı hesapların GTM hesaplarında yok | medium |
| MSR-005 | GTM kapsayıcısı yayınlanmamış | `versions:live` 404 | high |
| MSR-006 | GTM'de Google Ads dönüşüm etiketi yok | hesapta web sayfası dönüşümü var, yayındaki sürümde `awct` yok | medium |
| MSR-007 | Google Ads dönüşüm etiketleri duraklatılmış | yayındaki tüm `awct` etiketleri `paused` | high |

## Kural sözleşmesi
Her kural bağımsız bir Python modülüdür (`backend/src/webyuz_backend/audit/rules/<kategori>/<id>.py`) ve şu alanları bildirir:

| Alan | Açıklama |
|---|---|
| `rule_id`, `version` | Ör. `KW-001`, `1`. Mantık değişirse versiyon artar; bulgular versiyonla saklanır |
| `category` | KW, ST, CMP, AD, LOC, DT, CNV, BUD, TEC — sağlık puanı kategorilerine eşlenir |
| `required_data` | Gerekli senkronize akışlar (ör. `keyword_daily`, `search_terms_daily`); eksikse kural **atlanır**, "veri yok" olarak raporlanır |
| `min_sample` | Ör. tıklama ≥ 30. Altındaysa bulgu üretilmez (**yetersiz veriyle öneri yok**) |
| `evaluation_period` | Varsayılan 30 gün; son 3 gün dönüşüm gecikmesi nedeniyle ayrıca işaretlenir |
| `severity` | critical / high / medium / low / info |
| `confidence` | 0–1; örneklem büyüklüğü ve veri tamlığından hesaplanır |
| `evidence` | Kullanılan sorgu/akış + gerçek değerler (UI'da gösterilir) |
| `estimated_impact` | Aralık (alt–üst micros), **"tahmini"** etiketli; gerçekleşen tasarruftan ayrı tutulur |
| `recommended_action` | İnsan okunur açıklama + (varsa) yapılandırılmış değişiklik önerisi |
| `risk_level` | Değişikliğin riski |
| `auto_fix` / `rollback` | Phase 5'te desteklenen mutasyon ve geri alma yeteneği |

İlkeler: ölçülebilir her şey deterministik; AI yalnızca yorum ve metin önerisi üretir. Dönüşüm getirmeyen her harcama "boşa harcanmış" sayılmaz
(asistif rol, gecikme, örneklem). API ile doğrulanamayan teknik sorunlar **"şüphe — doğrulanmalı"** olarak işaretlenir.
Sektör profilleri eşikleri ve sözlükleri (iş ilanı, ücretsiz, rakip, şehir/ilçe) değiştirebilir. Türkçe metin karşılaştırması `text.search_key` ile yapılır
(İ/ı, ç/ş/ğ/ö/ü katlama, yazım varyantları).

## Sağlık puanı (0–100)
Başlangıç ağırlıkları: Dönüşüm ölçümü %20 · Anahtar kelime %15 · Arama terimleri %15 · Kampanya yapısı %15 · Bütçe verimliliği %15 · Reklam kalitesi %10 · Lokasyon %5 · Teknik %5.
Kategori puanı = 100 − Σ ceza, alt sınır 0. Kural başına ceza = en kötü şiddet ağırlığı (kritik 25, yüksek 10, orta 4, düşük 1,5, bilgi 0)
× ortalama güven × (1 + log2(bulgu sayısı)); böylece aynı kuraldan 200 bulgu kategoriyi tek başına sıfırlamaz. Kritik bulgu kategori puanını 40 ile sınırlar.
Bir kategorinin `required_data`'sı yoksa o kategori puanlanmaz ve ağırlık dağıtılmaz; toplam kapsama < %60 ise **puan gösterilmez** ("yetersiz veri").
Ağırlıklar sektör ve kampanya türüne göre ayarlanabilir. UI'da Google'ın optimizasyon puanından ayrı olduğu açıkça belirtilir.

## Katalog
Phase 5 (ADR-022) ile şu bulgulardan **değişiklik taslağı** oluşturulabilir (her zaman ön doğrulama + tek tek onay):
ST-001/002/003/006/008 → terimin göründüğü kampanyalara (en fazla 5) tam eşleme negatif anahtar kelime; KW-001/KW-014 → anahtar kelimeyi duraklat.
Diğer ✓ kurallar henüz taslak üretmez.
✓ = auto-fix adayı (her zaman kullanıcı onaylı). İlk sürümde önce Search kampanyaları için yüksek değerli ve doğrulanabilir kurallar
(KW-001/008/010/014, ST-001/002/004/006/007/009, CMP-001/003/004/005/007, AD-001/009/012, LOC-001/004/005, DT-006, CNV-001/002/003/004, BUD-001/003/006, TEC-001) uygulanır.


### KW — Anahtar kelime

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| KW-001 | Yüksek maliyetli, dönüşümsüz anahtar kelime | cost ≥ max(2×hedef CPA, hesap ort. CPA×2), conv=0, clicks ≥ 30, 30g | high | pause (onaylı) | ✓ |
| KW-002 | Hedef CPA'nın çok üzerinde CPA | CPA ≥ 1,5×hedef, conv ≥ 3, 30g | high | teklif/inceleme | — |
| KW-003 | Düşük CTR (Search) | CTR < kampanya medyanının %40'ı, impr ≥ 500 | medium | metin/eşleme inceleme | — |
| KW-004 | Düşük kalite puanı | quality_score ≤ 4, impr ≥ 300 | medium | alt bileşene göre öneri | — |
| KW-005 | Reklam alaka düzeyi ortalamanın altında | creative_quality_score = BELOW_AVERAGE | medium | reklam grubu bölme / metin | — |
| KW-006 | Açılış sayfası deneyimi ortalamanın altında | post_click_quality_score = BELOW_AVERAGE | medium | sayfa incelemesi (şüphe) | — |
| KW-007 | Beklenen TO ortalamanın altında | search_predicted_ctr = BELOW_AVERAGE | low | metin iyileştirme | — |
| KW-008 | Yinelenen anahtar kelime | aynı metin+eşleme, aynı kampanya içinde birden fazla reklam grubunda | medium | birini duraklat (onaylı) | ✓ |
| KW-009 | Kampanyalar arası çakışan anahtar kelime | aynı normalize metin farklı kampanyalarda aktif | medium | yapı inceleme | — |
| KW-010 | Negatif kelime pozitifi engelliyor | negatif liste/kriter pozitif kelimeyle eşleşiyor | high | negatif kaldır (onaylı) | ✓ |
| KW-011 | Gereksiz geniş eşleme | BROAD + manuel teklif veya dönüşüm takibi yok | medium | eşleme değişikliği önerisi | — |
| KW-012 | Geniş eşlemede düşük alaka | BROAD, arama terimlerinin ≥%40'ı alakasız (ST kuralları) | medium | negatif + eşleme | — |
| KW-013 | Düşük arama hacmi | status=LOW_SEARCH_VOLUME (system_serving_status) | info | birleştirme | — |
| KW-014 | Gösterim almayan anahtar kelimeler | enabled, impr=0, 30g | low | temizlik | ✓ |
| KW-015 | Reddedilmiş/kısıtlı anahtar kelime | approval_status = DISAPPROVED | high | düzeltme | — |

### ST — Arama terimi

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| ST-001 | İş ilanı amaçlı aramalar | sektör sözlüğü: iş ilanı, eleman, kariyer, maaş… (TR varyantları) | high | negatif (ifade eşleme) | ✓ |
| ST-002 | Ücretsiz/bedava amaçlı aramalar | bedava, ücretsiz, free… (sektör istisnaları) | medium | negatif | ✓ |
| ST-003 | Bilgi amaçlı aramalar | nasıl, nedir, ne kadar sürer, wiki… | low | negatif veya izleme | ✓ |
| ST-004 | Yanlış şehir/ilçe aramaları | terimde hedef dışı il/ilçe (TR gazetteer), hizmet bölgesi dışında | medium | negatif / lokasyon | ✓ |
| ST-005 | Rakip marka aramaları | kullanıcı tanımlı rakip listesi | info | strateji kararı | — |
| ST-006 | Yüksek maliyetli dönüşümsüz terim | cost ≥ hedef CPA, conv=0, clicks ≥ 10 | high | negatif (tam eşleme) | ✓ |
| ST-007 | Pozitif anahtar kelime fırsatı | conv ≥ 2, CPA ≤ hedef, kelime olarak yok | medium | anahtar kelime ekle | ✓ |
| ST-008 | Sektöre göre alakasız terim ✅ | bağlı müşterinin sektör profilindeki konu dışı ifadeler (`sectors.py`), tıklama > 0, dönüşüm getiren terim korunur | medium | negatif önerisi | ✓ |
| ST-009 | Negatif önerisinin değerli trafiği engelleme riski | önerilen negatif, son 90g dönüşüm getiren terimlerle eşleşiyor | critical | öneriyi engelle | — |
| ST-010 | Paylaşılmayan terim oranı yüksek | search_term_view tıklama toplamı / kampanya tıklaması < %50 | info | bilgilendirme | — |

### CMP — Kampanya

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| CMP-001 | Bütçe nedeniyle kaybedilen gösterim payı | search_budget_lost_IS ≥ %20 ve CPA ≤ hedef | high | bütçe önerisi (asla otomatik artırma) | — |
| CMP-002 | Sıralama nedeniyle kaybedilen gösterim payı | search_rank_lost_IS ≥ %40 | medium | kalite/teklif | — |
| CMP-003 | Search Partners verimsiz | partner ağı CPA ≥ 2×Google Arama CPA, conv ≥ 3 | medium | partner kapat (onaylı) | ✓ |
| CMP-004 | Arama kampanyasında Display genişlemesi açık | network_settings.target_content_network = true | medium | kapat (onaylı) | ✓ |
| CMP-005 | Lokasyon seçeneği 'ilgi' içeriyor | positive_geo_target_type = PRESENCE_OR_INTEREST, yerel hizmet sektörü | high | PRESENCE (onaylı) | ✓ |
| CMP-006 | Dil hedeflemesi eksik/uyumsuz | TR pazarı, Türkçe hedeflenmemiş | medium | dil ekle | ✓ |
| CMP-007 | Akıllı teklif + dönüşüm izleme yok | Maximize Conversions/tCPA, aktif birincil dönüşüm işlemi yok | critical | inceleme | — |
| CMP-008 | Teklif stratejisi için yetersiz dönüşüm | tCPA/tROAS, 30g conv < 15 | medium | strateji incelemesi (asla otomatik değil) | — |
| CMP-009 | Öğrenme aşamasında kampanya | bidding_strategy_system_status = LEARNING_* | info | değişiklik erteleme uyarısı | — |
| CMP-010 | Marka/marka dışı karışık | marka terimleri ile genel terimler aynı kampanyada | low | yapı önerisi | — |
| CMP-011 | Reklam zaman planı çalışma saatleriyle uyumsuz | harcamanın ≥%15'i işletme kapalıyken (profil saatleri) | medium | zaman planı | ✓ |
| CMP-012 | Bütçe sınırlı + yüksek CPA | budget_lost_IS yüksek ve CPA > hedef | medium | önce verimlilik | — |
| CMP-013 | Kampanyalar arası trafik çakışması | aynı arama terimi birden fazla kampanyada gösterim | low | negatif çapraz liste | — |
| CMP-014 | Sonlanmış/duraklatılmış ama bütçe rezervli | paylaşılan bütçe sahipsiz | info | temizlik | — |

### AD — Reklam ve öğeler

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| AD-001 | Reddedilmiş reklam | policy_summary.approval_status = DISAPPROVED | critical | politika düzeltme | — |
| AD-002 | Kısıtlı onaylanmış reklam | APPROVED_LIMITED | medium | inceleme | — |
| AD-003 | RSA başlık sayısı yetersiz | < 8 benzersiz başlık | medium | başlık önerisi (AI) | — |
| AD-004 | RSA açıklama sayısı yetersiz | < 3 açıklama | low | açıklama önerisi | — |
| AD-005 | Reklam gücü düşük | ad_strength = POOR/AVERAGE | medium | varlık önerisi | — |
| AD-006 | Tekrarlanan reklam metinleri | normalize başlık tekrarları | low | çeşitlendirme | — |
| AD-007 | Site bağlantısı eksik | kampanya/hesap düzeyinde < 4 sitelink | medium | ekle | — |
| AD-008 | Açıklama metni öğesi eksik | < 4 callout | low | ekle | — |
| AD-009 | Telefon öğesi eksik (telefon öncelikli sektör) | call asset yok, sektör: taksi/servis… | high | ekle | — |
| AD-010 | Konum öğesi eksik | GBP bağlı değil / location asset yok, yerel işletme | medium | GBP bağla | — |
| AD-011 | Yapılandırılmış snippet eksik | structured snippet yok | low | ekle | — |
| AD-012 | Bozuk nihai URL | HTTP 4xx/5xx, sonsuz yönlendirme (web denetimi) | critical | URL düzelt | — |
| AD-013 | Yavaş/mobil uyumsuz açılış sayfası | PSI mobil performans < 50 veya LCP > 4 sn | medium | şüphe (doğrulanmalı) | — |
| AD-014 | Reklam–açılış sayfası uyumsuzluğu | başlıktaki hizmet sayfada yok (metin eşleştirme) | low | şüphe | — |
| AD-015 | Zayıf CTA | başlıklarda eylem çağrısı yok (TR sözlük) | low | metin önerisi | — |
| AD-016 | Düşük performanslı reklam | aynı grupta CTR ve CVR en düşük, impr ≥ 1000 | low | duraklatma önerisi | ✓ |

### LOC — Lokasyon

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| LOC-001 | Hedef bölge dışı trafik | user_location_view: hedef dışı ülke/il harcaması ≥ %10 | high | PRESENCE + hariç tut | ✓ |
| LOC-002 | Verimsiz şehir | il CPA ≥ 2×hesap CPA, clicks ≥ 30 | medium | teklif ayarı/hariç | ✓ |
| LOC-003 | Verimsiz ilçe (veri varsa) | ilçe çözünürlüğü mevcutsa aynı mantık | low | teklif ayarı | ✓ |
| LOC-004 | Profilde hariç tutulan bölge hedeflenmiş | client_profiles.excluded_areas ∩ hedefler | high | hariç tut | ✓ |
| LOC-005 | Fiziksel vs ilgi ayrımı | location_type dağılımı, ilgi bazlı harcama ≥ %20 | medium | PRESENCE | ✓ |
| LOC-006 | Lokasyon çözünürlüğü sınırlı | ilçe verisi yok → bilgilendirme | info | — | — |

### DT — Cihaz ve zaman

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| DT-001 | Mobil CPA yüksek | mobil CPA ≥ 1,5×masaüstü, conv ≥ 5 | medium | cihaz teklif ayarı | ✓ |
| DT-002 | Tablet verimsiz | tablet harcama, conv=0, cost ≥ hedef CPA | low | teklif ayarı | ✓ |
| DT-003 | Verimsiz saat dilimi | saat CPA ≥ 2×ort., clicks ≥ 30 | medium | zaman planı | ✓ |
| DT-004 | Verimsiz gün | gün CPA ≥ 1,8×ort., 8 haftalık veri | low | zaman planı | ✓ |
| DT-005 | Hafta içi/sonu farkı | CVR farkı istatistiksel olarak anlamlı | info | bilgilendirme | — |
| DT-006 | Kapalı saatlerde harcama | profil çalışma saatleri dışında harcama | medium | zaman planı | ✓ |

### CNV — Dönüşüm ölçümü

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| CNV-001 | Dönüşüm işlemi yok | aktif conversion_action = 0 | critical | kurulum | — |
| CNV-002 | Uzun süredir dönüşüm yok | son dönüşüm > 14 gün ve clicks ≥ 200 | high | izleme şüphesi | — |
| CNV-003 | Birincil dönüşüm yanlış | birincil işlem: sayfa görüntüleme/etkileşim türü | high | birincil/ikincil düzelt (onaylı) | ✓ |
| CNV-004 | Mükerrer dönüşüm riski | aynı kategori, birden fazla birincil işlem, counting=EVERY | high | şüphe | — |
| CNV-005 | Değer ayarı tutarsız | satın alma kategorisi, varsayılan değer kullanılıyor | medium | inceleme | — |
| CNV-006 | Telefon dönüşümü yok (telefon öncelikli sektör) | PHONE_CALL_LEAD kategorisi yok | high | kurulum | — |
| CNV-007 | WhatsApp tıklama ölçümü yok | sektör öncelikli, ilgili işlem yok | medium | kurulum (GTM) | — |
| CNV-008 | Form dönüşümü yok | SUBMIT_LEAD_FORM yok, form sitesi | medium | kurulum | — |
| CNV-009 | Etiket durumu sorunlu | tag status = INACTIVE/NO_RECENT_CONVERSIONS | high | şüphe (doğrulanmalı) | — |
| CNV-010 | Ads–GA4 tutarsızlığı | fark ≥ %40 (atıf farkı payı ile) | medium | şüphe | — |
| CNV-011 | Dönüşüm gecikmesi | son 7 günün verisi eksik olabilir uyarısı | info | bilgilendirme | — |

### BUD — Bütçe ve anomali

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| BUD-001 | Ay sonu bütçe aşımı riski | harcama hızı × kalan gün > hedef bütçe × 1,05 | high | uyarı | — |
| BUD-002 | Bütçe altında harcama | projeksiyon < hedefin %80'i | low | bilgilendirme | — |
| BUD-003 | Günlük harcama anomalisi | harcama > 28g medyan + 3×MAD | high | uyarı | — |
| BUD-004 | Ani CPC artışı | 7g ort. CPC ≥ önceki 28g × 1,4 | medium | uyarı | — |
| BUD-005 | Ani CTR düşüşü | 7g CTR ≤ önceki 28g × 0,6, impr ≥ 1000 | medium | uyarı | — |
| BUD-006 | Ani dönüşüm düşüşü | 7g conv ≤ önceki 28g ort. × 0,5, beklenen ≥ 5 | high | uyarı | — |
| BUD-007 | CPA kayması | 30g CPA ≥ önceki 30g × 1,3 | medium | inceleme | — |
| BUD-008 | Verimsiz harcama kümesi | ST/KW/LOC/DT bulgularının toplam tahmini etkisi | info | özet | — |
| BUD-009 | Bütçe dağılımı | yüksek ROAS kampanyası bütçe sınırlı, düşük olan değil | medium | yeniden dağıtım önerisi (asla otomatik) | — |

### TEC — Teknik

| ID | Kural | Tetik (taslak eşik) | Şiddet | Önerilen aksiyon | Auto-fix |
|---|---|---|---|---|---|
| TEC-001 | Otomatik etiketleme kapalı | customer.auto_tagging_enabled = false | high | aç (onaylı) | ✓ |
| TEC-002 | GA4 bağlantısı yok | Ads–GA4 link yok | medium | bağla | — |
| TEC-003 | Google etiketi sitede yok | web denetimi: gtag/GTM bulunamadı | high | şüphe | — |
| TEC-004 | SSL sorunu | sertifika geçersiz/süresi < 14 gün | high | uyarı | — |
| TEC-005 | Yönlendirme zinciri | ≥ 3 yönlendirme | low | düzelt | — |
| TEC-006 | UTM tutarsızlığı | final URL suffix/UTM yapılandırması tutarsız | low | inceleme | — |
| TEC-007 | Geçersiz tıklama oranı yüksek | invalid_click_rate ≥ %15 (IP verisi yok) | medium | izleme | — |
| TEC-008 | Google optimizasyon puanı düşük | customer.optimization_score < 0,6 (bizim puanımızdan ayrı) | info | bilgilendirme | — |

Eşikler taslaktır; Phase 3'te gerçek hesap verisiyle kalibre edilip versiyonlanacaktır.
