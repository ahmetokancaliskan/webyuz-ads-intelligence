import { expect, test } from "@playwright/test";

test.describe.configure({ mode: "serial" });

test("overview never shows fabricated metrics", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Genel Bakış" })).toBeVisible();
  await expect(page.getByText("Henüz bağlı Google hesabı yok")).toBeVisible();
  await expect(page.getByText("Google Ads bağlantısı bekleniyor")).toBeVisible();
  await expect(page.getByText("Kullanılamıyor").or(page.getByText("Hazır"))).toBeVisible();
  await page.screenshot({ path: "test-results/overview-light.png" });
});

test("create a client and find it with accent-insensitive search", async ({ page }) => {
  await page.goto("/#/clients");
  await expect(page.getByText("Henüz müşteri yok")).toBeVisible();
  await page.getByRole("button", { name: "Yeni müşteri" }).first().click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("İşletme adı").fill("Çiçekçi Şükrü");
  await dlg.getByLabel("Sektör").selectOption("florist");
  await dlg.getByLabel("Telefon").fill("0532 111 22 33");
  await dlg.getByLabel("Hedef şehir").fill("Antalya");
  await dlg.getByLabel("Aylık hedef bütçe").fill("15.000");
  await dlg.getByRole("button", { name: "Oluştur" }).click();
  await expect(page.getByRole("gridcell", { name: "Çiçekçi Şükrü" })).toBeVisible();
  await expect(page.getByRole("gridcell", { name: /15\.000,00/ })).toBeVisible();

  await page.getByLabel("Ara").fill("cicekci sukru");
  await expect(page.getByRole("gridcell", { name: "Çiçekçi Şükrü" })).toBeVisible();
  await page.getByLabel("Ara").fill("olmayan");
  await expect(page.getByText("Filtrelere uyan müşteri yok.")).toBeVisible();
  await page.getByLabel("Ara").fill("");
  await expect(page.getByRole("gridcell", { name: "Çiçekçi Şükrü" })).toBeVisible();
  await page.screenshot({ path: "test-results/clients-light.png" });
});

test("server-side validation errors are shown on the field", async ({ page }) => {
  await page.goto("/#/clients");
  await page.getByRole("button", { name: "Yeni müşteri" }).first().click();
  await page.getByLabel("İşletme adı").fill("Hatalı");
  await page.getByLabel("Tag Manager Container ID").fill("XYZ");
  await page.getByRole("button", { name: "Oluştur" }).click();
  await expect(page.getByText("GTM-XXXXXXX biçiminde olmalı")).toBeVisible();
});

test("command palette navigates to click fraud, which needs a synced account", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Genel Bakış" })).toBeVisible();
  await page.keyboard.press("Control+k");
  await page.getByPlaceholder("Bir sayfa veya komut arayın…").fill("Click Fraud");
  await page.keyboard.press("Enter");
  await expect(page.getByText("Senkronize edilebilecek reklam hesabı yok")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("henüz kullanılamıyor");
  await expect(page.locator("main")).not.toContainText("%");
});

