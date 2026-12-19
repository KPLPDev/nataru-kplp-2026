# Dashboard Pengawasan Nataru KPLP 2026/2027

Situs statis (peta Leaflet R1-R6, UPT, status KN, kejadian menonjol, kalender Posko). Data laporan ditarik dari Tally tiap 10 menit oleh GitHub Actions dan disimpan sebagai JSON/CSV terbuka di `data/`.

## Pasang
1. Buat repositori publik, unggah isi folder ini ke cabang `main`.
2. Settings > Pages > Source: **GitHub Actions**.
3. Settings > Secrets and variables > Actions > New repository secret: `TALLY_API_KEY` (Tally > Settings > API keys).
4. Tab Actions > "Sinkron Tally dan deploy" > Run workflow.

API key hanya ada di Secrets, tidak pernah masuk kode atau data. Uji lokal: `TALLY_API_KEY=... python3 scripts/fetch_tally.py`, lalu `python3 -m http.server`.
