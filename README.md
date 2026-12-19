# Dashboard Pengawasan Nataru KPLP 2026/2027

Situs statis: peta Leaflet R1–R6 dengan lapisan cuaca BMKG, status KN, kejadian menonjol, kalender Posko, kartu KN lengkap (data Nataru, foto, Nakhoda, data kapal KPLP Maritime Directory), dan laporan WhatsApp per rute.

Semua data laporan disimpan terenkripsi (AES-GCM) di `data/*.enc`; browser mendekripsinya setelah kata sandi dimasukkan. Kata sandi dan API key hanya ada di Secrets repo.

## Alur data
- **Tally** → `scripts/fetch_tally.py` (GitHub Actions, tiap 5 menit, dan seketika lewat relay webhook di `relay/tally-ke-github.gs`).
- **AIS** → `scripts/fetch_ais.py` (AISStream.io, pukul 11.40 WIB selama 40 menit untuk posisi 12.00 WIB, plus beberapa kali sehari).
- **Cuaca** → dibaca langsung oleh browser dari API terbuka BMKG Maritim (`maritim.bmkg.go.id/marine2026-data`).
- **Data kapal privat** (HP Nakhoda, senjata api) → `data/private/kapal.src.enc` (kunci `DATA_KEY`) diubah workflow menjadi `data/kapal.json.enc`.

## Email pengingat ke UPT
`scripts/notify_upt.py` + `.github/workflows/notifikasi-upt.yml`: tiap hari pukul 11.00 waktu setempat (WIT 02.00 UTC, WITA 03.00 UTC, WIB 04.00 UTC) satu email per UPT berisi KN yang belum lapor (nama Nakhoda, HP, tautan form), lewat SMTP Google. Alamat kantor UPT (dari KPLP Maritime Directory) tersimpan terenkripsi di `data/private/upt_email.src.enc`. **Jadwal tidak berjalan sampai variabel repo `NOTIFY_LIVE` = `true`.** Uji manual: Actions > "Email pengingat ke UPT" > Run workflow, mode `dry` (hanya hitung) atau `test` (semua email ke `SMTP_TEST_TO`). Log Actions publik, jadi skrip tidak pernah mencetak alamat atau nomor.

## Secrets (Settings > Secrets and variables > Actions)
| Secret | Wajib | Isi |
|---|---|---|
| `DASHBOARD_PASSWORD` | ya | kata sandi dashboard |
| `DATA_KEY` | ya | kunci data privat (diberikan sekali oleh penyusun) |
| `TALLY_API_KEY` | untuk data terkini | Tally > Settings > API keys |
| `AISSTREAM_API_KEY` | opsional | aisstream.io (gratis) |
| `SMTP_USER`, `SMTP_PASS` | email UPT | akun Gmail pengirim dan kata sandi aplikasi (bukan kata sandi login) |
| `SMTP_TEST_TO` | untuk uji | alamat penerima email uji |

Uji lokal: `DASHBOARD_PASSWORD=uji DATA_KEY=... python3 scripts/fetch_tally.py --seed && python3 scripts/fetch_tally.py --kapal`, lalu `python3 -m http.server`.