test("settings: audit mode is enforced, credentials are write-only", async ({ page }) => {
  await page.goto("/#/settings");
  await expect(page.getByRole("radio", { name: /Denetim modu/ })).toBeChecked();
  // The autopilot needs an explicit confirmation and does nothing without accounts and rules.
  await expect(page.getByText("Kapalı (Otopilot modu seçili değil)")).toBeVisible();
  await expect(page.getByRole("button", { name: "Şimdi çalıştır" })).toBeDisabled();
  await page.getByRole("radio", { name: /^Otopilot/ }).click();
  await expect(page.getByRole("heading", { name: "Otopilot açılsın mı?" })).toBeVisible();
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await expect(page.getByRole("radio", { name: /Denetim modu/ })).toBeChecked();
  // Assistant mode (real changes, each with approval) needs an explicit confirmation.
  await page.getByRole("radio", { name: /^Asistan modu/ }).click();
  await expect(page.getByRole("heading", { name: "Asistan modu açılsın mı?" })).toBeVisible();
  await page.getByRole("button", { name: "Vazgeç" }).click();
  await expect(page.getByRole("radio", { name: /Denetim modu/ })).toBeChecked();

  await page.getByRole("tab", { name: "Google API" }).click();
  const field = page.getByLabel("OAuth istemci kimliği (Masaüstü uygulaması türü)");
  await expect(field).toBeVisible();
  const vaultMissing = page.getByText("Güvenli kimlik bilgisi deposu bulunamadı");
  if (await vaultMissing.isVisible()) {
    // No OS vault on this machine (e.g. headless Linux CI): fail-closed, nothing can be stored.
    await expect(field).toBeDisabled();
  } else {
    await field.fill("geçersiz-değer");
    await field.press("Enter");
    await expect(page.getByText("Değer beklenen biçimde değil.")).toBeVisible();
    await expect(field).toHaveValue("geçersiz-değer");
  }
  // Background sync never starts without the user's opt-in.
  await expect(page.getByRole("checkbox", { name: "Otomatik senkronizasyon" })).not.toBeChecked();

  // AI is off until the user turns it on; the key lives only in the OS vault.
  await page.getByRole("tab", { name: "Yapay zekâ" }).click();
  await expect(page.getByRole("checkbox", { name: "AI analizi" })).not.toBeChecked();
  await expect(page.getByLabel("Anthropic API anahtarı")).toHaveAttribute("type", "password");

  await page.getByRole("tab", { name: "Genel" }).click();
  await page.getByRole("radio", { name: "Koyu", exact: true }).click();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.goto("/#/clients");
  await expect(page.getByRole("gridcell", { name: "Çiçekçi Şükrü" })).toBeVisible();
  await page.mouse.move(700, 600);
  await page.screenshot({ path: "test-results/clients-dark.png" });
  await page.getByRole("gridcell", { name: "Çiçekçi Şükrü" }).dblclick();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.screenshot({ path: "test-results/client-form-dark.png" });
  await page.keyboard.press("Escape");
  await page.goto("/#/settings?tab=general");
  await expect(page.getByRole("radio", { name: /Denetim modu/ })).toBeVisible();
  await page.screenshot({ path: "test-results/settings-dark.png" });
  await page.getByRole("radio", { name: "Açık", exact: true }).click();
});

test("backup and integrity check work from the UI", async ({ page }) => {
  await page.goto("/#/settings?tab=data");
  await page.getByRole("button", { name: "Şimdi yedekle" }).click();
  await expect(page.getByText(/webyuz-\d{8}T\d{6}Z\.db/)).toBeVisible();
  await page.getByRole("button", { name: "Kontrol et" }).click();
  await expect(page.getByText("Veritabanı bütünlüğü sağlam.")).toBeVisible();
});

test("encrypted backup can be exported and imported back", async ({ page }) => {
  await page.goto("/#/settings?tab=data");
  await page.getByRole("button", { name: "Şimdi yedekle" }).click();
  const row = page.getByRole("listitem").filter({ hasText: /webyuz-\d{8}T\d{6}Z\.db/ }).first();
  await row.getByRole("button", { name: "Dışa aktar" }).click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("Parola", { exact: true }).fill("kısa");
  await dlg.getByLabel("Parola (tekrar)").fill("kısa");
  await dlg.getByRole("button", { name: "Şifrele ve kaydet" }).click();
  await expect(dlg.getByText("Parola en az 12 karakter olmalı.")).toBeVisible();
  await dlg.getByLabel("Parola", { exact: true }).fill("çok-gizli-parola-1");
  await dlg.getByLabel("Parola (tekrar)").fill("çok-gizli-parola-1");
  const downloadPromise = page.waitForEvent("download");
  await dlg.getByRole("button", { name: "Şifrele ve kaydet" }).click();
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toMatch(/\.wyzbak$/);
  const file = await download.path();

  await page.getByRole("button", { name: "Şifreli yedeği içe aktar" }).click();
  const imp = page.getByRole("dialog");
  await imp.getByLabel(".wyzbak dosyası").setInputFiles(file);
  await imp.getByLabel("Parola").fill("yanlis-parola-12345");
  await imp.getByRole("button", { name: "İçe aktar" }).click();
  await expect(page.getByText("Dosya açılamadı: parola yanlış veya dosya bozuk.")).toBeVisible();
  await imp.getByLabel("Parola").fill("çok-gizli-parola-1");
  await imp.getByRole("button", { name: "İçe aktar" }).click();
  await expect(page.getByText(/webyuz-\d{8}T\d{6}Z-imported\.db/).first()).toBeVisible();
});

test("google accounts page is honest about missing setup", async ({ page }) => {
  await page.goto("/#/google-accounts");
  await expect(page.getByRole("heading", { name: "Google Hesapları", exact: true })).toBeVisible();
  await expect(page.getByText("Bağlı Google hesabı yok.")).toBeVisible();
  await expect(page.getByText("Henüz keşfedilmiş reklam hesabı yok.")).toBeVisible();
  // No OAuth client in the vault (and no OS vault in CI): connecting must be impossible.
  await expect(page.getByRole("button", { name: "Google hesabı bağla" })).toBeDisabled();
  await page.screenshot({ path: "test-results/google-accounts.png" });
});

