# API yetenek matrisi

Son doğrulama: 2026-12-11. **Durum** sütunu: ✅ bu oturumda resmi kaynaktan doğrulandı · 🔎 resmi dokümanda mevcut, Phase'i başlarken
canlı test hesabıyla yeniden doğrulanacak · ⚠️ kısıt/şüphe · ❌ API ile mümkün değil.

## Google Ads API

| Konu | Bilgi | Durum | Kaynak |
|---|---|---|---|
| Güncel sürüm | v26 (2026-10-14), en yeni minor v26.3 (2026-12-09). v25 2026-07-22, v24 2026-04-22 | ✅ | [Release notes](https://developers.google.com/google-ads/api/docs/release-notes) |
| Python istemcisi | `google-ads` 35.2.0; paket içinde v23–v26 modülleri; Python 3.10–3.14 | ✅ (wheel incelendi) | PyPI |
| Developer token erişim seviyeleri | Test (yalnız test hesapları, 15.000 op/gün) · **Explorer** (üretim 2.880 op/gün, test 15.000; hesap oluşturma/bağlama, kullanıcı yönetimi, planlama, faturalama ve multi-party approval kısıtlı) · Basic (15.000/gün) · Standard (sınırsız) | ✅ | [Access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels) |
| OAuth kapsamı | `https://www.googleapis.com/auth/adwords` | 🔎 | OAuth overview |
| Hesap keşfi | `CustomerService.ListAccessibleCustomers` (doğrudan erişilen hesaplar, login-customer-id gerekmez) | ✅ (v26 istemcisinde doğrulandı; canlı test bekliyor) | google-ads 35.2 `CustomerServiceClient` |
| MCC alt ağacı | GAQL `FROM customer_client` (id, level, manager, hidden, status, currency_code, time_zone, test_account) + `login-customer-id` başlığı | ✅ alanlar v26 proto tanımında | `v26/resources/customer_client` |
| Raporlama | `GoogleAdsService.Search` / `SearchStream`, GAQL. Her Search/SearchStream isteği 1 işlem; geçerli `next_page_token` ile sayfa istekleri işlem sayılmaz | ✅ | [Quotas](https://developers.google.com/google-ads/api/docs/best-practices/quotas) |
| Kampanya özellikleri | `campaign.id, name, status, primary_status, advertising_channel_type, bidding_strategy_type, start_date_time, end_date_time` + `campaign_budget.amount_micros`. Phase 3: `campaign.network_settings.target_google_search / target_search_network / target_content_network` (optional bool), `campaign.geo_target_type_setting.positive_geo_target_type` (PRESENCE_OR_INTEREST / SEARCH_INTEREST / PRESENCE) ve ilişkili kaynak olarak `customer.auto_tagging_enabled` (customer, campaign'in attributed resource listesinde; aynı sorgu, ek işlem yok). **v26'da `start_date`/`end_date` yerine `start_date_time`/`end_date_time`** ("yyyy-MM-dd HH:mm:ss", hesap saat dilimi) | ✅ v26 proto tanımı | `v26/resources/campaign`, [fields](https://developers.google.com/google-ads/api/fields/v26/campaign) |
| Kampanya metrikleri | Senkronize edilen: `segments.date` + `metrics.impressions, clicks, cost_micros, conversions, conversions_value, all_conversions`. CTR, ort. TBM, dönüşüm başı maliyet, ROAS toplamlardan uygulamada hesaplanır (oranların ortalaması alınmaz). `conversions` yalnızca `include_in_conversions_metric` olan işlemleri içerir | ✅ v26 proto tanımı; canlı test bekliyor | `v26/common/metrics` |
| Gösterim payı | Kampanya günlük sorgusuna eklendi: `metrics.search_impression_share` (0,1–1; < %10 → **0,0999**), `search_budget_lost_impression_share`, `search_rank_lost_impression_share` (0–0,9; > %90 → **0,9001**). Pencere değeri uygun gösterim tahmini (gösterim / pay) ile ağırlıklandırılarak hesaplanır; sınır değerlerde yaklaşık | ✅ alan ve aralık notları resmi proto yorumunda; 🔎 tarih segmentiyle birlikte seçilebilirlik canlı test bekliyor | [common/metrics.proto](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/common/metrics.proto) |
| Reklam grupları | `FROM ad_group`: `ad_group.id, name, status, campaign.id`; `status != 'REMOVED'` | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/ad_group` |
| Anahtar kelimeler | `FROM ad_group_criterion`: `criterion_id, keyword.text, keyword.match_type, status, quality_info.quality_score, ad_group.id, campaign.id`; `type = 'KEYWORD' AND negative = FALSE AND status != 'REMOVED'`. Kalite puanı yeterli veri yoksa boş gelir | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/ad_group_criterion` |
| Anahtar kelime metrikleri | `FROM keyword_view` + `segments.date` + kampanya metrikleriyle aynı alanlar; günlük, kriter başına | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/keyword_view` |
| Kalite puanı | `ad_group_criterion.quality_info.quality_score`, `creative_quality_score`, `post_click_quality_score`, `search_predicted_ctr` (keyword_view / ad_group_criterion) | 🔎 (yalnızca `quality_score` senkronize ediliyor) | |
| Arama terimleri | `FROM search_term_view`: `search_term_view.search_term, status` + `campaign.id, ad_group.id, segments.date` + metrikler (Search/Shopping). Gizlilik eşiği altındaki terimler raporlanmaz; satır olarak tutulmaz. Aynı terim+gün birden çok satır gelirse (ör. farklı eşleme) toplanır; terim 500 karakterde kesilir | 🔎 ⚠️ canlı test bekliyor | `v26/resources/search_term_view` |
| PMax arama terimleri | `campaign_search_term_insight` (kategori düzeyi, terim düzeyi değil) | 🔎 ⚠️ | |
| Lokasyon | Senkronize edilen (ülke düzeyi, günlük): `user_location_view.country_criterion_id, targeting_location` (kullanıcının konumu hedeflenmiş mi) ve `geographic_view.country_criterion_id, location_type` (LOCATION_OF_PRESENCE / AREA_OF_INTEREST) + standart metrikler; 2 işlem. Şehir/ilçe çözünürlüğü (segments.geo_target_city vb.) henüz okunmuyor | ✅ alanlar resmi proto'da; 🔎 canlı test bekliyor | [user_location_view.proto](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/resources/user_location_view.proto), [geographic_view.proto](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/resources/geographic_view.proto), [fields/user_location_view](https://developers.google.com/google-ads/api/fields/v26/user_location_view) |
| Cihaz / saat | Senkronize edilen: `FROM campaign` + `segments.date, segments.hour, segments.device` + standart metrikler (1 işlem); hesap düzeyine toplanır. Saat, hesap saat dilimindedir. Cihaz: MOBILE / DESKTOP / TABLET / CONNECTED_TV / OTHER | ✅ alanlar v26 proto'da; 🔎 canlı test bekliyor | [enums/device.proto](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/enums/device.proto), `v26/common/segments` |
| Reklamlar & politika | `FROM ad_group_ad`: `ad.id, ad.type, status, ad_strength, policy_summary.approval_status, review_status, policy_topic_entries` (yalnızca `topic` saklanır), `ad.final_urls`, `ad.responsive_search_ad.headlines/descriptions/path1/path2`; `status != 'REMOVED'`. Diğer reklam türlerinin metin alanları henüz okunmuyor | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/ad_group_ad`, `v26/common/ad_type_infos` |
| Reklam metrikleri | `FROM ad_group_ad` + `segments.date` + standart metrikler; günlük, reklam başına | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/ad_group_ad` |
| Öğeler (asset) | `asset`, `campaign_asset`, `customer_asset` (sitelink, callout, call, location, structured snippet) | 🔎 | |
| Dönüşüm işlemleri | `FROM conversion_action`: `id, name, status, type, category, origin, primary_for_goal, include_in_conversions_metric, counting_type, value_settings.default_value/default_currency_code/always_use_default_value, click_through_lookback_window_days, view_through_lookback_window_days`; `status != 'REMOVED'`. İsteğe bağlı alanlar "ayarlanmamış" ile `false` ayrımı korunarak okunur. İşlem bazında dönüşüm sayıları (`segments.conversion_action`) henüz kullanılmıyor | 🔎 v26 proto tanımı; canlı test bekliyor | `v26/resources/conversion_action` |
| Geçersiz tıklama | Senkronize edilen (Phase 8, ADR-028): `FROM campaign` + `segments.date, metrics.clicks, metrics.invalid_clicks` (1 işlem, ayrı sorgu). Tanım (proto): `invalid_clicks` = Google'ın geçersiz saydığı ve ücretlendirmediği tıklamalar; `invalid_click_rate` = filtrelenen / (filtrelenen + filtrelenmeyen). Uygulama oranı toplanmış sayılardan bu tanımla hesaplar. `general_invalid_clicks` (GIVT alt kümesi) mevcut ama henüz okunmuyor. `segments.device` ile birlikte seçilemez (Google personeli yanıtı). **Kaynağın/segmentin uyumluluğu canlı hesapta doğrulanacak; Google sorguyu reddederse akış "kullanılamıyor" olarak işaretlenir, senkronun geri kalanı sürer.** `click_view` (gclid, tek gün, 90 gün geri) **IP adresi içermez**; uygulama `click_view` okumaz. | ✅ alan ve tanım v26 proto'da; 🔎 `FROM campaign` + tarih uyumluluğu canlı test bekliyor; ❌ IP | [metrics.proto v26](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/common/metrics.proto), [fields/click_view](https://developers.google.com/google-ads/api/fields/v26/click_view), [Forum: invalid_clicks + segments.device](https://groups.google.com/g/adwords-api/c/0r3Am3ZZ6Pg/m/DNNX-cbuBAAJ) |
| IP hariç tutma | Kampanya: `CampaignCriterion` + `IpBlockInfo` (negatif), kampanya başına en fazla 500 IP/CIDR (IPv4/IPv6). Hesap: `CustomerNegativeCriterion.ip_block`, hesap başına en fazla 500, tüm kampanyalara (PMax ve Uygulama dahil) uygulanır. Kampanya düzeyi **Video, Otel, Uygulama, Performance Max ve Akıllı Görüntülü** kampanyalarda yok. Diğer türler (ör. Demand Gen) kaynaklarda açıkça geçmiyor → "Doğrulanmadı". **Uygulama IP hariç tutma yazmaz** (mutasyon yok); yalnızca destek düzeyini gösterir | ✅ (proto + yardım sayfası) | [criteria.proto v26 IpBlockInfo](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/common/criteria.proto), [customer_negative_criterion.proto](https://github.com/googleapis/googleapis/blob/master/google/ads/googleads/v26/resources/customer_negative_criterion.proto), [Exclude IP addresses](https://support.google.com/google-ads/answer/2456098) |
| Değişiklik geçmişi | `change_event` / `change_status` (sınırlı geçmiş penceresi ve satır limiti) | 🔎 ⚠️ | |
| Ön doğrulama | Mutate isteklerinde `validate_only` (istek doğrulanır, değişiklik yapılmaz). Phase 5'te her değişiklik önce bununla gönderilir. Kotaya sayılıp sayılmadığı kota sayfasında yazmıyor; uygulama temkinli olarak 1 işlem sayar | ✅ alan v26 proto'da (`MutateAdGroupCriteriaRequest`, `MutateCampaignCriteriaRequest`); 🔎 canlı test bekliyor | `v26/services/ad_group_criterion_service.proto`, `v26/services/campaign_criterion_service.proto` |
| Kısmi hata | `partial_failure` | Kullanılmıyor: her istek tek işlem içerir | |
| Mutate kotası | "API operations are the total sum of Search and SearchStream requests, individual mutate operations…"; `GoogleAdsFailure` ile reddedilen istekler de sayılır | ✅ | [Quotas](https://developers.google.com/google-ads/api/docs/best-practices/quotas) |
| Anahtar kelime durumu (yazma) | `AdGroupCriterionService.MutateAdGroupCriteria`: `customer_id, operations, partial_failure, validate_only, response_content_type`; `AdGroupCriterionOperation.update` (`resource_name` = `customers/{cid}/adGroupCriteria/{ad_group_id}~{criterion_id}`, `status` ENABLED/PAUSED) + `update_mask` (`resource_name`, `status`) | ✅ v26 proto ve google-ads 35.2 türleriyle istek kurulumu test edildi; 🔎 canlı test bekliyor | `v26/services/ad_group_criterion_service.proto`, `v26/resources/ad_group_criterion.proto` |
| Kampanya negatif anahtar kelimesi (yazma) | `CampaignCriterionService.MutateCampaignCriteria`; ekleme `CampaignCriterionOperation.create` (`campaign`, `negative = true`, `keyword.text`, `keyword.match_type` EXACT/PHRASE); kaldırma `remove` (`customers/{cid}/campaignCriteria/{campaign_id}~{criterion_id}`). Okuma: `FROM campaign_criterion WHERE campaign.id = … AND campaign_criterion.negative = TRUE AND campaign_criterion.type = KEYWORD` | ✅ v26 proto ve istek kurulumu test edildi; 🔎 canlı test bekliyor | `v26/services/campaign_criterion_service.proto`, `v26/resources/campaign_criterion.proto` |
| Anahtar kelime sınırları | En fazla 80 karakter ve 10 kelime; bazı özel karakterler kabul edilmez. Uygulama taslakta yerel olarak kontrol eder; nihai kontrol `validate_only` ön doğrulamasıdır | 🔎 (Google Ads yardım sayfası; canlı doğrulama bekliyor) | |
| Explorer ile yazma | Erişim seviyeleri sayfası Explorer'ı üretim hesaplarında 2.880 işlem/gün ile tanımlar; yazma işlemlerinin bu seviyede açık olduğunu ayrıca belirtmiyor | 🔎 canlı test bekliyor | [Access levels](https://developers.google.com/google-ads/api/docs/api-policy/access-levels) |
| Multi-party approval | v26.2'de yeni hata kodları; Explorer seviyesinde kısıtlı | ✅ | Release notes |
| Optimizasyon puanı | `customer.optimization_score` — bizim sağlık puanımızdan ayrı gösterilir | 🔎 | |

## OAuth 2.0 (masaüstü)

| Konu | Bilgi | Durum |
|---|---|---|
| Yönlendirme | Loopback IP `http://127.0.0.1:port` önerilen; özel URI şeması **artık desteklenmiyor**; OOB/kopyala-yapıştır **desteklenmiyor** | ✅ [native-app](https://developers.google.com/identity/protocols/oauth2/native-app) |
| PKCE | Her zaman kullanılmalı, S256 | ✅ |
| Client secret | Masaüstü uygulamalar public client; secret gizli sayılmaz, token değişiminde isteğe bağlı | ✅ |
| İptal | `https://oauth2.googleapis.com/revoke` (access veya refresh token) | ✅ |
| Refresh token geçersizleşmesi | Kullanıcı iptali, süre sınırlı erişim, istemci/kullanıcı başına token limiti aşımı → `invalid_grant` | ✅ (sayısal limitler sayfada yok) |
| "Testing" durumundaki uygulamada 7 günlük refresh token ömrü | Google'ın OAuth consent dokümanında; Phase 2'de doğrulanacak | 🔎 |

## Google Analytics (GA4)

| Konu | Bilgi | Durum |
|---|---|---|
| Kapsam | `https://www.googleapis.com/auth/analytics.readonly` (Admin ve Data API okuma) | ✅ [keyEvents.list](https://developers.google.com/analytics/devguides/config/admin/v1/rest/v1beta/properties.keyEvents/list), [runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport) |
| Admin API v1beta | `GET /v1beta/accountSummaries` (accountSummaries[].propertySummaries[].property/displayName), `GET /v1beta/properties/{id}/keyEvents` (eventName, countingMethod, custom, deletable, createTime, defaultValue; pageSize ≤ 200), `GET /v1beta/properties/{id}/googleAdsLinks` (customerId, canManageClients, adsPersonalizationEnabled, createTime, updateTime, creatorEmailAddress) | ✅ [Admin REST](https://developers.google.com/analytics/devguides/config/admin/v1/rest) |
| Data API v1beta | `POST /v1beta/properties/{id}:runReport`; gövde dateRanges (YYYY-MM-DD, NdaysAgo, yesterday, today; mülk saat dilimi), dimensions, metrics, orderBys (`metric.metricName`, `desc`), limit (varsayılan 10.000); yanıt dimensionHeaders, metricHeaders, rows[].dimensionValues[].value / metricValues[].value, rowCount | ✅ [runReport](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/properties/runReport), [RunReportResponse](https://developers.google.com/analytics/devguides/reporting/data/v1/rest/v1beta/RunReportResponse) |
| Boyut / metrik | `sessionSource`, `sessionMedium`, `sessionCampaignName`, `sessionDefaultChannelGroup`, `sessionGoogleAdsCustomerId`; `sessions`, `engagedSessions`, `keyEvents` (2024-05-06'da `conversions` yerine) | ✅ [API şeması](https://developers.google.com/analytics/devguides/reporting/data/v1/api-schema), [hazır raporlar](https://developers.google.com/analytics/devguides/reporting/data/v1/predefined-reports), [değişiklik günlüğü](https://developers.google.com/analytics/devguides/reporting/data/v1/changelog) |
| Kota | Mülk başına 200.000 çekirdek token/gün, 40.000/saat; proje başına mülk başına 14.000/saat; 10 eşzamanlı istek | ✅ (Phase 6 başında doğrulandı) |
| Ads ↔ GA4 karşılaştırma | Kaynak/ortam/kampanya boyutlarında oturum ve key event; atıf modeli farkı nedeniyle birebir eşleşme beklenmez. Uygulama yalnızca "Ads tıklaması var, GA4'te google/cpc oturumu hiç yok" durumunu işaretler (MSR-003) | ⚠️ |

## Google Tag Manager

| Konu | Bilgi | Durum |
|---|---|---|
| Kapsam | `https://www.googleapis.com/auth/tagmanager.readonly` | ✅ [versions.live](https://developers.google.com/tag-platform/tag-manager/api/reference/rest/v2/accounts.containers.versions/live) |
| Uç noktalar | `GET /tagmanager/v2/accounts` (account[], nextPageToken), `GET /tagmanager/v2/accounts/{a}/containers` (container[]: path, accountId, containerId, name, publicId, usageContext, …), `GET /tagmanager/v2/accounts/{a}/containers/{c}/versions:live` (ContainerVersion: containerVersionId, name, tag[], trigger[], variable[]) | ✅ [accounts.list](https://developers.google.com/tag-platform/tag-manager/api/reference/rest/v2/accounts/list), [containers.list](https://developers.google.com/tag-platform/tag-manager/api/reference/rest/v2/accounts.containers/list), [ContainerVersion](https://developers.google.com/tag-platform/tag-manager/api/reference/rest/v2/accounts.containers.versions) |
| Tag alanları | name, type, paused, parameter[], firingTriggerId[], … ; tür `awct` = Google Ads dönüşüm izleme, `sp` = Google Ads yeniden pazarlama, `html` = özel HTML. Diğer türler ham değeriyle gösterilir | ✅ [Tag](https://developers.google.com/tag-platform/tag-manager/api/reference/rest/v2/accounts.containers.workspaces.tags), [tag sözlüğü](https://developers.google.com/tag-platform/tag-manager/api/v2/tag-dictionary-reference) |
| Kota | Proje başına 10.000 istek/gün, 0,25 istek/sn (100 sn'lik pencerede 25); aşımda 403 | ✅ [limitler](https://developers.google.com/tag-platform/tag-manager/api/v2/limits-quotas) |
| Ayrım | **GTM yapılandırmasını okumak ≠ etiketin tarayıcıda çalıştığını doğrulamak.** Web denetimi yalnızca HTML kaynağını okur | ⚠️ |

## OAuth: isteğe bağlı izin
| Konu | Bilgi | Durum |
|---|---|---|
| Artımlı yetkilendirme | `include_granted_scopes=true` önerilir; kullanıcı istenen kapsamlardan bazılarını reddedebilir (granular consent), verilenler token yanıtındaki `scope` alanından kontrol edilir | ✅ [granular permissions](https://developers.google.com/identity/protocols/oauth2/resources/granular-permissions) |

## PageSpeed Insights

| Konu | Bilgi | Durum |
|---|---|---|
| Uç nokta | `GET https://www.googleapis.com/pagespeedonline/v5/runPagespeed`; parametreler `url` (zorunlu), `strategy` (`MOBILE`/`DESKTOP`, varsayılan masaüstü), `category` (tekrarlanabilir: `ACCESSIBILITY`, `BEST_PRACTICES`, `PERFORMANCE`, `SEO`; verilmezse yalnızca performans), `locale` | ✅ [runPagespeed](https://developers.google.com/speed/docs/insights/rest/v5/pagespeedapi/runpagespeed) |
| Anahtar | İsteğe bağlı; sık ve otomatik sorgular için önerilir. Uygulamada `X-goog-api-key` başlığıyla gönderilir | ✅ [başlangıç](https://developers.google.com/speed/docs/insights/v5/get-started) |
| Yanıt | `id`, `analysisUTCTimestamp`, `lighthouseResult` (`categories.*.score` 0–1, `audits` → `largest-contentful-paint`, `total-blocking-time`, `cumulative-layout-shift`, `first-contentful-paint`, `speed-index` `numericValue`), `loadingExperience` / `originLoadingExperience` (`metrics.*.percentile`, `category` FAST/AVERAGE/SLOW, `overall_category`, `origin_fallback`) | ✅ [yanıt](https://developers.google.com/speed/docs/insights/rest/v5/pagespeedapi/runpagespeed#response-body) |
| Alan metrikleri | `LARGEST_CONTENTFUL_PAINT_MS`, `INTERACTION_TO_NEXT_PAINT` (2023'ten beri GA; `EXPERIMENTAL_INP` kaldırıldı), `CUMULATIVE_LAYOUT_SHIFT_SCORE` (yüzdelik ×100), `FIRST_CONTENTFUL_PAINT_MS`, `EXPERIMENTAL_TIME_TO_FIRST_BYTE`; eşikler p75'te LCP ≤2,5 s / >4 s, INP ≤200 ms / >500 ms, CLS ≤0,1 / >0,25 | ✅ [CrUX metrikleri](https://developer.chrome.com/docs/crux/methodology/metrics), [web.dev/vitals](https://web.dev/articles/vitals) |
| Uygulamadaki kullanım | Web sitesi denetiminde isteğe bağlı: ana sayfa mobil + masaüstü, ilk reklam sayfası mobil; WEB-016 (mobil performans < 50), WEB-017 (alan verisinde SLOW) | ✅ (sahte sunucu testleri) |

## Google Business Profile

| Konu | Bilgi | Durum |
|---|---|---|
| Erişim ön şartı | Google Cloud projesi, en az 60 gündür doğrulanmış ve aktif profil + web sitesi, "Application for Basic API Access" formu. Kota 0 QPM = onaysız, 300 QPM = onaylı | ✅ [prereqs](https://developers.google.com/my-business/content/prereqs) |
| Business Information API v1 | konum bilgisi, telefon, web sitesi, çalışma saatleri, kategoriler | 🔎 |
| Performance API v1 | günlük metrikler (`fetchMultiDailyMetricsTimeSeries`) | 🔎 |
| Uygulamadaki durum | Erişim onayı doğrulanana kadar modül "kullanılamıyor" olarak gösterilir | — |

## Meta Marketing API (Phase 8, ADR-030)

| Konu | Bilgi | Durum | Kaynak |
|---|---|---|---|
| Sürüm | Graph API / Marketing API **v27.0** (2026-11-04). Uygulama `https://graph.facebook.com/v27.0` kullanır | ✅ | [v27 duyurusu](https://developers.facebook.com/blog/post/2026/11/04/introducing-graph-api-v27-and-marketing-api-v27/), resmi Python SDK `apiconfig.py` (`API_VERSION = v27.0`) |
| Kimlik doğrulama | Business Manager **sistem kullanıcısı erişim anahtarı** ("süresi dolmaz"; parola değişikliği veya izin geri alınınca geçersizleşir). Kullanıcı anahtarı (60 gün) ve Facebook Login kullanılmaz (kullanıcı kararı) | ✅ | [Authentication](https://developers.facebook.com/docs/marketing-api/get-started/authentication) |
| İzin ve erişim seviyesi | Yalnızca `ads_read`. Kendi reklam hesapları için standart erişim yeterli, uygulama incelemesi gerekmez; başkalarının hesapları için gelişmiş erişim (App Review) gerekir. Standart erişimde istek sınırları daha sıkı | ✅ | [Authorization](https://developers.facebook.com/docs/marketing-api/get-started/authorization) |
| Anahtar iletimi | `access_token` parametresi (resmi SDK'larla aynı). Sayfalama `paging.cursors.after` ile yapılır; anahtar içeren `paging.next` adresi izlenmez. `httpx` istek günlüğü kapalı, `EAA…` ve `access_token=` günlüklerde maskelenir | ✅ | resmi `facebook-python-business-sdk` `session.py`, `api.py` |
| `appsecret_proof` | Uygulamada "Uygulama Gizli Anahtarı Gerektir" açıksa istek reddedilir; uygulama gizli anahtar saklamaz, `meta_appsecret_required` hatası gösterir | ✅ (tasarım) | Graph API güvenlik ayarı |
| Hesap keşfi | `GET /me/adaccounts` alanlar: `id` (`act_<id>`), `account_id`, `name`, `currency`, `timezone_name`, `account_status`, `disable_reason`, `business{name}` | ✅ alan adları resmi SDK `adaccount.py` | [Ad Account](https://developers.facebook.com/docs/marketing-api/reference/ad-account) |
| `account_status` | 1 ACTIVE, 2 DISABLED, 3 UNSETTLED, 7 PENDING_RISK_REVIEW, 8 PENDING_SETTLEMENT, 9 IN_GRACE_PERIOD, 100 PENDING_CLOSURE, 101 CLOSED (201/202 yalnız filtre) | ✅ | Ad Account referansı |
| Kampanyalar | `GET /act_<id>/campaigns` alanlar: `id, name, status, effective_status, objective, daily_budget, lifetime_budget` | ✅ alan adları resmi SDK `campaign.py` | [Campaign](https://developers.facebook.com/docs/marketing-api/reference/ad-campaign-group) |
| Bütçe birimi | Bütçe "hesap para biriminin en küçük biriminde" (ör. USD için sent). Offset 1 olan para birimleri: CLP, COP, CRC, HUF, ISK, IDR, JPY, KRW, PYG, TWD, VND; diğerleri (TRY, USD, EUR dahil) 100. Uygulama micros'a çevirir | ✅ | [Budgets](https://developers.facebook.com/documentation/ads-commerce/marketing-api/bidding/overview/budgets), [Currency codes](https://developers.facebook.com/docs/marketing-api/currencies) |
| Insights | `GET /act_<id>/insights` + `level=account` ve `level=campaign`, `time_increment=1`, `time_range={"since","until"}`; alanlar `impressions, clicks, spend, date_start` (+ `campaign_id`). Sayılar metin olarak döner; `spend` hesap para biriminde ondalık metin. Toplamlar `level=account` satırlarından alınır (arşivlenmiş kampanyalar dahil olsun diye). Tarihler hesabın saat dilimindedir | ✅ alan adları resmi SDK `adsinsights.py`; 🔎 canlı test bekliyor | [Insights](https://developers.facebook.com/docs/marketing-api/insights) |
| Okunmayanlar | `reach` (günler arasında toplanamaz), `actions`/dönüşümler ve ilişkilendirme pencereleri, reklam seti/reklam düzeyi, kreatifler | Planlı değil | — |
| Hata kodları | 190 geçersiz anahtar; 10 / 200–299 / 100+3191001 izin; 4, 17, 32, 613, 80000/80003/80004/80014 istek sınırı (üstel bekleme, en fazla 4 deneme); 1, 2 geçici; 100+1487534, 100+1504018, 2+1504038 "çok büyük / zaman aşımı" → tarih aralığı ikiye bölünür | ✅ | [Rate limiting](https://developers.facebook.com/docs/marketing-api/overview/rate-limiting), [Insights error codes](https://developers.facebook.com/documentation/ads-commerce/marketing-api/insights/error-codes) |
| Yazma | **Yok.** Entegrasyon yalnızca GET gönderir (statik test) | ✅ | — |

## Yapılamayacaklar (tasarım kısıtları)
- Google Ads arayüzünü scraping / tarayıcı otomasyonu ile taklit etmek (yasak, kullanılmaz).
- Tıklayan kullanıcıların IP adreslerini Google Ads API'den almak (API sağlamaz).
- Google'ın paylaşmadığı arama terimlerini analiz etmek.
- GTM okuma ile etiketin gerçekten çalıştığını kanıtlamak.
