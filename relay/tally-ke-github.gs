/**
 * Relay Tally -> GitHub (Google Apps Script, gratis).
 * Tally mengirim webhook tiap ada laporan baru; skrip ini meneruskannya sebagai
 * repository_dispatch "tally" ke repo, sehingga workflow "Sinkron Tally dan deploy"
 * langsung berjalan (1 sampai 3 menit sampai dashboard terbarui).
 *
 * Pasang:
 * 1. script.google.com > Proyek baru > tempel berkas ini.
 * 2. Setelan proyek (ikon roda) > Properti skrip > tambah:
 *      GITHUB_TOKEN = token GitHub fine-grained, hanya repo KPLPDev/nataru-kplp-2026,
 *                     izin "Contents: Read and write".
 * 3. Terapkan > Deployment baru > Jenis: Aplikasi web > Jalankan sebagai: Saya >
 *    Akses: Siapa saja > Terapkan. Salin URL aplikasi web (berakhiran /exec).
 * 4. Tally > form > Integrations > Webhooks > tempel URL itu.
 * Token hanya disimpan di Properti skrip, tidak pernah di kode ini.
 */
const REPO = "KPLPDev/nataru-kplp-2026";

function doPost(e) {
  // Satu kiriman per 60 detik sudah cukup; laporan beruntun digabung dalam satu sinkron.
  const cache = CacheService.getScriptCache();
  if (cache.get("baru")) return ContentService.createTextOutput("ok (digabung)");
  cache.put("baru", "1", 60);
  const token = PropertiesService.getScriptProperties().getProperty("GITHUB_TOKEN");
  if (!token) return ContentService.createTextOutput("GITHUB_TOKEN belum diatur");
  const r = UrlFetchApp.fetch("https://api.github.com/repos/" + REPO + "/dispatches", {
    method: "post",
    contentType: "application/json",
    headers: { Authorization: "Bearer " + token, Accept: "application/vnd.github+json" },
    payload: JSON.stringify({ event_type: "tally" }),
    muteHttpExceptions: true,
  });
  return ContentService.createTextOutput("GitHub " + r.getResponseCode());
}

function doGet() {
  return ContentService.createTextOutput("Relay Tally ke GitHub aktif.");
}