test("campaigns page needs a synced account and shows no figures without one", async ({ page }) => {
  await page.goto("/#/campaigns");
  await expect(page.getByText("Senkronize edilebilecek reklam hesabı yok")).toBeVisible();
  await expect(page.getByRole("link", { name: "Google Hesapları'na git" })).toBeVisible();
  await expect(page.locator("main")).not.toContainText("₺");
});

for (const path of ["keywords", "search-terms", "ads", "conversions", "audit"]) {
  test(`${path} page needs a synced account and shows no figures without one`, async ({ page }) => {
    await page.goto(`/#/${path}`);
    await expect(page.getByText("Senkronize edilebilecek reklam hesabı yok")).toBeVisible();
    await expect(page.locator("main")).not.toContainText("₺");
    await expect(page.locator("main")).not.toContainText("henüz kullanılamıyor");
  });
}

test("recommendations and budget pages show no figures before any audit or sync", async ({ page }) => {
  await page.goto("/#/recommendations");
  await expect(page.getByText("Henüz denetlenmiş hesap yok")).toBeVisible();
  await page.goto("/#/budget");
  await expect(page.getByText("Senkronize edilmiş hesap yok")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("₺");
  await expect(page.locator("main")).not.toContainText("henüz kullanılamıyor");
});

test("notifications page is empty and honest without connections", async ({ page }) => {
  await page.goto("/#/notifications");
  await expect(page.getByText("Bildirim yok")).toBeVisible();
  await expect(page.locator("main")).not.toContainText("henüz kullanılamıyor");
});

test("change history is available and shows no invented changes", async ({ page }) => {
  await page.goto("/#/history");
  await expect(page.getByRole("heading", { name: "İşlem Geçmişi" })).toBeVisible();
  await expect(page.getByText("İşlem Geçmişi henüz kullanılamıyor")).toHaveCount(0);
  await expect(page.getByTestId("change")).toHaveCount(0);
});

test("website audit refuses private addresses and shows no invented results", async ({ page }) => {
  await page.goto("/#/website-audit");
  await expect(page.getByText("Denetlenecek müşteri yok")).toBeVisible();
  await page.goto("/#/clients");
  await page.getByRole("button", { name: "Yeni müşteri" }).first().click();
  const dlg = page.getByRole("dialog");
  await dlg.getByLabel("İşletme adı").fill("Yerel Site");
  await dlg.getByLabel("Web sitesi").fill("http://192.168.1.10");
  await dlg.getByRole("button", { name: "Oluştur" }).click();
  await expect(page.getByRole("gridcell", { name: "Yerel Site" })).toBeVisible();
  await page.goto("/#/website-audit");
  await expect(page.getByText("Bu müşteri için henüz denetim yok")).toBeVisible();
  await page.getByRole("button", { name: "Denetimi başlat" }).click();
  await expect(page.getByText("Özel veya yerel IP adresi engellendi")).toBeVisible();
  await expect(page.getByTestId("site-finding")).toHaveCount(0);
});

test("reports page needs a linked Ads account and shows no invented files", async ({ page }) => {
  await page.goto("/#/reports");
  await expect(page.getByText("Raporlanabilecek müşteri yok")).toBeVisible();
  await expect(page.getByTestId("report-row")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Raporu oluştur" })).toHaveCount(0);
});

test("meta ads asks for a system user token and shows no invented numbers", async ({ page }) => {
  await page.goto("/#/meta-ads");
  await expect(page.getByText("Meta bağlantısı kurulmadı")).toBeVisible();
  await expect(page.getByText("Harcama")).toHaveCount(0);
  await page.getByRole("link", { name: "Ayarlara git" }).click();
  await expect(page.getByText("Meta Ads bağlantısı (salt okuma)")).toBeVisible();
  await expect(page.getByLabel("Sistem kullanıcısı erişim anahtarı")).toHaveAttribute("type", "password");
  await expect(page.getByRole("button", { name: "Doğrula" })).toBeDisabled();
});

test("live check needs a real account and spends nothing before a click", async ({ page }) => {
  await page.goto("/#/settings?tab=diagnostics");
  await expect(page.getByText("Henüz keşfedilmiş bir Google Ads hesabı yok", { exact: false })).toBeVisible();
  const runs = page.getByRole("button", { name: "Doğrulamayı çalıştır" });
  await expect(runs).toHaveCount(2);
  await expect(runs.nth(0)).toBeDisabled();
  await expect(runs.nth(1)).toBeDisabled();
  await expect(page.getByText("kontrol başarılı")).toHaveCount(0);
});
